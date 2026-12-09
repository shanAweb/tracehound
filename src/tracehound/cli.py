"""The ``tracehound`` command: explain an incident folder, or watch a demo find a planted cause.

    tracehound demo                         simulate an incident, explain it, check the answer
    tracehound explain FOLDER [--top N] [--json FILE]
    tracehound guard CANDIDATE BASELINE...  exit 1 if the candidate is worse than the baseline

``python -m tracehound`` is the same command.
"""

import argparse
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import get_args

from tracehound import __version__, explain, guard, load
from tracehound.sim.faults import FaultKind


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tracehound", description="Find the root cause of an incident in recorded telemetry."
    )
    parser.add_argument("--version", action="version", version=f"tracehound {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("explain", help="explain an incident folder")
    run.add_argument("folder", type=Path)
    run.add_argument("--top", type=int, default=3, help="causes to show (default 3)")
    run.add_argument("--json", type=Path, metavar="FILE", help="also write the full report")
    check = commands.add_parser("guard", help="compare a load-test run with baseline runs")
    check.add_argument("candidate", type=Path)
    check.add_argument("baseline", type=Path, nargs="+", help="a folder of runs, or the runs")
    check.add_argument("--json", type=Path, metavar="FILE", help="also write the full result")
    demo = commands.add_parser("demo", help="simulate an incident and explain it")
    demo.add_argument("--kind", choices=get_args(FaultKind), default="latency")
    demo.add_argument("--service", default="payments-db", help="where to plant the fault")
    demo.add_argument("--seed", type=int, default=7)
    demo.add_argument("--save", type=Path, metavar="DIR", help="keep the incident folder here")
    args = parser.parse_args(argv)
    if args.command == "explain":
        report = explain(args.folder)
        print(report.top(args.top), end="")
        if args.json:
            report.to_json(args.json)
            print(f"\nfull report: {args.json}")
        return 0
    if args.command == "guard":
        return _guard(args.candidate, args.baseline, args.json)
    return _demo(args.kind, args.service, args.seed, args.save)


def _guard(candidate: Path, baseline: list[Path], json: Path | None) -> int:
    runs = baseline[0] if len(baseline) == 1 else baseline
    try:
        result = guard(candidate, runs)
    except ValueError as problem:  # too few baseline runs
        print(f"tracehound guard: {problem}", file=sys.stderr)
        return 2
    print(result.to_text(), end="")
    if json:
        result.to_json(json)
        print(f"\nfull result: {json}")
    return 0 if result.ok else 1


def _demo(kind: str, service: str, seed: int, save: Path | None) -> int:
    from tracehound.sim import Fault, System

    shop = System.example("shop")
    if service not in shop.topology.service_names:
        names = ", ".join(shop.topology.service_names)
        print(f"unknown service {service!r}; the shop has: {names}", file=sys.stderr)
        return 2
    print(f"Simulating 10 minutes of the 8-service shop at 50 requests/s, with a {kind} fault")
    print(f"planted in {service} at 00:04:00. Tracehound is not told where.\n")
    fault = Fault(kind, service, at="+4m")  # type: ignore[arg-type]
    run = shop.run(duration="10m", rps=50, seed=seed, faults=[fault])
    with tempfile.TemporaryDirectory(prefix="tracehound-demo-") as scratch:
        folder = save or Path(scratch) / "incident"
        incident = load(run.save(folder))
    if not save:  # the folder is gone: name it, rather than show a random temporary path
        incident = replace(incident, path=Path("tracehound-demo"))
    report = explain(incident)
    print(report.top(3), end="")
    rank = next((c.rank for c in report.causes if c.service == service), None)
    found = f"ranked #{rank}" if rank else "not found"
    print(f"\nPlanted cause: {kind} in {service}. Tracehound: {found}.")
    if save:
        print(f"Incident folder kept in {save}; run: tracehound explain {save}")
    return 0 if rank == 1 else 1


if __name__ == "__main__":
    sys.exit(main())

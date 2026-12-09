"""``guard``: compare a candidate run with baseline runs, and say which service got worse."""

import math
from collections.abc import Sequence
from pathlib import Path

from tracehound import _format as fmt
from tracehound.graph import call_graph, span_tree
from tracehound.ingest import Incident, load
from tracehound.localize import blame_walk, untraced_edges
from tracehound.regression.compare import Check, compare
from tracehound.regression.result import GuardResult, Suspect
from tracehound.regression.summary import summarize

MIN_BASELINE_RUNS = 3
STRENGTH_CAP = 100.0  # a t-statistic can be infinite (no spread at all); the walk needs a number

Run = Incident | str | Path


def guard(candidate: Run, baseline: Run | Sequence[Run], *, alpha: float = 0.05) -> GuardResult:
    """Is ``candidate`` measurably worse than ``baseline``, and where?

    ``baseline`` is a folder holding at least 3 run folders, or a list of runs (folders or
    loaded ``Incident``s). Every run is a load test of the same system under the same load.
    ``alpha`` bounds the chance that a run no worse than the baseline fails (any check).

    >>> import tempfile
    >>> from tracehound.sim import Fault, System
    >>> shop = System.example("shop")
    >>> with tempfile.TemporaryDirectory() as folder:
    ...     for seed in (1, 2, 3):
    ...         _ = shop.run(duration="3m", rps=30, seed=seed).save(f"{folder}/main/{seed}")
    ...     new = shop.run(duration="3m", rps=30, seed=4, faults=[Fault("regression", "cart")])
    ...     result = guard(new.save(f"{folder}/pr"), f"{folder}/main")
    >>> result.ok, result.suspects[0].service
    (False, 'cart')
    """
    runs = _baseline_runs(baseline)
    if len(runs) < MIN_BASELINE_RUNS:
        raise ValueError(f"need at least {MIN_BASELINE_RUNS} baseline runs, got {len(runs)}")
    new = candidate if isinstance(candidate, Incident) else load(candidate)
    tree = span_tree(new.spans)
    checks = compare(summarize(new, tree), [summarize(run) for run in runs], alpha)
    graph = call_graph(new.spans, tree)
    recorded = [(caller, callee) for caller, callee, _ in graph.edges]
    edges = recorded + list(untraced_edges(new, tree, recorded))
    return GuardResult(new.path, tuple(r.path for r in runs), alpha, checks,
                       _suspects(checks, edges))  # fmt: skip


def _suspects(checks: tuple[Check, ...], edges: list[tuple[str, str]]) -> tuple[Suspect, ...]:
    """Services with a regression, ranked by the blame walk (strength: their largest t)."""
    regressed: dict[str, list[Check]] = {}
    for check in checks:
        if check.regressed:
            regressed.setdefault(check.service, []).append(check)
    strength = {s: min(max(c.t for c in found), STRENGTH_CAP) for s, found in regressed.items()}
    shares = blame_walk(edges, strength)
    order = sorted(regressed, key=lambda s: (-round(shares[s], 12), s))
    return tuple(
        Suspect(s, shares[s], tuple(sorted(regressed[s], key=lambda c: (-_size(c), c.signal))))
        for s in order
    )


def _size(check: Check) -> float:
    return check.change if math.isfinite(check.change) else math.inf


def _baseline_runs(baseline: Run | Sequence[Run]) -> list[Incident]:
    """Load the baseline: a folder of run folders, or a list of runs."""
    if isinstance(baseline, Incident):
        return [baseline]
    if isinstance(baseline, str | Path):
        folder = Path(baseline)
        if (folder / fmt.META_FILE).is_file():
            return [load(folder)]  # a single run: too few, reported by the caller
        if not folder.is_dir():
            raise FileNotFoundError(f"baseline folder not found: {folder}")
        return [load(p) for p in sorted(folder.iterdir()) if (p / fmt.META_FILE).is_file()]
    return [run if isinstance(run, Incident) else load(run) for run in baseline]

"""Run every Python example in the docs and check its printed output.

Each page's ``python`` blocks run in order, in one namespace, inside a fresh folder that already
holds the incidents the docs use (made with the simulator) and OpenTelemetry and Prometheus
exports of one of them. Scripts next to a page can be imported by its examples. A ``python``
block followed by an output block::

    ```{code-block} text
    :caption: Output

    ...
    ```

must print exactly that text. A line holding only ``...`` matches any number of lines.

    python docs/check_examples.py              every page
    python docs/check_examples.py user-guide   pages under docs/user-guide
    python docs/check_examples.py how-to/tune-detection.md    one page
"""

import contextlib
import io
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

DOCS = Path(__file__).resolve().parent
FENCE = re.compile(r"^(`{3,})(.*)$")
OUTPUT_OPEN = "{code-block} text"
CAPTION = ":caption: Output"


def blocks(page: Path) -> list[tuple[str, str, int]]:
    """(kind, text, line) for every fenced block in page order: python, output or other."""
    lines = page.read_text(encoding="utf-8").splitlines()
    found: list[tuple[str, str, int]] = []
    i = 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        fence, info = m.group(1), m.group(2).strip()
        end = next(j for j in range(i + 1, len(lines)) if lines[j].startswith(fence))
        body = lines[i + 1 : end]
        if info == "python":
            found.append(("python", "\n".join(body) + "\n", i + 1))
        elif info == OUTPUT_OPEN and body and body[0].strip() == CAPTION:
            body = body[1:]
            if body and not body[0].strip():
                body = body[1:]
            found.append(("output", "\n".join(body), i + 1))
        else:
            found.append(("other", "", i + 1))
        i = end + 1
    return found


def matches(expected: list[str], actual: list[str]) -> bool:
    """Line by line; a line holding only "..." matches any number of lines."""
    if not expected:
        return not actual
    if expected[0].strip() == "...":
        return any(matches(expected[1:], actual[k:]) for k in range(len(actual) + 1))
    return bool(actual) and expected[0] == actual[0] and matches(expected[1:], actual[1:])


def clean(text: str) -> list[str]:
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def make_fixtures(folder: Path) -> None:
    """The folders the docs read: one incident and its exports, and a Guard candidate with 3
    baseline runs."""
    from sample_exports import write_exports

    from tracehound.sim import Fault, System

    shop = System.example("shop")
    latency = [Fault("latency", service="payments-db", at="+4m")]
    shop.run("10m", rps=50, seed=7, faults=latency).save(folder / "incidents/payments_latency")
    write_exports(folder / "incidents/payments_latency", folder / "exports")
    for seed in (1, 2, 3):
        shop.run("10m", rps=50, seed=seed).save(folder / f"runs/main/run{seed}")
    slower = [Fault("regression", "payments-db")]
    shop.run("10m", rps=50, seed=9, faults=slower).save(folder / "runs/pr_241")


def check_page(page: Path, fixtures: Path) -> list[str]:
    """Run the page's examples; return one message per failure."""
    found = blocks(page)
    if not any(kind == "python" for kind, _, _ in found):
        return []
    name = page.relative_to(DOCS)
    errors: list[str] = []
    namespace: dict[str, object] = {"__name__": "__main__"}
    sys.path.insert(0, str(page.parent))
    with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp):
        shutil.copytree(fixtures, tmp, dirs_exist_ok=True)
        printed, previous = "", ""
        for kind, text, line in found:
            follows, previous = previous, kind
            if kind == "other":
                continue
            if kind == "output":
                if follows != "python":
                    errors.append(f"{name}:{line}: an Output block must follow a python block")
                elif not matches(clean(text), clean(printed)):
                    shown = "\n".join(f"    {a}" for a in clean(printed))
                    errors.append(f"{name}:{line}: output differs. Printed:\n{shown}")
                printed = ""
                continue
            buffer = io.StringIO()
            try:
                with contextlib.redirect_stdout(buffer):
                    exec(compile(text, f"{name}:{line}", "exec"), namespace)
            except Exception as error:
                errors.append(f"{name}:{line}: {type(error).__name__}: {error}")
                break
            printed = buffer.getvalue()
    sys.path.remove(str(page.parent))
    return errors


def main(argv: list[str]) -> int:
    where = DOCS / argv[0] if argv else DOCS
    found = [where] if where.is_file() else where.rglob("*.md")
    pages = sorted(p for p in found if "_build" not in p.parts)
    began = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        fixtures = Path(tmp)
        make_fixtures(fixtures)
        errors = [e for page in pages for e in check_page(page, fixtures)]
    for error in errors:
        print(error, file=sys.stderr)
    seconds = time.monotonic() - began
    print(f"{len(pages)} pages checked in {seconds:.0f} s, {len(errors)} failures")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

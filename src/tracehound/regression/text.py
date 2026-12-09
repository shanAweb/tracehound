"""The Guard result as text: the verdict, what was compared, and each regression with the
baseline values beside the candidate's. ASCII only."""

from pathlib import Path
from typing import TYPE_CHECKING

from tracehound.regression.compare import MIN_CHANGE, Check
from tracehound.report.fmt import SIGNALS, count, signal_label

if TYPE_CHECKING:
    from tracehound.regression.result import GuardResult


def render_text(result: "GuardResult") -> str:
    checks = result.checks
    services = len({c.service for c in checks})
    lines = [
        f"GUARD     {'PASSED' if result.ok else 'FAILED'}: " + _headline(result),
        f"CANDIDATE {_name(result.candidate)}",
        f"BASELINE  {count(len(result.baseline), 'run')}: "
        + ", ".join(_name(p) for p in result.baseline),
        f"CHECKED   {count(len(checks), 'check')} over {count(services, 'service')}; a run no "
        f"worse than its baseline fails with chance under {result.alpha:.0%}",
        *_thresholds(),
    ]
    if result.suspects:
        first = result.suspects[0]
        lines += ["", f"MOST LIKELY CAUSE  {first.service} (share {first.share:.2f})"]
    width = max((len(c.service) for c in result.regressions), default=0)
    for rank, suspect in enumerate(result.suspects, 1):
        lines.append(f"#{rank} {suspect.service:<{width}}  share {suspect.share:.2f}")
        lines += [f"   {_line(c)}" for c in suspect.regressions]
    if result.ok:
        near = sorted((c for c in checks if c.change > 0), key=lambda c: -c.change)[:3]
        if near:
            lines += ["", "LARGEST CHANGES (none significant and big enough to fail)"]
            wide = max(len(c.service) for c in near)
            lines += [f"   {c.service:<{wide}}  {_line(c)}" for c in near]
    return "\n".join(lines) + "\n"


def _headline(result: "GuardResult") -> str:
    if result.ok:
        return "no service is measurably worse than its baseline"
    regressions = result.regressions
    services = count(len(result.suspects), "service")
    return f"{count(len(regressions), 'check')} regressed in {services}"


def _line(check: Check) -> str:
    """``self time    40.1 -> 52.6 ms (+31%)  baseline 39.9, 40.1, 40.3  p < 1e-12``."""
    label = signal_label(check.signal)
    kind, _ = MIN_CHANGE[check.signal]
    _, unit, scale = SIGNALS.get(check.signal, (check.signal, "", 1.0))
    before = sum(check.baseline) / len(check.baseline)
    if kind == "absolute":
        change = f"{100 * (check.candidate - before):+.1f} points"
    elif before:
        change = f"{check.candidate / before - 1:+.0%}"
    else:
        change = "from 0"
    values = ", ".join(_value(v * scale) for v in check.baseline)
    after = f"{_value(check.candidate * scale)}{'' if unit == '%' else ' '}{unit}".rstrip()
    p = "p < 1e-12" if check.p_holm < 1e-12 else f"p {check.p_holm:.2g}"
    return f"{label:<12} {_value(before * scale)} -> {after} ({change})  baseline {values}  {p}"


def _value(v: float) -> str:
    """Three significant figures, no exponent: 40.1, 153, 1250, 0.312.

    >>> _value(40.1234), _value(1250.4), _value(0.31234), _value(0)
    ('40.1', '1250', '0.312', '0')
    """
    if v == 0:
        return "0"
    digits = max(0, 2 - int(f"{abs(v):e}".split("e")[1]))
    return f"{v:.{digits}f}"


def _thresholds() -> list[str]:
    """The minimum changes, grouped: latency and self time share one."""
    relative = [s for s, (kind, _) in MIN_CHANGE.items() if kind == "relative"]
    shared = [s for s in relative if MIN_CHANGE[s][1] == MIN_CHANGE[relative[0]][1]]
    first = f"{', '.join(signal_label(s) for s in shared)} +{MIN_CHANGE[shared[0]][1]:.0%}"
    rest = []
    for signal, (kind, value) in MIN_CHANGE.items():
        if signal in shared:
            continue
        if kind == "relative":
            sign = "-" if signal == "throughput_rps" else "+"
            rest.append(f"{signal_label(signal)} {sign}{value:.0%}")
        else:
            rest.append(f"{signal_label(signal)} +{count(round(100 * value), 'point')}")
    return [f"          smallest change that fails: {first};", f"          {', '.join(rest)}"]


def _name(path: Path | None) -> str:
    return path.as_posix() if isinstance(path, Path) else "(not from a folder)"

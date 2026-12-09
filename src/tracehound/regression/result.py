"""``GuardResult``: whether the candidate run is worse than its baseline, and where.

``ok`` is False when any check regressed. ``regressions`` are those checks, most likely cause
first. ``suspects`` rank the services with a regression by the blame walk over the candidate's
call graph: a slower callee makes its callers slower too, so the service that explains the
others comes first. Rendering is deterministic, as for the Explain report.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from tracehound._format import JsonValue
from tracehound.regression.compare import MIN_CHANGE, Check
from tracehound.report.fmt import number

FORMAT = "tracehound.guard"
VERSION = 1


@dataclass(frozen=True)
class Suspect:
    """A service with at least one regressed check, and its share of the blame."""

    service: str
    share: float
    regressions: tuple[Check, ...]


@dataclass(frozen=True)
class GuardResult:
    """The comparison of ``candidate`` with the ``baseline`` runs (their folders)."""

    candidate: Path | None
    baseline: tuple[Path | None, ...]
    alpha: float
    checks: tuple[Check, ...]
    suspects: tuple[Suspect, ...]

    @property
    def ok(self) -> bool:
        """True when no check regressed: the candidate may ship."""
        return not self.suspects

    @property
    def regressions(self) -> tuple[Check, ...]:
        """Every regressed check, most likely cause first, then the biggest change first."""
        return tuple(check for s in self.suspects for check in s.regressions)

    def to_text(self) -> str:
        from tracehound.regression.text import render_text

        return render_text(self)

    def __str__(self) -> str:
        return self.to_text()

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "ok": self.ok,
            "candidate": _path(self.candidate),
            "baseline": [_path(p) for p in self.baseline],
            "settings": {
                "alpha": number(self.alpha),
                "min_change": {s: [kind, number(v)] for s, (kind, v) in MIN_CHANGE.items()},
            },
            "suspects": [
                {
                    "service": s.service,
                    "share": number(s.share),
                    "regressions": [f"{c.service} {c.signal}" for c in s.regressions],
                }
                for s in self.suspects
            ],
            "checks": [_check(c) for c in self.checks],
        }

    def to_json(self, path: str | Path | None = None) -> str:
        """The result as JSON text (sorted keys, rounded numbers). Also written to ``path``."""
        text = json.dumps(self.to_dict(), sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        if path is not None:
            Path(path).write_text(text, encoding="utf-8", newline="\n")
        return text


def _check(c: Check) -> dict[str, JsonValue]:
    return {
        "service": c.service,
        "signal": c.signal,
        "worse_when": c.direction,
        "baseline": [number(v) for v in c.baseline],
        "candidate": number(c.candidate),
        "change": number(c.change) if c.change < 1e12 else None,
        "t": number(c.t, 2) if c.t < 1e12 else None,
        "df": number(c.df, 2) if c.df < 1e12 else None,
        "p": float(f"{c.p:.3g}"),
        "p_holm": float(f"{c.p_holm:.3g}"),
        "material": c.material,
        "regressed": c.regressed,
    }


def _path(path: Path | None) -> str | None:
    return path.as_posix() if path is not None else None

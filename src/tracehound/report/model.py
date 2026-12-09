"""``Report``: what Explain found in one incident, as data, text and JSON.

A report holds the ranked causes (every hypothesis from Localize, with its role), a verdict on
whether the recording shows an incident at all, and what it was computed from. Rendering is
deterministic: the same input gives the same bytes in any process (``to_text``, ``to_json``).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from tracehound._format import JsonValue
from tracehound.detect import Anomaly, Detection
from tracehound.ingest import Incident
from tracehound.localize import Hypothesis, Localization
from tracehound.report.fmt import DISPLAY_ORDER

Role = Literal["root cause", "likely victim", "suspect"]
Status = Literal["incident", "weak", "none"]


@dataclass(frozen=True)
class Cause:
    """One ranked hypothesis and how it relates to the ones above it.

    - ``role``: ``"root cause"`` for the best hypothesis from an episode that cannot be chance
      (``verdict.could_be_chance``), so only when the verdict is an incident; ``"likely
      victim"`` when a higher-ranked hypothesis in the same episode lists it as a victim
      (``victim_of`` names them); ``"suspect"`` otherwise.
    - ``earliest``: its first anomaly began when its episode began.
    - ``others``: how many other services in its episode are suspects, so ``victims`` of
      ``others`` is how much of the episode it explains.
    - ``traced``: whether it has spans; an untraced service's callers are unknown.
    """

    rank: int
    hypothesis: Hypothesis
    role: Role
    victim_of: tuple[str, ...]
    earliest: bool
    others: int
    traced: bool

    @property
    def service(self) -> str:
        return self.hypothesis.service

    @property
    def anomalies(self) -> tuple[Anomaly, ...]:
        """Its anomalies, traffic drops included, strongest first (``display_key``)."""
        return tuple(sorted(self.hypothesis.anomalies, key=display_key))


@dataclass(frozen=True)
class Verdict:
    """Whether the recording shows an incident: ``incident``, ``weak`` (only evidence that
    chance alone often produces) or ``none`` (nothing anomalous). ``reasons`` say why."""

    status: Status
    summary: str
    reasons: tuple[str, ...]


@dataclass(frozen=True, eq=False)
class Report:
    """What Explain found in ``incident``: a ``verdict`` and the ranked ``causes``."""

    incident: Incident
    detection: Detection
    localization: Localization
    verdict: Verdict
    causes: tuple[Cause, ...]

    def top(self, k: int = 3) -> str:
        """The text report with the first ``k`` causes."""
        return self.to_text(top=k)

    def to_text(self, top: int | None = None) -> str:
        """A readable summary: header, verdict, episodes and the first ``top`` causes (all if
        None), each with its evidence."""
        from tracehound.report.text import render_text

        return render_text(self, top)

    def to_dict(self) -> dict[str, JsonValue]:
        """Everything in the report as plain JSON values (documented in the docs: "The JSON
        record" in the Explain guide)."""
        from tracehound.report.serialize import report_dict

        return report_dict(self)

    def to_json(self, path: str | Path | None = None) -> str:
        """The report as JSON text (sorted keys, rounded numbers). Also written to ``path``."""
        from tracehound.report.serialize import dumps

        text = dumps(self.to_dict())
        if path is not None:
            Path(path).write_text(text, encoding="utf-8", newline="\n")
        return text

    def __str__(self) -> str:
        return self.to_text()


def display_key(a: Anomaly) -> tuple[float, int, str, str, int, str]:
    """Strongest evidence first; ties broken by how readable the signal is, then by name."""
    known = DISPLAY_ORDER.index(a.signal) if a.signal in DISPLAY_ORDER else len(DISPLAY_ORDER)
    return -round(a.evidence, 6), known, a.signal, a.direction, a.onset_ns, a.source

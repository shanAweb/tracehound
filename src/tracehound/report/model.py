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
    """One ranked hypothesis in a report, and how it relates to the ones above it.

    Attributes
    ----------
    rank : int
        1 for the most likely cause.
    hypothesis : Hypothesis
        What Localize found: the service, its ``score`` (share of the blame), its anomalies,
        victims, starved services and failure counts.
    role : {"root cause", "likely victim", "suspect"}
        ``"root cause"`` for the best hypothesis from an episode that cannot be chance (so only
        when the verdict is an incident); ``"likely victim"`` when a higher-ranked hypothesis in
        the same episode explains it; ``"suspect"`` otherwise.
    victim_of : tuple of str
        The higher-ranked services in the same episode that explain this one.
    earliest : bool
        Its first anomaly began when its episode began.
    others : int
        How many other services in its episode are suspects, so ``len(hypothesis.victims)``
        of ``others`` is how much of the episode it explains.
    traced : bool
        Whether it has spans; for an untraced service, its victims are unknown.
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
        """The suspected service."""
        return self.hypothesis.service

    @property
    def anomalies(self) -> tuple[Anomaly, ...]:
        """Its anomalies, traffic drops included, strongest first (``display_key``)."""
        return tuple(sorted(self.hypothesis.anomalies, key=display_key))


@dataclass(frozen=True)
class Verdict:
    """Whether the recording shows an incident at all.

    Attributes
    ----------
    status : {"incident", "weak", "none"}
        ``"incident"``: at least one episode cannot be chance. ``"weak"``: every episode is
        brief and borderline, as a healthy system shows now and then. ``"none"``: nothing to
        blame (no anomaly, or only traffic drops).
    summary : str
        One sentence, as in the text report.
    reasons : tuple of str
        The facts behind it.
    """

    status: Status
    summary: str
    reasons: tuple[str, ...]


@dataclass(frozen=True, eq=False)
class Report:
    """What Explain found in an incident: a verdict, and the causes ranked with their evidence.

    Returned by `tracehound.explain`. Render it with `top`, `to_text` or `to_json`; the same
    input always gives the same bytes.

    Attributes
    ----------
    incident : Incident
        What was analysed.
    detection : Detection
        Every anomaly Detect found.
    localization : Localization
        The episodes and hypotheses from Localize, and the call graph.
    verdict : Verdict
        Whether the recording shows an incident at all.
    causes : tuple of Cause
        Every hypothesis, most likely first, with its role.
    """

    incident: Incident
    detection: Detection
    localization: Localization
    verdict: Verdict
    causes: tuple[Cause, ...]

    def top(self, k: int = 3) -> str:
        """The text report, showing the first ``k`` causes.

        Parameters
        ----------
        k : int, default 3
            How many causes to show; the rest are counted on the last line.

        Returns
        -------
        str
            Plain ASCII text, ending with a newline.
        """
        return self.to_text(top=k)

    def to_text(self, top: int | None = None) -> str:
        """The text report: header, verdict, episodes, and causes with their evidence.

        Parameters
        ----------
        top : int, optional
            How many causes to show; all of them when omitted.

        Returns
        -------
        str
            Plain ASCII text, ending with a newline.
        """
        from tracehound.report.text import render_text

        return render_text(self, top)

    def to_dict(self) -> dict[str, JsonValue]:
        """Everything in the report as plain JSON values (dicts, lists, numbers, strings).

        Returns
        -------
        dict
            The layout described in the Explain report JSON reference
            (https://shanaweb.github.io/tracehound/reference/report-json.html).
        """
        from tracehound.report.serialize import report_dict

        return report_dict(self)

    def to_json(self, path: str | Path | None = None) -> str:
        """The report as JSON text: sorted keys, rounded numbers, a trailing newline.

        Parameters
        ----------
        path : str or Path, optional
            Also write the text to this file (UTF-8).

        Returns
        -------
        str
            The JSON text.
        """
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

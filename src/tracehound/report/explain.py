"""``explain``: the whole pipeline on one incident, ending in a ``Report``."""

from pathlib import Path

from tracehound.detect import DetectConfig, Detection, detect
from tracehound.graph import span_tree
from tracehound.ingest import Incident, load
from tracehound.localize import ALPHA, Hypothesis, Localization, localize
from tracehound.report.model import Cause, Report, Role
from tracehound.report.verdict import could_be_chance, judge


def explain(
    incident: Incident | str | Path, config: DetectConfig | None = None, *, alpha: float = ALPHA
) -> Report:
    """Detect, correlate and localize, then explain the result.

    ``incident`` is a loaded ``Incident`` or the path of an incident folder. ``config`` and
    ``alpha`` are passed to Detect and Localize; the defaults are the measured ones.

    >>> import tracehound as th
    >>> from tracehound.sim import Fault, System
    >>> run = System.example("shop").run(duration="3m", rps=20, seed=1,
    ...                                  faults=[Fault("error", "catalog", at="+1m")])
    >>> import tempfile
    >>> with tempfile.TemporaryDirectory() as folder:
    ...     report = th.explain(run.save(folder))
    >>> report.verdict.status, report.causes[0].service, report.causes[0].role
    ('incident', 'catalog', 'root cause')
    """
    if not isinstance(incident, Incident):
        incident = load(incident)
    tree = span_tree(incident.spans)
    detection = detect(incident, config or DetectConfig(), tree=tree)
    return build_report(incident, detection, localize(incident, detection, tree=tree, alpha=alpha))


def build_report(incident: Incident, detection: Detection, found: Localization) -> Report:
    """The report for results already computed: the verdict, and each hypothesis's role."""
    verdict = judge(detection, found)
    chance = [could_be_chance(e) for e in found.episodes]
    # The root cause is the best hypothesis from an episode that cannot be chance.
    root = next((h for h in found.hypotheses if not chance[h.episode]), None)
    traced = set(incident.spans.services)
    causes: list[Cause] = []
    for rank, h in enumerate(found.hypotheses, 1):
        above = [c for c in causes if c.hypothesis.episode == h.episode]
        victim_of = tuple(c.service for c in above if h.service in c.hypothesis.victims)
        role: Role = "suspect"
        if h is root:
            role = "root cause"
        elif victim_of:
            role = "likely victim"
        same = _same_episode(found, h)
        earliest = h.onset_ns == min(other.onset_ns for other in same)
        causes.append(Cause(rank, h, role, victim_of, earliest, len(same) - 1, h.service in traced))
    return Report(incident, detection, found, verdict, tuple(causes))


def _same_episode(found: Localization, h: Hypothesis) -> list[Hypothesis]:
    return [other for other in found.hypotheses if other.episode == h.episode]

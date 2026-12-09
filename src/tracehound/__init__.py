"""Tracehound: an offline, dependency-graph root-cause engine for distributed systems.

Reads recorded metrics and traces, finds what is drifting, and ranks the most likely
root cause with evidence. Pure Python, no model download, no API key.

The public API grows stage by stage (see the roadmap in README.md). Available now:
``load(folder)`` reads and validates an incident folder into an ``Incident``,
``explain(incident)`` runs the whole pipeline and returns a ``Report``, and
``guard(candidate, baseline)`` says whether a load-test run is worse than its baseline runs.
"""

from pathlib import Path
from typing import TYPE_CHECKING

from tracehound.ingest import Incident, IncidentFormatError, load

if TYPE_CHECKING:
    from collections.abc import Sequence

    from tracehound.detect import DetectConfig
    from tracehound.regression import GuardResult
    from tracehound.report import Report

__version__ = "0.1.0.dev0"

__all__ = ["Incident", "IncidentFormatError", "__version__", "explain", "guard", "load"]


def explain(
    incident: Incident | str | Path, config: "DetectConfig | None" = None, *, alpha: float = 0.85
) -> "Report":
    """Find the most likely root cause of ``incident`` (an ``Incident`` or a folder path).

    Returns a ``tracehound.report.Report``: ``report.top(3)`` is the text summary and
    ``report.to_json(path)`` the full record. The pipeline is imported on the first call, so
    ``import tracehound`` stays fast. ``config`` and ``alpha`` (the blame walk's damping) are
    passed to Detect and Localize.
    """
    from tracehound.report import explain as run

    return run(incident, config, alpha=alpha)


def guard(
    candidate: Incident | str | Path,
    baseline: "Incident | str | Path | Sequence[Incident | str | Path]",
    *,
    alpha: float = 0.05,
) -> "GuardResult":
    """Is ``candidate`` (a load-test run) measurably worse than the ``baseline`` runs?

    ``baseline`` is a folder of at least 3 run folders, or a list of runs. Returns a
    ``tracehound.regression.GuardResult``: ``result.ok``, ``result.regressions``, and the services
    to blame. A run no worse than its baseline fails with chance under ``alpha``. Imported on
    the first call, like ``explain``.
    """
    from tracehound.regression import guard as run

    return run(candidate, baseline, alpha=alpha)

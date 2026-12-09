"""Tracehound: an offline, dependency-graph root-cause engine for distributed systems.

Reads recorded metrics and traces, finds what is drifting, and ranks the most likely
root cause with evidence. Pure Python, no model download, no API key.

The public API grows stage by stage (see the roadmap in README.md). Available now:
``load(folder)`` reads and validates an incident folder into an ``Incident``, and
``explain(incident)`` runs the whole pipeline and returns a ``Report``.
"""

from pathlib import Path
from typing import TYPE_CHECKING

from tracehound.ingest import Incident, IncidentFormatError, load

if TYPE_CHECKING:
    from tracehound.detect import DetectConfig
    from tracehound.report import Report

__version__ = "0.1.0.dev0"

__all__ = ["Incident", "IncidentFormatError", "__version__", "explain", "load"]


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

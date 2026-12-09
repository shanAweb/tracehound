"""Tracehound: an offline, dependency-graph root-cause engine for distributed systems.

Reads recorded metrics and traces, finds what is drifting, and ranks the most likely
root cause with evidence. Pure Python, no model download, no API key.

Documentation: https://shanaweb.github.io/tracehound/. Available now:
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

__version__ = "0.1.0a2"

__all__ = ["Incident", "IncidentFormatError", "__version__", "explain", "guard", "load"]


def explain(
    incident: Incident | str | Path, config: "DetectConfig | None" = None, *, alpha: float = 0.85
) -> "Report":
    """Find the most likely root cause of an incident, with the evidence for it.

    Runs the whole pipeline: detect anomalies, group them into episodes, rank each episode's
    suspects, and decide whether the recording shows an incident at all. The pipeline is
    imported on the first call, so ``import tracehound`` stays fast.

    Parameters
    ----------
    incident : Incident, str or Path
        A loaded incident, or the path of an incident folder.
    config : DetectConfig, optional
        Detector settings; the measured defaults when omitted.
    alpha : float, default 0.85
        The blame walk's chance of moving on to a callee that explains the caller.

    Returns
    -------
    Report
        ``report.verdict``, ``report.causes`` (best first), ``report.top(k)`` for the text
        summary and ``report.to_json(path)`` for everything.

    Raises
    ------
    FileNotFoundError
        If ``incident`` is a path that is not a folder.
    IncidentFormatError
        If the folder breaks the format; the message names the file and line.

    See Also
    --------
    guard : compare a load test with baseline runs.

    Examples
    --------
    >>> import tracehound as th
    >>> report = th.explain("incidents/payments_latency/")  # doctest: +SKIP
    >>> print(report.top(3))  # doctest: +SKIP
    """
    from tracehound.report import explain as run

    return run(incident, config, alpha=alpha)


def guard(
    candidate: Incident | str | Path,
    baseline: "Incident | str | Path | Sequence[Incident | str | Path]",
    *,
    alpha: float = 0.05,
) -> "GuardResult":
    """Tell whether a load test of new code is measurably worse than its baseline runs.

    Summarizes every run (one median per service and signal), compares the candidate with the
    spread of the baseline runs, and ranks the services that got worse, the cause first.
    Imported on the first call, like `explain`.

    Parameters
    ----------
    candidate : Incident, str or Path
        The load test of the new version: a loaded incident or an incident folder.
    baseline : Incident, str, Path, or a sequence of them
        At least 3 load tests of the current version: a folder whose subfolders are the runs,
        or a list of runs.
    alpha : float, default 0.05
        The chance that a run no worse than its baseline fails any check.

    Returns
    -------
    GuardResult
        ``result.ok`` (no regression), ``result.regressions`` (the failed checks, cause first),
        ``result.suspects``, ``result.to_text()`` and ``result.to_json(path)``.

    Raises
    ------
    ValueError
        If there are fewer than 3 baseline runs.
    FileNotFoundError
        If a folder does not exist.

    See Also
    --------
    explain : find the root cause of an incident.

    Examples
    --------
    >>> import tracehound as th
    >>> result = th.guard("runs/pr_241/", "runs/main/")  # doctest: +SKIP
    >>> assert result.ok, result.regressions  # doctest: +SKIP
    """
    from tracehound.regression import guard as run

    return run(candidate, baseline, alpha=alpha)

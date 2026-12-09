"""Stage 5 - Report: what Explain found, as a ``Report`` rendered to text and JSON.

``explain(incident)`` runs every stage and returns a ``Report``: a verdict on whether the
recording shows an incident at all (``verdict``), and every hypothesis from Localize, ranked,
with its role (root cause, likely victim or suspect) and the evidence behind it.
``report.top(3)`` is the text summary, ``report.to_json(path)`` the full record. Both are
deterministic: the same input gives the same bytes in any process.
"""

from tracehound.report.explain import build_report, explain
from tracehound.report.model import Cause, Report, Role, Status, Verdict
from tracehound.report.serialize import FORMAT, VERSION
from tracehound.report.verdict import CHANCE_EVIDENCE, CHANCE_SECONDS, could_be_chance, judge

__all__ = [
    "CHANCE_EVIDENCE",
    "CHANCE_SECONDS",
    "FORMAT",
    "VERSION",
    "Cause",
    "Report",
    "Role",
    "Status",
    "Verdict",
    "build_report",
    "could_be_chance",
    "explain",
    "judge",
]

"""Guard: is a candidate run (a load test of new code) measurably worse than baseline runs?

``guard(candidate, baseline)`` summarizes every run (one median per service and signal,
``summary``), compares the candidate with the spread of at least 3 baseline runs (a moderated
t-test, Holm-corrected, plus a minimum change, ``compare``), and ranks the services that got
worse with the blame walk, so the cause comes before the callers it slowed down. The result
says ``ok`` or lists the ``regressions``, as text or JSON.
"""

from tracehound.regression.compare import MIN_CHANGE, Check, compare
from tracehound.regression.result import FORMAT, VERSION, GuardResult, Suspect
from tracehound.regression.run import MIN_BASELINE_RUNS, guard
from tracehound.regression.summary import SIGNALS, RunSummary, summarize

__all__ = [
    "FORMAT",
    "MIN_BASELINE_RUNS",
    "MIN_CHANGE",
    "SIGNALS",
    "VERSION",
    "Check",
    "GuardResult",
    "RunSummary",
    "Suspect",
    "compare",
    "guard",
    "summarize",
]

"""Scored scenarios (``Outcome``) and their summary: ranking quality, healthy runs, verdicts."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import get_args

from tracehound.bench.baselines import RANKERS, Ranker
from tracehound.bench.scenarios import Group
from tracehound.bench.stats import wilson
from tracehound.report import Status


@dataclass(frozen=True)
class Outcome:
    """One scenario, scored: the cause's rank under every ranker (None if absent or healthy)."""

    seed: int
    group: Group
    kind: str | None
    service: str | None
    ranks: dict[Ranker, int | None]
    top: str | None  # the blame walk's first hypothesis
    engine_s: float
    spans: int
    cause_traced: bool = True  # False if the realism setting hid the cause's spans
    verdict: Status = "none"  # the Explain report's verdict on the recording


def ranking_quality(ranks: Sequence[int | None]) -> dict[str, object]:
    """Top-1, Top-3 (with 95% Wilson intervals) and MRR of the cause's ranks.

    >>> ranking_quality([1, 1, 2, None])["mrr"]
    0.625
    """
    n = len(ranks)
    top1 = sum(r == 1 for r in ranks)
    top3 = sum(r is not None and r <= 3 for r in ranks)
    return {
        "incidents": n,
        "top1": top1,
        "top1_ci95": [round(v, 3) for v in wilson(top1, n)],
        "top3": top3,
        "top3_ci95": [round(v, 3) for v in wilson(top3, n)],
        "mrr": round(sum(1 / r for r in ranks if r) / n, 3),
        "absent": sum(r is None for r in ranks),
    }


def summarize(outcomes: Sequence[Outcome]) -> dict[str, object]:
    """Ranking quality per ranker (all incidents, and the walk by group and kind), healthy
    runs with a hypothesis, the Explain verdict per group, and engine time."""
    result: dict[str, object] = {}
    incidents = [o for o in outcomes if o.group != "healthy"]
    if incidents:
        result["rankers"] = {
            name: ranking_quality([o.ranks[name] for o in incidents]) for name in RANKERS
        }
        top1_by: dict[str, str] = {}
        for key in sorted({o.group for o in incidents}) + sorted({o.kind or "" for o in incidents}):
            rows = [o for o in incidents if key in (o.group, o.kind)]
            top1_by[key] = f"{sum(o.ranks['walk'] == 1 for o in rows)}/{len(rows)}"
        for key, traced in (("cause traced", True), ("cause untraced", False)):
            rows = [o for o in incidents if o.cause_traced is traced]
            if rows and any(not o.cause_traced for o in incidents):
                top1_by[key] = f"{sum(o.ranks['walk'] == 1 for o in rows)}/{len(rows)}"
        result["walk_top1_by"] = top1_by
        missed = Counter(
            f"{o.kind} {o.service} -> {o.top or 'nothing'}"
            for o in incidents
            if o.ranks["walk"] != 1
        )
        result["walk_missed"] = dict(sorted(missed.items()))
    healthy = [o for o in outcomes if o.group == "healthy"]
    if healthy:
        flagged = sum(o.top is not None for o in healthy)
        result["healthy"] = {
            "runs": len(healthy),
            "with_hypothesis": flagged,
            "with_hypothesis_ci95": [round(v, 3) for v in wilson(flagged, len(healthy))],
        }
    result["verdict"] = verdicts(outcomes)
    times = sorted(o.engine_s for o in outcomes)
    per_10k = sorted(o.engine_s * 10_000 / max(o.spans, 1) for o in outcomes)
    if times:
        result["engine_ms_median"] = round(1000 * times[len(times) // 2], 1)
        result["engine_ms_per_10k_spans_median"] = round(1000 * per_10k[len(per_10k) // 2], 1)
    return result


def verdicts(outcomes: Sequence[Outcome]) -> dict[str, object]:
    """How often the verdict says ``incident``, ``weak`` or ``none``: on healthy runs, where
    ``incident`` is a false alarm, and on incidents, where it is right. Incidents whose cause
    was ranked but whose verdict is not ``incident`` are counted separately."""
    result: dict[str, object] = {}
    for name, rows in (("healthy", [o for o in outcomes if o.group == "healthy"]),
                       ("incidents", [o for o in outcomes if o.group != "healthy"])):  # fmt: skip
        if rows:
            said = sum(o.verdict == "incident" for o in rows)
            result[name] = {
                **{status: sum(o.verdict == status for o in rows) for status in get_args(Status)},
                "incident_ci95": [round(v, 3) for v in wilson(said, len(rows))],
            }
    result["cause_ranked_but_not_incident"] = sum(
        o.group != "healthy" and o.ranks["walk"] is not None and o.verdict != "incident"
        for o in outcomes
    )
    return result

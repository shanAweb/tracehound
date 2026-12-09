# Investigate a Guard failure

Guard failed a change. This guide finds what got worse, where, and whether to trust it. The
examples use the failed comparison from [Guard a release](../user-guide/guard.md): payments-db's
own work takes 1.3 times as long in the candidate.

## 1. Start with the most likely cause

The text result names it first (`MOST LIKELY CAUSE`). In Python:

```python
import tracehound as th

result = th.guard("runs/pr_241/", "runs/main/")
cause = result.suspects[0]
print(cause.service, round(cause.share, 2), f"{len(result.suspects)} services worse")
for check in cause.regressions:
    runs = ", ".join(f"{v:.2f}" for v in check.baseline)
    print(f"  {check.signal:15s} {check.candidate:.2f} vs {runs}  change {check.change:+.2f}")
```

```{code-block} text
:caption: Output

payments-db 0.84 5 services worse
  self_time_ms    52.62 vs 40.12, 39.98, 40.14  change +0.31
  latency_p99_ms  83.86 vs 64.90, 63.47, 64.18  change +0.31
  latency_p50_ms  52.08 vs 39.81, 40.08, 39.92  change +0.30
  latency_p95_ms  75.17 vs 58.47, 57.65, 58.01  change +0.30
  utilization     0.40 vs 0.31, 0.30, 0.30  change +0.09
```

`change` is relative for latency, self time and throughput (`+0.31` = 31% worse) and absolute
for error rate and utilization (`+0.09` = 9 percentage points).

A slower service also slows every service that calls it, so several services usually fail
together. The blame walk ranks them so that the one explaining the others comes first: the
four callers of payments-db fail on latency only, and their share is small.

## 2. Read the kind of change

| What failed | What it means |
|---|---|
| **self time** | the service's own work is slower: look at its code, queries and configuration |
| latency, but not self time | something it calls is slower, possibly a service without spans |
| error rate | more requests fail: look at its errors in the candidate's traces or logs |
| throughput down | fewer requests got through: something upstream fails or rejects earlier |
| utilization up | it is busier for the same load: more work per request, or fewer workers |

## 3. Check it is not noise

Each line shows the baseline runs' values: a candidate far outside their spread, as above, is a
real change. Be careful when:

- **the change is near the minimum** (+5% latency, +1 point error rate) and `p_holm` is near
  `alpha` (0.05): record the candidate once more. Re-running until it passes defeats the test;
  one confirmation run is enough.
- **only one service fails, on one percentile**: tail percentiles are the noisiest signals.
- **the failure is in a service that calls several others in turn**, and your system's clocks
  are skewed: this is Guard's measured weak spot ([limitations](../explanation/limitations.md)).

## 4. Find the slower operation

Guard works per service. To see which operation of the service got slower, compare the
candidate's spans with a baseline run's, by span name:

```python
from statistics import median

from tracehound.graph import span_tree


def own_time_by_operation(folder: str, service: str) -> dict[str, float]:
    incident = th.load(folder)
    spans, tree = incident.spans, span_tree(incident.spans)
    mine = spans.service == service
    return {
        name: round(median(tree.self_ns[mine & (spans.name == name)].tolist()) / 1e6, 1)
        for name in sorted(set(spans.name[mine].tolist()))
    }


print(own_time_by_operation("runs/main/run1/", "payments-db"))
print(own_time_by_operation("runs/pr_241/", "payments-db"))
```

```{code-block} text
:caption: Output

{'UPDATE ledger': 40.1}
{'UPDATE ledger': 52.6}
```

The simulated payments-db has one operation; a real service lists each of its endpoints or
queries, and the one whose own time grew is where to look.

## 5. Decide

- **A real regression you did not intend**: fix it and push; the next run compares again.
- **A cost you accept**: merge it with the agreed label or approval
  ([accept a regression](guard-github-actions.md#accept-a-regression-on-purpose)). The target
  branch then becomes the new baseline.
- **A failure you think is wrong**: keep the run folders and `guard.json`, and check the
  baseline runs agree with each other ([check the baseline](baseline-runs.md#check-the-baseline-itself)).

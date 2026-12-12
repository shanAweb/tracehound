# Settings

Every default below was chosen by measurement, on simulated incidents not used to report results
([how quality is measured](../explanation/accuracy.md)), unless marked *not tuned*. Most users
never change them.

## Detection

`tracehound.detect.DetectConfig`, passed as `th.explain(incident, config)`:

| Setting | Default | Meaning |
|---|---|---|
| `baseline_fraction` | `1/3` | the first part of the recording that defines normal |
| `threshold` | `7.0` | minimum evidence for an anomaly; keeps each signal's false-alarm chance under 0.1% on Gaussian noise |
| `clip` | `4.0` | one point counts for at most this many noise units, so one wild sample cannot make an anomaly |
| `min_baseline_points` | `10` | fewer baseline points and the signal is skipped, not guessed at |
| `trace_signals` | `True` | also check each service's self time from traces; `False` uses metrics only |

```python
import tracehound as th
from tracehound.detect import DetectConfig

metrics_only = DetectConfig(trace_signals=False)
report = th.explain("incidents/payments_latency/", metrics_only)
```

**Minimum effects** (`tracehound.detect.signals.MIN_EFFECT`): a change must also be big enough to
matter, whatever its evidence.

| Signal | Smallest change reported |
|---|---|
| latency p50 / p95 / p99, self time | +10% |
| error rate | +1 percentage point |
| utilization | +5 percentage points |
| throughput | -20% |

How these were chosen: [How Detect finds an anomaly](../explanation/detection.md).

## Traces

| Setting | Default | Meaning |
|---|---|---|
| `MIN_CALLS` (`tracehound.graph.siblings`) | `10` | parent spans that made both calls before the relation between two sibling calls is used to align their clocks. *Not tuned:* simulated calls follow each other with no gap at all, so the relation is exact from the first call; on real traces, 10 keeps a relation seen only a few times from counting |

How clocks are aligned: [clock skew](../explanation/traces.md#clock-skew).

## Ranking

| Setting | Default | Meaning |
|---|---|---|
| `alpha` (`th.explain(..., alpha=...)`) | `0.85` | the blame walk's chance of moving on to a callee that explains the caller (PageRank's usual damping); 0.5 or 0.99 changed the measured ranking by at most 1 incident in 160 |
| `MIN_ORPHANS` (`tracehound.localize`) | `10` | spans with an unrecorded parent before an untraced service counts as their caller |

How the walk works: [How a root cause is ranked](../explanation/ranking.md).

## Verdict

| Setting | Default | Meaning |
|---|---|---|
| `CHANCE_EVIDENCE` (`tracehound.report`) | `8.5` | an episode whose strongest evidence is below this... |
| `CHANCE_SECONDS` (`tracehound.report`) | `30` | ...and none of whose anomalies lasts this long, could be chance |

The rule and its measured results: [Is it an incident at all?](../explanation/verdict.md).

## Guard

| Setting | Default | Meaning |
|---|---|---|
| `alpha` (`th.guard(..., alpha=...)`) | `0.05` | the chance that a run no worse than its baseline fails any check |
| `MIN_BASELINE_RUNS` | `3` | fewer baseline runs is an error; 5 did no better than 3 on the benchmark ([baseline runs](../how-to/baseline-runs.md)) |
| `MIN_CHANGE` (`tracehound.regression`) | latency, self time `+5%`; error rate `+1` point; utilization `+5` points; throughput `-20%` | the smallest change that fails a build |
| error-rate window | 60 s | error rates are pooled per minute before taking the median |

How Guard decides: [How Guard decides](../explanation/guard-statistics.md).

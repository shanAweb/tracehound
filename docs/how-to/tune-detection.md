# Tune detection

The defaults were chosen by measurement, and every accuracy number in these docs uses them.
Change them only for a reason you can name, and check the effect on your own past incidents
([settings](../reference/settings.md#detection) lists them all).

Settings go in a `DetectConfig`, passed to `th.explain` (or to `tracehound.detect.detect`):

```python
import tracehound as th
from tracehound.detect import DetectConfig

strict = DetectConfig(threshold=10)
report = th.explain("incidents/payments_latency/", strict)
print(report.verdict.summary)
```

```{code-block} text
:caption: Output

payments-db is the most likely root cause (score 0.81)
```

## Fewer weak findings: raise the threshold

`threshold` is the evidence an anomaly needs (default 7). A higher one drops brief, borderline
changes, such as the 4-second error burst from [investigate an incident](investigate-incident.md),
and keeps large ones like the incident above:

```python
from tracehound.sim import Fault, System

burst = Fault("error", service="catalog", at="+5m", duration="4s", strength=0.3)
run = System.example("shop").run(duration="10m", rps=50, seed=3, faults=[burst])
folder = run.save("incidents/catalog_burst/")
for threshold in (7, 8.5, 10):
    report = th.explain(folder, DetectConfig(threshold=threshold))
    print(threshold, report.verdict.status, len(report.detection.anomalies), "anomalies")
```

```{code-block} text
:caption: Output

7 weak 2 anomalies
8.5 none 0 anomalies
10 none 0 anomalies
```

The cost is real incidents that are short or small. The verdict already sets brief, borderline
episodes apart as `weak evidence` without hiding them, so prefer reading the verdict to raising
the threshold.

## Metrics only: turn off trace signals

`DetectConfig(trace_signals=False)` checks metrics only, without each service's self time from
traces. Spans are still used for the call graph. It is faster (23 ms against 63 ms per incident)
but misses slowdowns in a service's own work: on the benchmark, regressions of x1.3 were found
in 25 of 46 runs instead of 44 ([detection](../explanation/detection.md)).

## A longer or shorter baseline

`baseline_fraction` (default 1/3) is the share of the recording that defines normal. With a long
quiet period before the incident, `0.5` uses more of it; when the incident starts early,
a smaller fraction keeps it out of the baseline. Each signal needs `min_baseline_points` (default
10) points in the baseline, or it is skipped and listed in the report's `detection.skipped`.
Only the default was measured.

## What cannot be tuned yet

The minimum change per signal (+10% latency, +1 point error rate, +5 points utilization, -20%
throughput) is fixed in this version. The ranking's `alpha` can be passed to `th.explain`, but
values from 0.5 to 0.99 changed the measured ranking by at most 1 incident in 160, so there is
little to gain.

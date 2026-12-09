# The pipeline step by step

`tracehound.explain` and `tracehound.guard` run everything for you. This page runs the stages
one at a time on a simulated incident, to show what each one produces: the simulator, `load`,
Detect, the call graph and Localize. Every output below is real, and checked in CI.

## Simulate a system, plant a fault, save the telemetry

```python
from tracehound.sim import Fault, System

system = System.example("shop")

# 1 request in 10 traced, metrics every second: the defaults
healthy = system.run(duration="10m", rps=50, seed=7)
print(healthy.n_requests, len(healthy.spans))
healthy.save("runs/shop_seed7/")  # meta.json, metrics.csv, traces.jsonl, ...

latency = Fault("latency", service="payments-db", at="+4m")
incident = system.run(duration="10m", rps=50, seed=7, faults=[latency])
incident.save("incidents/payments_latency/")  # ground_truth.json: the planted fault
```

```{code-block} text
:caption: Output

29721 15679
```

## Load an incident folder

`load()` reads and validates a folder in the [incident format](../reference/incident-format.md)
and returns an `Incident`. Metrics and spans are held as read-only numpy arrays, sorted, so the same
folder always loads the same way whatever the order of its lines.

```python
import tracehound as th

incident = th.load("incidents/payments_latency/")
print(incident)
```

```{code-block} text
:caption: Output

Incident(path='incidents/payments_latency', services=8, duration_s=600, series=48, spans=14764, planted_faults=1)
```

Metrics, spans and, for simulated runs, the ground truth:

```python
# Metrics: one Series per (service, metric)
p50 = incident.metrics["payments-db", "latency_p50_ms"]
p50.timestamps_ms, p50.values  # numpy int64 and float64 arrays, sorted by time

# Spans: one numpy array per field, sorted by (start_ns, span_id)
db = incident.spans.of_service("payments-db")
db.start_ns, db.duration_ns, db.error, db.parent_span_id  # "" parent: a root span

# Ground truth (simulated runs only; None otherwise)
print(incident.ground_truth.faults[0])
```

```{code-block} text
:caption: Output

PlantedFault(kind='latency', service='payments-db', start_ns=1767225840000000000, end_ns=1767226200000000000, params={'added_ms': 850.0})
```

| Object | What it holds |
|---|---|
| `Incident` | `meta`, `metrics`, `spans`, `ground_truth`, `path`, and `services` (every service seen) |
| `Meta` | `start_ns`, `end_ns`, `metric_interval_s`, `trace_sample_rate`, `source`, `duration_s` |
| `Metrics` | a read-only mapping `(service, metric) -> Series`, iterated in sorted order; `services`, `of_service(name)` |
| `Series` | `service`, `metric`, `timestamps_ms`, `values` |
| `Spans` | columns `trace_id`, `span_id`, `parent_span_id`, `service`, `name`, `start_ns`, `end_ns`, `error`; `duration_ns`, `services`, `of_service(name)`, `select(mask)` |
| `GroundTruth` | `seed` and `faults` (each a `PlantedFault`: `kind`, `service`, `start_ns`, `end_ns`, `params`) |

A folder that breaks the format fails with an `IncidentFormatError` naming the file, the line and
the reason, for example:

```text
tracehound.IncidentFormatError: incidents/bad/metrics.csv:17: value must be a number, got 'fast'
```

## Detect anomalies and when they began

```python
from tracehound.detect import detect

detection = detect(incident)  # the incident loaded above
print(len(detection.anomalies), detection.services)
```

```{code-block} text
:caption: Output

25 ('cart', 'checkout', 'frontend', 'payments', 'payments-db')
```

The anomalies of payments-db, with when each began (in seconds from the start of the recording):

```python
for a in detection.of_service("payments-db"):
    onset_s = (a.onset_ns - incident.meta.start_ns) / 1e9
    print(
        f"{a.signal:15s} {a.direction:4s} +{onset_s:.0f}s ",
        f"{a.baseline:.1f} -> {a.observed:.1f} ",
        f"shift {a.shift:.0f} sigma ",
        f"[{a.source}]",
    )
```

```{code-block} text
:caption: Output

self_time_ms    up   +239s  39.8 -> 881.3  shift 3 sigma  [traces]
latency_p50_ms  up   +240s  40.4 -> 895.0  shift 365 sigma  [metrics]
latency_p95_ms  up   +240s  57.5 -> 1250.0  shift 256 sigma  [metrics]
latency_p99_ms  up   +240s  63.9 -> 1322.1  shift 181 sigma  [metrics]
throughput_rps  down +240s  29.0 -> 15.0  shift 2 sigma  [metrics]
utilization     up   +240s  0.3 -> 1.0  shift 8 sigma  [metrics]
```

The fault was planted at +240 s. The self-time anomaly began between two spans at +239.2 s and
+241.2 s (`resolution_ns` holds the gap). Only payments-db's self time moved: its callers got
slower and failed, but not in their own work. In metrics, the cause shows by far the largest
shift: 365 sigma against 51 to 146 for its victims. Five services are flagged, and the three not
on the failing path (auth, catalog, catalog-db) are not. Telling the cause from its victims is
[Localize's job](#rank-the-root-cause). `detect(incident, DetectConfig(...))` changes the baseline
fraction, threshold or 4-sigma cap; `DetectConfig(trace_signals=False)` checks metrics only
([settings](../reference/settings.md#detection)).

## The call graph, and where each failure began

```python
from tracehound.graph import call_graph, span_tree

tree = span_tree(incident.spans)  # parent links, self time, why each span failed
graph = call_graph(incident.spans, tree)
print(graph.edges[:2])
print(graph.callers("payments-db"))
```

```{code-block} text
:caption: Output

(('cart', 'payments-db', 804), ('catalog', 'catalog-db', 2923))
('cart', 'payments')
```

Every edge carries the number of recorded calls. Why did cart's requests fail, and which service
did the timeouts come from?

```python
from collections import Counter

from tracehound.graph import Failure

spans = incident.spans
cart_failed = (spans.service == "cart") & spans.error
print(Counter(Failure(f).name for f in tree.failure[cart_failed]))
timed_out = cart_failed & (tree.failure == Failure.CALLEE_TIMEOUT)
print(sorted(set(spans.service[tree.culprit[timed_out]].tolist())))
```

```{code-block} text
:caption: Output

Counter({'CALLEE_TIMEOUT': 475, 'CALLEE_ERROR': 2, 'OWN': 1})
['payments-db']
```

`tree.culprit` holds the row of the child span responsible for a failure, or `NO_SPAN` (-1) when
the failure began in the span itself.

## Rank the root cause

```python
from tracehound.localize import localize

found = localize(incident, detection)  # the incident and detection from above
print(len(found.episodes), found.episodes[0].services)

for rank, h in enumerate(found.hypotheses[:3], 1):
    onset_s = (h.onset_ns - incident.meta.start_ns) / 1e9
    print(
        f"#{rank} {h.service:11s} score {h.score:.2f} ",
        f"onset +{onset_s:.1f}s ",
        f"victims {len(h.victims)} ",
        f"failed requests begun here {h.failures_began_here}/{h.failed_requests}",
    )
```

```{code-block} text
:caption: Output

1 ('cart', 'checkout', 'frontend', 'payments', 'payments-db')
#1 payments-db score 0.81  onset +239.2s  victims 4  failed requests begun here 479/486
#2 cart        score 0.06  onset +240.0s  victims 2  failed requests begun here 1/486
#3 checkout    score 0.06  onset +240.0s  victims 1  failed requests begun here 1/486
```

```python
print(found.hypotheses[0].victims, found.rank_of("payments-db"))
```

```{code-block} text
:caption: Output

('cart', 'checkout', 'frontend', 'payments') 1
```

All 25 anomalies form one episode. payments-db takes 0.81 of the blame. Its anomalies explain all
four anomalous services that call it, and 479 of the 486 failed requests in the recorded traces
began there. Every hypothesis also carries its own `anomalies`, the services it `starved` of
traffic, and its `episode`. `localize(incident, detection, tree=tree)` reuses a span tree you
already built (`detect` takes `tree=` too), which saves about 30 ms per incident.

## The same incident in messier telemetry

Clocks 10 ms apart, parallel calls, auth untraced, and worker pools that queue
([realism knobs](simulator.md#realism-knobs)):

```python
import tracehound as th
from tracehound.detect import detect
from tracehound.localize import localize
from tracehound.sim import Fault, Realism, System

messy = Realism(
    clock_skew_ms=10,
    parallel_calls=True,
    untraced=("auth",),
    queueing=True,
)
latency = Fault("latency", service="payments-db", at="+4m")
run = System.example("shop").run(
    duration="10m",
    rps=50,
    seed=7,
    faults=[latency],
    realism=messy,
)
incident = th.load(run.save("incidents/payments_latency_messy/"))
found = localize(incident, detect(incident))
for rank, h in enumerate(found.hypotheses[:3], 1):
    print(
        f"#{rank} {h.service:11s} score {h.score:.2f} ",
        f"victims {len(h.victims)} ",
        f"failed requests begun here {h.failures_began_here}/{h.failed_requests}",
    )
```

```{code-block} text
:caption: Output

#1 payments-db score 0.80  victims 4  failed requests begun here 73/512
#2 payments    score 0.06  victims 2  failed requests begun here 75/512
#3 checkout    score 0.05  victims 1  failed requests begun here 0/512
```

The ranking holds, but the failure-origin evidence gets muddier. cart has only 2 workers, and
with payments-db holding them for up to 500 ms, cart's queue overflows: 358 of the failed
requests now begin with cart rejecting them itself, against 73 timing out on payments-db.

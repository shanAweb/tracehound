# 10 minutes to Tracehound

A guided tour for new users: make an incident, explain it, question the result, try harder
cases, and check a release. Everything runs on your laptop with the built-in simulator, so no
production system is needed. Run the blocks in order in one Python session (or a notebook).

```bash
pip install --pre tracehound
```

## 1. Make an incident

The simulator runs an 8-service web shop and records its metrics and traces. Plant a fault,
payments-db slowing down 4 minutes in, and save the recording as an
[incident folder](../reference/incident-format.md), the format Tracehound reads:

```python
from tracehound.sim import Fault, System

shop = System.example("shop")
slow_db = Fault("latency", service="payments-db", at="+4m")
run = shop.run(duration="10m", rps=50, seed=7, faults=[slow_db])
folder = run.save("incidents/slow_db/")
print(run.n_requests, "requests,", len(run.spans), "spans recorded")
```

```{code-block} text
:caption: Output

29915 requests, 14764 spans recorded
```

## 2. Explain it

```python
import tracehound as th

report = th.explain(folder)
print(report.top(2))
```

```{code-block} text
:caption: Output

INCIDENT  incidents/slow_db
RECORDED  2026-01-01 00:00:00 to 00:10:00 UTC (600 s), 8 services, 48 metric series, 14764 spans
VERDICT   incident: payments-db is the most likely root cause (score 0.81)
          episode 1: 5 anomalous services over 361 s; strongest evidence 44.2

EPISODES  1
  1  00:03:59 to 00:10:00 (361 s)  share 1.00  payments-db, cart, checkout, payments, frontend

#1 payments-db  score 0.81  <- ROOT CAUSE
   onset 00:03:59, earliest in episode | self time 40 -> 881 ms (+4 more)
   explains 4 of 4 other anomalous services: cart, checkout, frontend, payments
   479 of 486 failed requests began here
#2 cart         score 0.06  likely victim of payments-db
   onset 00:04:00 | error rate 0.39% -> 100% (+4 more)
   explains 2 of 4 other anomalous services: checkout, frontend
   traffic cut off: payments, payments-db
   1 of 486 failed requests began here
(+3 more causes not shown; the JSON report lists every one)
```

Read it from the top: the **verdict** says there is an incident, the **episode** is the 6
minutes in which five services misbehaved together, and the **causes** are ranked. payments-db
started first, its own work got slower (`self time`), it explains all four other anomalous
services, and nearly every failed request began there. cart is slow only because it waits on
payments-db, so it is marked as its victim. [Explain an incident](../user-guide/explain.md)
describes every line.

## 3. Question the result

Everything in the text is also in Python objects:

```python
top = report.causes[0]
print(report.verdict.status, top.service, top.role, round(top.hypothesis.score, 2))
print("victims:", top.hypothesis.victims)
for anomaly in top.anomalies[:3]:
    print(f"  {anomaly.signal}: {anomaly.baseline:.1f} -> {anomaly.observed:.1f}")
```

```{code-block} text
:caption: Output

incident payments-db root cause 0.81
victims: ('cart', 'checkout', 'frontend', 'payments')
  self_time_ms: 39.8 -> 881.3
  latency_p95_ms: 57.5 -> 1250.0
  latency_p50_ms: 40.4 -> 895.0
```

The simulator wrote down what it planted, so you can check the answer:

```python
incident = th.load(folder)
planted = incident.ground_truth.faults[0]
print(planted.kind, planted.service, "| ranked", report.localization.rank_of(planted.service))
```

```{code-block} text
:caption: Output

latency payments-db | ranked 1
```

## 4. A harder case

Real telemetry is messier: clocks disagree, calls run in parallel, some services have no spans,
busy services queue. Turn all of that on, and plant a different fault, errors in catalog:

```python
from tracehound.sim import Realism

messy = Realism(
    clock_skew_ms=10,
    parallel_calls=True,
    untraced=("auth",),
    queueing=True,
)
errors = Fault("error", service="catalog", at="+5m")
run = shop.run(duration="10m", rps=50, seed=11, faults=[errors], realism=messy)
report = th.explain(run.save("incidents/catalog_errors/"))
print(report.top(1))
```

```{code-block} text
:caption: Output

INCIDENT  incidents/catalog_errors
RECORDED  2026-01-01 00:00:00 to 00:10:00 UTC (600 s), 8 services, 48 metric series, 13088 spans
VERDICT   incident: catalog is the most likely root cause (score 0.93)
          episode 1: 2 anomalous services over 300 s; strongest evidence 37.8
UNTRACED  auth (metrics only: callers unknown)

EPISODES  1
  1  00:05:00 to 00:10:00 (300 s)  share 1.00  catalog, frontend

#1 catalog  score 0.93  <- ROOT CAUSE
   onset 00:05:00, earliest in episode | error rate 0.17% -> 30%
   explains 1 of 1 other anomalous service: frontend
   traffic cut off: catalog-db
   464 of 468 failed requests began here
(+1 more cause not shown; the JSON report lists every one)
```

## 5. A quiet recording

A good root-cause tool also says when there is nothing to find:

```python
quiet = shop.run(duration="10m", rps=50, seed=1)
report = th.explain(quiet.save("incidents/quiet/"))
print(report.verdict.status, "|", report.verdict.summary)
```

```{code-block} text
:caption: Output

none | no anomaly, so nothing to blame
```

When a short, borderline blip is all there is, the verdict is `weak evidence` instead: the
suspects are listed as leads, but none is called the root cause
([investigate an incident](../how-to/investigate-incident.md)).

## 6. Check a release with Guard

Guard compares a load test of new code with load tests of the current version. Record three
baseline runs and one candidate in which payments-db's own work takes 1.3 times as long:

```python
for seed in (1, 2, 3):
    shop.run(duration="10m", rps=50, seed=seed).save(f"runs/main/run{seed}")
slower = Fault("regression", service="payments-db")
shop.run(duration="10m", rps=50, seed=9, faults=[slower]).save("runs/candidate")

result = th.guard("runs/candidate", "runs/main")
print(result.ok, "| most likely cause:", result.suspects[0].service)
print(len(result.regressions), "checks regressed, for example:", result.regressions[0].signal)
```

```{code-block} text
:caption: Output

False | most likely cause: payments-db
16 checks regressed, for example: self_time_ms
```

In CI, `tracehound guard runs/candidate runs/main` exits with status 1 on a regression
([run Guard in GitHub Actions](../how-to/guard-github-actions.md)).

## 7. Keep the results

```python
th.explain(folder).to_json("slow_db_report.json")
```

The JSON has every cause and every anomaly, with sorted keys, so the same incident always gives
the same file ([use the report in scripts](../how-to/use-report-json.md)). The same from a
shell:

```bash
tracehound explain incidents/slow_db/ --top 3 --json slow_db_report.json
```

## Where next

- **Your own data**: [convert OpenTelemetry traces and Prometheus metrics](../how-to/convert-otel-prometheus.md),
  after [choosing the recording window](../how-to/choose-window.md).
- **Your own architecture**: [test Tracehound on a model of your system](../how-to/simulate-your-system.md).
- **How it decides**: [how it works](../explanation/index.md), and its
  [known limitations](../explanation/limitations.md).

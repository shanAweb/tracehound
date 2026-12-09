# Investigate an incident

From "something broke" to "start looking here", with what to do for each verdict.

## 1. Get the data into a folder

1. [Choose the window](choose-window.md): at least as long before the incident as after it.
2. [Convert your telemetry](convert-otel-prometheus.md) into an incident folder, or write the
   [format](../reference/incident-format.md) directly.
3. [Check the folder](check-a-folder.md): `tracehound explain` stops at the first format error.

## 2. Run Explain and read the verdict first

```bash
tracehound explain incidents/checkout_outage/ --json report.json
```

The first line to read is `VERDICT`. It says whether there is anything to investigate at all,
before any ranking:

| Verdict | Meaning | Go to |
|---|---|---|
| `incident` | at least one change that chance does not explain | [step 3](#3-incident-start-with-the-root-cause) |
| `weak evidence` | only brief, borderline changes, as healthy systems show now and then | [weak evidence](#weak-evidence-check-before-acting) |
| `no incident` | nothing left its baseline | [no incident](#no-incident-but-you-know-something-broke) |

## 3. Incident: start with the root cause

The cause marked `ROOT CAUSE` is where to start. Before acting, check that its evidence lines
agree; in the example from [Explain an incident](../user-guide/explain.md):

```text
#1 payments-db  score 0.81  <- ROOT CAUSE
   onset 00:03:59, earliest in episode | self time 40 -> 881 ms (+4 more)
   explains 4 of 4 other anomalous services: cart, checkout, frontend, payments
   479 of 486 failed requests began here
```

- **Earliest in episode**: its trouble started first. This supports the ranking but is not
  required: an onset is only as precise as the metric interval.
- **Explains N of M**: the anomalous services that call it, directly or through others. The
  higher the share, the more of the incident it accounts for.
- **Its strongest change**: `self time` means its own work got slower, not something it calls.
- **Failed requests began here**: in the recorded traces, where each failure started.

When these agree, as here, the services listed as `likely victim of payments-db` need no
separate investigation. When they disagree (for example, the top cause explains 1 of 4 services
and the second explains 3), look at both: the [ranking](../explanation/ranking.md) weighs
evidence, duration and position in the call graph, and the evidence lines show each part.

**If there are several episodes**, the `EPISODES` list shows each one's time window and share of
the blame. Unrelated problems in one window appear as separate episodes, each with its own
suspects.

## Weak evidence: check before acting

A brief, borderline change, such as this 4-second error burst in catalog:

```python
import tracehound as th
from tracehound.sim import Fault, System

burst = Fault("error", service="catalog", at="+5m", duration="4s", strength=0.3)
run = System.example("shop").run(duration="10m", rps=50, seed=3, faults=[burst])
report = th.explain(run.save("incidents/catalog_burst/"))
print(report.top(1))
```

```{code-block} text
:caption: Output

INCIDENT  incidents/catalog_burst
RECORDED  2026-01-01 00:00:00 to 00:10:00 UTC (600 s), 8 services, 48 metric series, 16371 spans
VERDICT   weak evidence: nothing a healthy system does not also show now and then by chance
          every episode is brief and borderline: evidence under 8.5, no anomaly lasting 30 s
          episode 1: catalog error rate 0.21% -> 26% for 4 s, evidence 7.9

EPISODES  1
  1  00:05:00 to 00:05:04 (4 s)  share 1.00  catalog, frontend  (brief and borderline: could be chance)

#1 catalog  score 0.93  suspect
   onset 00:05:00, earliest in episode | error rate 0.21% -> 26%
   explains 1 of 1 other anomalous service: frontend
   4 of 4 failed requests began here
(+1 more cause not shown; the JSON report lists every one)
```

Here the burst was planted, but bursts like it also appear in healthy runs: on the simulator,
2 in 100 healthy runs show one, and 9 in 100 with every realism effect on
([how often](../explanation/verdict.md)). So the suspects are listed, but none is called the
root cause. Then:

- **If users saw no problem**, there is likely nothing to fix.
- **If they did**, the recording may not show it well: check the window, that the affected
  services are in the data, and that traces are present. The episode's time and suspects are
  still the best place to look.

## No incident, but you know something broke

`no anomaly, so nothing to blame` means every signal stayed within its normal range, or changed
by less than the minimum that counts ([settings](../reference/settings.md#detection)). The usual
reasons:

- **The window starts too late**: the trouble was already there during the baseline
  ([choose the window](choose-window.md)).
- **The broken service is not in the data**: a third-party API or a database with neither
  metrics nor spans cannot be blamed; its callers' latency should still move.
- **The change is too small**: under +10% latency, +1 point of error rate, +5 points of
  utilization, or -20% throughput.
- **The problem is in a signal that is not recorded**: Tracehound sees only what is in the
  folder.

## The top cause looks wrong

- **Is the real cause untraced?** The report marks a service without spans; its callers are
  inferred, and its time hides inside its caller's own time, which can make the caller look
  like the cause ([traces](../explanation/traces.md)).
- **Are service names consistent** between metrics and traces? A mismatch splits one service
  into two, each with half the evidence.
- **Is the cause outside the recorded services?** Then the top cause is the recorded service
  closest to it.
- **Read the next causes.** The JSON report lists every cause with all its anomalies
  ([use the JSON](use-report-json.md)).

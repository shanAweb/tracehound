# Explain an incident

Explain answers *"across everything that looks broken, what is the most likely root cause?"*
`th.explain` runs every stage on an [incident folder](../reference/incident-format.md) (or an
`Incident` from `th.load`) and returns a `Report`:

```python
import tracehound as th

report = th.explain("incidents/payments_latency/")
print(report.top(3))  # the first 3 causes; report.to_text() shows them all
report.to_json("report.json")  # every cause and every anomaly, as JSON
```

```{code-block} text
:caption: Output

INCIDENT  incidents/payments_latency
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
#3 checkout     score 0.06  likely victim of payments-db, cart
   onset 00:04:00 | error rate 0.61% -> 100% (+4 more)
   explains 1 of 4 other anomalous services: frontend
   traffic cut off: payments, payments-db
   1 of 486 failed requests began here
(+2 more causes not shown; the JSON report lists every one)
```

How to read it:
- **VERDICT** says whether the recording shows an incident at all: `incident`, `weak evidence`
  (only what a healthy system also shows now and then by chance) or `no incident` (nothing left
  its baseline). See [Is it an incident at all?](../explanation/verdict.md).
- **EPISODES** are groups of overlapping anomalies, each with its time window, its share of the
  blame and its suspects. A brief, borderline episode is marked *could be chance*.
- **Each cause** has a role. `ROOT CAUSE` is the best-ranked suspect from an episode that cannot
  be chance. `likely victim of X` means X ranks higher in the same episode and explains it: X is
  anomalous and it calls X, directly or through other anomalous services. Anything else is a
  `suspect`.
- **Evidence lines:** when its first anomaly began (and whether that was the episode's first),
  its strongest change (the signal with the most evidence; `+4 more` counts its other anomalous
  signals), how many of the episode's other anomalous services it explains, services whose
  traffic it cut off, and how many failed requests in the recorded traces began in it. For a
  service with no spans, the report says that its victims, and the failures it caused, cannot
  be traced.

## From the command line

The same report, with the JSON written next to it:

```bash
tracehound explain incidents/payments_latency/ --top 3 --json report.json
```

`tracehound demo` simulates an incident, explains it and checks the answer against the planted
cause; `python -m tracehound` is the same command as `tracehound`. All options are in the
[command-line reference](../reference/cli.md).

`tracehound demo` takes about 3 seconds. It runs the 8-service shop for 10 simulated minutes
with a latency fault planted in payments-db (`--kind` and `--service` pick another fault,
`--save DIR` keeps the folder), prints the report, then the planted cause and its rank. It
exits with status 1 if the planted cause is not ranked first.

## Learn more

- [Is it an incident at all?](../explanation/verdict.md): the verdict, and how well it works.
- [How a root cause is ranked](../explanation/ranking.md): what the score and the roles mean.
- [Explain report JSON](../reference/report-json.md): every field of `report.to_json()`.
- [Settings](../reference/settings.md): what can be tuned, and the defaults.
- How-to: [investigate an incident](../how-to/investigate-incident.md),
  [use the report in scripts](../how-to/use-report-json.md),
  [convert OpenTelemetry and Prometheus data](../how-to/convert-otel-prometheus.md).

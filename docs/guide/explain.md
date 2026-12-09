# The Explain report

`th.explain` runs every stage on an incident folder (or an `Incident` from `th.load`) and
returns a `Report`:

```python
import tracehound as th

report = th.explain("incidents/payments_latency/")
print(report.top(3))  # the text summary with the first 3 causes; report.to_text() has them all
report.to_json("report.json")  # every cause and every anomaly, as JSON
```

```text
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
  its baseline). See [below](#is-it-an-incident-at-all).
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

**From the command line**, the same report:

```bash
tracehound explain incidents/payments_latency/ --top 3 --json report.json
tracehound demo        # simulate an incident, explain it, and check against the planted cause
python -m tracehound   # the same command
```

`tracehound demo` takes about 3 seconds. It runs the 8-service shop for 10 simulated minutes
with a latency fault planted in payments-db (`--kind` and `--service` pick another fault,
`--save DIR` keeps the folder), prints the report, then the planted cause and its rank. It
exits with status 1 if the planted cause is not ranked first.

## Is it an incident at all?

A healthy system still shows a short, borderline anomaly now and then. Detect accepts a signal
at evidence 7, which keeps each signal's false-alarm chance under 0.1%, but an incident has about
56 signals, and real telemetry is heavier-tailed than Gaussian. Noise crosses the threshold the
way a lucky streak does: *briefly and barely*. A shift that lasts, or one that clears the
threshold by a wide margin, is not what noise produces. So an episode **could be chance** when
its strongest anomaly has evidence under 8.5 and none of its anomalies lasts 30 s (seconds, not
data points: at 15 s metrics one point already lasts 15 s). The verdict is:

- `weak evidence` when every episode could be chance. The causes are still listed, as leads;
- `no incident` when there is nothing to blame (no anomaly, or only traffic drops);
- `incident` otherwise, and `ROOT CAUSE` marks the best suspect from an episode that cannot be
  chance.

**Chosen on dev seeds.** Over 900 healthy runs and 1,440 incidents (nine realism settings and
both metric intervals), the 21 healthy runs that got a hypothesis all had evidence 8.1 or less
and lasted 16 s or less, so all became `weak evidence`; the limits of 8.5 and 30 s leave a
margin over those, they were not fitted. No incident whose cause was found became anything but
`incident`. Two simpler rules were rejected there: a threshold on the summed strength, or on the
evidence alone, mistakes the fewer points of 15 s metrics for chance (with every knob on at
15 s, a strength threshold just above the healthy maximum turned 5 missed incidents into 12; with
clean 15 s metrics, 39 of 160 real incidents have their strongest evidence under 10).

**Measured on held-out test seeds** (run once, on the final code; 100 healthy runs and 160
incidents per setting, 1 s metrics unless noted):

| Setting | Healthy runs with a hypothesis | ... called an incident | Incidents called an incident | Incidents whose cause was ranked, not called one |
|---|---|---|---|---|
| clean | 2 | 0 | 160 | 0 |
| skew | 2 | 0 | 160 | 0 |
| parallel | 4 | 1 | 160 | 0 |
| untraced | 2 | 0 | 157 (3 with nothing found) | 0 |
| queueing | 7 | 1 | 157 (3 with nothing found) | 0 |
| unrelated | 2 | 0 | 160 | 0 |
| all | 9 | 2 [0.006, 0.07] | 159 (1 with nothing found) | 0 |
| clean, 15 s | 0 | 0 | 160 | 0 |
| all, 15 s | 0 | 0 | 157 (3 with nothing found) | 0 |

So 24 of the 28 healthy test runs with a hypothesis are rightly called `weak evidence`, and no
incident whose cause was found is called anything but an incident. The verdict is not perfect:
**4 healthy test runs are still called an incident** (none of 900 on dev). One is a 9 s burst of
catalog errors (0.1% -> 2.1%) at evidence 8.74, just over the 8.5 limit; it is the same healthy
run with parallel calls and with every knob on. The other two are slight tail-latency rises
under queueing (+10% and +11% in p95 or p99) that lasted 44 and 47 s at evidence 7.1 and 7.2:
the heavy upper tail described in [accuracy per realism setting](../accuracy/realism.md), now
producing longer streaks than any seen on dev. They were not tuned away on test seeds. The fix
belongs in Detect's handling of tail percentiles under queueing, and is still open.

## The JSON record

`report.to_json()` holds everything the text summarizes, with sorted keys, numbers rounded to 4
decimals (evidence and shift to 2) and a trailing newline. Its layout is versioned
(`"format": "tracehound.report", "version": 1`):

| Key | What it holds |
|---|---|
| `incident` | the folder, the recording window, services, how many metric series and spans, services without spans (`untraced`) |
| `verdict` | `status` (`incident`, `weak` or `none`), `summary` and `reasons` |
| `episodes` | each episode's window, `share` of the blame, `services`, `suspects` in rank order, number of `anomalies`, and `could_be_chance` |
| `causes` | every hypothesis in rank order: `service`, `score`, `role`, `victim_of`, `episode`, `traced`, `onset`, `earliest_in_episode`, `victims`, `other_suspects`, `starved`, `failed_requests`, and all its `anomalies` (signal, direction, source, onset, end, baseline, observed, shift in sigma, evidence) |
| `graph` | recorded call edges with their call counts, and the edges assumed for untraced services |
| `detection` | the end of the baseline window, how many signals were checked and skipped, and the detector settings |

Every time appears as `{"time": "2026-01-01T00:03:59.185Z", "s": 239.185}`: ISO 8601 UTC, and
seconds since the recording began.

**Same input, same bytes.** Five incidents (a clean cascade, two episodes, messy telemetry with an
untraced root cause, a chance burst, a quiet run) are kept as golden text and JSON files and
compared byte for byte in CI, on Linux and macOS with Python 3.12 to 3.14. Three processes with
different hash seeds write identical bytes. Times are computed with integers and numbers are
rounded before they are written, never formatted from raw floats.

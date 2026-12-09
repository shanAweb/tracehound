# Glossary

```{glossary}
anomaly
  A signal of one service that moved in its bad direction (latency up, throughput down, ...) for
  a stretch of time, by enough evidence and by a big enough change. Has an onset, an end, a
  baseline level and an observed level.

baseline
  In Explain: the first third of a recording, which defines each signal's normal level. In
  Guard: the load-test runs of the known-good version that the candidate is compared with.

baseline run
  One load test of the current version, recorded as an incident folder. Guard needs at least 3.

callee, caller
  In a call from service A to service B, A is the caller and B the callee. A fault travels from
  callee to caller, so blame travels the other way.

candidate
  The load-test run of the new version that Guard checks.

episode
  Anomalies whose active periods overlap, directly or through a chain of others. A fault and its
  victims form one episode; an unrelated burst elsewhere in time forms its own.

evidence
  How sure Detect is that a signal moved: a scan statistic, in noise units. An anomaly needs at
  least 7.

incident folder
  The input format: `meta.json`, `metrics.csv` and `traces.jsonl`, plus `ground_truth.json` for
  simulated runs. See [the format](incident-format.md).

realism knob
  A simulator setting that adds an effect of real systems: clock skew, parallel calls, an
  untraced service, queueing, or unrelated glitches.

root cause
  In a report, the best-ranked suspect from an episode that cannot be chance.

score
  A hypothesis's share of the blame. All scores of a report sum to 1. Not a probability.

self time
  A span's duration minus the time covered by its child spans: the service's own work. It rises
  in the service that got slower, not in its callers.

strength
  How strongly a service is suspected: the evidence of its strongest anomaly times the square
  root of how many seconds it was anomalous.

suspect
  A service with an anomaly that is not a traffic drop, in some episode.

traffic drop, starved
  Throughput falling because a caller stopped calling, for example after failing early. Never
  blamed on the service itself; listed as *starved* under the cause.

untraced service
  A service that reports metrics but no spans. Its callees are inferred from spans whose parent
  was never recorded.

verdict
  Whether the recording shows an incident at all: `incident`, `weak` evidence (only what chance
  often produces) or `none`.

victim
  An anomalous service that calls the suspect, directly or through other anomalous callers: its
  trouble is explained by the suspect.
```

# Tracehound

**An offline, dependency-graph root-cause engine for distributed systems.**
Tracehound reads recorded metrics and traces, ranks the most likely root cause with the evidence
behind it, and catches performance regressions before they ship. Pure Python, no model download,
no API key, benchmarked on a built-in fault simulator.

[![CI](https://github.com/shanAweb/tracehound/actions/workflows/ci.yml/badge.svg)](https://github.com/shanAweb/tracehound/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> **Status: pre-alpha. Steps 1-6 of the roadmap are done: project skeleton, CI, a
> fault-injection simulator that produces labelled incidents (with realism knobs: clock skew,
> parallel calls, untraced services, queueing), `tracehound.load()`, which reads and validates an
> incident folder, anomaly detection with onset times (in metrics, and in each service's self
> time from traces), the service call graph with where each failure began, root-cause ranking
> hardened against messy telemetry, and `tracehound.explain()`: a deterministic text and JSON
> report with a verdict on whether there is an incident at all, and `tracehound.guard()`:
> whether a load test of new code is measurably worse than baseline runs, and which service.
> `tracehound demo` shows Explain finding a planted cause. Everything is measured on held-out
> runs, with and without realism. With every realism knob on, ranking meets all three of the
> spec's accuracy targets with 95% confidence. Guard meets its targets on clean, parallel,
> queueing, glitchy and partly untraced runs; under clock skew its recall falls short.**
> Tracehound is being built in small, tested, separately-committed steps. Anything marked
> *planned* below does not work yet. The [Roadmap](#roadmap) shows exactly what exists today.

---

## Contents

1. [Why Tracehound](#why-tracehound)
2. [The three modes](#the-three-modes)
3. [How it works](#how-it-works)
4. [The built-in simulator](#the-built-in-simulator)
5. [Usage](#usage)
6. [Input format: the incident folder](#input-format-the-incident-folder)
7. [How quality is measured](#how-quality-is-measured)
8. [Installation](#installation)
9. [Development](#development)
10. [Project layout](#project-layout)
11. [Roadmap](#roadmap)
12. [Out of scope for v0](#out-of-scope-for-v0)
13. [License](#license)

---

## Why Tracehound

When a distributed system misbehaves, symptoms appear everywhere at once: a dozen services report
errors and high latency within seconds. The on-call engineer then plays detective: which service is
the **cause**, and which are just **victims** of it?

```text
checkout     error rate   0.00 -> 0.34    from 14:02:11   victim
cart         error rate   0.00 -> 0.29    from 14:02:09   victim
payments-db  latency      40ms -> 900ms   from 14:02:03   ROOT CAUSE: earliest, and the others call into it
```

Noticing that a number looks wrong (anomaly detection) is a solved, crowded problem. Tracehound's
contribution is the step after it, **causal localization**: it rebuilds the service dependency
graph from traces and ranks which anomalous service best explains all the others.

What makes it easy to adopt:

| Property | What it means for you |
|---|---|
| **Offline-first** | Works on recorded telemetry in a folder. No Kubernetes, agents or infrastructure. |
| **No model, no key** | Classic statistics + graph algorithms, computed in-process. Nothing to download. |
| **A library, not a SaaS** | `import tracehound` inside CI, a notebook, or your own tooling. |
| **Explains itself** | Every ranked cause carries its evidence: timing, magnitude, which victims it explains. |
| **Deterministic** | Same input -> byte-identical report, every run. |
| **Honest numbers** | Accuracy is measured on incidents with known causes and reported with confidence intervals, false alarms included. |

## The three modes

One engine, exposed at three moments in a system's life. The modes differ only in what they
compare against and what they emit.

| Mode | When | Question it answers | Version |
|---|---|---|---|
| **Guard** | Before you ship (CI / load test) | "Did my change make it measurably worse than the known-good baseline?" | v0 |
| **Explain** | After it breaks (post-incident) | "Across everything that looks broken, what is the most likely root cause?" | v0 |
| **Watch** | While it runs (early warning) | "Is a visible trend heading for a limit, and how long until it hits?" | v1 |

Watch only extrapolates trends that are already visible (for example, a connection pool filling
up). It never claims to predict incidents with unknown causes.

## How it works

All modes run the same five-stage pipeline. Each stage is its own subpackage and is tested on its own.

```text
incident folder --> 1 Ingest --> 2 Detect --> 3 Correlate --> 4 Localize --> 5 Report
(metrics + traces)  typed data   anomalies +   one incident    ranked causes   JSON + text
                                 onset times   time window     + evidence
```

| Stage | Does | Technique (no model, no key) |
|---|---|---|
| 1 Ingest | Reads and validates metrics and trace spans into typed, columnar data | stdlib `csv`/`json` + numpy |
| 2 Detect | Compares each signal with its own baseline and finds the stretch of time in which it moved away from normal: **when** it began, when it ended, how far it moved. Signals are the metrics plus each service's self time from traces | robust baseline (median/MAD) or rank-based normal scores + scan statistic + minimum effect size ([details](#how-detect-finds-an-anomaly-and-its-onset)) |
| 3 Correlate | Groups anomalies whose active periods overlap into episodes: a fault and its victims stay together, an unrelated burst does not | interval overlap (sweep line) |
| 4 Localize | Builds the service graph from traces, ranks each episode's suspects, and lists the evidence: victims explained, traffic starved, failed requests that began there | span tree + networkx + a blame walk that generalizes personalized PageRank ([details](#how-a-root-cause-is-ranked)) |
| 5 Report | Says whether there is an incident at all, and emits the ranked causes with their roles (root cause, likely victim, suspect) and evidence | brief-and-borderline test for chance + deterministic JSON and text renderers ([details](#works-today-the-explain-report)) |

### How a root cause is ranked

1. **Group the anomalies into episodes (Correlate).** Anomalies whose active periods overlap,
   directly or through a chain of others, form one episode. A fault and its victims overlap: the
   cause stays anomalous while its callers degrade, even when a slow leak takes minutes to reach
   them. An unrelated burst before or after becomes an episode of its own.
2. **Build the call graph** from traces: a span whose parent belongs to another service is one
   call, `caller -> callee`. A service that reports metrics but no spans (*untraced*) still
   gets edges: its callees are the spans that name a parent that was never recorded, and since
   its callers cannot be recovered, every traced service that it does not itself call (directly
   or through others) may be one ([details](#untraced-services)).
3. **Pick the suspects.** Every service with an anomaly in the episode is a suspect, except for
   a traffic drop: a service whose callers stopped calling it (for example, after failing early)
   is *starved*, not broken. A suspect's **strength** is the evidence of its strongest anomaly x
   the square root of how many seconds it was anomalous. Evidence says how *sure* Detect is;
   for a short shift it grows like size x the square root of length, so this product grows like
   size x duration, which says how *much* went wrong. A 5 s burst of failures no longer
   outweighs a slowdown that lasts minutes.
4. **Walk the blame.** Faults travel from callee to caller, so blame travels from caller to
   callee. A walker starts at a suspect (chosen in proportion to strength) and asks whether its
   anomalous callees explain it. They explain only the time they were anomalous too, so it moves
   on with probability 0.85 x the share of the suspect's anomalous time they cover (to one of
   them, in proportion to strength x overlap), and otherwise stops and blames the suspect. Its
   stopping places, over all starts, are the episode's shares of blame. Blame therefore collects
   where a chain of anomalous callers ends, at the service that explains the others, while a
   callee that was anomalous for 4 s of its caller's 200 s explains only those 4 s. When
   callees cover their callers completely, this is exactly a personalized PageRank with restart
   probability 0.15.
5. **Score and rank.** `score` = the episode's share of all the strength x the service's share
   within its episode. Scores sum to 1 over all hypotheses. A score is a share of blame, not a
   probability.
6. **Show the evidence.** Each hypothesis lists its own anomalies, its *victims* (anomalous
   callers it explains through a chain of anomalous callers), the services it *starved*, and how
   many failed requests in the recorded traces *began* in it (each failure followed from culprit
   to culprit, see [below](#signals-from-traces-self-time-and-where-failures-begin)).
   `Localization.untraced` lists the services without spans and `untraced_edges` the edges
   assumed for them.

The walk's direction is what makes it work. On the chain `checkout -> cart -> payments-db` with
all three anomalous, it gives payments-db 0.86, cart 0.09 and checkout 0.05. The same walk on the
reversed graph gives checkout 0.86, which blames the victim.

**Measured on held-out test seeds.** These seeds were never used to choose or tune anything. Each
run is a 10 min `shop` run at 50 rps with one random fault: 100 faults that last to the end and
60 that end. A cause counts as ranked at the position of the first hypothesis naming it; if
Detect never flagged it, it is a miss (reciprocal rank 0). Every number comes from
`python -m tracehound.bench.localization`, which scores the blame walk and two baselines on the
same anomalies. Brackets are 95% Wilson intervals.

| Ranker | Top-1, 1 s metrics | Top-3 | MRR | Top-1, 15 s metrics | MRR |
|---|---|---|---|---|---|
| **Blame walk** (shipped) | **160 / 160** [0.977, 1.00] | 160 / 160 | 1.000 | **160 / 160** [0.977, 1.00] | 1.000 |
| Earliest onset first (baseline) | 138 / 160 [0.80, 0.91] | 160 / 160 | 0.925 | 139 / 160 [0.81, 0.91] | 0.921 |
| Same walk, reversed graph (baseline) | 47 / 160 [0.23, 0.37] | 145 / 160 | 0.571 | 51 / 160 [0.25, 0.39] | 0.601 |
| Blame walk, metrics only (`--metrics-only`) | 139 / 160 [0.81, 0.91] | 139 / 160 | 0.869 | 139 / 160 [0.81, 0.91] | 0.869 |

What these numbers say, and their limits:
- **Direction is what matters.** The same walk on the reversed graph puts another service first
  in 113 of 160 incidents. Timing alone (earliest onset first) gets 138: on dev seeds the cause
  and its earliest anomalous caller began within 1 s of each other in 62 of 107 incidents, and a
  slow build-up can be dated after its victims.
- **The one miss of Step 4b is gone.** A saturation fault in frontend (the service every
  request enters) overlapped a 4 s error burst in auth (0.00 -> 0.02, evidence 7.9: the same kind
  of chance burst that flags 2 of 100 healthy runs). auth is a callee of frontend, and the walk
  then handed all of a caller's blame to any anomalous callee, so auth took 0.87 of the blame.
  It was not tuned away on test seeds: the same mechanism showed up on dev seeds once queueing
  and transient faults were switched on, and the fix (a callee explains only the time it was
  anomalous too, step 4 above) was chosen there. A unit test rebuilds the case: frontend now
  keeps 0.96 of the blame.
- **With metrics only, the 21 misses are all regressions** that no metric shows (see Detect).
  Every cause that Detect flagged was ranked first.
- **Healthy runs:** 2 of 100 get a hypothesis at 1 s (the two error bursts Detect flags), 0 of 100
  at 15 s. The Explain report calls such a lone, brief, borderline burst *weak evidence*, not an
  incident ([verdict](#is-it-an-incident-at-all)).
- **The score checks when, as well as who.** A hypothesis counts only if it blames the cause for
  an anomaly of its own fault: one active between one metric interval plus 5 s before the fault
  began and its end. Naming the right service for an unrelated burst at another time is a miss.
  On these clean runs the rule changes nothing (it matters once unrelated faults are added).
- **Time:** the whole engine (span tree, detect and localize) takes 68 ms per incident of about
  16,000 spans, or 42 ms per 10,000 spans, in one process (median of 30 dev incidents, best of 3
  each, on a quiet machine). Localize itself takes 7 ms of that. Clock alignment
  ([below](#clock-skew)) made the span tree about 8 ms slower: the Step 4c engine timed at 59 ms
  in the same session.

**Chosen by measurement on dev seeds, not by taste.** Each idea below was tried on the 160 dev
incidents at 1 s and at 15 s. It was kept only if it helped, and dropped if it did nothing or
did harm:

| Idea | Dev result | Decision |
|---|---|---|
| Group by onset time (a new episode after a 10 s gap), instead of by overlap | split 62 of 160 incidents into 2 to 9 episodes; at 15 s, Top-1 fell to 156/160 (10 s gap) or 158/160 (30 s gap) | overlap kept: it split only 2 incidents, both at a genuinely unrelated burst |
| Only follow an edge if the callee's anomaly began no later than the caller's (plus 0, 5 or 30 s) | at 1 s, no gain (1 incident lost with 0 s); at 15 s, 1 incident lost at every tolerance | dropped: a slow ramp's onset can be dated after its victims' (by up to 7 s at 1 s, 75 s at 15 s) |
| Strength = evidence, log(evidence) or 1 for every suspect | Top-1 160 / 160 / 158 of 160 at 1 s; evidence gave the widest lead over the runner-up (median 0.87 of the blame, against 0.86 and 0.85) | evidence |
| Keep blame at a service with a self-time anomaly (a self-loop) | no change | dropped: once callers queue (realism knob `queueing`), victims show self time too |
| Weight edges by where the caller's failures began | no change | not used for ranking; reported as evidence |
| Restart probability 0.5 to 0.01 (alpha 0.5 to 0.99) | no change; re-checked with Step 4d's walk in every realism setting: no change, except 1 more incident first with every knob on at alpha 0.5 | 0.15, PageRank's usual value |

**Step 4d: the fixes for messy telemetry, also chosen on dev seeds.** These were measured with
the [realism knobs](#realism-knobs) on, which is where the clean simulator's blind spots show.
Each kept idea is shown as *dev Top-1 of 160 without it -> with it, everything else in place*.
"Every knob" is the `all` setting. Rejected alternatives were measured at the stage where they
were tried.

| Idea | Dev result (blame walk Top-1 of 160) | Decision |
|---|---|---|
| Move children onto the parent's clock by the smallest offset that fits | skew 153 -> 160; every knob 144 -> 149. At 30 ms skew 142 -> 155, at 100 ms 140 -> 154 | kept |
| ... by the centre of the offsets that fit, instead | skew 158 (smallest: 160): centring one callee can push it into the next | dropped |
| A callee explains only the time it was anomalous too | queueing 148 -> 154, unrelated 153 -> 160, every knob 131 -> 149 | kept |
| ... with each callee's periods widened by 5 s | queueing 151 against 153 without widening, every knob 126 against 127 | dropped |
| The uncovered share stops the walker (blamed), instead of letting it stay and retry | every knob 148 -> 149, queueing 153 -> 154 | kept: with "stay", a callee covering 22% of its caller's anomaly took 0.53 of the blame against the caller's 0.35 |
| Strength = evidence x sqrt(seconds anomalous) | unrelated 140 -> 160, every knob 137 -> 149 | kept |
| ... x seconds, or x log(1 + seconds), or weighting whole episodes by duration | unrelated 160, 152, 155; every knob 142, 139, 138 (sqrt: 160 and 141 at that stage) | sqrt: as good as x seconds, and a gentler change |
| Edges for untraced services: callees from orphans, callers = any traced service it does not itself call | untraced 142 -> 156, every knob 141 -> 149 | kept |
| ... callers = the innermost recorded span that contains the orphan | parallel calls make other calls contain it too: every knob 145 against 148 | dropped |
| ... callers = any traced service, its own callees included | untraced 144, every knob 135 (against 156 and 148): blame circles back | dropped |

Together they change the cause's rank in no dev run on the clean simulator (1 s or 15 s) or
with parallel calls alone; only the order of lower-ranked suspects moves, in 4 to 6 of 260 runs.
They change how many healthy runs get a hypothesis in no setting.

**Why these numbers are too good.** In the plain simulator clocks agree, calls run one after
another, every service is traced and a slow callee never slows its caller's own work, so a fault
leaves a clean trail and the call graph is complete. The next section turns each of those
effects back on.

### How much realism costs: accuracy per knob

Each [realism knob](#realism-knobs) adds one effect of real systems to the same 160 held-out
incidents and 100 healthy runs; `all` adds every one. Metrics every 1 s, scored as above (the
cause must be blamed for an anomaly of its own fault). Brackets are 95% Wilson intervals. The
"Step 4c" column is the same engine before Step 4d hardened it against these effects; every
other column is today's engine.

| Setting | What it adds | Top-1, Step 4c | **Top-1 now** | Top-3 | MRR | Cause never flagged | Earliest onset, Top-1 | Reversed walk, Top-1 | Healthy runs with a hypothesis |
|---|---|---|---|---|---|---|---|---|---|
| clean | nothing | 159 | **160** [0.977, 1.00] | 160 | 1.000 | 0 | 138 | 47 | 2 / 100 |
| skew | each service's clock off by a fixed amount, normal with sd 10 ms | 153 | **160** [0.977, 1.00] | 160 | 1.000 | 0 | 137 | 47 | 2 / 100 |
| parallel | every service calls its dependencies at once | 159 | **160** [0.977, 1.00] | 160 | 1.000 | 0 | 140 | 53 | 4 / 100 |
| untraced | one service (not the entry) emits no spans, only metrics | 144 | **157** [0.95, 0.99] | 157 | 0.981 | 3 | 134 | 44 | 2 / 100 |
| queueing | worker pools; a request that would wait over 1 s is rejected | 151 | **157** [0.95, 0.99] | 157 | 0.981 | 3 | 131 | 44 | 7 / 100 |
| unrelated | a 2-10 s error burst or slowdown in another service | 132 | **159** [0.965, 0.999] | 160 | 0.997 | 0 | 77 | 47 | 2 / 100 |
| **all** | all of the above | 121 | **155 [0.93, 0.99]** | **156 [0.94, 0.99]** | **0.971** | 4 | 71 | 48 | 9 / 100 |

With 15 s metrics and every knob on, the walk scores the same Top-1 (155 [0.93, 0.99]), Top-3
156 and MRR 0.971, with no healthy run raising a hypothesis (0 / 100); on the plain simulator,
160 / 160. **With metrics only** and every knob on, it scores 142 [0.83, 0.93], Top-3 144 and
MRR 0.894. So in messy telemetry traces now add 13 incidents at Top-1, against 1 before Step 4d
(and 21 on the plain simulator).

**What broke, and what Step 4d changed.** Each mechanism was diagnosed on dev seeds and each fix
chosen there ([the dev numbers](#how-a-root-cause-is-ranked)); the test seeds above were run once,
on the final code.
- **Clock skew hid regressions in services that call others.** A child that seemed to stick out
  of its parent was clipped, padding the parent's self time (cart: 6.0 -> 33.9 ms in one dev
  run, so a 30% slowdown read as +3%). Children are now compared on the parent's clock
  ([clock skew](#clock-skew)): skew 153 -> 160, and with 30 or 100 ms of skew on dev seeds,
  142 -> 155 and 140 -> 154.
- **An untraced cause had no edges,** so a victim calling it kept the blame. Callees now come from
  orphan spans and callers from every traced service it does not itself call
  ([untraced services](#untraced-services)): untraced causes ranked first went from 3 of 16 to
  15 of 16 (traced: 142 of 144).
- **A transient elsewhere outranked a subtle incident,** because an episode's share of the blame
  was its share of the evidence, and a burst of failures is surer than a +30% slowdown. Strength
  now also counts how long a suspect was anomalous: regressions ranked first under `unrelated`
  went from 28 of 46 to 45 of 46.
- **A brief anomaly in a callee took a lasting caller's blame,** for example a starved callee's
  latency rising for 6 s from a handful of requests under queueing. A callee now explains only
  the time it was anomalous too: queueing 151 -> 157.
- **Parallel calls cost nothing**, before or after: self time counts overlapping children once.

**What still breaks.** Every miss left in the `all` row is a regression of +30% in a service's
own work (cart, checkout or frontend): 4 that Detect never flags and 1 ranked third.
- **Queue waits hide small regressions.** Waits sit inside spans and widen the spread of self
  time. In one dev run cart's median self time still rose 29%, but the mean normal score after
  the fault was 0.56 against 0.98 without queueing, so the evidence stayed under the threshold.
  That is a Detect limit, not a ranking one.
- **Untraced services blur regressions.** An untraced service's own regression shows only in
  metrics, and an untraced callee's time sits inside its caller's self time, where a small
  regression in the caller can drown.
- **Larger skew in a service that calls several others in turn.** Each callee's offset is
  estimated on its own, so checkout's calls can still overlap: at 30 and 100 ms of skew on dev
  seeds, all 5 and 6 remaining misses are checkout regressions.
- **Healthy runs get more hypotheses under queueing** (at 1 s, 7 of 100 with queueing and 9 with
  every knob on; with every knob on at 15 s, none). On dev seeds each is a short (0.6 to 16 s)
  burst just over the threshold (evidence 7.0 to 8.1), mostly in p95 or p99 latency. It is not
  autocorrelation (lag-1 autocorrelation is about 0) but a heavier upper tail: with every knob on,
  3.1% of healthy p95 points sit more than 3 sigma above normal, against 0.6% on the plain
  simulator and 0.13% for Gaussian noise. The fix belongs in Detect and is still open. The
  Explain report's verdict calls 24 of the 28 such healthy test runs *weak evidence*, not an
  incident ([verdict](#is-it-an-incident-at-all)). Guard is not affected: it compares whole-run
  medians, which a burst of a few seconds cannot move ([Guard](#works-today-guard-a-release)).

**Against the spec's targets, with every knob on:** Top-1 0.969 [0.929, 0.987] (target 0.75),
Top-3 0.975 [0.937, 0.990] (target 0.90), MRR 0.971 (target 0.80). Both intervals clear their
targets and the MRR is well above its own, so by this README's rule all three are **passed**. Both baselines are far behind
(earliest onset 71, reversed walk 48 of 160). One caveat stays: the same author wrote the
simulator, its knobs and the fixes, and the fixes were chosen on this simulator's dev seeds. These
numbers show robustness to *these* effects; real incident data remains the harder test.

### How Detect finds an anomaly and its onset

Detect runs on every metric series of every service, and on each service's self time from
traces ([below](#signals-from-traces-self-time-and-where-failures-begin)). It looks for *one
stretch of time* in which the signal moved away from normal in its bad direction. Latency, error rate and utilization
are bad when they rise; throughput is bad when it falls; any other metric is checked both ways.

1. **Learn normal.** The first third of the recording is the baseline. Normal level = median;
   noise = MAD x 1.4826. Both ignore outliers, so a fault that starts inside the baseline window
   can still be found. Error rates are mostly exact zeros, which makes MAD 0; for them, the mean
   and standard deviation are used instead.
2. **Standardize.** Each point becomes `z` = its distance from normal, in noise units. A point
   counts for at most 4 sigma, so a single wild sample cannot create an anomaly on its own.
3. **Find the strongest stretch.** Among all stretches of time `[start, end)`, find the one with
   the most evidence of a shift:

   `E = sum(z) / sqrt(L + L^2 * pi / (2 * n_base))`, where `L` is the stretch's length.

   This compares the stretch's average with the baseline median, and the second term accounts
   for the median being estimated from only `n_base` points. Both edges are found, so a fault
   that ends before the recording does is reported with its end. The search runs in O(n) per
   candidate shift size.
4. **Two tests.** The stretch is reported only if `E >= 7` *and* the change is large enough to
   matter:

   | Signal | Minimum change |
   |---|---|
   | latency | +10% |
   | error rate | +0.01 |
   | throughput | -20% |
   | utilization | +0.05 of capacity |
   | self time (from traces) | +10% |
   | other metrics | 10% either way |

   On pure Gaussian noise, 7 keeps the chance of a false alarm below 0.1% per signal, for any
   series length from 40 to 3,600 points. That was measured by simulation, not tuned on the
   benchmark.

Each `Anomaly` reports:
- `onset_ns`, `end_ns` and `resolution_ns`: the change began in `[onset_ns, onset_ns + resolution_ns)`;
- `baseline` and `observed`: the normal level and the median during the stretch;
- `shift`: in sigma;
- `evidence`;
- `source`: `"metrics"` or `"traces"`.

This design was chosen by measurement over CUSUM and over a single change-point test. CUSUM
dated large faults far too early. A single change-point test assumes one change, so it misses
faults that end.

**Measured on held-out test seeds.** These seeds were never used to choose or tune anything.
Each set has 100 healthy runs, 100 runs with a fault that lasts to the end, and 60 runs with a
fault that ends. Every run is a 10 min `shop` run at 50 rps. Each fault is a random kind in a
random service, starting at a random time. Every number comes from
`python -m tracehound.bench.detection`; brackets are 95% Wilson intervals.

| | 1 s metrics | 15 s metrics |
|---|---|---|
| Healthy runs with any anomaly (48 metric + 8 trace signals each) | 2 / 100 [0.6%, 7.0%] | 0 / 100 [0%, 3.7%] |
| Planted cause flagged, fault lasts to the end | 99 / 100 [0.95, 1.00] | 99 / 100 [0.95, 1.00] |
| ... with metrics only (`--metrics-only`) | 88 / 100 [0.80, 0.93] | 88 / 100 [0.80, 0.93] |
| Planted cause flagged, fault ends | 59 / 60 [0.91, 1.00] | 60 / 60 [0.94, 1.00] |
| ... with metrics only | 51 / 60 [0.74, 0.92] | 50 / 60 [0.72, 0.91] |
| ... flagged only through traces (lasting + ending) | 11 + 8 | 11 + 10 |
| ... latency / error / saturation faults | 34/34 · 37/37 · 43/43 | 34/34 · 36/37 · 43/43 |
| ... regression faults (x1.3) | 44 / 46 (metrics only: 25 / 46) | 46 / 46 (metrics only: 25 / 46) |
| Onset error, step faults (median, 90th pct of abs) | -0.4 s, 1.2 s | -5.4 s, 12.7 s |
| Onset lag, saturation ramps (median) | +34 s | +9 s |

What these numbers say, and their limits:
- **Self time finds the regressions that metrics cannot.** For a service that calls others
  (cart, checkout, frontend, payments), +30% of its *own* time is only +4% to +10% of its total
  latency, below the 10% minimum, so metrics missed 21 of 46. Self time does not include the
  callees, so it sees the full +30%.
- **The 2 misses at 1 s were found, but dated too early.** Both are regressions whose self-time
  episode was dated 7.0 s and 7.3 s before the fault, just outside the 6 s allowed at 1 s. A
  ~1 sigma shift per span leaves the exact start uncertain by a few spans.
- **The 2 false alarms** were short error-rate bursts in metrics (4 s and 8 s), just above the
  threshold (evidence 7.9). Trace signals added none, in 100 healthy test runs and 100 dev runs.
- **Onset precision is the metric interval for metrics**: 1 s with 1 s metrics, and up to one
  interval early with 15 s metrics, where one error fault was flagged a single interval too early
  and so counts as a miss. A trace signal's onset is the gap between two spans of the service
  (0.2 s to 0.7 s on average here, at 10% trace sampling).
- **Saturation shows up only once the leak stands out from noise,** so its onset lags. The
  service's callers show it later still, so the order of events is preserved.
- **Time:** checking one incident (56 signals, about 16,000 spans, 1 s metrics) takes 63 ms in
  one process (median of 30 dev incidents; 23 ms with metrics only). Building the span tree takes
  29 ms of that. The benchmark's own `detect_ms_median` runs 14 incidents in parallel, so it
  depends on machine load: 124 ms and 314 ms in two otherwise identical runs.
- The metric numbers are unchanged from the metrics-only detector; only trace signals were added.

### Signals from traces: self time and where failures begin

Spans are linked to their parents (same trace, matching span ID), which gives three facts per
span, in `tracehound.graph`:

| Fact | Definition | Why it matters |
|---|---|---|
| **Self time** | the span's duration minus the time covered by its child spans (children moved onto the span's clock, see [clock skew](#clock-skew); clipped to the span; parallel children counted once) | it rises only in the service that got slower, never in its callers |
| **Why it failed** | `CALLEE_ERROR` if a child span failed; else `CALLEE_TIMEOUT` if a child was still running when it ended (it gave up waiting); else `OWN` | a failure that began here vs. one passed up from a callee |
| **Culprit** | for the first two, the child span responsible | which callee to follow |

**Self time is a detected signal.** Each service's spans form one series, one point per span.
A span is one request, so its noise follows the shape of the latency distribution, which is
often skewed or bimodal (cache hits and misses). Median/MAD z-scores of such data do not average
to zero, and on simulated noise they raised false alarms in up to 24% of bimodal series. So each
span's self time becomes a **normal score**: its rank among the baseline spans, mapped to a
normal quantile. Under no change these scores are standard normal *whatever the shape*. In
4,000 noise series each of Gaussian, heavy-tailed (Student t, 3 degrees of freedom), bimodal and
discrete data, at 150 to 10,000 points, none raised an alarm. The scan and the threshold of 7
then apply unchanged. Once a shift passes, its start and end are re-estimated by maximum
likelihood (the stretch with the largest `sum(z) / sqrt(L)`), because the threshold's baseline
term makes a very long shift look densest in its middle. On dev seeds this moved the median
saturation onset from +118 s to +79 s and the 90th percentile of the regression onset error from
7.8 s to 3.7 s, with the same detections. Because the scores are ranks, a trace anomaly's `shift`
tops out near 3 sigma; compare `observed` with `baseline` instead.

**Failures are attributed, not detected.** Error rates are already detected in metrics, which
count every request. Scanning per-span errors was tried and rejected. Errors are 0/1 events, and
a chance cluster of four errors among five spans passed the threshold in 1.1% of noise series at
a 3% background error rate. Grouping errors 10 spans at a time still gave 0.5%. Traces instead say
*where* errors began, which Localize reports as evidence. For example, in the latency fault
below, 475 of cart's 478 failures were `CALLEE_TIMEOUT` with payments-db as the culprit.

### Messy traces: clock skew and untraced services

#### Clock skew

Each service stamps its spans with its own host's clock. When clocks disagree, a child span seems
to start before its parent or end after it, and self time clips the part outside, padding the
parent's self time. In one dev run, cart's normal self time read 33.9 ms instead of 6.0 ms, which
hid a 30% slowdown. For each pair of caller and callee services, every call bounds the callee's
clock offset: a callee cannot start before its caller, and a caller that succeeded waited for
its callee to finish (a caller that failed may have given up, so it sets no bound). If an offset
of 0 fits every call, nothing moves. Otherwise children are compared with their parents after
moving them by the smallest offset that fits (`SpanTree.clock_shift_ns`); if no single offset
fits, the pair is left as recorded.

On dev runs with clocks 10 or 30 ms apart, this gives back the exact self time of every span of
cart, catalog and payments, which each call one other service. A service that calls several
others in turn keeps part of the error, because each callee's offset is estimated on its own:
checkout's median self-time error fell from 11.6 ms to 2.4 ms at 10 ms, not to 0.

#### Untraced services

A service that reports metrics but no spans has no edges in a call graph built from traces, so
the walk could never reach it, and its callers, whose spans now include its time, kept the
blame. Its **callees** are known: spans that name a parent span that was never recorded
(*orphans*; at least 10, because a trace cut at the start of the recording leaves a few). Its
**callers** are not. Timing cannot place them, because with parallel calls other calls of the
same request overlap it. Metrics cannot either: on dev seeds a true caller's self time
correlated with the untraced service's latency (median rank correlation 0.15) no better than
unrelated services' did (95th percentile 0.16 to 0.21). So every traced service that it does
not itself call (directly or through others) may be a caller, and the walk follows such an edge
only for the time both were anomalous. Leaving its own callees out matters: letting them "call"
it let blame circle back from them, and with every realism knob on, dev Top-1 fell from 148 to
135 of 160.


> **Vocabulary.** Tracehound uses *caller*, *callee*, *victim* and *root cause*. It avoids
> "upstream" and "downstream", which mean opposite things in call order and in fault order:
> payments-db is *downstream* of cart in call order (cart calls it) but *upstream* in fault
> order (its failure flows to cart).

## The built-in simulator

Real multi-service incident data with a *known* cause is hard to get, so Tracehound ships its own
source. The simulator runs synthetic traffic through a small microservice system and plants
faults in it. Because we planted them, the true cause is known. That makes accuracy
measurable, makes the benchmark reproducible, and gives every reader a demo that needs none of
their own data.

**The `shop` system** has 8 services. Arrows mean "calls", and checkout is called on 30% of requests:

```text
frontend ─┬─> auth
          ├─> catalog ──> catalog-db
          └─> checkout (30%) ─┬─> cart ─────> payments-db
                              └─> payments ─> payments-db
```

`payments-db` has two callers, so a fault there creates victims along two paths.

**How one request is simulated:**

| Rule | Detail |
|---|---|
| Arrivals | Poisson process at the requested `rps`, entering at `frontend`. |
| Own processing time | Lognormal around each service's median (`base_ms`, jitter sigma 0.25), split half before and half after its calls. |
| Calls | Made one after another, in topology order. A span's duration is its own time plus its callees' time. (With `parallel_calls`, all at once; see [Realism knobs](#realism-knobs).) |
| Errors | Each service fails by itself with probability `error_rate` (0.1% by default). A failure propagates to the caller, which stops making further calls. |
| Timeouts | Each call has a timeout. If the callee is slower, the caller gives up and fails, while the callee's own span keeps running, as in real systems. Healthy `shop` latencies are at least 5x below every timeout. |
| Metrics | Computed from **every** request, per service, per interval (default 1 s): p50/p95/p99 latency, error rate, throughput, utilization. |
| Utilization | Requests in flight ÷ the service's `capacity` (Little's law), plus any pool share held by a saturation leak, capped at 1.0 like a real pool gauge. Every service reports it, so its presence never gives away the faulty one. Capacities are sized for about 50 rps (healthy utilization 0.2-0.35); higher rps only raises the gauge. Requests queue for workers only with the `queueing` knob. |
| Traces | **Head-sampled** (default 10%): a request's whole trace is kept or dropped. |
| Window | The run records spans that *start* inside `[start, start + duration)`, like an export cut at end time. |
| Determinism | One seeded generator (`random.Random(seed)`) drives everything. The same seed gives byte-identical files. |

**Measured** (macOS x86_64, Python 3.12, `duration="10m", rps=50, seed=7`):

| Quantity | Value |
|---|---|
| Requests simulated | 29,721 (Poisson mean 30,000) |
| Traces kept | 2,927 (9.85%) with 15,679 spans, 5.36 spans per trace |
| Simulation time | 0.98 s (best of 3), plus 0.16 s to write the files |
| Folder size | 5.0 MB (3.8 MB traces, 1.2 MB metrics) |

### Realism knobs

The plain simulator is too clean for an honest benchmark: clocks agree, calls run one after
another, every service is traced and a slow callee never slows its caller's own work. A fault
then leaves a clean trail, which flatters any ranking. `Realism` adds those effects back. Every
knob is off by default, and a run with all knobs off is byte-identical to one made before they
existed (checked on 8 reference runs).

```python
from tracehound.sim import Realism, System

messy = Realism(clock_skew_ms=10, parallel_calls=True, untraced=("auth",), queueing=True)
run = System.example("shop").run(duration="10m", rps=50, seed=7, realism=messy)
# the settings and every service's clock offset are recorded in ground_truth.json
```

| Knob | What it models | How |
|---|---|---|
| `clock_skew_ms` | hosts whose clocks disagree | every service's clock is off by a fixed amount, drawn once per run (normal, this standard deviation). Spans carry their service's clock; metrics are timestamped by the collector, so they are not skewed |
| `parallel_calls` | fan-out: a service calls its dependencies concurrently | all calls start at once and the caller waits for all of them; it fails as soon as the first fails or times out, while the others run on |
| `untraced` | uninstrumented services (often databases) | these services emit no spans, only metrics. Their callees' spans still name the missing span as parent |
| `queueing` (+ `queue_limit_ms`, default 1000) | worker pools: a slow callee ties up its callers | each service has `capacity` workers. A request holds one until its span ends, *including while it waits for callees*, and queues (first come, first served, inside its span) when all are busy. One that would wait longer than the limit is rejected: it fails without making calls. (A server that starts its span only when a worker picks the request up would hide the wait from its own span; putting it inside is the harder case for self time.) |

The fifth source of mess, **unrelated anomalies**, needs no knob: it is an extra, short `Fault`
elsewhere in the run. The benchmark adds one per incident (see
[accuracy per knob](#how-much-realism-costs-accuracy-per-knob)).

### Planting faults

```python
from tracehound.sim import Fault

Fault("latency", service="payments-db", at="+4m")  # slows down from 4 min after start
Fault("error", service="cart", at="+2m", duration="1m", strength=0.5)  # fails 50% for 1 min
```

`at` is the offset from the start of the run (`0`, `90`, `"4m"` or `"+4m"`). `duration` defaults to
"until the run ends". `strength` defaults per kind:

| Kind | `strength` means | Default | What it models |
|---|---|---|---|
| `latency` | extra own processing time, in ms | 850 | a slow dependency (the spec's "40 ms -> 900 ms") |
| `error` | chance a request fails inside the service | 0.3 | a bad deploy or a failing dependency |
| `saturation` | seconds until the service's pool is exhausted | 300 | a connection or memory leak: requests queue as the pool fills (own time x 1/(1 - leaked), at most 20x), then every request is rejected |
| `regression` | multiplier on own processing time | 1.3 | a new version that is quietly slower (for Guard) |

A fault is applied when a service *starts* handling a request. Several faults can be active at
once: added latencies sum, multipliers multiply, and the highest error rate wins.

**What a fault looks like from the outside.** Measured on `shop` (2 min at 50 rps, seed 3; latency and
error faults at +60 s, averaged over +65 s to +115 s). Each row is checked by
`tests/sim/test_sim_propagation.py`:

| Planted fault | Root cause | Victims (error rate after onset) | Untouched |
|---|---|---|---|
| `latency` in payments-db | p50 40 -> 904 ms | cart 0.99, checkout 1.00, frontend 0.31; payments traffic drops 14.4 -> 0.14 rps (checkout fails before calling it) | auth, catalog, catalog-db |
| `error` 0.3 in payments-db | errors 0.31 | cart 0.30, payments 0.32, checkout 0.53 (expected 1 - 0.7² = 0.51), frontend 0.16 | auth, catalog, catalog-db |
| `saturation` in catalog-db (60 s to exhaustion, from +30 s) | utilization 0.30 -> 0.39 -> 0.62 -> 0.90 -> 1.00 over +30 s to +70 s; p50 6 -> 80 ms; then 100% errors from +90 s | catalog 1.00, frontend 1.00 | checkout path (never reached) |
| `regression` x1.3 in payments-db | p50 x1.30 | none: the highest error rate anywhere is 0.005, so only a baseline comparison reveals it | everything |

## Usage

### Works today: simulate a system, plant a fault, save the telemetry

```python
from tracehound.sim import Fault, System

system = System.example("shop")

healthy = system.run(duration="10m", rps=50, seed=7)  # trace_sample_rate=0.1, metric_interval_s=1.0
print(healthy.n_requests, len(healthy.spans))  # 29721 15679
healthy.save("runs/shop_seed7/")  # meta.json, metrics.csv, traces.jsonl, ground_truth.json

incident = system.run(
    duration="10m", rps=50, seed=7, faults=[Fault("latency", service="payments-db", at="+4m")]
)
incident.save("incidents/payments_latency/")  # ground_truth.json records the planted cause
```

### Works today: load an incident folder

`load()` reads and validates a folder in the [incident format](#input-format-the-incident-folder)
and returns an `Incident`. Metrics and spans are held as read-only numpy arrays, sorted, so the same
folder always loads the same way whatever the order of its lines.

```python
import tracehound as th

incident = th.load("incidents/payments_latency/")
print(incident)
# Incident(path='incidents/payments_latency', services=8, duration_s=600, series=48,
#          spans=14764, planted_faults=1)

# Metrics: one Series per (service, metric)
p50 = incident.metrics["payments-db", "latency_p50_ms"]
p50.timestamps_ms, p50.values  # numpy int64 and float64 arrays, sorted by time

# Spans: one numpy array per field, sorted by (start_ns, span_id)
db = incident.spans.of_service("payments-db")
db.start_ns, db.duration_ns, db.error, db.parent_span_id  # parent "" means a root span

# Ground truth (simulated runs only; None otherwise)
print(incident.ground_truth.faults[0])
# PlantedFault(kind='latency', service='payments-db', start_ns=1767225840000000000,
#              end_ns=1767226200000000000, params={'added_ms': 850.0})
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

### Works today: detect anomalies and when they began

```python
from tracehound.detect import detect

detection = detect(incident)  # the incident loaded above
print(len(detection.anomalies), detection.services)
# 25 ('cart', 'checkout', 'frontend', 'payments', 'payments-db')

for a in detection.of_service("payments-db"):
    onset_s = (a.onset_ns - incident.meta.start_ns) / 1e9
    print(
        f"{a.signal:15s} {a.direction:4s} +{onset_s:.0f}s  "
        f"{a.baseline:.1f} -> {a.observed:.1f}  shift {a.shift:.0f} sigma  [{a.source}]"
    )
# self_time_ms    up   +239s  39.8 -> 881.3  shift 3 sigma  [traces]
# latency_p50_ms  up   +240s  40.4 -> 895.0  shift 365 sigma  [metrics]
# latency_p95_ms  up   +240s  57.5 -> 1250.0  shift 256 sigma  [metrics]
# latency_p99_ms  up   +240s  63.9 -> 1322.1  shift 181 sigma  [metrics]
# throughput_rps  down +240s  29.0 -> 15.0  shift 2 sigma  [metrics]
# utilization     up   +240s  0.3 -> 1.0  shift 8 sigma  [metrics]
```

The fault was planted at +240 s. The self-time anomaly began between two spans at +239.2 s and
+241.2 s (`resolution_ns` holds the gap). Only payments-db's self time moved: its callers got
slower and failed, but not in their own work. In metrics, the cause shows by far the largest
shift: 365 sigma against 51 to 146 for its victims. Five services are flagged, and the three not
on the failing path (auth, catalog, catalog-db) are not. Telling the cause from its victims is
[Localize's job](#works-today-rank-the-root-cause). `detect(incident, DetectConfig(...))` changes the baseline fraction,
threshold or 4-sigma cap; `DetectConfig(trace_signals=False)` checks metrics only.

### Works today: the call graph, and where each failure began

```python
from collections import Counter

from tracehound.graph import Failure, call_graph, span_tree

tree = span_tree(incident.spans)  # parent links, self time, why each span failed
graph = call_graph(incident.spans, tree)
print(graph.edges[:2], graph.callers("payments-db"))
# (('cart', 'payments-db', 804), ('catalog', 'catalog-db', 2923)) ('cart', 'payments')

spans = incident.spans
cart_failed = (spans.service == "cart") & spans.error
print(Counter(Failure(f).name for f in tree.failure[cart_failed]))
# Counter({'CALLEE_TIMEOUT': 475, 'CALLEE_ERROR': 2, 'OWN': 1})
print(set(spans.service[tree.culprit[cart_failed & (tree.failure == Failure.CALLEE_TIMEOUT)]]))
# {np.str_('payments-db')}
```

Every edge carries the number of recorded calls. `tree.culprit` holds the row of the child span
responsible for a failure, or `NO_SPAN` (-1) when the failure began in the span itself.

### Works today: rank the root cause

```python
from tracehound.localize import localize

found = localize(incident, detection)  # the incident and detection from above
print(len(found.episodes), found.episodes[0].services)
# 1 ('cart', 'checkout', 'frontend', 'payments', 'payments-db')

for rank, h in enumerate(found.hypotheses[:3], 1):
    onset_s = (h.onset_ns - incident.meta.start_ns) / 1e9
    print(
        f"#{rank} {h.service:11s} score {h.score:.2f}  onset +{onset_s:.1f}s  victims "
        f"{len(h.victims)}  failed requests begun here {h.failures_began_here}/{h.failed_requests}"
    )
# #1 payments-db score 0.81  onset +239.2s  victims 4  failed requests begun here 479/486
# #2 cart        score 0.06  onset +240.0s  victims 2  failed requests begun here 1/486
# #3 checkout    score 0.06  onset +240.0s  victims 1  failed requests begun here 1/486

print(found.hypotheses[0].victims, found.rank_of("payments-db"))
# ('cart', 'checkout', 'frontend', 'payments') 1
```

All 25 anomalies form one episode. payments-db takes 0.81 of the blame. Its anomalies explain all
four anomalous services that call it, and 479 of the 486 failed requests in the recorded traces
began there. Every hypothesis also carries its own `anomalies`, the services it `starved` of
traffic, and its `episode`. `localize(incident, detection, tree=tree)` reuses a span tree you
already built (`detect` takes `tree=` too), which saves about 30 ms per incident.

The same incident in messier telemetry: clocks 10 ms apart, parallel calls, auth untraced, and
worker pools that queue ([Realism knobs](#realism-knobs)):

```python
import tracehound as th
from tracehound.detect import detect
from tracehound.localize import localize
from tracehound.sim import Fault, Realism, System

messy = Realism(clock_skew_ms=10, parallel_calls=True, untraced=("auth",), queueing=True)
run = System.example("shop").run(
    duration="10m",
    rps=50,
    seed=7,
    faults=[Fault("latency", service="payments-db", at="+4m")],
    realism=messy,
)
incident = th.load(run.save("incidents/payments_latency_messy/"))
found = localize(incident, detect(incident))
for rank, h in enumerate(found.hypotheses[:3], 1):
    print(
        f"#{rank} {h.service:11s} score {h.score:.2f}  victims {len(h.victims)}  "
        f"failed requests begun here {h.failures_began_here}/{h.failed_requests}"
    )
# #1 payments-db score 0.80  victims 4  failed requests begun here 73/512
# #2 payments    score 0.06  victims 2  failed requests begun here 75/512
# #3 checkout    score 0.05  victims 1  failed requests begun here 0/512
```

The ranking holds, but the failure-origin evidence gets muddier. cart has only 2 workers, and
with payments-db holding them for up to 500 ms, cart's queue overflows: 358 of the failed
requests now begin with cart rejecting them itself, against 73 timing out on payments-db.

### Works today: the Explain report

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

#### Is it an incident at all?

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
the heavy upper tail described [above](#how-much-realism-costs-accuracy-per-knob), now
producing longer streaks than any seen on dev. They were not tuned away on test seeds. The fix
belongs in Detect's handling of tail percentiles under queueing, and is still open.

#### The JSON record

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

### Works today: Guard a release

Guard answers *"did my change make it measurably worse than the known-good baseline?"* Record a
load test of the new version (the candidate) and at least 3 load tests of the current one (the
baseline), each as an incident folder, then:

```python
import tracehound as th
from tracehound.sim import Fault, System

shop = System.example("shop")
for seed in (1, 2, 3):  # three load tests of the current version
    shop.run(duration="10m", rps=50, seed=seed).save(f"runs/main/run{seed}")
slower = [Fault("regression", "payments-db")]  # the new version: payments-db's own work x1.3
shop.run(duration="10m", rps=50, seed=9, faults=slower).save("runs/pr_241")

result = th.guard("runs/pr_241", "runs/main")  # baseline: a folder of >= 3 runs, or a list
print(result.ok, result.suspects[0].service, len(result.regressions))
# False payments-db 16
print(result.to_text())  # in CI: assert result.ok, result.regressions
```

```text
GUARD     FAILED: 16 checks regressed in 5 services
CANDIDATE runs/pr_241
BASELINE  3 runs: runs/main/run1, runs/main/run2, runs/main/run3
CHECKED   56 checks over 8 services; a run no worse than its baseline fails with chance under 5%
          smallest change that fails: latency p50, latency p95, latency p99, self time +5%;
          throughput -20%, error rate +1 point, utilization +5 points

MOST LIKELY CAUSE  payments-db (share 0.84)
#1 payments-db  share 0.84
   self time    40.1 -> 52.6 ms (+31%)  baseline 40.1, 40.0, 40.1  p < 1e-12
   latency p99  64.2 -> 83.9 ms (+31%)  baseline 64.9, 63.5, 64.2  p 3.9e-05
   latency p50  39.9 -> 52.1 ms (+30%)  baseline 39.8, 40.1, 39.9  p 3.6e-05
   latency p95  58.0 -> 75.2 ms (+30%)  baseline 58.5, 57.6, 58.0  p < 1e-12
   utilization  30.5 -> 39.5% (+9.0 points)  baseline 31.3, 30.4, 29.6  p 0.047
#2 cart         share 0.05
   latency p99  66.4 -> 85.2 ms (+28%)  baseline 67.1, 65.7, 66.3  p 4.1e-05
   latency p95  62.5 -> 80.1 ms (+28%)  baseline 62.8, 62.3, 62.4  p < 1e-12
   latency p50  46.3 -> 58.2 ms (+26%)  baseline 46.1, 46.4, 46.2  p 4.3e-05
#3 payments     share 0.05
   latency p99  82.7 -> 100 ms (+21%)  baseline 83.0, 82.5, 82.6  p 1e-05
   latency p95  78.7 -> 95.2 ms (+21%)  baseline 79.0, 78.5, 78.6  p < 1e-12
   latency p50  60.9 -> 72.7 ms (+19%)  baseline 61.0, 61.0, 60.7  p 5.3e-05
#4 checkout     share 0.05
   latency p99  153 -> 185 ms (+21%)  baseline 155, 153, 153  p 5.3e-05
   latency p95  148 -> 178 ms (+21%)  baseline 149, 148, 148  p < 1e-12
   latency p50  124 -> 148 ms (+19%)  baseline 124, 124, 123  p 4.5e-05
#5 frontend     share 0.01
   latency p99  181 -> 213 ms (+17%)  baseline 182, 181, 181  p 2.8e-05
   latency p95  169 -> 197 ms (+16%)  baseline 170, 169, 169  p < 1e-12
```

payments-db's own work is 31% slower and it fails five checks; its four callers are slower too,
but the blame walk puts them after it because payments-db explains them. Every line shows the
three baseline values, so how far the candidate moved can be read against how much the runs
already varied.

The same check as a CI step exits with status 1 on a regression, 0 without, and 2 when the
baseline has fewer than 3 runs:

```bash
tracehound guard runs/pr_241/ runs/main/ --json guard.json
```

#### How Guard decides

1. **One number per service and signal for each run**, always a median, so a glitch of a few
   seconds cannot move it: the median of the run's p50, p95 and p99 latency, throughput and
   utilization values; the median over 1-minute windows of the pooled error rate (one interval
   has too few requests to show a 1% error rate); and the median self time over the service's
   spans. Self time is what catches a slower service that calls others: its own +30% is only
   +2% to +10% of its total latency.
2. **Compare the candidate with the spread of the baseline runs.** For each check, a one-sided
   t-test asks whether the candidate is worse than the baseline mean by more than the runs vary
   among themselves (allowing for the candidate's own noise). With 3 baseline runs a check's own
   spread rests on 2 degrees of freedom, which is too weak, so each check's variance is
   *moderated*: shrunk toward a prior estimated from the same signal across all services
   (Smyth's empirical Bayes method, as used in limma for many measurements with few replicates).
   Latency, self time and throughput are compared as ratios, error rate and utilization as
   differences.
3. **Correct for the number of checks** (Holm), so a run that is no worse than its baseline
   fails *any* of its 56 checks with chance under 5%.
4. **Require a minimum change** as well: latency and self time +5%, error rate +1 point,
   utilization +5 points, throughput -20%. A real but tiny difference does not fail a build.
5. **Name the cause.** A slower callee also slows its callers, so the services with a
   regression are ranked by the same blame walk Explain uses, over the candidate's call graph.

#### How well it works

Each benchmark *group* is one system: 3 baseline load tests, a clean candidate (another load
test of the same version: failing it is a false positive) and a regressed candidate (one random
service's own work takes 1.3x as long from the start: passing it is a miss). 200 groups per
setting, 10 min runs at 50 rps, saved and loaded like a user's data. The system's realism
settings are the same for all its runs; clock offsets and unrelated glitches are drawn per run,
as they would differ between load tests. Brackets are 95% Wilson intervals; 200 clean
comparisons let 0 to 2 false positives still show a rate under 0.05 with confidence.

| Setting | False positives | Regressions caught | Right service named first |
|---|---|---|---|
| clean (test seeds) | **0 / 200** [0, 0.019] | **200 / 200** [0.981, 1.00] | 200 |
| parallel calls (test) | 0 / 200 | 200 / 200 | 200 |
| queueing (test) | 0 / 200 | 200 / 200 | 200 |
| unrelated glitches (test) | 0 / 200 | 200 / 200 | 200 |
| one untraced service (test) | 0 / 200 | 193 / 200 [0.93, 0.98] | 193 |
| clock skew, sd 10 ms (test) | 3 / 200 [0.005, 0.043] | **182 / 200 [0.86, 0.94]** | 182 |
| **every knob (dev seeds only)** | 2 / 200 [0.003, 0.036] | 195 / 200 [0.94, 0.99] | 195 |
| every knob, 15 s metrics (dev only) | 3 / 200 [0.005, 0.043] | 197 / 200 [0.96, 0.995] | 197 |
| every knob, 5 baseline runs (dev only) | 0 / 200 | 196 / 200 [0.95, 0.99] | 196 |

The every-knob rows come from dev seeds: their test-seed run was stopped partway to free the
laptop it ran on, and will be reported when it has run. Every other row is from held-out test
seeds, run once on the final code.

What the numbers say:
- **Clean, parallel, queueing and glitches: no false positive and no miss.** Medians ignore
  glitches of a few seconds, and self time catches a slower service that calls others.
- **An untraced service costs 7 of 200.** A callee without spans hides inside its caller's self
  time, which dilutes a +30% regression of the caller's own work to +7% to +10%; an untraced
  service's own regression shows only in its latency (+3% to +10% for a service that calls
  others), which can fall under the 5% minimum.
- **Clock skew is the weak spot: recall 0.91, under the 0.90 bar by its interval.** Each run
  has its own clock offsets, and for a service that calls several others one after another
  (checkout calls cart, then payments) the alignment leaves an overlap that changes from run to
  run: checkout's self time varies by about 33% between runs, so a +30% regression there is
  lost in it (0 of 18 caught), and 3 of the 200 clean runs failed on checkout or frontend self
  time. With calls made in parallel the effect is much smaller, which is why every knob together
  does better. The fix is to estimate each callee's clock offset relative to its *sibling* calls
  (their gap is constant), not only to its caller; it changes the span tree, so Explain and Guard
  will both be re-measured with it.

**Chosen on dev seeds**, on 80 separate exploration groups per setting:

| Idea | Dev result (80 groups) | Decision |
|---|---|---|
| Plain t-test per check (3 baseline runs: 2 degrees of freedom) | missed 12 of 80 clean regressions | replaced by the moderated test: 80 of 80 |
| Minimum change for latency and self time: 10% (Detect's) | every knob: 64 of 80 caught; untraced 67; skew 61 | 5%: 79, 77, 71; one more false positive (every knob at 15 s: 0 -> 1 of 80), none elsewhere |
| One moderation prior for all latency-like signals, instead of one per signal | no better | one per signal |
| Error rate pooled over the whole run, instead of the median of 1-minute windows | unrelated 2-10 s error bursts failed clean runs | median of windows |
| Repairing overlaps between sibling calls span by span (for clock skew) | skew: false positives 3 -> 12, caught 61 -> 67 | dropped; see the fix above |

## Input format: the incident folder

Every mode reads the same folder format. The simulator writes it, and Guard's load-test runs use
it too.

```text
my_incident/
  meta.json          required  - time range and sampling information
  metrics.csv        required  - one row per (time, service, metric) sample
  traces.jsonl       required  - one span per line
  ground_truth.json  optional  - the planted cause (simulator output only)
```

**`meta.json`**: `format_version` (must be `1`), `start_ns`, `end_ns` (after `start_ns`) and
`metric_interval_s` (> 0) are required. `trace_sample_rate` (in (0, 1]) and `source` are optional.

```json
{
  "format_version": 1,
  "start_ns": 1767225600000000000,
  "end_ns": 1767226200000000000,
  "metric_interval_s": 1.0,
  "trace_sample_rate": 0.1,
  "source": "tracehound.sim"
}
```

**`metrics.csv`** has long-format rows sorted by `service`, `metric`, `timestamp_ms`:

```csv
timestamp_ms,service,metric,value
1767225600000,payments-db,latency_p95_ms,41.2
1767225601000,payments-db,latency_p95_ms,39.8
```

| Standard metric | Unit | Bad direction |
|---|---|---|
| `latency_p50_ms`, `latency_p95_ms`, `latency_p99_ms` | milliseconds | up |
| `error_rate` | fraction 0-1 | up |
| `throughput_rps` | requests / second | down |
| `utilization` | fraction 0-1 of capacity in use | up |
| anything else (e.g. `db_connections`) | as named | either (two-sided) |

Rules for `metrics.csv`:
- `timestamp_ms` is the **start** of the interval. A request counts in the interval in which it started.
- An interval with no requests has only `throughput_rps = 0` and `utilization`. Latency and error
  rate are left out, because they are undefined for zero requests and are never invented.
- Values are rounded to 4 decimals, with trailing zeros dropped (`3`, `41.2`, `0.0012`).

**`traces.jsonl`** has one span per line, sorted by `start_ns`, then `span_id`:

```json
{"trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "00f067aa0ba902b7", "parent_span_id": null, "service": "checkout", "name": "POST /checkout", "start_ns": 1767225600123000000, "end_ns": 1767225600187000000, "status": "ok"}
```

`status` is `"ok"` or `"error"`. All times are integer Unix epochs whose unit is in the field name
(`_ns` = nanoseconds, `_ms` = milliseconds). A root span has `parent_span_id` set to `null` or `""`,
or leaves it out. Extra fields, such as OpenTelemetry `attributes`, are allowed and ignored.

**`ground_truth.json`** (simulator only) records the seed and every planted fault, sorted by onset.
A healthy run has `"faults": []`.

```json
{
  "faults": [
    {
      "end_ns": 1767226200000000000,
      "kind": "latency",
      "params": {"added_ms": 850.0},
      "service": "payments-db",
      "start_ns": 1767225840000000000
    }
  ],
  "seed": 7
}
```

`params` holds one entry named after the kind: `added_ms` (latency), `error_rate` (error),
`time_to_exhaustion_s` (saturation) or `latency_factor` (regression).

**What `load()` checks.** It stops at the first problem and reports it as `file:line: reason`.

| File | Checks |
|---|---|
| all | the three required files exist; text is valid UTF-8; JSON is valid and has no `NaN` or `Infinity` |
| `meta.json` | required fields present; integers are real integers (`true` and `"12"` are rejected) and fit in 64 bits; `end_ns > start_ns`; `format_version` is supported |
| `metrics.csv` | exact header; 4 fields per row; `timestamp_ms` is a plain integer inside the recording window `[start_ns, end_ns)`; `value` is a finite number; no duplicate `(service, metric, timestamp_ms)` |
| `traces.jsonl` | one JSON object per line (blank lines skipped); required fields and types; `start_ns` inside the recording window; `end_ns >= start_ns`; `status` is `ok` or `error`; no duplicate `span_id` within a trace |
| `ground_truth.json` | `faults` is a list; every fault has `kind`, `service`, `start_ns < end_ns` and numeric `params` |

Rows and spans may appear in any order. `load()` sorts them, so the result does not depend on it.

*Planned:* an adapter for OpenTelemetry OTLP-JSON exports, so real collector output can be used directly.

## How quality is measured

Every metric is computed on simulated incidents where the true cause is known. Numbers come from
`tracehound.bench` into `results.json` and are never typed by hand.

| Mode | Metric | Target (v0) | Current |
|---|---|---|---|
| Explain | Top-1 accuracy (true cause ranked #1) | >= 0.75 | 0.969 [0.93, 0.99]: passed * |
| Explain | Top-3 accuracy | >= 0.90 | 0.975 [0.94, 0.99]: passed * |
| Explain | Mean reciprocal rank | >= 0.80 | 0.971: passed * |
| Guard | Regression recall | >= 0.90 | 1.000 [0.98, 1.00]: passed (test); every knob 0.975 [0.94, 0.99] (dev only) ** |
| Guard | False-positive rate on clean runs | <= 0.05 | 0.000 [0, 0.019]: passed (test); every knob 0.010 [0.003, 0.036] (dev only) ** |
| Engine | Time to localize one incident | report only | 42 ms per 10,000 spans (68 ms per incident) |

\* Held-out seeds, 160 incidents, 1 s metrics, with **every realism knob on**: clock skew,
parallel calls, an untraced service, queueing and a transient unrelated fault
([accuracy per knob](#how-much-realism-costs-accuracy-per-knob)). On the plain simulator the
same engine scores 1.000 on all three, which says more about the simulator than the engine. A
target counts as passed only when its interval supports it (see below). Before Step 4d hardened
the engine, the same incidents gave 0.756 [0.68, 0.82], 0.931 [0.88, 0.96] and 0.838: point
estimates over the targets, intervals not. Stage results so far: **Detect** and **Localize**, on
held-out seeds.

\*\* Guard: 200 comparisons of a clean and of a regressed candidate with 3 baseline runs
([details](#how-well-it-works)). Held-out test seeds on the plain simulator and for each realism
knob alone; the every-knob test run was stopped partway and is pending, so those figures are
from dev seeds. Under clock skew alone recall is 0.91 [0.86, 0.94]: below the target by its
interval, so **not passed** there.

The protocol keeps these numbers honest:

- **Held-out seeds.** Parameters are tuned on *dev* seeds. The reported scores come from separate *test* seeds.
- **Confidence intervals.** Every rate is reported with a 95% interval. With 120 incidents, an
  observed 0.78 could really be anywhere from 0.70 to 0.85, so a target is only "passed" when the
  interval supports it.
- **Enough samples.** About 300 incidents and at least 100 clean runs. Showing a false-positive
  rate <= 0.05 at 95% confidence needs at least 59 clean runs with zero false alarms.
- **Hard cases on purpose.** A clean simulator flatters any ranking, so the headline numbers
  come with every [realism knob](#realism-knobs) on: clock skew, parallel calls, an untraced
  service, queueing in callers and a transient unrelated fault. Accuracy is also reported for
  each knob on its own ([table](#how-much-realism-costs-accuracy-per-knob)).

## Installation

Tracehound is on PyPI as a **pre-release** (0.1.0a1). `--pre` asks pip for it explicitly:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --pre tracehound
tracehound demo   # simulate an incident, explain it, check against the planted cause (~3 s)
```

Or from source, for development:

```bash
git clone https://github.com/shanAweb/tracehound.git
cd tracehound
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Requirements: Python **3.12+**. Core dependencies: `numpy`, `scipy`, `networkx`.
Optional extras: `pip install -e ".[ml]"` (scikit-learn detectors) and `pip install -e ".[pandas]"`
(DataFrame helpers).

## Development

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip               # dependency groups need pip >= 25.1
pip install -e . --group dev            # pytest, ruff, mypy, type stubs for scipy and networkx

ruff check .            # lint
ruff format --check .   # formatting
mypy                    # strict type checking
pytest                  # tests, docstring examples (doctests) and the repository rules

# After an intended change to the report, regenerate its golden files and review the diff
TRACEHOUND_UPDATE_GOLDEN=1 pytest tests/report/test_report_golden.py

# Reproduce the Detect numbers in this README (held-out seeds, about 5 min on 4 cores)
python -m tracehound.bench.detection --split test --workers 4
python -m tracehound.bench.detection --split test --interval 15 --workers 4
python -m tracehound.bench.detection --split test --workers 4 --metrics-only  # no trace signals

# Reproduce the Localize numbers (Top-1, Top-3, MRR for the blame walk and both baselines)
# and the Explain verdicts ("verdict" in the output)
python -m tracehound.bench.localization --split test --workers 4
python -m tracehound.bench.localization --split test --interval 15 --workers 4
python -m tracehound.bench.localization --split test --workers 4 --metrics-only

# ... with realism: one knob (skew, parallel, untraced, queueing, unrelated) or all of them
python -m tracehound.bench.localization --split test --workers 4 --realism all
python -m tracehound.bench.detection --split test --workers 4 --realism queueing

# Reproduce the Guard numbers (200 groups of 3 baseline runs + 2 candidates; about 10 min on 4 cores)
python -m tracehound.bench.guard --split test --workers 4 --realism all
python -m tracehound.bench.guard --split test --workers 4 --realism all --baseline-runs 5
```

CI runs the same four checks on Python 3.12, 3.13 and 3.14, on Linux and macOS.

**Releases** are published from GitHub: creating a GitHub release runs
`.github/workflows/publish.yml`, which checks that the release tag matches the package version,
builds the source archive and the wheel, checks that no local-only file is inside, runs
`twine check`, installs the wheel in a clean environment and runs `tracehound demo`, and only then
uploads to PyPI through Trusted Publishing (no API token is stored anywhere).

**Code rules** (enforced by CI, not by convention):

- **No code file over 200 lines.** `tests/test_repo_rules.py` fails the build if one is.
- Lines of at most 100 characters, fully type-annotated (`mypy --strict`).
- One subpackage per pipeline stage, and each one is tested on its own.
- The core package never imports the optional extras (`tests/test_package.py`).
- Determinism: sorted collections, seeded randomness, rounded floats, sorted JSON keys.

## Project layout

```text
tracehound/
├── src/tracehound/
│   ├── __init__.py      public API: load(), explain(), guard()
│   ├── cli.py           the tracehound command: explain, guard, demo (also python -m tracehound)
│   ├── _format.py       incident-folder constants shared by every writer and reader
│   ├── ingest/          stage 1: incident folder -> typed data
│   │   ├── incident.py    Incident and load(): validates the folder, reads each file
│   │   ├── meta.py        Meta: the recording window
│   │   ├── metrics.py     Series and Metrics: one numpy series per (service, metric)
│   │   ├── spans.py       Spans: every span as numpy columns, sorted by start time
│   │   ├── ground_truth.py  GroundTruth and PlantedFault (simulated runs)
│   │   └── _checks.py     IncidentFormatError and typed field checks
│   ├── detect/          stage 2: anomaly + onset detection
│   │   ├── detector.py    detect(incident) and detect_series(...)
│   │   ├── traces.py      self time per span: detect_events(...) on normal scores
│   │   ├── scan.py        the strongest shifted stretch (scan statistic) and its likeliest edges
│   │   ├── baseline.py    normal level and noise (median/MAD, or mean/std); normal scores
│   │   ├── signals.py     bad direction and minimum effect per signal
│   │   └── anomaly.py     Anomaly, Detection, DetectConfig
│   ├── correlate/       stage 3: group anomalies into episodes
│   │   └── episodes.py    Episode and correlate(): anomalies whose periods overlap
│   ├── graph/           how requests flowed (used by Detect and Localize)
│   │   ├── tree.py        span_tree(): parents, self time, why each span failed, culprit;
│   │   │                  failure_roots(): the span where each failure began
│   │   ├── clocks.py      clock_shifts(): each callee's clock offset from its caller's
│   │   └── calls.py       call_graph(): caller -> callee edges with call counts
│   ├── localize/        stage 4: rank root causes
│   │   ├── localizer.py   localize(), Hypothesis, Localization; strengths(), active_periods()
│   │   ├── walk.py        blame_walk(): caller -> callee, only for the time both were anomalous
│   │   ├── hidden.py      untraced services: the edges assumed to and from them
│   │   ├── periods.py     periods of time: merge, length, overlap
│   │   └── explains.py    victims, starved services, failed requests by origin
│   ├── report/          stage 5: the Explain report
│   │   ├── explain.py     explain(): the whole pipeline; build_report(): verdict and roles
│   │   ├── verdict.py     incident, weak or none: could_be_chance() (brief and borderline)
│   │   ├── model.py       Report, Cause, Verdict; top(), to_text(), to_json()
│   │   ├── text.py        the text summary
│   │   ├── serialize.py   the JSON record (versioned layout, rounded numbers, sorted keys)
│   │   └── fmt.py         times (UTC), signal names and units, number formatting
│   ├── regression/      Guard: is a candidate run worse than its baseline runs?
│   │   ├── run.py         guard(): load, summarize, compare, rank the services to blame
│   │   ├── summary.py     one median per service and signal for a whole run
│   │   ├── compare.py     Check and compare(): moderated t-test, Holm, minimum change
│   │   ├── stats.py       moderated variances (Smyth's empirical Bayes) and Holm's correction
│   │   ├── result.py      GuardResult: ok, regressions, suspects; JSON
│   │   └── text.py        the text summary
│   ├── sim/             fault-injection simulator (ground-truth incidents)
│   │   ├── topology.py    Service, Call, Topology (validated: acyclic, all reachable)
│   │   ├── examples.py    ready-made systems, e.g. "shop"
│   │   ├── faults.py      Fault (latency, error, saturation, regression) and FaultPlan
│   │   ├── request.py     one request -> one span per service (latency, errors, timeouts)
│   │   ├── realism.py     Realism: clock skew, parallel calls, untraced services, queueing
│   │   ├── pools.py       worker pools for queueing (first come, first served)
│   │   ├── metrics.py     spans -> per-interval p50/p95/p99, error rate, throughput, utilization
│   │   ├── writer.py      deterministic incident-folder writer
│   │   ├── system.py      System.run(): traffic, sampling, recording window -> SimRun
│   │   └── units.py       "10m" / "30s" duration parsing
│   └── bench/           benchmark harness (results.json: planned)
│       ├── scenarios.py   deterministic dev/test scenarios with one random planted fault
│       ├── realism.py     realism settings per knob, and the unrelated fault
│       ├── detection.py   scores Detect: false alarms, cause found, onset error
│       ├── localization.py  scores Localize: Top-1, Top-3, MRR, engine time
│       ├── summary.py     Outcome and its summary: ranking quality, healthy runs, verdicts
│       ├── guard.py       scores Guard: false-positive rate, recall, the right service named
│       ├── baselines.py   rankers to compare against (onset only, reversed walk); timely_rank
│       └── stats.py       Wilson intervals and summaries
├── tests/               unit tests per stage + end-to-end scenarios (one folder per subpackage)
└── pyproject.toml       packaging + tool configuration
```

## Roadmap

Each step is built, tested and pushed on its own.

| Step | What | Done when | Status |
|---|---|---|---|
| 1 | Project skeleton, tooling, CI, format spec | Installs; lint, types and tests pass | ✅ done |
| 2a | Simulator: healthy traffic | Same seed -> byte-identical folder, also across processes | ✅ done |
| 2b | Simulator: fault injection | 4 fault types; faults spread to callers; ground truth written | ✅ done |
| 3a | Ingest | Simulator output round-trips exactly; every format rule rejects bad input with file and line | ✅ done |
| 3b | Detect | Detector recall, false-alarm rate and onset error measured against ground truth | ✅ done |
| 4a | Graph + trace signals | Call graph recovered exactly; self time detected with no extra false alarms; failure origin traced | ✅ done |
| 4b | Correlate + Localize | Top-1/Top-3/MRR with intervals on held-out seeds; baselines and ablations on dev seeds | ✅ done |
| 4c | Simulator realism | Clock skew, parallel calls, untraced services, caller queueing, unrelated anomalies; accuracy per knob | ✅ done |
| 4d | Engine hardening | Fixes chosen on dev seeds for skew, transients, untraced causes and queueing; accuracy per knob re-measured on held-out seeds | ✅ done |
| 5 | Explain report | Golden-file tests; identical bytes across processes | ✅ done |
| 6 | Guard | Recall >= 0.90 and FPR <= 0.05 on held-out seeds | ✅ done |
| 7 | Benchmark + scoreboard | `results.json` generates this README's numbers | ⏳ next |
| v1 | Watch mode | Lead time reported alongside false-alarm rate | later |

## Out of scope for v0

Left out on purpose, so the core ships first:

- **Watch mode**: live alerting needs careful false-alarm work. It comes in v1, once the core is proven.
- **Log parsing**: metrics and traces are enough to prove the approach.
- **Live agents, collectors and storage backends**: Tracehound stays offline, working on recorded data.
- **A UI**: the text and JSON report is the interface.

## License

[MIT](LICENSE) © 2026 Shan Asif

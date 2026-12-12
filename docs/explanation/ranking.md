# How a root cause is ranked

1. **Group the anomalies into episodes (Correlate).** Anomalies whose active periods overlap,
   directly or through a chain of others, form one episode. A fault and its victims overlap: the
   cause stays anomalous while its callers degrade, even when a slow leak takes minutes to reach
   them. An unrelated burst before or after becomes an episode of its own.
2. **Build the call graph** from traces: a span whose parent belongs to another service is one
   call, `caller -> callee`. A service that reports metrics but no spans (*untraced*) still
   gets edges: its callees are the spans that name a parent that was never recorded, and since
   its callers cannot be recovered, every traced service that it does not itself call (directly
   or through others) may be one ([details](traces.md#untraced-services)).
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
   to culprit, see [signals from traces](traces.md)).
   `Localization.untraced` lists the services without spans and `untraced_edges` the edges
   assumed for them.

The walk's direction is what makes it work. On the chain `checkout -> cart -> payments-db` with
all three anomalous, it gives payments-db 0.86, cart 0.09 and checkout 0.05. The same walk on the
reversed graph gives checkout 0.86, which blames the victim.

## Measured on held-out test seeds

These seeds were never used to choose or tune anything. Each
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
- **The one miss of the first version is gone.** A saturation fault in frontend (the service every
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
  incident ([verdict](verdict.md)).
- **The score checks when, as well as who.** A hypothesis counts only if it blames the cause for
  an anomaly of its own fault: one active between one metric interval plus 5 s before the fault
  began and its end. Naming the right service for an unrelated burst at another time is a miss.
  On these clean runs the rule changes nothing (it matters once unrelated faults are added).
- **Time:** the whole engine (span tree, detect and localize) takes 68 ms per incident of about
  16,000 spans, or 42 ms per 10,000 spans, in one process (median of 30 dev incidents, best of 3
  each, on a quiet machine). Localize itself takes 7 ms of that. Clock alignment
  ([clock skew](traces.md#clock-skew)) made the span tree about 8 ms slower: the engine before it timed at 59 ms
  in the same session.

## Chosen by measurement on dev seeds

Each idea below was tried on the 160 dev
incidents at 1 s and at 15 s. It was kept only if it helped, and dropped if it did nothing or
did harm:

| Idea | Dev result | Decision |
|---|---|---|
| Group by onset time (a new episode after a 10 s gap), instead of by overlap | split 62 of 160 incidents into 2 to 9 episodes; at 15 s, Top-1 fell to 156/160 (10 s gap) or 158/160 (30 s gap) | overlap kept: it split only 2 incidents, both at a genuinely unrelated burst |
| Only follow an edge if the callee's anomaly began no later than the caller's (plus 0, 5 or 30 s) | at 1 s, no gain (1 incident lost with 0 s); at 15 s, 1 incident lost at every tolerance | dropped: a slow ramp's onset can be dated after its victims' (by up to 7 s at 1 s, 75 s at 15 s) |
| Strength = evidence, log(evidence) or 1 for every suspect | Top-1 160 / 160 / 158 of 160 at 1 s; evidence gave the widest lead over the runner-up (median 0.87 of the blame, against 0.86 and 0.85) | evidence |
| Keep blame at a service with a self-time anomaly (a self-loop) | no change | dropped: once callers queue (realism knob `queueing`), victims show self time too |
| Weight edges by where the caller's failures began | no change | not used for ranking; reported as evidence |
| Restart probability 0.5 to 0.01 (alpha 0.5 to 0.99) | no change; re-checked with the hardened walk in every realism setting: no change, except 1 more incident first with every knob on at alpha 0.5 | 0.15, PageRank's usual value |

## The fixes for messy telemetry

These were also chosen on dev seeds. They were measured with
the [realism knobs](../user-guide/simulator.md#realism-knobs) on, which is where the clean simulator's blind spots show.
Each kept idea is shown as *dev Top-1 of 160 without it -> with it, everything else in place*.
"Every knob" is the `all` setting. Rejected alternatives were measured at the stage where they
were tried.

| Idea | Dev result (blame walk Top-1 of 160) | Decision |
|---|---|---|
| Move children onto the parent's clock by the smallest offset that fits | skew 153 -> 160; every knob 144 -> 149. At 30 ms skew 142 -> 155, at 100 ms 140 -> 154 | kept |
| ... by the centre of the offsets that fit, instead | skew 158 (smallest: 160): centring one callee can push it into the next | dropped |
| ... and place sibling calls against each other: calls made in turn must not overlap, calls made together start together | at 30 ms skew 155 -> 160, at 100 ms 154 -> 160; skew (160) and every knob (149) unchanged | kept |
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

## Why these numbers are too good

In the plain simulator clocks agree, calls run one after
another, every service is traced and a slow callee never slows its caller's own work, so a fault
leaves a clean trail and the call graph is complete. The next section turns each of those
effects back on.

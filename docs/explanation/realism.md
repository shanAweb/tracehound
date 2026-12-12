# Accuracy per realism setting

Each [realism knob](../user-guide/simulator.md#realism-knobs) adds one effect of real systems to the same 160 held-out
incidents and 100 healthy runs; `all` adds every one. Metrics every 1 s, scored as in
[How a root cause is ranked](ranking.md) (the cause must be blamed for an anomaly of
its own fault). Brackets are 95% Wilson intervals. The
"Before hardening" column is the same engine before it was hardened against these effects;
every other column is today's engine.

| Setting | What it adds | Top-1, before hardening | **Top-1 now** | Top-3 | MRR | Cause never flagged | Earliest onset, Top-1 | Reversed walk, Top-1 | Healthy runs with a hypothesis |
|---|---|---|---|---|---|---|---|---|---|
| clean | nothing | 159 | **160** [0.977, 1.00] | 160 | 1.000 | 0 | 138 | 47 | 2 / 100 |
| skew | each service's clock off by a fixed amount, normal with sd 10 ms | 153 | **160** [0.977, 1.00] | 160 | 1.000 | 0 | 138 | 47 | 2 / 100 |
| parallel | every service calls its dependencies at once | 159 | **160** [0.977, 1.00] | 160 | 1.000 | 0 | 140 | 53 | 4 / 100 |
| untraced | one service (not the entry) emits no spans, only metrics | 144 | **157** [0.95, 0.99] | 157 | 0.981 | 3 | 134 | 44 | 2 / 100 |
| queueing | worker pools; a request that would wait over 1 s is rejected | 151 | **157** [0.95, 0.99] | 157 | 0.981 | 3 | 131 | 44 | 7 / 100 |
| unrelated | a 2-10 s error burst or slowdown in another service | 132 | **159** [0.965, 0.999] | 160 | 0.997 | 0 | 77 | 47 | 2 / 100 |
| **all** | all of the above | 121 | **156 [0.94, 0.99]** | **157 [0.95, 0.99]** | **0.977** | 3 | 72 | 48 | 9 / 100 |

With 15 s metrics and every knob on, the walk scores the same Top-1 (156 [0.94, 0.99]), Top-3
157 and MRR 0.977, with no healthy run raising a hypothesis (0 / 100); on the plain simulator,
160 / 160. **With metrics only** and every knob on, it scores 142 [0.83, 0.93], Top-3 144 and
MRR 0.894. So in messy telemetry traces now add 14 incidents at Top-1, against 1 before hardening
(and 21 on the plain simulator).

**What broke, and what the hardening changed.** Each mechanism was diagnosed on dev seeds and each fix
chosen there ([the dev numbers](ranking.md#the-fixes-for-messy-telemetry)); the test seeds above were run once,
on the final code.
- **Clock skew hid regressions in services that call others.** A child that seemed to stick out
  of its parent was clipped, padding the parent's self time (cart: 6.0 -> 33.9 ms in one dev
  run, so a 30% slowdown read as +3%). Children are now compared on the parent's clock
  ([clock skew](traces.md#clock-skew)): skew 153 -> 160, and with 30 or 100 ms of skew on dev seeds,
  142 -> 155 and 140 -> 154. Placing each call against its sibling calls then brought both to
  160, and `all` from 155 to 156 on the test seeds.
- **An untraced cause had no edges,** so a victim calling it kept the blame. Callees now come from
  orphan spans and callers from every traced service it does not itself call
  ([untraced services](traces.md#untraced-services)): untraced causes ranked first went from 3 of 16 to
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
  incident ([verdict](verdict.md)). Guard is not affected: it compares whole-run
  medians, which a burst of a few seconds cannot move ([Guard](../user-guide/guard.md)).

**Against the spec's targets, with every knob on:** Top-1 0.975 [0.937, 0.990] (target 0.75),
Top-3 0.981 [0.946, 0.994] (target 0.90), MRR 0.977 (target 0.80). Both intervals clear their
targets and the MRR is well above its own, so by the rule in [How quality is measured](accuracy.md) all three are **passed**. Both baselines are far behind
(earliest onset 72, reversed walk 48 of 160). One caveat stays: the same author wrote the
simulator, its knobs and the fixes, and the fixes were chosen on this simulator's dev seeds. These
numbers show robustness to *these* effects; real incident data remains the harder test.

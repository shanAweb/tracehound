# How quality is measured

Every metric is computed on simulated incidents where the true cause is known. Numbers come from
the benchmarks in `tracehound.bench`, which anyone can rerun
([reproduce the benchmarks](../how-to/reproduce-benchmarks.md)). For now they are copied into
these pages by hand; generating the pages from one `results.json` is planned
([roadmap](../release-notes/roadmap.md)).

| Mode | Metric | Target (v0) | Current |
|---|---|---|---|
| Explain | Top-1 accuracy (true cause ranked #1) | >= 0.75 | 0.975 [0.94, 0.99]: passed * |
| Explain | Top-3 accuracy | >= 0.90 | 0.981 [0.95, 0.99]: passed * |
| Explain | Mean reciprocal rank | >= 0.80 | 0.977: passed * |
| Guard | Regression recall | >= 0.90 | 0.990 [0.96, 1.00] with every knob on, 1.000 clean: passed ** |
| Guard | False-positive rate on clean runs | <= 0.05 | 0.000 [0, 0.019] with every knob on and clean: passed ** |
| Engine | Time to localize one incident | report only | 42 ms per 10,000 spans (68 ms per incident) |

\* Held-out seeds, 160 incidents, 1 s metrics, with **every realism knob on**: clock skew,
parallel calls, an untraced service, queueing and a transient unrelated fault
([accuracy per knob](realism.md)). On the plain simulator the
same engine scores 1.000 on all three, which says more about the simulator than the engine. A
target counts as passed only when its interval supports it (see below). Before the engine was
hardened against messy telemetry, the same incidents gave 0.756 [0.68, 0.82], 0.931 [0.88, 0.96] and 0.838: point
estimates over the targets, intervals not.

\*\* Guard: 200 comparisons of a clean and of a regressed candidate with 3 baseline runs
([details](guard-statistics.md#how-well-it-works)). Held-out test seeds on the plain simulator and for each realism
knob alone, and with every knob on. Both targets are passed in every setting. In 0.1.0a3, recall
under clock skew alone was 0.91 [0.86, 0.94], not passed; aligning each call with its sibling
calls brought it to 1.000 [0.98, 1.00] ([clock skew](traces.md#clock-skew)).

The protocol keeps these numbers honest:

- **Held-out seeds.** Parameters are tuned on *dev* seeds. The reported scores come from separate *test* seeds.
- **Confidence intervals.** Every rate is reported with a 95% interval. With 120 incidents, an
  observed 0.78 could really be anywhere from 0.70 to 0.85, so a target is only "passed" when the
  interval supports it.
- **Enough samples.** About 300 incidents and at least 100 clean runs. Showing a false-positive
  rate <= 0.05 at 95% confidence needs at least 59 clean runs with zero false alarms.
- **Hard cases on purpose.** A clean simulator flatters any ranking, so the headline numbers
  come with every [realism knob](../user-guide/simulator.md#realism-knobs) on: clock skew, parallel calls, an untraced
  service, queueing in callers and a transient unrelated fault. Accuracy is also reported for
  each knob on its own ([table](realism.md)).

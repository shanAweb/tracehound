# How Guard decides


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

## How well it works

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

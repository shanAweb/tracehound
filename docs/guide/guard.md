# Guard a release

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

## How Guard decides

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

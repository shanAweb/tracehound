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
# the new version: payments-db's own work takes 1.3 times as long
slower = [Fault("regression", "payments-db")]
shop.run(duration="10m", rps=50, seed=9, faults=slower).save("runs/pr_241")

# the baseline: a folder of 3 or more runs, or a list of runs
result = th.guard("runs/pr_241", "runs/main")
print(result.ok, result.suspects[0].service, len(result.regressions))
print(result.to_text())  # in CI: assert result.ok, result.regressions
```

```{code-block} text
:caption: Output

False payments-db 16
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

## Learn more

- [How Guard decides](../explanation/guard-statistics.md): the statistics, and how well it works.
- [Guard result JSON](../reference/guard-json.md): every field of `result.to_json()`.
- [Command line](../reference/cli.md): `tracehound guard` and its exit codes.
- How-to: [run Guard in GitHub Actions](../how-to/guard-github-actions.md),
  [record good baseline runs](../how-to/baseline-runs.md),
  [investigate a Guard failure](../how-to/investigate-guard-failure.md).

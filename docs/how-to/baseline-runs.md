# Record good baseline runs

Guard decides whether a candidate run is worse than the baseline runs *by more than the baseline
runs differ among themselves* ([how Guard decides](../explanation/guard-statistics.md)). Good
baseline runs make that spread small and honest: small, so real regressions stand out; honest,
so the candidate is measured under the same conditions.

## How many

| Baseline runs | False positives (200 clean candidates) | Regressions caught (of 200) |
|---|---|---|
| 3 | 0 [0, 0.019] | 198 [0.96, 1.00] |
| 5 | 1 [0.001, 0.028] | 197 [0.96, 0.99] |

Measured with every realism effect on, on held-out test seeds. One run either way is noise at
200 groups, so on this benchmark five runs did no better than three. Before calls were aligned
with their sibling calls, five had looked better on dev seeds (0 false positives against 2).
Three is the minimum (fewer and `tracehound guard` exits with status 2). More runs give the test
more degrees of freedom, which may help a system whose runs vary more than the simulator's.

## Keep everything but the code the same

The candidate must differ from the baseline only by the change under test:

- **The same machine type**, ideally the same machine: record baseline and candidate in the same
  CI job ([GitHub Actions](guard-github-actions.md)).
- **The same load**: the same script, request mix, rate and length.
- **The same data**: a database restored from the same snapshot before every run.
- **The same telemetry settings**: metric interval and trace sampling rate.
- **Warm-up outside the recording**: start recording once caches and connection pools are warm,
  or the first minutes of each run differ.

## Store them in a predictable layout

Pass Guard either one folder whose subfolders are the runs, or the run folders themselves:

```text
runs/
  baseline/
    run1/    meta.json  metrics.csv  traces.jsonl
    run2/
    run3/
  candidate/
```

```bash
tracehound guard runs/candidate runs/baseline
tracehound guard runs/candidate runs/baseline/run1 runs/baseline/run2 runs/baseline/run3
```

## When to record them again

Record the baseline for every comparison, from the commit the change is based on, unless the
environment is truly fixed. Reusing old baseline runs saves time, but anything that changed in
between (a dependency, the CI machine image, the data) is then counted against the candidate.

## Check the baseline itself

The runs should agree with each other. With four or more, compare each run with the others as
if it were a candidate; in a good baseline every comparison passes. Four simulated runs here:

```python
import tracehound as th
from tracehound.sim import System

System.example("shop").run(duration="10m", rps=50, seed=4).save("runs/main/run4")

runs = [f"runs/main/run{i}" for i in (1, 2, 3, 4)]
for run in runs:
    others = [r for r in runs if r != run]
    print(run, th.guard(run, others).ok)
```

```{code-block} text
:caption: Output

runs/main/run1 True
runs/main/run2 True
runs/main/run3 True
runs/main/run4 True
```

A run that fails against the others was recorded under different conditions: find out why
before using it, or record it again.

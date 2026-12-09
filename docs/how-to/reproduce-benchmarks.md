# Reproduce the benchmarks

Every accuracy number in these docs comes from the benchmarks in `tracehound.bench`, which ship
with the package. They simulate incidents whose cause is known, run Tracehound on them, and
print the results as JSON.

## Before you start: they are heavy

A full run simulates hundreds of 10-minute load tests and keeps several CPU cores busy for
minutes. Run one benchmark at a time, at low priority, with at most 4 worker processes:

```bash
nice -n 19 python -m tracehound.bench.localization --split test --workers 4 > explain.json
```

## Try a small run first

A handful of dev incidents, in about 15 seconds on 2 cores:

```bash
nice -n 19 python -m tracehound.bench.localization --split dev --healthy 4 --faulted 6 --ending 2 --workers 2
```

## The benchmarks

| What it measures | Command (add `nice -n 19` and `--workers 4`) | Time on 4 cores |
|---|---|---|
| Detect: causes flagged, false alarms, onset error | `python -m tracehound.bench.detection --split test` | about 5 min |
| Explain: Top-1, Top-3, MRR, verdicts | `python -m tracehound.bench.localization --split test` | about 5 min per setting |
| Guard: regressions caught, false positives | `python -m tracehound.bench.guard --split test` | about 10 min per setting |

Options shared by all three:

| Option | Meaning |
|---|---|
| `--split dev` or `test` | dev seeds were used to choose every method; test seeds only to report it |
| `--realism` | `clean` (default), `skew`, `parallel`, `untraced`, `queueing`, `unrelated` or `all` |
| `--interval 15` | 15 s metrics instead of 1 s |
| `--workers N` | worker processes (default 1) |

Detect and Explain also take `--healthy`, `--faulted` and `--ending` (how many healthy runs,
runs with a fault that lasts, and runs with a fault that ends: 100, 100 and 60 by default) and
`--metrics-only`. Guard takes `--groups` (200) and `--baseline-runs` (3).

## Read the results

The output is one JSON document. The numbers the docs quote:

| Benchmark | Field | Meaning |
|---|---|---|
| localization | `rankers.walk.top1`, `top1_ci95`, `top3`, `mrr` | the shipped ranking; `onset` and `reversed` are the baselines it is compared with |
| localization | `verdict.healthy`, `verdict.incidents` | how healthy runs and incidents were judged |
| detection | `faulted.cause_found`, `ending.cause_found` | planted causes flagged |
| detection | `healthy.flagged` | healthy runs with any anomaly |
| guard | `recall`, `false_positives`, `named_first` | regressions caught, clean runs failed, right service first |

```bash
jq '.rankers.walk | {top1, top1_ci95, top3, mrr}' explain.json
```

Intervals (`_ci95`) are 95% Wilson intervals. The seeds are fixed, so a run gives the same
results every time, apart from the timings (`*_ms_*`), which depend on the machine.

## How to read them fairly

The same author wrote the simulator and the engine, and chose every method on dev seeds of this
simulator, so the numbers show robustness to the effects it models, not accuracy on your system
([how quality is measured](../explanation/accuracy.md)). To check your own architecture, see
[test Tracehound on a model of your system](simulate-your-system.md).

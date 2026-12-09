# Contributing to Tracehound

Thanks for your interest. This page is for working on Tracehound itself; to *use* it, see the
[documentation](https://shanaweb.github.io/tracehound/).

## Set up

Dependency groups need pip 25.1 or newer. The `dev` group installs pytest, ruff, mypy and the type
stubs for scipy and networkx.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e . --group dev
```

## Checks

CI runs these four on Python 3.12, 3.13 and 3.14, on Linux and macOS: lint, formatting, strict
type checking, and the tests (with the docstring examples and the repository rules).

```bash
ruff check .
ruff format --check .
mypy
pytest
```

After an intended change to the Explain report's output, regenerate its golden files and review
the diff before committing:

```bash
TRACEHOUND_UPDATE_GOLDEN=1 pytest tests/report/test_report_golden.py
```

**Code rules**, enforced by CI rather than by convention:

- **No code file over 200 lines.** `tests/test_repo_rules.py` fails the build if one is.
- Lines of at most 100 characters, fully type-annotated (`mypy --strict`).
- One subpackage per pipeline stage, and each one is tested on its own.
- The core package never imports the optional extras (`tests/test_package.py`).
- Determinism: sorted collections, seeded randomness, rounded floats, sorted JSON keys.

## Reproducing the benchmarks

Every number in the docs comes from these commands, on held-out test seeds. They are heavy (they
simulate thousands of 10-minute load tests), so run one at a time, with at most 4 workers, at low
priority.

| What | Command | Time on 4 cores |
|---|---|---|
| Detect | `nice -n 19 python -m tracehound.bench.detection --split test --workers 4` | about 5 min |
| Detect, 15 s metrics | add `--interval 15` | |
| Detect, metrics only | add `--metrics-only` | |
| Explain ranking and verdict | `nice -n 19 python -m tracehound.bench.localization --split test --workers 4` | about 5 min per setting |
| ... with realism | add `--realism skew`, `parallel`, `untraced`, `queueing`, `unrelated` or `all` | |
| Guard | `nice -n 19 python -m tracehound.bench.guard --split test --workers 4 --realism all` | about 10 min per setting |
| Guard, 5 baseline runs | add `--baseline-runs 5` | |

## Releases

Creating a GitHub release runs `.github/workflows/publish.yml`. It checks that the release tag
matches the package version, builds the source archive and the wheel, checks that no local-only
file is inside, runs `twine check`, installs the wheel in a clean environment and runs
`tracehound demo`, and only then uploads to PyPI through Trusted Publishing (no API token is
stored anywhere).

## Documentation

The docs are Markdown pages in `docs/`, built by Sphinx (MyST, pydata-sphinx-theme); the API
reference comes from the docstrings. Every `python` example in them runs in CI: an example
followed by a text block captioned `Output` must print exactly that text (a line of `...`
matches any lines). Check the examples (about a minute), then build with `-W`, which makes any
warning fail the build, as in CI:

```bash
pip install -e . --group docs
python docs/check_examples.py
sphinx-build -W -b html docs docs/_build/html
```

`python docs/check_examples.py how-to` checks one folder of pages, and a page path checks one
page. `.github/workflows/docs.yml` runs both steps on every push and pull request, and publishes
the docs to GitHub Pages from `main`. Ruff also formats the Python examples inside the Markdown
pages, so run `ruff format .` after editing them.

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
│   └── bench/           benchmark harness
│       ├── scenarios.py   deterministic dev/test scenarios with one random planted fault
│       ├── realism.py     realism settings per knob, and the unrelated fault
│       ├── detection.py   scores Detect: false alarms, cause found, onset error
│       ├── localization.py  scores Localize: Top-1, Top-3, MRR, engine time
│       ├── summary.py     Outcome and its summary: ranking quality, healthy runs, verdicts
│       ├── guard.py       scores Guard: false-positive rate, recall, the right service named
│       ├── baselines.py   rankers to compare against (onset only, reversed walk); timely_rank
│       └── stats.py       Wilson intervals and summaries
├── tests/               unit tests per stage + end-to-end scenarios (one folder per subpackage)
├── docs/                the documentation site (Sphinx + MyST Markdown)
└── pyproject.toml       packaging + tool configuration
```

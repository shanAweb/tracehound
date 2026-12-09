# Contributing to Tracehound

Thanks for your interest. This page is for working on Tracehound itself; to *use* it, see the
[documentation](https://shanaweb.github.io/tracehound/).

## Set up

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

# Reproduce the Detect numbers in the docs (held-out seeds, about 5 min on 4 cores)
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

## Documentation

The docs are Markdown pages in `docs/`, built by Sphinx (MyST, pydata-sphinx-theme); the API
reference comes from the docstrings. Build them locally:

```bash
pip install -e . --group docs
sphinx-build -W -b html docs docs/_build/html   # -W: any warning fails, as in CI
```

`.github/workflows/docs.yml` builds them on every push and pull request, and publishes them to
GitHub Pages from `main`.

## Benchmarks are heavy

Every benchmark simulates thousands of 10-minute load tests. Run them with `--workers 4` (or
fewer) at low priority (`nice -n 19 python -m tracehound.bench...`), one at a time.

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

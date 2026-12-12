# Release notes

What changed in each release. What comes next is on the [roadmap](roadmap.md).

## Unreleased

- **Clock skew: calls are now aligned with their sibling calls.** A service that calls several
  others gets its exact self time back: calls made one after another no longer overlap on its
  clock, and calls made together start together. On dev runs with clocks 10 to 100 ms apart,
  spans with self time off by more than 0.01 ms fell from 32,600-35,600 to 2-10 of about 165,000
  (calls in turn), and from 7,600-10,700 to 74-84 (parallel calls).
- **Guard under clock skew** (held-out test seeds): false positives 3 -> 0 of 200, regressions
  caught 182 -> 200 of 200. checkout's regressions, which skew hid, are caught: 18 of 18 (was 0).
- **Every realism effect on, test seeds:** Guard's first test-seed run catches 198 of 200
  regressions with 0 of 200 false positives. Explain ranks the cause first in 156 of 160 (was
  155) and in the top 3 in 157 (was 156).
- **Where failures began** is now counted the same with clock skew as without it (one test
  incident: 238 of 315 failed requests began at the cause, as without skew; before, 234).
- New setting: `MIN_CALLS` in `tracehound.graph.siblings` (see [settings](../reference/settings.md)).

## 0.1.0a3 (pre-release)

- **Tutorial:** *10 minutes to Tracehound*, a guided tour with the simulator.
- **How-to guides:** convert OpenTelemetry traces and Prometheus metrics (a complete, tested
  script), choose the recording window, fix format errors, investigate an incident and each
  verdict, use the report in scripts and jq, tune detection, run Guard in GitHub Actions, record
  baseline runs, investigate a Guard failure, test Tracehound on a model of your system,
  reproduce the benchmarks; and a troubleshooting and FAQ page.
- **Documentation reorganized** into getting started, user guide, reference, how it works and
  release notes, in a light theme, with a landing page. Old addresses redirect to the new pages.
- **New reference pages:** the Guard result JSON, every field of the Explain report JSON, every
  setting with its default, and a glossary. **New:** a known-limitations page.
- **API reference** split into pages, with NumPy-style docstrings for the public functions and
  classes.
- **Every example in the docs runs in CI**, and its printed output is checked; the conversion
  script is checked by converting exports of a simulated incident back, byte for byte.
- No change to the engine, Explain or Guard: results are identical to 0.1.0a1.

## 0.1.0a2 (pre-release)

- **Documentation site** at <https://shanaweb.github.io/tracehound/>: getting started, user
  guides, how it works, accuracy, and an API reference generated from the docstrings.
- **A shorter README**, which is also the PyPI page: what Tracehound does, how to install and try
  it, and links to these docs. Development notes moved to `CONTRIBUTING.md` on GitHub.
- No change to the engine, Explain or Guard: results are identical to 0.1.0a1.

## 0.1.0a1 (pre-release)

The first release on PyPI.

- **Explain** (`tracehound.explain`, `tracehound explain`): ranks the most likely root cause of an
  incident with its evidence, says whether the recording shows an incident at all, and writes a
  deterministic text and JSON report.
- **Guard** (`tracehound.guard`, `tracehound guard`): tells whether a load test of new code is
  measurably worse than at least 3 baseline runs, and which service to blame.
- **`tracehound demo`**: simulates an incident, explains it, and checks the answer.
- **The simulator** (`tracehound.sim`): an 8-service shop with planted faults and realism
  settings (clock skew, parallel calls, untraced services, queueing, unrelated glitches).
- Measured on held-out simulated incidents: see [accuracy](../explanation/accuracy.md).

```{toctree}
:hidden:

roadmap
```

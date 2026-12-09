# Changelog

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
- Measured on held-out simulated incidents: see [accuracy](accuracy/index.md).

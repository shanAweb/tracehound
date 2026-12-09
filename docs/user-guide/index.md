# User guide

How to use each part of Tracehound. Each guide shows a complete, working example with its real
output.

| Guide | What it covers |
|---|---|
| [Explain an incident](explain.md) | Find the most likely root cause, read the report, and run it from the command line |
| [Guard a release](guard.md) | Compare a load test of new code with baseline runs, and fail a build on a regression |
| [The built-in simulator](simulator.md) | Generate incidents with a known cause, plant faults, add realism effects |
| [The pipeline step by step](pipeline-in-python.md) | Run each stage on its own: load, detect, build the call graph, rank |

New here? Start with [Getting started](../getting-started/index.md) and the
[10-minute tutorial](../getting-started/tutorial.md). For task-oriented steps (your own data,
CI, investigating results), see the [how-to guides](../how-to/index.md).

```{toctree}
:hidden:

explain
guard
simulator
pipeline-in-python
```

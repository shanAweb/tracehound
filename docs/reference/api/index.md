# Python API

Everything a user needs is at the top level: `tracehound.load`, `tracehound.explain` and
`tracehound.guard`. Each pipeline stage is public too, for running the pipeline one stage
at a time ([walkthrough](../../user-guide/pipeline-in-python.md)).

| Page | Contents |
|---|---|
| [Top level](top-level.md) | `load`, `explain`, `guard`, `Incident` |
| [Explain report](report.md) | `Report`, `Cause`, `Verdict` |
| [Guard](guard.md) | `GuardResult`, `Suspect`, `Check`, `summarize`, `compare` |
| [Simulator](simulator.md) | `System`, `Fault`, `Realism` |
| [Stages](stages.md) | `detect`, `correlate`, `span_tree`, `call_graph`, `localize` and their results |

```{toctree}
:hidden:

top-level
report
guard
simulator
stages
```

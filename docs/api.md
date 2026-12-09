# API reference

Everything a user needs is at the top level: `tracehound.load`, `tracehound.explain` and
`tracehound.guard`. The stage packages below are public too, for running the pipeline one stage
at a time ([walkthrough](guide/pipeline-in-python.md)).

## Top level

```{eval-rst}
.. autofunction:: tracehound.load
.. autofunction:: tracehound.explain
.. autofunction:: tracehound.guard
.. autoclass:: tracehound.Incident
   :members: services
.. autoexception:: tracehound.IncidentFormatError
```

## Explain report

```{eval-rst}
.. autoclass:: tracehound.report.Report
   :members: top, to_text, to_dict, to_json
.. autoclass:: tracehound.report.Cause
   :members: service, anomalies
.. autoclass:: tracehound.report.Verdict
.. autofunction:: tracehound.report.could_be_chance
```

## Guard

```{eval-rst}
.. autoclass:: tracehound.regression.GuardResult
   :members: ok, regressions, to_text, to_json
.. autoclass:: tracehound.regression.Suspect
.. autoclass:: tracehound.regression.Check
.. autofunction:: tracehound.regression.summarize
.. autofunction:: tracehound.regression.compare
```

## Simulator

```{eval-rst}
.. autoclass:: tracehound.sim.System
   :members: example, run
.. autoclass:: tracehound.sim.Fault
.. autoclass:: tracehound.sim.Realism
```

## Stages

```{eval-rst}
.. autofunction:: tracehound.detect.detect
.. autoclass:: tracehound.detect.DetectConfig
.. autoclass:: tracehound.detect.Anomaly
.. autoclass:: tracehound.detect.Detection
.. autofunction:: tracehound.correlate.correlate
.. autoclass:: tracehound.correlate.Episode
.. autofunction:: tracehound.graph.span_tree
.. autofunction:: tracehound.graph.call_graph
.. autofunction:: tracehound.localize.localize
.. autoclass:: tracehound.localize.Hypothesis
.. autoclass:: tracehound.localize.Localization
   :members: rank_of
```

# Explain report

What `tracehound.explain` returns. See [Explain an incident](../../user-guide/explain.md) for how to read it.

```{eval-rst}
.. autoclass:: tracehound.report.Report
   :members: top, to_text, to_dict, to_json
.. autoclass:: tracehound.report.Cause
   :members: service, anomalies
.. autoclass:: tracehound.report.Verdict
.. autofunction:: tracehound.report.could_be_chance
```

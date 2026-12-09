# Reference

Exact descriptions of every interface: what each function takes and returns, every command-line
option, every field of the input and output formats, and every setting with its default.

| Reference | What it describes |
|---|---|
| [Python API](api/index.md) | every public function and class, from the docstrings |
| [Command line](cli.md) | `tracehound explain`, `guard` and `demo`, their options and exit codes |
| [Incident folder format](incident-format.md) | the input: `meta.json`, `metrics.csv`, `traces.jsonl`, `ground_truth.json` |
| [Explain report JSON](report-json.md) | every field of an Explain report |
| [Guard result JSON](guard-json.md) | every field of a Guard result |
| [Settings](settings.md) | everything that can be tuned, and the defaults |
| [Glossary](glossary.md) | the terms used throughout these docs |

```{toctree}
:hidden:

api/index
cli
incident-format
report-json
guard-json
settings
glossary
```

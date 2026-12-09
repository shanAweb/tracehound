# Choose the recording window

Explain learns what normal looks like from the **first third** of the recording, then looks for
changes after it ([how Detect works](../explanation/detection.md)). The window you record
decides what it can find.

## The rule

**Record at least as long before the incident as after its start.** The incident then begins
after the first half of the window, comfortably after the baseline third.

For an incident that began at 14:02, with 10 minutes of it wanted: record 13:52 to 14:12, or
start earlier. The baseline is 13:52 to 13:58:40, all of it normal.

## What goes wrong otherwise

If the trouble had already begun when the recording starts, the baseline *is* the incident, and
nothing looks unusual:

```python
import tracehound as th
from tracehound.sim import Fault, System

shop = System.example("shop")
slow_db = Fault("latency", service="payments-db", at=0)  # slow from the first second
shop.run(duration="10m", rps=50, seed=7, faults=[slow_db]).save("incidents/too_late/")
print(th.explain("incidents/too_late/").verdict.summary)
```

```{code-block} text
:caption: Output

no anomaly, so nothing to blame
```

The same fault starting 4 minutes into the recording is found:

```python
print(th.explain("incidents/payments_latency/").verdict.summary)
```

```{code-block} text
:caption: Output

payments-db is the most likely root cause (score 0.81)
```

The baseline uses medians, so a fault that starts inside the first third can still be found
(one starting at 2 minutes of 10 was, with the same ranking), but the less of the baseline is
normal, the less there is to compare with.

## Other choices

- **Length.** Every accuracy number in these docs comes from 10-minute recordings. Longer windows
  work, but the baseline then also has to stand for the later part: a slow daily trend in traffic
  can show as a change of its own. This has not been measured.
- **Metric interval.** 1 s and 15 s were both measured: nearly the same faults are found, and
  onsets are less precise at 15 s.
- **Trace sampling.** The benchmarks keep 10% of requests. Fewer spans make self time noisier
  and leave fewer failed requests to trace back.
- **One incident per window.** Two unrelated problems in one window are reported as separate
  episodes, each with its own suspects, but the verdict and the top cause speak for the
  strongest.

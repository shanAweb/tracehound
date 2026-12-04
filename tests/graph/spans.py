"""Build ``Spans`` by hand, so tree and graph tests can assert exact results."""

import numpy as np

from tracehound.ingest import ROOT, Spans

# (trace_id, span_id, parent_span_id, service, start_ns, end_ns, error)
Row = tuple[str, str, str, str, int, int, bool]


def make_spans(rows: list[Row]) -> Spans:
    """Columns sorted by (start_ns, span_id), exactly as ``load`` returns them."""
    trace, span, parent, service, start, end, error = (list(c) for c in zip(*rows, strict=True))
    order = np.lexsort((np.array(span), np.array(start)))
    columns = [
        np.array(trace),
        np.array(span),
        np.array([p or ROOT for p in parent]),
        np.array(service),
        np.array([f"{s} op" for s in service]),
        np.array(start, dtype=np.int64),
        np.array(end, dtype=np.int64),
        np.array(error, dtype=np.bool_),
    ]
    return Spans(*(c[order] for c in columns))


def row_of(spans: Spans, span_id: str) -> int:
    """The row of the span with this ID (IDs are unique across these hand-built traces)."""
    (rows,) = np.nonzero(spans.span_id == span_id)
    return int(rows[0])

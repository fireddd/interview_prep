"""
Exercise — Day 16: OpenTelemetry & distributed tracing

=============================================================================
QUIZ
=============================================================================
Q1. What ties all spans of one request together, and what makes a span a child?
Q2. What does the W3C `traceparent` header carry, and why must the sampled flag
    propagate to every hop?
Q3. Head vs tail sampling — which can keep "only the slow/errored traces", and
    what does it cost?
Q4. WHEN NOT to lean on tracing: what question do metrics answer more cheaply?
Q5. WHAT TO MONITOR / correlate: how do you jump from a p99 alert to the exact
    slow span?

--- ANSWERS ---
A1. A shared trace_id ties the trace together; a span is a child if its
    parent_span_id points at another span's span_id (spans form a tree).
A2. version-traceid-spanid-flags; the low flag bit is "sampled". It must
    propagate so every service records (or drops) the SAME trace consistently.
A3. TAIL sampling (decide after the trace finishes) can keep errors/slow ones,
    but must buffer all spans until completion (memory + a trace-aware Collector).
    HEAD sampling decides at the root before the outcome is known — cheap, blind.
A4. "How many / how fast in aggregate" (rates, percentiles) — metrics are far
    cheaper than storing every trace. Use traces for causal, per-request drill-down.
A5. Metric alert (p99 up) -> exemplar trace_id on the spike -> open that trace ->
    the critical-path span -> its logs (same trace_id/span_id). One id links all.

=============================================================================
TASK: implement `critical_path` — the ordered span names that determined the
request's latency (deepest end-to-end chain by finish time). Fill the stub.
=============================================================================
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional


@dataclass
class Span:
    span_id: str
    parent_id: Optional[str]
    name: str
    start: float
    end: float


def critical_path(spans: list[Span]) -> list[str]:
    """Return the root->leaf chain of span names whose child finishes LAST at each
    level — the path that actually gated the request's total latency.

    Parallel children only cost the longer one; the critical path follows the
    child with the maximum `end`. Return names from root to the latest-finishing
    leaf.
    """
    # TODO(you): find the root (parent_id is None), then repeatedly descend into
    # the child (by parent_id) with the largest `end`.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================
def _critical_path(spans):
    by_parent: dict[Optional[str], list[Span]] = {}
    for s in spans:
        by_parent.setdefault(s.parent_id, []).append(s)
    roots = by_parent.get(None, [])
    if not roots:
        return []
    node = max(roots, key=lambda s: s.end)
    path = [node.name]
    while True:
        children = by_parent.get(node.span_id, [])
        if not children:
            return path
        node = max(children, key=lambda s: s.end)   # the latest-finishing child
        path.append(node.name)


# =============================================================================
# TESTS
# =============================================================================
def tests() -> None:
    # gateway -> {auth [10..30], orders [30..95] -> {db [35..60], cache [60..70]}}
    spans = [
        Span("A", None, "gateway", 0, 100),
        Span("B", "A", "auth", 10, 30),
        Span("C", "A", "orders", 30, 95),
        Span("D", "C", "db", 35, 60),
        Span("E", "C", "cache", 60, 70),
    ]
    # orders finishes after auth; under orders, cache(70) finishes after db(60).
    assert _critical_path(spans) == ["gateway", "orders", "cache"]
    assert _critical_path([]) == []

    try:
        assert critical_path(spans) == _critical_path(spans)
    except NotImplementedError:
        pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")

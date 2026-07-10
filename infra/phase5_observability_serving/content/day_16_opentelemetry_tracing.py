"""
=============================================================================
Day 16 — OpenTelemetry & Distributed Tracing: Spans, Propagation, Sampling
=============================================================================

Probed at: Google/SRE, Uber (Jaeger's birthplace), Netflix, Datadog,
Lightstep/ServiceNow, Honeycomb, Stripe, DoorDash.

OpenTelemetry (OTel) is the vendor-neutral standard for generating and shipping
traces, metrics, and logs. This file is an IN-PROCESS SIMULATION — real OTel is
SDKs in each service plus a Collector process. Python can't run a real
distributed trace across the network here; we model the mechanism interviewers
test: spans forming a trace, W3C traceparent context PROPAGATION across service
boundaries, parent/child timing, and the CRITICAL PATH computation.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
A TRACE is one end-to-end request, made of SPANS. A span is a timed operation
with: a trace_id (shared by all spans in the trace), a span_id (unique), a
parent_span_id (who called me), a name, start/end timestamps, plus attributes
and events. Spans form a tree; the root span is the entry point.

    trace_id = T                     (one request, many services)
    ┌ span A  gateway  [0 ......... 100]        (root, parent=None)
    │  ┌ span B  auth     [10 .. 30]            (parent=A)
    │  └ span C  orders   [30 ......... 95]     (parent=A)
    │      ┌ span D  db     [35 .. 60]          (parent=C)
    │      └ span E  cache  [60 .. 70]          (parent=C)

CONTEXT PROPAGATION is the whole trick that makes it "distributed". When service
A calls service C over HTTP/gRPC, it INJECTS the current span context into
headers; C EXTRACTS it and makes its span a child. The W3C Trace Context
standard defines the `traceparent` header:

    traceparent: 00-<32 hex trace_id>-<16 hex span_id>-<2 hex flags>
                 ^ver  ^trace_id (128-bit)  ^parent span  ^sampled bit

There are TWO context headers. `traceparent` (above) is the required W3C field:
version-traceid-spanid-flags. `tracestate` is an optional companion carrying
vendor-specific key/values (`tracestate: vendorA=xyz,vendorB=123`) so multiple
tracing systems can coexist on one request without clobbering each other's
state. WITHOUT any propagation you get disconnected single-span traces — the #1
symptom of broken tracing, and what every "my traces stop at the first service"
question is really about.

The `flags` low bit is the SAMPLED flag — it tells downstream whether this trace
is being recorded, so the whole trace agrees. BAGGAGE is a separate header
(`baggage: key=value,...`) carrying app-level key/values across the whole trace
(e.g. tenant_id) — powerful but it rides every hop, so keep it tiny.

SAMPLING (you cannot store every trace at scale):
  - HEAD sampling: decide at the ROOT, before the trace runs (e.g. keep 1%).
    Cheap, but you can't keep "only the slow/errored ones" because you decided
    before knowing the outcome. The sampled flag propagates so all services
    agree.
  - TAIL sampling: buffer all spans of a trace (in the Collector) and decide
    AFTER it finishes — keep all errors, all slow traces, sample the rest.
    Expensive (must hold spans until the trace completes) but keeps the
    interesting traces. Needs a Collector that groups by trace_id.
  - CONSISTENT (probabilistic) sampling: base the keep/drop decision on a HASH
    of the trace_id against a threshold, so a sampled parent implies sampled
    children and every service reaches the SAME decision independently, without
    coordinating. This is what makes head sampling coherent across a fleet —
    otherwise service A keeps a span and service B drops its child and you get
    half-traces.

Tail sampling has a hard operational requirement that trips people up: EVERY
span of a given trace must reach the SAME Collector instance, or the sampler
only ever sees a fragment and cannot tell whether the trace errored or was slow.
So a naive round-robin load balancer in front of your Collectors BREAKS tail
sampling; you need a load-balancing exporter that routes by trace_id (a
"trace-aware" / consistent-hash router). This is the detail that separates
"I've read about tail sampling" from "I've run it" (see the demo below).

SPAN COST. Spans are not free at volume: each is a network payload, plus storage,
plus indexing in the backend. Span ATTRIBUTES with unbounded values (a raw URL
with its query string, a user_id, a full SQL statement) are the SAME cardinality
bomb as high-cardinality metric labels (Day 14) — they explode index size and
cost and can topple the trace store. Keep attribute VALUES bounded; put the
high-cardinality detail in a span EVENT or a correlated log, not an indexed
attribute.

THE THREE PILLARS and correlation: METRICS (aggregate, cheap, "how many/how
fast" — Day 14), LOGS (discrete events, "what happened"), TRACES (causal, "where
did the time go / which hop failed"). The power is CORRELATION: a metric alert
(p99 up) → find an EXEMPLAR trace_id on that spike → open the trace → jump to
the logs of the slow span (they share trace_id + span_id). One id ties all three.

THE SDK PIPELINE inside each service runs in order: INSTRUMENTATION creates
spans; the SDK applies a SAMPLER (keep/drop) and hands finished spans to a SPAN
PROCESSOR; the processor batches them and an EXPORTER serializes them as OTLP and
ships them out. The processor choice is an operational knob, not a detail: a
BatchSpanProcessor buffers spans and flushes in batches (one network write per
batch), whereas a SimpleSpanProcessor exports synchronously per span and adds
latency to every single request. At volume you always batch.

THE OTEL COLLECTOR is a standalone pipeline process: RECEIVERS (OTLP, Jaeger,
Prometheus) → PROCESSORS (batch, memory_limiter, tail_sampling, attribute
scrubbing) → EXPORTERS (to Jaeger/Tempo/Datadog/Prometheus). It decouples your
apps from your backend: apps speak OTLP to the Collector; the Collector fans out.
The Collector is exactly where you do TAIL SAMPLING, ATTRIBUTE SCRUBBING (strip
PII before it hits a third-party backend), and MULTI-BACKEND fan-out — all
without touching or redeploying application code.

CRITICAL PATH: the span timing that actually determined the request's latency.
Two children running in PARALLEL only cost you the longer one; two run
SERIALLY cost you the sum. Optimizing a span that isn't on the critical path
does nothing for user latency — the interview point.

THE NAMED PATHOLOGIES:
  - BROKEN CONTEXT PROPAGATION. The classic is an ASYNC boundary — a thread
    pool, a callback, or a message queue — that doesn't carry the context. The
    downstream work starts a fresh root span, so you get ORPHAN spans and traces
    that end at the first hop. Message queues are the textbook case: you must
    INJECT the traceparent into the message on publish and EXTRACT it in the
    consumer. And because the consumer often runs much later, or one message
    fans out to many consumers, the correct relationship is frequently a span
    LINK (a reference to a related trace) rather than a parent/child edge — a
    link records "caused by" without implying the parent is still running.
  - TAIL SAMPLING WITHOUT TRACE-AWARE ROUTING. Round-robin in front of the
    Collectors splits a trace across instances, so the tail sampler never sees
    the whole trace and its "keep all errors" policy silently fails. Route by
    trace_id (a load-balancing exporter keyed on it).
  - HIGH-CARDINALITY ATTRIBUTES. Unbounded attribute values blow up backend
    index cost and can make the trace store fall over — the Day-14 metrics
    cardinality problem, moved to the trace backend.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- Debugging latency and errors in MICROSERVICE / distributed systems where a
  request fans out across many services and "which hop was slow?" is not obvious.
- Understanding causal dependencies and the critical path of a request.
- Correlating a metric spike or an error log back to the exact request path.
- Standardizing instrumentation across a polyglot fleet (OTel is vendor-neutral;
  swap Jaeger↔Tempo↔Datadog by changing the Collector exporter, not the code).

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As your PRIMARY alerting/SLO signal — traces are sampled and per-request;
  aggregate health belongs in metrics.  → Prometheus (Day 14) for RED/USE and
  SLOs; use traces to DRILL IN after a metric fires.
- Storing 100% of traces at high volume — cost and storage explode.  → sample
  (head for cheap uniform, tail to keep errors/slow); traces are a diagnostic
  sample, not a ledger.
- A single monolith with no network hops — a profiler or in-process timing gives
  you the same insight without the tracing infrastructure.
- Exact audit/billing records — sampling means you don't have every request.
  → an event pipeline (Kafka + warehouse) for exact per-event records.
- Replacing logs for detailed message content — traces carry structure/timing;
  attach logs (or span events) for the detail, don't stuff huge blobs in spans.
- High-cardinality problem moves here too: attributes are searchable but
  unbounded attribute values still cost you in the trace backend.
- As a PROFILER. A trace shows where time went BETWEEN services (which span/hop
  was slow), not where it went INSIDE a function (which line, which lock). Spans
  are too coarse and too expensive to wrap every function. → a continuous
  profiler (pprof, async-profiler, Pyroscope) for intra-process hotspots; use
  tracing to find the slow SERVICE, then profile inside it.
- With PII in span attributes. Attributes are stored and indexed, often in a
  third-party backend — a user email or card number in a span is a data-leak.
  → scrub/redact in the Collector's attribute processor before export; never
  put secrets or PII in an attribute value.

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
On the trace pipeline / Collector (this is what silently loses your data):
  - otelcol_exporter_send_failed_spans / _refused_spans — spans dropped on the
    way to the backend (the 3am "why is my trace empty" cause).
  - otelcol_processor_dropped_spans and memory_limiter activations — the
    Collector shedding load; a backlog means you're losing traces.
  - Exporter queue size / retry rate; receiver accepted vs refused spans.
  - Effective SAMPLING RATE — if it drifts, either you're overspending or
    (worse) silently keeping too little to debug incidents.
Derived from traces (RED-from-spans / service maps):
  - Per-service and per-span error rate and latency (p50/p99) from span data.
  - Service dependency map health — a new or newly-slow edge is a signal.
  - Trace completeness — missing child spans usually means a broken propagation
    (someone didn't forward the traceparent header): partial traces are a bug.
Correlation health: are exemplars flowing from metrics to traces? Are trace_id
and span_id present on logs? Broken correlation defeats the whole point.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How does a trace stay connected across services?"
   Context propagation: each service injects the current trace_id + span_id +
   sampled flag into outbound headers (W3C `traceparent`); the callee extracts
   them and parents its span. Break the header forwarding and the trace splits.
Q: "Head vs tail sampling — when each?"
   Head: decide at the root before running — cheap, uniform, but can't
   preferentially keep errors/slow traces (outcome unknown yet). Tail: buffer
   the whole trace and decide after — keep all errors/slow, sample the rest;
   costs memory and needs a Collector grouping spans by trace_id.
Q: "Metrics said p99 doubled. How do traces help?"
   Use a metric exemplar (a trace_id attached to the histogram bucket) to jump
   to a representative slow trace, find the span on the CRITICAL PATH that grew,
   and open that span's logs (shared trace_id/span_id) for the why.
Q: "You optimized the DB span but latency didn't improve. Why?"
   The DB span wasn't on the critical path — it ran in parallel with a longer
   sibling. Only shortening the critical path reduces user-visible latency.
Q: "What is baggage and its risk?"
   App-level key/values propagated across the whole trace (e.g. tenant_id). Risk:
   it rides every hop and header, so large or sensitive baggage costs bandwidth
   and can leak — keep it tiny.
Q: "My traces stop at the first service. Why?"
   Broken context propagation. Some hop isn't forwarding the traceparent —
   almost always an ASYNC boundary (a thread pool, a callback, a message queue)
   where the context wasn't carried. Fix it by injecting the header on publish
   and extracting it on the consumer; for a late/fan-out consumer use a span
   LINK rather than a parent edge.
Q: "How do you keep all the errors but only 1% of everything else?"
   TAIL sampling: buffer the whole trace in the Collector and decide after it
   completes — keep every error/slow trace, sample the rest at 1%. The catch is
   routing: every span of a trace must reach the SAME Collector, so you put a
   trace_id-keyed (consistent-hash) load balancer in front, not round-robin.
Q: (misconception) "Tracing replaces logging and metrics, right?"
   No — three signals, three questions. METRICS tell you IS it broken (cheap
   aggregates, alerting, SLOs — Day 14). TRACES tell you WHERE (which service/
   hop on the critical path). LOGS tell you WHY (the detailed event at that
   span). They correlate by trace_id; you need all three.

=============================================================================
IN-PROCESS SIMULATION (a model, NOT real OpenTelemetry)
=============================================================================
We build spans with trace/span/parent ids and timings, propagate a W3C
traceparent between two "services" (functions), assemble the trace tree, and
compute the critical path. We also model the pathologies: a dropped traceparent
across a queue boundary (orphaned spans / a split trace), head-vs-tail sampling
over a batch of traces (tail keeps the errors head throws away), and why tail
sampling needs a trace_id-keyed router instead of round-robin. Deterministic:
timings are fixed integers, ids are derived from counters/hashes — no wall
clock, no network, no randomness.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# --- Span & trace context ---------------------------------------------------

@dataclass
class SpanContext:
    """The bit that crosses the wire: identifies the trace and the parent span.

    `sampled` is the W3C flags low bit — propagated so every service in the
    trace makes the same record/drop decision.
    """
    trace_id: str
    span_id: str
    sampled: bool = True


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    start: int
    end: int
    attributes: dict = field(default_factory=dict)

    @property
    def duration(self) -> int:
        return self.end - self.start


# --- W3C traceparent inject/extract -----------------------------------------

def inject_traceparent(ctx: SpanContext) -> dict[str, str]:
    """Serialize a span context into the W3C `traceparent` header (what a
    client library puts on the outbound HTTP/gRPC request)."""
    flags = "01" if ctx.sampled else "00"
    return {"traceparent": f"00-{ctx.trace_id}-{ctx.span_id}-{flags}"}


def extract_traceparent(headers: dict[str, str]) -> Optional[SpanContext]:
    """Parse an inbound `traceparent` header back into a SpanContext (what the
    callee does to continue the trace). Returns None if absent/malformed —
    which is how a trace SPLITS when a hop forgets to forward the header."""
    raw = headers.get("traceparent")
    if not raw:
        return None
    parts = raw.split("-")
    if len(parts) != 4 or parts[0] != "00":
        return None
    _, trace_id, span_id, flags = parts
    return SpanContext(trace_id=trace_id, span_id=span_id,
                       sampled=(int(flags, 16) & 0x01) == 1)


# --- A tiny tracer (per service) --------------------------------------------

class Tracer:
    """Creates spans. span_ids are a deterministic sequence so the demo is
    reproducible (a real tracer uses random 64-bit ids)."""

    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self._seq = 0
        self.spans: list[Span] = []

    def _next_span_id(self) -> str:
        self._seq += 1
        return f"{self._seq:016d}"

    def start_span(self, name: str, parent: Optional[SpanContext],
                   start: int, end: int, **attrs) -> Span:
        span = Span(name=name, trace_id=self.trace_id,
                    span_id=self._next_span_id(),
                    parent_span_id=(parent.span_id if parent else None),
                    start=start, end=end, attributes=dict(attrs))
        self.spans.append(span)
        return span

    def context_of(self, span: Span, sampled: bool = True) -> SpanContext:
        return SpanContext(span.trace_id, span.span_id, sampled)


# --- Critical path over a span tree -----------------------------------------

def build_children(spans: list[Span]) -> dict[Optional[str], list[Span]]:
    children: dict[Optional[str], list[Span]] = {}
    for s in spans:
        children.setdefault(s.parent_span_id, []).append(s)
    return children


def orphan_spans(spans: list[Span]) -> list[Span]:
    """Spans whose parent_span_id points at a span NOT in the collected set —
    the fingerprint of broken propagation (the parent was dropped, or the child
    was created in the wrong trace). A root span (parent_span_id None) is not an
    orphan. A rising orphan ratio is the leading indicator that a hop stopped
    forwarding the traceparent."""
    ids = {s.span_id for s in spans}
    return [s for s in spans
            if s.parent_span_id is not None and s.parent_span_id not in ids]


def critical_path(spans: list[Span]) -> list[str]:
    """The chain of span names whose timing determined total latency.

    From the root, at each level we descend into the child whose subtree ends
    LATEST (the one on the wall-clock-limiting path). Parallel siblings that
    finish earlier are NOT on the critical path — optimizing them is wasted.
    """
    if not spans:
        return []
    children = build_children(spans)
    roots = children.get(None, [])
    if not roots:
        return []
    root = max(roots, key=lambda s: s.end)

    def subtree_end(s: Span) -> int:
        kids = children.get(s.span_id, [])
        return max([s.end] + [subtree_end(k) for k in kids])

    path = []
    node = root
    while node is not None:
        path.append(node.name)
        kids = children.get(node.span_id, [])
        if not kids:
            break
        # descend into the child whose subtree finishes latest
        node = max(kids, key=subtree_end)
    return path


# --- Demos ------------------------------------------------------------------

def demo_context_propagation() -> None:
    """The traceparent header carries trace_id/span_id/sampled across a hop."""
    ctx = SpanContext(trace_id="a" * 32, span_id="00000000000000ab", sampled=True)
    headers = inject_traceparent(ctx)
    assert headers["traceparent"] == f"00-{'a'*32}-00000000000000ab-01"
    # Downstream service extracts it and continues the SAME trace.
    got = extract_traceparent(headers)
    assert got.trace_id == ctx.trace_id and got.span_id == ctx.span_id
    assert got.sampled is True
    print("[ok] W3C traceparent inject/extract:", headers["traceparent"])


def demo_broken_propagation_splits_trace() -> None:
    """If a hop drops the header, the callee can't join — the trace splits."""
    assert extract_traceparent({}) is None
    assert extract_traceparent({"traceparent": "garbage"}) is None
    print("[ok] missing/garbled traceparent => trace splits (a real bug)")


def demo_sampled_flag_propagates() -> None:
    """The sampled bit is shared so all services record-or-drop together."""
    not_sampled = SpanContext("b" * 32, "0000000000000001", sampled=False)
    downstream = extract_traceparent(inject_traceparent(not_sampled))
    assert downstream.sampled is False   # whole trace agrees to drop
    print("[ok] sampled flag propagates (all hops agree to record/drop)")


def demo_distributed_trace_across_services() -> None:
    """Two services, one trace: gateway calls orders; spans share trace_id and
    the child is parented via the propagated context."""
    tracer = Tracer(trace_id="c" * 32)          # trace shared by all services
    # Service A: gateway root span.
    gw = tracer.start_span("gateway", parent=None, start=0, end=100)
    # A injects context; B (orders service) extracts and continues.
    headers = inject_traceparent(tracer.context_of(gw))
    ctx_in_b = extract_traceparent(headers)
    orders = tracer.start_span("orders", parent=ctx_in_b, start=30, end=95)
    # orders fans out to db and cache in PARALLEL.
    db = tracer.start_span("db", parent=tracer.context_of(orders), start=35, end=60)
    cache = tracer.start_span("cache", parent=tracer.context_of(orders), start=60, end=70)
    auth = tracer.start_span("auth", parent=tracer.context_of(gw), start=10, end=30)

    all_spans = tracer.spans
    # Same trace_id everywhere; parent links are correct.
    assert all(s.trace_id == "c" * 32 for s in all_spans)
    assert orders.parent_span_id == gw.span_id
    assert db.parent_span_id == orders.span_id
    assert gw.parent_span_id is None
    print(f"[ok] distributed trace: {len(all_spans)} spans, one trace_id, tree linked")
    return all_spans


def demo_critical_path() -> None:
    """The path that determined latency; a parallel sibling is off it."""
    spans = demo_distributed_trace_across_services()
    path = critical_path(spans)
    # gateway -> orders -> db  (db 35..60 ends at 60, after cache's 70? cache
    # ends at 70 > db 60, so cache is actually the limiting child).
    assert path[0] == "gateway"
    assert path[1] == "orders"
    # cache (ends 70) finishes after db (ends 60), so cache is on critical path.
    assert path[-1] == "cache", path
    # 'auth' ran early (10..30) in parallel and is NOT on the critical path.
    assert "auth" not in path
    assert "db" not in path              # db finished before its sibling cache
    print(f"[ok] critical path = {' -> '.join(path)}  (auth & db are off it)")


def demo_correlation_id() -> None:
    """One trace_id/span_id ties a metric exemplar to a trace to its logs."""
    tracer = Tracer(trace_id="d" * 32)
    span = tracer.start_span("checkout", parent=None, start=0, end=42)
    # A log line and a metric exemplar both reference the SAME ids.
    log_line = {"msg": "slow checkout", "trace_id": span.trace_id,
                "span_id": span.span_id}
    metric_exemplar = {"le": "0.05", "trace_id": span.trace_id}
    assert log_line["trace_id"] == metric_exemplar["trace_id"] == span.trace_id
    print("[ok] correlation: metric exemplar -> trace -> log share trace_id")


def demo_context_propagation_builds_one_trace() -> None:
    """Producer injects the traceparent into a queue message; the consumer
    (a separate process, modeled by a second tracer using the EXTRACTED
    trace_id) continues the SAME trace. Result: one trace_id, a connected tree,
    zero orphans."""
    prod = Tracer(trace_id="e" * 32)
    publish = prod.start_span("publish", parent=None, start=0, end=5)
    message = {"body": "order-123", **inject_traceparent(prod.context_of(publish))}

    ctx = extract_traceparent(message)
    cons = Tracer(trace_id=ctx.trace_id)         # SAME trace, pulled off the msg
    cons._seq = 100                              # avoid span_id collision (2 procs)
    consume = cons.start_span("consume", parent=ctx, start=20, end=40)

    all_spans = prod.spans + cons.spans
    assert len({s.trace_id for s in all_spans}) == 1        # ONE trace
    assert consume.parent_span_id == publish.span_id        # linked across hop
    assert orphan_spans(all_spans) == []
    print("[ok] propagation across a queue => one trace_id, connected, no orphans")


def demo_broken_propagation_orphans_spans() -> None:
    """The consumer forgets to extract the traceparent (or an async hop drops
    it). It starts a fresh root, so the request SPLITS into two disconnected
    traces and the downstream work is orphaned from its caller."""
    prod = Tracer(trace_id="f" * 32)
    publish = prod.start_span("publish", parent=None, start=0, end=5)
    message = {"body": "order-123"}              # traceparent NOT injected (bug)

    ctx = extract_traceparent(message)
    assert ctx is None                           # nothing to continue
    cons = Tracer(trace_id="9" * 32)             # consumer invents a NEW trace
    cons.start_span("consume", parent=None, start=20, end=40)

    all_spans = prod.spans + cons.spans
    # Two distinct trace_ids: the trace ends at the first hop; the consumer work
    # is a separate, disconnected trace.
    assert len({s.trace_id for s in all_spans}) == 2

    # Subtler variant: the child keeps the trace_id but its parent span was
    # dropped in transit, leaving a dangling parent_span_id — a true ORPHAN.
    dangling = Span(name="child", trace_id="f" * 32, span_id="0000000000000099",
                    parent_span_id="0000000000000042", start=1, end=2)
    assert orphan_spans([publish, dangling]) == [dangling]
    print("[ok] dropped traceparent => split trace + orphan span (ends at first hop)")


def demo_head_vs_tail_sampling_keeps_errors() -> None:
    """At 1%, HEAD sampling loses almost every error trace (it decided at the
    root before the outcome was known); TAIL sampling keeps them all."""
    traces = {str(i): {"error": i in (10, 20, 30, 40, 50)} for i in range(100)}
    error_ids = {tid for tid, t in traces.items() if t["error"]}
    assert len(error_ids) == 5

    # HEAD: keep 1% by a consistent hash of the trace_id, at the root.
    head_kept = {tid for tid in traces if int(tid) % 100 < 1}
    head_errors_kept = head_kept & error_ids
    assert head_errors_kept == set(), head_errors_kept       # lost them all

    # TAIL: buffer the whole trace, keep all errors + 1% of the rest.
    tail_kept = {tid for tid, t in traces.items()
                 if t["error"] or int(tid) % 100 < 1}
    assert error_ids <= tail_kept                            # every error kept
    print(f"[ok] head kept {len(head_errors_kept)}/5 error traces; tail kept 5/5")


def demo_tail_sampling_needs_trace_aware_routing() -> None:
    """Round-robin splits a trace's spans across Collectors, so the tail sampler
    never sees the whole trace; a trace_id-keyed router keeps them together."""
    tracer = Tracer(trace_id="7" * 32)
    root = tracer.start_span("gateway", parent=None, start=0, end=100)
    for i in range(5):
        tracer.start_span(f"svc{i}", parent=tracer.context_of(root),
                          start=i, end=i + 10)
    spans = tracer.spans
    n = 3

    # Round-robin: span i -> collector (i % n). The trace lands on many.
    rr: dict[int, list[Span]] = {}
    for i, s in enumerate(spans):
        rr.setdefault(i % n, []).append(s)
    rr_collectors = {c for c, ss in rr.items()
                     if any(s.trace_id == "7" * 32 for s in ss)}
    assert len(rr_collectors) > 1                            # trace is SPLIT

    # trace_id-keyed: every span of a trace hashes to the same collector.
    tid_route: dict[int, list[Span]] = {}
    for s in spans:
        tid_route.setdefault(int(s.trace_id, 16) % n, []).append(s)
    assert len(tid_route) == 1                               # one collector only
    only = next(iter(tid_route.values()))
    assert len(only) == len(spans)                           # the WHOLE trace
    print("[ok] round-robin splits a trace; trace_id routing keeps it whole")


def main() -> None:
    demo_context_propagation()
    demo_broken_propagation_splits_trace()
    demo_sampled_flag_propagates()
    demo_distributed_trace_across_services()
    demo_critical_path()
    demo_correlation_id()
    demo_context_propagation_builds_one_trace()
    demo_broken_propagation_orphans_spans()
    demo_head_vs_tail_sampling_keeps_errors()
    demo_tail_sampling_needs_trace_aware_routing()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real OTel SDKs run inside each service and propagate context automatically
#   via instrumentation libraries (HTTP/gRPC/DB clients inject/extract for you);
#   here we inject/extract by hand and pass a dict as the "wire".
# - trace_id/span_id are random 128/64-bit values; we use fixed sequences for
#   determinism. Real timestamps are wall-clock nanoseconds; we use ints.
# - Tail sampling, batching, ret/exporting, and attribute scrubbing happen in the
#   Collector process; we don't model the Collector, only the propagation + tree
#   + critical path it depends on.
# - Real critical-path analysis accounts for async gaps, queueing, and clock
#   skew across hosts; our tree assumes a shared clock and clean parent links.
# - Real head/consistent sampling hashes the 128-bit trace_id against a ratio
#   threshold; we use `int(tid) % 100 < 1` on integer ids for a legible 1%. Real
#   tail sampling buffers spans in the Collector under a memory/time budget and
#   the trace_id router is a load-balancing exporter; we model only the routing
#   property (whole trace to one collector) that the sampler depends on.
# - Queue propagation in reality uses a span LINK (a cross-trace reference) when
#   the consumer runs much later; our demo shows only the parent/child join and
#   its broken (split-trace) counterpart.

# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A trace = many spans sharing a trace_id; each span has its own span_id and a
#   parent_span_id, forming a tree. The root is the request entry point.
# - Context PROPAGATION makes it distributed: inject the W3C `traceparent`
#   (trace_id + span_id + sampled flag) on outbound calls, extract it on inbound.
#   Forget to forward it and the trace splits — partial traces are a real bug.
# - Sampling is mandatory at scale: HEAD (decide at root, cheap, uniform) vs TAIL
#   (buffer the whole trace in the Collector, keep errors/slow — costly). The
#   sampled flag propagates so all services agree.
# - Three pillars correlate via ids: a metric exemplar's trace_id → the trace →
#   the slow span's logs (shared trace_id/span_id). That linkage is the payoff.
# - The CRITICAL PATH is the timing-limiting chain; optimizing a span running in
#   PARALLEL with a longer sibling does nothing for user latency.
# - Traces are a diagnostic SAMPLE, not a ledger — alert on metrics (Day 14),
#   drill in with traces; watch Collector drop/refuse counters or you lose data.
# - Tail sampling ("keep all errors, 1% of the rest") needs a trace_id-keyed
#   router: every span of a trace must hit the SAME Collector or the sampler
#   sees a fragment. Round-robin silently breaks it.
# - Broken propagation across an async/queue boundary is THE classic bug: the
#   trace ends at the first hop and spans orphan. Inject on publish, extract on
#   consume; use a span LINK for a late or fan-out consumer.
# - Three signals answer three questions: metrics = is it broken, traces = where,
#   logs = why. They correlate by trace_id; tracing does not replace the others.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Sigelman et al., "Dapper, a Large-Scale Distributed Systems
#   Tracing Infrastructure" (2010) — the paper that defined
#   spans/traces and low-overhead sampling —
#   https://research.google/pubs/pub36356/
# - OpenTelemetry docs, "Traces" — the span data model (trace_id,
#   span_id, parent, attributes/events) this file builds —
#   https://opentelemetry.io/docs/concepts/signals/traces/
# - W3C Trace Context specification — the exact `traceparent` header
#   format for context propagation across services —
#   https://www.w3.org/TR/trace-context/
# - OpenTelemetry docs, "Sampling" — head vs tail sampling and the
#   sampled-flag propagation trade-off —
#   https://opentelemetry.io/docs/concepts/sampling/
# - OpenTelemetry Collector, "Tail Sampling Processor" — the buffer-then-decide
#   policies (keep errors/slow) and why spans of a trace must reach one instance
#   (pair with the loadbalancing exporter) —
#   https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/processor/tailsamplingprocessor
# - OpenTelemetry docs, "Context propagation" — inject/extract, the propagators,
#   and why an unpropagated async boundary breaks a trace —
#   https://opentelemetry.io/docs/concepts/context-propagation/
# =============================================================================

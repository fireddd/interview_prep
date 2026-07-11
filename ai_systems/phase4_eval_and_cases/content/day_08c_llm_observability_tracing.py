"""
=============================================================================
Day 08c — LLM Observability & Tracing: see what production is doing
=============================================================================

Probed at: Databricks, Glean, and any team running an LLM/RAG/agent product —
"it works in the demo; how do you know what it's doing for real users, and how do
you debug the one bad answer out of a million?" Day 08 evaluated OFFLINE on a
golden set. This lesson is the ONLINE half: instrumenting each live request so you
can attribute latency and cost, catch quality regressions in production, and pull
up the exact trace behind a complaint.

-----------------------------------------------------------------------------
WHY LLM APPS NEED THEIR OWN OBSERVABILITY (the problem)
-----------------------------------------------------------------------------
Classic observability is the three pillars — TRACES (the path of one request),
METRICS (aggregates over many), LOGS (discrete events). LLM apps add signals a
normal service doesn't have and needs:
  - TOKENS and COST per step (input/output/cached), because that IS the bill.
  - The PROMPT and RESPONSE captured at each model call (you literally cannot
    debug a bad answer without seeing what went in and came out).
  - EVAL SCORES as first-class metrics (faithfulness, a thumbs-up rate) — online
    quality, not just latency/errors.
A single user request is a MULTI-STEP pipeline (embed -> retrieve -> rerank ->
generate, or a multi-turn agent loop), so the unit of debugging is a TRACE: a
tree of SPANS, one per step, each carrying its latency, tokens, cost, and I/O.

-----------------------------------------------------------------------------
WHAT A TRACE BUYS YOU
-----------------------------------------------------------------------------
  1. LATENCY ATTRIBUTION — the trace decomposes end-to-end p99 into stages, so you
     fix the actual bottleneck instead of guessing ("rerank is 60% of the time,"
     not "it feels slow").
  2. COST ATTRIBUTION — sum tokens*price across spans to get cost-per-request, then
     per-feature/tenant; the lever Day 15 optimizes only exists if you measure it.
  3. QUALITY DEBUGGING — attach the eval score (or a user's thumbs-down) to the
     trace, so "this answer was wrong" becomes "here's the retrieved context and
     the exact prompt that produced it" — you localize (Day 08) on REAL traffic.
  4. ONLINE EVAL / DRIFT — emit faithfulness / success as metrics and alert when
     they drop, catching regressions the offline golden set (a stale snapshot)
     never covers.

-----------------------------------------------------------------------------
SAMPLING — you can't store every trace at scale
-----------------------------------------------------------------------------
At high QPS, keeping the full prompt/response for every request is expensive.
SAMPLE: keep a small % of normal traces for baselines, but ALWAYS keep the
interesting ones — errors, guardrail blocks, thumbs-down, and high-latency/cost
outliers (tail-based sampling). You keep debuggability where it matters without
paying to store everything.

This is a CLEARLY-LABELED IN-PROCESS MODEL. We build a tiny tracer (spans with
latency/tokens/cost), then: decompose a request's latency to find the bottleneck,
compute cost-per-request, roll span metrics up across many requests, and show
tail-based sampling keeping the errors while dropping most successes.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

# Toy price sheet ($ per token), input vs output (output costs more — Day 15).
PRICE_IN = 0.000_001
PRICE_OUT = 0.000_003


@dataclass
class Span:
    name: str                      # e.g. "retrieve", "rerank", "generate"
    latency_ms: float
    tokens_in: int = 0
    tokens_out: int = 0
    prompt: str = ""               # captured I/O (for debugging a model call)
    response: str = ""

    def cost(self) -> float:
        return self.tokens_in * PRICE_IN + self.tokens_out * PRICE_OUT


@dataclass
class Trace:
    """One request's spans + request-level metadata (the eval score, user verdict,
    whether it errored) — the unit of debugging and of sampling."""
    request_id: str
    spans: List[Span] = field(default_factory=list)
    faithfulness: Optional[float] = None      # online eval score (Day 08)
    thumbs_down: bool = False
    error: bool = False

    def add(self, span: Span) -> None:
        self.spans.append(span)

    def total_latency_ms(self) -> float:
        # spans on the critical path sum (Day 01's latency-budget rule)
        return sum(s.latency_ms for s in self.spans)

    def total_cost(self) -> float:
        return sum(s.cost() for s in self.spans)

    def total_tokens(self) -> int:
        return sum(s.tokens_in + s.tokens_out for s in self.spans)

    def bottleneck(self) -> Span:
        return max(self.spans, key=lambda s: s.latency_ms)


def rollup(traces: List[Trace]) -> Dict[str, float]:
    """METRICS from many TRACES: fleet aggregates a dashboard would show."""
    n = len(traces)
    if n == 0:
        return {}
    per_stage: Dict[str, float] = {}
    for t in traces:
        for s in t.spans:
            per_stage[s.name] = per_stage.get(s.name, 0.0) + s.latency_ms
    faiths = [t.faithfulness for t in traces if t.faithfulness is not None]
    return {
        "requests": float(n),
        "avg_latency_ms": sum(t.total_latency_ms() for t in traces) / n,
        "avg_cost": sum(t.total_cost() for t in traces) / n,
        "error_rate": sum(1 for t in traces if t.error) / n,
        "avg_faithfulness": (sum(faiths) / len(faiths)) if faiths else float("nan"),
        # which stage dominates total latency across the fleet
        "hot_stage": max(per_stage, key=per_stage.get),
    }


def should_keep(trace: Trace, sample_rate: float, salt: int) -> bool:
    """TAIL-BASED sampling: ALWAYS keep the interesting traces (errors, thumbs-
    down, guardrail issues); keep only a `sample_rate` fraction of the rest via a
    deterministic hash (no RNG, so it's reproducible)."""
    if trace.error or trace.thumbs_down:
        return True
    # deterministic hash (Python's hash() is salted per process) so sampling is
    # reproducible: fold the id + salt into a stable bucket.
    h = salt
    for ch in trace.request_id:
        h = (h * 131 + ord(ch)) & 0xFFFFFFFF
    bucket = (h % 100) / 100.0
    return bucket < sample_rate


# --- demos -------------------------------------------------------------------

def _rag_trace(rid: str, retrieve_ms, rerank_ms, gen_ms, tin, tout,
               faith=1.0, thumbs_down=False, error=False) -> Trace:
    t = Trace(rid, faithfulness=faith, thumbs_down=thumbs_down, error=error)
    t.add(Span("embed_query", 4.0, tokens_in=8))
    t.add(Span("retrieve", retrieve_ms))
    t.add(Span("rerank", rerank_ms))
    t.add(Span("generate", gen_ms, tokens_in=tin, tokens_out=tout,
              prompt="context+question", response="the answer"))
    return t


def demo_latency_attribution() -> None:
    # The trace decomposes end-to-end latency; you fix the real bottleneck.
    t = _rag_trace("r1", retrieve_ms=20, rerank_ms=120, gen_ms=300, tin=1500, tout=200)
    total = t.total_latency_ms()
    assert abs(total - (4 + 20 + 120 + 300)) < 1e-9
    assert t.bottleneck().name == "generate"       # 300ms dominates
    gen_share = t.bottleneck().latency_ms / total
    assert gen_share > 0.5
    print(f"[ok] latency attribution: total {total:.0f}ms, bottleneck='"
          f"{t.bottleneck().name}' at {gen_share*100:.0f}% — fix that stage, not a guess")


def demo_cost_per_request() -> None:
    # Cost = sum of tokens*price across spans; output tokens dominate.
    t = _rag_trace("r2", 20, 100, 250, tin=2000, tout=500)
    cost = t.total_cost()
    expected = 8 * PRICE_IN + (2000 * PRICE_IN + 500 * PRICE_OUT)
    assert abs(cost - expected) < 1e-12
    # output (500*3e-6=1.5e-3) costs more than input (2008*1e-6≈2e-3)? check share
    out_cost = 500 * PRICE_OUT
    assert out_cost > 500 * PRICE_IN                # per-token, output is 3x
    print(f"[ok] cost attribution: ${cost*1000:.3f} per request "
          f"(output tokens billed at {PRICE_OUT/PRICE_IN:.0f}x input) — the number "
          f"Day 15 optimizes only exists because you traced it")


def demo_rollup_metrics_and_drift() -> None:
    # Aggregate many traces into the dashboard: hot stage, error rate, and the
    # online faithfulness metric that catches drift the golden set misses.
    good = [_rag_trace(f"g{i}", 20, 130, 200, 1000, 150, faith=0.95) for i in range(20)]
    bad = [_rag_trace(f"b{i}", 20, 130, 200, 1000, 150, faith=0.4,
                      thumbs_down=True) for i in range(5)]
    m = rollup(good + bad)
    assert m["hot_stage"] == "generate"            # 200ms*25 is the fleet hot spot
    assert m["avg_faithfulness"] < 0.9             # dragged down -> alert-worthy
    print(f"[ok] rollup: {int(m['requests'])} reqs, hot stage='{m['hot_stage']}', "
          f"avg faithfulness {m['avg_faithfulness']:.2f} (below baseline -> "
          f"drift alert the offline golden set wouldn't catch)")


def demo_tail_based_sampling() -> None:
    # Keep ALL errors/thumbs-down; sample a small fraction of the rest.
    traces = [_rag_trace(f"ok{i}", 20, 100, 200, 900, 120) for i in range(100)]
    traces += [_rag_trace(f"err{i}", 20, 100, 200, 900, 120, error=True) for i in range(5)]
    kept = [t for t in traces if should_keep(t, sample_rate=0.1, salt=7)]
    kept_errors = [t for t in kept if t.error]
    assert len(kept_errors) == 5                   # every error kept
    assert len(kept) < len(traces)                 # most successes dropped
    print(f"[ok] tail-based sampling: kept all {len(kept_errors)} errors + "
          f"{len(kept)-5} sampled successes = {len(kept)}/{len(traces)} traces "
          f"stored (debuggability where it matters, not the full firehose)")


def demo_debug_a_bad_answer() -> None:
    # The payoff: a thumbs-down request carries the exact prompt/response and the
    # retrieved context, so "it was wrong" becomes a localizable trace (Day 08).
    t = _rag_trace("complaint-42", 20, 100, 280, 1800, 90, faith=0.3, thumbs_down=True)
    gen = next(s for s in t.spans if s.name == "generate")
    assert gen.prompt and gen.response             # I/O captured for debugging
    assert t.faithfulness < 0.5                     # low faithfulness -> generator/grounding
    print(f"[ok] debug: complaint '{t.request_id}' -> faithfulness {t.faithfulness} "
          f"with the prompt+response captured -> localize to grounding (Day 08), "
          f"not a needle-in-a-haystack log search")


def main() -> None:
    demo_latency_attribution()
    demo_cost_per_request()
    demo_rollup_metrics_and_drift()
    demo_tail_based_sampling()
    demo_debug_a_bad_answer()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - LLM observability is the three pillars — TRACES, METRICS, LOGS — plus signals
#   a normal service lacks: TOKENS/COST per step, the PROMPT+RESPONSE captured at
#   each model call, and EVAL SCORES (faithfulness, thumbs) as first-class metrics.
# - A request is a multi-step pipeline, so the unit of debugging is a TRACE: a tree
#   of SPANS, each with latency, tokens, cost, and I/O. It buys you LATENCY
#   attribution (fix the real bottleneck), COST attribution (per request/feature/
#   tenant — the lever Day 15 needs), and QUALITY debugging (attach the eval score/
#   verdict, then localize per Day 08 on REAL traffic).
# - ONLINE eval: emit faithfulness/success as metrics and alert on drops — catches
#   regressions the offline golden set (a stale snapshot) never covers.
# - SAMPLE at scale: keep a small % of normal traces but ALWAYS keep the
#   interesting ones (errors, guardrail blocks, thumbs-down, latency/cost
#   outliers) — tail-based sampling keeps debuggability without storing everything.
# - The tell: "how would you debug ONE bad answer out of a million?" -> pull its
#   trace (prompt, retrieved context, response, scores), not grep the logs.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OpenTelemetry — GenAI semantic conventions (spans/attributes for LLM calls:
#   tokens, model, cost) — https://opentelemetry.io/docs/specs/semconv/gen-ai/
# - LangSmith / Langfuse — tracing, online eval, and prompt/response capture for
#   LLM apps — https://docs.langchain.com/langsmith/  /  https://langfuse.com/docs
# - "Tail-based sampling" — keep the interesting traces at scale (OTel Collector).
# =============================================================================

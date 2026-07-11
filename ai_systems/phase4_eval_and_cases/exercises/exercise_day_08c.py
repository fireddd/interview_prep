"""
Exercise — Day 8c: LLM tracing (cost, bottleneck, tail-based sampling)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the core of a tracer: per-request COST from span tokens, the latency
BOTTLENECK span, and TAIL-BASED sampling (always keep the interesting traces,
sample the rest). These are what make an LLM app debuggable and cost-controlled
in production.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What signals does LLM observability add on top of the classic three pillars
    (traces/metrics/logs)?
Q2. What is the unit of debugging for a multi-step LLM request, and why?
Q3. What three things does a trace let you attribute or do?
Q4. Why must you sample at scale, and what must you NEVER drop?
Q5. How do you debug ONE bad answer out of a million?

--- ANSWERS ---
A1. Tokens and COST per step, the PROMPT+RESPONSE captured at each model call, and
    EVAL SCORES (faithfulness, thumbs) as first-class metrics — none of which a
    normal service emits but all of which you need to debug/cost an LLM app.
A2. A TRACE — a tree of SPANS, one per step (embed/retrieve/rerank/generate or an
    agent loop) — because the request is a multi-step pipeline; you debug the path,
    not a single call.
A3. LATENCY attribution (fix the real bottleneck), COST attribution (per request/
    feature/tenant — the lever Day 15 needs), and QUALITY debugging / online eval
    (attach the score, localize on real traffic, alert on drift).
A4. Storing full prompt/response for every request at high QPS is too expensive.
    NEVER drop the interesting traces — errors, guardrail blocks, thumbs-down, and
    latency/cost outliers (tail-based sampling); sample only the normal ones.
A5. Pull its TRACE: the retrieved context, the exact prompt and response, and the
    eval scores — then localize (Day 08). Not a grep through logs.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Each span is a dict: {"name": str, "latency_ms": float, "tokens_in": int,
"tokens_out": int}. Prices: input PRICE_IN, output PRICE_OUT per token.
Implement:
  trace_cost(spans) -> float : sum over spans of tin*PRICE_IN + tout*PRICE_OUT.
  bottleneck(spans) -> str   : name of the span with the highest latency_ms.
  should_keep(trace, sample_rate) -> bool
    trace is {"request_id": str, "error": bool, "thumbs_down": bool}. Return True
    if error or thumbs_down (always keep); else keep a deterministic `sample_rate`
    fraction using the provided stable_bucket(request_id).
"""

from __future__ import annotations

from typing import Dict, List

PRICE_IN = 0.000_001
PRICE_OUT = 0.000_003


def stable_bucket(request_id: str) -> float:
    """Deterministic [0,1) bucket for an id (Python's hash() is per-process
    salted, so we roll our own)."""
    h = 0
    for ch in request_id:
        h = (h * 131 + ord(ch)) & 0xFFFFFFFF
    return (h % 100) / 100.0


def trace_cost(spans: List[Dict]) -> float:
    # TODO(you): sum tin*PRICE_IN + tout*PRICE_OUT over spans. Remove & implement.
    raise NotImplementedError


def bottleneck(spans: List[Dict]) -> str:
    # TODO(you): name of the highest-latency span. Remove & implement.
    raise NotImplementedError


def should_keep(trace: Dict, sample_rate: float) -> bool:
    # TODO(you): always keep error/thumbs_down; else keep a deterministic
    # sample_rate fraction via stable_bucket. Remove & implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_trace_cost(spans):
    return sum(s.get("tokens_in", 0) * PRICE_IN + s.get("tokens_out", 0) * PRICE_OUT
               for s in spans)


def _ref_bottleneck(spans):
    return max(spans, key=lambda s: s["latency_ms"])["name"]


def _ref_should_keep(trace, sample_rate):
    if trace.get("error") or trace.get("thumbs_down"):
        return True
    return stable_bucket(trace["request_id"]) < sample_rate


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    spans = [
        {"name": "embed", "latency_ms": 4.0, "tokens_in": 8, "tokens_out": 0},
        {"name": "retrieve", "latency_ms": 20.0, "tokens_in": 0, "tokens_out": 0},
        {"name": "rerank", "latency_ms": 120.0, "tokens_in": 0, "tokens_out": 0},
        {"name": "generate", "latency_ms": 300.0, "tokens_in": 1500, "tokens_out": 200},
    ]
    # cost = 8*in + 1500*in + 200*out
    expected = 1508 * PRICE_IN + 200 * PRICE_OUT
    assert abs(_ref_trace_cost(spans) - expected) < 1e-12
    assert _ref_bottleneck(spans) == "generate"        # 300ms dominates

    # sampling: always keep errors/thumbs-down; sample the rest deterministically
    err = {"request_id": "e1", "error": True, "thumbs_down": False}
    td = {"request_id": "t1", "error": False, "thumbs_down": True}
    assert _ref_should_keep(err, 0.0) is True           # kept despite 0% rate
    assert _ref_should_keep(td, 0.0) is True
    # a normal trace: keep iff its stable bucket falls under the rate
    normal = {"request_id": "n1", "error": False, "thumbs_down": False}
    assert _ref_should_keep(normal, 1.0) is True        # 100% -> always
    assert _ref_should_keep(normal, 0.0) is False       # 0% -> never
    # determinism: same id -> same decision across calls
    assert _ref_should_keep(normal, 0.5) == _ref_should_keep(normal, 0.5)
    # keeping is monotonic in the rate for a fixed id
    kept_low = _ref_should_keep(normal, 0.3)
    kept_high = _ref_should_keep(normal, 0.9)
    assert not kept_low or kept_high

    # match the student stubs if implemented
    try:
        c = trace_cost(spans)
    except NotImplementedError:
        c = None
    if c is not None:
        assert abs(trace_cost(spans) - expected) < 1e-12
        assert bottleneck(spans) == "generate"
        assert should_keep(err, 0.0) is True
        assert should_keep(normal, 0.0) is False


if __name__ == "__main__":
    tests()
    print("All tests passed.")

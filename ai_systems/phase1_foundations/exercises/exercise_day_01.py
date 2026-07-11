"""
Exercise — Day 1: The ML / AI Systems Design Frame (online funnel & latency budget)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
An AI serving path is a FUNNEL of stages on the critical path:
candidate-generation -> rank -> generate. To first order the end-to-end p99 is
the SUM of the critical-path stage p99s. Your job is to (a) sum a funnel's
stage latencies and (b) decide whether a design fits its latency budget.

Then reproduce the classic self-catch: reranking only the TOP-K candidates fits
a budget, but reranking the WHOLE recall set blows it. You model the rerank
stage as `per_pair_ms * n_pairs`, so the number of pairs you feed it is the
lever the interviewer wants you to notice.

This is the AI-systems frame, not ML theory: you are budgeting a serving path
and catching the design that never shipped.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Name the three stages of the online funnel and each stage's job.
Q2. To first order, how does end-to-end p99 relate to the stages on the
    critical path — and why "critical path" rather than "all stages"?
Q3. What is the classic self-catch when budgeting an AI serving path, and which
    knob fixes it?
Q4. Reranking is ~ per_pair_cost * n_pairs. If a cross-encoder costs 0.8 ms/pair
    and your recall set is 5000 docs, why does reranking all of them blow a
    300 ms budget, and what do you rerank instead?
Q5. Besides latency, what single question must every AI-systems answer resolve,
    and why does omitting it read as "never shipped"?

--- ANSWERS ---
A1. CANDIDATE GENERATION (cheap, high-recall — narrow N to a few hundred/thousand),
    RANKING (expensive, precise — reorder the shortlist), and GENERATION / POLICY /
    GUARDRAILS (produce the answer, apply safety). Each gets a latency slice.
A2. End-to-end p99 is (to first order) the SUM of the p99s of the stages ON THE
    CRITICAL PATH — the sequential dependency chain the request must traverse.
    Work that runs OFF the critical path (async prefetch, parallel branches that
    aren't awaited) does not add to it, so you sum only the blocking chain.
A3. Don't run the expensive stage (rerank / LLM) over the WHOLE recall set — only
    over the TOP-K. The knob is k (how many candidates you feed the reranker).
A4. 0.8 ms/pair * 5000 = 4000 ms of rerank alone — an order of magnitude over a
    300 ms budget. Rerank only the top-k (e.g. 50): 0.8 * 50 = 40 ms, which fits
    beside embed + retrieve + generate.
A5. "How do you know it's good?" — a concrete METRIC (Recall@k, NDCG, faithfulness)
    plus an eval loop (golden set + A/B). A design with boxes-and-arrows but no
    eval story reads as never-shipped, because you can't detect a regression or
    bound hallucination without one.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement end_to_end_latency(stages):
  - `stages` is an ordered list of (name, p99_ms) tuples ON THE CRITICAL PATH.
  - Return the end-to-end p99 in ms = the SUM of the stage p99s.
Then fits_budget(stages, budget_ms) returns True iff the total <= budget_ms.
And rerank_ms(per_pair_ms, n_pairs) returns per_pair_ms * n_pairs so you can
build a funnel that reranks either the top-k or the whole recall set.
"""

from __future__ import annotations

from typing import List, Tuple

Stage = Tuple[str, float]


def end_to_end_latency(stages: List[Stage]) -> float:
    # TODO(you): return the SUM of the critical-path stage p99s.
    # Remove the line below and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_end_to_end_latency(stages: List[Stage]) -> float:
    return sum(p99 for _name, p99 in stages)


def _ref_fits_budget(stages: List[Stage], budget_ms: float) -> bool:
    return _ref_end_to_end_latency(stages) <= budget_ms


def _ref_rerank_ms(per_pair_ms: float, n_pairs: int) -> float:
    return per_pair_ms * n_pairs


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- end-to-end p99 is the SUM of the critical-path stages ----------------
    funnel: List[Stage] = [
        ("embed query", 8.0),
        ("ANN retrieve", 15.0),
        ("rerank top-50", 40.0),
        ("LLM generate (TTFT)", 220.0),
    ]
    assert _ref_end_to_end_latency(funnel) == 283.0
    # A well-split 300 ms chat-RAG design fits.
    assert _ref_fits_budget(funnel, 300.0) is True

    # --- rerank cost is per_pair_ms * n_pairs --------------------------------
    per_pair = 0.8
    assert _ref_rerank_ms(per_pair, 50) == 40.0
    assert _ref_rerank_ms(per_pair, 5000) == 4000.0

    # --- THE SELF-CATCH: rerank top-k fits, rerank the whole recall set blows -
    budget = 300.0
    top_k_funnel: List[Stage] = [
        ("embed query", 8.0),
        ("ANN retrieve", 15.0),
        ("rerank top-50", _ref_rerank_ms(per_pair, 50)),   # 40 ms
        ("LLM generate (TTFT)", 220.0),
    ]
    all_docs_funnel: List[Stage] = [
        ("embed query", 8.0),
        ("ANN retrieve", 15.0),
        ("rerank ALL 5000", _ref_rerank_ms(per_pair, 5000)),  # 4000 ms
        ("LLM generate (TTFT)", 220.0),
    ]
    assert _ref_fits_budget(top_k_funnel, budget) is True        # top-k fits
    assert _ref_fits_budget(all_docs_funnel, budget) is False    # whole set blows it
    # The ONLY thing that changed is how many pairs we fed the reranker.
    assert (_ref_end_to_end_latency(all_docs_funnel)
            - _ref_end_to_end_latency(top_k_funnel)) == 3960.0

    # --- off-critical-path work does not add: an empty chain costs 0 ----------
    assert _ref_end_to_end_latency([]) == 0.0


if __name__ == "__main__":
    tests()
    print("All tests passed.")

"""
=============================================================================
Day 01 — The ML / AI Systems Design Frame
=============================================================================

Probed at: Glean, Databricks, DE Shaw, Stripe, Uber, and any senior/staff loop
with an "AI system design" round ("design semantic search over our docs",
"design a recommendation system", "design an LLM-powered support agent").

This is NOT the ML-theory interview (derive backprop, explain attention). It is
the SYSTEMS interview for an AI product: retrieval, ranking, serving, and above
all EVALUATION and failure modes. The classic HLD 7-step frame (see
system_design/) still applies, but an AI system adds layers a pure-systems
answer misses, and rewards one habit above all others:

    ALWAYS answer "how do you know it's good?" with a METRIC and an EVAL LOOP.

Candidates who can draw the boxes but can't say how they'd measure quality,
detect regressions, or bound hallucination read as having never shipped an AI
system. That single axis separates strong from average here.

=============================================================================
THE FRAME (7 layers) — the skeleton of every AI-systems answer
=============================================================================

1) ML TASK & PRODUCT GOAL
   - What is predicted / retrieved / generated? (classification, ranking,
     retrieval, generation).
   - The PRODUCT metric it moves (task success, engagement, deflection rate) —
     NOT just the model metric. Interviewers probe the gap between the two.

2) NON-FUNCTIONAL REQUIREMENTS
   - Scale: QPS, corpus size (docs/items/users), growth.
   - Latency budget (end to end) and where it's spent.
   - Freshness: how stale can the index / features be? (seconds? hours? days?)
   - Quality & safety bar: accuracy target, hallucination tolerance, PII/ACLs.

3) DATA & LABELS
   - Where does training signal come from? (explicit labels, implicit feedback,
     LLM-as-judge, human raters).
   - LOG WHAT YOU SERVE so you can train on it later; beware training-serving skew.

4) OFFLINE ARCHITECTURE (built ahead of the request)
   - Ingestion → embedding / feature pipelines → index build → model training.
   - Batch vs streaming; how updates propagate; the rebuild vs incremental choice.

5) ONLINE ARCHITECTURE (the request path, under the latency budget)
   - The funnel: CANDIDATE GENERATION (cheap, high-recall) → RANKING (expensive,
     precise) → GENERATION / POLICY / GUARDRAILS. Assign each stage a latency slice.

6) EVALUATION  ← the round-winning layer
   - OFFLINE: golden/regression sets, retrieval metrics (Recall@k, MRR),
     generation metrics (faithfulness/groundedness), LLM-as-judge (calibrated).
   - ONLINE: A/B tests, task success, guardrail-block rate, user thumbs.
   - You need BOTH; the offline-online gap is real.

7) DEEP DIVE & FAILURE MODES
   - Pick the hard part and go deep. The AI-specific tails to have ready:
       * LONG-TAIL / out-of-distribution query (retrieval returns junk)
       * STALE INDEX (fresh content missing; the freshness/incremental-index story)
       * HALLUCINATION (answer not grounded in retrieved context)
       * PERMISSION LEAK (surfacing a doc the user can't see — the security round)
       * FEEDBACK LOOP (the model trains on its own biased outputs)

=============================================================================
HOW THIS DIFFERS FROM A PLAIN HLD ANSWER
=============================================================================
  Plain HLD                         AI systems adds
  ------------------------------    -----------------------------------------
  QPS, storage, latency             + corpus size, embedding dim, index memory
  cache hit rate                    + retrieval recall@k, ranking NDCG
  "is it up?" (availability)        + "is it RIGHT?" (quality eval loop)
  hot key / celebrity               + long-tail query, stale index, hallucination
  strong vs eventual consistency    + index freshness vs cost
  authЗ/authn                       + permission-AWARE retrieval (ACL at query time)

Below: a runnable model that (a) splits an end-to-end latency budget across the
online funnel and flags an over-budget design, and (b) scores a proposed design
against the 7-layer frame so you can *feel* which layers you skipped — the exact
layers interviewers ding you for omitting.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


# --- Model 1: the online latency budget across the funnel --------------------

@dataclass
class Stage:
    name: str
    p99_ms: float          # this stage's p99 latency contribution
    note: str = ""


class LatencyBudget:
    """An AI serving path is a pipeline; its end-to-end p99 is (to first order)
    the SUM of stage p99s on the critical path. Interviewers expect you to
    assign a budget per stage and notice when the design blows it."""

    def __init__(self, budget_ms: float):
        self.budget_ms = budget_ms
        self.stages: List[Stage] = []

    def add(self, name: str, p99_ms: float, note: str = "") -> "LatencyBudget":
        self.stages.append(Stage(name, p99_ms, note))
        return self

    def total_ms(self) -> float:
        return sum(s.p99_ms for s in self.stages)

    def within_budget(self) -> bool:
        return self.total_ms() <= self.budget_ms

    def report(self) -> str:
        lines = [f"  {s.name:<22} {s.p99_ms:>6.1f} ms  {s.note}" for s in self.stages]
        verdict = "WITHIN" if self.within_budget() else "OVER"
        return ("\n".join(lines)
                + f"\n  {'TOTAL':<22} {self.total_ms():>6.1f} ms  "
                  f"(budget {self.budget_ms:.0f} ms → {verdict})")


# --- Model 2: scoring a design against the 7-layer frame ---------------------

FRAME_LAYERS = [
    "task_and_goal",
    "nonfunctional",
    "data_and_labels",
    "offline_arch",
    "online_arch",
    "evaluation",
    "failure_modes",
]

# Layers a weak answer most often DROPS — and the ding for each.
CRITICAL_LAYERS = {
    "evaluation": "No eval loop — can't answer 'how do you know it's good?'",
    "failure_modes": "No failure modes — hallucination/stale-index/ACL unaddressed",
    "data_and_labels": "No data/label story — where does training signal come from?",
}


@dataclass
class DesignAnswer:
    """A candidate's answer, as the set of frame layers they actually covered."""
    covered: set = field(default_factory=set)


def score_answer(ans: DesignAnswer) -> Dict[str, object]:
    """Return coverage fraction, the layers missed, and the critical dings.
    Mirrors how an interviewer mentally checks off the frame."""
    missed = [layer for layer in FRAME_LAYERS if layer not in ans.covered]
    dings = [CRITICAL_LAYERS[layer] for layer in missed if layer in CRITICAL_LAYERS]
    return {
        "coverage": len(ans.covered) / len(FRAME_LAYERS),
        "missed": missed,
        "critical_dings": dings,
    }


# --- Demos -------------------------------------------------------------------

def demo_latency_budget_within() -> None:
    # A realistic 300 ms chat-RAG budget, well split.
    b = (LatencyBudget(300)
         .add("embed query", 8, "one forward pass")
         .add("ANN retrieve", 15, "vector index, nprobe tuned")
         .add("rerank top-50", 40, "cross-encoder on 50 pairs")
         .add("LLM generate (TTFT)", 220, "prefill + first token"))
    assert b.within_budget()
    print("[ok] chat-RAG design fits a 300 ms budget:")
    print(b.report())


def demo_latency_budget_over() -> None:
    # Same design but reranking EVERY retrieved doc instead of the top-k — a
    # classic over-budget mistake the interviewer wants you to catch yourself.
    b = (LatencyBudget(300)
         .add("embed query", 8)
         .add("ANN retrieve", 15)
         .add("rerank ALL 5000", 900, "cross-encoder on the whole recall set!")
         .add("LLM generate (TTFT)", 220))
    assert not b.within_budget()
    print("\n[ok] reranking the full recall set blows the budget — rerank only top-k:")
    print(b.report())


def demo_strong_answer_scores_high() -> None:
    strong = DesignAnswer(covered=set(FRAME_LAYERS))       # covered all 7
    r = score_answer(strong)
    assert r["coverage"] == 1.0
    assert r["critical_dings"] == []
    print("\n[ok] full-frame answer: coverage=100%, no critical dings")


def demo_weak_answer_gets_dinged() -> None:
    # The most common failure: great boxes-and-arrows, zero eval / failure modes.
    weak = DesignAnswer(covered={"task_and_goal", "nonfunctional",
                                 "offline_arch", "online_arch"})
    r = score_answer(weak)
    assert "evaluation" in r["missed"]
    assert "failure_modes" in r["missed"]
    assert any("how do you know it's good" in d for d in r["critical_dings"])
    print(f"[ok] boxes-only answer: coverage={r['coverage']:.0%}, "
          f"{len(r['critical_dings'])} critical dings:")
    for d in r["critical_dings"]:
        print(f"       - {d}")


def main() -> None:
    demo_latency_budget_within()
    demo_latency_budget_over()
    demo_strong_answer_scores_high()
    demo_weak_answer_gets_dinged()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The AI-systems round = HLD frame + FOUR extra layers: data/labels, an
#   offline pipeline, an online funnel, and (above all) an EVALUATION loop.
# - The habit that wins the round: answer "how do you know it's good?" with a
#   concrete metric (Recall@k, NDCG, faithfulness) AND an eval loop (golden set +
#   A/B). A design with no eval story reads as never-shipped.
# - The online path is a FUNNEL: candidate generation (cheap, high-recall) →
#   ranking (expensive, precise) → generation/guardrails. Give each a latency
#   slice; end-to-end p99 ≈ sum of critical-path stages.
# - The classic self-catch: don't run the expensive stage (rerank / LLM) over the
#   whole recall set — only over the top-k. The budget demo makes that visible.
# - Have the AI-specific failure tails ready: long-tail/OOD query, STALE INDEX,
#   HALLUCINATION (ungrounded answer), PERMISSION LEAK (ACL at query time), and
#   feedback loops. These are the "deep dive" the interviewer steers toward.
# - Log what you SERVE (features, retrieved context, outputs) — it's your future
#   training data and your defense against training-serving skew.
# - Product metric ≠ model metric. Name both and the gap between them.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Google (Zinkevich) — "Rules of Machine Learning" — 43 field-tested rules for
#   engineering an ML system: metrics first, pipelines, launch/iterate —
#   https://developers.google.com/machine-learning/guides/rules-of-ml
# - Eugene Yan — "System Design for Discovery" — the candidate-generation →
#   ranking funnel drawn end-to-end (the online-architecture layer) —
#   https://eugeneyan.com/writing/system-design-for-discovery/
# - Chip Huyen — "Building LLM Applications for Production" — eval loops,
#   latency budgets, and the failure modes an AI-systems answer must name —
#   https://huyenchip.com/2023/04/11/llm-engineering.html
# =============================================================================

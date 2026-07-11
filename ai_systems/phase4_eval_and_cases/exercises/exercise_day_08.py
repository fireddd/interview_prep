"""
Exercise — Day 8: Evaluating LLM & RAG Systems

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
A RAG system is RETRIEVER + GENERATOR, and a bad answer can come from either
half. You cannot fix what you cannot localize, so you build an eval stack that
scores both halves with NUMBERS, then routes the fix.

Implement three metrics and one localization rule:
  - recall_at_k(retrieved, relevant, k)  — did we FETCH the right context?
  - mrr(ranked, relevant)                — did we RANK a right doc near the top?
  - faithfulness(answer_claims, supported_flags) — are the answer's claims
    actually SUPPORTED by the retrieved context? (the anti-hallucination metric)
  - localize(recall, faithfulness, ...)  — given the scores, decide whether to
    fix the RETRIEVER or the GENERATOR.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why must you measure BOTH halves of a RAG system instead of just grading
    the final answer?
Q2. What is recall@k measuring, and why is it the dominant RAG retrieval metric
    (what can the generator NOT do if recall is low)?
Q3. What does MRR reward that a plain hit-rate does not, and what is 1/rank?
Q4. What is faithfulness/groundedness, and what kind of wrong answer does it
    catch that fluency and relevance miss?
Q5. State the localization rule: given (recall, faithfulness), when do you fix
    the retriever vs. the generator?

--- ANSWERS ---
A1. A bad answer can originate in the RETRIEVER (wrong/missing context) or the
    GENERATOR (context was fine, answer ignored/contradicted it). One score on
    the final answer can't tell you which half to fix — measuring both LOCALIZES
    the failure so you touch the right component.
A2. Recall@k = of the relevant docs, what fraction landed in the top k. It's
    dominant because if the answer's supporting doc is NOT retrieved, the
    generator physically cannot ground on it — no prompt trick recovers a doc
    that never entered the context window.
A3. MRR = mean of 1/rank_of_first_relevant, so it rewards putting a relevant doc
    NEAR THE TOP, not merely somewhere in the list. 1/rank is 1.0 if the first
    hit is at position 1, 0.5 at position 2, 0.33 at position 3, and so on.
A4. Faithfulness = fraction of the answer's claims that are actually SUPPORTED by
    the retrieved context — the anti-hallucination metric. It catches the fluent,
    relevant, CONFIDENTLY WRONG answer (an unsupported claim) that fluency and
    answer-relevance both wave through.
A5. LOW recall -> fix the RETRIEVER (index/chunking/embeddings): the doc isn't
    even reaching the generator. HIGH recall but LOW faithfulness -> fix the
    GENERATOR (prompt/grounding constraints): the context was there and the
    model still didn't ground on it.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement rag_eval(...) returning a dict with keys "recall", "mrr",
"faithfulness", and "fix" — where "fix" is "retriever" or "generator" per the
localization rule. Use the helper signatures below. All inputs are simple lists
of hashable ids / booleans; no external libraries.

Thresholds for localization (given): recall is "low" if < recall_floor;
faithfulness is "low" if < faith_floor.
"""

from __future__ import annotations

from typing import Dict, List, Sequence


def recall_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    # TODO(you): fraction of `relevant` ids that appear in the first k of
    # `retrieved`. Returns 1.0 when all relevant docs are in the top k.
    raise NotImplementedError


def mrr(ranked: Sequence[str], relevant: Sequence[str]) -> float:
    # TODO(you): 1 / (1-based rank of the FIRST relevant id in `ranked`), else 0.0
    raise NotImplementedError


def faithfulness(answer_claims: Sequence[str], supported_flags: Sequence[bool]) -> float:
    # TODO(you): supported_claims / total_claims (0.0 when there are no claims)
    raise NotImplementedError


def localize(recall: float, faith: float, recall_floor: float, faith_floor: float) -> str:
    # TODO(you): "retriever" if recall < recall_floor else "generator"
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_recall_at_k(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> float:
    rel = set(relevant)
    if not rel:
        return 0.0
    topk = set(retrieved[:k])
    hits = len(rel & topk)
    return hits / len(rel)


def _ref_mrr(ranked: Sequence[str], relevant: Sequence[str]) -> float:
    rel = set(relevant)
    for i, doc in enumerate(ranked, start=1):
        if doc in rel:
            return 1.0 / i
    return 0.0


def _ref_faithfulness(answer_claims: Sequence[str], supported_flags: Sequence[bool]) -> float:
    total = len(answer_claims)
    if total == 0:
        return 0.0
    supported = sum(1 for f in supported_flags if f)
    return supported / total


def _ref_localize(recall: float, faith: float, recall_floor: float, faith_floor: float) -> str:
    # Low recall -> the doc never reached the generator: fix the retriever first.
    # High recall but low faithfulness -> context was there, answer ignored it.
    if recall < recall_floor:
        return "retriever"
    return "generator"


def rag_eval(retrieved: Sequence[str], relevant: Sequence[str], k: int,
             answer_claims: Sequence[str], supported_flags: Sequence[bool],
             recall_floor: float = 0.7, faith_floor: float = 0.8) -> Dict[str, object]:
    recall = _ref_recall_at_k(retrieved, relevant, k)
    rank_score = _ref_mrr(retrieved, relevant)
    faith = _ref_faithfulness(answer_claims, supported_flags)
    fix = _ref_localize(recall, faith, recall_floor, faith_floor)
    return {"recall": recall, "mrr": rank_score, "faithfulness": faith, "fix": fix}


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- recall@k -----------------------------------------------------------
    # perfect retrieval: every relevant doc is in the top k -> 1.0
    assert _ref_recall_at_k(["a", "b", "c"], ["a", "b"], k=3) == 1.0
    # only one of two relevant docs made the top k -> 0.5
    assert _ref_recall_at_k(["a", "x", "y"], ["a", "b"], k=3) == 0.5
    # relevant doc exists but falls outside the top k -> 0.0
    assert _ref_recall_at_k(["x", "y", "a"], ["a"], k=2) == 0.0
    # no relevant docs defined -> 0.0 (no crash)
    assert _ref_recall_at_k(["a"], [], k=1) == 0.0

    # --- MRR: rewards the FIRST relevant hit's rank -------------------------
    assert _ref_mrr(["a", "b", "c"], ["a"]) == 1.0        # rank 1
    assert _ref_mrr(["x", "a", "c"], ["a"]) == 0.5        # rank 2
    assert abs(_ref_mrr(["x", "y", "a"], ["a"]) - 1 / 3) < 1e-9  # rank 3
    assert _ref_mrr(["x", "y", "z"], ["a"]) == 0.0        # never retrieved
    # ranking the right doc higher yields a strictly better MRR
    assert _ref_mrr(["a", "z"], ["a"]) > _ref_mrr(["z", "a"], ["a"])

    # --- faithfulness: a confident-but-unsupported answer scores < 1.0 ------
    assert _ref_faithfulness(["c1", "c2"], [True, True]) == 1.0
    conf_wrong = _ref_faithfulness(["grounded", "hallucinated"], [True, False])
    assert conf_wrong < 1.0 and conf_wrong == 0.5
    assert _ref_faithfulness([], []) == 0.0               # no claims -> 0.0

    # --- localization routes correctly --------------------------------------
    # low recall -> blame the retriever even if faithfulness is perfect
    assert _ref_localize(recall=0.3, faith=1.0, recall_floor=0.7, faith_floor=0.8) == "retriever"
    # high recall but low faithfulness -> blame the generator
    assert _ref_localize(recall=0.9, faith=0.5, recall_floor=0.7, faith_floor=0.8) == "generator"

    # --- end-to-end rag_eval on two contrasting failures --------------------
    # Case A: retriever failure — relevant doc "d2" never surfaces in top 2.
    a = rag_eval(retrieved=["d9", "d8", "d2"], relevant=["d2"], k=2,
                 answer_claims=["c1"], supported_flags=[True])
    assert a["recall"] == 0.0 and a["fix"] == "retriever"

    # Case B: generator failure — retrieval nailed it, answer hallucinated.
    b = rag_eval(retrieved=["d2", "d3"], relevant=["d2"], k=2,
                 answer_claims=["c1", "c2"], supported_flags=[True, False])
    assert b["recall"] == 1.0 and b["faithfulness"] == 0.5 and b["fix"] == "generator"


if __name__ == "__main__":
    tests()
    print("All tests passed.")

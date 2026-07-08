"""
=============================================================================
Day 08 — Evaluating LLM & RAG Systems
=============================================================================

Probed at: Glean, Databricks, DE Shaw, and essentially any GenAI / ML-quality
SWE loop.

"How do you know it's good?" is THE senior differentiator on AI systems. Junior
engineers ship a RAG pipeline and eyeball a few answers. Senior engineers wire
up an EVAL STACK: a battery of metrics that turns "the demo looked nice" into
"retrieval recall@5 is 0.82, faithfulness is 0.94, and the A/B lifted task
success by 6 points." Everything below is about being able to answer that
question with a number.

=============================================================================
THE TWO HALVES OF RAG EVAL
=============================================================================

A RAG system is RETRIEVER + GENERATOR. A bad answer can come from either half,
so you MUST measure both — otherwise you can't localize the failure.

1) RETRIEVAL QUALITY — "did we fetch the right context?"  (set/ranking metrics
   against a labeled fixture of query -> relevant doc ids)
     - Recall@k    : of the relevant docs, what fraction landed in the top k?
                     (the dominant RAG metric — if the answer isn't retrieved,
                     the generator CANNOT be faithful to it.)
     - Precision@k : of the top k retrieved, what fraction are relevant?
                     (noise crowds the context window and distracts the LLM.)
     - MRR         : mean of 1/rank_of_first_relevant — rewards ranking the
                     right doc near the top.
     - Hit-rate    : fraction of queries with >=1 relevant doc in top k.

2) GENERATION QUALITY — "given the context, was the answer good?"
     - Faithfulness / groundedness : is every claim in the answer SUPPORTED by
       the retrieved context? This is the ANTI-HALLUCINATION metric. An answer
       can be fluent, relevant, and confidently WRONG; faithfulness catches it.
     - Answer relevance   : does the answer actually address the question?
     - Context precision  : are the retrieved chunks that were USED relevant?
     - Context recall     : did retrieval surface everything needed to answer?

Localization rule: low recall -> fix the retriever/index/chunking. High recall
but low faithfulness -> fix the prompt / generator / grounding constraints.

=============================================================================
OFFLINE vs ONLINE (and the gap between them)
=============================================================================

OFFLINE (pre-ship, in CI): run the system over a GOLDEN / regression set of
labeled queries. Compute the metrics above. Use LLM-AS-JUDGE for the fuzzy ones
(faithfulness, relevance) at scale. Cheap, fast, deterministic-ish, gates every
deploy. Catches REGRESSIONS before users see them.

ONLINE (post-ship, in prod): you can't label real traffic in advance, so you
measure PROXIES of real value:
     - A/B test a new variant vs control; compare a success metric.
     - Thumbs-up / thumbs-down rate, task success (did the user stop asking?),
       session length, deflection rate.
     - Guardrail-block rate (how often the safety/faithfulness gate fired).

THE OFFLINE-ONLINE GAP: your golden set is a stale, narrow snapshot of what
users actually ask. A change can improve offline metrics and REGRESS online
(over-fit to the golden set, or the judge disagrees with humans). So you need
BOTH: offline to catch regressions cheaply, online to measure real impact.

=============================================================================
LLM-AS-JUDGE, HONESTLY
=============================================================================

Using an LLM to score another LLM's output is cheap and scalable — but it is
BIASED and NOISY: position bias, verbosity bias (prefers longer answers),
self-preference (prefers its own family's style), and plain inconsistency. It
is NOT ground truth. Rule: CALIBRATE the judge against a set of HUMAN labels
(measure agreement / correlation); only trust the judge on the slice where it
agrees with humans, and re-check that agreement when you change the judge model.

=============================================================================
GUARDRAILS & DRIFT
=============================================================================

Guardrails are MEASURABLE, not vibes: a faithfulness gate (block / regenerate
if groundedness < threshold), PII & safety filters (block rate), and refusal
handling (does it correctly refuse the unanswerable, without over-refusing?).
Track each as a rate over time.

DRIFT / REGRESSION monitoring: model updates, index rebuilds, and shifting user
questions all silently degrade quality. Re-run the golden set on a schedule and
ALERT when a metric drops below a baseline tolerance.

=============================================================================
THE EVAL PIPELINE
=============================================================================

                         ┌──────────────── OFFLINE (CI gate) ───────────────┐
   golden set ──▶ [ run RAG ] ──▶ retrieved ──▶ [ retrieval metrics ]        │
   (labeled Q)                        │            recall@k / precision@k /   │
                                      │            MRR / hit-rate             │
                                      ▼                                       │
                                  answer ──▶ [ generation metrics ]           │
                                               faithfulness / relevance       │
                                               (LLM-as-judge, calibrated) ────┤
                                                                              ▼
                                                              [ regression gate ]
                                                              drop > tol? BLOCK deploy
                         ┌──────────────── ONLINE (prod) ───────────────────┐
   real traffic ──▶ [ A/B: variant vs control ] ──▶ success metric ──▶ ship? │
                     [ guardrails: block rate ] ──▶ thumbs / task success ───┘

Below: textbook-correct retrieval metrics, a from-scratch faithfulness score,
an A/B helper, and a regression gate — all asserted against hand-computed values.
=============================================================================
"""

from __future__ import annotations

from typing import Dict, List, Sequence, Set, Tuple


# =============================================================================
# HALF 1 — RETRIEVAL QUALITY
# =============================================================================
# A labeled fixture: each query maps to the SET of relevant doc ids (ground
# truth) and the RANKED list the system retrieved. All metrics are computed
# against this. Doc ids are strings; retrieved order matters for MRR.

def recall_at_k(relevant: Set[str], retrieved: Sequence[str], k: int) -> float:
    """Of the relevant docs, what fraction appear in the top-k retrieved?

    recall@k = |relevant ∩ top_k| / |relevant|. If the answer isn't retrieved,
    the generator can't ground on it — this is the metric RAG lives or dies on.
    """
    if not relevant:
        return 0.0
    top_k = set(retrieved[:k])
    return len(relevant & top_k) / len(relevant)


def precision_at_k(relevant: Set[str], retrieved: Sequence[str], k: int) -> float:
    """Of the top-k retrieved, what fraction are relevant?

    precision@k = |relevant ∩ top_k| / k. Low precision = noisy context that
    distracts the LLM and burns the context window.
    """
    if k <= 0:
        return 0.0
    top_k = retrieved[:k]
    hits = sum(1 for d in top_k if d in relevant)
    return hits / k


def mrr(cases: Sequence[Tuple[Set[str], Sequence[str]]]) -> float:
    """Mean Reciprocal Rank over queries.

    For each query: find the rank (1-based) of the FIRST relevant doc in the
    retrieved list; its reciprocal is 1/rank (0 if no relevant doc retrieved).
    MRR = mean of those reciprocals. Rewards putting a right answer near the top.
    """
    if not cases:
        return 0.0
    total = 0.0
    for relevant, retrieved in cases:
        rr = 0.0
        for rank, doc in enumerate(retrieved, start=1):
            if doc in relevant:
                rr = 1.0 / rank
                break
        total += rr
    return total / len(cases)


def hit_rate_at_k(cases: Sequence[Tuple[Set[str], Sequence[str]]], k: int) -> float:
    """Fraction of queries with at least one relevant doc in the top k."""
    if not cases:
        return 0.0
    hits = sum(1 for rel, ret in cases if rel & set(ret[:k]))
    return hits / len(cases)


# =============================================================================
# HALF 2 — GENERATION QUALITY (FAITHFULNESS / GROUNDEDNESS)
# =============================================================================
# We model faithfulness DETERMINISTICALLY (no LLM): decompose the answer into
# atomic CLAIMS, tokenize each claim and the retrieved context into word-sets,
# and call a claim GROUNDED iff its supporting token-set ⊆ the context tokens.
# faithfulness = fraction of claims that are grounded. In production the ⊆ test
# is an LLM-as-judge ("is this claim supported by the context? yes/no"); the
# metric shape is identical.

def _tokens(text: str) -> Set[str]:
    """Lowercased alphanumeric word-set. Stand-in for semantic support."""
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return set(cleaned.split())


def faithfulness_score(claims: Sequence[str], context: str) -> float:
    """Fraction of the answer's claims that are supported by the context.

    A claim is grounded iff every (content) token of the claim appears in the
    context token-set. A hallucinated claim introduces a token the context
    never mentions -> not a subset -> drags the score below 1.0.
    """
    if not claims:
        return 0.0
    ctx = _tokens(context)
    grounded = sum(1 for c in claims if _tokens(c) <= ctx)
    return grounded / len(claims)


# =============================================================================
# ONLINE — A/B TEST HELPER
# =============================================================================

def ab_test(logs_a: Sequence[bool], logs_b: Sequence[bool]) -> Dict[str, float | str]:
    """Compare a binary success metric between control (A) and variant (B).

    Each log is a list of per-request successes (True/False). Returns the two
    success rates, the lift (B - A), and the winner. Real systems add a
    significance test; the decision logic is this diff.
    """
    rate_a = (sum(1 for x in logs_a if x) / len(logs_a)) if logs_a else 0.0
    rate_b = (sum(1 for x in logs_b if x) / len(logs_b)) if logs_b else 0.0
    lift = rate_b - rate_a
    winner = "B" if lift > 0 else ("A" if lift < 0 else "tie")
    return {"rate_a": rate_a, "rate_b": rate_b, "lift": lift, "winner": winner}


# =============================================================================
# DRIFT / REGRESSION GATE
# =============================================================================

def regression_flagged(baseline: float, current: float, tolerance: float) -> bool:
    """True if `current` dropped more than `tolerance` below `baseline`.

    The CI gate and the scheduled drift monitor both use this: re-run the golden
    set, compare each metric to its baseline, BLOCK / ALERT on a real drop.
    """
    return current < baseline - tolerance


# =============================================================================
# FIXTURES (hand-labeled; metric values below are hand-computed)
# =============================================================================
# q1: relevant {d1,d2}, retrieved [d1,d3,d2,d4]  -> d1 rank1, d2 rank3
# q2: relevant {d5},     retrieved [d6,d5,d7]     -> d5 rank2
# q3: relevant {d8,d9},  retrieved [d10,d11,d12]  -> none relevant (a miss)

_RETRIEVAL_CASES: List[Tuple[Set[str], List[str]]] = [
    ({"d1", "d2"}, ["d1", "d3", "d2", "d4"]),
    ({"d5"}, ["d6", "d5", "d7"]),
    ({"d8", "d9"}, ["d10", "d11", "d12"]),
]


# =============================================================================
# DEMOS
# =============================================================================

def demo_retrieval_metrics() -> None:
    # --- per-query recall@3 (hand-computed) ---
    # q1 top3=[d1,d3,d2]: {d1,d2}∩ = 2 of 2 -> 1.0
    # q2 top3=[d6,d5,d7]: {d5}∩   = 1 of 1 -> 1.0
    # q3 top3=[d10,d11,d12]: 0 of 2        -> 0.0
    assert recall_at_k({"d1", "d2"}, ["d1", "d3", "d2", "d4"], 3) == 1.0
    assert recall_at_k({"d5"}, ["d6", "d5", "d7"], 3) == 1.0
    assert recall_at_k({"d8", "d9"}, ["d10", "d11", "d12"], 3) == 0.0
    # recall@1 for q1: top1=[d1] -> 1 of 2 -> 0.5
    assert recall_at_k({"d1", "d2"}, ["d1", "d3", "d2", "d4"], 1) == 0.5

    # --- per-query precision@3 (hand-computed) ---
    # q1: 2 hits / 3 = 2/3 ; q2: 1/3 ; q3: 0/3 = 0
    assert precision_at_k({"d1", "d2"}, ["d1", "d3", "d2", "d4"], 3) == 2 / 3
    assert precision_at_k({"d5"}, ["d6", "d5", "d7"], 3) == 1 / 3
    assert precision_at_k({"d8", "d9"}, ["d10", "d11", "d12"], 3) == 0.0

    # --- mean over the fixture ---
    mean_recall = sum(recall_at_k(r, ret, 3) for r, ret in _RETRIEVAL_CASES) / 3
    mean_prec = sum(precision_at_k(r, ret, 3) for r, ret in _RETRIEVAL_CASES) / 3
    assert abs(mean_recall - (1.0 + 1.0 + 0.0) / 3) < 1e-12   # = 0.6667
    assert abs(mean_prec - (2 / 3 + 1 / 3 + 0.0) / 3) < 1e-12  # = 0.3333

    # --- MRR: q1 rank1->1.0, q2 rank2->0.5, q3 none->0.0 => 1.5/3 = 0.5 ---
    assert mrr(_RETRIEVAL_CASES) == 0.5

    # --- hit-rate@3: q1 hit, q2 hit, q3 miss => 2/3 ---
    assert abs(hit_rate_at_k(_RETRIEVAL_CASES, 3) - 2 / 3) < 1e-12

    print(f"[ok] retrieval: mean recall@3={mean_recall:.4f}, "
          f"mean precision@3={mean_prec:.4f}, MRR={mrr(_RETRIEVAL_CASES)}, "
          f"hit-rate@3={hit_rate_at_k(_RETRIEVAL_CASES, 3):.4f}")


def demo_faithfulness_grounded_vs_hallucinated() -> None:
    context = "the eiffel tower is in paris and was completed in 1889"

    # Every claim's tokens are a subset of the context -> fully grounded.
    grounded = ["the eiffel tower is in paris", "completed in 1889"]
    assert faithfulness_score(grounded, context) == 1.0

    # "500 meters tall" introduces tokens the context never mentions -> that
    # claim is NOT supported -> 1 of 2 grounded -> 0.5. This is a hallucination
    # the metric catches even though the sentence is fluent and confident.
    hallucinated = ["the eiffel tower is in paris", "it is 500 meters tall"]
    assert faithfulness_score(hallucinated, context) == 0.5

    # A wholly unsupported answer scores 0.0.
    assert faithfulness_score(["the tower is in london"], context) == 0.0

    print("[ok] faithfulness: grounded answer=1.0, one hallucinated claim=0.5, "
          "fabricated answer=0.0")


def demo_ab_test_picks_better_variant() -> None:
    # Fixed logs: control succeeds 6/10; variant succeeds 8/10.
    control = [True, True, True, False, True, True, False, False, False, True]  # 6/10
    variant = [True, True, True, True, False, True, True, True, False, True]    # 8/10
    result = ab_test(control, variant)
    assert result["rate_a"] == 0.6
    assert result["rate_b"] == 0.8
    assert abs(result["lift"] - 0.2) < 1e-12
    assert result["winner"] == "B"
    print(f"[ok] A/B: control={result['rate_a']}, variant={result['rate_b']}, "
          f"lift=+{result['lift']:.2f} -> ship {result['winner']}")


def demo_regression_gate() -> None:
    # Baseline faithfulness on the golden set = 0.95, tolerance = 0.05.
    # A rebuilt index drops it to 0.80 -> below 0.90 -> FLAG (block deploy).
    assert regression_flagged(baseline=0.95, current=0.80, tolerance=0.05) is True
    # A harmless 0.02 wobble to 0.93 stays within tolerance -> not flagged.
    assert regression_flagged(baseline=0.95, current=0.93, tolerance=0.05) is False
    # Improvement is never a regression.
    assert regression_flagged(baseline=0.95, current=0.99, tolerance=0.05) is False
    print("[ok] regression gate: 0.95->0.80 flagged, 0.95->0.93 within tolerance")


def demo_localize_the_failure() -> None:
    # The payoff of measuring BOTH halves: localize where a bad answer came from.
    # Case A: retrieval missed the doc (recall 0) -> generator can't be faithful.
    recall = recall_at_k({"d9"}, ["d1", "d2", "d3"], 3)
    assert recall == 0.0
    diagnosis_a = "fix RETRIEVER" if recall < 0.5 else "fix GENERATOR"
    # Case B: retrieval found it (recall 1) but the answer added an unsupported
    # claim (faithfulness < 1) -> the generator hallucinated.
    ctx = "python was created by guido van rossum"
    faith = faithfulness_score(["python was created by guido", "in 1991"], ctx)
    assert faith == 0.5
    diagnosis_b = "fix GENERATOR" if faith < 1.0 else "fix RETRIEVER"
    assert diagnosis_a == "fix RETRIEVER" and diagnosis_b == "fix GENERATOR"
    print("[ok] localization: recall=0 -> fix retriever; "
          "recall=1 & faithfulness<1 -> fix generator")


def main() -> None:
    demo_retrieval_metrics()
    demo_faithfulness_grounded_vs_hallucinated()
    demo_ab_test_picks_better_variant()
    demo_regression_gate()
    demo_localize_the_failure()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - RAG eval has TWO halves: retrieval quality (recall@k, precision@k, MRR,
#   hit-rate) and generation quality (faithfulness, relevance, context
#   precision/recall). Measure BOTH — it's the only way to localize a failure.
# - Recall@k is the load-bearing RAG metric: if the right doc isn't retrieved,
#   the generator physically cannot ground on it. MRR = mean of 1/rank_of_first
#   _relevant (0 if none) — it rewards ranking the answer near the top.
# - FAITHFULNESS / groundedness is the anti-hallucination metric: what fraction
#   of the answer's claims are actually supported by the retrieved context. A
#   fluent, confident, WRONG answer scores < 1.0.
# - Localize: low recall -> fix the retriever/index/chunking; high recall but
#   low faithfulness -> fix the prompt/generator. Don't guess — measure.
# - OFFLINE golden/regression sets catch regressions cheaply and gate every
#   deploy; ONLINE A/B tests + thumbs/task-success measure REAL impact. The
#   offline-online gap (stale golden set, judge != human) means you need BOTH.
# - LLM-AS-JUDGE is cheap and scalable but biased (verbosity/position/self-
#   preference) and noisy — CALIBRATE it against human labels and re-check
#   agreement whenever you change the judge model.
# - GUARDRAILS are measurable, not vibes: faithfulness gate, PII/safety block
#   rate, refusal handling (refuse the unanswerable without over-refusing).
# - Track DRIFT over time: re-run the golden set on a schedule and ALERT when a
#   metric drops below a baseline tolerance (model updates and index rebuilds
#   silently regress quality).
# - "How do you know it's good?" is the round-winning question. Never say "it
#   looked good" — always have a NUMBER and the eval loop that produced it.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Es et al. 2023 — "RAGAS: Automated Evaluation of Retrieval Augmented
#   Generation" — reference-free faithfulness, answer- and context-relevance —
#   https://arxiv.org/abs/2309.15217
# - Zheng et al. 2023 — "Judging LLM-as-a-Judge with MT-Bench and Chatbot
#   Arena" — position/verbosity/self-preference bias and how to calibrate a
#   judge against human labels — https://arxiv.org/abs/2306.05685
# =============================================================================

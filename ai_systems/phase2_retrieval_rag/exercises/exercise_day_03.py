"""
Exercise — Day 3: RAG Architecture End-to-End

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the two levers an interviewer probes first in a RAG design:

  1) CHUNKING — split a document into ~size-token pieces WITH overlap so a fact
     that straddles a chunk boundary still survives intact in some chunk.
  2) RETRIEVE-THEN-TRIM — retrieve N high-recall chunks, then trim to a small,
     precise top-k that fits a token budget (retrieve N for recall, pass a small
     top-k to dodge cost, latency, and "lost in the middle").

You will implement word-based chunking and a budget-aware trim. No embeddings —
a deterministic keyword-overlap score stands in for the dense retriever so the
test is reproducible.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does RAG beat fine-tuning for a knowledge base, and when do you
    fine-tune instead?
Q2. Chunk size: what breaks if chunks are too BIG, and what breaks if too SMALL?
Q3. Why add OVERLAP between chunks — what failure does it prevent?
Q4. Why retrieve N high but pass a SMALL top-k rather than just a large k?
Q5. What is the anti-hallucination contract, and why does a grounded "I don't
    know" beat a confident answer?

--- ANSWERS ---
A1. RAG gives freshness (add a doc → answerable now), attribution (cite the
    chunk), access control (filter by permission), and low cost (no retrain).
    Fine-tune ONLY to change STYLE/FORMAT/SKILL — never to add FACTS.
A2. Too BIG dilutes the embedding and wastes the context budget on irrelevant
    spans; too SMALL loses surrounding context and splits one answer across
    chunks. Sweet spot ~200-500 tokens.
A3. OVERLAP (~10-20%) means a fact spanning a boundary appears WHOLE in at least
    one chunk. Without overlap, a sentence cut in half is in neither chunk fully,
    so neither embeds it well and retrieval misses it.
A4. More context is not free: token cost, latency, and "lost in the middle" (LLMs
    under-attend to the middle of a long context). Retrieve N for recall, rerank,
    then pass a small precise top-k.
A5. Instruct the model to answer ONLY from the retrieved context and REFUSE when
    support is weak. A grounded refusal beats a confident wrong answer and is
    exactly what a faithfulness metric rewards.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  chunk(text, size, overlap) -> list[str]
    - Split text into words. Emit windows of `size` words, advancing the start
      by (size - overlap) each step (stride). Include the final partial window.
    - Require 0 <= overlap < size (else ValueError).
  retrieve_then_trim(query, chunks, N, top_k, budget_tokens) -> list[str]
    - Score each chunk by keyword overlap with the query (count of shared
      lowercased words). Take the N highest (ties broken by original order).
    - From those N, keep the highest-scoring chunks in score order, adding a
      chunk only while the running word-count stays <= budget_tokens, and never
      more than top_k chunks. Return them.
"""

from __future__ import annotations

from typing import List


def chunk(text: str, size: int, overlap: int) -> List[str]:
    # TODO(you): word-window chunking with overlap. Remove and implement.
    raise NotImplementedError


def retrieve_then_trim(query: str, chunks: List[str], N: int, top_k: int,
                       budget_tokens: int) -> List[str]:
    # TODO(you): retrieve N by keyword overlap, then trim to top_k within budget.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_chunk(text: str, size: int, overlap: int) -> List[str]:
    if size <= 0:
        raise ValueError("size must be positive")
    if not (0 <= overlap < size):
        raise ValueError("require 0 <= overlap < size")
    words = text.split()
    if not words:
        return []
    stride = size - overlap
    out: List[str] = []
    i = 0
    n = len(words)
    while i < n:
        out.append(" ".join(words[i:i + size]))
        if i + size >= n:
            break
        i += stride
    return out


def _score(query: str, chunk_text: str) -> int:
    q = set(query.lower().split())
    return sum(1 for w in chunk_text.lower().split() if w in q)


def _ref_retrieve_then_trim(query: str, chunks: List[str], N: int, top_k: int,
                            budget_tokens: int) -> List[str]:
    scored = [(_score(query, c), idx, c) for idx, c in enumerate(chunks)]
    # highest score first; ties keep original order
    scored.sort(key=lambda t: (-t[0], t[1]))
    high_n = scored[:N]
    kept: List[str] = []
    used = 0
    for sc, _idx, c in high_n:
        if len(kept) >= top_k:
            break
        cost = len(c.split())
        if used + cost <= budget_tokens:
            kept.append(c)
            used += cost
    return kept


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- chunk: overlap preserves a boundary-straddling fact ----------------
    text = ("the reactor scram threshold is set to four hundred seventy two "
            "degrees celsius under the emergency shutdown policy revision nine")
    words = text.split()
    cs = _ref_chunk(text, size=6, overlap=3)
    # every chunk is at most `size` words
    assert all(len(c.split()) <= 6 for c in cs)
    # coverage: every original word appears in some chunk
    covered = set()
    for c in cs:
        covered.update(c.split())
    assert covered == set(words)
    # the fact "four hundred seventy two" straddles boundaries but survives
    # WHOLE in at least one chunk thanks to overlap.
    fact = "four hundred seventy two"
    assert any(fact in c for c in cs), "overlap should keep the fact intact"

    # a zero-overlap split at the wrong size CAN cut the fact apart
    no_ov = _ref_chunk(text, size=6, overlap=0)
    # (not asserting it always splits — just that overlap is what guarantees it)
    assert isinstance(no_ov, list)

    # validation
    for bad in [(-1,), ]:
        pass
    try:
        _ref_chunk(text, size=5, overlap=5)
        assert False, "overlap == size must raise"
    except ValueError:
        pass
    try:
        _ref_chunk(text, size=5, overlap=6)
        assert False, "overlap > size must raise"
    except ValueError:
        pass
    assert _ref_chunk("", 5, 2) == []

    # --- retrieve_then_trim: N high, small top-k within budget --------------
    chunks = [
        "reactor scram threshold celsius shutdown",   # 5 words, on-topic
        "cafeteria menu monday pasta salad",          # off-topic
        "emergency shutdown policy revision nine",     # 5 words, on-topic
        "reactor coolant pump maintenance log",        # 5 words, partly on-topic
        "parking garage badge access hours",           # off-topic
    ]
    query = "reactor shutdown threshold policy"
    # retrieve N=4, but pass only top_k=2 within a 12-word budget
    got = _ref_retrieve_then_trim(query, chunks, N=4, top_k=2, budget_tokens=12)
    assert len(got) <= 2, "must not exceed top_k"
    assert sum(len(c.split()) for c in got) <= 12, "must fit budget"
    # the single most on-topic chunk must be selected
    assert "reactor scram threshold celsius shutdown" in got
    # an off-topic chunk must NOT crowd out the precise top-k
    assert "cafeteria menu monday pasta salad" not in got

    # budget can force fewer than top_k
    tight = _ref_retrieve_then_trim(query, chunks, N=4, top_k=3, budget_tokens=6)
    assert len(tight) == 1, "a 6-word budget fits only one 5-word chunk"


if __name__ == "__main__":
    tests()
    print("All tests passed.")

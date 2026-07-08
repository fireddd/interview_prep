"""
=============================================================================
Day 03 — RAG Architecture End-to-End
=============================================================================

Probed at: Glean, Databricks, Stripe, and any loop with "design an LLM that
answers questions over OUR documents/knowledge base" — the single most common
GenAI system-design prompt in 2025-2027 senior loops.

RAG = Retrieval-Augmented Generation. Instead of relying on the LLM's frozen
parametric memory (which is stale, un-citable, and hallucination-prone for
private data), you RETRIEVE relevant chunks from a corpus at query time and put
them in the prompt as grounding CONTEXT. The model answers FROM the context and
CITES it.

    WHY RAG BEATS FINE-TUNING for a knowledge base:
      - Freshness: add a doc → it's answerable immediately (no retrain).
      - Attribution: you can cite the source chunk (trust + audit).
      - Access control: filter retrieval by the user's permissions (Day 5).
      - Cost: no training run; swap the base model freely.
    Fine-tune instead when you need to change STYLE/FORMAT/SKILL, not add facts.

=============================================================================
THE PIPELINE
=============================================================================

  OFFLINE (indexing), done ahead of time
  ┌─────────┐   ┌────────┐   ┌─────────┐   ┌──────────────┐
  │ documents│──▶│ CHUNK  │──▶│ EMBED   │──▶│ VECTOR INDEX │
  └─────────┘   └────────┘   └─────────┘   └──────────────┘
     split into ~200-500 token pieces with overlap; embed each; store vector+meta

  ONLINE (per query), under a latency budget
  query ─▶ EMBED ─▶ RETRIEVE top-N ─▶ RERANK to top-k ─▶ BUILD PROMPT ─▶ LLM ─▶ answer + CITATIONS
          (Day 2)   (ANN, high recall)  (precision;      (fit context     (grounded;
                                          Day 4)           budget)          refuse if weak)

=============================================================================
THE DECISIONS AN INTERVIEWER PROBES
=============================================================================

1) CHUNKING — the most underrated lever.
   - Too big: dilutes the embedding, wastes context budget, retrieves irrelevant
     spans. Too small: loses context, splits an answer across chunks.
   - Sweet spot ~200-500 tokens with ~10-20% OVERLAP so a fact spanning a
     boundary survives. Prefer structure-aware splits (by heading/paragraph).

2) HOW MANY CHUNKS (k) — the context-budget tradeoff.
   - More chunks = higher recall but more tokens (cost + latency) and the
     "lost in the middle" effect (LLMs under-attend to the middle of long
     contexts). Retrieve N high (recall), RERANK, then pass a small top-k.

3) GROUNDING & REFUSAL — the anti-hallucination contract.
   - Instruct the model to answer ONLY from context and to say "I don't know"
     when the context doesn't support an answer. Measure it (faithfulness, Day 8).

4) FAILURE MODES to name unprompted: no relevant chunk retrieved (retrieval
   miss) → model guesses; stale index (Day 5); conflicting chunks; the
   context-window overflow; citation that doesn't actually support the claim.

Below: a runnable RAG pipeline over a tiny corpus with deterministic bag-of-words
embeddings (stdlib only — the mechanic, not a real model), showing chunking with
overlap, retrieval, a context-budget cut, extractive grounded generation with
citations, and the REFUSAL path when nothing relevant is retrieved.
=============================================================================
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# --- Deterministic stub "embedding": normalized bag-of-words -----------------
# A real system uses a learned dense encoder. We use BoW so retrieval is real,
# runnable, and deterministic — the PIPELINE is the lesson, not the encoder.

_WORD = re.compile(r"[a-z0-9]+")

# Minimal stopword list. A real retriever downweights common terms with IDF /
# BM25 (Day 4); the BoW stub drops them so spurious stopword overlap ("the",
# "of") doesn't fake relevance — which would defeat the refusal path below.
_STOP = {"the", "a", "an", "is", "are", "of", "to", "for", "and", "or", "in",
         "on", "do", "i", "what", "how", "long", "should", "be", "from"}

def _tokens(text: str) -> List[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP]

def embed(text: str) -> Dict[str, float]:
    counts = Counter(_tokens(text))
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {w: v / norm for w, v in counts.items()}

def cosine(a: Dict[str, float], b: Dict[str, float]) -> float:
    # dot product of two L2-normalized sparse vectors
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    return sum(w * big.get(t, 0.0) for t, w in small.items())


# --- Offline: chunking with overlap ------------------------------------------

@dataclass
class Chunk:
    doc_id: str
    chunk_id: int
    text: str
    vec: Dict[str, float] = field(default_factory=dict)


def chunk_document(doc_id: str, text: str, size: int, overlap: int) -> List[Chunk]:
    """Split into word windows of `size` with `overlap` words carried over so a
    fact spanning a boundary survives in at least one chunk."""
    assert 0 <= overlap < size
    words = text.split()
    chunks: List[Chunk] = []
    step = size - overlap
    for i in range(0, max(1, len(words)), step):
        window = words[i:i + size]
        if not window:
            break
        c = Chunk(doc_id, len(chunks), " ".join(window))
        c.vec = embed(c.text)
        chunks.append(c)
        if i + size >= len(words):
            break
    return chunks


# --- Offline: the vector index (brute force here; ANN in Day 2) --------------

class VectorIndex:
    def __init__(self) -> None:
        self._chunks: List[Chunk] = []

    def add(self, chunks: List[Chunk]) -> None:
        self._chunks.extend(chunks)

    def retrieve(self, query: str, n: int) -> List[Tuple[Chunk, float]]:
        qv = embed(query)
        scored = [(c, cosine(qv, c.vec)) for c in self._chunks]
        scored.sort(key=lambda t: (-t[1], t[0].doc_id, t[0].chunk_id))
        return [(c, s) for c, s in scored[:n] if s > 0.0]


# --- Online: context-budget cut + grounded generation ------------------------

def build_context(hits: List[Tuple[Chunk, float]], token_budget: int
                  ) -> List[Tuple[Chunk, float]]:
    """Fit as many top chunks as the context budget allows (approx: 1 word ≈ 1
    token here). Real systems also rerank first (Day 4) — this is the budget cut."""
    used, kept = 0, []
    for c, s in hits:
        cost = len(c.text.split())
        if used + cost > token_budget:
            break
        kept.append((c, s))
        used += cost
    return kept


@dataclass
class Answer:
    text: str
    citations: List[str]          # "doc_id#chunk_id" for each supporting chunk
    grounded: bool


def generate(query: str, context: List[Tuple[Chunk, float]],
             min_score: float = 0.10) -> Answer:
    """A STUB grounded generator: it 'answers' only if a retrieved chunk clears a
    relevance floor, and it cites the chunks it used. If nothing clears the
    floor it REFUSES ('I don't know') instead of hallucinating — the contract a
    real prompt enforces and Day 8 measures as faithfulness."""
    supported = [(c, s) for c, s in context if s >= min_score]
    if not supported:
        return Answer("I don't know based on the available documents.", [], grounded=True)
    # Extractive stand-in for generation: stitch the supporting chunks + cite.
    cites = [f"{c.doc_id}#{c.chunk_id}" for c, _ in supported]
    body = " ".join(c.text for c, _ in supported)
    return Answer(f"Based on {', '.join(cites)}: {body}", cites, grounded=True)


class RAGPipeline:
    """The whole online path: embed → retrieve N → budget-cut → grounded generate."""

    def __init__(self, index: VectorIndex, retrieve_n: int = 5,
                 context_tokens: int = 60):
        self.index = index
        self.retrieve_n = retrieve_n
        self.context_tokens = context_tokens

    def answer(self, query: str) -> Answer:
        hits = self.index.retrieve(query, self.retrieve_n)
        context = build_context(hits, self.context_tokens)
        return generate(query, context)


# --- Demos -------------------------------------------------------------------

_CORPUS = {
    "payments": ("Refunds are processed within five business days. A refund "
                 "returns funds to the original payment method. Partial refunds "
                 "are supported for split settlements."),
    "auth": ("API keys authenticate requests. Rotate keys every ninety days. "
             "A leaked key should be revoked immediately from the dashboard."),
    "latency": ("The p99 checkout latency target is two hundred milliseconds. "
                "Caching the catalog reduces database load during peak sales."),
}


def _build_index(size: int = 12, overlap: int = 4) -> VectorIndex:
    idx = VectorIndex()
    for doc_id, text in _CORPUS.items():
        idx.add(chunk_document(doc_id, text, size=size, overlap=overlap))
    return idx


def demo_chunking_overlap() -> None:
    chunks = chunk_document("d", "a b c d e f g h", size=4, overlap=2)
    # windows: [a b c d], [c d e f], [e f g h] — overlap keeps boundaries intact
    assert [c.text for c in chunks] == ["a b c d", "c d e f", "e f g h"]
    print(f"[ok] chunking with overlap: {[c.text for c in chunks]}")


def demo_retrieval_finds_right_doc() -> None:
    idx = _build_index()
    hits = idx.retrieve("how long do refunds take", n=3)
    top = hits[0][0]
    assert top.doc_id == "payments"          # semantically nearest doc wins
    print(f"[ok] query 'refunds' retrieved doc '{top.doc_id}' (score {hits[0][1]:.2f})")


def demo_grounded_answer_with_citations() -> None:
    rag = RAGPipeline(_build_index())
    ans = rag.answer("how do I rotate API keys")
    assert ans.grounded and ans.citations
    assert any(c.startswith("auth#") for c in ans.citations)
    print(f"[ok] grounded answer cites {ans.citations}")


def demo_refusal_when_no_relevant_context() -> None:
    # A query with no support in the corpus must REFUSE, not hallucinate.
    rag = RAGPipeline(_build_index())
    ans = rag.answer("what is the capital of France")
    assert ans.citations == []
    assert "don't know" in ans.text.lower()
    print(f"[ok] out-of-corpus query refused instead of hallucinating: \"{ans.text}\"")


def demo_context_budget_caps_chunks() -> None:
    idx = _build_index()
    hits = idx.retrieve("refund payment method funds", n=5)
    tight = build_context(hits, token_budget=10)   # tiny budget
    loose = build_context(hits, token_budget=1000)
    assert len(tight) <= len(loose)
    total_words = sum(len(c.text.split()) for c, _ in tight)
    assert total_words <= 10
    print(f"[ok] context budget: tight kept {len(tight)} chunks (≤10 tokens), "
          f"loose kept {len(loose)}")


def main() -> None:
    demo_chunking_overlap()
    demo_retrieval_finds_right_doc()
    demo_grounded_answer_with_citations()
    demo_refusal_when_no_relevant_context()
    demo_context_budget_caps_chunks()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - RAG grounds an LLM in retrieved context so answers are FRESH, CITABLE, and
#   permission-filterable — use it to add FACTS; fine-tune to change STYLE/SKILL.
# - The pipeline: (offline) chunk → embed → index; (online) embed query →
#   retrieve N high-recall → rerank to top-k → fit context budget → grounded
#   generate with citations.
# - Chunking is the most underrated lever: ~200-500 tokens with ~10-20% overlap,
#   structure-aware. Too big dilutes the embedding; too small loses context.
# - Retrieve N high for recall, then RERANK (Day 4) and pass a SMALL top-k — more
#   context isn't free (cost, latency, "lost in the middle").
# - The anti-hallucination contract: answer ONLY from context, REFUSE when
#   support is weak. The demo's refusal path is exactly what faithfulness (Day 8)
#   measures — a grounded "I don't know" beats a confident wrong answer.
# - Name the failure modes unprompted: retrieval miss, stale index (Day 5),
#   conflicting chunks, context overflow, citation that doesn't support the claim.
# - The BoW embedding here is a stdlib stand-in; production uses a learned dense
#   encoder + an ANN index (Day 2) + hybrid lexical fusion (Day 4).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Lewis et al. 2020 — "Retrieval-Augmented Generation for Knowledge-Intensive
#   NLP Tasks" — the paper that named RAG (retriever + generator) —
#   https://arxiv.org/abs/2005.11401
# - Liu et al. 2023 — "Lost in the Middle: How Language Models Use Long
#   Contexts" — why k and chunk ORDER matter, not just recall —
#   https://arxiv.org/abs/2307.03172
# - Pinecone — "Retrieval-Augmented Generation" — a first-party end-to-end
#   walkthrough of the chunk → embed → retrieve → generate pipeline —
#   https://www.pinecone.io/learn/retrieval-augmented-generation/
# =============================================================================

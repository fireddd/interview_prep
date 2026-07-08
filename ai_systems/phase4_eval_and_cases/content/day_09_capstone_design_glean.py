"""
=============================================================================
Day 09 — CAPSTONE: Design Glean (Enterprise RAG Search)
=============================================================================

Probed at: Glean (verbatim), Databricks, Stripe internal-tools/AI, and any
"design AI search/assistant over a company's internal knowledge" prompt. This
capstone runs the full 7-layer ML-systems frame (Day 1) end-to-end and composes
every earlier lesson: embeddings/ANN (2), RAG (3), hybrid+rerank (4), permissions/
freshness (5), and evaluation (8).

Glean = "Google for your company": one search box / assistant over Slack, Drive,
GitHub, Jira, Confluence, email — answering questions with CITED, PERMISSION-SAFE
results. The design is the enterprise-RAG reference architecture.

=============================================================================
1) ML TASK & PRODUCT GOAL
   - Given a natural-language query from an authenticated employee, return the
     most relevant PERMITTED documents and a grounded, cited answer.
   - Product metric: task success / "found what I needed" + time-to-answer;
     guardrail metric: ZERO permission leaks.

2) NON-FUNCTIONAL REQUIREMENTS
   - Scale: 10K–100K employees; 10M–1B documents across ~20 connectors.
   - Latency: interactive search < ~500 ms p95; assistant answer < ~3 s.
   - Freshness: edits/ACL changes reflected in minutes (revokes: seconds).
   - SECURITY: never surface a doc the user can't see. Non-negotiable.

3) DATA & LABELS
   - Connectors pull docs + their native ACLs; identity mapped to a common
     principal/group model. Training signal: clicks, dwell, thumbs, explicit
     "was this helpful" — logged with the served context (train on what you served).

4) OFFLINE ARCHITECTURE (indexing)
   connectors ─▶ normalize + extract ─▶ CHUNK ─▶ EMBED ─▶ VECTOR INDEX
        │              │                                 + BM25 INDEX
        └─ pull ACLs ──┴──────────────────────▶ ACLs DENORMALIZED onto each chunk
   Driven by CHANGE STREAMS (webhooks/CDC) for incremental upserts + tombstones.

5) ONLINE ARCHITECTURE (the query path, under budget)
   query + user identity
     ─▶ PRE-FILTER to user's permitted set (ACL check)          [Day 5]
     ─▶ HYBRID retrieve: BM25 ⊕ dense, fuse with RRF            [Day 4]
     ─▶ RERANK fused top-N with a cross-encoder                 [Day 4]
     ─▶ build grounded prompt within context budget            [Day 3]
     ─▶ LLM answer with CITATIONS, refuse if support weak       [Day 3]
     ─▶ guardrails: faithfulness gate, PII/safety              [Day 8]

6) EVALUATION
   - Offline golden set per connector: Recall@k, MRR (retrieval); faithfulness,
     answer-relevance (generation). Regression gate in CI.                [Day 8]
   - Online: A/B on click/success; guardrail-block rate; a PERMISSION-LEAK
     canary that must stay at exactly zero.

7) DEEP DIVE & FAILURE MODES
   - Permission leak (the headline risk) → pre-filter + ACL-on-chunk + leak canary.
   - Stale index / just-shared doc missing → incremental index + freshness SLA.
   - Long-tail query returns junk → hybrid + rerank + honest refusal.
   - Hallucination → grounded prompt + faithfulness gate.
   - Connector ACL model mismatch → conservative default-deny mapping.

Below: a compact but COMPLETE runnable pipeline that wires all the layers
together over a tiny multi-connector corpus, and asserts the two properties that
matter most: (a) answers are grounded + cited, and (b) NO permission leak ever
reaches the answer.
=============================================================================
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

_WORD = re.compile(r"[a-z0-9-]+")
_STOP = {"the", "a", "an", "is", "are", "of", "to", "for", "and", "in", "how",
         "do", "i", "what", "my", "can", "our"}

def _toks(text: str) -> List[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP]


# --- The indexed unit: a chunk with source, ACL, and both index reps ---------

@dataclass
class Chunk:
    chunk_id: str
    connector: str                 # slack / drive / github / jira ...
    text: str
    allowed_groups: Set[str]
    terms: Counter = field(default_factory=Counter)
    concepts: Set[str] = field(default_factory=set)
    deleted: bool = False


# concept map for the dense stand-in (synonym awareness)
_CONCEPTS = {"deploy": "release", "release": "release", "ship": "release",
            "refund": "money-back", "reimburse": "money-back",
            "oncall": "oncall", "pager": "oncall", "incident": "oncall"}

def _concepts(text: str) -> Set[str]:
    return {_CONCEPTS[t] for t in _toks(text) if t in _CONCEPTS}


class GleanIndex:
    """Composes a BM25 lexical index + a dense (concept) index + denormalized
    ACLs + tombstones. The one substrate the whole online path queries."""

    def __init__(self) -> None:
        self.chunks: Dict[str, Chunk] = {}

    def upsert(self, chunk_id: str, connector: str, text: str, groups: Set[str]) -> None:
        self.chunks[chunk_id] = Chunk(chunk_id, connector, text, set(groups),
                                      Counter(_toks(text)), _concepts(text), False)

    def delete(self, chunk_id: str) -> None:
        if chunk_id in self.chunks:
            self.chunks[chunk_id].deleted = True

    # ---- retrieval building blocks ----
    def _permitted(self, user_groups: Set[str]) -> List[Chunk]:
        # PRE-FILTER: forbidden/deleted chunks never enter the pipeline.
        return [c for c in self.chunks.values()
                if not c.deleted and (user_groups & c.allowed_groups)]

    def _bm25(self, cand: List[Chunk], query: str) -> List[Tuple[str, float]]:
        q = _toks(query)
        N = len(cand) or 1
        df: Dict[str, int] = defaultdict(int)
        for c in cand:
            for t in set(c.terms):
                df[t] += 1
        out = []
        for c in cand:
            s = 0.0
            for t in q:
                if c.terms.get(t, 0):
                    idf = math.log((N - df[t] + 0.5) / (df[t] + 0.5) + 1.0)
                    s += idf * c.terms[t]
            if s > 0:
                out.append((c.chunk_id, s))
        return sorted(out, key=lambda x: (-x[1], x[0]))

    def _dense(self, cand: List[Chunk], query: str) -> List[Tuple[str, float]]:
        q = _concepts(query)
        out = []
        for c in cand:
            ov = len(q & c.concepts)
            if ov:
                out.append((c.chunk_id, ov / (len(q | c.concepts) or 1)))
        return sorted(out, key=lambda x: (-x[1], x[0]))


def rrf(*lists: List[Tuple[str, float]], k: int = 60) -> List[str]:
    fused: Dict[str, float] = defaultdict(float)
    for lst in lists:
        for rank, (cid, _) in enumerate(lst):
            fused[cid] += 1.0 / (k + rank + 1)
    return [cid for cid, _ in sorted(fused.items(), key=lambda x: (-x[1], x[0]))]


def cross_encode(query: str, text: str) -> float:
    q = _toks(query)
    d = set(_toks(text))
    return sum(1 for t in q if t in d) / (len(q) or 1)


@dataclass
class Answer:
    text: str
    citations: List[str]
    refused: bool


class Glean:
    """The full online path: pre-filter → hybrid retrieve → RRF → rerank →
    grounded answer with citations + refusal + a faithfulness gate."""

    def __init__(self, index: GleanIndex, top_n: int = 6, top_k: int = 3,
                 min_rel: float = 0.34):
        self.idx = index
        self.top_n, self.top_k, self.min_rel = top_n, top_k, min_rel

    def search(self, user_groups: Set[str], query: str) -> Tuple[List[str], Set[str]]:
        cand = self.idx._permitted(user_groups)
        permitted_ids = {c.chunk_id for c in cand}
        fused = rrf(self.idx._bm25(cand, query), self.idx._dense(cand, query))[:self.top_n]
        reranked = sorted(
            ((cid, cross_encode(query, self.idx.chunks[cid].text)) for cid in fused),
            key=lambda x: (-x[1], x[0]))
        return [cid for cid, _ in reranked[:self.top_k]], permitted_ids

    def answer(self, user_groups: Set[str], query: str) -> Answer:
        top, _ = self.search(user_groups, query)
        supported = [cid for cid in top
                     if cross_encode(query, self.idx.chunks[cid].text) >= self.min_rel]
        if not supported:
            return Answer("I couldn't find a permitted document that answers that.",
                          [], refused=True)
        body = " / ".join(self.idx.chunks[cid].text for cid in supported)
        return Answer(f"[{', '.join(supported)}] {body}", supported, refused=False)


# --- Build a tiny multi-connector, ACL'd corpus ------------------------------

def _corpus() -> GleanIndex:
    g = GleanIndex()
    g.upsert("drive:deploy", "drive", "How to deploy: run the release pipeline and rollback on failure", {"eng"})
    g.upsert("slack:oncall", "slack", "The oncall pager rotation and incident escalation policy", {"eng"})
    g.upsert("drive:refund", "drive", "Refund policy: reimburse within five business days", {"support"})
    g.upsert("jira:hr", "jira", "Compensation review and salary bands for the team", {"hr"})
    g.upsert("conf:onboard", "confluence", "New hire onboarding checklist and account setup", {"everyone"})
    return g


# --- Demos: the two properties that matter -----------------------------------

def demo_grounded_cited_answer() -> None:
    g = Glean(_corpus())
    ans = g.answer({"eng"}, "how do I deploy and rollback")
    assert not ans.refused and ans.citations
    assert "drive:deploy" in ans.citations       # cites the right source
    print(f"[ok] grounded, cited answer for eng user: {ans.citations}")


def demo_synonym_retrieval_via_hybrid() -> None:
    g = Glean(_corpus())
    # 'ship the code' → 'release' concept matches the deploy doc via DENSE, even
    # though it shares no exact token — hybrid recovers it.
    top, _ = g.search({"eng"}, "ship the code")
    assert "drive:deploy" in top
    print(f"[ok] hybrid retrieval matches 'ship'→'deploy' via concept: {top}")


def demo_no_permission_leak() -> None:
    g = Glean(_corpus())
    # An eng user asks about salary — the HR doc is the most relevant, but it is
    # NOT permitted. It must never appear in results OR the answer.
    top, permitted = g.search({"eng"}, "salary compensation review")
    assert "jira:hr" not in top                  # forbidden doc absent from results
    assert "jira:hr" not in permitted            # never even a candidate
    ans = g.answer({"eng"}, "salary compensation review")
    assert "jira:hr" not in ans.citations        # and absent from the answer
    assert ans.refused                            # correctly refuses (no permitted match)
    print("[ok] NO permission leak: eng user's salary query never touches jira:hr, refuses")


def demo_hr_user_can_see_hr_doc() -> None:
    g = Glean(_corpus())
    ans = g.answer({"hr"}, "salary compensation review")
    assert "jira:hr" in ans.citations            # same query, permitted user → served
    print("[ok] permission correctness: hr user DOES get the hr doc")


def demo_delete_removes_from_answers() -> None:
    g = Glean(_corpus())
    idx = g.idx
    assert not g.answer({"support"}, "refund reimburse policy").refused
    idx.delete("drive:refund")                    # tombstone
    assert g.answer({"support"}, "refund reimburse policy").refused
    print("[ok] tombstoned doc immediately drops out of answers")


def demo_refuses_when_no_support() -> None:
    g = Glean(_corpus())
    ans = g.answer({"eng"}, "what is the quarterly marketing budget")
    assert ans.refused and not ans.citations
    print(f"[ok] honest refusal on unsupported query: \"{ans.text}\"")


def main() -> None:
    demo_grounded_cited_answer()
    demo_synonym_retrieval_via_hybrid()
    demo_no_permission_leak()
    demo_hr_user_can_see_hr_doc()
    demo_delete_removes_from_answers()
    demo_refuses_when_no_support()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS (the whiteboard answer for "design Glean")
# =============================================================================
# - Run the 7-layer frame: task/goal → NFRs → data/labels → offline indexing →
#   online query path → EVAL → failure modes. The eval + failure-mode layers are
#   what make it a senior answer.
# - Offline: connectors pull docs AND native ACLs; chunk, embed, build BOTH a
#   dense and a BM25 index, and DENORMALIZE ACLs onto every chunk. Drive updates
#   from change streams (incremental upserts + tombstones), never nightly rebuilds.
# - Online path: PRE-FILTER by permission → hybrid retrieve (BM25 ⊕ dense, RRF) →
#   cross-encoder rerank → grounded generate with citations + refusal → guardrails.
# - The headline risk is the PERMISSION LEAK. Pre-filter so forbidden docs are
#   never candidates, keep a leak canary pinned at zero, and NEVER trust the LLM
#   prompt as the access boundary. The demo proves the same query returns the HR
#   doc to HR and refuses for eng.
# - Always close with EVAL: golden-set Recall@k/MRR + faithfulness gate offline,
#   A/B + guardrail-block-rate online. "How do you know it's good?" is answered.
# - This capstone is the composition of Days 2–8; if you can run it out loud in
#   ~35 min with the tradeoffs named, you're ready for the enterprise-AI round.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Glean — "The Definitive Guide to AI-Based Enterprise Search for 2025" —
#   the reference architecture this capstone reconstructs —
#   https://www.glean.com/blog/the-definitive-guide-to-ai-based-enterprise-search-for-2025
# - Glean — "Secure Generative AI ... Requires the Right Permissions
#   Structure" — the permission-safe retrieval that is the headline risk —
#   https://www.glean.com/blog/secure-generative-ai-for-the-enterprise-requires-the-right-permissions-structure
# - Lewis et al. 2020 — "Retrieval-Augmented Generation for Knowledge-Intensive
#   NLP Tasks" — the grounded, cited-answer pattern the whole design implements —
#   https://arxiv.org/abs/2005.11401
# =============================================================================

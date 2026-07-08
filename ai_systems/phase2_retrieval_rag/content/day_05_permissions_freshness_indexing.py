"""
=============================================================================
Day 05 — Permissions, Freshness & Incremental Indexing
=============================================================================

Probed at: Glean (this is THE differentiating round for enterprise search),
Databricks, Stripe, and any "RAG over internal/company data" design. The layer
that separates a toy RAG demo from a production enterprise system — and the one
most candidates forget until the interviewer asks "wait, can user B see user A's
private doc through your search?"

Three enterprise realities a naive "embed everything, retrieve top-k" ignores:

1) PERMISSION-AWARE RETRIEVAL (the security round)
   Enterprise corpora are ACL'd: a doc is visible to some users/groups, not all.
   Search MUST NOT surface — or let the LLM quote — a document the asking user
   can't see. A permission leak here is a SECURITY INCIDENT, not a relevance bug.

     PRE-FILTER (filter-then-search): restrict the candidate set to the user's
        allowed docs BEFORE / DURING retrieval. Correct and safe, but ANN indexes
        don't natively filter well — naive pre-filter can wreck recall (you might
        scan mostly-forbidden clusters). Techniques: per-ACL partitions, filtered
        ANN, or metadata pre-filtering with enough over-fetch.
     POST-FILTER (search-then-filter): retrieve top-N ignoring ACLs, then drop
        forbidden docs. Simple, but if most top-N are forbidden you return too
        few results (recall collapse) — and you've now embedded forbidden content
        in a shared index (a data-governance risk).
     The real answer is usually PRE-filter for correctness + OVER-FETCH to
        protect recall, with ACLs denormalized onto each chunk for O(1) checks.
   NEVER rely on the LLM prompt ("don't reveal forbidden docs") for security —
   filter at RETRIEVAL. The model is not an access-control boundary.

2) FRESHNESS
   New/edited/deleted docs must become correctly searchable within an SLA
   (seconds for chat, minutes for docs). "Rebuild the whole index nightly" fails:
   too slow, too expensive at scale. You need INCREMENTAL updates.

3) INCREMENTAL INDEXING
   - Upserts: re-embed only changed chunks; update vectors + metadata in place.
   - DELETES: the hard one. You must stop returning a deleted/access-revoked doc
     IMMEDIATELY. Use TOMBSTONES (mark deleted, filter at query) + async compaction,
     because physically removing from an ANN graph/list is expensive.
   - Drive it from a CHANGE STREAM (CDC / webhook from the source system), not
     polling — same pattern as system_design Day 17b.

Below: a runnable permission-aware index showing pre- vs post-filter (and how
post-filter can leak or collapse recall), tombstone deletes, and incremental
upserts with a freshness check.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple


# --- Model: chunks carry denormalized ACLs + a version -----------------------

@dataclass
class IndexedChunk:
    doc_id: str
    text: str
    score_terms: Set[str]              # stand-in for an embedding (term set)
    allowed_groups: Set[str]           # ACL denormalized onto the chunk
    version: int = 1
    deleted: bool = False              # tombstone


@dataclass
class User:
    name: str
    groups: Set[str]


class PermissionAwareIndex:
    """A retrieval index where every chunk carries its ACL and a tombstone flag,
    so access control and deletes are enforced at QUERY time, not hoped for."""

    def __init__(self) -> None:
        self._chunks: Dict[str, IndexedChunk] = {}   # doc_id -> chunk (1:1 here)
        self.scanned = 0                              # cost proxy

    # ---- indexing (incremental) ----
    def upsert(self, doc_id: str, text: str, allowed_groups: Set[str]) -> None:
        existing = self._chunks.get(doc_id)
        version = (existing.version + 1) if existing else 1
        self._chunks[doc_id] = IndexedChunk(
            doc_id, text, set(text.lower().split()), set(allowed_groups), version, False)

    def delete(self, doc_id: str) -> None:
        # Tombstone: keep the entry but mark deleted so it's filtered immediately.
        if doc_id in self._chunks:
            self._chunks[doc_id].deleted = True

    def revoke(self, doc_id: str, group: str) -> None:
        if doc_id in self._chunks:
            self._chunks[doc_id].allowed_groups.discard(group)

    # ---- retrieval ----
    def _relevance(self, query: str, c: IndexedChunk) -> float:
        q = set(query.lower().split())
        return len(q & c.score_terms) / (len(q) or 1)

    def _visible(self, user: User, c: IndexedChunk) -> bool:
        return (not c.deleted) and bool(user.groups & c.allowed_groups)

    def retrieve_prefilter(self, user: User, query: str, k: int
                           ) -> List[Tuple[str, float]]:
        """SAFE: restrict to visible chunks, THEN rank. No forbidden doc can ever
        reach the ranker or the LLM."""
        hits = []
        for c in self._chunks.values():
            self.scanned += 1
            if not self._visible(user, c):
                continue
            s = self._relevance(query, c)
            if s > 0:
                hits.append((c.doc_id, s))
        hits.sort(key=lambda t: (-t[1], t[0]))
        return hits[:k]

    def retrieve_postfilter(self, user: User, query: str, k: int, over_fetch: int
                            ) -> Tuple[List[Tuple[str, float]], bool]:
        """UNSAFE-ish: rank ignoring ACLs, take top `over_fetch`, THEN drop
        forbidden. Returns (results, leaked_before_filter). If the top results
        are mostly forbidden, recall collapses. Shown to contrast with prefilter."""
        ranked = []
        for c in self._chunks.values():
            if c.deleted:
                continue
            s = self._relevance(query, c)
            if s > 0:
                ranked.append((c, s))
        ranked.sort(key=lambda t: (-t[1], t[0].doc_id))
        shortlist = ranked[:over_fetch]
        leaked_forbidden = any(not (user.groups & c.allowed_groups) for c, _ in shortlist)
        visible = [(c.doc_id, s) for c, s in shortlist if user.groups & c.allowed_groups]
        return visible[:k], leaked_forbidden


# --- Demos -------------------------------------------------------------------

def _index() -> PermissionAwareIndex:
    idx = PermissionAwareIndex()
    idx.upsert("public_faq",   "reset password login help", {"everyone"})
    idx.upsert("hr_salary",    "salary compensation review password", {"hr"})
    idx.upsert("eng_runbook",  "deploy rollback incident password", {"eng"})
    return idx


def demo_prefilter_never_leaks() -> None:
    idx = _index()
    alice = User("alice", {"eng"})            # NOT in hr
    hits = idx.retrieve_prefilter(alice, "password", k=10)
    ids = {d for d, _ in hits}
    assert "hr_salary" not in ids             # forbidden doc never surfaces
    assert "eng_runbook" in ids               # her own group's doc does
    print(f"[ok] pre-filter: alice(eng) searching 'password' sees {sorted(ids)} "
          f"— hr_salary correctly excluded")


def demo_postfilter_can_expose_a_leak_risk() -> None:
    idx = _index()
    alice = User("alice", {"eng"})
    # 'password' matches all three docs; ranking ignores ACLs → hr_salary is in
    # the shortlist BEFORE filtering. The final result is filtered, but forbidden
    # content entered the pipeline (ranker/logs) — the governance risk.
    results, leaked = idx.retrieve_postfilter(alice, "password", k=10, over_fetch=10)
    assert leaked is True                      # forbidden doc reached the shortlist
    assert all(d != "hr_salary" for d, _ in results)  # final result still filtered
    print("[ok] post-filter: final result is filtered BUT forbidden hr_salary "
          "entered the pipeline (leaked=True) — why pre-filter is safer")


def demo_postfilter_recall_collapse() -> None:
    idx = _index()
    alice = User("alice", {"eng"})
    # 'salary review password' matches the forbidden hr_salary doc BEST (3 terms)
    # and alice's eng_runbook only weakly (1 term). With over_fetch=1 the
    # forbidden doc eats the only slot and is then filtered out → 0 results,
    # even though a visible relevant doc existed.
    tight, _ = idx.retrieve_postfilter(alice, "salary review password", k=10, over_fetch=1)
    wide = idx.retrieve_prefilter(alice, "salary review password", k=10)
    assert len(tight) == 0 and len(wide) == 1
    print(f"[ok] post-filter recall collapse: over_fetch=1 returned {len(tight)} "
          f"vs pre-filter's {len(wide)} — forbidden doc ate the slot")


def demo_tombstone_delete_is_immediate() -> None:
    idx = _index()
    bob = User("bob", {"hr"})
    before = idx.retrieve_prefilter(bob, "salary", k=10)
    assert any(d == "hr_salary" for d, _ in before)
    idx.delete("hr_salary")                    # tombstone
    after = idx.retrieve_prefilter(bob, "salary", k=10)
    assert all(d != "hr_salary" for d, _ in after)   # gone immediately
    print("[ok] tombstone delete: hr_salary stops being retrievable immediately")


def demo_revoke_access_takes_effect() -> None:
    idx = _index()
    idx.upsert("shared_doc", "roadmap planning password", {"eng", "hr"})
    bob = User("bob", {"hr"})
    assert any(d == "shared_doc" for d, _ in idx.retrieve_prefilter(bob, "roadmap", 10))
    idx.revoke("shared_doc", "hr")             # access revoked
    assert all(d != "shared_doc" for d, _ in idx.retrieve_prefilter(bob, "roadmap", 10))
    print("[ok] access revoke: bob loses the doc from search results at once")


def demo_incremental_upsert_freshness() -> None:
    idx = _index()
    eve = User("eve", {"eng"})
    # New content isn't answerable until indexed; after upsert it is (freshness).
    assert not idx.retrieve_prefilter(eve, "kubernetes", 10)
    idx.upsert("eng_k8s", "kubernetes deploy scaling", {"eng"})
    assert any(d == "eng_k8s" for d, _ in idx.retrieve_prefilter(eve, "kubernetes", 10))
    # Edit bumps the version (re-embed only this chunk, not a full rebuild).
    idx.upsert("eng_k8s", "kubernetes deploy scaling autoscaler", {"eng"})
    assert idx._chunks["eng_k8s"].version == 2
    print("[ok] incremental upsert: new doc searchable after index; edit bumps "
          "version (no full rebuild)")


def main() -> None:
    demo_prefilter_never_leaks()
    demo_postfilter_can_expose_a_leak_risk()
    demo_postfilter_recall_collapse()
    demo_tombstone_delete_is_immediate()
    demo_revoke_access_takes_effect()
    demo_incremental_upsert_freshness()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Enterprise RAG lives or dies on PERMISSION-AWARE retrieval. A doc the user
#   can't see must never reach the ranker, the LLM, or the logs. This is a
#   SECURITY boundary, not a relevance tweak.
# - PRE-FILTER (filter-then-rank) is the safe default: forbidden docs never enter
#   the pipeline. POST-FILTER (rank-then-drop) is simpler but lets forbidden
#   content into the pipeline AND can collapse recall if the top-N is mostly
#   forbidden — mitigate pre-filter's recall hit with OVER-FETCH.
# - Denormalize ACLs onto each chunk for O(1) visibility checks at query time;
#   drive updates from a change stream so revokes take effect fast.
# - NEVER use the LLM prompt as an access-control mechanism ("please don't reveal
#   secret docs"). The model is not a security boundary — filter at retrieval.
# - Freshness needs INCREMENTAL indexing: re-embed only changed chunks; don't
#   rebuild the world. Drive it from CDC/webhooks (system_design Day 17b), not polling.
# - DELETES/REVOKES are the hard case: use TOMBSTONES (mark + filter at query,
#   compact async) so removal is IMMEDIATE even though ANN physical deletion is slow.
# - Interview tell: raise the permission-leak question yourself. It's the #1 thing
#   that separates a real enterprise-search design from a toy demo.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Glean — "Secure Generative AI for the Enterprise Requires the Right
#   Permissions Structure" — first-party take on ACL-aware retrieval as a
#   foundational layer, enforced BEFORE content reaches the LLM —
#   https://www.glean.com/blog/secure-generative-ai-for-the-enterprise-requires-the-right-permissions-structure
# - Pinecone — "Filtering with Metadata" — how vector search restricts the
#   candidate set (pre-filter / over-fetch) without wrecking recall —
#   https://www.pinecone.io/learn/vector-search-filtering/
# - Weaviate — "Filtering" — first-party docs on combining ACL/metadata
#   predicates with ANN search —
#   https://weaviate.io/developers/weaviate/concepts/filtering
# =============================================================================

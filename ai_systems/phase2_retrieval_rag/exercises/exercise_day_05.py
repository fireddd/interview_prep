"""
Exercise — Day 5: Permissions, Freshness & Incremental Indexing

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
This is the round that separates a toy RAG demo from enterprise search: "can
user B see user A's private doc through your search?" You will build a
PERMISSION-AWARE retriever that:

  1) PRE-FILTERS by ACL — restrict candidates to the user's permitted docs
     BEFORE ranking, so a forbidden doc never enters the pipeline (or the logs,
     or the LLM prompt). A permission leak is a SECURITY INCIDENT, not a
     relevance bug.
  2) Honors TOMBSTONES — a deleted or access-revoked doc must stop returning
     IMMEDIATELY, even though it still physically sits in the index.

The ranker here is a deterministic keyword-overlap score so the test is
reproducible — the point is the FILTER, not the scorer.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Contrast pre-filter vs post-filter for ACLs. Why is post-filter risky?
Q2. What is the real production answer, and how do you protect pre-filter's
    recall?
Q3. Why must you NEVER use the LLM prompt for access control?
Q4. Why are deletes/revokes the hard case, and what mechanism handles them?
Q5. How do you keep the index fresh without a nightly full rebuild?

--- ANSWERS ---
A1. PRE-FILTER (filter-then-rank) restricts to the user's permitted set before
    retrieval — forbidden docs never enter the pipeline. POST-FILTER
    (rank-then-drop) retrieves ignoring ACLs then drops forbidden docs: it lets
    forbidden content into the ranker/logs AND can collapse recall if the top-N
    is mostly forbidden.
A2. PRE-FILTER for correctness + OVER-FETCH to protect recall, with ACLs
    DENORMALIZED onto each chunk for O(1) visibility checks at query time.
A3. The model is not a security boundary — "please don't reveal secret docs" can
    be bypassed (prompt injection, paraphrase). Filter at RETRIEVAL; a leak is a
    security incident, not a relevance bug.
A4. Physically removing a vector from an ANN graph/list is expensive, but a
    deleted/revoked doc must stop returning immediately. Use TOMBSTONES (mark
    deleted, filter at query) + async compaction later.
A5. INCREMENTAL indexing: re-embed only CHANGED chunks (upserts bump a version),
    driven by a CHANGE STREAM (CDC/webhooks), never a nightly full rebuild.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Each document is a Doc(id, text, acl) where acl is a set of principals allowed
to see it. `tombstones` is a set of doc ids that are deleted/revoked.

Implement:
  prefilter_retrieve(query, docs, user_acls, tombstones, top_k) -> list[str]
    - Keep only docs where the user shares at least one principal with doc.acl
      AND doc.id is NOT tombstoned. Do this BEFORE scoring.
    - Score survivors by keyword overlap with the query; return the top_k doc ids
      (score DESC, ties by doc id ascending). Empty/forbidden → fewer results.
  revoke(doc_id, tombstones) -> None
    - Add doc_id to the tombstone set (a revoke/delete takes effect immediately).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Set


@dataclass(frozen=True)
class Doc:
    id: str
    text: str
    acl: frozenset  # principals (user ids / group ids) allowed to see this doc


def prefilter_retrieve(query: str, docs: List[Doc], user_acls: Set[str],
                       tombstones: Set[str], top_k: int) -> List[str]:
    # TODO(you): ACL pre-filter + tombstone filter BEFORE scoring. Implement.
    raise NotImplementedError


def revoke(doc_id: str, tombstones: Set[str]) -> None:
    # TODO(you): a revoke/delete must take effect immediately. Implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _score(query: str, text: str) -> int:
    q = set(query.lower().split())
    return sum(1 for w in text.lower().split() if w in q)


def _ref_prefilter_retrieve(query: str, docs: List[Doc], user_acls: Set[str],
                            tombstones: Set[str], top_k: int) -> List[str]:
    visible = [
        d for d in docs
        if d.id not in tombstones and (user_acls & set(d.acl))
    ]
    scored = sorted(visible, key=lambda d: (-_score(query, d.text), d.id))
    return [d.id for d in scored[:top_k]]


def _ref_revoke(doc_id: str, tombstones: Set[str]) -> None:
    tombstones.add(doc_id)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    docs = [
        Doc("public",  "reactor shutdown policy overview", frozenset({"all"})),
        Doc("secretA", "reactor shutdown master override code", frozenset({"alice"})),
        Doc("secretB", "reactor shutdown board evacuation plan", frozenset({"bob"})),
        Doc("hr",       "cafeteria menu and parking policy", frozenset({"all"})),
    ]
    query = "reactor shutdown policy"

    # Bob shares "all" and "bob". He may see public, hr, secretB — never secretA.
    bob_acls = {"bob", "all"}
    tombstones: Set[str] = set()
    got = _ref_prefilter_retrieve(query, docs, bob_acls, tombstones, top_k=10)
    assert "secretA" not in got, "forbidden doc must NEVER be returned"
    assert "secretB" in got and "public" in got

    # Alice may see secretA but never secretB.
    alice_acls = {"alice", "all"}
    got_a = _ref_prefilter_retrieve(query, docs, alice_acls, tombstones, top_k=10)
    assert "secretB" not in got_a
    assert "secretA" in got_a

    # A user with no matching principal sees nothing ACL'd to others,
    # only the "all" docs.
    stranger = {"eve", "all"}
    got_e = _ref_prefilter_retrieve(query, docs, stranger, tombstones, top_k=10)
    assert set(got_e) <= {"public", "hr"}
    assert "secretA" not in got_e and "secretB" not in got_e

    # --- Tombstone: a revoke takes effect IMMEDIATELY -----------------------
    # secretB is currently returned to Bob...
    assert "secretB" in _ref_prefilter_retrieve(query, docs, bob_acls, tombstones, 10)
    # ...revoke it; the very next query must not return it (no rebuild needed).
    _ref_revoke("secretB", tombstones)
    after = _ref_prefilter_retrieve(query, docs, bob_acls, tombstones, top_k=10)
    assert "secretB" not in after, "revoked doc must disappear immediately"
    # the doc still physically exists in `docs` — only the tombstone hides it
    assert any(d.id == "secretB" for d in docs)

    # top_k precision: most on-topic permitted doc ranks first for Bob.
    top1 = _ref_prefilter_retrieve(query, docs, bob_acls, tombstones, top_k=1)
    assert top1 == ["public"], f"most on-topic permitted doc should win, got {top1}"


if __name__ == "__main__":
    tests()
    print("All tests passed.")

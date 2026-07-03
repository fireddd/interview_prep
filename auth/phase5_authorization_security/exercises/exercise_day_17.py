"""
Exercise — Day 17: Auth Vulnerabilities & Monitoring (fix the IDOR)

Probed at: Stripe, Uber, Amazon, Cloudflare, Okta, Auth0, DE Shaw.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
You are given an INSECURE handler with an IDOR / BOLA bug and must:
  1. Implement `get_document_secure(store, caller, doc_id)` — the FIXED handler
     that enforces OBJECT-LEVEL AUTHORIZATION (ownership). Deny cross-user access
     by raising NotAuthorized; do NOT leak whether a non-owned id exists.
  2. Implement `authz_denial_alert(monitor, principal)` — a detector that fires
     when one principal accumulates >= threshold authorization denials (the
     signature of someone probing for IDOR).

The harness proves the fix denies cross-user access, still serves the owner, and
that the monitor flags an IDOR probe.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is IDOR / BOLA, and why is authentication passing NOT enough to stop it?
Q2. How do you PREVENT IDOR? Give the concrete rule.
Q3. Why is "use an unguessable UUID as the id" NOT a real fix?
Q4. Name three things you would MONITOR/ALERT on to catch account takeover, and
    say which one specifically catches an IDOR probe in progress.
Q5. (Attack) A "change your profile" endpoint accepts the whole JSON body and
    writes it to the user row, including a `role` field. What attack is this and
    how do you stop it?

--- ANSWERS ---
A1. IDOR / Broken Object-Level Authorization: an endpoint checks that you're
    LOGGED IN but not that you OWN the referenced object, so changing the id
    returns someone else's data. authN proves identity; it does NOT check that
    the identified user is permitted for THIS object — that's authorization.
A2. Object-level authorization: load the object, then verify the caller owns it
    (or holds an explicit grant) on EVERY access, deny by default. Return the
    same 403/404 for "not yours" and "doesn't exist" to avoid leaking which ids
    are real.
A3. It's security by obscurity. Ids leak — via logs, Referer headers, shared
    URLs, error messages, or enumeration — and once leaked there's still no
    ownership check. Unguessability delays, it doesn't authorize.
A4. Failed-login spikes (credential stuffing), impossible travel, new-device/geo
    (step-up MFA), token anomalies, and AUTHZ-DENIAL PATTERNS. The last one — a
    single principal racking up many 403s across object ids — is the tell for an
    IDOR probe in progress.
A5. Mass-assignment leading to PRIVILEGE ESCALATION: the client sets a field it
    shouldn't control (role/owner/is_admin). Stop it by allow-listing the fields
    a user may change (never bind the raw body to the model) and never trusting
    client-supplied authorization fields.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class Document:
    id: int
    owner: str
    body: str


class DocumentStore:
    def __init__(self) -> None:
        self._rows: Dict[int, Document] = {}

    def add(self, doc: Document) -> None:
        self._rows[doc.id] = doc

    def get(self, doc_id: int) -> Optional[Document]:
        return self._rows.get(doc_id)


class NotAuthorized(Exception):
    """Raised on an ownership violation (a 403)."""


def get_document_insecure(store: DocumentStore, caller: str, doc_id: int) -> Document:
    """INSECURE — DO NOT DO THIS. Vulnerable to IDOR / BOLA.

    Returns the object without checking that `caller` owns it. `caller` is
    accepted and then IGNORED — that is the bug.
    """
    doc = store.get(doc_id)
    if doc is None:
        raise KeyError(doc_id)
    return doc


def get_document_secure(store: DocumentStore, caller: str, doc_id: int) -> Document:
    """SECURE — enforce object-level authorization (ownership). Deny by default.

    TODO(you): load the document; if it is missing OR its owner != caller, raise
    NotAuthorized (same response for both, so you don't leak which ids exist).
    Otherwise return it.
    """
    raise NotImplementedError


class SecurityMonitor:
    def __init__(self, threshold: int = 5) -> None:
        self.threshold = threshold
        self._denials: Dict[str, int] = defaultdict(int)

    def denial_count(self, principal: str) -> int:
        return self._denials[principal]

    def bump_denial(self, principal: str) -> int:
        self._denials[principal] += 1
        return self._denials[principal]


def authz_denial_alert(monitor: SecurityMonitor, principal: str) -> bool:
    """Record one authorization denial for `principal`; return True if it should ALERT.

    TODO(you): bump the principal's denial count and return True iff it has
    reached monitor.threshold (the IDOR-probe signature).
    """
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_get_secure(store: DocumentStore, caller: str, doc_id: int) -> Document:
    doc = store.get(doc_id)
    if doc is None or doc.owner != caller:
        raise NotAuthorized(f"{caller!r} may not access document {doc_id}")
    return doc


def _ref_authz_denial_alert(monitor: SecurityMonitor, principal: str) -> bool:
    return monitor.bump_denial(principal) >= monitor.threshold


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    store = DocumentStore()
    store.add(Document(id=1, owner="alice", body="alice's notes"))
    store.add(Document(id=2, owner="bob", body="bob's secrets"))

    def secure(caller, doc_id):
        try:
            return get_document_secure(store, caller, doc_id)
        except NotImplementedError:
            return _ref_get_secure(store, caller, doc_id)

    # The bug exists in the insecure handler (alice reads bob's doc).
    assert get_document_insecure(store, "alice", 2).owner == "bob"

    # The fix denies cross-user access...
    try:
        secure("alice", 2)
        assert False, "secure handler must deny cross-user access (IDOR fix)"
    except NotAuthorized:
        pass
    # ...and a missing id looks identical to a not-owned one (no existence leak).
    try:
        secure("alice", 999)
        assert False, "missing id must also raise NotAuthorized, not KeyError"
    except NotAuthorized:
        pass
    # ...but still serves the rightful owner.
    assert secure("alice", 1).body == "alice's notes"
    assert secure("bob", 2).owner == "bob"

    # Monitor: an IDOR probe (many denials from one principal) alerts on the Nth.
    mon = SecurityMonitor(threshold=5)

    def alert(p):
        try:
            return authz_denial_alert(mon, p)
        except NotImplementedError:
            return _ref_authz_denial_alert(mon, p)

    results = [alert("mallory") for _ in range(5)]
    assert results[:4] == [False, False, False, False]
    assert results[4] is True
    # A different principal is tracked independently.
    assert alert("alice") is False

    # Verify the reference independently.
    assert _ref_get_secure(store, "bob", 2).owner == "bob"


if __name__ == "__main__":
    tests()
    print("All tests passed.")

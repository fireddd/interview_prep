"""
Exercise — Day 11: Enterprise SSO & SAML (validate an assertion at the SP)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement `consume_assertion`: the Service Provider's check that turns a signed
IdP assertion into a local session. This is the SP side of SSO — get it wrong and
anyone forges a login. The signing primitive is an HMAC stand-in for real SAML's
RSA XML-DSig (no real RSA on the stdlib); the VALIDATION LOGIC is what matters
and is identical in shape to the real thing.

You must reject: a bad signature, the wrong issuer, an audience meant for another
SP, an assertion outside its validity window, and a REPLAYED assertion id.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What makes SSO ("one login, many apps") actually work — what does the IdP
    hold that lets the second app skip the password prompt?
Q2. SAML vs OIDC: same goal — so what differs, and when would you pick each?
Q3. SP-initiated vs IdP-initiated SSO: which is safer and WHY?
Q4. WHY MUST the SP verify the signature over the EXACT element it consumes?
    Name the attack this defends against.
Q5. List the SP's assertion-validation checks and the attack each one prevents.

--- ANSWERS ---
A1. The IdP holds an SSO SESSION (a cookie scoped to the IdP). The first app
    triggers a real login that establishes it; every later app redirect finds
    that session and the IdP issues a signed assertion with no re-prompt.
A2. Both are federated-SSO protocols with a signed, audience-restricted,
    time-bounded assertion. SAML is XML, browser-POST, entrenched in enterprise/
    B2B — use it to integrate with corporate IdPs/legacy apps. OIDC is JSON/JWT
    on OAuth, lighter, PKCE-friendly — the default for new apps, SPAs, mobile.
A3. SP-initiated is safer: the SP issues an AuthnRequest it can correlate to the
    returned assertion, so an unsolicited/injected assertion has nothing to match
    and is rejected. IdP-initiated posts an unsolicited assertion with no SP-side
    request, historically enabling assertion-injection/CSRF-style abuse.
A4. Because of XML Signature Wrapping: an attacker adds a second, unsigned
    assertion and arranges for the signature check to validate the ORIGINAL
    element while the app CONSUMES the injected one. Verifying and consuming the
    same element closes that gap — the thing you trust is the thing you signed.
A5. signature (forged assertion), issuer == trusted IdP (rogue IdP), audience ==
    this SP (assertion reuse across SPs), validity window NotBefore/NotOnOrAfter
    (replay of an old assertion), single-use id (replay within the window).

=============================================================================
YOUR TASK — implement `consume_assertion` (fill in the stub)
=============================================================================
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass


def _canonical(body: dict) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def sign_assertion(body: dict, key: str) -> str:
    """IdP-side HMAC stand-in for RSA XML-DSig (provided)."""
    return hmac.new(key.encode(), _canonical(body), hashlib.sha256).hexdigest()


def verify_signature(body: dict, signature: str, key: str) -> bool:
    """SP-side constant-time signature verification (provided)."""
    return hmac.compare_digest(sign_assertion(body, key), signature)


@dataclass
class Assertion:
    body: dict     # keys: issuer, subject, audience, id, not_before, not_on_or_after
    signature: str


class SPError(PermissionError):
    """Raised when an assertion fails any SP validation check."""


def consume_assertion(assertion: Assertion, *, idp_key: str, expected_issuer: str,
                      sp_entity_id: str, now: int, seen_ids: set) -> str:
    """Validate `assertion` and return the authenticated subject.

    RAISE SPError on any failure. Checks, in order:
      1. signature (verify_signature over assertion.body),
      2. issuer == expected_issuer,
      3. audience == sp_entity_id,
      4. not_before <= now < not_on_or_after,
      5. id not in seen_ids (single-use); on success, ADD the id to seen_ids.
    On success return assertion.body["subject"].
    """
    # TODO(you): implement the five checks and the replay bookkeeping.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_consume(assertion, *, idp_key, expected_issuer, sp_entity_id, now, seen_ids):
    b = assertion.body
    if not verify_signature(b, assertion.signature, idp_key):
        raise SPError("signature invalid")
    if b.get("issuer") != expected_issuer:
        raise SPError("unexpected issuer")
    if b.get("audience") != sp_entity_id:
        raise SPError("audience mismatch")
    if not (b["not_before"] <= now < b["not_on_or_after"]):
        raise SPError("outside validity window")
    if b["id"] in seen_ids:
        raise SPError("replay")
    seen_ids.add(b["id"])
    return b["subject"]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    KEY = "idp-signing-key"
    ISS = "https://idp.example"
    SP = "https://app.example"
    NOW = 1000

    def make(**overrides):
        body = {"issuer": ISS, "subject": "alice", "audience": SP,
                "id": overrides.pop("id", "a1"), "not_before": 900,
                "not_on_or_after": 1100}
        body.update(overrides)
        return Assertion(body, sign_assertion(body, KEY))

    seen: set = set()
    assert _ref_consume(make(), idp_key=KEY, expected_issuer=ISS,
                        sp_entity_id=SP, now=NOW, seen_ids=seen) == "alice"

    def rejects(assertion, **kw):
        base = dict(idp_key=KEY, expected_issuer=ISS, sp_entity_id=SP, now=NOW,
                    seen_ids=set())
        base.update(kw)
        try:
            _ref_consume(assertion, **base)
            return False
        except SPError:
            return True

    # forged signature (signed with attacker key)
    forged = make(id="f1")
    forged.signature = sign_assertion(forged.body, "attacker-key")
    assert rejects(forged)
    # wrong issuer / audience
    assert rejects(make(issuer="https://evil.example", id="i1"))
    assert rejects(make(audience="https://other.example", id="i2"))
    # outside validity window (too early, too late)
    assert rejects(make(id="w1"), now=800)
    assert rejects(make(id="w2"), now=1200)
    # replay: same id consumed twice against the SAME seen-set
    shared: set = set()
    a = make(id="r1")
    assert _ref_consume(a, idp_key=KEY, expected_issuer=ISS, sp_entity_id=SP,
                        now=NOW, seen_ids=shared) == "alice"
    replayed = False
    try:
        _ref_consume(a, idp_key=KEY, expected_issuer=ISS, sp_entity_id=SP,
                     now=NOW, seen_ids=shared)
    except SPError:
        replayed = True
    assert replayed

    # If the learner filled the stub, it must match the reference.
    try:
        s: set = set()
        assert consume_assertion(make(id="you1"), idp_key=KEY, expected_issuer=ISS,
                                 sp_entity_id=SP, now=NOW, seen_ids=s) == "alice"
        bad_sig = make(id="you2")
        bad_sig.signature = sign_assertion(bad_sig.body, "attacker-key")
        threw = False
        try:
            consume_assertion(bad_sig, idp_key=KEY, expected_issuer=ISS,
                              sp_entity_id=SP, now=NOW, seen_ids=set())
        except SPError:
            threw = True
        assert threw
        print("[ok] your consume_assertion matches the reference")
    except NotImplementedError:
        print("[skip] consume_assertion stub not implemented yet")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

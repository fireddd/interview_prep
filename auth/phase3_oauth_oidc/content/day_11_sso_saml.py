"""
=============================================================================
Day 11 — Enterprise SSO & SAML: signed assertions, the IdP session, SLO
=============================================================================

Probed at: Okta/Auth0-style loops, Microsoft, Google, Amazon, Cloudflare, Uber.

SINGLE SIGN-ON (SSO): log in ONCE at a central Identity Provider and access many
apps without re-entering credentials. The apps trust the IdP to vouch for you.
Two protocols dominate enterprise SSO:
  SAML 2.0   Older, XML-based, ubiquitous in enterprise/B2B. The IdP sends the
             app a signed XML ASSERTION about the user.
  OIDC       Modern, JSON/JWT-based (Day 10). The IdP sends a signed id_token.
Both solve the same problem; the wire format and era differ.

The XML signing here is a clearly-labeled IN-PROCESS SIMULATION of the protocol
steps. Real SAML uses XML DSig with RSA (asymmetric): the IdP signs with its
PRIVATE key and the SP verifies with the IdP's PUBLIC key/cert. We can't do real
RSA on the stdlib, so we simulate the signature with an HMAC over a canonical
serialization and SAY SO — the mechanism (IdP signs, SP verifies, tampering is
detected) is faithful; the primitive is swapped.

-----------------------------------------------------------------------------
THE THREE PARTIES
-----------------------------------------------------------------------------
  PRINCIPAL / USER        The human logging in.
  IDENTITY PROVIDER (IdP) Authenticates the user, holds the SSO SESSION, issues
                          signed assertions. (Okta, Azure AD, Google Workspace.)
  SERVICE PROVIDER (SP)   The app the user wants (Salesforce, Jira, an internal
                          tool). Trusts assertions from a configured IdP.

-----------------------------------------------------------------------------
FLOW — SP-INITIATED SSO (the common case; who sends what to whom)
-----------------------------------------------------------------------------

  USER              SERVICE PROVIDER (SP)            IDENTITY PROVIDER (IdP)
   |                       |                                  |
   | GET /app (no session) |                                  |
   |---------------------->|                                  |
   |                       | build AuthnRequest, redirect     |
   |<----------------------|--------------------------------->|
   |  (if no IdP session) login at the IdP                    |
   |-------------------------------------------------------->|
   |                       |         IdP mints a SIGNED       |
   |                       |         ASSERTION (who you are,   |
   |                       |         audience=this SP, expiry) |
   |                       | POST assertion to SP's ACS URL   |
   |<----------------------|<---------------------------------|
   |   browser POSTs the assertion to the SP                  |
   |---------------------->|                                  |
   |                       | VERIFY signature (IdP cert),     |
   |                       | audience, NotOnOrAfter, replay   |
   |                       | -> create a LOCAL SP session      |
   |<----------------------|  you're in                        |

  SECOND APP: because the IdP SESSION already exists, visiting SP#2 skips the
  login prompt — the IdP immediately re-asserts. THAT is "single sign-on."

-----------------------------------------------------------------------------
SP-INITIATED vs IdP-INITIATED
-----------------------------------------------------------------------------
  SP-INITIATED   User starts at the app; the SP bounces them to the IdP with an
                 AuthnRequest, then gets the assertion back. Preferred: the SP
                 controls the request and can bind it to its own state.
  IdP-INITIATED  User starts at the IdP portal (a tile grid) and clicks an app;
                 the IdP posts an UNSOLICITED assertion to the SP. Convenient but
                 riskier: no SP-side request to correlate, which historically
                 enabled assertion-injection/CSRF-style abuse. Prefer SP-init.

-----------------------------------------------------------------------------
THE IdP SESSION — why "one login, many apps" works
-----------------------------------------------------------------------------
The IdP keeps a session (a cookie in the user's browser scoped to the IdP). The
FIRST app triggers a real login; that establishes the IdP session. EVERY later
app redirect finds that session and gets an assertion WITHOUT a password prompt.
The SP sessions are independent and local; the IdP session is the shared root of
trust that makes SSO feel seamless.

-----------------------------------------------------------------------------
SLO — SINGLE LOGOUT
-----------------------------------------------------------------------------
Logging out of one app should ideally end the session everywhere. SAML defines
Single Logout (SLO): the IdP notifies every SP that shared the session to kill
their local sessions, then clears the IdP session. It's notoriously hard to get
right (an SP can be offline, browsers block third-party requests), so many
deployments rely on SHORT SP session lifetimes instead of perfect SLO.

-----------------------------------------------------------------------------
SAML vs OIDC — when to reach for each
-----------------------------------------------------------------------------
  Use SAML when: integrating with established ENTERPRISE apps/IdPs that speak it
    (much of B2B SaaS, legacy internal apps). It's XML, browser-POST-based, and
    heavier, but it's what many corporate IdPs expose.
  Use OIDC when: building new apps, mobile/SPA/native clients, or you want JSON/
    JWT, PKCE, and a lighter footprint. OIDC is the modern default; SAML is the
    incumbent you must interoperate with.
  Both: are federation protocols with a signed assertion and an audience-
    restricted, time-bounded token. The security checklist rhymes (verify
    signature, audience, expiry, replay).

-----------------------------------------------------------------------------
SECURE DEFAULTS + THE ATTACK EACH PREVENTS
-----------------------------------------------------------------------------
  Verify the assertion SIGNATURE (IdP cert) -> FORGED ASSERTION. An unsigned or
      attacker-signed assertion must never be trusted. (Real bugs: XML Signature
      Wrapping, where a second unsigned assertion is smuggled past the check —
      verify the SAME element you consume.)
  Check Audience == this SP                 -> TOKEN/ASSERTION REUSE across SPs.
  Check NotBefore / NotOnOrAfter            -> REPLAY of an old assertion.
  Enforce single-use (assertion ID seen set)-> REPLAY of a captured assertion
      within its validity window.
  Prefer SP-initiated + bind to request     -> UNSOLICITED-ASSERTION INJECTION.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What is SSO and what makes it work?"
A: One login at a central IdP grants access to many apps. It works because the
   IdP holds a session; the first app establishes it, later apps get a signed
   assertion/token without re-prompting. Apps trust the IdP's signature.

Q: "SAML vs OIDC — which and when?"
A: Same goal (federated SSO), different era/format. SAML = XML assertions,
   entrenched in enterprise/B2B; use it to integrate with corporate IdPs. OIDC =
   JSON/JWT on top of OAuth, lighter, PKCE-friendly; the default for new apps,
   SPAs, and mobile. Choose by ecosystem and client type.

Q: "SP-initiated vs IdP-initiated?"
A: SP-initiated starts at the app, which sends an AuthnRequest it can correlate;
   IdP-initiated starts at the IdP portal and posts an unsolicited assertion.
   Prefer SP-initiated — the SP-side request thwarts assertion-injection.

Q: "How does an SP know it can trust an assertion?"
A: It verifies the IdP's signature over the assertion (IdP cert configured at
   setup), that the audience is this SP, that it's within its validity window,
   and that its ID hasn't been seen before (replay). Verify the exact element you
   consume (XML Signature Wrapping defense).

Q: "Why is Single Logout hard?"
A: The IdP must reach every SP that shared the session to tear down local
   sessions; SPs may be down and browsers block third-party calls. Many
   deployments lean on short SP session TTLs instead of relying on perfect SLO.
=============================================================================
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Optional


# --- SIMULATED assertion signing (real SAML = RSA XML DSig) ------------------
# We serialize the assertion canonically (sorted JSON) and HMAC it. In real SAML
# the IdP signs the XML with its PRIVATE RSA key and the SP verifies with the
# IdP's PUBLIC key/cert. We can't do real RSA on the stdlib, so this HMAC stands
# in for that asymmetric signature: the trust direction and tamper-detection are
# faithful; only the crypto primitive is swapped. This is labeled, not hidden.

def _canonical(assertion_body: dict) -> bytes:
    """Deterministic byte serialization to sign/verify over (a stand-in for C14N)."""
    return json.dumps(assertion_body, sort_keys=True, separators=(",", ":")).encode()


def sign_assertion(assertion_body: dict, idp_signing_key: str) -> str:
    """IdP-side: produce a signature over the assertion body (HMAC stand-in)."""
    return hmac.new(idp_signing_key.encode(), _canonical(assertion_body),
                    hashlib.sha256).hexdigest()


def verify_assertion_signature(assertion_body: dict, signature: str,
                               idp_verify_key: str) -> bool:
    """SP-side: verify the signature over the EXACT body it will consume.

    Constant-time compare. Recomputing over the same body the SP uses is the
    XML-Signature-Wrapping defense in miniature: sign-and-consume the same thing.
    """
    expected = sign_assertion(assertion_body, idp_verify_key)
    return hmac.compare_digest(expected, signature)


# --- Records ----------------------------------------------------------------

@dataclass
class Assertion:
    """A SAML-style assertion: a signed statement of identity for one SP."""
    body: dict          # subject, audience, issuer, id, not_before, not_on_or_after
    signature: str      # IdP's signature over `body`


@dataclass
class SPConfig:
    entity_id: str          # the SP's audience identifier
    acs_url: str            # Assertion Consumer Service URL (where assertions POST)


# --- Identity Provider ------------------------------------------------------

class IdentityProvider:
    """The IdP: authenticates users, holds the SSO SESSION, signs assertions.

    In-process simulation. `_now` injected for deterministic validity windows.
    """

    def __init__(self, entity_id: str, signing_key: str, now: int) -> None:
        self.entity_id = entity_id
        self._signing_key = signing_key
        self._now = now
        self._passwords: dict[str, str] = {}
        self._sessions: set[str] = set()        # users with a live IdP session

    def register_user(self, user: str, password: str) -> None:
        self._passwords[user] = password

    # -- the IdP SSO session (the root of "one login, many apps") ------------

    def login(self, user: str, password: str) -> None:
        """Establish the IdP session (the FIRST app triggers this)."""
        if self._passwords.get(user) != password:
            raise PermissionError("bad credentials at IdP")
        self._sessions.add(user)

    def has_session(self, user: str) -> bool:
        return user in self._sessions

    def logout_everywhere(self, user: str) -> None:
        """SLO root: clear the IdP session so future SPs must re-authenticate."""
        self._sessions.discard(user)

    # -- issuing assertions --------------------------------------------------

    def issue_assertion(self, user: str, sp: SPConfig, lifetime: int = 300) -> Assertion:
        """Mint a signed assertion for `sp` — but ONLY if an IdP session exists.

        No live IdP session => the user must log in first. With a session, later
        SPs get an assertion WITHOUT re-prompting: that's SSO.
        """
        if not self.has_session(user):
            raise PermissionError("no IdP session: user must authenticate first")
        body = {
            "issuer": self.entity_id,
            "subject": user,
            "audience": sp.entity_id,        # audience-restricted to THIS sp
            "id": secrets.token_urlsafe(12), # unique -> single-use replay defense
            "not_before": self._now,
            "not_on_or_after": self._now + lifetime,
        }
        return Assertion(body=body, signature=sign_assertion(body, self._signing_key))


# --- Service Provider -------------------------------------------------------

class ServiceProvider:
    """An app that trusts assertions from a configured IdP and keeps LOCAL sessions."""

    def __init__(self, config: SPConfig, idp_verify_key: str,
                 expected_issuer: str) -> None:
        self._cfg = config
        self._idp_verify_key = idp_verify_key
        self._expected_issuer = expected_issuer
        self._local_sessions: dict[str, str] = {}   # session_id -> user
        self._seen_ids: set[str] = set()            # consumed assertion IDs (replay)

    def consume_assertion(self, assertion: Assertion, now: int) -> str:
        """Validate an assertion and create a LOCAL SP session. Returns session id.

        The full SP checklist, each guarding a named attack:
          * signature (forged assertion),
          * issuer (rogue IdP),
          * audience (assertion reuse across SPs),
          * validity window (replay of old assertion),
          * single-use ID (replay within the window).
        """
        body = assertion.body
        # 1. signature over the exact body we will consume (XML-wrapping defense).
        if not verify_assertion_signature(body, assertion.signature, self._idp_verify_key):
            raise PermissionError("assertion signature invalid (forgery)")
        # 2. issuer is the IdP we trust.
        if body.get("issuer") != self._expected_issuer:
            raise PermissionError("unexpected issuer")
        # 3. audience is THIS sp.
        if body.get("audience") != self._cfg.entity_id:
            raise PermissionError("audience mismatch (assertion meant for another SP)")
        # 4. within validity window (deterministic via injected now).
        if not (body["not_before"] <= now < body["not_on_or_after"]):
            raise PermissionError("assertion outside its validity window")
        # 5. single-use: reject a replayed assertion ID.
        if body["id"] in self._seen_ids:
            raise PermissionError("assertion replay (id already consumed)")
        self._seen_ids.add(body["id"])
        session_id = secrets.token_urlsafe(16)
        self._local_sessions[session_id] = body["subject"]
        return session_id

    def is_logged_in(self, session_id: str) -> bool:
        return session_id in self._local_sessions

    def kill_session(self, session_id: str) -> None:
        """SLO leaf: SP tears down its local session when the IdP notifies it."""
        self._local_sessions.pop(session_id, None)


# --- Demos ------------------------------------------------------------------

NOW = 1_700_000_000


def demo_sp_initiated_sso() -> None:
    """SP-initiated: app bounces user to IdP, gets a signed assertion, logs them in."""
    idp = IdentityProvider("https://idp.example", "idp-key", now=NOW)
    idp.register_user("alice", "pw")
    sp_cfg = SPConfig("https://salesforce.example", "https://salesforce.example/acs")
    sp = ServiceProvider(sp_cfg, idp_verify_key="idp-key",
                         expected_issuer="https://idp.example")

    # SP-initiated: no IdP session yet, so the user logs in at the IdP.
    idp.login("alice", "pw")
    assertion = idp.issue_assertion("alice", sp_cfg)
    session = sp.consume_assertion(assertion, now=NOW)
    assert sp.is_logged_in(session)
    print("[ok] SP-initiated SSO: signed assertion -> local SP session")


def demo_one_login_many_apps() -> None:
    """The IdP session lets a SECOND app skip the password prompt (true SSO)."""
    idp = IdentityProvider("https://idp.example", "k", now=NOW)
    idp.register_user("bob", "pw")
    app1 = SPConfig("https://jira.example", "https://jira.example/acs")
    app2 = SPConfig("https://wiki.example", "https://wiki.example/acs")
    sp1 = ServiceProvider(app1, "k", "https://idp.example")
    sp2 = ServiceProvider(app2, "k", "https://idp.example")

    idp.login("bob", "pw")                       # ONE login establishes IdP session
    s1 = sp1.consume_assertion(idp.issue_assertion("bob", app1), now=NOW)
    # No second login: the IdP session already exists, so app2 just re-asserts.
    s2 = sp2.consume_assertion(idp.issue_assertion("bob", app2), now=NOW)
    assert sp1.is_logged_in(s1) and sp2.is_logged_in(s2)
    print("[ok] one login, many apps: second app needed no password prompt")


def demo_no_session_requires_login() -> None:
    """Without an IdP session, no assertion is issued (must authenticate first)."""
    idp = IdentityProvider("https://idp.example", "k", now=NOW)
    idp.register_user("carol", "pw")
    app = SPConfig("https://app.example", "https://app.example/acs")
    denied = False
    try:
        idp.issue_assertion("carol", app)        # never logged in
    except PermissionError:
        denied = True
    assert denied
    print("[ok] no IdP session -> assertion refused until login")


def demo_forged_assertion_rejected() -> None:
    """An assertion the SP can't verify against the IdP key is rejected."""
    idp = IdentityProvider("https://idp.example", "real-idp-key", now=NOW)
    idp.register_user("dave", "pw")
    app = SPConfig("https://app.example", "https://app.example/acs")
    sp = ServiceProvider(app, idp_verify_key="real-idp-key",
                         expected_issuer="https://idp.example")

    # Attacker forges a body and signs with the WRONG key.
    forged_body = {"issuer": "https://idp.example", "subject": "dave",
                   "audience": "https://app.example", "id": "x",
                   "not_before": NOW, "not_on_or_after": NOW + 300}
    forged = Assertion(forged_body, sign_assertion(forged_body, "attacker-key"))
    rejected = False
    try:
        sp.consume_assertion(forged, now=NOW)
    except PermissionError:
        rejected = True
    assert rejected, "assertion with a bad signature must be rejected"
    print("[ok] forged assertion rejected (signature check)")


def demo_audience_restriction() -> None:
    """An assertion minted for SP-A must not log the user into SP-B."""
    idp = IdentityProvider("https://idp.example", "k", now=NOW)
    idp.register_user("erin", "pw")
    idp.login("erin", "pw")
    app_a = SPConfig("https://a.example", "https://a.example/acs")
    app_b = SPConfig("https://b.example", "https://b.example/acs")
    sp_b = ServiceProvider(app_b, "k", "https://idp.example")

    assertion_for_a = idp.issue_assertion("erin", app_a)
    wrong_aud = False
    try:
        sp_b.consume_assertion(assertion_for_a, now=NOW)  # SP-B gets SP-A's assertion
    except PermissionError:
        wrong_aud = True
    assert wrong_aud, "audience restriction must block cross-SP reuse"
    print("[ok] audience restriction blocks assertion reuse across SPs")


def demo_replay_and_expiry() -> None:
    """A replayed assertion (same id) and an expired one are both rejected."""
    idp = IdentityProvider("https://idp.example", "k", now=NOW)
    idp.register_user("frank", "pw")
    idp.login("frank", "pw")
    app = SPConfig("https://app.example", "https://app.example/acs")
    sp = ServiceProvider(app, "k", "https://idp.example")

    assertion = idp.issue_assertion("frank", app, lifetime=100)
    sp.consume_assertion(assertion, now=NOW)     # first use ok
    replayed = False
    try:
        sp.consume_assertion(assertion, now=NOW + 1)   # same id again
    except PermissionError:
        replayed = True
    assert replayed, "single-use: replayed assertion id must be rejected"

    # A fresh assertion consumed after its window has expired.
    fresh = idp.issue_assertion("frank", app, lifetime=100)
    expired = False
    try:
        sp.consume_assertion(fresh, now=NOW + 101)
    except PermissionError:
        expired = True
    assert expired, "expired assertion (past NotOnOrAfter) must be rejected"
    print("[ok] replay (seen id) and expiry (validity window) both rejected")


def demo_single_logout() -> None:
    """SLO: clearing the IdP session forces re-auth; SPs kill local sessions."""
    idp = IdentityProvider("https://idp.example", "k", now=NOW)
    idp.register_user("grace", "pw")
    idp.login("grace", "pw")
    app = SPConfig("https://app.example", "https://app.example/acs")
    sp = ServiceProvider(app, "k", "https://idp.example")
    session = sp.consume_assertion(idp.issue_assertion("grace", app), now=NOW)
    assert sp.is_logged_in(session)

    # Single Logout: IdP clears its session, SP tears down the local one.
    idp.logout_everywhere("grace")
    sp.kill_session(session)
    assert not sp.is_logged_in(session)
    # New apps now require a fresh login (no IdP session).
    needs_login = False
    try:
        idp.issue_assertion("grace", app)
    except PermissionError:
        needs_login = True
    assert needs_login
    print("[ok] single logout: IdP session cleared, SP session killed")


def main() -> None:
    demo_sp_initiated_sso()
    demo_one_login_many_apps()
    demo_no_session_requires_login()
    demo_forged_assertion_rejected()
    demo_audience_restriction()
    demo_replay_and_expiry()
    demo_single_logout()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - SSO = log in once at a central IdP, reach many apps. It works because the IdP
#   holds a SESSION: the first app triggers a real login, later apps get a signed
#   assertion with no re-prompt. Apps trust the IdP's signature.
# - SAML (XML assertions) and OIDC (JSON/JWT id_tokens) solve the same federation
#   problem. Use SAML to integrate with entrenched enterprise IdPs/apps; use OIDC
#   for new apps, SPAs, and mobile. The security checklist is the same shape.
# - Prefer SP-INITIATED over IdP-initiated: the SP's AuthnRequest can be
#   correlated, blocking unsolicited-assertion injection.
# - An SP must validate every assertion: SIGNATURE (forgery — verify the exact
#   element you consume, the XML-Signature-Wrapping defense), AUDIENCE (cross-SP
#   reuse), VALIDITY WINDOW (replay of old), and single-use ID (replay within
#   window). Each check maps to a named attack.
# - Real SAML signs with RSA (IdP private key, SP verifies with the public cert);
#   this file uses an HMAC stand-in and says so — the trust direction and tamper
#   detection are faithful, only the primitive is swapped (no real RSA on stdlib).
# - Single Logout is hard (offline SPs, blocked third-party requests); many
#   deployments rely on short SP session TTLs instead of perfect SLO.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP SAML Security Cheat Sheet — validate signature/audience/expiry,
#   enforce replay protection, and avoid XML Signature Wrapping —
#   https://cheatsheetseries.owasp.org/cheatsheets/SAML_Security_Cheat_Sheet.html
# - PortSwigger Research — The Fragile Lock: Novel Bypasses for SAML
#   Authentication — real XSW-class assertion-injection attacks —
#   https://portswigger.net/research/the-fragile-lock
# - IBM — What is XML Signature Wrapping? — clean explainer of the
#   verify-one-element / consume-another flaw —
#   https://www.ibm.com/think/topics/xml-signature-wrapping
# =============================================================================

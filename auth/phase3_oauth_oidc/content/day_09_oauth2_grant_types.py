"""
=============================================================================
Day 09 — OAuth 2.0 Grant Types & PKCE (THE headline OAuth interview)
=============================================================================

Probed at: Okta/Auth0-style loops, Google, Amazon, Stripe, Uber, Cloudflare.

A "grant type" is the METHOD a client uses to obtain an access token. Picking the
right one — and knowing why two of them are deprecated — is the single most
common OAuth interview probe. The crypto here (PKCE via SHA-256, the `state`
nonce) is REAL, from hashlib/secrets/base64. The cross-machine browser redirect
is an in-process SIMULATION, clearly labeled.

-----------------------------------------------------------------------------
THE GRANT TYPES (know when to use each)
-----------------------------------------------------------------------------
  AUTHORIZATION CODE (+ PKCE)  The default for ANY app with a user. Web apps,
                               SPAs, mobile. PKCE is now recommended for ALL of
                               them, mandatory for public clients.
  CLIENT CREDENTIALS           Service-to-service. No user, no browser. The
                               client IS the resource owner (a backend calling
                               another backend). client_id + client_secret ->
                               token.
  DEVICE CODE                  Input-constrained devices (TVs, CLIs, IoT). The
                               device shows a short code + URL; you approve on
                               your phone. Device polls the token endpoint.
  IMPLICIT              DEPRECATED. Returned the token directly in the URL
                        fragment. See below.
  RESOURCE OWNER        DEPRECATED. The app collects the user's PASSWORD and
    PASSWORD CREDENTIALS sends it to the AS. Defeats the whole point of OAuth.

-----------------------------------------------------------------------------
WHY IMPLICIT AND PASSWORD GRANTS ARE DEPRECATED
-----------------------------------------------------------------------------
IMPLICIT ( response_type=token ):
  - The access token was returned in the URL FRAGMENT (#access_token=...). URLs
    leak: browser history, Referer headers, server logs, shoulder-surfing.
  - No way to authenticate the client, and no refresh tokens.
  - Superseded by Authorization Code + PKCE, which keeps the token out of the
    browser entirely (it arrives at the token endpoint, server-to-server).

RESOURCE OWNER PASSWORD CREDENTIALS ( grant_type=password ):
  - The third-party app handles the user's real password — exactly the
    credential-sharing OAuth was invented to eliminate. No consent screen, no
    delegation, breaks federation/MFA/SSO.
  - Only ever justified for a first-party app talking to its own AS, and even
    then Authorization Code is preferred. Treat "use the password grant" as a
    red flag in a design.

-----------------------------------------------------------------------------
AUTHORIZATION CODE + PKCE — the FLOW (who redirects/sends what to whom)
-----------------------------------------------------------------------------
PKCE = "Proof Key for Code Exchange" (RFC 7636), pronounced "pixy". It binds the
code to the client that started the flow, so a STOLEN CODE is worthless.

  CLIENT (public: SPA/mobile)            BROWSER            AUTH SERVER
        |                                   |                    |
        | 0. verifier = random 43+ chars    |                    |
        |    challenge = BASE64URL(         |                    |
        |        SHA256(verifier))          |                    |
        |    state = random (CSRF nonce)    |                    |
        |                                   |                    |
        | 1. redirect user to /authorize?   |                    |
        |    response_type=code             |                    |
        |    client_id, redirect_uri,       |                    |
        |    scope, STATE,                  |                    |
        |    code_challenge=<challenge>     |                    |
        |    code_challenge_method=S256     |                    |
        |---------------------------------->|------------------->|
        |                                   |  login + consent   |
        |                                   |  AS stores the     |
        |                                   |  challenge for the |
        |                                   |  code it mints     |
        | 2. redirect back to redirect_uri?code=<code>&state=<state>
        |<----------------------------------|<-------------------|
        |  CHECK: returned state == the state I sent (CSRF)      |
        |                                                        |
        | 3. POST /token  code=<code>,      |                    |
        |    code_VERIFIER=<verifier>,      |                    |
        |    client_id, redirect_uri        |                    |
        |------------------------------------------------------->|
        |    AS recomputes BASE64URL(SHA256(verifier)) and       |
        |    checks it equals the stored challenge.              |
        | 4. access_token (+ maybe refresh) |                    |
        |<-------------------------------------------------------|

-----------------------------------------------------------------------------
SECURE DEFAULTS + THE ATTACK EACH ONE PREVENTS
-----------------------------------------------------------------------------
  PKCE (code_challenge/verifier)  -> AUTHORIZATION CODE INTERCEPTION. On mobile a
      malicious app can register the same custom redirect URI and grab the code.
      Without PKCE it could redeem it. With PKCE it also needs the verifier,
      which never left the legitimate client. Stolen code = useless.
  `state` parameter               -> CSRF ON THE CALLBACK (login CSRF). An
      attacker who tricks your browser into hitting the callback with THEIR code
      would link your session to their account. A random `state` you generate
      and verify on return proves the callback answers a request YOU started.
  redirect_uri exact-match        -> OPEN REDIRECT / CODE EXFILTRATION. If the AS
      accepted any redirect_uri, an attacker sets it to their server and the
      code (or token) is delivered to them. The AS must match the redirect_uri
      against a pre-registered allow-list EXACTLY (no substring/wildcard).
  S256 (not "plain")              -> VERIFIER LEAK. With method=plain the
      challenge IS the verifier; anyone who sees the challenge (it's in a URL)
      has the verifier. S256 sends only the SHA-256 hash; the pre-image stays
      secret.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What is PKCE and why do we need it?"
A: Proof Key for Code Exchange. The client picks a random `code_verifier`, sends
   its SHA-256 hash (`code_challenge`) up front, and reveals the verifier only at
   the token exchange. The AS ties the code to that hash. It stops AUTHORIZATION
   CODE INTERCEPTION: a stolen code can't be redeemed without the verifier, which
   never left the client. Originally for mobile/SPAs; now recommended everywhere.

Q: "What does the `state` parameter do?"
A: It's a CSRF nonce for the redirect. The client generates it, sends it on the
   authorize request, and verifies the callback echoes the SAME value. Prevents
   login-CSRF where an attacker forces their auth code onto your session.

Q: "Why is the implicit grant deprecated?"
A: It returned the token in the URL fragment, where it leaks (history, Referer,
   logs). Authorization Code + PKCE delivers the token to the token endpoint
   server-to-server instead, so it never touches the browser URL.

Q: "Which grant for a machine-to-machine job with no user?"
A: Client Credentials — the client authenticates as itself with client_id/secret
   (or a signed assertion / mTLS) and gets a token scoped to what that service
   may do. No browser, no user, no PKCE.

Q: "Which grant for a smart TV?"
A: Device Authorization grant: TV shows a short code + URL, you approve on your
   phone, the TV polls the token endpoint until you finish.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Optional


# --- REAL PKCE crypto (RFC 7636) --------------------------------------------

def make_code_verifier(n_bytes: int = 32) -> str:
    """A high-entropy `code_verifier`: base64url of random bytes (RFC 7636).

    Uses `secrets` (never `random`). 32 bytes -> 43 base64url chars, within the
    RFC's 43..128 range.
    """
    return base64.urlsafe_b64encode(secrets.token_bytes(n_bytes)).rstrip(b"=").decode("ascii")


def make_code_challenge(verifier: str, method: str = "S256") -> str:
    """Derive the `code_challenge` from the verifier.

    S256 (the secure default): BASE64URL( SHA256( ASCII(verifier) ) ), '=' stripped.
    "plain": the challenge equals the verifier (INSECURE — shown only to contrast).
    """
    if method == "S256":
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    if method == "plain":
        return verifier  # INSECURE: challenge reveals the verifier. Do not use.
    raise ValueError(f"unsupported PKCE method: {method}")


def verify_pkce(verifier: str, challenge: str, method: str = "S256") -> bool:
    """AS-side check: recompute the challenge from the presented verifier.

    Constant-time comparison (hmac.compare_digest) so a mismatch can't be timed.
    """
    expected = make_code_challenge(verifier, method)
    return hmac.compare_digest(expected, challenge)


# --- Records ----------------------------------------------------------------

@dataclass(frozen=True)
class AccessToken:
    value: str
    subject: str          # who/what the token represents
    scope: str
    kind: str = "user"    # "user" (auth-code) or "service" (client-credentials)


@dataclass
class _CodeRecord:
    """What the AS remembers about an issued authorization code."""
    subject: str
    client_id: str
    scope: str
    redirect_uri: str
    code_challenge: str
    code_challenge_method: str


@dataclass
class RegisteredClient:
    client_id: str
    redirect_uris: tuple[str, ...]        # exact-match allow-list
    secret: Optional[str] = None          # None => public client (SPA/mobile)


# --- Authorization Server (simulated redirect endpoints) --------------------

class AuthorizationServer:
    """In-process simulation of the AS's /authorize and /token endpoints.

    `authorize()` models the browser redirect step; it returns the (code, state)
    that the AS would send back in the redirect URL. `token()` models the
    server-to-server POST /token. The crypto is real; only the browser hop is
    simulated.
    """

    def __init__(self) -> None:
        self._clients: dict[str, RegisteredClient] = {}
        self._codes: dict[str, _CodeRecord] = {}

    def register(self, client: RegisteredClient) -> None:
        self._clients[client.client_id] = client

    # -- /authorize (the browser-redirect leg) -------------------------------

    def authorize(self, *, client_id: str, redirect_uri: str, scope: str,
                  state: str, code_challenge: str,
                  code_challenge_method: str = "S256",
                  response_type: str = "code",
                  subject: str = "resource-owner") -> tuple[str, str]:
        """Owner has logged in + consented (modeled). Returns (code, state).

        Enforces the two front-channel defenses:
          * response_type must be "code" — the implicit "token" flow is refused.
          * redirect_uri must EXACTLY match a registered URI (open-redirect defense).
        The AS binds the PKCE challenge to the code it mints.
        """
        if response_type != "code":
            # Reject the deprecated implicit grant outright.
            raise ValueError("implicit grant disabled: use response_type=code")
        client = self._clients.get(client_id)
        if client is None:
            raise ValueError("unknown client")
        if redirect_uri not in client.redirect_uris:
            raise ValueError("redirect_uri not in registered allow-list")
        code = secrets.token_urlsafe(24)
        self._codes[code] = _CodeRecord(
            subject=subject, client_id=client_id, scope=scope,
            redirect_uri=redirect_uri, code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )
        # The AS echoes `state` back unchanged so the client can verify it.
        return code, state

    # -- /token (server-to-server back-channel) ------------------------------

    def token(self, *, grant_type: str, code: str, code_verifier: str,
              client_id: str, redirect_uri: str,
              client_secret: Optional[str] = None) -> AccessToken:
        """Exchange an authorization code + PKCE verifier for an access token.

        Verifies: code is valid & single-use, client matches, redirect_uri
        matches the one bound to the code, confidential secret (if any), and the
        PKCE challenge recomputed from the verifier.
        """
        if grant_type != "authorization_code":
            raise ValueError("this endpoint handles grant_type=authorization_code")
        rec = self._codes.pop(code, None)          # single-use: pop
        if rec is None:
            raise ValueError("invalid or already-used code")
        if rec.client_id != client_id:
            raise ValueError("code not issued to this client")
        if rec.redirect_uri != redirect_uri:
            raise ValueError("redirect_uri mismatch on exchange")
        client = self._clients[client_id]
        if client.secret is not None and client.secret != client_secret:
            raise PermissionError("bad client secret")
        # THE PKCE CHECK: recompute challenge from the presented verifier.
        if not verify_pkce(code_verifier, rec.code_challenge,
                           rec.code_challenge_method):
            raise PermissionError("PKCE verification failed (verifier mismatch)")
        return AccessToken(secrets.token_urlsafe(32), subject=rec.subject,
                           scope=rec.scope, kind="user")

    # -- client_credentials grant (service-to-service) -----------------------

    def client_credentials_token(self, *, client_id: str, client_secret: str,
                                 scope: str) -> AccessToken:
        """No user, no browser: the client authenticates AS ITSELF.

        The client is both client and resource owner. Requires a confidential
        client (must present a valid secret).
        """
        client = self._clients.get(client_id)
        if client is None or client.secret is None:
            raise ValueError("client_credentials requires a confidential client")
        if client.secret != client_secret:
            raise PermissionError("bad client secret")
        return AccessToken(secrets.token_urlsafe(32), subject=client_id,
                           scope=scope, kind="service")


# --- Client (the app driving the flow) --------------------------------------

class OAuthClient:
    """A public client (SPA/mobile) running the Authorization Code + PKCE flow.

    Holds the per-flow verifier and state so it can (a) redeem the code and
    (b) verify the returned state — the two things a real SPA keeps in memory.
    """

    def __init__(self, registered: RegisteredClient, auth_server: AuthorizationServer):
        self._reg = registered
        self._as = auth_server
        self._verifier: Optional[str] = None
        self._state: Optional[str] = None

    def begin_login(self, scope: str) -> dict:
        """Step 0-1: create verifier/challenge/state, build the /authorize params."""
        self._verifier = make_code_verifier()
        self._state = secrets.token_urlsafe(16)
        return {
            "response_type": "code",
            "client_id": self._reg.client_id,
            "redirect_uri": self._reg.redirect_uris[0],
            "scope": scope,
            "state": self._state,
            "code_challenge": make_code_challenge(self._verifier, "S256"),
            "code_challenge_method": "S256",
        }

    def handle_callback(self, code: str, returned_state: str) -> str:
        """Step 2: the browser came back. Verify state, then return the code.

        The state check is CSRF protection: constant-time compare of the value we
        generated against what came back on the redirect.
        """
        if self._state is None or not hmac.compare_digest(returned_state, self._state):
            raise PermissionError("state mismatch: possible CSRF, aborting")
        return code

    def redeem(self, code: str) -> AccessToken:
        """Step 3-4: POST /token with the code + the secret verifier."""
        assert self._verifier is not None
        return self._as.token(
            grant_type="authorization_code", code=code,
            code_verifier=self._verifier, client_id=self._reg.client_id,
            redirect_uri=self._reg.redirect_uris[0],
            client_secret=self._reg.secret,
        )


# --- Demos ------------------------------------------------------------------

def demo_pkce_crypto_is_real() -> None:
    """The verifier/challenge relationship is a real SHA-256, deterministically."""
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"  # RFC 7636 example verifier
    # RFC 7636 Appendix B expected challenge for that verifier:
    expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert make_code_challenge(verifier, "S256") == expected
    assert verify_pkce(verifier, expected, "S256") is True
    assert verify_pkce("some-other-verifier", expected, "S256") is False
    print("[ok] PKCE S256 matches RFC 7636 test vector (real SHA-256)")


def demo_full_auth_code_pkce_flow() -> None:
    """The complete Authorization Code + PKCE flow, in-process, asserting each leg."""
    as_ = AuthorizationServer()
    spa = RegisteredClient("spa-client",
                           redirect_uris=("https://app.example/callback",),
                           secret=None)  # public client
    as_.register(spa)
    client = OAuthClient(spa, as_)

    # Step 0-1: client builds the authorize request (verifier stays private).
    params = client.begin_login(scope="orders.read")
    assert params["code_challenge_method"] == "S256"
    assert "code_challenge" in params and "code_verifier" not in params

    # Simulated browser hop: AS validates and "redirects back" with (code, state).
    code, state = as_.authorize(**params)

    # Step 2: client verifies the state, accepting the code.
    accepted = client.handle_callback(code, state)
    assert accepted == code

    # Step 3-4: exchange code + verifier for the token.
    token = client.redeem(code)
    assert token.subject == "resource-owner" and token.scope == "orders.read"
    print("[ok] full authorization-code + PKCE flow issued a scoped token")


def demo_wrong_verifier_is_rejected() -> None:
    """A stolen code redeemed with the WRONG verifier fails PKCE (interception)."""
    as_ = AuthorizationServer()
    spa = RegisteredClient("m", ("https://m.example/cb",), secret=None)
    as_.register(spa)
    client = OAuthClient(spa, as_)

    params = client.begin_login(scope="x.read")
    code, state = as_.authorize(**params)

    # Attacker intercepts `code` but does NOT have the verifier. They try their own.
    attacker_verifier = make_code_verifier()
    failed = False
    try:
        as_.token(grant_type="authorization_code", code=code,
                  code_verifier=attacker_verifier, client_id="m",
                  redirect_uri="https://m.example/cb", client_secret=None)
    except PermissionError:
        failed = True
    assert failed, "PKCE must reject a code redeemed with the wrong verifier"
    print("[ok] wrong PKCE verifier rejected (code interception blocked)")


def demo_state_mismatch_is_rejected() -> None:
    """A callback carrying a foreign `state` is rejected (login CSRF)."""
    as_ = AuthorizationServer()
    spa = RegisteredClient("c", ("https://c.example/cb",), secret=None)
    as_.register(spa)
    client = OAuthClient(spa, as_)

    params = client.begin_login(scope="x.read")
    code, _real_state = as_.authorize(**params)

    # Attacker delivers a callback with a state the client never generated.
    rejected = False
    try:
        client.handle_callback(code, returned_state="attacker-chosen-state")
    except PermissionError:
        rejected = True
    assert rejected, "mismatched state must abort the flow (CSRF defense)"
    print("[ok] mismatched state rejected (callback CSRF blocked)")


def demo_redirect_uri_must_match() -> None:
    """An unregistered redirect_uri is refused (open-redirect / code exfiltration)."""
    as_ = AuthorizationServer()
    spa = RegisteredClient("d", ("https://good.example/cb",), secret=None)
    as_.register(spa)

    refused = False
    try:
        as_.authorize(response_type="code", client_id="d",
                      redirect_uri="https://evil.example/steal",  # not registered
                      scope="x", state="s",
                      code_challenge=make_code_challenge(make_code_verifier()))
    except ValueError:
        refused = True
    assert refused, "AS must exact-match redirect_uri against the allow-list"
    print("[ok] unregistered redirect_uri refused (open redirect blocked)")


def demo_implicit_grant_disabled() -> None:
    """response_type=token (implicit) is refused — deprecated."""
    as_ = AuthorizationServer()
    spa = RegisteredClient("e", ("https://e.example/cb",), secret=None)
    as_.register(spa)
    disabled = False
    try:
        as_.authorize(response_type="token", client_id="e",
                      redirect_uri="https://e.example/cb", scope="x",
                      state="s", code_challenge="c")
    except ValueError:
        disabled = True
    assert disabled, "implicit grant must be disabled"
    print("[ok] implicit grant (response_type=token) disabled")


def demo_client_credentials_grant() -> None:
    """Service-to-service: a confidential client gets a token as itself."""
    as_ = AuthorizationServer()
    backend = RegisteredClient("billing-svc", ("https://n/a",),
                               secret="svc-secret")
    as_.register(backend)
    token = as_.client_credentials_token(client_id="billing-svc",
                                         client_secret="svc-secret",
                                         scope="ledger.write")
    assert token.kind == "service" and token.subject == "billing-svc"
    # Wrong secret is rejected.
    bad = False
    try:
        as_.client_credentials_token(client_id="billing-svc",
                                     client_secret="WRONG", scope="ledger.write")
    except PermissionError:
        bad = True
    assert bad
    print("[ok] client_credentials grant (no user, service identity)")


def demo_device_code_grant() -> None:
    """Device flow: TV shows a code, user approves elsewhere, device polls."""
    device = DeviceFlow()
    user_code, device_code = device.request_codes()
    # Device polls before approval -> 'authorization_pending'.
    assert device.poll(device_code) == "authorization_pending"
    # User approves on their phone using the short user_code.
    device.approve(user_code, subject="frank")
    token = device.poll(device_code)
    assert isinstance(token, AccessToken) and token.subject == "frank"
    print("[ok] device_code grant: approve on phone, device polls for token")


# --- Minimal device-flow simulation -----------------------------------------

class DeviceFlow:
    """In-process model of the Device Authorization grant (RFC 8628).

    The device gets a (user_code, device_code) pair and polls with the
    device_code while the user approves out-of-band with the user_code.
    """

    def __init__(self) -> None:
        self._pending: dict[str, dict] = {}   # device_code -> {user_code, subject?}
        self._by_user: dict[str, str] = {}    # user_code -> device_code

    def request_codes(self) -> tuple[str, str]:
        user_code = secrets.token_hex(3).upper()      # short, human-typable
        device_code = secrets.token_urlsafe(24)
        self._pending[device_code] = {"user_code": user_code, "subject": None}
        self._by_user[user_code] = device_code
        return user_code, device_code

    def approve(self, user_code: str, subject: str) -> None:
        device_code = self._by_user[user_code]
        self._pending[device_code]["subject"] = subject

    def poll(self, device_code: str):
        rec = self._pending.get(device_code)
        if rec is None:
            raise ValueError("unknown device_code")
        if rec["subject"] is None:
            return "authorization_pending"
        return AccessToken(secrets.token_urlsafe(32), subject=rec["subject"],
                           scope="device.default", kind="user")


def main() -> None:
    demo_pkce_crypto_is_real()
    demo_full_auth_code_pkce_flow()
    demo_wrong_verifier_is_rejected()
    demo_state_mismatch_is_rejected()
    demo_redirect_uri_must_match()
    demo_implicit_grant_disabled()
    demo_client_credentials_grant()
    demo_device_code_grant()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - AUTHORIZATION CODE + PKCE is the default grant for any user-facing app.
#   Client credentials is for service-to-service (no user); device code is for
#   input-constrained devices (TV/CLI). IMPLICIT and PASSWORD grants are
#   deprecated — never propose them in a design.
# - PKCE (real SHA-256 here): verifier = random secret; challenge =
#   BASE64URL(SHA256(verifier)); the AS binds the code to the challenge and, at
#   exchange, recomputes it from the verifier. Stops AUTHORIZATION CODE
#   INTERCEPTION — a stolen code is useless without the verifier. Use S256, not
#   "plain" (plain leaks the verifier in the URL).
# - The `state` parameter is a CSRF nonce for the redirect: generate it, verify
#   the callback echoes it (constant-time). Prevents login-CSRF.
# - The AS must EXACT-MATCH redirect_uri against a pre-registered allow-list —
#   no wildcards — or an attacker redirects the code to their server.
# - Implicit is dead because it put the token in the URL fragment (leaks via
#   history/Referer/logs). Auth Code + PKCE delivers the token server-to-server.
# - Never use the password grant for third-party apps: it reintroduces exactly
#   the credential sharing OAuth exists to eliminate.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 7636 (Proof Key for Code Exchange) — the code_verifier/challenge
#   and S256 method this file implements —
#   https://www.rfc-editor.org/rfc/rfc7636
# - OAuth.net — PKCE — concise explainer of why and when PKCE is
#   required —
#   https://oauth.net/2/pkce/
# - RFC 9700 (Best Current Practice for OAuth 2.0 Security) — why
#   implicit/password grants are deprecated and redirect_uri exact-match —
#   https://www.rfc-editor.org/rfc/rfc9700
# =============================================================================

"""
=============================================================================
CAPSTONE — OAuth 2.0 + OIDC Login Flow (Authorization Code + PKCE, in-process)
=============================================================================

Probed at: Okta/Auth0-style, Google, Microsoft, Amazon, Stripe, Uber, GitHub.

This capstone runs the whole "Log in with X" story — Authorization Code with
PKCE, then OpenID Connect on top — end to end in ONE process, with real crypto
and real asserts, and shows the two attacks the design defeats plus the one
classic vulnerability a naive implementation walks into.

IN-PROCESS SIMULATION — read this before trusting the shapes:
  The BROWSER REDIRECT, the AUTHORIZATION SERVER, and the IdP are all in-process
  Python objects. `authorize()` returns the (code, state) a real AS would put in
  a redirect URL; `token()` models the server-to-server POST /token. There is no
  network, no browser, no TLS. A REAL deployment adds: TLS on every hop, actual
  302 redirects through the user's browser, RS256/asymmetric signing so verifiers
  hold only the IdP's PUBLIC key (fetched by `kid` from a JWKS), and real key
  management/rotation. Here the crypto that MATTERS is real — SHA-256 PKCE
  (`hashlib`), HS256 JWT signatures (`hmac`), `secrets` for every nonce/verifier
  — and `now` is INJECTED so `exp` checks are deterministic (no wall clock).

Days it draws from:
  - Day 08 (OAuth fundamentals): the four roles; a scoped, revocable token, not
    the user's password; the code (grant) is exchanged, single-use.
  - Day 09 (grant types & PKCE): real code_verifier -> SHA-256 code_challenge;
    `state` CSRF nonce on the callback; a stolen code without the verifier fails.
  - Day 10 (OIDC): the id_token is a signed JWT whose iss/aud/nonce the client
    verifies — that is what authenticates the user. Treating an ACCESS token as
    proof of login is the confused-deputy vulnerability, demonstrated for real.
  - Day 11 (SAML SSO): a signed-assertion hop contrasted with the id_token
    (HMAC stand-in for XML-DSig — LABELED, not real XML signatures).

-----------------------------------------------------------------------------
id_token  vs  access_token — the distinction the vulnerability turns on
-----------------------------------------------------------------------------
  ID TOKEN      a JWT FOR THE CLIENT. aud = your client_id, carries a nonce.
                The client validates it to learn WHO logged in.
  ACCESS TOKEN  a credential FOR AN API. aud = the API / another client. Opaque
                to the client. Using it as "proof of login" is the bug below:
                a token minted for a DIFFERENT audience must not authenticate a
                user into YOUR app.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Optional


# --- base64url helpers -------------------------------------------------------

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


# --- Day 09: REAL PKCE crypto (RFC 7636) -------------------------------------

def make_code_verifier(n_bytes: int = 32) -> str:
    """High-entropy `code_verifier` from `secrets` — 32 bytes -> 43 base64url chars."""
    return _b64url_encode(secrets.token_bytes(n_bytes))


def make_code_challenge(verifier: str) -> str:
    """S256 (secure default): BASE64URL( SHA256( ASCII(verifier) ) ). Real SHA-256."""
    return _b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())


def verify_pkce(verifier: str, challenge: str) -> bool:
    """AS-side: recompute the challenge from the presented verifier (constant-time)."""
    return hmac.compare_digest(make_code_challenge(verifier), challenge)


# --- Day 10: REAL HS256 JWT (stdlib) -----------------------------------------

class JWTError(Exception):
    """Any JWT signature/format failure (bad signature, tamper, alg=none)."""


def _json_b64(obj: dict) -> str:
    return _b64url_encode(json.dumps(obj, separators=(",", ":"),
                                     sort_keys=True).encode("utf-8"))


def jwt_encode(payload: dict, secret: str) -> str:
    """Real HS256 JWT: base64url(header).base64url(payload).base64url(HMAC)."""
    header_b64 = _json_b64({"alg": "HS256", "typ": "JWT"})
    payload_b64 = _json_b64(payload)
    sig = hmac.new(secret.encode(), f"{header_b64}.{payload_b64}".encode("ascii"),
                   hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def jwt_decode(token: str, secret: str) -> dict:
    """Verify an HS256 JWT signature and return claims; RAISE on any problem.

    Pins alg=HS256 (rejects alg=none / key confusion) and compares the mac in
    constant time. Semantic claim checks (iss/aud/nonce/exp) are done by callers.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise JWTError("malformed JWT")
    header_b64, payload_b64, sig_b64 = parts
    header = json.loads(_b64url_decode(header_b64))
    if header.get("alg") != "HS256":
        raise JWTError(f"unexpected alg {header.get('alg')!r}")
    expected = hmac.new(secret.encode(), f"{header_b64}.{payload_b64}".encode("ascii"),
                        hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
        raise JWTError("bad signature (tampered or wrong key)")
    return json.loads(_b64url_decode(payload_b64))


# --- Records -----------------------------------------------------------------

@dataclass
class RegisteredClient:
    client_id: str
    redirect_uris: tuple                     # exact-match allow-list
    secret: Optional[str] = None             # None => public client (SPA/mobile)


@dataclass
class _CodeRecord:
    sub: str
    client_id: str
    scope: str
    redirect_uri: str
    nonce: str
    code_challenge: str


@dataclass
class OidcTokens:
    access_token: str                        # a JWT FOR AN API (aud = api/other)
    id_token: str                            # a JWT FOR THE CLIENT (aud = client_id)


# --- Day 08/09/10: the Authorization Server + IdP (in-process simulation) ----

class AuthorizationServer:
    """Simulated AS + OpenID Provider. `authorize()` models the browser-redirect
    leg (returns the code + echoed state); `token()` models POST /token. HS256
    signing is real; `_now` is injected so `exp` is deterministic."""

    def __init__(self, issuer: str, signing_secret: str, now: int) -> None:
        self.issuer = issuer
        self._secret = signing_secret
        self._now = now
        self._clients: dict[str, RegisteredClient] = {}
        self._codes: dict[str, _CodeRecord] = {}
        self._users: dict[str, dict] = {}    # sub -> profile

    def register_client(self, client: RegisteredClient) -> None:
        self._clients[client.client_id] = client

    def register_user(self, sub: str, email: str) -> None:
        self._users[sub] = {"sub": sub, "email": email}

    # -- /authorize (browser-redirect leg) ----------------------------------
    def authorize(self, *, client_id: str, redirect_uri: str, scope: str,
                  state: str, nonce: str, code_challenge: str,
                  response_type: str = "code", sub: str = "resource-owner"
                  ) -> tuple[str, str]:
        """Owner has logged in + consented (modeled). Returns (code, state).

        Enforces the front-channel defenses: response_type must be "code" (the
        implicit grant is refused) and redirect_uri must EXACTLY match a
        registered URI (open-redirect defense). Binds the PKCE challenge + nonce
        to the minted code.
        """
        if response_type != "code":
            raise ValueError("implicit grant disabled: use response_type=code")
        client = self._clients.get(client_id)
        if client is None:
            raise ValueError("unknown client")
        if redirect_uri not in client.redirect_uris:
            raise ValueError("redirect_uri not in registered allow-list")
        code = secrets.token_urlsafe(24)
        self._codes[code] = _CodeRecord(sub=sub, client_id=client_id, scope=scope,
                                        redirect_uri=redirect_uri, nonce=nonce,
                                        code_challenge=code_challenge)
        return code, state                   # AS echoes state back unchanged

    # -- /token (server-to-server back-channel) -----------------------------
    def token(self, *, code: str, code_verifier: str, client_id: str,
              redirect_uri: str) -> OidcTokens:
        """Exchange an authorization code + PKCE verifier for tokens.

        The code is single-use; the redirect_uri must match the one bound to it;
        and THE PKCE CHECK recomputes the challenge from the presented verifier.
        A stolen code without the matching verifier fails HERE.
        """
        rec = self._codes.pop(code, None)    # single-use: pop
        if rec is None:
            raise ValueError("invalid or already-used code")
        if rec.client_id != client_id:
            raise ValueError("code not issued to this client")
        if rec.redirect_uri != redirect_uri:
            raise ValueError("redirect_uri mismatch on exchange")
        if not verify_pkce(code_verifier, rec.code_challenge):
            raise PermissionError("PKCE verification failed (verifier mismatch)")
        return OidcTokens(
            access_token=self.mint_access_token(rec.sub, aud=f"{self.issuer}/api"),
            id_token=self.mint_id_token(rec.sub, aud=client_id, nonce=rec.nonce),
        )

    # -- token minting (exposed so the vuln demo can craft cross-aud tokens) -
    def mint_id_token(self, sub: str, *, aud: str, nonce: str,
                      lifetime: int = 3600) -> str:
        return jwt_encode({"iss": self.issuer, "sub": sub, "aud": aud,
                           "nonce": nonce, "token_use": "id",
                           "iat": self._now, "exp": self._now + lifetime}, self._secret)

    def mint_access_token(self, sub: str, *, aud: str, lifetime: int = 3600) -> str:
        # A REAL access token is usually opaque; we sign it as a JWT so the demo
        # can prove a naive verifier is fooled by its (wrong) audience.
        return jwt_encode({"iss": self.issuer, "sub": sub, "aud": aud,
                           "token_use": "access",
                           "iat": self._now, "exp": self._now + lifetime}, self._secret)


# --- Day 09/10: the Relying Party ("Log in with X" client) -------------------

class RelyingParty:
    """A public client running Authorization Code + PKCE, then validating the
    id_token. Holds the per-login verifier, state, and nonce a real SPA keeps."""

    def __init__(self, reg: RegisteredClient, auth_server: AuthorizationServer,
                 idp_secret: str) -> None:
        self._reg = reg
        self._as = auth_server
        self._secret = idp_secret            # HS256 shared secret (RS256 -> public key)
        self._verifier: Optional[str] = None
        self._state: Optional[str] = None
        self._nonce: Optional[str] = None

    @property
    def client_id(self) -> str:
        return self._reg.client_id

    def begin_login(self, scope: str = "openid email") -> dict:
        """Step 0-1: create verifier/challenge/state/nonce, build /authorize params."""
        self._verifier = make_code_verifier()
        self._state = secrets.token_urlsafe(16)
        self._nonce = secrets.token_urlsafe(16)
        return {
            "response_type": "code",
            "client_id": self._reg.client_id,
            "redirect_uri": self._reg.redirect_uris[0],
            "scope": scope,
            "state": self._state,
            "nonce": self._nonce,
            "code_challenge": make_code_challenge(self._verifier),
        }

    def handle_callback(self, code: str, returned_state: str) -> str:
        """Step 2: verify `state` (CSRF on the callback), then accept the code."""
        if self._state is None or not hmac.compare_digest(returned_state, self._state):
            raise PermissionError("state mismatch: possible CSRF, aborting")
        return code

    def redeem(self, code: str) -> OidcTokens:
        """Step 3-4: POST /token with the code + the secret verifier."""
        assert self._verifier is not None
        return self._as.token(code=code, code_verifier=self._verifier,
                              client_id=self._reg.client_id,
                              redirect_uri=self._reg.redirect_uris[0])

    # -- the identity check: HARDENED vs NAIVE ------------------------------
    def login_hardened(self, tokens: OidcTokens, now: int) -> str:
        """Authenticate the user from the ID TOKEN. Full OIDC validation:
        signature, iss, aud == my client_id, exp, and nonce == the one I sent.
        Returns the subject. RAISES on any failure."""
        claims = jwt_decode(tokens.id_token, self._secret)     # signature
        if claims.get("iss") != self._as.issuer:
            raise PermissionError("iss mismatch (rogue issuer / mix-up)")
        if claims.get("aud") != self._reg.client_id:
            raise PermissionError("aud mismatch (token minted for another client)")
        if claims.get("token_use") != "id":
            raise PermissionError("not an id_token")
        if now >= claims["exp"]:
            raise PermissionError("id_token expired")
        if claims.get("nonce") != self._nonce:
            raise PermissionError("nonce mismatch (id_token replay)")
        return claims["sub"]

    def login_naive_INSECURE(self, bearer_token: str, now: int) -> str:
        """THE VULNERABILITY: authenticate a user from ANY signed token's `sub`.

        It checks the signature + issuer + expiry and then trusts `sub` — but it
        never checks the audience or the token type. So an ACCESS token minted
        for a DIFFERENT client is accepted as proof of login. NEVER ship this.
        """
        claims = jwt_decode(bearer_token, self._secret)        # signature only
        if claims.get("iss") != self._as.issuer:
            raise PermissionError("iss mismatch")
        if now >= claims["exp"]:
            raise PermissionError("expired")
        return claims["sub"]                 # trusts sub regardless of aud / type


# --- Day 11: SAML signed-assertion SSO hop (HMAC stand-in, NOT real XML-DSig) -

def sign_assertion_HMAC_NOT_XMLDSIG(body: dict, idp_key: str) -> str:
    """Sign a SAML-style assertion body. This is an HMAC over a canonical JSON
    serialization — a clearly-labeled STAND-IN for real SAML's RSA XML-DSig
    (IdP private key signs, SP verifies with the IdP's public cert). The trust
    direction and tamper-detection are faithful; only the primitive is swapped."""
    canon = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(idp_key.encode(), canon, hashlib.sha256).hexdigest()


def verify_assertion(body: dict, signature: str, idp_key: str) -> bool:
    """SP-side: verify the signature over the EXACT body it will consume
    (the XML-Signature-Wrapping defense, in miniature). Constant-time."""
    return hmac.compare_digest(sign_assertion_HMAC_NOT_XMLDSIG(body, idp_key), signature)


# --- Demos ------------------------------------------------------------------

NOW = 1_700_000_000   # injected "current time" for deterministic exp checks
ISSUER = "https://idp.example"
SECRET = "idp-hs256-signing-secret"


def _make_as() -> AuthorizationServer:
    as_ = AuthorizationServer(ISSUER, SECRET, now=NOW)
    as_.register_user("google-uid-123", "grace@example.com")
    return as_


def demo_happy_path_pkce_and_oidc() -> None:
    print("Demo 1: Authorization Code + PKCE happy path -> OIDC id_token login")
    as_ = _make_as()
    spa = RegisteredClient("my-web-app", ("https://app.example/cb",), secret=None)
    as_.register_client(spa)
    rp = RelyingParty(spa, as_, idp_secret=SECRET)

    # Step 0-1: client builds /authorize; the verifier stays private, the
    # challenge is a REAL SHA-256 of it.
    params = rp.begin_login(scope="openid email")
    assert params["code_challenge"] == make_code_challenge(rp._verifier)
    assert "code_verifier" not in params            # never leaves the client

    # Simulated browser hop: AS validates and "redirects back" with (code, state).
    code, state = as_.authorize(**params, sub="google-uid-123")
    # Step 2: verify state, then exchange code + verifier for tokens.
    tokens = rp.redeem(rp.handle_callback(code, state))
    assert tokens.id_token.count(".") == 2          # a JWT

    # Step 5: the id_token (aud/iss/nonce) is what AUTHENTICATES the user.
    user = rp.login_hardened(tokens, now=NOW)
    assert user == "google-uid-123"
    print("  real SHA-256 PKCE challenge; code+verifier exchanged; id_token "
          "validated (iss/aud/nonce) -> user authenticated")


def demo_intercepted_code_without_verifier_fails() -> None:
    print("Demo 2: intercepted code WITHOUT the verifier fails the exchange (PKCE)")
    as_ = _make_as()
    spa = RegisteredClient("m", ("https://m.example/cb",), secret=None)
    as_.register_client(spa)
    rp = RelyingParty(spa, as_, idp_secret=SECRET)

    params = rp.begin_login()
    code, _state = as_.authorize(**params, sub="google-uid-123")

    # Attacker intercepts `code` (e.g. a malicious app on the same redirect URI)
    # but lacks the verifier, which never left the legitimate client. Their guess:
    failed = False
    try:
        as_.token(code=code, code_verifier=make_code_verifier(),  # wrong verifier
                  client_id="m", redirect_uri="https://m.example/cb")
    except PermissionError:
        failed = True
    assert failed, "PKCE must reject a code redeemed with the wrong verifier"
    print("  stolen code is worthless without the verifier — exactly what PKCE buys")


def demo_state_mismatch_rejected() -> None:
    print("Demo 3: a mismatched `state` on the callback is rejected (CSRF)")
    as_ = _make_as()
    spa = RegisteredClient("c", ("https://c.example/cb",), secret=None)
    as_.register_client(spa)
    rp = RelyingParty(spa, as_, idp_secret=SECRET)

    params = rp.begin_login()
    code, _real_state = as_.authorize(**params, sub="google-uid-123")
    rejected = False
    try:
        rp.handle_callback(code, returned_state="attacker-chosen-state")
    except PermissionError:
        rejected = True
    assert rejected, "mismatched state must abort the flow (callback CSRF)"
    print("  callback carrying a foreign state is refused (login-CSRF blocked)")


def demo_access_token_as_login_is_a_vuln() -> None:
    print("Demo 4: treating an ACCESS token as proof of login (confused deputy)")
    as_ = _make_as()
    honest = RegisteredClient("honest-app", ("https://honest.example/cb",), secret=None)
    as_.register_client(honest)
    rp = RelyingParty(honest, as_, idp_secret=SECRET)
    rp.begin_login()                                 # establishes rp's nonce

    # An access token minted for a DIFFERENT client / audience (app-A's API),
    # for the attacker's subject. It is a valid, signed, unexpired token — just
    # not an identity assertion meant for honest-app.
    stolen_access = as_.mint_access_token("mallory", aud="app-A")

    # NAIVE "log in with X": accepts it — a token for app-A logs Mallory into
    # honest-app. THIS IS THE BUG (it ignores aud + token_use).
    assert rp.login_naive_INSECURE(stolen_access, now=NOW) == "mallory"
    print("  [!!] naive verifier ACCEPTED an access token minted for another "
          "client -> Mallory 'logged in' to honest-app (confused deputy)")

    # HARDENED verifier requires an id_token with aud == honest-app + a nonce.
    fake_tokens = OidcTokens(access_token=stolen_access, id_token=stolen_access)
    rejected = False
    try:
        rp.login_hardened(fake_tokens, now=NOW)
    except PermissionError:
        rejected = True
    assert rejected, "hardened verifier must reject a cross-aud / non-id token"
    print("  [ok] hardened verifier REJECTED it (checks aud == my client_id + iss)")


def demo_saml_assertion_vs_oidc_id_token() -> None:
    print("Demo 5: SAML signed-assertion hop, contrasted with the OIDC id_token")
    idp_key = "idp-saml-signing-key"                 # HMAC stand-in for XML-DSig
    # IdP mints an audience-restricted, time-bounded assertion for one SP.
    body = {"issuer": ISSUER, "subject": "grace", "audience": "https://sp.example",
            "id": secrets.token_urlsafe(8), "not_before": NOW, "not_on_or_after": NOW + 300}
    assertion_sig = sign_assertion_HMAC_NOT_XMLDSIG(body, idp_key)

    # SP verifies the signature over the exact body, audience, and window.
    assert verify_assertion(body, assertion_sig, idp_key)
    assert body["audience"] == "https://sp.example" and body["not_before"] <= NOW
    # Tamper the subject -> the signature no longer matches (forgery caught).
    forged = dict(body, subject="mallory")
    assert not verify_assertion(forged, assertion_sig, idp_key)

    # SAME SHAPE as OIDC: both are signed, audience-restricted, time-bounded
    # tokens. SAML = XML assertion (RSA XML-DSig in real life); OIDC = a JWT
    # id_token. The security checklist rhymes: verify signature, audience, expiry.
    as_ = _make_as()
    id_token = as_.mint_id_token("grace", aud="sp-as-oidc-client", nonce="n1")
    claims = jwt_decode(id_token, SECRET)
    assert claims["aud"] == "sp-as-oidc-client" and claims["token_use"] == "id"
    print("  signed+audience-restricted assertion (HMAC stand-in, NOT XML-DSig) "
          "mirrors the JWT id_token; verify signature/audience/expiry for both")


def main() -> None:
    demo_happy_path_pkce_and_oidc()
    print()
    demo_intercepted_code_without_verifier_fails()
    print()
    demo_state_mismatch_rejected()
    print()
    demo_access_token_as_login_is_a_vuln()
    print()
    demo_saml_assertion_vs_oidc_id_token()
    print("\nCapstone passed: Auth Code + PKCE, code-interception & state-CSRF "
          "defenses, the access-token-as-login vuln + fix, and SAML vs OIDC.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Authorization Code + PKCE is the default for any user-facing app. PKCE is
#   real SHA-256: verifier = random secret; challenge = BASE64URL(SHA256(verifier)).
#   The AS binds the code to the challenge; a STOLEN CODE without the verifier is
#   useless — that is exactly what PKCE buys.
# - The `state` parameter is a CSRF nonce for the callback: generate it, verify
#   the redirect echoes it (constant-time). A mismatched state aborts the flow.
# - OIDC authenticates the user with the ID TOKEN — a signed JWT whose signature,
#   iss, aud == your client_id, exp, and nonce you all validate. The nonce binds
#   it to THIS login (replay defense).
# - Treating an ACCESS token as proof of login is the confused-deputy bug: access
#   tokens are audience-bound to an API/other client, carry no "who authenticated"
#   claim, and a naive verifier that reads `sub` will happily log an attacker in
#   with a token minted for a DIFFERENT client. Fix: require an id_token and check
#   aud + iss.
# - SAML and OIDC solve the same federation problem with the same checklist
#   (verify signature, audience, expiry, replay); SAML ships an XML assertion
#   (RSA XML-DSig), OIDC a JWT id_token. Use OIDC for new apps, SAML to
#   interoperate with entrenched enterprise IdPs.
# - Everything here is an in-process simulation; a real deployment adds TLS, real
#   browser redirects, RS256/JWKS public-key verification, and key rotation.
# =============================================================================

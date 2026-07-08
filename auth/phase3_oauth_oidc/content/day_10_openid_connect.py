"""
=============================================================================
Day 10 — OpenID Connect (OIDC): the AUTHENTICATION layer on top of OAuth 2.0
=============================================================================

Probed at: Google, Okta/Auth0-style loops, Microsoft, Amazon, Stripe, Uber.

The one distinction that trips people up:
  OAuth 2.0 = AUTHORIZATION (delegation). It answers "may this app access this
              resource?" It says NOTHING trustworthy about WHO the user is.
  OIDC      = AUTHENTICATION built on top of OAuth. It answers "WHO logged in?"
              by adding an ID TOKEN — a signed JWT about the user.

"Log in with Google" is OIDC, not raw OAuth. Using a raw OAuth access token as
proof of login is a real vulnerability (the "confused deputy" / token-substitution
class): an access token is a bearer credential for an API, not an assertion of
identity to YOUR app, and it may have been minted for a different client.

The JWT signing here (HS256) is REAL crypto (hmac + hashlib + base64url). The
cross-machine redirect reuses the Authorization Code + PKCE flow from Day 9 and
is simulated in-process.

-----------------------------------------------------------------------------
id_token  vs  access_token (know the audience of each)
-----------------------------------------------------------------------------
  ID TOKEN       A JWT FOR THE CLIENT. Proves who authenticated and when.
                 Audience (aud) = the client. The client VALIDATES it and reads
                 claims (sub, email, ...). It is NOT sent to resource servers.
  ACCESS TOKEN   A credential FOR THE RESOURCE SERVER (an API). The client treats
                 it as opaque and just forwards it. Audience = the API.
Rule of thumb: id_token is consumed by the CLIENT to learn the user's identity;
access_token is consumed by the API to authorize a call. Don't cross the streams.

-----------------------------------------------------------------------------
STANDARD id_token CLAIMS (all validated)
-----------------------------------------------------------------------------
  iss  Issuer   — who minted it (must equal the expected IdP URL).
  sub  Subject  — STABLE unique user id at the issuer (use this as the key, not
                  email — emails change and get reused).
  aud  Audience — the client_id it was minted for (reject if not yours).
  exp  Expiry   — reject if past (with small clock skew).
  iat  Issued-at.
  nonce         — echoes the random value the client sent on the auth request
                  (replay defense — see below).

-----------------------------------------------------------------------------
FLOW — "Log in with Google" (who sends what to whom)
-----------------------------------------------------------------------------

  USER          RELYING PARTY (your app)        OPENID PROVIDER (Google)
   |                   |                                  |
   | click "Login      |                                  |
   | with Google"      |                                  |
   |------------------>| generate NONCE + state + PKCE    |
   |                   | redirect to /authorize?          |
   |                   |   scope=openid email             |
   |                   |   response_type=code             |
   |                   |   nonce=<nonce> state=<state>    |
   |                   |   code_challenge=<S256>          |
   |<------------------|--------------------------------->|
   |  login + consent AT GOOGLE                           |
   |----------------------------------------------------->|
   |                   | redirect back ?code=..&state=..  |
   |<------------------|<---------------------------------|
   |                   | POST /token code + verifier      |
   |                   |--------------------------------->|
   |                   | { access_token, ID_TOKEN(JWT) }  |
   |                   |<---------------------------------|
   |                   | VALIDATE id_token:               |
   |                   |   signature (JWKS), iss, aud,    |
   |                   |   exp, and nonce == the one I sent
   |                   | -> now the app KNOWS who you are  |
   |                   | (optional) GET /userinfo with     |
   |                   | access_token for more claims      |
   |                   |--------------------------------->|

-----------------------------------------------------------------------------
DISCOVERY (.well-known) & JWKS
-----------------------------------------------------------------------------
  DISCOVERY: GET https://issuer/.well-known/openid-configuration returns a JSON
    document of endpoints (authorization_endpoint, token_endpoint,
    userinfo_endpoint, jwks_uri, ...). The client configures itself from it
    instead of hard-coding URLs.
  JWKS: the jwks_uri serves the provider's PUBLIC signing keys (as a JSON Web Key
    Set). For RS256 the client fetches the public key by `kid` and verifies the
    id_token signature. (Real OIDC uses RS256/asymmetric so the client needs only
    the PUBLIC key. We can't do real RSA on the stdlib, so this file signs with
    HS256 using a shared secret and explains the RS256 mechanism — see notes.)

-----------------------------------------------------------------------------
SECURE DEFAULTS + THE ATTACK EACH PREVENTS
-----------------------------------------------------------------------------
  Validate the id_token SIGNATURE      -> FORGED IDENTITY. Never trust claims
                                          from an unverified/`alg=none` token.
  Check aud == your client_id          -> TOKEN SUBSTITUTION. A token minted for
                                          another app must not log a user into
                                          yours.
  Check iss == expected issuer         -> ROGUE IdP / mix-up attack.
  Check exp (with small skew)          -> REPLAY of an expired token.
  Check nonce == the one you sent      -> ID-TOKEN REPLAY. Binds the token to
                                          THIS login attempt; a captured older
                                          id_token can't be replayed into a new
                                          session (the nonce won't match).
  Prefer id_token over raw access token-> "access token as login" confused-deputy.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What's the difference between OAuth 2.0 and OpenID Connect?"
A: OAuth is authorization/delegation — it grants an app scoped access to an API.
   OIDC adds authentication: a signed id_token (JWT) with standard identity
   claims (sub/iss/aud/exp/nonce) so the app learns WHO logged in. OIDC is a thin
   identity layer ON TOP of OAuth's Authorization Code flow.

Q: "id_token vs access_token — where does each go?"
A: The id_token is for the CLIENT to establish identity (aud = client, validate
   locally). The access_token is for the RESOURCE SERVER/API (aud = API, opaque
   to the client, just forwarded). Never send the id_token to an API as a
   credential, and never treat an access token as proof of login.

Q: "What's the nonce for, versus the state parameter?"
A: `state` is CSRF protection for the redirect (front channel). `nonce` binds the
   ISSUED ID TOKEN to this specific login request: the client sends a random
   nonce, the IdP embeds it in the id_token, the client checks it matches — so an
   old/captured id_token can't be replayed into a new session.

Q: "Why not just use the access token to log the user in?"
A: An access token is a bearer credential for an API, not an identity assertion
   to your app; it may have been issued to a different client, and it carries no
   verifiable "who authenticated" claim. That's the confused-deputy pitfall OIDC
   fixes with a validated, audience-restricted id_token.

Q: "How does the client learn the IdP's endpoints and keys?"
A: Discovery: the .well-known/openid-configuration document lists the endpoints
   and the jwks_uri; JWKS serves the public signing keys (by kid) used to verify
   the id_token signature.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Any, Optional


# --- REAL HS256 JWT (self-contained; base64url via base64) ------------------

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)          # restore stripped padding
    return base64.urlsafe_b64decode(s + pad)


def jwt_encode(payload: dict, secret: str) -> str:
    """Real HS256 JWT: base64url(header).base64url(payload).base64url(HMAC).

    header/payload are compact JSON; signature is HMAC-SHA256 over
    "header.payload" with `secret`.
    """
    header = {"alg": "HS256", "typ": "JWT"}
    h = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode())
    p = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signing_input = f"{h}.{p}".encode("ascii")
    sig = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    return f"{h}.{p}.{_b64url_encode(sig)}"


def jwt_decode(token: str, secret: str) -> dict:
    """Verify an HS256 JWT and return its claims; RAISE on any problem.

    Rejects `alg=none`, key-confusion, and tampering. Constant-time signature
    comparison. This is signature verification only — semantic claim checks
    (iss/aud/exp/nonce) live in validate_id_token so they can be tested apart.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("malformed JWT")
    h_b64, p_b64, sig_b64 = parts
    header = json.loads(_b64url_decode(h_b64))
    if header.get("alg") != "HS256":
        # Refuse alg=none and any algorithm we did not intend (key confusion).
        raise ValueError(f"unexpected alg: {header.get('alg')!r}")
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
        raise ValueError("bad signature (tampered or wrong key)")
    return json.loads(_b64url_decode(p_b64))


# --- id_token validation (the identity-layer semantics) ---------------------

class IdTokenError(Exception):
    """Raised when an id_token fails any OIDC validation check."""


def validate_id_token(token: str, *, secret: str, expected_iss: str,
                      expected_aud: str, expected_nonce: str,
                      now: int) -> dict:
    """Full OIDC id_token validation. RAISES IdTokenError on any failure.

    Checks, in order: signature (via jwt_decode), iss, aud, exp (with `now`
    injected for determinism), and nonce. Returns the claims on success.
    """
    try:
        claims = jwt_decode(token, secret)
    except ValueError as exc:
        raise IdTokenError(f"signature/format: {exc}") from exc
    if claims.get("iss") != expected_iss:
        raise IdTokenError("iss mismatch (rogue issuer / mix-up)")
    # aud may be a string or a list per spec; accept membership.
    aud = claims.get("aud")
    aud_ok = (aud == expected_aud) or (isinstance(aud, list) and expected_aud in aud)
    if not aud_ok:
        raise IdTokenError("aud mismatch (token minted for another client)")
    if "exp" not in claims or now >= claims["exp"]:
        raise IdTokenError("token expired")
    if claims.get("nonce") != expected_nonce:
        raise IdTokenError("nonce mismatch (id_token replay)")
    return claims


# --- OpenID Provider (IdP) — issues id_token + access_token -----------------

@dataclass
class OidcTokens:
    access_token: str
    id_token: str


class OpenIDProvider:
    """In-process simulation of an OpenID Provider (e.g. Google accounts).

    Real signing (HS256). Models discovery, the token endpoint, userinfo, and
    JWKS-by-analogy. `_now` is injectable so exp is deterministic in tests.
    """

    def __init__(self, issuer: str, signing_secret: str, now: int) -> None:
        self.issuer = issuer
        self._secret = signing_secret
        self._now = now
        # user directory: sub -> profile claims
        self._users: dict[str, dict] = {}

    def register_user(self, sub: str, email: str, name: str) -> None:
        self._users[sub] = {"sub": sub, "email": email, "name": name}

    def discovery_document(self) -> dict:
        """The .well-known/openid-configuration a client fetches to self-configure."""
        return {
            "issuer": self.issuer,
            "authorization_endpoint": f"{self.issuer}/authorize",
            "token_endpoint": f"{self.issuer}/token",
            "userinfo_endpoint": f"{self.issuer}/userinfo",
            "jwks_uri": f"{self.issuer}/jwks",
            "response_types_supported": ["code"],
            "id_token_signing_alg_values_supported": ["HS256"],  # RS256 in real life
            "scopes_supported": ["openid", "email", "profile"],
        }

    def jwks(self) -> dict:
        """Analog of the JWKS endpoint.

        NOTE: real OIDC uses RS256, so JWKS publishes the PUBLIC key and clients
        verify without any shared secret. We can't do real RSA on the stdlib, so
        we sign HS256 with a shared secret; the JWKS here is illustrative only.
        """
        return {"keys": [{"kty": "oct", "alg": "HS256", "kid": "demo-key-1",
                          "note": "HS256 shared-secret stand-in for an RS256 public key"}]}

    def issue(self, sub: str, aud: str, nonce: str, lifetime: int = 3600,
              scope: str = "openid email") -> OidcTokens:
        """Mint an access_token (opaque) and a signed id_token (JWT) for `sub`.

        The id_token carries the standard identity claims and echoes the client's
        nonce so the client can bind it to its login request.
        """
        if sub not in self._users:
            raise ValueError("unknown user")
        profile = self._users[sub]
        id_claims = {
            "iss": self.issuer,
            "sub": sub,
            "aud": aud,
            "iat": self._now,
            "exp": self._now + lifetime,
            "nonce": nonce,
            "email": profile["email"],
            "name": profile["name"],
        }
        id_token = jwt_encode(id_claims, self._secret)
        access_token = secrets.token_urlsafe(32)   # opaque credential for userinfo
        self._access_subjects = getattr(self, "_access_subjects", {})
        self._access_subjects[access_token] = sub  # map so /userinfo can resolve
        return OidcTokens(access_token=access_token, id_token=id_token)

    def userinfo(self, access_token: str) -> dict:
        """The userinfo endpoint: extra claims in exchange for the ACCESS token.

        Note: userinfo is authorized by the ACCESS token (an API call), not the
        id_token — reinforcing which token is for whom.
        """
        subjects = getattr(self, "_access_subjects", {})
        sub = subjects.get(access_token)
        if sub is None:
            raise PermissionError("invalid access token at userinfo")
        return dict(self._users[sub])


# --- Relying Party (the app doing "Log in with Google") ---------------------

class RelyingParty:
    """The client app. Generates a nonce per login and validates the id_token."""

    def __init__(self, client_id: str, idp: OpenIDProvider, idp_secret: str):
        self.client_id = client_id
        self._idp = idp
        self._idp_secret = idp_secret     # shared HS256 secret (RS256 -> public key)
        self._nonce: Optional[str] = None

    def begin_login(self) -> str:
        """Create and remember a per-login nonce; return it (goes on /authorize)."""
        self._nonce = secrets.token_urlsafe(16)
        return self._nonce

    def complete_login(self, tokens: OidcTokens, now: int) -> dict:
        """Validate the id_token against everything we expect; return identity."""
        assert self._nonce is not None
        claims = validate_id_token(
            tokens.id_token, secret=self._idp_secret,
            expected_iss=self._idp.issuer, expected_aud=self.client_id,
            expected_nonce=self._nonce, now=now,
        )
        return {"user_id": claims["sub"], "email": claims["email"]}


# --- Demos ------------------------------------------------------------------

NOW = 1_700_000_000   # fixed "current time" for deterministic exp checks


def demo_jwt_roundtrip_and_tamper() -> None:
    """Real HS256 sign/verify; a tampered token and alg=none are rejected."""
    tok = jwt_encode({"sub": "u1", "role": "user"}, "shhh")
    assert jwt_decode(tok, "shhh")["sub"] == "u1"

    # Wrong key fails.
    bad_key = False
    try:
        jwt_decode(tok, "wrong")
    except ValueError:
        bad_key = True
    assert bad_key

    # Tamper the payload -> signature check fails.
    h, p, s = tok.split(".")
    forged_payload = _b64url_encode(json.dumps({"sub": "admin"}).encode())
    tampered = f"{h}.{forged_payload}.{s}"
    tampered_rejected = False
    try:
        jwt_decode(tampered, "shhh")
    except ValueError:
        tampered_rejected = True
    assert tampered_rejected

    # alg=none forgery attempt is refused.
    none_header = _b64url_encode(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    none_tok = f"{none_header}.{p}."
    none_rejected = False
    try:
        jwt_decode(none_tok, "shhh")
    except ValueError:
        none_rejected = True
    assert none_rejected
    print("[ok] HS256 JWT: verify roundtrip, reject tamper / wrong-key / alg=none")


def demo_login_with_google_happy_path() -> None:
    """Full OIDC login: IdP issues id_token, relying party validates it."""
    idp = OpenIDProvider("https://accounts.google.example", "idp-hs256-secret", now=NOW)
    idp.register_user("google-uid-123", "grace@example.com", "Grace Hopper")
    rp = RelyingParty("my-web-app", idp, idp_secret="idp-hs256-secret")

    nonce = rp.begin_login()                     # front-channel nonce
    # (Auth Code + PKCE redirect happens here — see Day 9; simulated.)
    tokens = idp.issue("google-uid-123", aud="my-web-app", nonce=nonce)

    identity = rp.complete_login(tokens, now=NOW)
    assert identity == {"user_id": "google-uid-123", "email": "grace@example.com"}
    print("[ok] 'Log in with Google': id_token validated -> identity established")


def demo_nonce_replay_rejected() -> None:
    """An id_token minted for an OLD login (different nonce) is rejected."""
    idp = OpenIDProvider("https://idp.example", "s", now=NOW)
    idp.register_user("u", "u@example.com", "U")
    rp = RelyingParty("app", idp, idp_secret="s")

    rp.begin_login()                             # rp's current nonce
    # Attacker replays a token that was issued for a DIFFERENT (captured) nonce.
    stale = idp.issue("u", aud="app", nonce="an-old-captured-nonce")
    replayed = False
    try:
        rp.complete_login(stale, now=NOW)
    except IdTokenError:
        replayed = True
    assert replayed, "nonce mismatch must reject the id_token (replay defense)"
    print("[ok] id_token replay blocked (nonce mismatch)")


def demo_audience_and_issuer_checks() -> None:
    """A token minted for another client (aud) or a rogue issuer is rejected."""
    idp = OpenIDProvider("https://idp.example", "s", now=NOW)
    idp.register_user("u", "u@example.com", "U")
    rp = RelyingParty("app-A", idp, idp_secret="s")
    nonce = rp.begin_login()

    # Token minted for app-B: wrong audience.
    for_other = idp.issue("u", aud="app-B", nonce=nonce)
    wrong_aud = False
    try:
        rp.complete_login(for_other, now=NOW)
    except IdTokenError:
        wrong_aud = True
    assert wrong_aud, "aud check must reject a token minted for another client"

    # Forge an id_token from a rogue issuer (signed with the same secret).
    nonce2 = rp.begin_login()
    rogue = jwt_encode({"iss": "https://evil.example", "sub": "u", "aud": "app-A",
                        "exp": NOW + 100, "nonce": nonce2}, "s")
    wrong_iss = False
    try:
        validate_id_token(rogue, secret="s", expected_iss="https://idp.example",
                          expected_aud="app-A", expected_nonce=nonce2, now=NOW)
    except IdTokenError:
        wrong_iss = True
    assert wrong_iss, "iss check must reject a rogue issuer"
    print("[ok] aud + iss validation (token substitution / mix-up blocked)")


def demo_expiry_check() -> None:
    """An expired id_token is rejected once `now` passes exp."""
    idp = OpenIDProvider("https://idp.example", "s", now=NOW)
    idp.register_user("u", "u@example.com", "U")
    rp = RelyingParty("app", idp, idp_secret="s")
    nonce = rp.begin_login()
    tokens = idp.issue("u", aud="app", nonce=nonce, lifetime=60)

    # Valid at issue time.
    assert rp.complete_login(tokens, now=NOW)["user_id"] == "u"
    # Expired 61s later.
    expired = False
    try:
        rp.complete_login(tokens, now=NOW + 61)
    except IdTokenError:
        expired = True
    assert expired
    print("[ok] expired id_token rejected (deterministic exp via injected now)")


def demo_discovery_and_userinfo() -> None:
    """Discovery document lists endpoints; userinfo needs the ACCESS token."""
    idp = OpenIDProvider("https://idp.example", "s", now=NOW)
    idp.register_user("u", "u@example.com", "Ursula")
    doc = idp.discovery_document()
    assert doc["issuer"] == "https://idp.example"
    assert doc["token_endpoint"].endswith("/token")
    assert "jwks_uri" in doc

    tokens = idp.issue("u", aud="app", nonce="n")
    # userinfo is authorized by the ACCESS token (an API call), not the id_token.
    profile = idp.userinfo(tokens.access_token)
    assert profile["email"] == "u@example.com"
    bad = False
    try:
        idp.userinfo("not-a-real-token")
    except PermissionError:
        bad = True
    assert bad
    print("[ok] discovery lists endpoints; userinfo authorized by access_token")


def demo_id_vs_access_token_roles() -> None:
    """The id_token is a validated JWT for the client; access_token is opaque."""
    idp = OpenIDProvider("https://idp.example", "s", now=NOW)
    idp.register_user("u", "u@example.com", "U")
    tokens = idp.issue("u", aud="app", nonce="n")
    # id_token: a JWT the client can crack open and validate.
    assert tokens.id_token.count(".") == 2
    assert jwt_decode(tokens.id_token, "s")["aud"] == "app"
    # access_token: opaque to the client — no dots, not a JWT to be parsed.
    assert "." not in tokens.access_token
    print("[ok] id_token = validated JWT for client; access_token = opaque API cred")


def main() -> None:
    demo_jwt_roundtrip_and_tamper()
    demo_login_with_google_happy_path()
    demo_nonce_replay_rejected()
    demo_audience_and_issuer_checks()
    demo_expiry_check()
    demo_discovery_and_userinfo()
    demo_id_vs_access_token_roles()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - OAuth 2.0 is authorization (delegation); OIDC adds AUTHENTICATION on top via
#   a signed id_token. "Log in with Google" is OIDC. Using a raw access token as
#   proof of login is a confused-deputy vulnerability.
# - id_token (a JWT) is FOR THE CLIENT to establish identity — validate its
#   signature and claims locally. access_token is FOR THE API — opaque to the
#   client, just forwarded. Don't send an id_token to an API, or use an access
#   token to log a user in.
# - Validate EVERY id_token: signature (never alg=none), iss == expected issuer,
#   aud == your client_id, exp not past, and nonce == the one you sent. Each check
#   maps to an attack: forgery, mix-up, token substitution, replay of expired,
#   and id_token replay respectively.
# - `nonce` binds the id_token to THIS login (replay defense); `state` is CSRF for
#   the redirect. They are different parameters solving different problems.
# - Discovery (.well-known/openid-configuration) + JWKS let a client self-
#   configure endpoints and fetch the IdP's public signing keys. Real OIDC signs
#   with RS256 so clients need only the PUBLIC key; this file uses HS256 (stdlib)
#   and says so — the validation logic is identical, only the key model differs.
# - Use `sub` (stable) as the user key, never email (emails change / get reused).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OpenID Connect Core 1.0 — the id_token, standard claims, the
#   required validation steps, and the nonce replay defense —
#   https://openid.net/specs/openid-connect-core-1_0.html
# - Google Identity — OpenID Connect — a real IdP's discovery, JWKS,
#   and id_token validation in practice —
#   https://developers.google.com/identity/openid-connect/openid-connect
# - OpenID Foundation — How OpenID Connect works — high-level tour of
#   the flow and the identity layer over OAuth —
#   https://openid.net/developers/how-connect-works/
# =============================================================================

"""
=============================================================================
CAPSTONE — Session & Token Service (cookies, CSRF, JWTs, refresh rotation)
=============================================================================

Probed at: Okta/Auth0-style, Google, Amazon, Stripe, Uber, Cloudflare, GitHub.

This capstone welds Phase 2 into ONE keep-you-logged-in stack you could defend
in an interview. It carries a browser session four ways — opaque server-side
sessions, HMAC-signed stateless cookies, HS256 JWTs, and access+refresh token
pairs — and proves, with real crypto and real asserts, the ONE attack each
design element stops.

What is REAL vs SIMULATED:
  - REAL crypto: HMAC-SHA256 (`hmac`/`hashlib`) for signed cookies and HS256
    JWTs, `secrets` for every id/token, `hmac.compare_digest` for every secret
    comparison, `base64` for base64url.
  - The clock is INJECTED (a FakeClock) so JWT `exp` and refresh caps are
    deterministic — no wall clock, no sleeps in any assertion.
  - No browser, network, or database. The cookie flags, the CSRF cross-site
    POST, and the session store are in-process models — transport simulated,
    security logic production-shaped.

Days it draws from:
  - Day 04 (cookies & server-side sessions): opaque random id in a cookie,
    identity SERVER-SIDE, hardened cookie flags each pinned to an attack.
  - Day 05 (signed cookies & CSRF): value|HMAC tamper-evident cookie (readable,
    not forgeable) and a double-submit CSRF check that rejects a forged POST.
  - Day 06 (JWT): real HS256 encode/verify; reject alg=none, tamper, expired
    exp, wrong aud — the verifier, not the token, pins the algorithm.
  - Day 07 (token lifecycle): access+refresh split, refresh rotation with reuse
    detection (replay revokes the whole family), and an access-token denylist.

Where identity lives: an OPAQUE session keeps it server-side (revocable, needs a
lookup); a SIGNED COOKIE / JWT hands the client tamper-evident state the server
trusts statelessly (no lookup, but revocation is the hard part Day 07 answers
with short TTLs + refresh rotation + denylist).
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from typing import Optional


# --- Injectable clock (deterministic exp / caps; no wall clock) --------------

class FakeClock:
    """Test clock: time advances only when you call advance()."""

    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- base64url helpers (no padding), per the cookie/JWT specs ----------------

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


# --- Day 04: opaque server-side session (identity lives SERVER-SIDE) ---------

class SessionStore:
    """Maps an opaque random session id -> identity, held SERVER-SIDE.

    The client holds only the id (a bearer token). Identity never leaves the
    server, which is what makes the scheme trivially revocable: delete the row
    and the id is dead everywhere.
    """

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    @staticmethod
    def new_id() -> str:
        """256-bit unguessable id from `secrets` (never random/uuid1)."""
        return secrets.token_urlsafe(32)

    def create(self, user: str) -> str:
        sid = self.new_id()
        self._store[sid] = user
        return sid

    def resolve(self, sid: Optional[str]) -> Optional[str]:
        return self._store.get(sid) if sid else None

    def revoke(self, sid: str) -> None:
        self._store.pop(sid, None)


# --- Day 05: HMAC-signed stateless cookie (readable, tamper-evident) ---------

def sign_cookie(payload: str, secret: str) -> str:
    """Return `base64url(payload).hex_hmac` — a tamper-evident signed cookie.

    Integrity only: the payload stays READABLE (base64, not encrypted). The
    client cannot forge a valid mac without `secret`.  [stops cookie tampering]
    """
    key = secret.encode("utf-8")
    mac = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{_b64url_encode(payload.encode('utf-8'))}.{mac}"


def read_cookie_payload_UNVERIFIED(cookie: str) -> str:
    """Decode the payload WITHOUT checking the mac — proves it is READABLE.

    Named loudly: this is not verification. It exists only to show a signed
    cookie is base64, not ciphertext — never trust what it returns.
    """
    payload_b64, _mac = cookie.split(".", 1)
    return _b64url_decode(payload_b64).decode("utf-8")


def verify_cookie(cookie: str, secret: str) -> str:
    """Verify a signed cookie and return the payload, or raise on tampering.

    Uses hmac.compare_digest (CONSTANT-TIME) so a forger cannot recover the mac
    byte-by-byte via timing.                              [stops timing attack]
    """
    try:
        payload_b64, mac = cookie.split(".", 1)
        payload = _b64url_decode(payload_b64).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("malformed signed cookie") from exc
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, expected):
        raise ValueError("bad cookie signature (tampered or wrong key)")
    return payload


# --- Day 04/05: cookie flags, each pinned to the attack it blocks ------------

@dataclass(frozen=True)
class Cookie:
    """A cookie plus its hardening flags. `http_only` hides it from JS,
    `secure` pins it to HTTPS, `same_site` controls cross-site sending."""
    name: str
    value: str
    http_only: bool = True
    secure: bool = True
    same_site: str = "Lax"           # "Lax" | "Strict" | "None"

    def set_cookie_header(self) -> str:
        parts = [f"{self.name}={self.value}", f"Path=/", f"SameSite={self.same_site}"]
        if self.secure:
            parts.append("Secure")
        if self.http_only:
            parts.append("HttpOnly")
        return "; ".join(parts)


def xss_can_read(cookie: Cookie) -> bool:
    """XSS calls document.cookie. HttpOnly hides it."""
    return not cookie.http_only               # HttpOnly -> False [stops XSS theft]


def sent_over_plaintext(cookie: Cookie) -> bool:
    """A plaintext (HTTP) hop. A Secure cookie refuses to ride it."""
    return not cookie.secure                  # Secure -> False [stops sniffing]


def sent_on_cross_site_post(cookie: Cookie) -> bool:
    """A cross-site POST from evil.com. SameSite=Lax/Strict withholds it."""
    return cookie.same_site == "None"         # Lax/Strict -> False [blunts CSRF]


# --- Day 05: double-submit CSRF check ----------------------------------------

def issue_csrf_token() -> str:
    """A fresh, unguessable CSRF token from `secrets` (never `random`)."""
    return secrets.token_urlsafe(32)


def validate_csrf(cookie_token: str, header_token: str) -> bool:
    """Double-submit: the header must equal the CSRF cookie (constant-time).

    An attacker's cross-site page can force the cookie to be SENT but cannot
    READ it (same-origin policy) to echo it into the header.       [stops CSRF]
    """
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)


# --- Day 06: real HS256 JWT (stdlib) -----------------------------------------

class JWTError(Exception):
    """Any JWT validation failure (bad signature, tamper, alg=none, expired)."""


def _json_b64(obj: dict) -> str:
    return _b64url_encode(json.dumps(obj, separators=(",", ":"),
                                     sort_keys=True).encode("utf-8"))


def _hs256_sig(signing_input: str, secret: str) -> str:
    mac = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"),
                   hashlib.sha256).digest()
    return _b64url_encode(mac)


def jwt_encode(payload: dict, secret: str) -> str:
    """Encode a REAL HS256 JWT: header.payload.signature (base64url, no pad)."""
    header_b64 = _json_b64({"alg": "HS256", "typ": "JWT"})
    payload_b64 = _json_b64(payload)
    sig = _hs256_sig(f"{header_b64}.{payload_b64}", secret)
    return f"{header_b64}.{payload_b64}.{sig}"


def jwt_verify_naive_INSECURE(token: str, secret: str) -> dict:
    """A deliberately BROKEN verifier: it trusts the token's `alg` header.

    For alg=none it skips the signature entirely; for HS256 it checks the mac.
    Present ONLY to demonstrate the alg=none forgery below. NEVER ship this.
    """
    header_b64, payload_b64, sig_b64 = token.split(".")
    header = json.loads(_b64url_decode(header_b64))
    payload = json.loads(_b64url_decode(payload_b64))
    if header.get("alg") == "none":
        return payload                        # THE BUG: unsigned token trusted
    expected = _hs256_sig(f"{header_b64}.{payload_b64}", secret)
    if not hmac.compare_digest(sig_b64, expected):
        raise JWTError("bad signature")
    return payload


def jwt_verify(token: str, secret: str, *, now: float,
               audience: Optional[str] = None) -> dict:
    """Verify an HS256 JWT and return its claims, or raise JWTError.

    Secure by default. The VERIFIER pins alg=HS256 (killing alg=none AND
    RS256/HS256 confusion), recomputes the mac in constant time, enforces `exp`
    against the INJECTED `now`, and checks `aud` when the caller supplies one.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise JWTError("malformed token: expected 3 parts")
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, json.JSONDecodeError) as exc:
        raise JWTError("malformed token: bad base64/JSON") from exc

    # 1) Algorithm decided by the VERIFIER, not the token. Kills alg=none.
    if header.get("alg") != "HS256":
        raise JWTError(f"unexpected alg {header.get('alg')!r}: only HS256 accepted")
    # 2) Recompute + constant-time compare. Any tamper changes the input.
    expected = _hs256_sig(f"{header_b64}.{payload_b64}", secret)
    if not hmac.compare_digest(sig_b64, expected):
        raise JWTError("signature verification failed (tampered or wrong key)")
    # 3) Expiry against the injected clock.
    if "exp" not in payload:
        raise JWTError("missing required 'exp' claim")
    if now >= float(payload["exp"]):
        raise JWTError("token expired")
    # 4) Audience: if the caller says who they are, the token must be for them.
    if audience is not None:
        aud = payload.get("aud")
        aud_set = set(aud) if isinstance(aud, list) else {aud}
        if audience not in aud_set:
            raise JWTError(f"audience mismatch: token aud={aud!r}")
    return payload


# --- Day 07: access + refresh, rotation with reuse detection, denylist -------

class TokenReuseError(Exception):
    """Raised when a rotated-away refresh token is replayed (theft signal)."""


@dataclass
class _RefreshFamily:
    user: str
    active: str
    used: set = field(default_factory=set)
    revoked: bool = False


class TokenService:
    """Issues access+refresh pairs, rotates refresh with reuse detection, and
    revokes access tokens immediately via a jti denylist.

    Refresh tokens are stored SERVER-SIDE (stateful) so they are revocable.
    Access tokens are short-lived JWTs checked against expiry + a denylist —
    the "short TTL + optional denylist" production pattern.
    """

    def __init__(self, clock: FakeClock, secret: str, *,
                 access_ttl: float = 300.0, refresh_ttl: float = 1_209_600.0) -> None:
        self._clock = clock
        self._secret = secret
        self._access_ttl = access_ttl
        self._refresh_ttl = refresh_ttl
        self._families: dict[str, _RefreshFamily] = {}   # family_id -> family
        self._family_expiry: dict[str, float] = {}
        self._refresh_index: dict[str, str] = {}         # refresh token -> family_id
        self._denylist: set = set()                      # revoked access jtis

    def login(self, user: str) -> tuple[str, str]:
        """Mint the first (access JWT, refresh token) pair for `user`."""
        family_id = secrets.token_urlsafe(16)
        refresh = secrets.token_urlsafe(32)
        self._families[family_id] = _RefreshFamily(user=user, active=refresh)
        self._family_expiry[family_id] = self._clock.now() + self._refresh_ttl
        self._refresh_index[refresh] = family_id
        return self._mint_access(user, family_id), refresh

    def _mint_access(self, user: str, family_id: str) -> str:
        return jwt_encode({
            "sub": user, "fam": family_id,
            "jti": secrets.token_urlsafe(12),
            "exp": self._clock.now() + self._access_ttl,
        }, self._secret)

    def refresh(self, refresh_token: str) -> tuple[str, str]:
        """Rotate the refresh token, with REUSE DETECTION.

        A refresh token is single-use. Replaying one already rotated away (or a
        token from a revoked family) means a race or a THEFT — we cannot tell,
        so we assume the worst and REVOKE THE WHOLE FAMILY, forcing re-login.
        """
        family_id = self._refresh_index.get(refresh_token)
        if family_id is None:
            raise TokenReuseError("unknown refresh token")
        family = self._families[family_id]
        if family.revoked:
            raise TokenReuseError("refresh family revoked; re-login required")
        if self._clock.now() >= self._family_expiry[family_id]:
            family.revoked = True
            raise TokenReuseError("refresh family expired; re-login required")
        if refresh_token in family.used:
            family.revoked = True             # REUSE DETECTED -> nuke the family
            raise TokenReuseError(
                "refresh token reuse detected -> family revoked (theft response)")
        if refresh_token != family.active:
            family.revoked = True
            raise TokenReuseError("stale refresh token -> family revoked")
        # Normal rotation: retire the presented token, issue a fresh one.
        family.used.add(refresh_token)
        new_refresh = secrets.token_urlsafe(32)
        family.active = new_refresh
        self._refresh_index[new_refresh] = family_id
        return self._mint_access(family.user, family_id), new_refresh

    def validate_access(self, access_jwt: str) -> str:
        """Return the user if the access token is live, else raise.

        Enforces JWT expiry AND the jti denylist AND the family's revoked flag —
        so refresh-family revocation instantly kills that family's access tokens.
        """
        claims = jwt_verify(access_jwt, self._secret, now=self._clock.now())
        if claims["jti"] in self._denylist:
            raise TokenReuseError("access token revoked (denylisted)")
        fam = self._families.get(claims["fam"])
        if fam is not None and fam.revoked:
            raise TokenReuseError("access token's family revoked")
        return claims["sub"]

    def revoke_access(self, access_jwt: str) -> None:
        """Add a still-valid access token's jti to the denylist (logout-now)."""
        claims = json.loads(_b64url_decode(access_jwt.split(".")[1]))
        self._denylist.add(claims["jti"])


# --- Demos ------------------------------------------------------------------

def demo_opaque_session_vs_signed_cookie() -> None:
    print("Demo 1: opaque server-side session vs HMAC-signed stateless cookie")
    # Opaque session: identity lives SERVER-SIDE; the cookie is just a random id.
    store = SessionStore()
    sid = store.create("alice")
    assert "alice" not in sid                          # id reveals no identity
    assert store.resolve(sid) == "alice"               # server resolves it
    store.revoke(sid)
    assert store.resolve(sid) is None                  # revoked instantly

    # Signed cookie: the CLIENT holds the state; the server trusts it statelessly.
    secret = "server-signing-key"
    cookie = sign_cookie("user=bob&role=user", secret)
    # READABLE: signing is integrity, NOT encryption — the payload is plain.
    assert read_cookie_payload_UNVERIFIED(cookie) == "user=bob&role=user"
    assert verify_cookie(cookie, secret) == "user=bob&role=user"

    # NOT FORGEABLE: flip role=user -> role=admin; the old mac no longer matches.
    _payload_b64, mac = cookie.split(".", 1)
    forged = f"{_b64url_encode(b'user=bob&role=admin')}.{mac}"
    try:
        verify_cookie(forged, secret)
        raise AssertionError("tampered signed cookie must be rejected")
    except ValueError:
        pass
    print("  session id carries no identity; signed cookie is readable but "
          "cannot be forged without the key")


def demo_cookie_flags_and_csrf() -> None:
    print("Demo 2: cookie flags (each blocks one attack) + double-submit CSRF")
    hardened = Cookie("__Host-sid", SessionStore.new_id(),
                      http_only=True, secure=True, same_site="Lax")
    header = hardened.set_cookie_header()
    for required in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
        assert required in header, f"missing hardening: {required}"

    # Each flag pinned to the attack it blocks, vs a wide-open cookie.
    naked = Cookie("sid", "x", http_only=False, secure=False, same_site="None")
    assert xss_can_read(naked) and not xss_can_read(hardened)            # HttpOnly
    assert sent_over_plaintext(naked) and not sent_over_plaintext(hardened)  # Secure
    assert sent_on_cross_site_post(naked) and not sent_on_cross_site_post(hardened)  # SameSite

    # Double-submit CSRF: header must equal the CSRF cookie.
    csrf = issue_csrf_token()
    assert validate_csrf(csrf, header_token=csrf) is True               # our page
    # Forged cross-site POST: evil.com can send the cookie but can't READ it to
    # set the header, so it guesses/omits -> rejected.
    assert validate_csrf(csrf, header_token="attacker-cant-read-cookie") is False
    assert validate_csrf(csrf, header_token="") is False
    print("  HttpOnly stops XSS read, Secure stops plaintext intercept, SameSite "
          "stops CSRF; double-submit rejects the forged cross-site POST")


def demo_jwt_hardening() -> None:
    print("Demo 3: real HS256 JWT — reject alg=none, tamper, expired, wrong aud")
    secret = "super-secret-signing-key"
    now = 1_000_000.0
    token = jwt_encode({"sub": "u1", "aud": "billing-api", "exp": now + 300}, secret)

    # Happy path verifies; header + payload are READABLE (signed, not encrypted).
    assert jwt_verify(token, secret, now=now, audience="billing-api")["sub"] == "u1"
    assert json.loads(_b64url_decode(token.split(".")[0]))["alg"] == "HS256"

    # alg=none forgery: the NAIVE verifier accepts it; the hardened one rejects.
    none_tok = f"{_json_b64({'alg': 'none', 'typ': 'JWT'})}." \
               f"{_json_b64({'sub': 'admin', 'exp': now + 300})}."
    assert jwt_verify_naive_INSECURE(none_tok, secret)["sub"] == "admin"   # the vuln
    try:
        jwt_verify(none_tok, secret, now=now)
        raise AssertionError("hardened verifier must reject alg=none")
    except JWTError:
        pass

    # Tampered payload (original signature reused) -> signature no longer matches.
    h, _p, s = token.split(".")
    tampered = f"{h}.{_json_b64({'sub': 'admin', 'aud': 'billing-api', 'exp': now + 300})}.{s}"
    try:
        jwt_verify(tampered, secret, now=now)
        raise AssertionError("tampered payload must be rejected")
    except JWTError:
        pass

    # Expired exp (injected clock past exp) and wrong aud both rejected.
    try:
        jwt_verify(token, secret, now=now + 301)
        raise AssertionError("expired token must be rejected")
    except JWTError:
        pass
    try:
        jwt_verify(token, secret, now=now, audience="other-api")
        raise AssertionError("wrong audience must be rejected")
    except JWTError:
        pass
    print("  verifier pins alg=HS256 (kills alg=none), catches tamper, and "
          "enforces exp + aud against an injected clock")


def demo_refresh_rotation_and_revocation() -> None:
    print("Demo 4: refresh rotation w/ reuse detection + access-token denylist")
    clock = FakeClock(0.0)
    svc = TokenService(clock, secret="token-service-key", access_ttl=300)
    access1, r1 = svc.login("carol")
    assert svc.validate_access(access1) == "carol"

    # Access token expires on its short TTL (injected clock).
    clock.advance(301)
    try:
        svc.validate_access(access1)
        raise AssertionError("expired access token must be rejected")
    except JWTError:
        pass
    clock.advance(-301)                                # rewind for the rest

    # Normal rotation: r1 -> r2 -> r3.
    access2, r2 = svc.refresh(r1)
    _access3, r3 = svc.refresh(r2)
    assert r2 != r1 and r3 != r2
    assert svc.validate_access(access2) == "carol"

    # REUSE DETECTION: an attacker replays the already-rotated r1 ...
    try:
        svc.refresh(r1)
        raise AssertionError("replayed refresh token must trigger reuse detection")
    except TokenReuseError:
        pass
    # ... which revokes the WHOLE family: the thief's r3 is now worthless, and
    # access tokens minted in the family are dead too.
    try:
        svc.refresh(r3)
        raise AssertionError("family revocation must kill every refresh token")
    except TokenReuseError:
        pass
    try:
        svc.validate_access(access2)
        raise AssertionError("family revocation must invalidate access tokens")
    except TokenReuseError:
        pass

    # DENYLIST: immediate revocation of a still-valid access token (logout-now).
    _access, fresh_r = svc.login("dave")
    access_d, _r = svc.refresh(fresh_r)
    assert svc.validate_access(access_d) == "dave"
    svc.revoke_access(access_d)
    try:
        svc.validate_access(access_d)
        raise AssertionError("denylisted access token must be rejected")
    except TokenReuseError:
        pass
    print("  replaying a rotated refresh token revokes the whole family; the "
          "denylist kills a still-valid access token immediately")


def main() -> None:
    demo_opaque_session_vs_signed_cookie()
    print()
    demo_cookie_flags_and_csrf()
    print()
    demo_jwt_hardening()
    print()
    demo_refresh_rotation_and_revocation()
    print("\nCapstone passed: opaque vs signed cookies, cookie-flag defenses + "
          "CSRF, hardened HS256 JWTs, and refresh rotation with revocation.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Opaque session = random id in a cookie + identity SERVER-SIDE (revocable via
#   a store delete). Signed cookie / JWT = the client holds tamper-evident state
#   the server trusts without a lookup: readable (base64), forgery-proof (HMAC).
# - Cookie hardening is one flag per attack: HttpOnly (XSS can't read it), Secure
#   (no plaintext leak), SameSite=Lax/Strict (cross-site POSTs withheld). CSRF's
#   root cause is ambient authority; double-submit beats it because evil.com can
#   SEND your cookie but cannot READ it to echo the token into a header.
# - A JWT is signed, not encrypted. The VERIFIER — not the token — pins the
#   algorithm; that one check kills alg=none AND RS256/HS256 confusion. Always
#   check exp (against an injected clock) and aud, and compare with compare_digest.
# - Stateless JWTs are hard to revoke; buy revocation with SHORT access TTLs plus
#   refresh rotation and a small jti denylist. That tradeoff IS the interview
#   answer.
# - Refresh tokens are single-use and ROTATE; replaying an already-rotated token
#   signals theft, so you revoke the ENTIRE family and force re-login — killing
#   the thief's tokens and the victim's together.
# - Every path fails CLOSED: unknown id, tampered cookie/JWT, alg=none, expired,
#   wrong aud, reused refresh, denylisted access -> denied, never a silent accept.
# =============================================================================

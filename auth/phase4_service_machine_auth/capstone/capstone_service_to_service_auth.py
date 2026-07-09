"""
=============================================================================
CAPSTONE — Service-to-Service & Machine Auth (signing, identities, MFA)
=============================================================================

Probed at: Amazon/AWS, Stripe, Cloudflare, Twilio, Google, Okta/Auth0, Uber.

This capstone welds Phase 4 into ONE machine-authentication story you could
defend in an interview: how CODE proves who it is to other code, and how a
human adds a second factor on top. It signs requests SigV4-style, defends
replay two ways, contrasts three machine identities from worst to best, and
runs real RFC-6238 TOTP — every claim backed by an assert, no print narrative.

What is REAL vs SIMULATED:
  - REAL crypto: HMAC-SHA256 request signing + sha256 body hashing (Day 12),
    RFC-6238 TOTP on HMAC-SHA1 with dynamic truncation (Day 14), and
    hmac.compare_digest for every secret comparison.
  - SIMULATED (labeled at each use): the mTLS cert's CA "signature" is HMAC
    standing in for RSA/ECDSA the stdlib can't do, and the WebAuthn origin
    check models rpId binding without a real asymmetric authenticator. The
    PROTOCOL STEPS (who signs, who verifies, what identity is extracted) are
    faithful; only the signature primitive is swapped.
  - The clock is INJECTED (a FakeClock) so replay windows, cert expiry, token
    TTLs, and TOTP steps are deterministic — no wall clock, no sleeps.
  - No network, no filesystem, no DB. Transport is a dict passed in-process.

Days it draws from:
  - Day 12 (API keys & HMAC request signing): canonical request + SigV4-style
    signature; tamper + replay defense; nonce cache for exactly-once.
  - Day 13 (service accounts, mTLS, workload identity): the ladder from a
    static shared secret to a CA-signed cert to a platform-minted short-lived
    token with nothing stored on disk.
  - Day 14 (MFA, TOTP, WebAuthn): real TOTP with a drift window and single-use
    replay defense; why TOTP is phishable but origin-bound WebAuthn is not.

-----------------------------------------------------------------------------
THE ONE-LINE THESIS OF EACH SECTION
-----------------------------------------------------------------------------
  1. Sign the request, not just the caller — bind method/path/query/body/time
     so a MITM can't tamper and a captured request can't be replayed.
  2. A timestamp window is necessary but NOT sufficient against replay; you
     need a nonce cache to get exactly-once inside the window.
  3. Machine identity improves as the secret gets shorter-lived and less
     stored: static key (durable blast radius) -> mTLS cert -> workload token.
  4. TOTP is real and phishable; WebAuthn binds to the origin so a relayed
     signature is useless at the real site.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Dict, Optional


# --- Injectable clock (deterministic windows / TTLs; no wall clock) ----------

class FakeClock:
    """Test clock: time advances only when you call advance()."""

    def __init__(self, start: int = 0) -> None:
        self._t = start

    def now(self) -> int:
        return self._t

    def advance(self, seconds: int) -> None:
        self._t += seconds


# =============================================================================
# SECTION 1 — SigV4-style HMAC request signing (Day 12) [REAL crypto]
# =============================================================================

@dataclass
class Request:
    """A minimal HTTP-ish request we can sign and ship as a plain object."""
    method: str
    path: str
    query: Dict[str, str] = field(default_factory=dict)
    headers: Dict[str, str] = field(default_factory=dict)
    body: bytes = b""


# Headers that participate in the signature. Both sides MUST agree on this set.
_SIGNED_HEADERS = ("host", "x-nonce", "x-timestamp")


def canonical_request(req: Request) -> str:
    """Serialize a request into ONE canonical string both sides reproduce byte
    for byte — the heart of SigV4. Layout (newline-separated):

        METHOD
        PATH
        sorted "k=v&k=v" query
        sorted "name:value" signed headers
        hex(sha256(body))

    If client and server canonicalize differently the signature won't match —
    the classic 'SignatureDoesNotMatch' support ticket.
    """
    method = req.method.upper()
    q = "&".join(f"{k}={req.query[k]}" for k in sorted(req.query))
    hdr = {k.lower(): str(v) for k, v in req.headers.items()}
    signed = "\n".join(f"{name}:{hdr.get(name, '')}" for name in sorted(_SIGNED_HEADERS))
    body_hash = hashlib.sha256(req.body).hexdigest()
    return "\n".join([method, req.path, q, signed, body_hash])


def sign_request(req: Request, secret: str, key_id: str, timestamp: int,
                 nonce: str) -> Request:
    """Attach X-KeyId, X-Timestamp, X-Nonce and X-Signature to the request.

    signature = HMAC-SHA256(secret, canonical_request). The timestamp and nonce
    are inside the signed header set, so they are covered by the MAC and cannot
    be altered without breaking the signature.
    """
    req.headers["x-timestamp"] = str(timestamp)
    req.headers["x-nonce"] = nonce
    message = canonical_request(req).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    req.headers["x-keyid"] = key_id
    req.headers["x-signature"] = sig
    return req


def verify_signature_and_window(req: Request, secret: str, now: int,
                                window: int = 300) -> bool:
    """Recompute the signature and enforce the timestamp window ONLY.

    This is deliberately NAIVE about replay: it accepts ANY request whose
    signature is valid and whose timestamp is within +/- window. Section 2
    proves that is not enough. Uses compare_digest (constant-time).
    """
    presented = req.headers.get("x-signature")
    ts_raw = req.headers.get("x-timestamp")
    if not presented or ts_raw is None:
        return False
    try:
        ts = int(ts_raw)
    except (TypeError, ValueError):
        return False
    if abs(now - ts) > window:          # REPLAY window (necessary, not sufficient)
        return False
    expected = hmac.new(secret.encode("utf-8"),
                        canonical_request(req).encode("utf-8"),
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, presented)


class ReplayGuard:
    """Closes the replay gap the timestamp window leaves open: a NONCE CACHE.

    A signed request is single-use — the first presentation of a nonce is
    accepted and remembered; any re-presentation (even with a still-valid
    signature and an in-window timestamp) is rejected. Exactly-once.
    """

    def __init__(self) -> None:
        self._seen: set[str] = set()

    def check(self, req: Request, secret: str, now: int, window: int = 300) -> bool:
        if not verify_signature_and_window(req, secret, now, window):
            return False
        nonce = req.headers.get("x-nonce")
        if nonce is None or nonce in self._seen:
            return False                # REPLAY: this nonce was already spent
        self._seen.add(nonce)
        return True


# =============================================================================
# SECTION 2 — Three machine identities (Day 13), worst to best
# =============================================================================

# --- Identity A: a static, long-lived, SHARED API key (the blast-radius one) --

def hash_key(key: str) -> str:
    """Store the key HASHED (sha256; it's already high-entropy). Password lesson
    applied to machine secrets: a DB/log leak of hashes can't be replayed."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@dataclass
class StaticApiKey:
    """A long-lived shared secret. Its danger is DURABLE BLAST RADIUS: many
    callers share it, it lives in env/CI/git, and it never expires on its own —
    a single leak compromises every caller until a manual rotation completes."""
    key_hash: str
    active: bool = True


# --- Identity B: an mTLS client cert [SIMULATED — HMAC stands in for RSA] -----
# A real CA signs with RSA/ECDSA the stdlib can't do; here the CA "signs" the
# cert body with HMAC over a CA secret. VERIFY + identity extraction + EXPIRY
# mirror real mTLS; only the signature primitive differs. Do not ship this.

@dataclass(frozen=True)
class Certificate:
    """A toy X.509-ish cert: subject (the identity), CA signature, and expiry."""
    subject: str
    not_after: int
    signature: str


class CertificateAuthority:
    """SIMULATED CA: issues certs bound to a subject + expiry, verifies them."""

    def __init__(self) -> None:
        self._ca_secret = secrets.token_bytes(32)   # real life: an RSA private key

    def _sign(self, subject: str, not_after: int) -> str:
        body = f"{subject}|{not_after}".encode("utf-8")
        return hmac.new(self._ca_secret, body, hashlib.sha256).hexdigest()

    def issue(self, subject: str, not_after: int) -> Certificate:
        return Certificate(subject, not_after, self._sign(subject, not_after))

    def verify(self, cert: Certificate, now: int) -> bool:
        """CA-signature check (constant-time) AND expiry against the injected clock."""
        expected = self._sign(cert.subject, cert.not_after)
        if not hmac.compare_digest(expected, cert.signature):
            return False                # not signed by THIS CA (impersonation)
        return now < cert.not_after     # expired certs are rejected


# --- Identity C: a platform-minted short-lived workload token [SIMULATED sig] --
# The platform ATTESTS a workload and mints a short-lived token on demand. Token
# integrity is real HMAC here; a real platform (GCP WI / IMDS) uses asymmetric.
# The security win — NOTHING stored on disk, token dies in minutes — is faithful.

class WorkloadIdentityProvider:
    """SIMULATED platform identity endpoint. Attests workloads and mints
    short-lived tokens; the workload stores no durable secret and simply
    re-asks (auto-renews) when its token nears expiry."""

    def __init__(self, trust_domain: str = "prod.internal") -> None:
        self.trust_domain = trust_domain
        self._signing_key = secrets.token_bytes(32)
        self._attested: Dict[str, str] = {}       # workload_id -> spiffe id

    def attest(self, workload_id: str, service_account: str) -> str:
        spiffe_id = f"spiffe://{self.trust_domain}/sa/{service_account}"
        self._attested[workload_id] = spiffe_id
        return spiffe_id

    def issue_token(self, workload_id: str, now: int, ttl: int = 300) -> str:
        spiffe_id = self._attested.get(workload_id)
        if spiffe_id is None:
            raise PermissionError(f"workload {workload_id!r} is not attested")
        payload = f"{spiffe_id}|{now + ttl}"
        sig = hmac.new(self._signing_key, payload.encode("utf-8"),
                       hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    def validate(self, token: str, now: int) -> Optional[str]:
        try:
            payload, sig = token.rsplit(".", 1)
        except ValueError:
            return None
        expected = hmac.new(self._signing_key, payload.encode("utf-8"),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            return None                 # tampered / wrong issuer
        spiffe_id, exp_raw = payload.rsplit("|", 1)
        if now >= int(exp_raw):
            return None                 # expired — short-lived by design
        return spiffe_id


# =============================================================================
# SECTION 3 — MFA: real RFC-6238 TOTP + an origin-bound WebAuthn check (Day 14)
# =============================================================================

def _hotp(key: bytes, counter: int, digits: int = 6) -> str:
    """HOTP (RFC 4226) core: HMAC-SHA1 then DYNAMIC TRUNCATION to `digits`."""
    mac = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    binary = ((mac[offset] & 0x7F) << 24
              | (mac[offset + 1] & 0xFF) << 16
              | (mac[offset + 2] & 0xFF) << 8
              | (mac[offset + 3] & 0xFF))
    return str(binary % (10 ** digits)).zfill(digits)


def totp(secret_b32: str, timestamp: int, step: int = 30, digits: int = 6) -> str:
    """RFC-6238 TOTP: counter = floor(unix_time / step), then HOTP. Deterministic
    for a fixed timestamp — the demos assert against a known value."""
    key = base64.b32decode(secret_b32, casefold=True)
    return _hotp(key, timestamp // step, digits=digits)


class TotpValidator:
    """Verifies a TOTP code with a +/-1 step drift window AND single-use replay
    defense: once a code is accepted for a step, re-presenting it in the same
    step (a captured-code replay) is rejected. Constant-time compare throughout."""

    def __init__(self, secret_b32: str, step: int = 30, window: int = 1) -> None:
        self._secret = secret_b32
        self._step = step
        self._window = window
        self._used_steps: set[int] = set()   # steps already spent (replay guard)

    def verify(self, code: str, now: int) -> bool:
        counter = now // self._step
        for delta in range(-self._window, self._window + 1):
            step = counter + delta
            candidate = totp(self._secret, step * self._step, step=self._step)
            if hmac.compare_digest(candidate, code):
                if step in self._used_steps:
                    return False         # REPLAY: this step's code already spent
                self._used_steps.add(step)
                return True
        return False


@dataclass
class Authenticator:
    """SIMULATED WebAuthn key: signs (origin + challenge). In reality an ECDSA
    private key that never leaves the device; here HMAC over a per-cred secret."""
    _secret: bytes = field(default_factory=lambda: secrets.token_bytes(32))

    def sign(self, origin: str, challenge: bytes) -> str:
        return hmac.new(self._secret, origin.encode("utf-8") + b"|" + challenge,
                        hashlib.sha256).hexdigest()


def webauthn_verify(pubkey: bytes, server_origin: str, challenge: bytes,
                    signature: str) -> bool:
    """Verify a signature the authenticator BOUND TO ITS ORIGIN. The server pins
    its OWN origin, so a signature produced for a phishing origin cannot verify —
    that origin binding is what TOTP lacks and why WebAuthn is phishing-resistant."""
    expected = hmac.new(pubkey, server_origin.encode("utf-8") + b"|" + challenge,
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


# --- Demos ------------------------------------------------------------------

def demo_request_signing_binds_everything() -> None:
    print("Demo 1: SigV4-style signing binds method/path/query/body/timestamp")
    secret = "shared-signing-secret"
    base = Request(method="POST", path="/v1/charges", query={"expand": "customer"},
                   headers={"host": "api.example.com"},
                   body=b'{"amount":1000,"currency":"usd"}')
    signed = sign_request(base, secret, key_id="cust_42", timestamp=1_000_000,
                          nonce="n-1")
    # A valid signature accepts within the window.
    assert verify_signature_and_window(signed, secret, now=1_000_030) is True

    # Flipping ANY covered byte breaks the signature. Rebuild each tamper fresh.
    def _tamper(mutate) -> Request:
        r = sign_request(Request("POST", "/v1/charges", {"expand": "customer"},
                                 {"host": "api.example.com"},
                                 b'{"amount":1000,"currency":"usd"}'),
                         secret, "cust_42", 1_000_000, "n-t")
        mutate(r)
        return r
    tamper_path = _tamper(lambda r: setattr(r, "path", "/v1/refunds"))
    tamper_query = _tamper(lambda r: r.query.__setitem__("expand", "card"))
    tamper_body = _tamper(lambda r: setattr(r, "body", b'{"amount":9999,"currency":"usd"}'))
    tamper_ts = _tamper(lambda r: r.headers.__setitem__("x-timestamp", "1000001"))
    for tampered, what in [(tamper_path, "path"), (tamper_query, "query"),
                           (tamper_body, "body"), (tamper_ts, "timestamp")]:
        assert verify_signature_and_window(tampered, secret, now=1_000_030) is False, \
            f"tampering {what} must break the signature"

    # A forger without the secret cannot produce a matching signature.
    assert verify_signature_and_window(signed, "wrong-secret", now=1_000_030) is False
    print("  valid signature accepts; any tampered path/query/body/timestamp rejects")


def demo_replay_window_alone_is_insufficient() -> None:
    print("Demo 2: timestamp window rejects OLD replays but not in-window ones")
    secret = "shared-signing-secret"
    req = sign_request(Request("GET", "/v1/account", headers={"host": "api.example.com"}),
                       secret, "cust_42", timestamp=1_000_000, nonce="n-42")

    # Out-of-window replay: rejected by the timestamp check alone.
    assert verify_signature_and_window(req, secret, now=1_000_000) is True
    assert verify_signature_and_window(req, secret, now=1_000_600, window=300) is False

    # THE GAP: an in-window replay STILL succeeds with the window check alone.
    assert verify_signature_and_window(req, secret, now=1_000_010) is True
    assert verify_signature_and_window(req, secret, now=1_000_020) is True  # replayed!

    # CLOSE IT: a nonce cache makes each request single-use (exactly-once).
    guard = ReplayGuard()
    assert guard.check(req, secret, now=1_000_010) is True     # first use accepted
    assert guard.check(req, secret, now=1_000_020) is False    # replay blocked
    print("  window stops stale replays only; the nonce cache blocks in-window replay")


def demo_three_machine_identities() -> None:
    print("Demo 3: static key vs mTLS cert vs short-lived workload token")
    clock = FakeClock(1_000_000)

    # A) STATIC SHARED KEY: durable blast radius. One leaked secret authenticates
    #    every caller until a manual rotation lands.
    raw = "sk_live_" + secrets.token_urlsafe(32)
    stored = StaticApiKey(key_hash=hash_key(raw))
    assert hmac.compare_digest(stored.key_hash, hash_key(raw))   # valid caller
    assert not hmac.compare_digest(stored.key_hash, hash_key("sk_live_leaked_guess"))
    stored.active = False                                        # rotation: revoke
    assert stored.active is False                                # only then is the leak closed

    # B) mTLS CERT [SIMULATED]: identity from a CA-signed cert that EXPIRES.
    ca = CertificateAuthority()
    rogue = CertificateAuthority()
    cert = ca.issue("svc://payments", not_after=clock.now() + 3600)
    assert ca.verify(cert, clock.now()) is True                 # trusted + unexpired
    forged = rogue.issue("svc://payments", not_after=clock.now() + 3600)
    assert ca.verify(forged, clock.now()) is False              # not our CA -> reject
    clock.advance(3601)
    assert ca.verify(cert, clock.now()) is False                # EXPIRED -> reject

    # C) WORKLOAD TOKEN [SIMULATED]: nothing on disk; mint -> expire -> auto-renew.
    clock.advance(-3601)                                        # rewind for clarity
    idp = WorkloadIdentityProvider()
    idp.attest("pod-abc", "payments")
    tok = idp.issue_token("pod-abc", now=clock.now(), ttl=300)
    assert idp.validate(tok, clock.now()) == "spiffe://prod.internal/sa/payments"
    clock.advance(301)
    assert idp.validate(tok, clock.now()) is None               # short TTL: expired
    renewed = idp.issue_token("pod-abc", now=clock.now(), ttl=300)  # auto-renew
    assert idp.validate(renewed, clock.now()) is not None       # fresh token works
    print("  static key = durable blast radius; mTLS cert + workload token EXPIRE")


def demo_totp_real_rfc6238() -> None:
    print("Demo 4: real RFC-6238 TOTP — stable code, drift window, replay defense")
    # RFC 6238 secret is ASCII '12345678901234567890'; base32 it for our API.
    secret = base64.b32encode(b"12345678901234567890").decode("ascii")
    # Known-answer: RFC vector at t=59 is 94287082 (8 digits); 6-digit = last 6.
    assert totp(secret, 59, digits=8) == "94287082"
    assert totp(secret, 59, digits=6) == "287082"               # stable, deterministic

    t = 1_700_000_000
    v = TotpValidator(secret)
    # A code from the PREVIOUS step verifies within the +/-1 drift window.
    early = totp(secret, t - 30)
    assert v.verify(early, now=t) is True
    # A code two steps stale is OUTSIDE the window -> rejected.
    assert TotpValidator(secret).verify(totp(secret, t - 90), now=t) is False
    # REPLAY: reusing a code within the SAME step is rejected after first use.
    v2 = TotpValidator(secret)
    code = totp(secret, t)
    assert v2.verify(code, now=t) is True                       # first use ok
    assert v2.verify(code, now=t) is False                      # replay blocked
    print("  known vector stable; +/-1 step accepted; stale + reused codes rejected")


def demo_totp_phishable_webauthn_not() -> None:
    print("Demo 5: TOTP is phishable; origin-bound WebAuthn is not")
    # TOTP is a shared-secret-derived STRING the user types into whatever asked —
    # a real-time proxy relays it. WebAuthn signs the ORIGIN, so a relayed
    # signature made for evil.com is worthless at the bank.
    key = Authenticator()
    pubkey = key._secret                                        # SIMULATED: HMAC is symmetric
    bank_origin = "https://bank.example"
    challenge = secrets.token_bytes(32)

    good = key.sign(bank_origin, challenge)
    assert webauthn_verify(pubkey, bank_origin, challenge, good) is True
    # Phished: the authenticator signs for evil.com; the bank pins its own origin.
    phished = key.sign("https://evil.example", challenge)
    assert webauthn_verify(pubkey, bank_origin, challenge, phished) is False
    print("  wrong-origin signature rejected — the phishing-resistance TOTP lacks")


def main() -> None:
    demo_request_signing_binds_everything()
    print()
    demo_replay_window_alone_is_insufficient()
    print()
    demo_three_machine_identities()
    print()
    demo_totp_real_rfc6238()
    print()
    demo_totp_phishable_webauthn_not()
    print("\nCapstone passed: SigV4-style signing + nonce replay defense, three "
          "machine identities, real RFC-6238 TOTP, and origin-bound WebAuthn.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Sign the REQUEST, not just the caller: HMAC over a canonical
#   method/path/query/sha256(body)/timestamp binds every field. Flip any covered
#   byte and the signature fails; the secret never travels the wire. compare_digest.
# - A timestamp window is NECESSARY but NOT SUFFICIENT against replay: it stops
#   only stale requests. An in-window replay still succeeds until a NONCE CACHE
#   makes each signed request single-use (exactly-once). Show the gap, then close it.
# - Machine identity improves as the credential gets shorter-lived and less stored:
#   a static shared key has durable blast radius (leak = everyone, until manual
#   rotation); an mTLS cert is CA-bound and EXPIRES; a workload token is minted on
#   demand, stored nowhere, and dies in minutes (auto-renewed).
# - TOTP is REAL on the stdlib (RFC 6238: HMAC-SHA1 over floor(time/30) + dynamic
#   truncation). Harden it with a +/-1 drift window (wider = weaker) and single-use
#   per step (replay defense); compare in constant time.
# - TOTP is PHISHABLE — a user types a shared-secret-derived code into whatever
#   site asked, and a proxy relays it. WebAuthn binds the signature to the ORIGIN
#   and the private key never leaves the authenticator, so a relayed signature is
#   useless at the real site. (mTLS + WebAuthn here are SIMULATED with HMAC.)
# - Everything fails CLOSED: bad signature, out-of-window or replayed request,
#   forged/expired cert or token, stale/reused OTP, wrong origin -> denied.
# =============================================================================

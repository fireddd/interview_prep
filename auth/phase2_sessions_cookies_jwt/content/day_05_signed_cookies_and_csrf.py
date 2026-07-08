"""
=============================================================================
Day 05 — Signed (Stateless) Cookies & CSRF
=============================================================================

Probed at: Stripe, Amazon, Uber, Okta/Auth0-style, Cloudflare.

Two ideas that live together:

1) SIGNED COOKIES — put data in the cookie itself but make it TAMPER-EVIDENT
   with an HMAC, so the server can trust a client-held value without a store
   lookup. `value|hmac(value)`. The client can READ it (it's not encrypted)
   but cannot FORGE it without the server's secret key.

2) CSRF — because browsers AUTO-SEND cookies on every request to a site
   (including requests forged by another site), cookie-based auth is uniquely
   vulnerable to Cross-Site Request Forgery. The defenses (synchronizer token,
   double-submit, SameSite) all prove the request came from YOUR page, not an
   attacker's.

-----------------------------------------------------------------------------
FLOW — HMAC-signed cookie (stateless, tamper-evident)
-----------------------------------------------------------------------------

  sign:    payload = "user=alice&role=user"
           mac     = HMAC-SHA256(secret, payload)      (hex)
           cookie  = base64url(payload) + "." + mac

  verify:  split cookie -> (payload_b64, mac)
           expected = HMAC-SHA256(secret, base64url_decode(payload_b64))
           if not hmac.compare_digest(mac, expected): REJECT   <-- tamper
           else trust payload

  Attacker flips role=user -> role=admin. They cannot recompute a valid mac
  without `secret`, so verify's compare_digest fails.   [stops cookie tampering]

  compare_digest is CONSTANT-TIME: it does not early-exit on the first wrong
  byte, so an attacker can't time their guesses byte-by-byte. [stops timing attack]

  NOTE: signing != encryption. The payload is READABLE. Never put secrets in a
  signed-but-unencrypted cookie; sign for integrity, not confidentiality.

-----------------------------------------------------------------------------
CSRF — why cookies enable it
-----------------------------------------------------------------------------

  Victim is logged in to bank.com (session cookie stored in the browser).
  Victim visits evil.com, which contains:

      <form action="https://bank.com/transfer" method="POST">
        <input name="to" value="attacker"><input name="amt" value="10000">
      </form>  <script>form.submit()</script>

  The browser AUTO-ATTACHES bank.com's cookie to that cross-site POST. Without
  a defense, bank.com sees a valid session and executes the transfer. The
  attacker never read the cookie — the browser sent it for them.

  Root cause: AMBIENT AUTHORITY. Cookies authenticate the BROWSER, not the
  PAGE that made the request. CSRF defenses add a secret the attacker's page
  cannot know or read.

-----------------------------------------------------------------------------
CSRF DEFENSES — the secure defaults
-----------------------------------------------------------------------------
  SameSite=Lax/Strict   Browser refuses to send the cookie on cross-site POSTs.
                        First line of defense; ship it. But treat it as
                        defense-in-depth (older clients, GET-based state change,
                        same-site subdomain attacks).           [blunts CSRF]

  Synchronizer token    Server generates a random CSRF token, stores it in the
    (stateful)          SESSION, and embeds it in the form/page. A genuine POST
                        echoes it back; the server compares. evil.com cannot
                        read your page, so it cannot supply the token.
                                                                [stops CSRF]

  Double-submit cookie  Server sets a random CSRF token as a (non-HttpOnly)
    (stateless)         cookie AND the page copies it into a header/field. On
                        POST the server checks header == cookie. evil.com can
                        force the cookie to be sent but CANNOT READ it (same-
                        origin policy) to place it in the header.
                                                                [stops CSRF]

  Key asymmetry both exploit: an attacker's page can make your browser SEND
  cookies, but cannot READ your page or your cookie to echo the secret back.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How do you make a cookie you can trust without a server-side store?"
   -> Sign it: value|HMAC(secret, value); verify with hmac.compare_digest.
      Tamper-evident, not confidential.
Q: "Why hmac.compare_digest and not ==?"
   -> == short-circuits on the first differing byte, leaking timing that lets
      an attacker recover the mac byte-by-byte. compare_digest is constant-time.
Q: "Explain CSRF in one breath."
   -> Browsers auto-send cookies cross-site, so a forged request from another
      origin rides your session. It's ambient authority abuse.
Q: "Synchronizer token vs double-submit?"
   -> Synchronizer stores the token server-side in the session (stateful);
      double-submit compares a header against a cookie (stateless). Both rely
      on the attacker being unable to READ your token.
Q: "Does SameSite fully solve CSRF?"
   -> It's a strong default but treat it as one layer; pair it with a token for
      state-changing endpoints.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


# --- base64url helpers (no padding) -----------------------------------------

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


# --- Signed cookies: real HMAC, tamper-evident ------------------------------

def sign_cookie(payload: str, secret: str) -> str:
    """Return `base64url(payload).hex_hmac` — a tamper-evident signed cookie.

    Integrity only (payload stays readable). Attack prevented: tampering — the
    client cannot forge a valid mac without `secret`.
    """
    key = secret.encode("utf-8")
    mac = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{_b64url_encode(payload.encode('utf-8'))}.{mac}"


def verify_cookie(cookie: str, secret: str) -> str:
    """Verify a signed cookie and return the payload, or raise on tampering.

    Uses hmac.compare_digest (CONSTANT-TIME) so a forger can't recover the mac
    via a timing side-channel.                          [stops timing attack]
    """
    try:
        payload_b64, mac = cookie.split(".", 1)
        payload = _b64url_decode(payload_b64).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("malformed signed cookie") from exc
    key = secret.encode("utf-8")
    expected = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, expected):
        raise ValueError("bad cookie signature (tampered or wrong key)")
    return payload


# --- CSRF tokens: issue & validate ------------------------------------------

def issue_csrf_token() -> str:
    """A fresh, unguessable CSRF token from `secrets` (never `random`)."""
    return secrets.token_urlsafe(32)


def validate_csrf(session_token: str, submitted_token: str) -> bool:
    """Synchronizer / double-submit check: constant-time equality.

    `session_token` is the value the server trusts (stored in the session for
    the synchronizer pattern, or read from the CSRF cookie for double-submit).
    `submitted_token` is what the request echoed back (form field / header).
    An attacker's cross-site page cannot READ either to echo it.  [stops CSRF]
    """
    if not session_token or not submitted_token:
        return False
    return hmac.compare_digest(session_token, submitted_token)


# --- Demos ------------------------------------------------------------------

def demo_sign_verify_roundtrip() -> None:
    secret = "server-signing-key"
    cookie = sign_cookie("user=alice&role=user", secret)
    assert verify_cookie(cookie, secret) == "user=alice&role=user"
    print(f"[ok] signed cookie round-trips: {cookie[:32]}...")


def demo_tamper_is_rejected() -> None:
    secret = "server-signing-key"
    cookie = sign_cookie("user=alice&role=user", secret)
    payload_b64, mac = cookie.split(".", 1)

    # Attacker forges an elevated payload but can't recompute the mac.
    forged_payload = _b64url_encode(b"user=alice&role=admin")
    forged = f"{forged_payload}.{mac}"
    try:
        verify_cookie(forged, secret)
        raise AssertionError("tampered cookie should have been rejected")
    except ValueError:
        pass

    # Flipping a byte of the mac also fails.
    bad_mac = ("f" if not mac.startswith("f") else "e") + mac[1:]
    try:
        verify_cookie(f"{payload_b64}.{bad_mac}", secret)
        raise AssertionError("bad mac should have been rejected")
    except ValueError:
        pass

    # Wrong signing key fails too (integrity is bound to the secret).
    try:
        verify_cookie(cookie, "attacker-guess-key")
        raise AssertionError("wrong key should have been rejected")
    except ValueError:
        pass
    print("[ok] tampered payload / mac / wrong-key all rejected")


def demo_csrf_synchronizer() -> None:
    # Server issues a token and stashes it in the user's session.
    session_csrf = issue_csrf_token()

    # Genuine request from OUR page echoes the same token back.
    assert validate_csrf(session_csrf, submitted_token=session_csrf) is True

    # Cross-site forged request cannot read the token -> guesses/omits it.
    assert validate_csrf(session_csrf, submitted_token="") is False
    assert validate_csrf(session_csrf, submitted_token=issue_csrf_token()) is False
    print("[ok] CSRF token: matching token accepted, forged/absent rejected")


def demo_double_submit() -> None:
    # Double-submit: token lives in a readable cookie AND is copied to a header.
    csrf_cookie = issue_csrf_token()
    header_value = csrf_cookie              # our JS read the cookie, set header

    # Legit: header == cookie.
    assert validate_csrf(csrf_cookie, header_value) is True
    # Attacker can force the cookie to be sent but CANNOT read it to set header.
    assert validate_csrf(csrf_cookie, submitted_token="attacker-cant-read") is False
    print("[ok] double-submit: header must equal the CSRF cookie")


def main() -> None:
    demo_sign_verify_roundtrip()
    demo_tamper_is_rejected()
    demo_csrf_synchronizer()
    demo_double_submit()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Signed cookie = value|HMAC(secret, value): tamper-EVIDENT, not encrypted.
#   The client can read it but cannot forge it without the server's key. Use it
#   to trust client-held state statelessly; never store secrets in one.
# - ALWAYS verify a mac with hmac.compare_digest, never ==. == short-circuits on
#   the first wrong byte and leaks timing that recovers the mac byte-by-byte.
# - CSRF exists because browsers AUTO-SEND cookies cross-site (ambient
#   authority): a forged request from evil.com rides the victim's session.
# - Synchronizer token (stateful, stored in the session) and double-submit
#   cookie (stateless, header == cookie) both defeat CSRF via the same
#   asymmetry: the attacker's page can send your cookie but cannot READ your
#   token to echo it back.
# - SameSite=Lax/Strict is a strong first layer (browser won't send the cookie
#   cross-site) but treat it as defense-in-depth; pair it with a CSRF token on
#   state-changing endpoints.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP CSRF Prevention Cheat Sheet — synchronizer token, double-
#   submit cookie, and SameSite defenses, exactly as built here —
#   https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
# - PortSwigger Web Security Academy — CSRF — attack mechanics and
#   defense bypasses with hands-on labs —
#   https://portswigger.net/web-security/csrf
# - web.dev — SameSite cookies explained — how SameSite=Lax/Strict
#   constrains cross-site cookie sending —
#   https://web.dev/articles/samesite-cookies-explained
# =============================================================================

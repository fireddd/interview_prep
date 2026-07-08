"""
=============================================================================
Day 08 — OAuth 2.0 Fundamentals: Delegation, the Four Roles, and Tokens
=============================================================================

Probed at: Okta/Auth0-style loops, Google, Amazon, Stripe, Uber, Microsoft.

OAuth 2.0 is a DELEGATED AUTHORIZATION framework. The one sentence to memorize:
it lets a user grant a third-party app LIMITED access to their data on another
service WITHOUT handing that app their password.

The canonical story: "Let PrintPix print the photos in my Google Photos." The
old, insecure way was to type your Google password INTO PrintPix. That is a
disaster: PrintPix now has your full credentials, can do anything, forever, and
you cannot revoke it without changing your password everywhere. OAuth replaces
that with a scoped, revocable ACCESS TOKEN that says only "read photos."

-----------------------------------------------------------------------------
THE FOUR ROLES (know these cold — every OAuth question starts here)
-----------------------------------------------------------------------------
  RESOURCE OWNER      The human. Owns the data. (You.)
  CLIENT              The third-party APP that wants access. (PrintPix.)
  AUTHORIZATION       Authenticates the owner and issues tokens.
    SERVER (AS)       (Google's accounts server / login + consent.)
  RESOURCE SERVER     The API holding the data; accepts the access token.
    (RS)              (The Google Photos API.)

Mnemonic: Owner, Client, AS, RS. The AS mints tokens; the RS honors them.

-----------------------------------------------------------------------------
FLOW — the high-level delegation dance (who sends what to whom)
-----------------------------------------------------------------------------

  RESOURCE OWNER (you)        CLIENT (PrintPix)        AUTH SERVER      RESOURCE
                                                        (Google)        SERVER
        |                          |                        |             |
        |  1. "print my photos"    |                        |             |
        |------------------------> |                        |             |
        |                          |  2. redirect owner to  |             |
        |                          |     AS asking scope=   |             |
        |                          |     photos.read        |             |
        |  <--- redirect --------- |----------------------> |             |
        |                                                   |             |
        |  3. LOGIN + CONSENT ("Allow PrintPix to read my   |             |
        |     photos?")  -- password given to GOOGLE only --|             |
        |-------------------------------------------------> |             |
        |                          |  4. authorization GRANT|             |
        |                          |     (a one-time code)  |             |
        |  <--- redirect back with code --------------------|             |
        |------------------------> |                        |             |
        |                          |  5. exchange GRANT +   |             |
        |                          |     client creds for   |             |
        |                          |     an ACCESS TOKEN    |             |
        |                          |----------------------> |             |
        |                          |  6. access_token       |             |
        |                          |  <---------------------|             |
        |                          |  7. GET /photos                      |
        |                          |     Authorization: Bearer <token>    |
        |                          |------------------------------------->|
        |                          |  8. the photos (scope-limited)       |
        |                          |  <-----------------------------------|

The password is typed ONLY into the Auth Server (step 3). The Client never sees
it. The Client ends up with a scoped, revocable token — not credentials.

-----------------------------------------------------------------------------
ACCESS TOKEN  vs  AUTHORIZATION GRANT (a classic mix-up)
-----------------------------------------------------------------------------
  GRANT (e.g. an authorization CODE): a short-lived, single-use "proof of
    consent" the owner hands the client. It is NOT an API credential; you cannot
    call the RS with it. Its only job is to be EXCHANGED at the AS (step 5).
  ACCESS TOKEN: the actual bearer credential the client sends to the RS. Scoped,
    time-limited, and revocable. This is what step 7 uses.
Two steps (code -> token) instead of one so the powerful token travels
server-to-server over TLS, never through the browser URL/redirect.

-----------------------------------------------------------------------------
SCOPES — least privilege, encoded
-----------------------------------------------------------------------------
A scope is a space-delimited permission string (`photos.read`, not
`photos.write account.delete`). The owner sees them on the consent screen and
the RS enforces them on every call. Scopes are how OAuth expresses LEAST
PRIVILEGE: the token can do exactly what was consented to, no more.

-----------------------------------------------------------------------------
CONFIDENTIAL vs PUBLIC clients (drives which grant you use — see Day 9)
-----------------------------------------------------------------------------
  CONFIDENTIAL: can keep a secret (a server-side web app, a backend). It
    authenticates to the AS with a client_secret at step 5.
  PUBLIC: CANNOT keep a secret (a SPA in a browser, a mobile app — anyone can
    crack the binary/JS). It has no usable secret, so it MUST use PKCE (Day 9)
    to protect the code exchange.

-----------------------------------------------------------------------------
BEARER TOKENS — the secure default and the attack it forces you to prevent
-----------------------------------------------------------------------------
An access token is usually a BEARER token: "whoever bears it may use it," like
cash. There is no built-in proof the sender is the rightful holder. Consequence:
  SECURE DEFAULT: bearer tokens MUST travel only over TLS, be short-lived, be
    scoped to least privilege, and never be logged or put in a URL.
  ATTACK PREVENTED: TOKEN THEFT / REPLAY. If a bearer token leaks (logs, a
    Referer header, an open redirect), the thief has full access until it
    expires. Short TTL + TLS + scope limit the blast radius; sender-constrained
    tokens (DPoP / mTLS-bound) remove bearer-ness entirely (advanced).

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What problem does OAuth 2.0 solve?"
A: Delegated authorization: a third-party app gets SCOPED, REVOCABLE access to
   your data without ever seeing your password. It replaces credential sharing
   with a token issued after explicit consent.

Q: "Is OAuth authentication (login)?"
A: No — OAuth 2.0 is AUTHORIZATION (delegation). It answers "can this app touch
   this resource," not "who is this user." Bolting login on top of it is exactly
   what OpenID Connect does (Day 10). Using a raw access token as "proof of
   login" is a known anti-pattern.

Q: "Why exchange a code for a token instead of issuing the token directly?"
A: So the high-value access token is delivered server-to-server over TLS at the
   token endpoint, not exposed in the browser redirect/URL. The code is
   single-use and useless without the client's credentials/PKCE verifier.

Q: "Access token vs authorization grant?"
A: The grant (code) is one-time proof of consent, exchanged at the AS. The
   access token is the bearer credential presented to the resource server.
=============================================================================
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Optional


# --- Value objects ----------------------------------------------------------

@dataclass(frozen=True)
class AccessToken:
    """The bearer credential the client presents to the resource server.

    Scoped (least privilege) and tied to the owner it was issued for. In real
    OAuth this is an opaque string or a JWT; here it is a small record so the
    demo can assert on its scope without a network.
    """
    value: str
    owner: str
    scope: str  # space-delimited permission string, e.g. "photos.read"

    def grants(self, required: str) -> bool:
        """True iff every required scope is present (space-delimited match)."""
        have = set(self.scope.split())
        return set(required.split()).issubset(have)


@dataclass
class Client:
    """A third-party app registered at the authorization server.

    `secret` is None for a PUBLIC client (SPA / mobile) — it cannot keep one.
    A CONFIDENTIAL client has a secret it uses to authenticate the token
    exchange.
    """
    client_id: str
    redirect_uri: str
    secret: Optional[str] = None  # None => public client

    @property
    def is_confidential(self) -> bool:
        return self.secret is not None


# --- Authorization Server (mints grants and tokens) -------------------------

class AuthorizationServer:
    """Authenticates the owner, records consent, and issues tokens.

    This is an IN-PROCESS SIMULATION of the AS. The password check and token
    minting are real logic; the cross-machine browser redirect is modeled as
    direct method calls (see Day 9 for the full redirect simulation).
    """

    def __init__(self) -> None:
        self._clients: dict[str, Client] = {}
        self._passwords: dict[str, str] = {}          # owner -> password
        self._grants: dict[str, tuple[str, str, str]] = {}   # code -> (owner, client_id, scope)

    def register_client(self, client: Client) -> None:
        self._clients[client.client_id] = client

    def register_user(self, owner: str, password: str) -> None:
        self._passwords[owner] = password

    def authorize(self, client_id: str, owner: str, password: str,
                  scope: str, redirect_uri: str) -> str:
        """Step 3-4: owner logs in AT THE AS and consents; AS returns a GRANT.

        The password is verified HERE, at the authorization server — never at
        the client. Returns a single-use authorization code.
        """
        client = self._clients.get(client_id)
        if client is None:
            raise ValueError("unknown client")
        # redirect_uri must match what was registered (open-redirect defense; Day 9).
        if redirect_uri != client.redirect_uri:
            raise ValueError("redirect_uri mismatch")
        if self._passwords.get(owner) != password:
            raise PermissionError("bad owner credentials")
        code = secrets.token_urlsafe(24)              # opaque, unguessable grant
        self._grants[code] = (owner, client_id, scope)
        return code

    def exchange(self, code: str, client_id: str,
                 client_secret: Optional[str]) -> AccessToken:
        """Step 5-6: client swaps the GRANT (+ its creds) for an ACCESS TOKEN.

        The code is single-use: consumed on first exchange. A confidential
        client must present its secret; a public client presents none (and in
        real OAuth would present a PKCE verifier instead — Day 9).
        """
        record = self._grants.pop(code, None)         # single-use: pop, not get
        if record is None:
            raise ValueError("invalid or already-used code")
        owner, grant_client_id, scope = record
        if grant_client_id != client_id:
            raise ValueError("code was not issued to this client")
        client = self._clients[client_id]
        if client.is_confidential and client.secret != client_secret:
            raise PermissionError("bad client secret")
        return AccessToken(secrets.token_urlsafe(32), owner=owner, scope=scope)


# --- Resource Server (honors tokens) ----------------------------------------

class ResourceServer:
    """Holds the owner's data; serves it only for a token with the right scope."""

    def __init__(self) -> None:
        # owner -> resource name -> data
        self._data: dict[str, dict[str, str]] = {}

    def store(self, owner: str, resource: str, data: str) -> None:
        self._data.setdefault(owner, {})[resource] = data

    def read(self, token: AccessToken, resource: str, required_scope: str) -> str:
        """Serve `resource` iff the bearer token carries `required_scope`."""
        if not token.grants(required_scope):
            raise PermissionError(
                f"token scope {token.scope!r} lacks {required_scope!r}")
        return self._data[token.owner][resource]


# --- Importable helper (deterministic, unit-testable) -----------------------

def scope_satisfies(granted: str, required: str) -> bool:
    """Pure scope check: does a granted scope string cover the required one?

    Space-delimited, order-independent, subset semantics. This is the exact
    check a resource server runs on every request to enforce least privilege.
    """
    return set(required.split()).issubset(set(granted.split()))


# --- Demos ------------------------------------------------------------------

def demo_full_delegation_happy_path() -> None:
    """The whole four-role dance end to end, asserting the invariants."""
    as_ = AuthorizationServer()
    rs = ResourceServer()

    owner = "alice"
    as_.register_user(owner, "s3cr3t-password")
    rs.store(owner, "photos", "<binary of 42 photos>")

    printpix = Client("printpix", redirect_uri="https://printpix.example/cb",
                      secret="printpix-confidential-secret")
    as_.register_client(printpix)

    # Steps 3-4: owner authenticates AT THE AS and consents to a narrow scope.
    code = as_.authorize(printpix.client_id, owner, "s3cr3t-password",
                         scope="photos.read",
                         redirect_uri=printpix.redirect_uri)
    # The grant is opaque and is NOT usable against the resource server.
    assert isinstance(code, str) and len(code) > 20

    # Steps 5-6: client exchanges the grant (server-to-server) for a token.
    token = as_.exchange(code, printpix.client_id, printpix.secret)
    assert token.owner == owner and token.scope == "photos.read"

    # Steps 7-8: client calls the resource server with the bearer token.
    photos = rs.read(token, "photos", required_scope="photos.read")
    assert "photos" in photos
    print("[ok] delegation: PrintPix read Alice's photos, never saw her password")


def demo_client_never_sees_password() -> None:
    """The CLIENT object holds no credential of the owner — only a token."""
    as_ = AuthorizationServer()
    as_.register_user("bob", "hunter2")
    client = Client("app", "https://app.example/cb", secret="app-secret")
    as_.register_client(client)

    code = as_.authorize("app", "bob", "hunter2", "profile.read",
                         "https://app.example/cb")
    token = as_.exchange(code, "app", "app-secret")

    # The token carries the owner and scope, but nothing that could log in as bob.
    assert token.owner == "bob"
    assert "hunter2" not in token.value
    print("[ok] client holds a scoped token, not the owner's password")


def demo_grant_is_single_use() -> None:
    """A grant (authorization code) can be exchanged exactly ONCE.

    Prevents CODE REPLAY: a stolen code is useless after first exchange.
    """
    as_ = AuthorizationServer()
    as_.register_user("carol", "pw")
    client = Client("web", "https://web.example/cb", secret="web-secret")
    as_.register_client(client)

    code = as_.authorize("web", "carol", "pw", "orders.read",
                         "https://web.example/cb")
    first = as_.exchange(code, "web", "web-secret")
    assert first.scope == "orders.read"

    replayed = False
    try:
        as_.exchange(code, "web", "web-secret")  # second use must fail
    except ValueError:
        replayed = True
    assert replayed, "authorization code must be single-use"
    print("[ok] authorization code is single-use (code replay blocked)")


def demo_scope_is_least_privilege() -> None:
    """The resource server refuses actions outside the consented scope."""
    as_ = AuthorizationServer()
    rs = ResourceServer()
    as_.register_user("dave", "pw")
    rs.store("dave", "photos", "pixels")
    client = Client("viewer", "https://viewer.example/cb", secret="vs")
    as_.register_client(client)

    code = as_.authorize("viewer", "dave", "pw", "photos.read",
                         "https://viewer.example/cb")
    token = as_.exchange(code, "viewer", "vs")

    # read within scope: fine
    assert rs.read(token, "photos", "photos.read") == "pixels"
    # write is a different scope the owner never granted: refused
    denied = False
    try:
        rs.read(token, "photos", "photos.write")
    except PermissionError:
        denied = True
    assert denied, "token must not exceed its granted scope"
    print("[ok] scope enforced: read-only token cannot write (least privilege)")


def demo_public_vs_confidential_client() -> None:
    """Confidential clients authenticate the exchange; public clients cannot."""
    as_ = AuthorizationServer()
    as_.register_user("erin", "pw")

    confidential = Client("backend", "https://b.example/cb", secret="top-secret")
    public = Client("spa", "https://spa.example/cb", secret=None)
    as_.register_client(confidential)
    as_.register_client(public)
    assert confidential.is_confidential and not public.is_confidential

    # Confidential: wrong secret is rejected at the token endpoint.
    code = as_.authorize("backend", "erin", "pw", "x.read", "https://b.example/cb")
    bad_secret = False
    try:
        as_.exchange(code, "backend", "WRONG")
    except PermissionError:
        bad_secret = True
    assert bad_secret, "confidential client must prove its secret"

    # Public: no secret to present (in real OAuth it presents a PKCE verifier).
    code2 = as_.authorize("spa", "erin", "pw", "x.read", "https://spa.example/cb")
    token = as_.exchange(code2, "spa", client_secret=None)
    assert token.owner == "erin"
    print("[ok] confidential vs public client secret handling")


def demo_scope_helper() -> None:
    """The pure scope check used by the resource server."""
    assert scope_satisfies("photos.read profile.read", "photos.read") is True
    assert scope_satisfies("photos.read", "photos.read profile.read") is False
    assert scope_satisfies("a b c", "c a") is True   # order-independent subset
    print("[ok] scope_satisfies subset semantics")


def main() -> None:
    demo_full_delegation_happy_path()
    demo_client_never_sees_password()
    demo_grant_is_single_use()
    demo_scope_is_least_privilege()
    demo_public_vs_confidential_client()
    demo_scope_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - OAuth 2.0 is DELEGATED AUTHORIZATION: a third-party app gets scoped,
#   revocable access to your data WITHOUT ever receiving your password. Memorize
#   the four roles: Resource Owner, Client, Authorization Server, Resource Server.
# - The password is entered ONLY at the authorization server. The client walks
#   away with an ACCESS TOKEN (bearer credential for the RS), not credentials.
# - Grant (code) != access token. The code is single-use proof of consent,
#   exchanged server-to-server; the access token is the scoped bearer credential
#   the resource server honors. Two steps keep the token out of the browser URL.
# - Scopes encode LEAST PRIVILEGE: the RS enforces them on every call. A
#   read-only token cannot write.
# - CONFIDENTIAL clients (backends) keep a client_secret; PUBLIC clients (SPA,
#   mobile) cannot, so they must use PKCE (Day 9) to protect the code exchange.
# - Bearer tokens are "whoever holds it, uses it" — mandate TLS, short TTL, tight
#   scope, and never log them, to bound TOKEN THEFT / REPLAY.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 6749 (OAuth 2.0 Authorization Framework) — the four roles, grant
#   vs access token, and the code-exchange rationale —
#   https://www.rfc-editor.org/rfc/rfc6749
# - RFC 6750 (OAuth 2.0 Bearer Token Usage) — how bearer tokens are sent
#   and the theft/replay threats that force TLS + short TTL —
#   https://www.rfc-editor.org/rfc/rfc6750
# - OAuth 2.0 Simplified (Aaron Parecki) — Roles & definitions — a
#   plain-English tour of owner / client / AS / RS —
#   https://www.oauth.com/oauth2-servers/definitions/
# =============================================================================

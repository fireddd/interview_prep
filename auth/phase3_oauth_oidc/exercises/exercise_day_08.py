"""
Exercise — Day 08: OAuth 2.0 Fundamentals (the four roles & delegation)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the resource-server side of OAuth: a scoped bearer-token check. The
resource server holds a user's data and must serve a request ONLY when the
presented access token (a) belongs to the right owner and (b) carries every
scope the operation requires. This is the least-privilege gate every OAuth API
runs on every request.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Name the four OAuth 2.0 roles and, in one phrase each, what they do.
Q2. What does the CLIENT end up with, and — crucially — what does it NEVER get?
Q3. Access token vs authorization grant (code): what is each for, and why are
    there two steps instead of one?
Q4. WHY IS IT INSECURE to let a third-party app collect your actual password and
    call the API "on your behalf" (the pattern OAuth replaces)? Name what you
    lose that scoped tokens give you.
Q5. What is a "bearer" token and what single operational rule most limits the
    damage if one leaks?

--- ANSWERS ---
A1. Resource Owner (the user who owns the data), Client (the third-party app
    wanting access), Authorization Server (authenticates the owner, issues
    tokens), Resource Server (the API that holds data and honors tokens).
A2. The client ends up with a SCOPED, REVOCABLE access token for the resource
    server. It NEVER gets the owner's password/credentials — the password is
    entered only at the authorization server.
A3. The grant (authorization code) is single-use proof of consent, exchanged at
    the AS's token endpoint. The access token is the bearer credential sent to
    the resource server. Two steps keep the high-value token off the browser
    redirect/URL — it's delivered server-to-server over TLS.
A4. You give the app FULL, permanent access with your identity: it can do
    anything you can, forever, and you can't revoke it without changing your
    password everywhere; it breaks MFA/SSO and there's no per-scope limit or
    audit. Scoped tokens give least privilege, revocability, expiry, and consent.
A5. A bearer token is "whoever holds it may use it" — no proof of holder. The
    rule that most limits leak damage: keep it SHORT-LIVED (short TTL), on top of
    TLS-only transport and least-privilege scope.

=============================================================================
YOUR TASK — implement `authorize_request` (fill in the stub)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AccessToken:
    value: str
    owner: str
    scope: str   # space-delimited, e.g. "photos.read profile.read"


def authorize_request(token: AccessToken, *, owner: str,
                      required_scope: str) -> bool:
    """Return True iff `token` may perform an op on `owner`'s data needing
    `required_scope`.

    Rules:
      * the token must belong to `owner` (no cross-account access), and
      * every space-delimited scope in `required_scope` must be present in the
        token's scope (subset check, order-independent).
    Return False otherwise — do NOT raise.
    """
    # TODO(you): implement the owner match + scope subset check.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_authorize_request(token: AccessToken, *, owner: str,
                           required_scope: str) -> bool:
    if token.owner != owner:
        return False
    granted = set(token.scope.split())
    return set(required_scope.split()).issubset(granted)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    tok = AccessToken("abc", owner="alice", scope="photos.read profile.read")

    # in-scope, right owner -> allowed
    assert _ref_authorize_request(tok, owner="alice", required_scope="photos.read")
    # subset & order-independent
    assert _ref_authorize_request(tok, owner="alice",
                                  required_scope="profile.read photos.read")
    # missing scope -> denied (least privilege)
    assert not _ref_authorize_request(tok, owner="alice",
                                      required_scope="photos.write")
    # wrong owner -> denied even if scope matches (no cross-account access)
    assert not _ref_authorize_request(tok, owner="bob",
                                      required_scope="photos.read")
    # empty required scope is trivially satisfied for the right owner
    assert _ref_authorize_request(tok, owner="alice", required_scope="")

    # If the learner implemented authorize_request, it must match the reference.
    try:
        out = authorize_request(tok, owner="alice", required_scope="photos.read")
        assert out is True
        assert authorize_request(tok, owner="bob", required_scope="photos.read") is False
        print("[ok] your authorize_request matches the reference")
    except NotImplementedError:
        print("[skip] authorize_request stub not implemented yet")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

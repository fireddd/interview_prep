"""
=============================================================================
Day 17 — Auth Vulnerabilities & Monitoring (OWASP failures + defenses)
=============================================================================

Probed at: Stripe, Uber, Amazon, Cloudflare, Okta, Auth0, DE Shaw, and every
security-minded backend loop that asks "here's an endpoint — what's wrong with
it?" or "what would you monitor to catch an account takeover?"

This is the failure catalog and its DEFENSES. Each vulnerability is named with
the attack it enables, then FIXED. The headline is IDOR / BOLA — Broken Object-
Level Authorization, the #1 API security risk — simulated as an insecure handler
that returns another user's object, then a fixed handler that enforces OWNERSHIP.
Everything runs for real on the stdlib; this is DEFENSIVE material (how to close
the hole), not attack tooling.

-----------------------------------------------------------------------------
THE CATALOG (name the attack, then defend it)
-----------------------------------------------------------------------------
  BROKEN AUTHENTICATION   weak/guessable or non-rotated sessions; no lockout.
                          Defense: strong hashing (Day 2), rotate session id on
                          login (Day 5), rate-limit + lockout, MFA.
  IDOR / BOLA             endpoint checks you're LOGGED IN but not that you OWN
   (OWASP API #1)         the object. GET /accounts/{id} returns anyone's data.
                          Defense: object-level authZ — verify the caller OWNS
                          (or is granted) THIS object, every time.
  JWT PITFALLS            alg=none, missing exp, key confusion (RS256->HS256).
                          Defense: pin the algorithm, require exp, never trust
                          the token's own 'alg' to pick the key. (Recap of Day 6.)
  SESSION FIXATION /      attacker sets/steals a session id; victim's login keeps
   HIJACK                 the attacker-known id. Defense: rotate id on privilege
                          change, HttpOnly+Secure+SameSite cookies, bind to
                          device/context, short idle timeout.
  PRIVILEGE ESCALATION    horizontal (act as another user) or vertical (become
                          admin) via a missing/forgotten check or mass-assignment
                          of a `role` field. Defense: deny by default, never
                          trust client-supplied role/owner fields.

-----------------------------------------------------------------------------
IDOR / BOLA — the #1 API vulnerability, in one picture
-----------------------------------------------------------------------------
    INSECURE handler                         SECURE handler
    ────────────────                         ─────────────
    GET /accounts/42                         GET /accounts/42
    caller = authN(token)  # logged in ✔     caller = authN(token)          ✔
    return db.get(42)      # <-- BUG         acct = db.get(42)
                                             if acct.owner != caller: 403   ✔
    Attacker logged in as user 7 asks        return acct
    for /accounts/42 and gets user 42's
    data — authenticated, NOT authorized.    Ownership is CHECKED per object.

  The bug is subtle because the code "works" and passes login. Authentication is
  present; OBJECT-LEVEL AUTHORIZATION is missing. The id is a "direct object
  reference"; without an ownership check it's "insecure."

-----------------------------------------------------------------------------
WHAT TO MONITOR / ALERT ON (detect what you can't fully prevent)
-----------------------------------------------------------------------------
  FAILED-LOGIN SPIKE       many failures for one account or from one IP ->
                           credential stuffing / brute force. Alert + lockout.
  IMPOSSIBLE TRAVEL        logins from two geos too far apart for the time gap
                           (e.g. NYC then Tokyo 5 min later) -> stolen credential.
  AUTHZ-DENIAL PATTERN     one principal hitting many 403s across object ids ->
                           someone probing for IDOR. This is the tell that maps
                           straight back to the vuln above.
  TOKEN ANOMALY            a token used from a new IP/UA, or after logout, or a
                           spike of signature failures -> token theft/forgery.
  NEW-DEVICE / NEW-GEO     first login from an unseen device -> step-up MFA.

  You PREVENT with correct authZ; you DETECT with monitoring. Both are required —
  the authz-denial pattern is exactly how you catch an IDOR probe in progress.

-----------------------------------------------------------------------------
SECURE DEFAULT (the rule this file teaches)
-----------------------------------------------------------------------------
OBJECT-LEVEL AUTHORIZATION ON EVERY OBJECT ACCESS. "Authenticated" is NOT
"authorized for this object." Load the object, then verify the caller owns or is
granted it — deny by default. Never trust a client-supplied owner/role field.

  Attack prevented: IDOR / BOLA (and horizontal privilege escalation). Enforcing
  ownership per object stops user 7 from reading user 42's data by changing an id.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What is IDOR / BOLA and how do you prevent it?"
A: Broken Object-Level Authorization: the endpoint verifies you're logged in but
   not that you OWN the object, so changing the id in the URL returns someone
   else's data. Prevent it by loading the object and checking ownership/grant on
   EVERY access — deny by default. Don't rely on unguessable ids (that's security
   by obscurity).

Q: "Authentication passes but the endpoint is still insecure — how?"
A: Missing authorization. authN != authZ. The classic case is IDOR: logged-in
   but not permitted for THIS object.

Q: "What would you monitor to detect account takeover?"
A: Failed-login spikes (stuffing/brute force), impossible travel, new-device/geo
   logins (step-up MFA), token anomalies (post-logout/new-IP use, signature-fail
   spikes), and authz-denial patterns (one user hitting many 403s = IDOR probing).

Q: "Why isn't an unguessable UUID id enough to stop IDOR?"
A: It's security by obscurity — ids leak (logs, referrers, shared links,
   enumeration). The real fix is an ownership check on every object access.
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple


# ============================================================================
# A tiny data store and the IDOR / BOLA demonstration
# ============================================================================

@dataclass(frozen=True)
class Account:
    """A resource with an OWNER. The owner is what object-level authZ checks."""
    id: int
    owner: str
    balance: int


class AccountStore:
    """In-memory object store, stand-in for a DB table `accounts`."""

    def __init__(self) -> None:
        self._rows: Dict[int, Account] = {}

    def add(self, account: Account) -> None:
        self._rows[account.id] = account

    def get(self, account_id: int) -> Optional[Account]:
        return self._rows.get(account_id)


class NotAuthorized(Exception):
    """Raised by the SECURE handler on an ownership violation (a 403)."""


def get_account_insecure(store: AccountStore, caller: str, account_id: int) -> Account:
    """INSECURE — DO NOT DO THIS.  Vulnerable to IDOR / BOLA.

    It assumes the caller is already authenticated (logged in) and returns the
    requested object WITHOUT checking that the caller OWNS it. Any logged-in user
    can read any account by changing `account_id`. `caller` is accepted and then
    IGNORED — that ignored parameter is the whole bug.
    """
    account = store.get(account_id)
    if account is None:
        raise KeyError(account_id)
    # BUG: no ownership check. authN happened; object-level authZ did NOT.
    return account


def get_account_secure(store: AccountStore, caller: str, account_id: int) -> Account:
    """SECURE — enforces OBJECT-LEVEL AUTHORIZATION (ownership).

    Load the object, THEN verify the caller owns it. Deny by default: a mismatch
    raises NotAuthorized (403). This is the fix that closes IDOR / BOLA. Note we
    return the same 403-style error whether or not the object exists for other
    users, so we don't leak which ids are real (avoids enumeration).
    """
    account = store.get(account_id)
    if account is None or account.owner != caller:
        # Same response for "not yours" and "doesn't exist": no existence leak.
        raise NotAuthorized(f"{caller!r} may not access account {account_id}")
    return account


# ============================================================================
# Session handling: fixation defense (rotate the id on login)
# ============================================================================

class SessionManager:
    """Illustrates the SESSION FIXATION defense: rotate the id on login.

    An attacker who plants a known pre-login session id must NOT retain it after
    the victim authenticates. login() issues a FRESH id and invalidates the old
    one, so the attacker's known id is now worthless.
    """

    def __init__(self) -> None:
        self._sessions: Dict[str, Optional[str]] = {}  # sid -> user (None = anon)
        self._counter = 0

    def _new_sid(self) -> str:
        # Deterministic for tests; in production use secrets.token_urlsafe.
        self._counter += 1
        return f"sid-{self._counter}"

    def anonymous_session(self) -> str:
        sid = self._new_sid()
        self._sessions[sid] = None
        return sid

    def login(self, old_sid: str, user: str) -> str:
        """Authenticate: ROTATE the session id, drop the pre-login one."""
        self._sessions.pop(old_sid, None)   # invalidate the attacker-known id
        new_sid = self._new_sid()
        self._sessions[new_sid] = user
        return new_sid

    def user_of(self, sid: str) -> Optional[str]:
        return self._sessions.get(sid)

    def is_valid(self, sid: str) -> bool:
        return sid in self._sessions


# ============================================================================
# Monitoring: detect what you can't fully prevent
# ============================================================================

class SecurityMonitor:
    """Deterministic detectors for the alerts you'd wire to your SIEM.

    Each method is a pure function of the events it's given — no wall clock, no
    randomness — so alerting logic is unit-testable. These are DETECTION rules;
    they complement (never replace) correct authorization.
    """

    def __init__(self, fail_threshold: int = 5) -> None:
        self._fail_threshold = fail_threshold
        self._login_fails: Dict[str, int] = defaultdict(int)
        self._authz_denials: Dict[str, int] = defaultdict(int)

    # -- failed-login spike (credential stuffing / brute force) --------------
    def record_login(self, account: str, success: bool) -> bool:
        """Feed a login result; return True if this account should ALERT/lock."""
        if success:
            self._login_fails[account] = 0
            return False
        self._login_fails[account] += 1
        return self._login_fails[account] >= self._fail_threshold

    # -- authz-denial pattern (someone probing for IDOR) ---------------------
    def record_authz_denial(self, principal: str) -> bool:
        """Rising 403s from one principal across objects => IDOR-probe alert."""
        self._authz_denials[principal] += 1
        return self._authz_denials[principal] >= self._fail_threshold

    # -- impossible travel (stolen credential used from two far geos) --------
    @staticmethod
    def impossible_travel(km_apart: float, minutes_between: float,
                          max_kmh: float = 1000.0) -> bool:
        """True if getting between two logins would exceed a plausible speed.

        1000 km/h ~ a fast flight; anything requiring more is 'impossible' and
        signals the same credential is being used from two places (theft).
        """
        if minutes_between <= 0:
            return km_apart > 0  # two places at once => impossible
        required_kmh = km_apart / (minutes_between / 60.0)
        return required_kmh > max_kmh


# ============================================================================
# DEMOS
# ============================================================================

def _seed_store() -> AccountStore:
    store = AccountStore()
    store.add(Account(id=7, owner="alice", balance=100))
    store.add(Account(id=42, owner="bob", balance=999_999))
    return store


def demo_idor_insecure_then_fixed() -> None:
    """Show the IDOR bug, then prove the ownership fix denies cross-user access.

    Attack prevented: IDOR / BOLA. alice (owns account 7) tampers the id to 42
    (bob's account). The insecure handler LEAKS it; the secure handler DENIES.
    """
    store = _seed_store()

    # INSECURE: alice reads BOB's account by changing the id -> data leak.
    leaked = get_account_insecure(store, caller="alice", account_id=42)
    assert leaked.owner == "bob" and leaked.balance == 999_999   # the vulnerability

    # SECURE: same request is now denied — object-level authZ enforces ownership.
    try:
        get_account_secure(store, caller="alice", account_id=42)
        assert False, "secure handler must deny cross-user access"
    except NotAuthorized:
        pass

    # SECURE still lets the rightful owner through.
    mine = get_account_secure(store, caller="alice", account_id=7)
    assert mine.owner == "alice"
    # And bob can read his own but not alice's.
    assert get_account_secure(store, caller="bob", account_id=42).owner == "bob"
    try:
        get_account_secure(store, caller="bob", account_id=7)
        assert False, "bob must not read alice's account"
    except NotAuthorized:
        pass
    print("[ok] IDOR: insecure handler leaks; ownership fix denies cross-user access")


def demo_session_fixation_defense() -> None:
    """Rotating the session id on login neutralizes a fixed/known id."""
    mgr = SessionManager()
    # Attacker obtains/plants an anonymous session id and hands it to the victim.
    planted = mgr.anonymous_session()
    assert mgr.user_of(planted) is None

    # Victim logs in. The id ROTATES; the planted id is invalidated.
    active = mgr.login(planted, user="victim")
    assert active != planted
    assert mgr.is_valid(planted) is False            # attacker's id now useless
    assert mgr.user_of(active) == "victim"
    print("[ok] session fixation: id rotated on login, old id invalidated")


def demo_monitoring_alerts() -> None:
    """The detectors fire on brute force, IDOR probing, and impossible travel."""
    mon = SecurityMonitor(fail_threshold=5)

    # Failed-login spike: 4 fails quiet, the 5th trips the alert; success resets.
    alerts = [mon.record_login("alice", success=False) for _ in range(4)]
    assert not any(alerts)
    assert mon.record_login("alice", success=False) is True     # 5th failure alerts
    assert mon.record_login("alice", success=True) is False     # reset on success

    # Authz-denial pattern: one principal racking up 403s => IDOR probe.
    probe = [mon.record_authz_denial("mallory") for _ in range(5)]
    assert probe[-1] is True and probe[0] is False

    # Impossible travel: NYC->Tokyo (~10800 km) in 5 minutes is impossible;
    # a 14-hour gap (a real flight) is plausible and does not alert.
    assert SecurityMonitor.impossible_travel(km_apart=10_800, minutes_between=5) is True
    assert SecurityMonitor.impossible_travel(km_apart=10_800, minutes_between=840) is False
    print("[ok] monitoring: login-spike, authz-denial (IDOR probe), impossible travel")


def main() -> None:
    demo_idor_insecure_then_fixed()
    demo_session_fixation_defense()
    demo_monitoring_alerts()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - IDOR / BOLA is the #1 API vuln: the endpoint checks you're LOGGED IN but not
#   that you OWN the object, so changing an id returns someone else's data. Fix:
#   object-level authorization — load the object, verify ownership/grant, EVERY
#   access, deny by default. authN != authZ.
# - An unguessable UUID id is NOT a fix (security by obscurity — ids leak via
#   logs, referrers, shared links). Enforce ownership, don't rely on secrecy.
# - Rotate the session id on login (and on any privilege change) to kill SESSION
#   FIXATION; pair with HttpOnly+Secure+SameSite cookies and short idle timeouts.
# - JWT pitfalls to pin: reject alg=none, require exp, never let the token pick
#   its own verification key (RS256->HS256 key confusion). (Recap of Day 6.)
# - You PREVENT with correct authZ and DETECT with monitoring: failed-login
#   spikes, impossible travel, new-device/geo (step-up MFA), token anomalies, and
#   the authz-denial pattern — one principal hitting many 403s IS an IDOR probe.
# - Never trust client-supplied owner/role fields (mass-assignment => privilege
#   escalation). Deny by default is the thread through every defense here.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP API Security Top 10 — API1:2023 Broken Object Level Authorization
#   (BOLA/IDOR): the #1 API risk, its exploit shape, and the ownership fix —
#   https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/
# - PortSwigger Web Security Academy — "Insecure direct object references
#   (IDOR)": worked examples of the exact bug get_account_insecure models —
#   https://portswigger.net/web-security/access-control/idor
# - OWASP Session Management Cheat Sheet — session-id rotation on login, cookie
#   flags, and idle timeout; the session-fixation defense here —
#   https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
# =============================================================================

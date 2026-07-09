"""
=============================================================================
CAPSTONE — Authorization Gateway (RBAC/ABAC/ReBAC, zero-trust, IDOR, monitor)
=============================================================================

Probed at: Google (Zanzibar), Amazon, Stripe, Uber, Cloudflare, Okta, Auth0.

This capstone welds Phase 5 into ONE authorization story you could defend in an
interview. It models a SINGLE resource domain — documents inside folders,
owned by users who belong to teams — and then answers "may this caller do this
action on this object?" four different ways, each proving a distinct lesson,
all backed by real asserts (no print narrative).

What is REAL vs SIMULATED:
  - REAL crypto: HS256 (HMAC-SHA256) identity tokens minted at the edge and
    re-verified at every hop (Day 16); hmac.compare_digest everywhere.
  - REAL policy engines: RBAC, ABAC, and a recursive Zanzibar-style ReBAC
    checker (Day 15) run for real on the stdlib — no external policy server.
  - The clock is INJECTED so token expiry and business-hours ABAC rules are
    deterministic — no wall clock, no sleeps.
  - The "mesh" hops (gateway -> service -> service) are an in-process
    simulation; the identity tokens crossing them are really signed/verified.

Days it draws from:
  - Day 15 (authorization models): ONE request answered by RBAC (role
    explosion), ABAC (context: hours + network), and ReBAC (relationships +
    folder/group inheritance) — including a case ReBAC handles that RBAC can't.
  - Day 16 (microservice authZ & zero-trust): authenticate once at the edge,
    RE-AUTHORIZE every hop with a NARROWED, signed identity. Never trust the
    network: bare headers, un-narrowed tokens, and forgeries are rejected.
  - Day 17 (auth vulns & monitoring): the IDOR/BOLA headline (insecure vs
    ownership-checked handler) and a detector for account-takeover patterns.

-----------------------------------------------------------------------------
THE SHARED RESOURCE MODEL (one domain, four lenses)
-----------------------------------------------------------------------------
    org:acme
      team:eng ── member ──> user:bob
      folder:eng ── owner ──> user:alice          (alice owns the root folder)
      folder:eng ── editor ──> team:eng#member    (the eng team edits the folder)
      folder:specs ── parent ──> folder:eng       (specs is INSIDE eng)
      doc:spec1 ── parent ──> folder:specs        (the doc is INSIDE specs)

    Question asked of every engine:  may <user> VIEW doc:spec1 ?
      RBAC : depends only on the user's ROLE (coarse; folder-blind).
      ABAC : the same role decision, gated by CONTEXT (work hours + network).
      ReBAC: a graph walk — bob edits via team->folder->subfolder->doc; alice
             views via owning the PARENT folder. RBAC structurally can't express
             "owner of the parent folder implies access to the child doc."
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple


# --- Injectable clock (deterministic exp / business-hours; no wall clock) ----

class FakeClock:
    """Test clock: time advances only when you call advance()."""

    def __init__(self, start: int = 0) -> None:
        self._t = start

    def now(self) -> int:
        return self._t

    def advance(self, seconds: int) -> None:
        self._t += seconds


# =============================================================================
# SECTION 1 — Three authorization engines over ONE resource model (Day 15)
# =============================================================================

# --- RBAC: users -> roles -> permissions (coarse, folder-blind) --------------

@dataclass(frozen=True)
class Permission:
    action: str
    resource_type: str


class RbacPolicy:
    """Users hold roles; roles carry (action, resource_type) permissions, with
    optional inheritance. Deny by default. The weakness this file exposes: RBAC
    is TYPE-level — 'viewer may view document' applies to EVERY document. To
    scope a role to one folder you must mint a role per folder (role explosion),
    and RBAC still can't express 'owner of the parent folder can view the doc'."""

    def __init__(self) -> None:
        self._user_roles: Dict[str, Set[str]] = {}
        self._role_perms: Dict[str, Set[Permission]] = {}
        self._role_parents: Dict[str, Set[str]] = {}

    def add_role(self, role: str, inherits: Set[str] = frozenset()) -> None:
        self._role_perms.setdefault(role, set())
        self._role_parents[role] = set(inherits)

    def grant(self, role: str, action: str, resource_type: str) -> None:
        self._role_perms.setdefault(role, set()).add(Permission(action, resource_type))

    def assign(self, user: str, role: str) -> None:
        self._user_roles.setdefault(user, set()).add(role)

    def _effective_roles(self, user: str) -> Set[str]:
        seen: Set[str] = set()
        stack = list(self._user_roles.get(user, set()))
        while stack:
            role = stack.pop()
            if role in seen:
                continue
            seen.add(role)
            stack.extend(self._role_parents.get(role, set()))
        return seen

    def can(self, user: str, action: str, resource_type: str) -> bool:
        for role in self._effective_roles(user):
            if Permission(action, resource_type) in self._role_perms.get(role, set()):
                return True
        return False                      # DENY BY DEFAULT


# --- ABAC: a deny-by-default policy over attributes + environment ------------

@dataclass(frozen=True)
class AbacRequest:
    subject: Dict[str, object]
    action: str
    resource: Dict[str, object]
    environment: Dict[str, object]       # e.g. {"hour": 10, "on_network": True}


class AbacPolicy:
    """Allow iff SOME rule's predicate is True; deny by default. Rules read the
    ENVIRONMENT, so context RBAC can't see (time of day, on/off corporate
    network) gates access — without minting a new role per context."""

    def __init__(self) -> None:
        self._rules: List[Tuple[str, Callable[[AbacRequest], bool]]] = []

    def add_rule(self, name: str, predicate: Callable[[AbacRequest], bool]) -> None:
        self._rules.append((name, predicate))

    def can(self, req: AbacRequest) -> bool:
        return any(pred(req) for _, pred in self._rules)


# --- ReBAC: a recursive Zanzibar-style checker (relations + inheritance) ------

@dataclass(frozen=True)
class Tuple3:
    """A Zanzibar relation tuple: object # relation @ subject. `subject` is a
    concrete 'user:alice' or a userset like 'team:eng#member'."""
    object: str
    relation: str
    subject: str


class ZanzibarChecker:
    """A minimal Google-Zanzibar-style ReBAC evaluator with FOLDER INHERITANCE.

    check() walks the tuple graph from the object, expanding:
      - computed relations   (viewer <- editor <- owner)
      - group usersets        (team:eng#member -> members of team:eng)
      - PARENT inheritance    (a relation on a folder flows to its children)
    until it reaches the subject or exhausts the graph. Deny by default. A
    visited-set makes cycles terminate. This is exactly the shape RBAC cannot
    express: permission that flows through relationships and nesting."""

    def __init__(self) -> None:
        self._tuples: Set[Tuple3] = set()
        self._rewrite: Dict[str, Set[str]] = {}

    def write(self, object: str, relation: str, subject: str) -> None:
        self._tuples.add(Tuple3(object, relation, subject))

    def define(self, relation: str, includes: Set[str]) -> None:
        self._rewrite[relation] = set(includes) | {relation}

    def _expand(self, relation: str) -> Set[str]:
        seen: Set[str] = set()
        stack = [relation]
        while stack:
            r = stack.pop()
            if r in seen:
                continue
            seen.add(r)
            stack.extend(self._rewrite.get(r, {r}) - seen)
        return seen

    def check(self, subject: str, relation: str, object: str,
              _visited: Optional[Set[Tuple[str, str]]] = None) -> bool:
        if _visited is None:
            _visited = set()
        if (object, relation) in _visited:
            return False
        _visited.add((object, relation))
        # 1) Direct or group-granted, across all relations that imply `relation`.
        for rel in self._expand(relation):
            for t in self._tuples:
                if t.object != object or t.relation != rel:
                    continue
                if t.subject == subject:
                    return True
                if "#" in t.subject:      # userset: recurse into the group
                    g_obj, g_rel = t.subject.split("#", 1)
                    if self.check(subject, g_rel, g_obj, _visited):
                        return True
        # 2) INHERITANCE: the same relation on the PARENT flows to this object.
        for t in self._tuples:
            if t.object == object and t.relation == "parent":
                if self.check(subject, relation, t.subject, _visited):
                    return True
        return False                      # DENY BY DEFAULT


# =============================================================================
# SECTION 2 — Zero-trust: authenticate once, re-authorize (narrowed) each hop
# =============================================================================

def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class AuthError(Exception):
    """Any identity failure at a hop (missing, forged, expired, wrong aud/scope)."""


def mint_token(claims: Dict[str, object], secret: str) -> str:
    """Sign a compact HS256 JWS — the gateway's signed internal identity token."""
    header = {"alg": "HS256", "typ": "JWT"}
    signing_input = f"{_b64url(json.dumps(header).encode())}." \
                    f"{_b64url(json.dumps(claims).encode())}"
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


def verify_token(token: str, secret: str, now: int, *, audience: str,
                 required_scope: str) -> Dict[str, object]:
    """Verify signature + exp + audience + scope, or RAISE AuthError.

    The VERIFIER pins alg=HS256 (kills alg=none), compares the MAC in constant
    time, enforces exp against the injected clock, and requires the token's
    audience/scope to cover THIS hop — an un-narrowed token is rejected here."""
    if not isinstance(token, str) or token.count(".") != 2:
        raise AuthError("no verifiable identity (missing/garbage token)")
    h_b64, p_b64, sig_b64 = token.split(".")
    try:
        header = json.loads(_b64url_decode(h_b64))
        claims = json.loads(_b64url_decode(p_b64))
    except (ValueError, json.JSONDecodeError) as exc:
        raise AuthError("malformed token") from exc
    if header.get("alg") != "HS256":
        raise AuthError("unexpected alg (alg=none/confusion rejected)")
    expected = hmac.new(secret.encode(), f"{h_b64}.{p_b64}".encode(),
                        hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
        raise AuthError("bad signature — token tampered or wrong key")
    if now >= int(claims.get("exp", 0)):
        raise AuthError("token expired")
    if audience != claims.get("aud"):
        raise AuthError(f"audience mismatch: token aud={claims.get('aud')!r}")
    if required_scope not in set(claims.get("scopes", [])):
        raise AuthError(f"scope {required_scope!r} not in {claims.get('scopes')!r}")
    return claims


class ZeroTrustGateway:
    """The edge: AUTHENTICATE ONCE, then hand out NARROWED tokens per hop.

    authenticate() turns an external credential into a broad signed identity
    token addressed to the gateway. narrow() performs an on-behalf-of exchange:
    a fresh token scoped/audience-bound to exactly the NEXT service and the
    minimum scope — so a token stolen at one hop can't be replayed at another."""

    def __init__(self, secret: str, clock: FakeClock) -> None:
        self._secret = secret
        self._clock = clock

    def authenticate(self, cred: Dict[str, object], ttl: int = 300) -> str:
        return mint_token({
            "sub": cred["user_id"], "aud": "gateway",
            "scopes": list(cred.get("scopes", [])),
            "exp": self._clock.now() + ttl,
        }, self._secret)

    def narrow(self, parent_token: str, audience: str, scope: str,
               ttl: int = 60) -> str:
        """On-behalf-of exchange: verify the parent, then mint a token that only
        works at `audience` with `scope` (least privilege, shorter TTL)."""
        claims = verify_token(parent_token, self._secret, self._clock.now(),
                              audience="gateway", required_scope=scope)
        return mint_token({
            "sub": claims["sub"], "aud": audience, "scopes": [scope],
            "exp": self._clock.now() + ttl,
        }, self._secret)


class ZeroTrustService:
    """A downstream service that trusts NOTHING from the network. It re-verifies
    the signed identity (aud + scope for ITSELF) on every call; a bare header or
    an un-narrowed token is rejected. 'Never trust the network.'"""

    def __init__(self, name: str, secret: str, clock: FakeClock) -> None:
        self.name = name
        self._secret = secret
        self._clock = clock

    def handle(self, token: str, scope: str) -> str:
        claims = verify_token(token, self._secret, self._clock.now(),
                              audience=self.name, required_scope=scope)
        return str(claims["sub"])         # authorized -> return the acting user


# =============================================================================
# SECTION 3 — The IDOR / BOLA headline (Day 17): insecure vs ownership-checked
# =============================================================================

@dataclass(frozen=True)
class Document:
    doc_id: int
    owner: str
    body: str


class DocumentStore:
    def __init__(self) -> None:
        self._rows: Dict[int, Document] = {}

    def add(self, doc: Document) -> None:
        self._rows[doc.doc_id] = doc

    def get(self, doc_id: int) -> Optional[Document]:
        return self._rows.get(doc_id)


class NotAuthorized(Exception):
    """Raised by the hardened handler on an ownership violation (a 403)."""


def get_document_INSECURE(store: DocumentStore, doc_id: int) -> Document:
    """INSECURE — DO NOT SHIP. Broken Object-Level Authorization (IDOR/BOLA).

    It trusts the id from the request and returns the object with NO ownership
    check. Any authenticated user reads any document by changing `doc_id`.
    Authentication happened; object-level AUTHORIZATION did not."""
    doc = store.get(doc_id)
    if doc is None:
        raise KeyError(doc_id)
    return doc                            # BUG: no ownership check


def get_document(store: DocumentStore, user: str, doc_id: int) -> Document:
    """HARDENED — enforces OBJECT-LEVEL AUTHORIZATION. Load the object, THEN
    verify the caller owns it; deny by default. Returns the same error for
    'not yours' and 'missing' so ids can't be enumerated."""
    doc = store.get(doc_id)
    if doc is None or doc.owner != user:
        raise NotAuthorized(f"{user!r} may not access document {doc_id}")
    return doc


# =============================================================================
# SECTION 4 — Monitoring: detect account takeover you can't fully prevent
# =============================================================================

@dataclass(frozen=True)
class AuthEvent:
    """One entry in the auth event stream (deterministic; no wall clock)."""
    account: str
    source_ip: str
    device: str
    success: bool


class TakeoverDetector:
    """Deterministic detectors over an event stream. Pure functions of their
    input — unit-testable, no randomness, no clock."""

    def __init__(self, fail_threshold: int = 5, stuffing_accounts: int = 5) -> None:
        self._fail_threshold = fail_threshold
        self._stuffing_accounts = stuffing_accounts

    def flags_account_takeover(self, events: List[AuthEvent],
                               known_devices: Set[str]) -> bool:
        """Classic ATO: a burst of failures for one account, THEN a success from
        a device we've never seen for them. Failures alone or a success from a
        known device do not fire."""
        fails = 0
        for ev in events:
            if not ev.success:
                fails += 1
                continue
            if fails >= self._fail_threshold and ev.device not in known_devices:
                return True               # brute-forced, then in from a new device
            fails = 0                     # a normal success resets the streak
        return False

    def flags_credential_stuffing(self, events: List[AuthEvent]) -> bool:
        """Credential stuffing: ONE source IP failing across MANY distinct
        accounts — the same leaked-password list sprayed everywhere."""
        by_ip: Dict[str, Set[str]] = defaultdict(set)
        for ev in events:
            if not ev.success:
                by_ip[ev.source_ip].add(ev.account)
        return any(len(accts) >= self._stuffing_accounts for accts in by_ip.values())


# --- Demos ------------------------------------------------------------------

def _build_rebac() -> ZanzibarChecker:
    z = ZanzibarChecker()
    z.define("owner", set())
    z.define("editor", {"owner"})
    z.define("viewer", {"editor", "owner"})
    z.write("folder:eng", "owner", "user:alice")          # alice owns root folder
    z.write("folder:eng", "editor", "team:eng#member")    # eng team edits it
    z.write("team:eng", "member", "user:bob")             # bob is on the eng team
    z.write("folder:specs", "parent", "folder:eng")       # specs inside eng
    z.write("doc:spec1", "parent", "folder:specs")        # the doc inside specs
    return z


def demo_three_engines_same_request() -> None:
    print("Demo 1: RBAC vs ABAC vs ReBAC answer 'may X view doc:spec1?'")
    # RBAC: bob is a viewer; the grant is type-level (every document).
    rbac = RbacPolicy()
    rbac.add_role("viewer")
    rbac.add_role("editor", inherits={"viewer"})
    rbac.grant("viewer", "view", "document")
    rbac.assign("bob", "viewer")
    assert rbac.can("bob", "view", "document") is True
    assert rbac.can("carol", "view", "document") is False        # no role -> deny
    # ROLE EXPLOSION: alice owns the folder but holds NO role -> RBAC denies, and
    # scoping bob to only folder:eng would need a per-folder role. RBAC is blind
    # to both ownership-of-parent and folder nesting.
    assert rbac.can("alice", "view", "document") is False

    # ABAC: same role decision, but gated by CONTEXT (work hours + on-network).
    abac = AbacPolicy()
    abac.add_rule("viewer_in_hours_on_net", lambda r: (
        r.action == "view" and r.subject.get("role") == "viewer"
        and 9 <= int(r.environment.get("hour", -1)) < 18
        and bool(r.environment.get("on_network"))))
    bob_attrs = {"role": "viewer"}
    assert abac.can(AbacRequest(bob_attrs, "view", {}, {"hour": 10, "on_network": True})) is True
    assert abac.can(AbacRequest(bob_attrs, "view", {}, {"hour": 2, "on_network": True})) is False   # off hours
    assert abac.can(AbacRequest(bob_attrs, "view", {}, {"hour": 10, "on_network": False})) is False  # off network

    # ReBAC: a graph walk. bob edits via team->folder->subfolder->doc; alice
    # views via OWNING THE PARENT folder — the case RBAC structurally can't do.
    z = _build_rebac()
    assert z.check("user:bob", "viewer", "doc:spec1") is True     # via team + inheritance
    assert z.check("user:bob", "editor", "doc:spec1") is True
    assert z.check("user:alice", "viewer", "doc:spec1") is True   # owner-of-parent -> inherited
    assert z.check("user:carol", "viewer", "doc:spec1") is False  # no path -> deny
    print("  all three agree for bob-in-hours; only ReBAC grants alice via the "
          "parent folder (inherited access RBAC can't express)")


def demo_zero_trust_narrowed_identity() -> None:
    print("Demo 2: authenticate once at the edge, re-authorize each hop (narrowed)")
    SECRET = "mesh-shared-secret"
    clock = FakeClock(1_000_000)
    gw = ZeroTrustGateway(SECRET, clock)
    docs = ZeroTrustService("docs", SECRET, clock)

    # Edge authenticates ONCE -> a broad token addressed to the gateway.
    edge_token = gw.authenticate({"user_id": "alice", "scopes": ["read"]})
    # On-behalf-of exchange narrows it to exactly the docs service + read scope.
    docs_token = gw.narrow(edge_token, audience="docs", scope="read")
    assert docs.handle(docs_token, scope="read") == "alice"       # authorized hop

    # (a) No verifiable identity: a missing/garbage token is rejected.
    for bogus in ["", "not-a-token", "a.b"]:
        try:
            docs.handle(bogus, scope="read")
            raise AssertionError("unverifiable identity must be rejected")
        except AuthError:
            pass

    # (b) Spoofed self-asserted header identity: an attacker forges a token with
    #     the wrong key (i.e. asserts "sub=alice" without the mesh secret).
    forged = mint_token({"sub": "alice", "aud": "docs", "scopes": ["read"],
                         "exp": clock.now() + 60}, secret="attacker-guess")
    try:
        docs.handle(forged, scope="read")
        raise AssertionError("unsigned/spoofed identity must be rejected")
    except AuthError:
        pass

    # (c) An UN-NARROWED token used beyond its audience: the edge token is aud
    #     'gateway', not 'docs' -> the docs service rejects it.
    try:
        docs.handle(edge_token, scope="read")
        raise AssertionError("un-narrowed token beyond its audience must be rejected")
    except AuthError:
        pass
    # ...and the narrowed token can't be escalated to a scope it doesn't carry.
    try:
        docs.handle(docs_token, scope="write")
        raise AssertionError("scope beyond the token must be rejected")
    except AuthError:
        pass
    print("  bare/forged/un-narrowed identities all denied; never trust the network")


def demo_idor_bola_headline() -> None:
    print("Demo 3: IDOR/BOLA — insecure handler leaks; ownership check denies")
    store = DocumentStore()
    store.add(Document(doc_id=1, owner="alice", body="alice's private notes"))
    store.add(Document(doc_id=2, owner="bob", body="bob's private notes"))

    # INSECURE: user B (bob) reads user A's (alice's) document by id -> data leak.
    leaked = get_document_INSECURE(store, doc_id=1)
    assert leaked.owner == "alice" and "alice's" in leaked.body        # the vulnerability

    # HARDENED: the same cross-user access is denied at the object level.
    try:
        get_document(store, user="bob", doc_id=1)
        raise AssertionError("hardened handler must deny cross-user access")
    except NotAuthorized:
        pass
    # ...but the rightful owner still gets through.
    assert get_document(store, user="alice", doc_id=1).owner == "alice"
    print("  bob reads alice's doc through *_INSECURE; hardened get_document denies")


def demo_takeover_detection() -> None:
    print("Demo 4: monitoring flags takeover patterns, not benign traffic")
    det = TakeoverDetector(fail_threshold=5, stuffing_accounts=5)
    known = {"alice-laptop"}

    # ATO: 5 failures for alice, then a success from a NEW device -> flagged.
    ato = [AuthEvent("alice", "9.9.9.9", "attacker-vm", False) for _ in range(5)]
    ato.append(AuthEvent("alice", "9.9.9.9", "attacker-vm", True))
    assert det.flags_account_takeover(ato, known) is True
    # Benign: a couple of typos then a success from the KNOWN device -> not flagged.
    benign = [AuthEvent("alice", "1.1.1.1", "alice-laptop", False),
              AuthEvent("alice", "1.1.1.1", "alice-laptop", True)]
    assert det.flags_account_takeover(benign, known) is False

    # Credential stuffing: one IP failing across many accounts -> flagged.
    stuffing = [AuthEvent(f"user{i}", "6.6.6.6", "bot", False) for i in range(6)]
    assert det.flags_credential_stuffing(stuffing) is True
    # Benign: many accounts, but each from its OWN IP -> not stuffing.
    spread = [AuthEvent(f"user{i}", f"10.0.0.{i}", "phone", False) for i in range(6)]
    assert det.flags_credential_stuffing(spread) is False
    print("  ATO (fails-then-new-device) + stuffing (one IP, many accounts) flagged")


def main() -> None:
    demo_three_engines_same_request()
    print()
    demo_zero_trust_narrowed_identity()
    print()
    demo_idor_bola_headline()
    print()
    demo_takeover_detection()
    print("\nCapstone passed: RBAC/ABAC/ReBAC over one model, zero-trust narrowed "
          "identity, the IDOR/BOLA fix, and account-takeover detection.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - RBAC (users->roles->permissions) is the fast, auditable 90% default, but it's
#   TYPE-level and folder-blind: scoping to a folder mints a role per folder (role
#   explosion), and it can't express "owner of the parent folder can view the doc."
# - ABAC gates the same decision on CONTEXT (work hours, on/off network) via a
#   deny-by-default policy over attributes + environment — context RBAC can't see,
#   without minting a role per context.
# - ReBAC / Zanzibar models permission as a RELATIONSHIP GRAPH with computed
#   relations, group usersets, and PARENT inheritance. A recursive check reaches
#   the subject through nested groups and folder nesting — the inherited access
#   RBAC structurally cannot answer.
# - ZERO-TRUST: authenticate ONCE at the edge, then re-authorize EVERY hop with a
#   NARROWED, signed identity (on-behalf-of token scoped/audience-bound to the next
#   service). Reject bare headers, forged/unsigned tokens, and un-narrowed tokens
#   used beyond their audience/scope. Never trust the network.
# - IDOR/BOLA is the #1 API bug: *_INSECURE trusts the id and leaks another user's
#   object; the fix loads the object then checks OWNERSHIP every access, deny by
#   default. authN != authZ.
# - You PREVENT with correct authZ and DETECT with monitoring: fails-then-new-device
#   is account takeover; one IP across many accounts is credential stuffing — and
#   benign traffic must NOT fire. Both layers are required.
# =============================================================================

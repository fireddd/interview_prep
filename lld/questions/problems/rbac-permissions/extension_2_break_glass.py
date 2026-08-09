"""
Extension 2 (Senior) — time-bounded elevation and break-glass, expiring and audited.

What it adds
------------
`ElevationService`, a composition wrapper around `AccessControlService` that adds one piece of
mutable state the core has none of: *elevations*, grants that exist only between two timestamps.

* `elevate(user, permission, scope, ttl, justification, approver)` — a planned, approved
  elevation. Refused unless somebody signed for it.
* `break_glass(user, permission, scope, ttl, justification)` — the unplanned kind: no approver,
  granted immediately, and flagged in the audit trail as needing after-the-fact review.
* `check` / `enforce` — same signature as the core's, so an ElevationService is a drop-in for
  call sites that only ever ask "may this user do this".
* `audit()` — every elevation that was ever created, every check that consumed one, and every
  check that was *saved* by one, in order.

The invariant that makes it interesting: **an elevation must expire on its own**. Nothing calls
`revoke()` at the deadline — the clock passing the deadline is the whole mechanism — and an
elevation that has expired must be invisible to `check`, absent from `permissions_of`, and still
present in `audit()`. Expiry is a fact about the timeline, not an event someone remembered to fire.

Client-contract delta
---------------------
Additive, with two sharpened rules.

* `AccessControlService` is untouched; elevations live in the wrapper and reach the core through
  the existing `grant_directly` + `Condition` seams — an elevation is a direct grant whose
  condition is `WithinWindow`, so the core's own precedence, scope narrowing and skipped-trail
  apply to it unchanged.
* `check()` returns the core `Decision` type, so existing callers are unaffected. What is new is
  that a decision may now be *attributable to an elevation*, which `audit()` records and
  `Decision.matched` already shows.
* Two refusals the core has no opinion on: `elevate` with no approver raises
  `ElevationError`, and any elevation with `ttl <= 0` raises `ElevationError`. Break-glass is the
  only unapproved path and it is loud by construction.
* `permissions_of` is re-exposed through the wrapper and deliberately keeps the core's semantics:
  a live elevation is a *conditional* grant, so it does not appear. The UI must not grey a button
  in based on access that will evaporate in four minutes.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from solution import (
    AccessControlError,
    AccessControlService,
    AccessDeniedError,
    AccessRequest,
    Condition,
    Decision,
    DenyOverrides,
    Effect,
    FakeClock,
    GLOBAL_SCOPE,
    Grant,
    Permission,
    ResourceScope,
    Role,
    RoleAssignment,
    User,
)


class ElevationError(AccessControlError):
    """An elevation that was refused: unapproved, non-positive ttl, or already gone."""


@dataclass(frozen=True, slots=True)
class WithinWindow(Condition):
    """True only while `start <= request.at < end`.

    This is why the core stamps `AccessRequest.at` instead of calling `time.time()` inside a
    predicate: expiry is evaluated against the same instant as every other condition in the same
    check, so a request cannot be half-expired.
    """

    start: float
    end: float

    def holds(self, request: AccessRequest) -> bool:
        return self.start <= request.at < self.end

    def describe(self) -> str:
        return f"{self.start:.0f} <= now < {self.end:.0f}"


@dataclass(frozen=True, slots=True)
class Elevation:
    """One temporary grant, and the paperwork that had to exist for it."""

    id: str
    user_id: str
    permission: Permission
    scope: ResourceScope
    granted_at: float
    expires_at: float
    justification: str
    approver: str | None
    break_glass: bool
    grant: Grant
    revoked: bool = False

    def active_at(self, now: float) -> bool:
        return self.granted_at <= now < self.expires_at

    def remaining(self, now: float) -> float:
        return max(0.0, self.expires_at - now)

    def __str__(self) -> str:
        kind = "BREAK-GLASS" if self.break_glass else "elevation"
        who = self.approver or "UNAPPROVED"
        return (f"{kind} {self.id}: {self.user_id} -> {self.permission} @ {self.scope} "
                f"until {_stamp(self.expires_at)} (approved by {who}; {self.justification})")


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One line of the trail. `elevation_id` is set when an elevation was involved either way."""

    at: float
    kind: str
    user_id: str
    detail: str
    elevation_id: str | None = None

    def __str__(self) -> str:
        tag = f" [{self.elevation_id}]" if self.elevation_id else ""
        return f"{_stamp(self.at)} {self.kind}{tag} {self.user_id}: {self.detail}"


def _stamp(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%H:%M:%S")


class ElevationService:
    """Wraps an `AccessControlService`; adds expiring grants and the trail that justifies them.

    Composition, not subclassing: the core class is not designed to be extended (its registries are
    private and its `check` is the whole algorithm), and wrapping means an ElevationService can be
    handed to anything expecting `check`/`enforce`/`permissions_of` without inheriting the parts
    that must not change.
    """

    def __init__(self, service: AccessControlService, clock: Callable[[], float]) -> None:
        self._service = service
        self._clock = clock
        self._elevations: dict[str, Elevation] = {}
        self._audit: list[AuditEntry] = []
        self._ids = itertools.count(1)

    # --- granting ----------------------------------------------------------
    def elevate(
        self,
        user_id: str,
        permission: str,
        scope: ResourceScope = GLOBAL_SCOPE,
        *,
        ttl: float,
        justification: str,
        approver: str,
    ) -> Elevation:
        """The approved path. An approver is mandatory — a blank string is not an approver."""
        if not approver:
            raise ElevationError("an elevation requires an approver; use break_glass() instead")
        return self._create(user_id, permission, scope, ttl, justification, approver, False)

    def break_glass(
        self,
        user_id: str,
        permission: str,
        scope: ResourceScope = GLOBAL_SCOPE,
        *,
        ttl: float,
        justification: str,
    ) -> Elevation:
        """The unapproved path: granted now, reviewed later, and never silent.

        Break-glass exists because the alternative is worse — an on-call engineer at 03:00 with a
        production incident and no path to access will find one, and it will not be auditable.
        """
        if not justification:
            raise ElevationError("break-glass requires a justification")
        return self._create(user_id, permission, scope, ttl, justification, None, True)

    def _create(
        self,
        user_id: str,
        permission: str,
        scope: ResourceScope,
        ttl: float,
        justification: str,
        approver: str | None,
        glass: bool,
    ) -> Elevation:
        if ttl <= 0:
            raise ElevationError(f"ttl must be positive, got {ttl}")
        now = self._clock()
        parsed = Permission.parse(permission)
        window = WithinWindow(now, now + ttl)
        grant = Grant(Effect.ALLOW, parsed, scope, window)
        elevation = Elevation(
            id=f"elev-{next(self._ids)}",
            user_id=user_id,
            permission=parsed,
            scope=scope,
            granted_at=now,
            expires_at=now + ttl,
            justification=justification,
            approver=approver,
            break_glass=glass,
            grant=grant,
        )
        # The grant goes in as a direct grant and stays there forever. It does not need removing:
        # its condition stops holding at `expires_at`, so the core skips it from then on. Deleting
        # it would also delete the evidence that it was ever used.
        self._service.grant_directly(user_id, grant)
        self._elevations[elevation.id] = elevation
        self._record(now, "GRANTED" if not glass else "BREAK-GLASS", user_id, str(elevation),
                     elevation.id)
        return elevation

    def revoke(self, elevation_id: str) -> Elevation:
        """Early revocation. Rewrites the window to end now, rather than deleting the grant.

        Expiry and revocation therefore share one mechanism: both are "the window no longer
        contains the request instant". A revoked elevation stays in `audit()` and in the user's
        direct grants, which is the point — revocation is an event, not an erasure.
        """
        elevation = self._elevations.get(elevation_id)
        if elevation is None:
            raise ElevationError(f"unknown elevation {elevation_id!r}")
        now = self._clock()
        if not elevation.active_at(now):
            raise ElevationError(f"{elevation_id} is already inactive")
        closed = Elevation(
            elevation.id, elevation.user_id, elevation.permission, elevation.scope,
            elevation.granted_at, now, elevation.justification, elevation.approver,
            elevation.break_glass, elevation.grant, True,
        )
        self._elevations[elevation_id] = closed
        # Shadow the live window with a deny that also expires: the original grant cannot be
        # withdrawn from the immutable User, so under deny-overrides the deny wins until the
        # original window would have closed anyway.
        self._service.grant_directly(
            elevation.user_id,
            Grant(Effect.DENY, elevation.permission, elevation.scope,
                  WithinWindow(now, elevation.expires_at)),
        )
        self._record(now, "REVOKED", elevation.user_id, f"{elevation_id} revoked early",
                     elevation_id)
        return closed

    # --- checking ----------------------------------------------------------
    def active(self, user_id: str | None = None) -> tuple[Elevation, ...]:
        now = self._clock()
        return tuple(
            e for e in self._elevations.values()
            if e.active_at(now) and (user_id is None or e.user_id == user_id)
        )

    def check(
        self,
        user_id: str,
        permission: str | Permission,
        scope: ResourceScope = GLOBAL_SCOPE,
        resource: Mapping[str, Any] | None = None,
    ) -> Decision:
        decision = self._service.check(user_id, permission, scope, resource)
        now = self._clock()
        used = self._attribute(user_id, decision, now)
        if used is not None:
            self._record(now, "USED", user_id,
                         f"{permission} @ {scope} allowed via {used.id} "
                         f"({used.remaining(now):.0f}s left)", used.id)
        elif not decision.allowed:
            expired = self._expired_match(user_id, permission, scope, now)
            if expired is not None:
                kind = "BLOCKED" if expired.revoked else "EXPIRED"
                verb = "was revoked at" if expired.revoked else "expired at"
                self._record(now, kind, user_id,
                             f"{permission} @ {scope} denied; {expired.id} {verb} "
                             f"{_stamp(expired.expires_at)}", expired.id)
        return decision

    def enforce(
        self,
        user_id: str,
        permission: str | Permission,
        scope: ResourceScope = GLOBAL_SCOPE,
        resource: Mapping[str, Any] | None = None,
    ) -> Decision:
        decision = self.check(user_id, permission, scope, resource)
        if not decision.allowed:
            raise AccessDeniedError(decision)
        return decision

    def permissions_of(self, user_id: str, scope: ResourceScope = GLOBAL_SCOPE) -> set[str]:
        """Straight delegation, and that is the interesting part.

        The core lists only unconditional allows. Every elevation is conditional by construction,
        so a live elevation never shows up here — a temporary permission is not a capability the
        UI should present as though it were durable.
        """
        return self._service.permissions_of(user_id, scope)

    def _attribute(self, user_id: str, decision: Decision, now: float) -> Elevation | None:
        """Which elevation, if any, is the reason this decision came out ALLOW."""
        if not decision.allowed:
            return None
        winners = {m.grant for m in decision.matched if m.grant.effect is Effect.ALLOW}
        for elevation in self._elevations.values():
            if (elevation.user_id == user_id and elevation.grant in winners
                    and elevation.active_at(now)):
                return elevation
        return None

    def _expired_match(
        self, user_id: str, permission: str | Permission, scope: ResourceScope, now: float
    ) -> Elevation | None:
        wanted = Permission.parse(permission) if isinstance(permission, str) else permission
        candidates = [
            e for e in self._elevations.values()
            if e.user_id == user_id
            and e.permission.implies(wanted)
            and e.scope.contains(scope)
            and now >= e.expires_at
        ]
        return max(candidates, key=lambda e: e.expires_at) if candidates else None

    # --- audit -------------------------------------------------------------
    def _record(self, at: float, kind: str, user_id: str, detail: str,
                elevation_id: str | None = None) -> None:
        self._audit.append(AuditEntry(at, kind, user_id, detail, elevation_id))

    def audit(self, *, kind: str | None = None) -> tuple[AuditEntry, ...]:
        return tuple(e for e in self._audit if kind is None or e.kind == kind)

    def unreviewed_break_glass(self) -> tuple[Elevation, ...]:
        """What the security team reads on Monday: every unapproved elevation, live or expired."""
        return tuple(e for e in self._elevations.values() if e.break_glass)


def main() -> None:
    clock = FakeClock(0.0)
    start = datetime(2026, 3, 2, 3, 0, tzinfo=timezone.utc).timestamp()
    clock.now = start
    core = AccessControlService(DenyOverrides(), clock)
    service = ElevationService(core, clock)

    acme = ResourceScope.parse("acme")
    prod = acme.child("prod")
    db = prod.child("db-1")
    staging = acme.child("staging")

    core.add_role(Role("oncall", (Grant.allow("service:read"),)))
    core.add_user(User("rhea", (RoleAssignment("oncall", acme),)))
    core.add_user(User("sam", (RoleAssignment("oncall", acme),)))

    # --- baseline: nobody can restart production -----------------------------------
    assert core.check("rhea", "service:restart", db).allowed is False
    assert core.check("rhea", "service:read", db).allowed is True

    # --- break-glass at 03:00, 15 minutes ------------------------------------------
    glass = service.break_glass("rhea", "service:restart", prod, ttl=900,
                                justification="INC-4471 checkout latency")
    assert glass.approver is None
    assert glass.break_glass is True
    assert glass.expires_at == start + 900

    during = service.check("rhea", "service:restart", db)
    assert during.allowed is True
    # Attribution: the audit records which elevation carried the decision.
    used = service.audit(kind="USED")
    assert len(used) == 1
    assert used[0].elevation_id == glass.id
    assert "900s left" in used[0].detail

    # Scope still binds — the elevation was on prod, not the whole org.
    assert service.check("rhea", "service:restart", staging).allowed is False
    # And it is rhea's, not sam's.
    assert service.check("sam", "service:restart", db).allowed is False

    # A live elevation is conditional, so it is never advertised as a capability.
    assert service.permissions_of("rhea", db) == {"service:read"}

    # --- 14 minutes later: still live ------------------------------------------------
    clock.now = start + 840
    assert service.check("rhea", "service:restart", db).allowed is True
    assert service.active("rhea")[0].id == glass.id
    assert service.active("rhea")[0].remaining(clock.now) == 60.0

    # --- 16 minutes later: expired with nobody doing anything ------------------------
    clock.now = start + 960
    after = service.check("rhea", "service:restart", db)
    assert after.allowed is False
    assert after.reason == "no matching grant (default deny)"
    assert service.active("rhea") == ()
    # The core's own skipped-trail names the failing window, so "why did my access stop"
    # is answerable from the decision alone.
    assert any("condition not met" in line for line in after.skipped)
    expired_entries = service.audit(kind="EXPIRED")
    assert len(expired_entries) == 1
    assert expired_entries[0].elevation_id == glass.id

    # The expired elevation stays in the record. Expiry removes access, not evidence.
    assert len(service.unreviewed_break_glass()) == 1
    assert service.unreviewed_break_glass()[0].id == glass.id

    # --- approved elevation, and early revocation ------------------------------------
    planned = service.elevate("sam", "service:restart", prod, ttl=3600,
                              justification="scheduled failover drill", approver="rhea")
    assert planned.approver == "rhea"
    assert planned.break_glass is False
    assert service.check("sam", "service:restart", db).allowed is True

    clock.now = start + 1200
    service.revoke(planned.id)
    revoked = service.check("sam", "service:restart", db)
    assert revoked.allowed is False
    assert "denied by" in revoked.reason  # the shadowing deny, not an absence of grants
    assert service.active("sam") == ()

    # Past the original expiry the shadow deny lapses too, so nothing lingers.
    clock.now = planned.expires_at + 1
    lapsed = service.check("sam", "service:restart", db)
    assert lapsed.allowed is False
    assert lapsed.reason == "no matching grant (default deny)"

    # --- refusals --------------------------------------------------------------------
    for bad in (
        lambda: service.elevate("sam", "service:restart", prod, ttl=60,
                                justification="because", approver=""),
        lambda: service.break_glass("sam", "service:restart", prod, ttl=0,
                                    justification="typo"),
        lambda: service.break_glass("sam", "service:restart", prod, ttl=60, justification=""),
        lambda: service.revoke("elev-999"),
        lambda: service.revoke(glass.id),  # already expired
    ):
        try:
            bad()
            raise AssertionError("should have raised ElevationError")
        except ElevationError:
            pass

    kinds = [entry.kind for entry in service.audit()]
    # A revoked elevation is audited as BLOCKED, not EXPIRED: the two produce the same verdict
    # through the same mechanism, and the trail is the only place the difference survives.
    assert kinds == ["BREAK-GLASS", "USED", "USED", "EXPIRED",
                     "GRANTED", "USED", "REVOKED", "BLOCKED", "BLOCKED"], kinds

    print(f"{glass}")
    print(f"  03:00 restart {db}: {during}")
    print(f"  03:16 restart {db}: {after}")
    print(f"  skipped: {after.skipped[0]}")
    print(f"\n{planned}")
    print(f"  after revoke: {revoked}")
    print(f"  after original expiry: {lapsed}")
    print("\naudit trail")
    for entry in service.audit():
        print(f"  {entry}")
    print(f"\nunreviewed break-glass: "
          f"{[e.id for e in service.unreviewed_break_glass()]}")

    print("extension 2 ok")


if __name__ == "__main__":
    main()

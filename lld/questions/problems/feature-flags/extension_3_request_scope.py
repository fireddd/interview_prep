"""
Extension 3 — request-scoped evaluation versus the kill switch *(Staff)*.

What it adds
------------
`RequestScope`, a per-request evaluation façade over `FeatureFlagClient` that pins the flag
snapshot for the life of one request, plus the one deliberate hole in that pin — a *safety
override* that lets a kill take effect mid-flight — plus `hard_pin`, the escape hatch for the
handful of flags where even a safe flip is unacceptable. Every override and every deferral is
recorded on the scope so the request log can explain itself afterwards.

The tension
-----------
Two requirements in this problem's client contract are both non-negotiable and directly contradict
each other.

*Consistency within a request.* One page render evaluates `new-checkout` in the header, in the
cart, in the price formatter and in the payment button. If a write lands between the second and
third call, the user gets half a feature: a compact header above a legacy cart, a price computed by
the new engine and charged by the old one. This is worse than either variant. It is also the reason
`FeatureFlagClient` memoises at all — the memo is an accidental, best-effort version of this
guarantee that silently disappears the instant an update invalidates the entry mid-request.

*Immediacy of the kill switch.* The README is explicit that the off switch is "the only thing an
on-call engineer should have to reach for", and the whole delivery story — streaming beats polling
because polling has a staleness window — exists to make a kill land now. A pinned snapshot
reintroduces exactly the staleness window that streaming was built to close, at the worst possible
moment: the requests in flight during an incident are the requests the kill was meant to stop. At
p99 latencies, and for long-lived scopes like a websocket session or a batch job, "until the
current request ends" can mean minutes.

You cannot have both. A pin that never breaks means a killed flag keeps serving; a pin that always
breaks is not a pin.

The resolution, and why
-----------------------
**Consistency is the default; the kill switch is the exception; the exception is one-way.**

The asymmetry that makes this decidable is the *direction* of the two changes.

A kill can only move a request toward the off variation, and `off_variation` is by construction the
value the system ran with before the flag existed — the safe, already-shipped path. A prerequisite
failing is the same move for the same reason, and a deleted flag collapses to the caller's own
default. So allowing a kill to pierce the pin can only ever downgrade a request from new code to
old code. That is a transition the codebase is already required to survive, because it is what
every unflagged request does. The half-on render it can produce is real, but it is bounded: it is
the *specific* half-on state of "we stopped doing the new thing partway through", which is the same
state a process restart or a deploy produces.

Turning a flag *on* mid-request has no such property. It moves a request from a path that already
executed into a path that assumes setup the earlier calls never did — and it buys nothing, since
nobody pages at 2 a.m. to make a feature start faster. So enabling never pierces the pin.

Because the override is one-way, it is also monotone: once a scope has flipped a flag to its safe
value, flipping the flag back on during the same request does not flip the scope back. A request
observes at most one transition per flag, always toward safety. That bounds the inconsistency to a
single, well-understood shape rather than leaving the request open to arbitrary flapping.

`hard_pin` covers the residual case where even the safe direction is wrong: an experiment whose
exposure has already been logged to the analytics pipeline, or a payment path where switching
engines between authorise and capture is worse than continuing on the doomed one. A hard-pinned
flag never moves, and the deferred kill is recorded on the scope and surfaced to the operator —
because the failure mode of an escape hatch is that nobody knows it was used.

Client-contract delta
---------------------
`RequestScope.variation/evaluate/is_enabled` mirror `FeatureFlagClient`, with a strictly stronger
and strictly weaker promise than the client's:

* **Stronger:** within a scope, repeated evaluations of the same flag for the same context return
  the same value, guaranteed rather than best-effort. `FeatureFlagClient` only guarantees this
  while nothing writes; a scope guarantees it across writes.
* **Weaker:** a scope's answers may be *older* than the client's. Everything except a safety
  transition is read from the snapshot taken when the scope opened.
* **The named exception:** a flag disabled, deleted, or blocked by a newly failing prerequisite
  during the scope transitions once, to its safe value, unless hard-pinned.
* Scopes are per request and not thread-shared; the underlying client remains fully concurrent.
  `scope.report()` returns the exposures, the overrides and the deferrals for the request log.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import TracebackType
from typing import Any, Iterable, Mapping

from solution import (
    Evaluation,
    EvaluationContext,
    Evaluator,
    FeatureFlagClient,
    Flag,
    FlagStore,
    Prerequisite,
    Reason,
    Rollout,
    StreamingSource,
)

# Which reasons count as "the safe value"
# -----------------------------------------------------------------------------

SAFE_REASONS = frozenset({Reason.FLAG_OFF, Reason.PREREQUISITE_FAILED, Reason.FLAG_NOT_FOUND})


@dataclass(frozen=True, slots=True)
class Override:
    """A pin that was deliberately pierced, and what it moved from and to."""

    flag_key: str
    was: Any
    now: Any
    reason: Reason

    def __str__(self) -> str:
        return f"{self.flag_key}: {self.was!r} -> {self.now!r} ({self.reason.value})"


@dataclass(frozen=True, slots=True)
class Deferral:
    """A kill that a hard pin refused. The operator has to be told this happened."""

    flag_key: str
    still_serving: Any
    would_have_served: Any
    reason: Reason

    def __str__(self) -> str:
        return (f"{self.flag_key}: held at {self.still_serving!r}, deferred "
                f"{self.would_have_served!r} ({self.reason.value})")


@dataclass
class ScopeReport:
    exposures: dict[str, Any]
    overrides: list[Override]
    deferrals: list[Deferral]

    @property
    def consistent(self) -> bool:
        """True when nothing pierced the pin, i.e. the request rendered one coherent world."""
        return not self.overrides and not self.deferrals


class RequestScope:
    """One request's view of the flags. Open it at the edge, pass it down, close it at the end."""

    def __init__(
        self,
        client: FeatureFlagClient,
        context: EvaluationContext,
        hard_pin: Iterable[str] = (),
    ) -> None:
        self._client = client
        self._context = context
        self._hard_pin = frozenset(hard_pin)
        self._evaluator = Evaluator()
        # The pin itself: one immutable mapping, captured once. Because `FlagStore` never mutates a
        # `Flag` in place and `FeatureFlagClient` swaps its snapshot wholesale, holding this
        # reference is enough — no copying, no locking, no coordination with writers.
        self._pinned: Mapping[str, Flag] = client.snapshot_for_scope()
        self._decided: dict[str, Evaluation] = {}
        self._overrides: list[Override] = []
        self._deferrals: list[Deferral] = []
        self._deferred_keys: set[str] = set()
        self._closed = False

    # --- the API application code sees -------------------------------------
    def evaluate(self, flag_key: str, default: Any = None) -> Evaluation:
        if self._closed:
            raise RuntimeError("request scope is closed")
        decided = self._decided.get(flag_key)
        if decided is not None:
            if flag_key in self._hard_pin:
                # Nothing can move a hard pin, but every read re-checks so a kill that arrives
                # after the first read is still reported rather than silently swallowed.
                self._check_deferred(flag_key, decided, default)
                return decided
            if decided.reason in SAFE_REASONS:
                # Already at its safe value: nothing can move it again. This is what makes the
                # override monotone — one transition per flag per request, always toward safety.
                return decided
            return self._maybe_override(flag_key, decided, default)
        fresh = self._evaluator.evaluate(flag_key, self._pinned, self._context, default)
        self._decided[flag_key] = fresh
        if flag_key in self._hard_pin:
            self._check_deferred(flag_key, fresh, default)
            return fresh
        return self._maybe_override(flag_key, fresh, default)

    def variation(self, flag_key: str, default: Any = None) -> Any:
        return self.evaluate(flag_key, default).value

    def is_enabled(self, flag_key: str) -> bool:
        return bool(self.variation(flag_key, default=False))

    # --- the one hole in the pin -------------------------------------------
    def _live(self, flag_key: str, default: Any) -> Evaluation:
        """Evaluate against the client's current snapshot, not the pinned one."""
        return self._evaluator.evaluate(flag_key, self._client.snapshot_for_scope(), self._context, default)

    def _maybe_override(self, flag_key: str, pinned: Evaluation, default: Any) -> Evaluation:
        live = self._live(flag_key, default)
        if live.reason not in SAFE_REASONS:
            # The flag changed in some other way — new rules, a ramped rollout, a different
            # fallthrough. None of that is an emergency, so the pin holds and the request keeps
            # rendering the world it started in.
            return pinned
        if live.value == pinned.value:
            return pinned  # already serving the safe value; nothing observable to transition
        self._decided[flag_key] = live
        self._overrides.append(Override(flag_key, pinned.value, live.value, live.reason))
        return live

    def _check_deferred(self, flag_key: str, pinned: Evaluation, default: Any) -> None:
        if flag_key in self._deferred_keys:
            return  # one report per flag, however many components read it
        live = self._live(flag_key, default)
        if live.reason in SAFE_REASONS and live.value != pinned.value:
            self._deferred_keys.add(flag_key)
            self._deferrals.append(Deferral(flag_key, pinned.value, live.value, live.reason))

    # --- reporting ----------------------------------------------------------
    def report(self) -> ScopeReport:
        return ScopeReport(
            exposures={k: e.value for k, e in sorted(self._decided.items())},
            overrides=list(self._overrides),
            deferrals=list(self._deferrals),
        )

    def close(self) -> None:
        self._closed = True

    def __enter__(self) -> RequestScope:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        self.close()


# The one method the client is missing
# -----------------------------------------------------------------------------


def _snapshot_for_scope(self: FeatureFlagClient) -> Mapping[str, Flag]:
    """Hand out the current immutable snapshot reference.

    `FeatureFlagClient` already holds exactly this and already treats it as immutable — it swaps
    `self._flags` wholesale in `_on_update` rather than mutating it — but it exposes no way to
    borrow it. Attaching the accessor here rather than editing `solution.py` keeps this file an
    extension; in the real change it is a four-line method on the client, and it is the only core
    change this extension needs.
    """
    with self._lock:  # type: ignore[attr-defined]
        return self._flags  # type: ignore[attr-defined]


FeatureFlagClient.snapshot_for_scope = _snapshot_for_scope  # type: ignore[attr-defined]


# Demo
# -----------------------------------------------------------------------------


def _render_page(scope: RequestScope) -> list[str]:
    """Four independent components of one page render, each asking the same question."""
    return [
        "compact-header" if scope.is_enabled("new-checkout") else "legacy-header",
        "compact-cart" if scope.is_enabled("new-checkout") else "legacy-cart",
        "engine-v2" if scope.is_enabled("new-checkout") else "engine-v1",
        "button-v2" if scope.is_enabled("new-checkout") else "button-v1",
    ]


def main() -> None:
    store = FlagStore()
    client = FeatureFlagClient(StreamingSource(store))
    anna = EvaluationContext("anna", {"plan": "enterprise"})

    store.upsert(Flag.boolean("new-checkout", enabled=True))

    # --- 1. the failure the pin exists to prevent -----------------------------
    # Without a scope, a write mid-render tears the page: the client's memo is invalidated by the
    # update, so the third component re-evaluates and disagrees with the first two.
    torn = [
        "compact-header" if client.is_enabled("new-checkout", anna) else "legacy-header",
        "compact-cart" if client.is_enabled("new-checkout", anna) else "legacy-cart",
    ]
    store.upsert(Flag.boolean("new-checkout", fallthrough_variation=0))
    torn += [
        "engine-v2" if client.is_enabled("new-checkout", anna) else "engine-v1",
        "button-v2" if client.is_enabled("new-checkout", anna) else "button-v1",
    ]
    assert torn == ["compact-header", "compact-cart", "engine-v1", "button-v1"], torn

    # --- 2. the pin holds across an ordinary change ---------------------------
    store.upsert(Flag.boolean("new-checkout", enabled=True))
    with RequestScope(client, anna) as scope:
        first = scope.is_enabled("new-checkout")
        assert first is True
        # A perfectly ordinary reconfiguration lands mid-request: the fallthrough is flipped off
        # for everyone. It is not an emergency, so this request finishes in the world it started.
        store.upsert(Flag.boolean("new-checkout", fallthrough_variation=0))
        assert client.is_enabled("new-checkout", anna) is False, "the client sees it immediately"
        page = _render_page(scope)
        assert page == ["compact-header", "compact-cart", "engine-v2", "button-v2"], page
        report = scope.report()
        assert report.consistent is True
        assert report.exposures == {"new-checkout": True}

    # A brand-new scope, opened after the write, gets the new world. Staleness lasts one request.
    with RequestScope(client, anna) as later:
        assert later.is_enabled("new-checkout") is False

    # --- 3. the case that forces the choice ----------------------------------
    # 2 a.m. The new checkout is double-charging people. The on-call engineer flips the kill switch
    # while this request is between its cart and its payment button. If the pin held here, this
    # request would charge the card on the engine that is currently corrupting orders — and so
    # would every request in flight, for as long as requests take. The pin yields.
    store.upsert(Flag.boolean("new-checkout", enabled=True))
    with RequestScope(client, anna) as incident:
        assert incident.is_enabled("new-checkout") is True
        header = "compact-header"
        store.upsert(Flag.boolean("new-checkout", enabled=False))  # the kill
        assert incident.is_enabled("new-checkout") is False, "a kill must land inside the request"
        page = [header, "compact-cart"] + _render_page(incident)[2:]
        assert page == ["compact-header", "compact-cart", "engine-v1", "button-v1"], page
        killed = incident.report()
        assert killed.consistent is False
        assert len(killed.overrides) == 1
        assert str(killed.overrides[0]) == "new-checkout: True -> False (flag_off)", killed.overrides[0]

    # --- 4. the override is one-way ------------------------------------------
    # The engineer realises the kill was wrong and turns it straight back on. The request that
    # already transitioned does not transition back: at most one move per flag, always toward safe.
    store.upsert(Flag.boolean("new-checkout", enabled=True))
    with RequestScope(client, anna) as flapping:
        assert flapping.is_enabled("new-checkout") is True
        store.upsert(Flag.boolean("new-checkout", enabled=False))
        assert flapping.is_enabled("new-checkout") is False
        store.upsert(Flag.boolean("new-checkout", enabled=True))
        assert client.is_enabled("new-checkout", anna) is True
        assert flapping.is_enabled("new-checkout") is False, "enabling never pierces the pin"
        assert len(flapping.report().overrides) == 1

    # --- 5. enabling alone never pierces -------------------------------------
    store.upsert(Flag.boolean("new-checkout", enabled=False))
    with RequestScope(client, anna) as dark:
        assert dark.is_enabled("new-checkout") is False
        store.upsert(Flag.boolean("new-checkout", enabled=True))
        assert dark.is_enabled("new-checkout") is False
        assert dark.report().consistent is True

    # --- 6. a failing prerequisite is the same move, so it pierces too --------
    store.upsert(Flag.boolean("payments-v2", enabled=True))
    store.upsert(Flag.boolean("instant-refunds", prerequisites=(Prerequisite("payments-v2", 1),)))
    with RequestScope(client, anna) as refunds:
        assert refunds.is_enabled("instant-refunds") is True
        store.upsert(Flag.boolean("payments-v2", enabled=False))  # kill the dependency
        assert refunds.is_enabled("instant-refunds") is False, \
            "a dependent must not outlive the prerequisite that exists to gate it"
        assert refunds.report().overrides[0].reason is Reason.PREREQUISITE_FAILED
    store.upsert(Flag.boolean("payments-v2", enabled=True))

    # --- 7. deletion collapses to the caller's default ------------------------
    store.upsert(Flag.boolean("beta-banner", enabled=True))
    with RequestScope(client, anna) as deleting:
        assert deleting.variation("beta-banner", default=False) is True
        store.delete("beta-banner")
        assert deleting.variation("beta-banner", default=False) is False
        assert deleting.report().overrides[0].reason is Reason.FLAG_NOT_FOUND

    # --- 8. hard pin: the case where even the safe direction is wrong ---------
    # `pricing-experiment` logged its exposure to the analytics pipeline on the first read. Serving
    # a second arm to the same request would put two arms in one session and poison the readout,
    # and a half-priced authorise followed by a full-price capture is worse than either. The kill
    # is deferred — and recorded, loudly, because a silent escape hatch is a landmine.
    store.upsert(Flag(key="pricing-experiment", variations=("list", "discount"),
                      fallthrough_rollout=Rollout(weights=(0, 100_000)), salt="p1"))
    with RequestScope(client, anna, hard_pin={"pricing-experiment"}) as checkout:
        authorised = checkout.variation("pricing-experiment")
        assert authorised == "discount"
        store.upsert(Flag(key="pricing-experiment", variations=("list", "discount"), enabled=False,
                          off_variation=0, fallthrough_rollout=Rollout(weights=(0, 100_000)), salt="p1"))
        captured = checkout.variation("pricing-experiment")
        assert captured == authorised, "authorise and capture must agree on the price"
        assert client.variation("pricing-experiment", anna) == "list", "everyone else is already off"
        held = checkout.report()
        assert held.overrides == []
        assert len(held.deferrals) == 1
        assert str(held.deferrals[0]) == (
            "pricing-experiment: held at 'discount', deferred 'list' (flag_off)"
        ), held.deferrals[0]

    # A scope opened after the kill never sees the experiment at all: the hard pin protects
    # in-flight requests only, and cannot keep a killed flag alive past their end.
    with RequestScope(client, anna, hard_pin={"pricing-experiment"}) as after:
        assert after.variation("pricing-experiment") == "list"
        assert after.report().deferrals == []

    # --- 9. the pin covers every flag, not just the one that moved ------------
    store.upsert(Flag.boolean("a-flag", enabled=True))
    store.upsert(Flag.boolean("b-flag", enabled=True))
    with RequestScope(client, anna) as multi:
        assert multi.is_enabled("a-flag") is True and multi.is_enabled("b-flag") is True
        store.upsert(Flag.boolean("a-flag", enabled=False))
        store.upsert(Flag.boolean("b-flag", fallthrough_variation=0))
        assert multi.is_enabled("a-flag") is False, "killed: pierces"
        assert multi.is_enabled("b-flag") is True, "merely reconfigured: pinned"
        summary = multi.report()
        assert summary.exposures == {"a-flag": False, "b-flag": True}
        assert [o.flag_key for o in summary.overrides] == ["a-flag"]

    # --- 10. a closed scope is not a client ----------------------------------
    spent = RequestScope(client, anna)
    spent.close()
    try:
        spent.evaluate("a-flag")
        raise AssertionError("a closed scope must refuse to answer")
    except RuntimeError as exc:
        assert str(exc) == "request scope is closed"

    client.close()
    print("extension 3 ok")


if __name__ == "__main__":
    main()

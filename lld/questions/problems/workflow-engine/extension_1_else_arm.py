"""Extension 1 (SDE-1) — Else-arms on a conditional branch.

A `branch` in the base engine has no default. If no arm's guard matches, every arm is SKIPPED,
the skip cascades down each arm to the merge node, and the run finishes `SUCCEEDED` having done
nothing at all. That is the correct behaviour of the readiness rule and the wrong behaviour for a
router: an order with an unrecognised channel should land in a review queue, not evaporate.

The fix costs nothing in the engine, because `Guard` is already the seam. A default arm is just an
edge whose guard is the negation of its siblings. `NotGuard` and `AnyOfGuard` are composites over
existing guards, so a default arm built from `KeyEqualsGuard`s stays *declarative* — every guard in
the chain is still a JSON-expressible condition, and `describe()` still prints something a store
could round-trip. Reaching for `PredicateGuard` here would have worked too, and would have quietly
cost the definition its serialisability. That trade-off is the whole lesson of this tier.

If you found yourself editing `WorkflowDefinition.branch`, `_has_live_input` or the readiness rule,
the Strategy seam on edges was not being used.

Client contract delta: none. `branch` is unchanged, `validate()` is unchanged, and the skip cascade
is unchanged — the default arm simply always has exactly one live incoming edge, so it is decided
by the same rule as everything else.

    python3 problems/workflow-engine/extension_1_else_arm.py
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from solution import (
    ActivityStep,
    Context,
    Guard,
    JoinPolicy,
    JsonRunStore,
    KeyEqualsGuard,
    NoOpStep,
    RunStatus,
    StepStatus,
    WorkflowDefinition,
    WorkflowEngine,
)


class NotGuard(Guard):
    """Negation of any guard. Declarative in, declarative out."""

    def __init__(self, inner: Guard) -> None:
        self._inner = inner

    def allows(self, ctx: Context) -> bool:
        return not self._inner.allows(ctx)

    def describe(self) -> str:
        return f"not({self._inner.describe()})"


class AnyOfGuard(Guard):
    """Disjunction. Empty means false — an else-arm with no siblings is unconditionally live,
    which `NotGuard(AnyOfGuard([]))` gives you for free."""

    def __init__(self, guards: Iterable[Guard]) -> None:
        self._guards = list(guards)

    def allows(self, ctx: Context) -> bool:
        return any(g.allows(ctx) for g in self._guards)

    def describe(self) -> str:
        return " or ".join(g.describe() for g in self._guards) or "never"


def branch_with_default(
    wf: WorkflowDefinition,
    source: str,
    arms: Sequence[tuple[str, Guard]],
    default_target: str,
) -> WorkflowDefinition:
    """Adapter over `WorkflowDefinition.branch`: adds the arms, then one more edge guarded by the
    negation of all of them. Not a method on the definition, on purpose — this is sugar a caller
    can write, and it stays sugar rather than becoming engine surface area."""
    wf.branch(source, arms)
    wf.connect(source, default_target, NotGuard(AnyOfGuard([g for _, g in arms])))
    return wf


# ---------------------------------------------------------------------------


class _Ledger:
    def __init__(self) -> None:
        self.emailed: list[str] = []
        self.shipped: list[str] = []
        self.review_queue: list[str] = []


def _build_router(ledger: _Ledger, *, with_default: bool) -> WorkflowDefinition:
    def take_order(ctx: Context) -> dict[str, Any]:
        return {"accepted": True}

    def email(ctx: Context) -> dict[str, Any]:
        ledger.emailed.append(ctx.get("order_id"))
        return {"fulfilment": "email"}

    def ship(ctx: Context) -> dict[str, Any]:
        ledger.shipped.append(ctx.get("order_id"))
        return {"fulfilment": "courier"}

    def review(ctx: Context) -> dict[str, Any]:
        ledger.review_queue.append(ctx.get("order_id"))
        return {"fulfilment": "manual-review"}

    wf = WorkflowDefinition("order-router", version=1)
    wf.add_step(ActivityStep("take-order", take_order))
    wf.add_step(NoOpStep("route"))
    wf.add_step(ActivityStep("email-download", email))
    wf.add_step(ActivityStep("ship-parcel", ship))
    if with_default:
        # Only added on the default build: a step with *no* incoming edge is a root and would
        # run unconditionally, which is a different bug from the one this extension fixes.
        wf.add_step(ActivityStep("hold-for-review", review))
    wf.add_step(NoOpStep("notify-customer"), join=JoinPolicy.ANY)

    wf.connect("take-order", "route")
    arms = [
        ("email-download", KeyEqualsGuard("channel", "digital")),
        ("ship-parcel", KeyEqualsGuard("channel", "courier")),
    ]
    if with_default:
        branch_with_default(wf, "route", arms, "hold-for-review")
        wf.connect("hold-for-review", "notify-customer")
    else:
        wf.branch("route", arms)
    wf.connect("email-download", "notify-customer")
    wf.connect("ship-parcel", "notify-customer")
    return wf.validate()


def main() -> None:
    # --- 1. the hole: an unmatched branch prunes the whole tail, silently -----
    bare_ledger = _Ledger()
    bare = WorkflowEngine(_build_router(bare_ledger, with_default=False), JsonRunStore())
    lost = bare.start("bare-1", {"order_id": "A1", "channel": "carrier-pigeon"})

    assert lost.status is RunStatus.SUCCEEDED, lost.status
    assert lost.step_status["email-download"] is StepStatus.SKIPPED
    assert lost.step_status["ship-parcel"] is StepStatus.SKIPPED
    assert lost.step_status["notify-customer"] is StepStatus.SKIPPED
    assert "hold-for-review" not in lost.step_status
    assert bare_ledger.emailed == [] and bare_ledger.shipped == []
    assert bare_ledger.review_queue == []
    print("no default arm: channel='carrier-pigeon' -> run reports "
          f"{lost.status.name} and notify-customer is "
          f"{lost.step_status['notify-customer'].name}; nothing happened")

    # --- 2. with an else-arm the unmatched order is routed, not dropped -------
    ledger = _Ledger()
    wf = _build_router(ledger, with_default=True)
    engine = WorkflowEngine(wf, JsonRunStore())

    caught = engine.start("run-1", {"order_id": "A1", "channel": "carrier-pigeon"})
    assert caught.status is RunStatus.SUCCEEDED, caught.status
    assert caught.context["fulfilment"] == "manual-review", caught.context
    assert caught.step_status["hold-for-review"] is StepStatus.SUCCEEDED
    assert caught.step_status["email-download"] is StepStatus.SKIPPED
    assert caught.step_status["ship-parcel"] is StepStatus.SKIPPED
    assert caught.step_status["notify-customer"] is StepStatus.SUCCEEDED
    assert ledger.review_queue == ["A1"], ledger.review_queue
    print(f"else-arm:  channel='carrier-pigeon' -> {caught.context['fulfilment']}, "
          f"review queue {ledger.review_queue}")

    # --- 3. the named arms still win when they match -------------------------
    digital = engine.start("run-2", {"order_id": "A2", "channel": "digital"})
    assert digital.context["fulfilment"] == "email", digital.context
    assert digital.step_status["hold-for-review"] is StepStatus.SKIPPED
    assert ledger.emailed == ["A2"], ledger.emailed

    courier = engine.start("run-3", {"order_id": "A3", "channel": "courier"})
    assert courier.context["fulfilment"] == "courier", courier.context
    assert courier.step_status["hold-for-review"] is StepStatus.SKIPPED
    assert ledger.shipped == ["A3"], ledger.shipped
    assert ledger.review_queue == ["A1"], "a matched arm must not also hit the default"
    print(f"named arms:  digital -> {ledger.emailed}, courier -> {ledger.shipped}; "
          f"default stayed {courier.step_status['hold-for-review'].name}")

    # --- 4. exactly one arm is ever live -- that is what makes the ANY-merge safe
    for state in (caught, digital, courier):
        live = [
            n for n in ("email-download", "ship-parcel", "hold-for-review")
            if state.step_status[n] is StepStatus.SUCCEEDED
        ]
        assert len(live) == 1, (state.run_id, live)
    print("mutual exclusion: exactly 1 of 3 arms ran in each of run-1, run-2, run-3")

    # --- 5. the default guard is still declarative, not a Python closure ------
    default_edge = [e for e in wf.incoming("hold-for-review")][0]
    assert default_edge.guard.describe() == (
        "not(channel == 'digital' or channel == 'courier')"
    ), default_edge.guard.describe()
    print(f"still serialisable: hold-for-review guard is \"{default_edge.guard.describe()}\"")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

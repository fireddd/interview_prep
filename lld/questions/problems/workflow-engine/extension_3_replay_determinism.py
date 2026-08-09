"""Extension 3 (Staff) — Replay-deterministic control flow.

`resume` promises at-least-once execution and pushes idempotency onto the step author. That
promise covers *steps*. It says nothing about *edges* — and edges are re-evaluated from scratch on
every wave, including the waves that run after a crash. `PredicateGuard` is documented as "arbitrary
Python", so a guard is free to read a feature flag, a clock, a config service, a row in a database.
The moment it does, the run's control flow becomes a function of the world at evaluation time
rather than a fact about the run.

The demo below makes the consequence concrete. A run consults the shipping channel at two decision
points separated by a step that crashes. Ops flips the channel between the crash and the resume.
The resumed run reserves physical stock on the first decision and emails a licence key on the
second: a half-physical, half-digital order that no reading of the definition permits, ending
`SUCCEEDED` with a green status. Nothing retried, nothing failed, and the saga has no idea anything
is wrong — because compensation walks `completion_order`, and `completion_order` is a faithful
record of a path the graph never had.

**The tension.** Two things the base engine states are both true and mutually incompatible:
`resume` needs no arguments beyond the run id "because everything else is in the store", and guards
may be arbitrary Python. If a guard reads outside the context, the store does *not* contain
everything else, and resume is not resume — it is a second, differently-informed run wearing the
first one's id. You can keep late-binding guards or you can keep durable execution. Not both.

**The resolution.** Nondeterminism is demoted from a *decision* to an *observation*, and
observations are side effects, which the engine already knows how to make durable. A
`RecordedDecision` step samples the outside world exactly once and writes the answer into the
context, where the checkpoint captures it. `DecisionGuard` then reads only that recorded answer —
and *refuses to decide at all* if no answer was recorded, raising rather than silently defaulting.
That last part is what makes this a mechanism rather than a convention: the engine cannot stop you
writing a `PredicateGuard` that reads a socket, but a definition built from `DecisionGuard`s cannot
accidentally acquire one, because an unrecorded guard fails loudly on the first wave that reaches
it, in test, before any card is charged.

**Client contract delta.** Step execution is still at-least-once and steps must still be
idempotent — none of that moves. What changes is a new, stronger guarantee alongside it:

> Control flow is decided once per run. The set of steps a run will execute is a durable fact
> recorded in the checkpoint, not a function re-derived on each wave. A resumed run takes the same
> path the original run was taking, whatever the world has done in the meantime.

And the price, which is real and must be said out loud: **a decision cannot be revised.** A run
pinned to a carrier that was retired ten minutes after the run started will keep routing to that
carrier until it fails on its own and compensates. That is the correct trade. A run that finishes
down the wrong branch is an anomaly a human can find and fix; a run that compensates a path it did
not execute is an anomaly nobody can even describe. Re-deciding mid-run buys freshness and pays for
it with a saga whose inverse does not match its forward — and the inverse is the only thing
standing between a crash and an orphaned charge.

    python3 problems/workflow-engine/extension_3_replay_determinism.py
"""
from __future__ import annotations

from typing import Any, Callable

from solution import (
    ActivityStep,
    Context,
    Guard,
    JoinPolicy,
    JsonRunStore,
    NoOpStep,
    PredicateGuard,
    ProcessCrash,
    RunStatus,
    Step,
    StepStatus,
    WorkflowDefinition,
    WorkflowEngine,
    WorkflowError,
)

_MISSING = object()
_PREFIX = "decision:"


class RecordedDecision(Step):
    """Samples the outside world once and pins the answer into the durable context.

    A subclass of `Step` rather than an `ActivityStep` with a closure, because the *type* is the
    documentation: this is the only node in the graph that is allowed to be nondeterministic, and
    it should be greppable. Its output is an ordinary context key, so the existing checkpoint
    carries it with no engine change at all.

    Note what its own crash semantics are. If the process dies while this step is RUNNING, resume
    resets it to PENDING and re-samples — which is safe precisely because sampling has no side
    effect and no downstream edge has been decided yet. Once it SUCCEEDS it is never re-run, and
    from that instant the run's path is fixed.
    """

    def __init__(self, name: str, key: str, oracle: Callable[[Context], Any]) -> None:
        super().__init__(name)
        self.key = key
        self._oracle = oracle

    def execute(self, ctx: Context) -> dict[str, Any]:
        value = self._oracle(ctx)
        return {_PREFIX + self.key: value}


class DecisionGuard(Guard):
    """Reads a recorded decision, and only a recorded decision.

    Declarative like `KeyEqualsGuard` — it round-trips to a store — but with one extra rule:
    an unrecorded key is an error, not a false. A missing key silently evaluating false is exactly
    how a run quietly prunes half its graph, which is the failure mode this whole extension exists
    to make impossible.
    """

    def __init__(self, key: str, expected: Any) -> None:
        self.key = key
        self.expected = expected

    def allows(self, ctx: Context) -> bool:
        value = ctx.get(_PREFIX + self.key, _MISSING)
        if value is _MISSING:
            raise WorkflowError(
                f"guard on {self.key!r} evaluated before any RecordedDecision wrote it; "
                "control flow would not be replayable"
            )
        return value == self.expected

    def describe(self) -> str:
        return f"recorded {self.key} == {self.expected!r}"


# ---------------------------------------------------------------------------


class _Ledger:
    def __init__(self) -> None:
        self.reserved: list[str] = []
        self.licences: list[str] = []
        self.couriers: list[str] = []


def _build(
    ledger: _Ledger,
    ops_flag: list[str],
    oracle_calls: list[int],
    *,
    recorded: bool,
    crash_armed: list[bool],
) -> WorkflowDefinition:
    """take-order -> [capture] -> route-a -> {stock|licence} -> handoff -> {courier|email} -> notify

    Two decision points, one crash between them. That gap is the entire experiment.
    """

    def take_order(ctx: Context) -> dict[str, Any]:
        return {"accepted": True}

    def reserve_stock(ctx: Context) -> dict[str, Any]:
        ledger.reserved.append(ctx.get("order_id"))
        return {"stock": "reserved"}

    def mint_licence(ctx: Context) -> dict[str, Any]:
        ledger.licences.append(ctx.get("order_id"))
        return {"licence": f"lic-{ctx.get('order_id')}"}

    def handoff(ctx: Context) -> dict[str, Any]:
        if crash_armed[0]:
            crash_armed[0] = False
            raise ProcessCrash("pod evicted between the two decision points")
        return {"handed_off": True}

    def book_courier(ctx: Context) -> dict[str, Any]:
        ledger.couriers.append(ctx.get("order_id"))
        return {"fulfilment": "courier"}

    def email_key(ctx: Context) -> dict[str, Any]:
        return {"fulfilment": "email"}

    def read_ops_flag(ctx: Context) -> str:
        oracle_calls[0] += 1
        return ops_flag[0]

    def guard_for(value: str) -> Guard:
        if recorded:
            return DecisionGuard("channel", value)
        # The base engine's documented escape hatch, used exactly as documented -- and this is
        # the bug. The predicate is late-bound to a mutable flag the store knows nothing about.
        return PredicateGuard(f"ops flag == {value!r}", lambda ctx, v=value: ops_flag[0] == v)

    wf = WorkflowDefinition("split-decision-order", version=1)
    wf.add_step(ActivityStep("take-order", take_order))
    if recorded:
        wf.add_step(RecordedDecision("capture-channel", "channel", read_ops_flag))
    wf.add_step(NoOpStep("route-a"))
    wf.add_step(ActivityStep("reserve-stock", reserve_stock))
    wf.add_step(ActivityStep("mint-licence", mint_licence))
    wf.add_step(ActivityStep("handoff", handoff), join=JoinPolicy.ANY)
    wf.add_step(ActivityStep("book-courier", book_courier))
    wf.add_step(ActivityStep("email-key", email_key))
    wf.add_step(NoOpStep("notify"), join=JoinPolicy.ANY)

    if recorded:
        wf.connect("take-order", "capture-channel")
        wf.connect("capture-channel", "route-a")
    else:
        wf.connect("take-order", "route-a")
    wf.branch("route-a", [
        ("reserve-stock", guard_for("courier")),
        ("mint-licence", guard_for("digital")),
    ])
    wf.connect("reserve-stock", "handoff")
    wf.connect("mint-licence", "handoff")
    wf.branch("handoff", [
        ("book-courier", guard_for("courier")),
        ("email-key", guard_for("digital")),
    ])
    wf.connect("book-courier", "notify")
    wf.connect("email-key", "notify")
    return wf.validate()


def _crash_then_resume(wf: WorkflowDefinition, run_id: str, inputs: dict[str, Any],
                       flag: list[str], flip_to: str) -> tuple[Any, Any]:
    store = JsonRunStore()
    engine = WorkflowEngine(wf, store, sleep=lambda _: None)
    try:
        engine.start(run_id, inputs)
        raise AssertionError("the crash should have escaped the engine")
    except ProcessCrash:
        pass
    checkpoint = store.load(run_id)
    flag[0] = flip_to  # ops changes the world while the run is dead
    revived = WorkflowEngine(wf, store, sleep=lambda _: None).resume(run_id)
    return checkpoint, revived


def main() -> None:
    # --- 1. late-bound guards: the resumed run takes a path the graph forbids --
    flag = ["courier"]
    calls = [0]
    broken_ledger = _Ledger()
    broken = _build(broken_ledger, flag, calls, recorded=False, crash_armed=[True])
    checkpoint, revived = _crash_then_resume(
        broken, "live-1", {"order_id": "A1"}, flag, flip_to="digital"
    )

    assert checkpoint.step_status["reserve-stock"] is StepStatus.SUCCEEDED
    assert checkpoint.step_status["mint-licence"] is StepStatus.SKIPPED
    assert checkpoint.step_status["handoff"] is StepStatus.RUNNING
    print(f"live guards, before the crash: courier arm taken "
          f"(reserve-stock {checkpoint.step_status['reserve-stock'].name}, "
          f"mint-licence {checkpoint.step_status['mint-licence'].name})")

    # A green run that did half of each branch.
    assert revived.status is RunStatus.SUCCEEDED, revived.status
    assert revived.step_status["reserve-stock"] is StepStatus.SUCCEEDED
    assert revived.step_status["book-courier"] is StepStatus.SKIPPED
    assert revived.step_status["email-key"] is StepStatus.SUCCEEDED
    assert broken_ledger.reserved == ["A1"], broken_ledger.reserved
    assert broken_ledger.couriers == [], broken_ledger.couriers
    assert revived.context["fulfilment"] == "email", revived.context
    print(f"live guards, after the resume: run is {revived.status.name} -- but it reserved "
          f"physical stock {broken_ledger.reserved} and then fulfilled by "
          f"{revived.context['fulfilment']}, booking {broken_ledger.couriers} couriers")
    print("  no step failed, so the saga never ran; the incoherence is invisible to the engine")

    # --- 2. recorded decisions: the same crash, the same flip, one path --------
    flag2 = ["courier"]
    calls2 = [0]
    ledger2 = _Ledger()
    fixed = _build(ledger2, flag2, calls2, recorded=True, crash_armed=[True])
    checkpoint2, revived2 = _crash_then_resume(
        fixed, "rec-1", {"order_id": "A2"}, flag2, flip_to="digital"
    )

    # The pin is on disk, not in a live object -- that is the whole claim.
    assert checkpoint2.context["decision:channel"] == "courier", checkpoint2.context
    assert flag2[0] == "digital", "ops really did change the world"
    assert revived2.status is RunStatus.SUCCEEDED, revived2.status
    assert revived2.step_status["reserve-stock"] is StepStatus.SUCCEEDED
    assert revived2.step_status["mint-licence"] is StepStatus.SKIPPED
    assert revived2.step_status["book-courier"] is StepStatus.SUCCEEDED
    assert revived2.step_status["email-key"] is StepStatus.SKIPPED
    assert revived2.context["fulfilment"] == "courier", revived2.context
    assert ledger2.reserved == ["A2"] and ledger2.couriers == ["A2"], (
        ledger2.reserved, ledger2.couriers
    )
    assert ledger2.licences == [], ledger2.licences
    # Sampled once, across two decision points and a process death.
    assert calls2[0] == 1, f"the oracle must be consulted exactly once, was {calls2[0]}"
    print(f"recorded decision: checkpoint pinned channel={checkpoint2.context['decision:channel']!r} "
          f"while the flag says {flag2[0]!r}")
    print(f"  resumed run stayed on one path: stock {ledger2.reserved}, courier {ledger2.couriers}, "
          f"licences {ledger2.licences}; oracle read {calls2[0]}x")

    # --- 3. the price: a pinned run cannot be revised, a new run picks up ------
    fresh = WorkflowEngine(fixed, JsonRunStore(), sleep=lambda _: None)
    after = fresh.start("rec-2", {"order_id": "A3"})
    assert after.context["decision:channel"] == "digital", after.context
    assert after.context["fulfilment"] == "email", after.context
    assert ledger2.licences == ["A3"], ledger2.licences
    assert calls2[0] == 2, calls2
    print(f"scope of the pin: run rec-2 started after the flip reads "
          f"{after.context['decision:channel']!r} -- freshness is per run, not per wave")

    # --- 4. mechanism, not convention: an unrecorded guard refuses to decide ---
    bad = WorkflowDefinition("unrecorded", version=1)
    bad.add_step(ActivityStep("start", lambda ctx: {}))
    bad.add_step(ActivityStep("arm", lambda ctx: {}))
    bad.connect("start", "arm", DecisionGuard("channel", "courier"))
    bad.validate()
    try:
        WorkflowEngine(bad, JsonRunStore(), sleep=lambda _: None).start("bad-1", {})
        raise AssertionError("an unrecorded decision must not silently evaluate false")
    except WorkflowError as exc:
        assert "control flow would not be replayable" in str(exc), exc
        print(f"enforcement: {exc}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

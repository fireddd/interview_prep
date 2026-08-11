"""Extension 2 (Senior) — Dynamic fan-out: one step that expands into N at run time.

An order splits across however many warehouses happen to hold its lines. That number is not known
when the definition is built, so it cannot be a fork in the DAG — a fork is static, and
`validate()` only means something because the topology is fixed. The answer the README points at is
a map node: **the definition stays static and the run state grows.**

`MapStep` is a `Step` like any other, so `validate()`, readiness, checkpointing and the outer saga
all work on it unchanged. What it adds is an *inner* execution and an *inner* saga, and both exist
for reasons the base engine forces on you:

1. **Shards must not write the shared `Context`.** The engine's rule that forked branches write
   disjoint keys is a convention it cannot enforce — and with a shard count decided at run time,
   a convention is not good enough. So shards *return* values, and `MapStep` merges them under a
   single namespace in **one** `Context.update` call. The disjoint-key rule stops being a rule and
   becomes a shape: children physically cannot collide, because children never touch the context.

2. **A failed map step is never compensated by the engine.** The outer saga walks
   `completion_order`, which only contains steps that SUCCEEDED. If shard 3 of 6 fails, the map
   step reports FAILED and the outer engine will roll back the steps *before* it — but the three
   shards that already booked a courier are invisible to it. So `MapStep` must unwind its own
   successful shards, in reverse shard-completion order, before it raises. That is the same
   reverse-completion-order argument the engine makes one level up, and it is why fan-out is a
   Senior question rather than a loop.

Shard-level retry is the obvious next seam and is deliberately not here: `RetryPolicy` is per
`Step`, and pushing it per shard is a second design decision that deserves its own conversation.

Client contract delta: `MapStep` is an ordinary step, so `start`/`resume`/`validate` are unchanged.
Two *new* promises are made to the caller, and both are narrower than they look:
  - After a successful map, `context[namespace]` is a dict keyed by shard index **as a string**
    (JSON has no integer keys — the checkpoint round trip is what forces this), and
    `context[namespace + ":order"]` is the order shards actually finished.
  - A map step is atomic *from the outside*: it either merges every shard's output or merges
    nothing and has undone every shard it ran. It is **not** atomic from the outside if a shard's
    own compensation fails — that surfaces as a `MapCompensationError` naming the shards that need
    a human, exactly as the engine surfaces a failed compensation at the run level.

    python3 problems/workflow-engine/extension_2_dynamic_fanout.py
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from solution import (
    ActivityStep,
    Context,
    JsonRunStore,
    RunStatus,
    SequentialExecutor,
    Step,
    StepExecutor,
    StepOutcome,
    StepStatus,
    ThreadPoolExecutorStrategy,
    WorkflowDefinition,
    WorkflowEngine,
    WorkflowError,
)


class MapCompensationError(WorkflowError):
    """A shard's inverse threw. Its side effect is still live and needs a human."""


class MapStep(Step):
    """Expands at run time into one child execution per element of a context list.

    `over` names the context key holding the collection; `namespace` names the key the merged
    results land under. Both are plain strings so the whole thing survives the JSON checkpoint.
    """

    def __init__(
        self,
        name: str,
        *,
        over: str,
        namespace: str,
        action: Callable[[Context, Any], Any],
        undo: Callable[[Context, Any, Any], None] | None = None,
        executor: StepExecutor | None = None,
    ) -> None:
        super().__init__(name)
        self._over = over
        self._ns = namespace
        self._action = action
        self._undo = undo
        self._executor = executor or SequentialExecutor()

    # -- forward ----------------------------------------------------------
    def execute(self, ctx: Context) -> dict[str, Any]:
        items = list(ctx.get(self._over) or [])
        results: dict[str, Any] = {}
        order: list[str] = []
        errors: list[str] = []
        lock = threading.Lock()

        def make(index: int, item: Any) -> Callable[[], StepOutcome]:
            shard = f"{self.name}[{index}]"

            def job() -> StepOutcome:
                try:
                    value = self._action(ctx, item)
                except Exception as exc:  # noqa: BLE001 - the map step is the boundary
                    with lock:
                        errors.append(f"{shard}: {exc}")
                    return StepOutcome(shard, StepStatus.FAILED, 1, {}, str(exc))
                # The only shared mutation, and it is under our own lock -- not the context's.
                with lock:
                    results[str(index)] = value
                    order.append(str(index))
                return StepOutcome(shard, StepStatus.SUCCEEDED, 1, {})

            return job

        self._executor.run_wave([make(i, item) for i, item in enumerate(items)])

        if errors:
            # The engine will mark this step FAILED, and a FAILED step never reaches the outer
            # compensation sweep. Whatever these shards did is ours to undo, right now.
            self._undo_shards(ctx, items, results, order)
            raise WorkflowError(f"{len(errors)} of {len(items)} shards failed: {'; '.join(errors)}")

        # One update, so the merge is atomic with respect to anything else touching the context.
        return {self._ns: results, f"{self._ns}:order": order}

    # -- inverse ----------------------------------------------------------
    def compensate(self, ctx: Context) -> None:
        """Called by the outer saga when a *later* step fails. Reads the shard record back out of
        the context, which is what makes this work after a resume in a different process."""
        items = list(ctx.get(self._over) or [])
        results = dict(ctx.get(self._ns) or {})
        order = list(ctx.get(f"{self._ns}:order") or [])
        self._undo_shards(ctx, items, results, order)

    def _undo_shards(
        self, ctx: Context, items: list[Any], results: dict[str, Any], order: list[str]
    ) -> None:
        if self._undo is None:
            return
        problems: list[str] = []
        for key in reversed(order):
            try:
                self._undo(ctx, items[int(key)], results[key])
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{self.name}[{key}]: {exc}")
        if problems:
            raise MapCompensationError("; ".join(problems))

    @property
    def compensatable(self) -> bool:
        return self._undo is not None


# ---------------------------------------------------------------------------


class _Couriers:
    """Stands in for the booking system, so shard compensation is observable."""

    def __init__(self, *, barrier: threading.Barrier | None = None, fail_on: str = "") -> None:
        self._lock = threading.Lock()
        self._barrier = barrier
        self._fail_on = fail_on
        self.booked: list[str] = []
        self.cancelled: list[str] = []
        self.booking_order: list[str] = []

    def book(self, ctx: Context, leg: dict[str, Any]) -> dict[str, Any]:
        if self._barrier is not None:
            self._barrier.wait(timeout=10)  # force every shard to finish at the same instant
        if leg["warehouse"] == self._fail_on:
            raise ConnectionError(f"{leg['warehouse']} booking API refused")
        with self._lock:
            self.booked.append(leg["warehouse"])
            self.booking_order.append(leg["warehouse"])
        return {"warehouse": leg["warehouse"], "tracking": f"trk-{leg['warehouse']}"}

    def cancel(self, ctx: Context, leg: dict[str, Any], result: dict[str, Any]) -> None:
        with self._lock:
            if result["warehouse"] in self.booked:
                self.booked.remove(result["warehouse"])
            self.cancelled.append(result["warehouse"])


def _build(couriers: _Couriers, executor: StepExecutor, *, then_fail: bool) -> WorkflowDefinition:
    def reserve(ctx: Context) -> dict[str, Any]:
        return {"reservation": f"res-{ctx.get('order_id')}"}

    def release(ctx: Context) -> None:
        ctx.update({"reservation_released": True})

    def invoice(ctx: Context) -> dict[str, Any]:
        if then_fail:
            raise RuntimeError("billing system rejected the order")
        return {"invoiced": True}

    wf = WorkflowDefinition("split-shipment", version=1)
    wf.add_step(ActivityStep("reserve-stock", reserve, release))
    wf.add_step(
        MapStep(
            "book-legs",
            over="legs",
            namespace="shipments",
            action=couriers.book,
            undo=couriers.cancel,
            executor=executor,
        )
    )
    wf.add_step(ActivityStep("invoice", invoice))
    wf.connect("reserve-stock", "book-legs")
    wf.connect("book-legs", "invoice")
    return wf.validate()


def _legs(*names: str) -> list[dict[str, Any]]:
    return [{"warehouse": n} for n in names]


def main() -> None:
    houses = ("LON", "MAN", "GLA", "BRS", "LDS", "EDI", "CDF", "BEL")

    # --- 1. eight shards finishing simultaneously: every result survives ------
    barrier = threading.Barrier(len(houses))
    couriers = _Couriers(barrier=barrier)
    pool = ThreadPoolExecutorStrategy(max_workers=len(houses))
    engine = WorkflowEngine(_build(couriers, pool, then_fail=False), JsonRunStore())

    state = engine.start("run-1", {"order_id": "A1", "legs": _legs(*houses)})
    assert state.status is RunStatus.SUCCEEDED, state.status
    shipments = state.context["shipments"]
    assert shipments == {
        str(i): {"warehouse": h, "tracking": f"trk-{h}"} for i, h in enumerate(houses)
    }, shipments
    assert sorted(couriers.booked) == sorted(houses), couriers.booked
    assert sorted(state.context["shipments:order"], key=int) == [str(i) for i in range(8)]
    print(f"fan-out: 1 definition step -> {len(shipments)} shards, all merged; "
          f"finish order was {'/'.join(state.context['shipments:order'])}")
    assert state.step_status["book-legs"] is StepStatus.SUCCEEDED
    assert state.completion_order == ["reserve-stock", "book-legs", "invoice"], \
        state.completion_order
    print(f"  the DAG still has {len(state.step_status)} steps: "
          f"{', '.join(state.completion_order)}")

    # --- 2. a shard fails: the map step unwinds its own successful shards -----
    #     ...because the engine never compensates a step it marked FAILED.
    barrier2 = threading.Barrier(6)
    dropping = _Couriers(barrier=barrier2, fail_on="GLA")
    pool2 = ThreadPoolExecutorStrategy(max_workers=6)
    engine2 = WorkflowEngine(_build(dropping, pool2, then_fail=False), JsonRunStore())

    failed = engine2.start("run-2", {"order_id": "A2", "legs": _legs(*houses[:6])})
    assert failed.status is RunStatus.COMPENSATED, failed.status
    assert failed.step_status["book-legs"] is StepStatus.FAILED
    assert failed.step_status["reserve-stock"] is StepStatus.COMPENSATED
    assert "1 of 6 shards failed" in (failed.error or ""), failed.error
    assert dropping.booked == [], f"5 shards booked, all must be cancelled: {dropping.booked}"
    # The hard part: inner rollback is reverse *completion* order, not reverse index order.
    assert dropping.cancelled == list(reversed(dropping.booking_order)), (
        dropping.cancelled, dropping.booking_order
    )
    assert len(dropping.cancelled) == 5, dropping.cancelled
    assert "shipments" not in failed.context, "a failed map must merge nothing"
    print(f"shard failure: booked {'/'.join(dropping.booking_order)} then cancelled "
          f"{'/'.join(dropping.cancelled)} (exact reverse), outer run {failed.status.name}")

    # --- 3. a *later* step fails: the outer saga compensates the whole map ----
    late = _Couriers()
    engine3 = WorkflowEngine(_build(late, SequentialExecutor(), then_fail=True), JsonRunStore())
    rolled = engine3.start("run-3", {"order_id": "A3", "legs": _legs("LON", "MAN", "GLA")})
    assert rolled.status is RunStatus.COMPENSATED, rolled.status
    assert rolled.step_status["book-legs"] is StepStatus.COMPENSATED
    assert late.booked == [], late.booked
    assert late.cancelled == ["GLA", "MAN", "LON"], late.cancelled
    print(f"late failure: outer saga called MapStep.compensate -> cancelled "
          f"{'/'.join(late.cancelled)}")

    # --- 4. the shard record is durable, which is why (3) works after a resume -
    reloaded = JsonRunStore()
    reloaded.save(state)
    assert reloaded.load("run-1").context["shipments"] == shipments
    assert list(reloaded.load("run-1").context["shipments"]) == [str(i) for i in range(8)], \
        "JSON has no integer keys -- shard indices are strings on purpose"
    print("durability: 8 shard results round-tripped through JSON with string keys intact")

    pool.shutdown()
    pool2.shutdown()
    print("\nextension 2 ok")


if __name__ == "__main__":
    main()

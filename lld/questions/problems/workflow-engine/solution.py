"""Workflow Engine — a DAG of steps with branching, fork/join, retries and saga compensation.

Central abstraction: `WorkflowDefinition` is an immutable DAG of `Step` nodes joined by guarded
`Edge`s; `WorkflowEngine` drives a mutable `RunState` across it, checkpointing to a `RunStore`
after every step so a run that dies mid-flight resumes exactly where it stopped.

Patterns: Strategy (RetryPolicy, StepExecutor, Guard), Command (Step.execute/compensate as a
saga pair), Memento (RunState snapshots in a RunStore), Builder (WorkflowDefinition assembly),
Template Method (Step.run wrapping execute with retry accounting).
"""

from __future__ import annotations

import json
import threading
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class WorkflowError(Exception):
    """Base class for every failure this engine raises."""


class CycleError(WorkflowError):
    """The definition is not a DAG. Raised at build time, never at run time."""


class UnknownStepError(WorkflowError):
    """An edge referenced a step name that was never registered."""


class RunNotFoundError(WorkflowError):
    """Resume was asked for a run id the store has never seen."""


class ProcessCrash(BaseException):
    """Simulated process death. Deliberately a BaseException so the engine does NOT catch it.

    The whole point of durable execution is that the engine cannot be relied on to clean up after
    a crash — the crash happens *to* the engine. Modelling it as an uncatchable escape is the only
    honest way to test that the checkpoint on disk is sufficient to resume.
    """


# ---------------------------------------------------------------------------
# Closed sets
# ---------------------------------------------------------------------------


class StepStatus(Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"       # a guard on every incoming edge evaluated false
    COMPENSATED = "COMPENSATED"

    @property
    def is_terminal(self) -> bool:
        return self in _TERMINAL_STEP


_TERMINAL_STEP = frozenset(
    {StepStatus.SUCCEEDED, StepStatus.FAILED, StepStatus.SKIPPED, StepStatus.COMPENSATED}
)


class RunStatus(Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    COMPENSATING = "COMPENSATING"
    COMPENSATED = "COMPENSATED"


class JoinPolicy(Enum):
    """How a node with several incoming edges decides to fire.

    ALL is a join after a fork: every upstream branch must have actually run. ANY is a merge after
    a conditional branch: exactly one of the mutually exclusive arms will be active, so waiting for
    all of them would deadlock the run forever.
    """

    ALL = "ALL"
    ANY = "ANY"


# ---------------------------------------------------------------------------
# Context — the payload threaded through the whole run
# ---------------------------------------------------------------------------


class Context:
    """A JSON-serialisable key/value bag shared by every step in a run.

    Kept deliberately dumb: steps read inputs and write outputs, and the engine snapshots the
    whole thing. The lock matters because a parallel fork runs two steps against this object at
    the same time; the constraint the design imposes is that parallel branches write *disjoint*
    keys, and `update` is atomic so a lost update cannot silently corrupt one that does.
    """

    __slots__ = ("_data", "_lock")

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        self._data: dict[str, Any] = dict(data or {})
        self._lock = threading.Lock()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._data.update(values)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def __repr__(self) -> str:
        return f"Context({self.as_dict()!r})"


# ---------------------------------------------------------------------------
# Steps — the Command half of the saga
# ---------------------------------------------------------------------------


class Step(ABC):
    """One unit of work plus its inverse.

    `execute` returns a dict merged into the context. `compensate` undoes a *previously
    successful* execution and must be idempotent, because the engine may crash between running it
    and recording that it ran.
    """

    def __init__(self, name: str, retry: RetryPolicy | None = None) -> None:
        self.name = name
        self.retry = retry or NoRetryPolicy()

    @abstractmethod
    def execute(self, ctx: Context) -> dict[str, Any]:
        """Do the work. Raise to fail."""

    def compensate(self, ctx: Context) -> None:
        """Undo the work. Default is a no-op: reads and pure computation need no rollback."""

    @property
    def compensatable(self) -> bool:
        return type(self).compensate is not Step.compensate

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name!r})"


class ActivityStep(Step):
    """Wraps a plain callable pair, so most steps need no subclass at all."""

    def __init__(
        self,
        name: str,
        action: Callable[[Context], dict[str, Any] | None],
        undo: Callable[[Context], None] | None = None,
        retry: RetryPolicy | None = None,
    ) -> None:
        super().__init__(name, retry)
        self._action = action
        self._undo = undo

    def execute(self, ctx: Context) -> dict[str, Any]:
        return self._action(ctx) or {}

    def compensate(self, ctx: Context) -> None:
        if self._undo is not None:
            self._undo(ctx)

    @property
    def compensatable(self) -> bool:
        return self._undo is not None


class NoOpStep(Step):
    """A structural node: fan-in point, fan-out point, or a named marker in the graph."""

    def execute(self, ctx: Context) -> dict[str, Any]:
        return {}


# ---------------------------------------------------------------------------
# Guards — Strategy on edges, which is what makes the DAG conditional
# ---------------------------------------------------------------------------


class Guard(ABC):
    """Decides whether an edge is live for this particular run."""

    @abstractmethod
    def allows(self, ctx: Context) -> bool: ...

    @abstractmethod
    def describe(self) -> str: ...


class AlwaysGuard(Guard):
    def allows(self, ctx: Context) -> bool:
        return True

    def describe(self) -> str:
        return "always"


class KeyEqualsGuard(Guard):
    """The declarative form: a JSON-expressible condition that survives a round trip to a store."""

    def __init__(self, key: str, expected: Any) -> None:
        self.key = key
        self.expected = expected

    def allows(self, ctx: Context) -> bool:
        return ctx.get(self.key) == self.expected

    def describe(self) -> str:
        return f"{self.key} == {self.expected!r}"


class PredicateGuard(Guard):
    """The escape hatch: arbitrary Python, at the cost of not being serialisable."""

    def __init__(self, label: str, predicate: Callable[[Context], bool]) -> None:
        self.label = label
        self._predicate = predicate

    def allows(self, ctx: Context) -> bool:
        return bool(self._predicate(ctx))

    def describe(self) -> str:
        return self.label


ALWAYS = AlwaysGuard()


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    guard: Guard = ALWAYS


# ---------------------------------------------------------------------------
# Retry policies — Strategy
# ---------------------------------------------------------------------------


class RetryPolicy(ABC):
    """Given the attempt number that just failed, how long to wait — or None to give up."""

    @abstractmethod
    def delay_before(self, attempt: int) -> float | None: ...

    @property
    @abstractmethod
    def max_attempts(self) -> int: ...


class NoRetryPolicy(RetryPolicy):
    def delay_before(self, attempt: int) -> float | None:
        return None

    @property
    def max_attempts(self) -> int:
        return 1


class FixedDelayRetryPolicy(RetryPolicy):
    def __init__(self, attempts: int, delay: float) -> None:
        if attempts < 1:
            raise WorkflowError("attempts must be >= 1")
        self._attempts = attempts
        self._delay = delay

    def delay_before(self, attempt: int) -> float | None:
        return self._delay if attempt < self._attempts else None

    @property
    def max_attempts(self) -> int:
        return self._attempts


class ExponentialBackoffRetryPolicy(RetryPolicy):
    """Doubling backoff with a ceiling. Jitter is intentionally omitted so runs stay reproducible;
    in production you want it, and you inject the RNG for the same reason you inject the clock."""

    def __init__(self, attempts: int, base: float = 0.05, cap: float = 1.0) -> None:
        if attempts < 1:
            raise WorkflowError("attempts must be >= 1")
        self._attempts = attempts
        self._base = base
        self._cap = cap

    def delay_before(self, attempt: int) -> float | None:
        if attempt >= self._attempts:
            return None
        return min(self._cap, self._base * (2 ** (attempt - 1)))

    @property
    def max_attempts(self) -> int:
        return self._attempts


# ---------------------------------------------------------------------------
# Executors — Strategy on how a wave of ready steps is dispatched
# ---------------------------------------------------------------------------


class StepExecutor(ABC):
    """Runs one wave of independent steps. The engine never assumes an ordering within a wave."""

    @abstractmethod
    def run_wave(self, jobs: Sequence[Callable[[], "StepOutcome"]]) -> list["StepOutcome"]: ...

    def shutdown(self) -> None:
        """Release resources. Idempotent."""


class SequentialExecutor(StepExecutor):
    """Deterministic, debuggable, and the right default when steps are cheap."""

    def run_wave(self, jobs: Sequence[Callable[[], "StepOutcome"]]) -> list["StepOutcome"]:
        return [job() for job in jobs]


class ThreadPoolExecutorStrategy(StepExecutor):
    """Real parallelism for a fork. Correct here because forked branches are independent by
    construction and the only shared mutable state — the Context — is internally locked."""

    def __init__(self, max_workers: int = 4) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="wf")

    def run_wave(self, jobs: Sequence[Callable[[], "StepOutcome"]]) -> list["StepOutcome"]:
        futures = [self._pool.submit(job) for job in jobs]
        return [f.result() for f in futures]

    def shutdown(self) -> None:
        self._pool.shutdown(wait=True)


@dataclass(frozen=True, slots=True)
class StepOutcome:
    step: str
    status: StepStatus
    attempts: int
    output: dict[str, Any]
    error: str | None = None


# ---------------------------------------------------------------------------
# Definition — the DAG, validated once at build time
# ---------------------------------------------------------------------------


class WorkflowDefinition:
    """Immutable once `validate()` has run. Built with a small fluent API.

    Topology is checked here rather than at run time on purpose: a cycle is a programming error,
    and discovering it halfway through a production run — after side effects have happened — is
    the worst possible moment.
    """

    def __init__(self, name: str, version: int = 1) -> None:
        self.name = name
        self.version = version
        self._steps: dict[str, Step] = {}
        self._joins: dict[str, JoinPolicy] = {}
        self._edges: list[Edge] = []
        self._order: list[str] = []

    # -- building ----------------------------------------------------------
    def add_step(self, step: Step, join: JoinPolicy = JoinPolicy.ALL) -> "WorkflowDefinition":
        if step.name in self._steps:
            raise WorkflowError(f"duplicate step name {step.name!r}")
        self._steps[step.name] = step
        self._joins[step.name] = join
        return self

    def connect(self, source: str, target: str, guard: Guard = ALWAYS) -> "WorkflowDefinition":
        for name in (source, target):
            if name not in self._steps:
                raise UnknownStepError(f"no such step: {name!r}")
        self._edges.append(Edge(source, target, guard))
        return self

    def branch(self, source: str, arms: Iterable[tuple[str, Guard]]) -> "WorkflowDefinition":
        """Sugar for a conditional fan-out; each arm carries its own guard."""
        for target, guard in arms:
            self.connect(source, target, guard)
        return self

    def validate(self) -> "WorkflowDefinition":
        """Kahn's algorithm: it both proves acyclicity and caches a topological order."""
        indegree = {name: 0 for name in self._steps}
        for edge in self._edges:
            indegree[edge.target] += 1
        ready = sorted(n for n, d in indegree.items() if d == 0)
        order: list[str] = []
        while ready:
            node = ready.pop(0)
            order.append(node)
            for nxt in sorted(e.target for e in self._edges if e.source == node):
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    ready.append(nxt)
            ready.sort()
        if len(order) != len(self._steps):
            stuck = sorted(set(self._steps) - set(order))
            raise CycleError(f"workflow {self.name!r} is cyclic; steps in the cycle: {stuck}")
        if not order:
            raise WorkflowError("a workflow needs at least one step")
        self._order = order
        return self

    # -- reading -----------------------------------------------------------
    @property
    def step_names(self) -> list[str]:
        return list(self._order or self._steps)

    def step(self, name: str) -> Step:
        try:
            return self._steps[name]
        except KeyError:
            raise UnknownStepError(name) from None

    def join_policy(self, name: str) -> JoinPolicy:
        return self._joins[name]

    def incoming(self, name: str) -> list[Edge]:
        return [e for e in self._edges if e.target == name]

    def topological_index(self, name: str) -> int:
        return self._order.index(name)


# ---------------------------------------------------------------------------
# Durable state — Memento, and the reason this is an *engine* not a for-loop
# ---------------------------------------------------------------------------


@dataclass
class RunState:
    """Everything needed to reconstruct a run from nothing. Must stay JSON-round-trippable."""

    run_id: str
    workflow: str
    version: int
    status: RunStatus = RunStatus.PENDING
    step_status: dict[str, StepStatus] = field(default_factory=dict)
    attempts: dict[str, int] = field(default_factory=dict)
    completion_order: list[str] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_json(self) -> str:
        return json.dumps(
            {
                "run_id": self.run_id,
                "workflow": self.workflow,
                "version": self.version,
                "status": self.status.value,
                "step_status": {k: v.value for k, v in self.step_status.items()},
                "attempts": self.attempts,
                "completion_order": self.completion_order,
                "context": self.context,
                "error": self.error,
            },
            sort_keys=True,
        )

    @staticmethod
    def from_json(blob: str) -> "RunState":
        raw = json.loads(blob)
        return RunState(
            run_id=raw["run_id"],
            workflow=raw["workflow"],
            version=raw["version"],
            status=RunStatus(raw["status"]),
            step_status={k: StepStatus(v) for k, v in raw["step_status"].items()},
            attempts=dict(raw["attempts"]),
            completion_order=list(raw["completion_order"]),
            context=dict(raw["context"]),
            error=raw["error"],
        )


class RunStore(ABC):
    """Where checkpoints live. Two implementations so the durability story is a swap, not a
    rewrite: one keeps objects, one keeps bytes."""

    @abstractmethod
    def save(self, state: RunState) -> None: ...

    @abstractmethod
    def load(self, run_id: str) -> RunState: ...

    @abstractmethod
    def exists(self, run_id: str) -> bool: ...


class InMemoryRunStore(RunStore):
    """Fast, and a lie: it shares object identity with the engine, so it cannot catch a state
    object that is not actually serialisable. Fine for tests, wrong for confidence."""

    def __init__(self) -> None:
        self._runs: dict[str, RunState] = {}
        self._lock = threading.Lock()
        self.writes = 0

    def save(self, state: RunState) -> None:
        with self._lock:
            self._runs[state.run_id] = state
            self.writes += 1

    def load(self, run_id: str) -> RunState:
        with self._lock:
            if run_id not in self._runs:
                raise RunNotFoundError(run_id)
            return self._runs[run_id]

    def exists(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._runs


class JsonRunStore(RunStore):
    """Serialises on every write, exactly as a database-backed store would. Slower, and it fails
    loudly the moment somebody puts a non-JSON value in the context — which is the point."""

    def __init__(self) -> None:
        self._blobs: dict[str, str] = {}
        self._lock = threading.Lock()
        self.writes = 0

    def save(self, state: RunState) -> None:
        blob = state.to_json()
        with self._lock:
            self._blobs[state.run_id] = blob
            self.writes += 1

    def load(self, run_id: str) -> RunState:
        with self._lock:
            if run_id not in self._blobs:
                raise RunNotFoundError(run_id)
            return RunState.from_json(self._blobs[run_id])

    def exists(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._blobs


# ---------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------


class WorkflowEngine:
    """Drives a definition over a run state, wave by wave.

    The loop is: compute the set of steps whose incoming edges are all *decided*, dispatch that
    wave through the executor, fold the results back into the state, checkpoint, repeat. A step
    with no live incoming edge is SKIPPED, and skipping propagates, which is how a conditional
    branch prunes an entire subgraph without any special casing.
    """

    def __init__(
        self,
        definition: WorkflowDefinition,
        store: RunStore,
        executor: StepExecutor | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._def = definition
        self._store = store
        self._executor = executor or SequentialExecutor()
        self._sleep = sleep

    # -- public API --------------------------------------------------------
    def start(self, run_id: str, inputs: dict[str, Any] | None = None) -> RunState:
        if self._store.exists(run_id):
            raise WorkflowError(f"run {run_id!r} already exists; call resume()")
        state = RunState(
            run_id=run_id,
            workflow=self._def.name,
            version=self._def.version,
            status=RunStatus.RUNNING,
            step_status={name: StepStatus.PENDING for name in self._def.step_names},
            attempts={name: 0 for name in self._def.step_names},
            context=dict(inputs or {}),
        )
        self._store.save(state)
        return self._drive(state)

    def resume(self, run_id: str) -> RunState:
        """The durable-execution payoff: no arguments beyond the id, because everything else is
        in the store. Any step left RUNNING by a crash is reset to PENDING and retried — which is
        why steps must be idempotent, and why that requirement is stated in `Step`'s docstring."""
        state = self._store.load(run_id)
        if state.status in (RunStatus.SUCCEEDED, RunStatus.COMPENSATED, RunStatus.FAILED):
            return state
        for name, status in list(state.step_status.items()):
            if status is StepStatus.RUNNING:
                state.step_status[name] = StepStatus.PENDING
        state.status = RunStatus.RUNNING
        self._store.save(state)
        return self._drive(state)

    # -- the loop ----------------------------------------------------------
    def _drive(self, state: RunState) -> RunState:
        ctx = Context(state.context)
        while True:
            ready = self._ready_steps(state)
            if not ready:
                break
            skipped = [n for n in ready if not self._has_live_input(state, ctx, n)]
            runnable = [n for n in ready if n not in skipped]
            for name in skipped:
                state.step_status[name] = StepStatus.SKIPPED
            if skipped:
                self._checkpoint(state, ctx)
            if not runnable:
                continue

            for name in runnable:
                state.step_status[name] = StepStatus.RUNNING
            self._checkpoint(state, ctx)

            jobs = [self._make_job(name, ctx) for name in runnable]
            outcomes = self._executor.run_wave(jobs)

            failure: StepOutcome | None = None
            for outcome in sorted(outcomes, key=lambda o: self._def.topological_index(o.step)):
                state.attempts[outcome.step] = outcome.attempts
                state.step_status[outcome.step] = outcome.status
                if outcome.status is StepStatus.SUCCEEDED:
                    ctx.update(outcome.output)
                    state.completion_order.append(outcome.step)
                elif failure is None:
                    failure = outcome
            self._checkpoint(state, ctx)

            if failure is not None:
                state.error = f"{failure.step}: {failure.error}"
                return self._compensate(state, ctx)

        state.status = RunStatus.SUCCEEDED
        self._checkpoint(state, ctx)
        return state

    def _make_job(self, name: str, ctx: Context) -> Callable[[], StepOutcome]:
        step = self._def.step(name)

        def job() -> StepOutcome:
            attempt = 0
            while True:
                attempt += 1
                try:
                    output = step.execute(ctx)
                    return StepOutcome(name, StepStatus.SUCCEEDED, attempt, output or {})
                except ProcessCrash:
                    raise  # never retry a crash; it is not a business failure
                except Exception as exc:  # noqa: BLE001 - the engine is the boundary
                    delay = step.retry.delay_before(attempt)
                    if delay is None:
                        return StepOutcome(name, StepStatus.FAILED, attempt, {}, str(exc))
                    self._sleep(delay)

        return job

    def _compensate(self, state: RunState, ctx: Context) -> RunState:
        """Saga rollback: undo successful steps in reverse completion order.

        Reverse *completion* order, not reverse topological order — with a parallel fork the two
        differ, and the only ordering that is definitely safe is the inverse of what actually
        happened. Compensation failures are collected, not raised: giving up halfway leaves more
        garbage behind than finishing the sweep does.
        """
        state.status = RunStatus.COMPENSATING
        self._checkpoint(state, ctx)
        problems: list[str] = []
        for name in reversed(list(state.completion_order)):
            step = self._def.step(name)
            if not step.compensatable:
                continue
            try:
                step.compensate(ctx)
                state.step_status[name] = StepStatus.COMPENSATED
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{name}: {exc}")
            self._checkpoint(state, ctx)
        state.status = RunStatus.COMPENSATED if not problems else RunStatus.FAILED
        if problems:
            state.error = (state.error or "") + " | compensation failed: " + "; ".join(problems)
        self._checkpoint(state, ctx)
        return state

    # -- readiness ---------------------------------------------------------
    def _ready_steps(self, state: RunState) -> list[str]:
        ready = []
        for name in self._def.step_names:
            if state.step_status.get(name) is not StepStatus.PENDING:
                continue
            incoming = self._def.incoming(name)
            if all(state.step_status[e.source].is_terminal for e in incoming):
                ready.append(name)
        return ready

    def _has_live_input(self, state: RunState, ctx: Context, name: str) -> bool:
        incoming = self._def.incoming(name)
        if not incoming:
            return True  # a root always runs
        live = [
            e
            for e in incoming
            if state.step_status[e.source] is StepStatus.SUCCEEDED and e.guard.allows(ctx)
        ]
        if self._def.join_policy(name) is JoinPolicy.ALL:
            return len(live) == len(incoming)
        return bool(live)

    def _checkpoint(self, state: RunState, ctx: Context) -> None:
        state.context = ctx.as_dict()
        self._store.save(state)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class _Ledger:
    """Stands in for the external systems the steps talk to, so compensation is observable."""

    def __init__(self) -> None:
        self.reserved: list[str] = []
        self.charged: list[str] = []
        self.emails: list[str] = []
        self.payment_failures = 0
        self.lock = threading.Lock()

    def record(self, bucket: list[str], value: str) -> None:
        with self.lock:
            bucket.append(value)


def _build_order_workflow(
    ledger: _Ledger,
    *,
    payment_flaky: int = 0,
    gate: Callable[[Context], dict[str, Any]] | None = None,
) -> WorkflowDefinition:
    """validate -> (reserve || charge) -> ship-decision -> {digital email | physical ship} -> notify."""
    remaining_flakes = [payment_flaky]

    def validate(ctx: Context) -> dict[str, Any]:
        if not ctx.get("items"):
            raise ValueError("empty cart")
        return {"validated": True, "total": sum(i["price"] for i in ctx.get("items", []))}

    def reserve(ctx: Context) -> dict[str, Any]:
        ledger.record(ledger.reserved, ctx.get("order_id"))
        return {"reservation_id": f"res-{ctx.get('order_id')}"}

    def undo_reserve(ctx: Context) -> None:
        with ledger.lock:
            if ctx.get("order_id") in ledger.reserved:
                ledger.reserved.remove(ctx.get("order_id"))

    def charge(ctx: Context) -> dict[str, Any]:
        if remaining_flakes[0] > 0:
            remaining_flakes[0] -= 1
            ledger.payment_failures += 1
            raise ConnectionError("payment gateway timeout")
        ledger.record(ledger.charged, ctx.get("order_id"))
        return {"charge_id": f"ch-{ctx.get('order_id')}"}

    def undo_charge(ctx: Context) -> None:
        with ledger.lock:
            if ctx.get("order_id") in ledger.charged:
                ledger.charged.remove(ctx.get("order_id"))

    def email(ctx: Context) -> dict[str, Any]:
        ledger.record(ledger.emails, f"download link for {ctx.get('order_id')}")
        return {"fulfilment": "email"}

    def ship(ctx: Context) -> dict[str, Any]:
        return {"fulfilment": "courier", "tracking": f"trk-{ctx.get('order_id')}"}

    wf = WorkflowDefinition("order-fulfilment", version=3)
    wf.add_step(ActivityStep("validate", validate))
    wf.add_step(ActivityStep("reserve-inventory", reserve, undo_reserve))
    wf.add_step(
        ActivityStep(
            "charge-payment", charge, undo_charge,
            retry=ExponentialBackoffRetryPolicy(attempts=3, base=0.01, cap=0.02),
        )
    )
    gate_step: Step = ActivityStep("fulfilment-gate", gate) if gate else NoOpStep("fulfilment-gate")
    wf.add_step(gate_step, join=JoinPolicy.ALL)                     # the join after the fork
    wf.add_step(ActivityStep("email-download", email))
    wf.add_step(ActivityStep("ship-parcel", ship))
    wf.add_step(NoOpStep("notify-customer"), join=JoinPolicy.ANY)   # the merge after the branch

    wf.connect("validate", "reserve-inventory")
    wf.connect("validate", "charge-payment")                        # fork: two parallel branches
    wf.connect("reserve-inventory", "fulfilment-gate")
    wf.connect("charge-payment", "fulfilment-gate")                 # join: waits for both
    wf.branch("fulfilment-gate", [
        ("email-download", KeyEqualsGuard("digital", True)),
        ("ship-parcel", KeyEqualsGuard("digital", False)),
    ])
    wf.connect("email-download", "notify-customer")
    wf.connect("ship-parcel", "notify-customer")
    return wf.validate()


def demo() -> None:
    # --- 1. happy path: fork, join, conditional branch ---------------------
    ledger = _Ledger()
    store = JsonRunStore()
    pool = ThreadPoolExecutorStrategy(max_workers=4)
    wf = _build_order_workflow(ledger)
    engine = WorkflowEngine(wf, store, executor=pool, sleep=lambda _: None)

    state = engine.start("run-1", {"order_id": "A100", "digital": False,
                                   "items": [{"sku": "kbd", "price": 90}]})
    assert state.status is RunStatus.SUCCEEDED, state.status
    assert state.context["fulfilment"] == "courier", state.context
    assert state.step_status["email-download"] is StepStatus.SKIPPED
    print(f"run-1 {state.status.name}: total={state.context['total']} "
          f"fulfilment={state.context['fulfilment']} tracking={state.context['tracking']}")
    print(f"  completion order: {' -> '.join(state.completion_order)}")
    print(f"  pruned branch: email-download is {state.step_status['email-download'].name}")

    # --- 2. the other arm of the branch ------------------------------------
    state2 = engine.start("run-2", {"order_id": "A101", "digital": True,
                                    "items": [{"sku": "ebook", "price": 12}]})
    assert state2.status is RunStatus.SUCCEEDED
    assert state2.step_status["ship-parcel"] is StepStatus.SKIPPED
    assert ledger.emails == ["download link for A101"], ledger.emails
    print(f"run-2 took the digital arm: fulfilment={state2.context['fulfilment']}, "
          f"ship-parcel {state2.step_status['ship-parcel'].name}")

    # --- 3. retries: transient failures are absorbed ------------------------
    flaky_ledger = _Ledger()
    flaky_wf = _build_order_workflow(flaky_ledger, payment_flaky=2)
    # InMemoryRunStore here purely to show the store is a swap, not a rewrite.
    flaky_engine = WorkflowEngine(flaky_wf, InMemoryRunStore(), sleep=lambda _: None)
    state3 = flaky_engine.start("run-3", {"order_id": "A102", "digital": True,
                                          "items": [{"sku": "ebook", "price": 12}]})
    assert state3.status is RunStatus.SUCCEEDED
    assert state3.attempts["charge-payment"] == 3, state3.attempts
    print(f"run-3 survived {flaky_ledger.payment_failures} gateway timeouts: charge-payment "
          f"succeeded on attempt {state3.attempts['charge-payment']} (exponential backoff)")

    # --- 4. saga rollback: a hard failure unwinds what already succeeded ----
    doomed_ledger = _Ledger()
    doomed_wf = _build_order_workflow(doomed_ledger, payment_flaky=99)
    doomed_engine = WorkflowEngine(doomed_wf, JsonRunStore(), sleep=lambda _: None)
    state4 = doomed_engine.start("run-4", {"order_id": "A103", "digital": False,
                                           "items": [{"sku": "desk", "price": 400}]})
    assert state4.status is RunStatus.COMPENSATED, state4.status
    assert state4.step_status["reserve-inventory"] is StepStatus.COMPENSATED
    assert doomed_ledger.reserved == [], "inventory reservation must be released"
    assert doomed_ledger.charged == [], "nothing was ever charged"
    print(f"run-4 {state4.status.name}: {state4.error}")
    print(f"  reserve-inventory rolled back -> ledger.reserved={doomed_ledger.reserved}, "
          f"downstream steps stayed {state4.step_status['ship-parcel'].name}")

    # --- 5. durable execution: crash mid-run, resume from the checkpoint ----
    crash_ledger = _Ledger()
    crash_store = JsonRunStore()
    armed = [True]

    def crashing_gate(ctx: Context) -> dict[str, Any]:
        """The join node dies the first time it is entered — a process killed mid-workflow."""
        if armed[0]:
            armed[0] = False
            raise ProcessCrash("kernel OOM killer")
        return {}

    crash_wf = _build_order_workflow(crash_ledger, gate=crashing_gate)
    crash_engine = WorkflowEngine(crash_wf, crash_store, sleep=lambda _: None)
    try:
        crash_engine.start("run-5", {"order_id": "A104", "digital": True,
                                     "items": [{"sku": "ebook", "price": 12}]})
        raise AssertionError("the crash should have escaped the engine")
    except ProcessCrash as exc:
        print(f"run-5 process died mid-run: {exc}")

    checkpoint = crash_store.load("run-5")
    assert checkpoint.status is RunStatus.RUNNING
    assert checkpoint.step_status["fulfilment-gate"] is StepStatus.RUNNING
    assert set(checkpoint.completion_order) == {"validate", "reserve-inventory", "charge-payment"}
    print(f"  checkpoint on disk: {len(checkpoint.completion_order)} steps done, "
          f"fulfilment-gate stuck {checkpoint.step_status['fulfilment-gate'].name}")

    revived = WorkflowEngine(crash_wf, crash_store, sleep=lambda _: None).resume("run-5")
    assert revived.status is RunStatus.SUCCEEDED, revived.status
    assert crash_ledger.charged == ["A104"], "the completed charge must NOT be replayed"
    print(f"  a brand-new engine resumed run-5 to {revived.status.name}; "
          f"charge-payment ran exactly {len(crash_ledger.charged)} time(s), no double charge")

    # --- 6. cycles are rejected at build time, not at run time -------------
    bad = WorkflowDefinition("bad")
    bad.add_step(NoOpStep("a")).add_step(NoOpStep("b")).add_step(NoOpStep("c"))
    bad.connect("a", "b").connect("b", "c").connect("c", "a")
    try:
        bad.validate()
        raise AssertionError("a cycle should have been rejected")
    except CycleError as exc:
        print(f"build-time validation: {exc}")

    # --- 7. an ALL-join really does wait for both forked branches ----------
    order = state.completion_order
    assert order.index("fulfilment-gate") > order.index("reserve-inventory")
    assert order.index("fulfilment-gate") > order.index("charge-payment")
    print("join semantics: fulfilment-gate ran only after both forked branches completed")

    # --- 8. state survives a full JSON round trip --------------------------
    blob = state.to_json()
    assert RunState.from_json(blob).to_json() == blob, "RunState must be round-trippable"
    print(f"durability: RunState serialises to {len(blob)} bytes and reloads identically "
          f"({store.writes} checkpoints written across runs 1-2)")

    pool.shutdown()
    print("all workflow engine invariants hold")


if __name__ == "__main__":
    demo()

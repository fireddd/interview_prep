"""Event Sourcing System — an append-only log as the source of truth, with replay and projections.

Central abstraction: `EventStore.append(stream_id, events, expected_version)`. State is never
stored; it is derived. An `Aggregate` is rebuilt by replaying its stream (optionally from a
snapshot), commands validate against that state and emit new events, and read models are separate
`Projection`s driven off the same log and rebuildable from scratch at any time.

Patterns: Event Sourcing with optimistic concurrency, Repository (aggregate load/save), Strategy
(SnapshotPolicy), Observer (projections subscribing to the store), Memento (snapshots).
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class EventStoreError(Exception):
    """Base class for every failure this module raises."""


class ConcurrencyError(EventStoreError):
    """Raised when the stream moved between the read and the write — optimistic locking's whole
    point. The caller's correct response is to reload and re-decide, not to force the write."""

    def __init__(self, stream_id: str, expected: int, actual: int) -> None:
        super().__init__(f"stream {stream_id!r}: expected version {expected}, found {actual}")
        self.stream_id = stream_id
        self.expected = expected
        self.actual = actual


class StreamNotFoundError(EventStoreError):
    """Raised when loading an aggregate whose stream has no events."""


class DomainError(EventStoreError):
    """Base class for a command the domain refuses. Refused commands emit no events."""


class AccountClosedError(DomainError):
    """Raised when operating on a closed account."""


class InsufficientFundsError(DomainError):
    """Raised when a withdrawal would breach the overdraft limit."""

    def __init__(self, stream_id: str, requested: int, available: int) -> None:
        super().__init__(f"account {stream_id!r}: asked for {requested}, only {available} available")
        self.requested = requested
        self.available = available


class InvalidAmountError(DomainError):
    """Raised for a non-positive amount."""


# ---------------------------------------------------------------------------
# Events — immutable facts, named in the past tense
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DomainEvent:
    """A fact that happened. Immutable, past tense, and never deleted.

    Events carry the minimum needed to reconstruct state — not the resulting state itself, which
    would make every schema change a rewrite of history.
    """

    @property
    def kind(self) -> str:
        return type(self).__name__


@dataclass(frozen=True, slots=True)
class AccountOpened(DomainEvent):
    owner: str
    overdraft_limit: int = 0


@dataclass(frozen=True, slots=True)
class MoneyDeposited(DomainEvent):
    amount: int
    reference: str = ""


@dataclass(frozen=True, slots=True)
class MoneyWithdrawn(DomainEvent):
    amount: int
    reference: str = ""


@dataclass(frozen=True, slots=True)
class OverdraftLimitChanged(DomainEvent):
    limit: int


@dataclass(frozen=True, slots=True)
class AccountClosed(DomainEvent):
    reason: str


@dataclass(frozen=True, slots=True)
class RecordedEvent:
    """An event as it sits in the log: with its stream, its version and its global position.

    `version` orders events within one aggregate and is what optimistic concurrency compares.
    `position` orders every event in the store and is what a projection checkpoints against.
    """

    stream_id: str
    version: int
    position: int
    event: DomainEvent
    recorded_at: float

    @property
    def kind(self) -> str:
        return self.event.kind


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------


class EventStore(ABC):
    """Append-only log, partitioned into streams. The only write is `append`."""

    @abstractmethod
    def append(self, stream_id: str, events: Sequence[DomainEvent],
               expected_version: int) -> list[RecordedEvent]: ...

    @abstractmethod
    def read_stream(self, stream_id: str, from_version: int = 0) -> list[RecordedEvent]: ...

    @abstractmethod
    def read_all(self, from_position: int = 0) -> list[RecordedEvent]: ...

    @abstractmethod
    def stream_version(self, stream_id: str) -> int: ...


class InMemoryEventStore(EventStore):
    """Streams plus a global log, behind one lock.

    The lock covers the version check and the append together, which is the entire optimistic
    concurrency mechanism: if those two are not atomic, two writers both see version 7 and both
    write version 8, and the aggregate's history becomes a lie. A real store gets this from a
    unique index on (stream_id, version) and turns the duplicate-key violation into
    `ConcurrencyError` — same guarantee, enforced by the database rather than by a mutex.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._streams: dict[str, list[RecordedEvent]] = defaultdict(list)
        self._log: list[RecordedEvent] = []
        self._subscribers: list[Callable[[RecordedEvent], None]] = []
        self._lock = threading.Lock()
        self.reads = 0  # instrumentation, so the demo can prove snapshots reduce work

    def append(self, stream_id: str, events: Sequence[DomainEvent],
               expected_version: int) -> list[RecordedEvent]:
        if not events:
            return []
        with self._lock:
            stream = self._streams[stream_id]
            if len(stream) != expected_version:
                raise ConcurrencyError(stream_id, expected_version, len(stream))
            now = self._clock()
            recorded = []
            for offset, event in enumerate(events, start=1):
                entry = RecordedEvent(stream_id, expected_version + offset,
                                      len(self._log) + 1, event, now)
                stream.append(entry)
                self._log.append(entry)
                recorded.append(entry)
            subscribers = list(self._subscribers)
        for entry in recorded:  # notified outside the lock: a projection may be slow
            for subscriber in subscribers:
                subscriber(entry)
        return recorded

    def read_stream(self, stream_id: str, from_version: int = 0) -> list[RecordedEvent]:
        with self._lock:
            stream = self._streams.get(stream_id, [])
            slice_ = stream[from_version:]
            self.reads += len(slice_)
            return list(slice_)

    def read_all(self, from_position: int = 0) -> list[RecordedEvent]:
        with self._lock:
            return list(self._log[from_position:])

    def stream_version(self, stream_id: str) -> int:
        with self._lock:
            return len(self._streams.get(stream_id, []))

    def subscribe(self, handler: Callable[[RecordedEvent], None]) -> None:
        """Live subscription. A catching-up subscriber reads `read_all` first, then subscribes —
        and must tolerate the overlap, which is why projections are idempotent by position."""
        with self._lock:
            self._subscribers.append(handler)

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._log)


# ---------------------------------------------------------------------------
# Snapshots — the Memento, and the policy that decides when to take one
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Snapshot:
    """An aggregate's state at a version. A cache of a replay, never the source of truth."""

    stream_id: str
    version: int
    state: dict[str, object]


class SnapshotStore:
    """Latest snapshot per stream. Losing all of them costs time, not correctness."""

    def __init__(self) -> None:
        self._snapshots: dict[str, Snapshot] = {}
        self._lock = threading.Lock()

    def save(self, snapshot: Snapshot) -> None:
        with self._lock:
            existing = self._snapshots.get(snapshot.stream_id)
            if existing is None or existing.version < snapshot.version:
                self._snapshots[snapshot.stream_id] = snapshot

    def latest(self, stream_id: str) -> Snapshot | None:
        with self._lock:
            return self._snapshots.get(stream_id)

    def drop(self, stream_id: str) -> None:
        with self._lock:
            self._snapshots.pop(stream_id, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._snapshots)


class SnapshotPolicy(ABC):
    """Decides whether a just-saved aggregate is worth snapshotting."""

    @abstractmethod
    def should_snapshot(self, version: int, events_appended: int) -> bool: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NeverSnapshot(SnapshotPolicy):
    """Correct, and the right default: most aggregates have a dozen events in their lifetime and
    a snapshot is a cache with an invalidation story you do not need."""

    def should_snapshot(self, version: int, events_appended: int) -> bool:
        return False


class EveryNEvents(SnapshotPolicy):
    """Snapshot when the version crosses a multiple of N. For long-lived aggregates where replay
    cost has become the read latency."""

    def __init__(self, n: int) -> None:
        if n <= 0:
            raise EventStoreError("snapshot interval must be positive")
        self._n = n

    def should_snapshot(self, version: int, events_appended: int) -> bool:
        return version // self._n > (version - events_appended) // self._n


# ---------------------------------------------------------------------------
# Aggregates
# ---------------------------------------------------------------------------


class Aggregate(ABC):
    """Rebuilt by replay, mutated only through events.

    The discipline that makes this work: `_apply` may only mutate state and must never validate,
    because it runs during replay of events that already happened. Commands validate and then
    emit. Mixing the two is the mistake that makes an aggregate un-replayable the day a rule
    changes.
    """

    def __init__(self, stream_id: str) -> None:
        self.stream_id = stream_id
        self.version = 0
        self._uncommitted: list[DomainEvent] = []

    @abstractmethod
    def _apply(self, event: DomainEvent) -> None: ...

    def _raise(self, event: DomainEvent) -> None:
        self._apply(event)
        self._uncommitted.append(event)

    def load_from_history(self, events: Iterable[RecordedEvent]) -> None:
        for recorded in events:
            self._apply(recorded.event)
            self.version = recorded.version

    @property
    def uncommitted(self) -> list[DomainEvent]:
        return list(self._uncommitted)

    def mark_committed(self, new_version: int) -> None:
        self._uncommitted.clear()
        self.version = new_version

    # Snapshot support is optional; an aggregate that does not override these simply never
    # benefits from snapshots, and everything else still works.
    def snapshot_state(self) -> dict[str, object]:
        raise NotImplementedError

    def restore(self, state: dict[str, object], version: int) -> None:
        raise NotImplementedError


class BankAccount(Aggregate):
    """The canonical event-sourced aggregate: a balance nobody stores.

    Note what the balance is — a fold over the stream. There is no `balance` column to get out of
    step with the transaction history, because the transaction history *is* the balance.
    """

    def __init__(self, stream_id: str) -> None:
        super().__init__(stream_id)
        self.owner = ""
        self.balance = 0
        self.overdraft_limit = 0
        self.closed = False
        self.opened = False

    # -- state transitions (replay-safe, no validation) ---------------------

    def _apply(self, event: DomainEvent) -> None:
        match event:
            case AccountOpened(owner=owner, overdraft_limit=limit):
                self.owner, self.overdraft_limit, self.opened = owner, limit, True
            case MoneyDeposited(amount=amount):
                self.balance += amount
            case MoneyWithdrawn(amount=amount):
                self.balance -= amount
            case OverdraftLimitChanged(limit=limit):
                self.overdraft_limit = limit
            case AccountClosed():
                self.closed = True
            case _:
                raise EventStoreError(f"{type(self).__name__} cannot apply {event.kind}")

    # -- commands (validate, then emit) -------------------------------------

    def open(self, owner: str, overdraft_limit: int = 0) -> None:
        if self.opened:
            raise DomainError(f"account {self.stream_id!r} is already open")
        self._raise(AccountOpened(owner, overdraft_limit))

    def deposit(self, amount: int, reference: str = "") -> None:
        self._require_open()
        if amount <= 0:
            raise InvalidAmountError(f"deposit must be positive, got {amount}")
        self._raise(MoneyDeposited(amount, reference))

    def withdraw(self, amount: int, reference: str = "") -> None:
        self._require_open()
        if amount <= 0:
            raise InvalidAmountError(f"withdrawal must be positive, got {amount}")
        available = self.balance + self.overdraft_limit
        if amount > available:
            raise InsufficientFundsError(self.stream_id, amount, available)
        self._raise(MoneyWithdrawn(amount, reference))

    def set_overdraft(self, limit: int) -> None:
        self._require_open()
        if limit < 0:
            raise InvalidAmountError("overdraft limit cannot be negative")
        self._raise(OverdraftLimitChanged(limit))

    def close(self, reason: str) -> None:
        self._require_open()
        if self.balance != 0:
            raise DomainError(f"cannot close {self.stream_id!r} with a balance of {self.balance}")
        self._raise(AccountClosed(reason))

    def _require_open(self) -> None:
        if not self.opened:
            raise StreamNotFoundError(f"account {self.stream_id!r} has not been opened")
        if self.closed:
            raise AccountClosedError(f"account {self.stream_id!r} is closed")

    # -- snapshot support ---------------------------------------------------

    def snapshot_state(self) -> dict[str, object]:
        return {"owner": self.owner, "balance": self.balance,
                "overdraft_limit": self.overdraft_limit, "closed": self.closed,
                "opened": self.opened}

    def restore(self, state: dict[str, object], version: int) -> None:
        self.owner = str(state["owner"])
        self.balance = int(state["balance"])  # type: ignore[arg-type]
        self.overdraft_limit = int(state["overdraft_limit"])  # type: ignore[arg-type]
        self.closed = bool(state["closed"])
        self.opened = bool(state["opened"])
        self.version = version


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


class Repository:
    """Load by replay (from a snapshot where available), save with optimistic concurrency.

    This is the only class that knows the store, the snapshots and the policy exist. Aggregates
    stay pure domain objects that have never heard of persistence, which is the point.
    """

    def __init__(self, store: EventStore, factory: Callable[[str], Aggregate],
                 snapshots: SnapshotStore | None = None,
                 policy: SnapshotPolicy | None = None) -> None:
        self._store = store
        self._factory = factory
        # `is None`, not `or`: an empty SnapshotStore is falsy, and `snapshots or ...` would
        # silently swap the caller's store for a private one that nothing else can see.
        self._snapshots = SnapshotStore() if snapshots is None else snapshots
        self._policy = NeverSnapshot() if policy is None else policy

    def load(self, stream_id: str, at_version: int | None = None) -> Aggregate:
        aggregate = self._factory(stream_id)
        from_version = 0
        if at_version is None:
            snapshot = self._snapshots.latest(stream_id)
            if snapshot is not None:
                aggregate.restore(snapshot.state, snapshot.version)
                from_version = snapshot.version
        events = self._store.read_stream(stream_id, from_version)
        if at_version is not None:
            events = [e for e in events if e.version <= at_version]
        if not events and from_version == 0:
            raise StreamNotFoundError(f"no events for stream {stream_id!r}")
        aggregate.load_from_history(events)
        return aggregate

    def create(self, stream_id: str) -> Aggregate:
        return self._factory(stream_id)

    def save(self, aggregate: Aggregate) -> list[RecordedEvent]:
        pending = aggregate.uncommitted
        if not pending:
            return []
        recorded = self._store.append(aggregate.stream_id, pending, aggregate.version)
        new_version = recorded[-1].version
        aggregate.mark_committed(new_version)
        if self._policy.should_snapshot(new_version, len(pending)):
            try:
                self._snapshots.save(
                    Snapshot(aggregate.stream_id, new_version, aggregate.snapshot_state())
                )
            except NotImplementedError:
                pass  # aggregates may opt out of snapshotting entirely
        return recorded


def with_retry(operation: Callable[[], None], attempts: int = 5) -> int:
    """The standard response to `ConcurrencyError`: reload, re-decide, retry.

    Retrying is safe precisely because the command re-validates against freshly replayed state —
    a withdrawal that was legal against a stale balance may be illegal against the current one,
    and it must be re-checked rather than forced.
    """
    for attempt in range(1, attempts + 1):
        try:
            operation()
            return attempt
        except ConcurrencyError:
            if attempt == attempts:
                raise
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# Projections — the read side
# ---------------------------------------------------------------------------


class Projection(ABC):
    """A read model built by folding the log. Disposable by construction: delete it, replay, and
    it is exactly what it was — which is what makes adding a new read model a non-event."""

    def __init__(self) -> None:
        self.position = 0
        self._lock = threading.Lock()

    def handle(self, recorded: RecordedEvent) -> bool:
        """Idempotent by position: re-delivering an event the projection has already seen is a
        no-op, which is what lets a catch-up read and a live subscription overlap safely."""
        with self._lock:
            if recorded.position <= self.position:
                return False
            self._apply(recorded)
            self.position = recorded.position
            return True

    @abstractmethod
    def _apply(self, recorded: RecordedEvent) -> None: ...

    def reset(self) -> None:
        with self._lock:
            self.position = 0
            self._reset()

    @abstractmethod
    def _reset(self) -> None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class BalanceProjection(Projection):
    """account -> balance. The read model a "list my accounts" screen queries."""

    def __init__(self) -> None:
        super().__init__()
        self.balances: dict[str, int] = {}

    def _apply(self, recorded: RecordedEvent) -> None:
        match recorded.event:
            case AccountOpened():
                self.balances[recorded.stream_id] = 0
            case MoneyDeposited(amount=amount):
                self.balances[recorded.stream_id] += amount
            case MoneyWithdrawn(amount=amount):
                self.balances[recorded.stream_id] -= amount
            case AccountClosed():
                self.balances.pop(recorded.stream_id, None)

    def _reset(self) -> None:
        self.balances.clear()


class StatementProjection(Projection):
    """account -> ordered lines. Shaped for one screen, denormalised on purpose."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: dict[str, list[str]] = defaultdict(list)

    def _apply(self, recorded: RecordedEvent) -> None:
        match recorded.event:
            case AccountOpened(owner=owner):
                self.lines[recorded.stream_id].append(f"opened by {owner}")
            case MoneyDeposited(amount=amount, reference=ref):
                self.lines[recorded.stream_id].append(f"+{amount} {ref}".strip())
            case MoneyWithdrawn(amount=amount, reference=ref):
                self.lines[recorded.stream_id].append(f"-{amount} {ref}".strip())
            case AccountClosed(reason=reason):
                self.lines[recorded.stream_id].append(f"closed: {reason}")

    def _reset(self) -> None:
        self.lines.clear()


class FraudMonitorProjection(Projection):
    """A read model invented *after* the events were written — the payoff of event sourcing.

    Nothing about the write side changed to support this. It replays history and immediately
    knows which accounts had large withdrawals, including ones that happened last year.
    """

    def __init__(self, threshold: int) -> None:
        super().__init__()
        self._threshold = threshold
        self.flagged: list[tuple[str, int]] = []

    def _apply(self, recorded: RecordedEvent) -> None:
        if isinstance(recorded.event, MoneyWithdrawn) and recorded.event.amount >= self._threshold:
            self.flagged.append((recorded.stream_id, recorded.event.amount))

    def _reset(self) -> None:
        self.flagged.clear()


class ProjectionEngine:
    """Catch-up subscription: replay history, then follow live appends.

    The overlap between the catch-up read and the live feed is real and unavoidable; projections
    absorb it by ignoring anything at or before their checkpoint.
    """

    def __init__(self, store: InMemoryEventStore) -> None:
        self._store = store
        self._projections: list[Projection] = []
        store.subscribe(self._dispatch)

    def register(self, projection: Projection) -> Projection:
        self._projections.append(projection)
        self.catch_up(projection)
        return projection

    def catch_up(self, projection: Projection) -> int:
        applied = 0
        for recorded in self._store.read_all(projection.position):
            applied += 1 if projection.handle(recorded) else 0
        return applied

    def rebuild(self, projection: Projection) -> int:
        """Drop the read model and rebuild it from the log. The operation that stops being scary
        once the log is the source of truth."""
        projection.reset()
        return self.catch_up(projection)

    def _dispatch(self, recorded: RecordedEvent) -> None:
        for projection in list(self._projections):
            projection.handle(recorded)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def demo() -> None:
    store = InMemoryEventStore(FakeClock())
    snapshots = SnapshotStore()
    repo = Repository(store, BankAccount, snapshots, EveryNEvents(20))
    engine = ProjectionEngine(store)
    balances = engine.register(BalanceProjection())
    statements = engine.register(StatementProjection())

    # --- 1. commands produce events, not state ----------------------------
    account = repo.create("acc-1")
    assert isinstance(account, BankAccount)
    account.open("Ada", overdraft_limit=100)
    account.deposit(500, "salary")
    account.withdraw(120, "rent")
    recorded = repo.save(account)
    assert [e.kind for e in recorded] == ["AccountOpened", "MoneyDeposited", "MoneyWithdrawn"]
    assert [e.version for e in recorded] == [1, 2, 3]
    assert account.balance == 380 and account.version == 3
    print(f"three commands -> {len(recorded)} events at versions "
          f"{[e.version for e in recorded]}, balance {account.balance}")

    # --- 2. state is derived: a fresh load replays and agrees --------------
    reloaded = repo.load("acc-1")
    assert isinstance(reloaded, BankAccount)
    assert reloaded.balance == account.balance and reloaded.owner == "Ada"
    assert reloaded is not account
    print(f"reloaded from an empty object by replaying {reloaded.version} events: "
          f"balance {reloaded.balance}, owner {reloaded.owner}")

    # --- 3. a refused command writes nothing -------------------------------
    before = store.stream_version("acc-1")
    try:
        reloaded.withdraw(10_000)
        raise AssertionError("overdrawing must be refused")
    except InsufficientFundsError as exc:
        print(f"refused command: {exc}")
    repo.save(reloaded)
    assert store.stream_version("acc-1") == before, "a rejected command must leave no trace"
    assert not reloaded.uncommitted
    print(f"stream still holds {before} events — refusals are not facts")

    # --- 4. optimistic concurrency ----------------------------------------
    left = repo.load("acc-1")
    right = repo.load("acc-1")
    assert isinstance(left, BankAccount) and isinstance(right, BankAccount)
    left.deposit(50, "left")
    right.deposit(70, "right")
    repo.save(left)
    try:
        repo.save(right)
        raise AssertionError("the stale writer must be rejected")
    except ConcurrencyError as exc:
        print(f"optimistic concurrency: {exc}")

    def redo_right() -> None:
        fresh = repo.load("acc-1")
        assert isinstance(fresh, BankAccount)
        fresh.deposit(70, "right")
        repo.save(fresh)

    attempts = with_retry(redo_right)
    final = repo.load("acc-1")
    assert isinstance(final, BankAccount) and final.balance == 380 + 50 + 70
    print(f"reload-and-retry succeeded on attempt {attempts}; balance now {final.balance}")

    # --- 5. projections are the read side ---------------------------------
    assert balances.balances["acc-1"] == final.balance
    assert statements.lines["acc-1"][:3] == ["opened by Ada", "+500 salary", "-120 rent"]
    print(f"balance projection agrees with the aggregate: {balances.balances['acc-1']}")
    print(f"statement projection: {statements.lines['acc-1']}")

    # --- 6. a read model invented after the fact ---------------------------
    repo2 = Repository(store, BankAccount, snapshots, EveryNEvents(20))
    second = repo2.create("acc-2")
    assert isinstance(second, BankAccount)
    second.open("Bob")
    second.deposit(9_000, "bonus")
    second.withdraw(4_000, "car")
    repo2.save(second)

    fraud = engine.register(FraudMonitorProjection(threshold=1_000))
    assert fraud.flagged == [("acc-2", 4_000)], fraud.flagged
    print(f"a fraud monitor registered after the events were written flags {fraud.flagged} "
          f"by replaying history")

    # --- 7. rebuilding a read model from the log --------------------------
    balances.balances["acc-1"] = -999_999  # simulate a corrupted read model
    applied = engine.rebuild(balances)
    assert balances.balances["acc-1"] == final.balance
    assert applied == store.size, (applied, store.size)
    print(f"corrupted read model dropped and rebuilt from {applied} events: "
          f"acc-1 back to {balances.balances['acc-1']}")

    # --- 8. time travel: the aggregate as of version 3 --------------------
    historic = repo.load("acc-1", at_version=3)
    assert isinstance(historic, BankAccount)
    assert historic.balance == 380 and historic.version == 3
    print(f"time travel: at version 3 the balance was {historic.balance}, "
          f"today it is {final.balance}")

    # --- 9. snapshots cut replay cost -------------------------------------
    busy = Repository(store, BankAccount, snapshots, EveryNEvents(20))
    hot = busy.create("acc-hot")
    assert isinstance(hot, BankAccount)
    hot.open("Cy")
    busy.save(hot)
    for n in range(59):
        current = busy.load("acc-hot")
        assert isinstance(current, BankAccount)
        current.deposit(10, f"d{n}")
        busy.save(current)
    snapshot = snapshots.latest("acc-hot")
    assert snapshot is not None and snapshot.version == 60, snapshot
    reads_before = store.reads
    warm = busy.load("acc-hot")
    assert isinstance(warm, BankAccount) and warm.balance == 590 and warm.version == 60
    replayed = store.reads - reads_before
    assert replayed == 0, replayed
    print(f"60-event stream: snapshot at v{snapshot.version} means a load replays "
          f"{replayed} events instead of 60")

    cold = Repository(store, BankAccount, SnapshotStore(), NeverSnapshot())
    reads_before = store.reads
    from_scratch = cold.load("acc-hot")
    assert isinstance(from_scratch, BankAccount)
    # The central claim of snapshotting: it is a cache, so the two paths are indistinguishable.
    # Compare the whole state and the version, not just the balance.
    assert from_scratch.snapshot_state() == warm.snapshot_state(), "snapshot and full replay must agree"
    assert from_scratch.version == warm.version == 60
    print(f"same aggregate with snapshots disabled: {store.reads - reads_before} events replayed, "
          f"state identical to the snapshotted load ({from_scratch.balance})")

    # --- 10. closing rules and terminal state -----------------------------
    closing = repo.load("acc-1")
    assert isinstance(closing, BankAccount)
    try:
        closing.close("customer request")
        raise AssertionError("closing with a balance must be refused")
    except DomainError as exc:
        print(f"invariant enforced on close: {exc}")
    closing.withdraw(closing.balance, "final")
    closing.close("customer request")
    repo.save(closing)
    after_close = repo.load("acc-1")
    assert isinstance(after_close, BankAccount)
    try:
        after_close.deposit(10)
        raise AssertionError("a closed account must refuse deposits")
    except AccountClosedError as exc:
        print(f"terminal state honoured after replay: {exc}")
    assert "acc-1" not in balances.balances, "the projection dropped the closed account"

    # --- 11. concurrent writers to one stream -----------------------------
    race_store = InMemoryEventStore(FakeClock())
    race_repo = Repository(race_store, BankAccount)
    opened = race_repo.create("acc-race")
    assert isinstance(opened, BankAccount)
    opened.open("Dee")
    race_repo.save(opened)
    conflicts = 0
    conflict_lock = threading.Lock()
    barrier = threading.Barrier(4)

    def deposit_once() -> None:
        current = race_repo.load("acc-race")
        assert isinstance(current, BankAccount)
        current.deposit(1)
        race_repo.save(current)

    def depositor() -> None:
        nonlocal conflicts
        for round_index in range(25):
            current = race_repo.load("acc-race")
            assert isinstance(current, BankAccount)
            current.deposit(1)
            if round_index == 0:
                barrier.wait()  # force a genuine collision: all four hold the same version
            try:
                race_repo.save(current)
            except ConcurrencyError:
                with conflict_lock:
                    conflicts += 1
                with_retry(deposit_once, attempts=200)

    threads = [threading.Thread(target=depositor) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    settled = race_repo.load("acc-race")
    assert isinstance(settled, BankAccount)
    assert settled.balance == 100, settled.balance
    assert settled.version == 101, settled.version
    versions = [e.version for e in race_store.read_stream("acc-race")]
    assert versions == list(range(1, 102)), "versions must be dense and gapless"
    assert conflicts >= 3, conflicts  # the barrier guarantees three losers in the first round
    print(f"4 threads x 25 deposits with reload-and-retry: balance {settled.balance}, "
          f"{settled.version} events, {conflicts} conflicts detected and retried")

    print(f"log holds {store.size} events across {len(snapshots)} snapshotted streams")
    print("all event sourcing invariants hold")


if __name__ == "__main__":
    demo()

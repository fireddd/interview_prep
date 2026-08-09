"""Extension 3 (Staff) — At-least-once delivery and the idempotency contract that goes with it.

The README promises "at-most-once per `(job, slot)` **within this process**", and the qualifier is
doing all the work. The log is `set[(job_id, slot)]` in memory, and it is written *after* the body
returns. Two events break it and neither is exotic:

* a **retry** — attempt 1 wrote the invoice and then threw, so the slot never entered the log, and
  attempt 2 runs the body again inside the same process;
* a **restart** — the process died, the set died with it, and the operator re-arms the slot.

The obvious fix is to write the log entry before the body instead of after. That converts the
failure from a double charge into a *silently skipped* charge, which is worse, and it still has a
window: between "log written" and "effect committed" the process can die. There is no ordering of
two writes to two systems that has no window. Exactly-once delivery is not a thing you can build
here; the only place it can exist is inside a single transaction that contains both the effect and
its own dedup record — and that transaction belongs to the job's database, not to the scheduler.

**So the promise changes.** `run_pending` no longer claims at-most-once as a system property. It
promises:

1. **At-least-once.** Every slot that comes due is invoked one or more times. Duplicates are
   normal, not incidents.
2. **A stable idempotency key.** Every invocation of the same slot is handed the same key,
   `(job_id, scheduled_for)`, however many attempts, retries or restarts it takes. This is the
   scheduler's whole contribution, and it is worth more than the in-memory log ever was.
3. **In-process de-duplication as an optimisation, not a guarantee.** A duplicate the log happens
   to catch is still recorded as `DEDUPLICATED`; a job that relies on it is broken.

And the job author owes, in return:

1. Derive the effect's identity from the injected key. Not from `now()`, not from a UUID minted in
   the body — those differ per attempt and defeat every dedup mechanism downstream.
2. Commit the effect and its dedup marker **atomically**, or make the effect a natural-key upsert.
   Checking a marker and then writing it as a second statement is the bug this file demonstrates.
3. Tolerate concurrent invocations of the same key (see extension 2: `ALLOW`, or two schedulers).

`main` demonstrates the duplicate the design tolerates rather than claiming it away:
`NaiveCharge` bills twice, `CheckThenMark` *also* bills twice — it checks a marker and still loses
the race, because the crash lands between the two writes — and only `TransactionalCharge` ends
with one invoice after being invoked twice. That third one is the contract, in code.

Client contract delta: `run_pending`'s "at-most-once per (job, slot) within this process" is
withdrawn and replaced by at-least-once plus the stable key above. `Job.fn` still takes no
arguments, so the key is published through `current_run()`, a per-thread context the scheduler
sets around the call — README follow-up 5 argues the honest version passes `JobRun` into `fn`, and
this is that change made without editing the core signature.

    python3 problems/job-scheduler/extension_3_at_least_once.py
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass

from solution import (
    FakeClock,
    Job,
    JobScheduler,
    OnceTrigger,
    RunStatus,
    Trigger,
    _epoch,
    advance_to,
)

# ---------------------------------------------------------------------------
# The scheduler's half of the contract: a stable key, visible from inside the body
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunContext:
    job_id: str
    slot: float
    epoch: float
    attempt: int

    @property
    def idempotency_key(self) -> str:
        """Stable across attempts, retries and restarts. This is the whole promise."""
        return f"{self.job_id}@{int(self.slot)}"


_LOCAL = threading.local()


def current_run() -> RunContext:
    context = getattr(_LOCAL, "context", None)
    if context is None:
        raise RuntimeError("current_run() is only valid inside a job body")
    return context


class KeyedScheduler(JobScheduler):
    """Publishes the run context around each invocation. One overridden private method.

    `_execute` is the only place that holds both the `Job` and its `_Entry`, and it is called
    outside the lock, on whatever thread the executor uses — hence `threading.local` rather than a
    plain attribute. Nothing else about the core changes.
    """

    def _execute(self, job: Job, entry) -> None:      # type: ignore[no-untyped-def]
        previous = getattr(_LOCAL, "context", None)
        _LOCAL.context = RunContext(job.job_id, entry.scheduled_for, entry.epoch,
                                    max(1, entry.attempt))
        try:
            super()._execute(job, entry)
        finally:
            _LOCAL.context = previous


class ReplayTrigger(Trigger):
    """Fires the same instant `times` times — a duplicated queue entry, or an operator replay."""

    def __init__(self, at: float, times: int = 2) -> None:
        self._at, self._left = at, times

    def next_fire_time(self, after: float) -> float | None:
        if self._left > 0:
            self._left -= 1
            return self._at
        return None

    @property
    def description(self) -> str:
        return f"replay x{self._left}"


# ---------------------------------------------------------------------------
# The job author's half: a durable store, and three attempts at honouring the contract
# ---------------------------------------------------------------------------


class Crash(RuntimeError):
    """The process dying at the worst possible instant. To the scheduler it is just a failure."""


class DurableStore:
    """Survives a restart, because the next scheduler is handed the same object.

    `transaction()` is the point of the whole file: writes buffered inside it land together or
    not at all, so an effect and its dedup marker can share a commit.
    """

    def __init__(self) -> None:
        self.invoices: list[str] = []
        self._marks: set[str] = set()

    def is_marked(self, key: str) -> bool:
        return key in self._marks

    def mark(self, key: str) -> None:
        self._marks.add(key)

    def charge(self, key: str) -> None:
        self.invoices.append(key)

    def transaction(self) -> _Transaction:
        return _Transaction(self)


class _Transaction:
    def __init__(self, store: DurableStore) -> None:
        self._store = store
        self._invoices: list[str] = []
        self._marks: set[str] = set()

    def __enter__(self) -> _Transaction:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:                       # commit: both writes, one step
            self._store.invoices.extend(self._invoices)
            for key in self._marks:
                self._store.mark(key)
        return False                               # roll back by simply dropping the buffer

    def is_marked(self, key: str) -> bool:
        return self._store.is_marked(key) or key in self._marks

    def charge(self, key: str) -> None:
        self._invoices.append(key)

    def mark(self, key: str) -> None:
        self._marks.add(key)


class BillingTask(ABC):
    """A job body that bills one customer for one slot. Callable, so it drops straight into `Job`."""

    def __init__(self, store: DurableStore, crash_on: frozenset[int] = frozenset()) -> None:
        self.store = store
        self.crash_on = crash_on
        self.invocations: list[str] = []           # every key this body was handed, in order

    def __call__(self) -> None:
        key = current_run().idempotency_key
        self.invocations.append(key)
        self.apply(key)

    def _maybe_crash(self) -> None:
        if len(self.invocations) in self.crash_on:
            raise Crash(f"died on invocation {len(self.invocations)}")

    @abstractmethod
    def apply(self, key: str) -> None: ...


class NaiveCharge(BillingTask):
    """Honours nothing. Every invocation is an invoice. The duplicate the design tolerates."""

    def apply(self, key: str) -> None:
        self.store.charge(key)
        self._maybe_crash()


class CheckThenMark(BillingTask):
    """Checks a marker, then writes it — as a *second* statement. Still bills twice.

    This is the one that looks correct in review. The window between the two writes is exactly
    where the crash lands, and no reordering removes it: mark-then-charge loses the invoice
    instead of duplicating it.
    """

    def apply(self, key: str) -> None:
        if self.store.is_marked(key):
            return
        self.store.charge(key)
        self._maybe_crash()                        # <- the unclosable window
        self.store.mark(key)


class TransactionalCharge(BillingTask):
    """Effect and marker in one commit. Invoked any number of times, bills exactly once."""

    def apply(self, key: str) -> None:
        with self.store.transaction() as tx:
            if tx.is_marked(key):
                return                             # a duplicate invocation, doing nothing
            tx.charge(key)
            tx.mark(key)
        self._maybe_crash()                        # crashing after the commit is now harmless


# ---------------------------------------------------------------------------
# Harness: one process = one scheduler. A restart is a new one over the same store.
# ---------------------------------------------------------------------------


def run_process(task: BillingTask, slot: float, *, trigger: Trigger | None = None,
                max_retries: int = 0) -> KeyedScheduler:
    clock = FakeClock(slot - 1)
    scheduler = KeyedScheduler(clock)
    scheduler.add_job(Job("bill", task, trigger or OnceTrigger(slot), max_retries=max_retries,
                          retry_backoff=1.0, misfire_threshold=10 ** 9))
    advance_to(scheduler, clock, slot + 60)
    return scheduler


def statuses(scheduler: JobScheduler) -> list[str]:
    return [r.status.value for r in scheduler.runs]


def main() -> None:
    slot = _epoch("2024-06-01 03:00")

    print("== What the core really guarantees: at-most-once per (job, slot), in ONE process ==")
    store = DurableStore()
    task = NaiveCharge(store)
    scheduler = run_process(task, slot, trigger=ReplayTrigger(slot, times=2))
    assert statuses(scheduler) == ["succeeded", "deduplicated"], statuses(scheduler)
    assert task.invocations == ["bill@%d" % slot], task.invocations
    assert store.invoices == ["bill@%d" % slot], store.invoices
    assert scheduler.stats.deduplicated == 1
    print(f"  a replayed slot in the same process -> {statuses(scheduler)}, "
          f"{len(store.invoices)} invoice; the in-memory log caught it")

    print("== Retry: the same slot, invoked twice, without any restart at all ==")
    # Attempt 1 charges, then dies before its marker. The slot never reached the log, because the
    # log is written on success — so attempt 2 is a genuine second invocation of the same key.
    store = DurableStore()
    task = CheckThenMark(store, crash_on=frozenset({1}))
    scheduler = run_process(task, slot, max_retries=1)
    assert statuses(scheduler) == ["retrying", "succeeded"], statuses(scheduler)
    assert task.invocations == ["bill@%d" % slot] * 2, task.invocations
    assert len(store.invoices) == 2, store.invoices        # the duplicate, in the open
    print(f"  CheckThenMark invoked {len(task.invocations)}x -> {len(store.invoices)} invoices "
          f"(charged, crashed, retried, charged again)")

    print("== Restart: a second process, and the in-memory log is simply gone ==")
    store = DurableStore()
    naive = NaiveCharge(store, crash_on=frozenset({1}))
    first = run_process(naive, slot)                        # process 1: charges, then dies
    assert statuses(first) == ["failed"], statuses(first)
    assert len(store.invoices) == 1
    naive_again = NaiveCharge(store)                        # process 2: fresh scheduler, same store
    second = run_process(naive_again, slot)
    assert statuses(second) == ["succeeded"], "the new process has never heard of this slot"
    assert naive_again.invocations == ["bill@%d" % slot], naive_again.invocations
    assert store.invoices == ["bill@%d" % slot] * 2, store.invoices
    print(f"  NaiveCharge: 2 processes, 2 invocations -> {len(store.invoices)} invoices. "
          f"The scheduler cannot prevent this and must not pretend to.")

    print("== The same restart, with a marker written as a second statement: still two ==")
    store = DurableStore()
    checked = CheckThenMark(store, crash_on=frozenset({1}))
    run_process(checked, slot)
    assert store.is_marked("bill@%d" % slot) is False, "the crash landed before the marker"
    survivor = CheckThenMark(store)
    run_process(survivor, slot)
    assert len(store.invoices) == 2, store.invoices
    print(f"  CheckThenMark across a restart -> {len(store.invoices)} invoices. "
          f"Checking is not enough; the window is between the two writes.")

    print("== The contract honoured: effect and marker in one commit ==")
    store = DurableStore()
    committed = TransactionalCharge(store, crash_on=frozenset({1}))
    first = run_process(committed, slot)                    # commits, then dies after the commit
    assert statuses(first) == ["failed"], statuses(first)
    assert store.invoices == ["bill@%d" % slot] and store.is_marked("bill@%d" % slot)
    survivor = TransactionalCharge(store)
    second = run_process(survivor, slot)                    # process 2 invokes the same key again
    assert statuses(second) == ["succeeded"], statuses(second)
    assert survivor.invocations == ["bill@%d" % slot], "at-least-once really did deliver twice"
    assert store.invoices == ["bill@%d" % slot], store.invoices
    print(f"  TransactionalCharge: 2 processes, 2 invocations -> {len(store.invoices)} invoice. "
          f"Duplicate delivery, single effect.")

    # And the other side of atomicity: a crash *inside* the transaction leaves neither write, so
    # the retry is not repairing a half-written state.
    store = DurableStore()
    torn = TransactionalCharge(store)
    torn.apply = _crash_inside(torn)                        # type: ignore[method-assign]
    scheduler = run_process(torn, slot, max_retries=1)
    assert store.invoices == [] and not store.is_marked("bill@%d" % slot), store.invoices
    assert statuses(scheduler) == ["retrying", "failed"], statuses(scheduler)
    print(f"  a crash inside the transaction -> {len(store.invoices)} invoices, no marker; "
          f"nothing to repair")

    print("\nextension 3 ok")


def _crash_inside(task: TransactionalCharge):
    def apply(key: str) -> None:
        with task.store.transaction() as tx:
            tx.charge(key)
            raise Crash("died mid-transaction")
    return apply


if __name__ == "__main__":
    main()

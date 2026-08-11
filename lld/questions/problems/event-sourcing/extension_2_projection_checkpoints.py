"""Extension 2 (Senior) — durable projection checkpoints, so a read model restarts mid-log.

`solution.py` snapshots *aggregates* but not *projections*: `Projection.position` lives in memory,
so a process restart means every read model folds the log from position zero again. At a hundred
million events that is not a startup, it is an outage. The fix is the same memento idea applied to
the read side — persist `(position, state)` and resume from it — but the read side has a hazard the
write side does not: a projection is being fed *while you are capturing it*.

The hard part, and the whole reason this is not tier 1: the checkpoint's position and the
checkpoint's state must be captured **atomically**. `Projection.handle` already takes a lock to
mutate `(state, position)` together; a capture that does not take that same lock can read the state
before an event and the position after it, and the resumed projection then skips that event
*forever* — the numbers are wrong and nothing ever notices, because the checkpoint says it has
already seen it. `main` reproduces exactly that with a deterministic interleaving, then shows the
locked capture surviving the identical interleaving.

Client contract delta: `Projection` gains an optional capability. A projection that does not opt
in behaves exactly as before (rebuild from zero, no persistence). One that does adds a promise:
**a checkpoint is only ever a cache of a prefix of the log** — resuming from it and catching up
must equal a full replay, and if the two ever disagree, the checkpoint is wrong, never the log.

    python3 problems/event-sourcing/extension_2_projection_checkpoints.py
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from solution import (
    BalanceProjection,
    BankAccount,
    InMemoryEventStore,
    Projection,
    ProjectionEngine,
    Repository,
)


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """A read model's state at a global position. Like `Snapshot`, a cache of a fold."""

    name: str
    position: int
    state: dict[str, int]


class CheckpointStore:
    """Latest checkpoint per projection name. Losing it costs a rebuild, not correctness."""

    def __init__(self) -> None:
        self._by_name: dict[str, Checkpoint] = {}
        self._lock = threading.Lock()

    def save(self, checkpoint: Checkpoint) -> None:
        with self._lock:
            existing = self._by_name.get(checkpoint.name)
            if existing is None or existing.position < checkpoint.position:
                self._by_name[checkpoint.name] = checkpoint

    def latest(self, name: str) -> Checkpoint | None:
        with self._lock:
            return self._by_name.get(name)


class Resumable:
    """Mixin: capture and restore `(position, state)` under the projection's own lock.

    It reuses `Projection._lock` on purpose. Introducing a second lock here would be the bug this
    extension is about: mutual exclusion has to be with `handle`, not with other capturers.
    """

    def capture(self: Projection, _between: Callable[[], None] | None = None) -> Checkpoint:
        with self._lock:  # the same lock `handle` holds while it mutates state + position
            if _between is not None:
                _between()  # test seam: let a writer try to interleave here
            return Checkpoint(self.name, self.position, self._capture_state())

    def resume(self: Projection, checkpoint: Checkpoint) -> None:
        with self._lock:
            self._restore_state(checkpoint.state)
            self.position = checkpoint.position

    def _capture_state(self) -> dict[str, int]:
        raise NotImplementedError

    def _restore_state(self, state: dict[str, int]) -> None:
        raise NotImplementedError


class ResumableBalances(Resumable, BalanceProjection):
    """`BalanceProjection` plus the two methods that make it persistable. No core edit."""

    def _capture_state(self) -> dict[str, int]:
        return dict(self.balances)

    def _restore_state(self, state: dict[str, int]) -> None:
        self.balances = dict(state)


def naive_capture(projection: ResumableBalances,
                  _between: Callable[[], None] | None = None) -> Checkpoint:
    """The plausible-looking capture that is wrong: two unsynchronised reads.

    State is read, an event lands, then position is read — so the checkpoint claims to have seen an
    event whose effect is not in the state it carries.
    """
    state = dict(projection.balances)
    if _between is not None:
        _between()
    return Checkpoint(projection.name, projection.position, state)


def main() -> None:
    store = InMemoryEventStore()
    accounts = Repository(store, BankAccount)
    engine = ProjectionEngine(store)
    checkpoints = CheckpointStore()

    for name, opening in (("acct-ada", 1_000), ("acct-grace", 400)):
        account = accounts.create(name)
        account.open(name.removeprefix("acct-").title())
        account.deposit(opening, "opening")
        accounts.save(account)
    accounts_ada = accounts.load("acct-ada")
    accounts_ada.withdraw(250, "rent")
    accounts.save(accounts_ada)

    live = engine.register(ResumableBalances())
    assert live.balances == {"acct-ada": 750, "acct-grace": 400}, live.balances
    assert live.position == store.size == 5
    print(f"live read model at position {live.position}: {live.balances}")

    # A writer that appends from another thread, so it can genuinely interleave with a capture.
    def start_deposit(amount: int) -> threading.Thread:
        def work() -> None:
            account = accounts.load("acct-grace")
            account.deposit(amount, "wire")
            accounts.save(account)  # append -> dispatch -> live.handle(...)
        writer = threading.Thread(target=work)
        writer.start()
        return writer

    def wait_until(predicate: Callable[[], bool]) -> None:
        deadline = time.monotonic() + 2.0
        while not predicate():
            if time.monotonic() > deadline:
                raise AssertionError("interleaving never happened")
            time.sleep(0.001)

    def join(writer: threading.Thread) -> None:
        writer.join(timeout=2.0)
        assert not writer.is_alive(), "writer never completed"

    # --- the bug -------------------------------------------------------------
    # The naive capture holds no lock, so the writer runs to completion between its two reads.
    torn = naive_capture(live, _between=lambda: join(start_deposit(500)))
    assert torn.position == 6, torn.position          # position says "I have seen event 6"
    assert torn.state["acct-grace"] == 400, torn.state  # state does not contain event 6
    print(f"torn checkpoint: position={torn.position} state={torn.state}")

    replay_a = engine.register(ResumableBalances())
    replay_a.resume(torn)
    engine.catch_up(replay_a)
    assert replay_a.balances == {"acct-ada": 750, "acct-grace": 400}, replay_a.balances
    assert live.balances["acct-grace"] == 900, live.balances
    print(f"resumed from torn checkpoint: grace={replay_a.balances['acct-grace']} "
          f"(truth {live.balances['acct-grace']}) — 500 lost, silently and permanently")

    # --- the fix -------------------------------------------------------------
    # Identical interleaving: the writer's append happens *inside* the capture window. The
    # dispatch to `handle` blocks on the projection's lock until the capture releases it, so the
    # checkpoint is a clean prefix and the event is applied immediately afterwards.
    writers: list[threading.Thread] = []

    def append_while_locked() -> None:
        writers.append(start_deposit(300))
        wait_until(lambda: store.size == 7)  # the append landed; `handle` is stuck on our lock

    good = live.capture(_between=append_while_locked)
    join(writers[0])
    assert good.position == 6, good.position
    assert good.state["acct-grace"] == 900, good.state
    assert live.balances["acct-grace"] == 1_200, live.balances  # event 7 landed after the capture
    checkpoints.save(good)
    print(f"safe checkpoint: position={good.position} state={good.state}")

    replay_b = ResumableBalances()
    stored = checkpoints.latest(replay_b.name)
    assert stored is not None
    replay_b.resume(stored)
    folded = engine.register(replay_b)  # register catches up from the resumed position
    assert replay_b.balances == live.balances == {"acct-ada": 750, "acct-grace": 1_200}
    assert replay_b.position == store.size == 7
    print(f"resumed from safe checkpoint: {replay_b.balances} — matches live exactly")

    # The point of a checkpoint: fold a suffix, not the whole log.
    cold = engine.register(ResumableBalances())  # no checkpoint: folds everything
    assert engine.catch_up(cold) == 0 and cold.position == 7
    assert store.size == 7
    warm_folded = 7 - stored.position
    assert warm_folded == 1, warm_folded
    print(f"cold start folds {store.size} events, warm start folds {warm_folded}")

    # And the invariant that keeps a checkpoint honest: resume+catch-up == full replay.
    truth = BalanceProjection()
    for recorded in store.read_all():
        truth.handle(recorded)
    assert replay_b.balances == truth.balances, (replay_b.balances, truth.balances)
    print(f"checkpointed == full replay: {truth.balances}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()

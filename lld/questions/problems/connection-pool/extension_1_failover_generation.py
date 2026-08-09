"""Extension 1 (SDE-1) — Failover generations.

The database fails over to a new host. Every connection in the pool is now pointing at a machine
that is either gone or a demoted replica that will happily serve stale reads. They are all still
"open" as far as the local socket is concerned, so nothing in the pool notices.

The whole point of this extension is that it costs you *nothing* in the pool. `ConnectionFactory`
is already the seam, so a generation stamp is a factory that wraps another factory and hands back
connections that declare themselves invalid once the generation moves on. The pool's existing
"validation failed -> destroy it and get another" path does the rest: the first borrow after a
failover walks the idle stack, retires every stale connection, and creates a fresh one. If you
found yourself adding a `generation` field to `PooledConnection` or an `if pooled.generation !=
self._generation` next to the `max_lifetime` check in `_acquire_usable`, the Strategy seam was not
being used.

Client contract delta: none. `borrow` still returns a connection that is "not known-broken" — the
definition of known-broken just widened to include "minted before the current generation".
Callers see one slightly slower borrow after a failover and nothing else.

    python3 problems/connection-pool/extension_1_failover_generation.py
"""
from __future__ import annotations

from solution import (
    ConnectionFactory,
    ConnectionPool,
    FakeClock,
    FakeConnection,
    FakeConnectionFactory,
    ValidateOnBorrow,
)
from solution import Connection as PooledResource


class Generation:
    """The current epoch. Bumped by whatever notices the failover — a health checker, a
    topology watcher, an admin endpoint. Kept outside the pool on purpose: the pool has no
    business knowing what a failover is."""

    __slots__ = ("value",)

    def __init__(self) -> None:
        self.value = 0

    def failover(self) -> int:
        self.value += 1
        return self.value


class GenerationalConnection(PooledResource):
    """Decorator around a real connection: valid only while its stamp is current.

    Everything else delegates. The pool cannot tell this apart from the connection it wraps,
    which is exactly why it needs no changes.
    """

    __slots__ = ("_inner", "_generation", "generation", "id")

    def __init__(self, inner: PooledResource, generation: Generation) -> None:
        self._inner = inner
        self._generation = generation
        self.generation = generation.value  # the epoch this connection was opened in
        self.id = getattr(inner, "id", -1)  # LeakReport reads `.id`, so keep it visible

    def is_stale(self) -> bool:
        return self.generation != self._generation.value

    def is_valid(self) -> bool:
        return not self.is_stale() and self._inner.is_valid()

    def execute(self, statement: str) -> str:
        return self._inner.execute(statement)

    def close(self) -> None:
        self._inner.close()

    def __repr__(self) -> str:
        return f"<conn {self.id} gen={self.generation}>"


class FailoverAwareFactory(ConnectionFactory):
    """Wraps any factory and stamps what comes out of it with the current generation."""

    name = "failover-aware"

    def __init__(self, inner: ConnectionFactory, generation: Generation) -> None:
        self._inner = inner
        self._generation = generation

    def create(self) -> PooledResource:
        return GenerationalConnection(self._inner.create(), self._generation)


def main() -> None:
    clock = FakeClock()
    epoch = Generation()
    inner = FakeConnectionFactory()
    pool = ConnectionPool(
        FailoverAwareFactory(inner, epoch),
        max_size=3,
        min_idle=3,
        # A stale connection answers "no" to is_valid() locally, so probing costs nothing here.
        # In production you would keep ValidateIfIdleLongerThan and the generation check would
        # still be free, because it never touches the network.
        validation=ValidateOnBorrow(),
        clock=clock,
    )
    assert pool.idle_count == 3 and inner.created == 3, (pool.idle_count, inner.created)
    print(f"warm pool: idle={pool.idle_count} generation={epoch.value}")

    # -- the failover ------------------------------------------------------------------
    epoch.failover()
    borrowed = pool.borrow(borrower="orders-api")
    assert isinstance(borrowed, GenerationalConnection)
    assert borrowed.generation == 1, borrowed.generation
    assert pool.stats.validation_failures == 3, pool.stats.validation_failures
    assert pool.stats.destroyed == 3 and inner.created == 4, (pool.stats.destroyed, inner.created)
    assert borrowed.execute("SELECT 1") == "conn-4:SELECT 1", borrowed.execute("SELECT 1")
    print(
        f"after failover: retired {pool.stats.validation_failures} stale connections, "
        f"borrowed {borrowed!r}"
    )

    # -- a connection borrowed *across* a failover is retired on return, not re-pooled --
    epoch.failover()
    assert borrowed.is_stale() is True
    pool.release(borrowed)
    assert pool.idle_count == 0, pool.idle_count
    assert pool.stats.destroyed == 4, pool.stats.destroyed
    print(f"held across a second failover -> destroyed on release, idle={pool.idle_count}")

    # -- and the pool refills at the current generation ---------------------------------
    fresh = pool.borrow(borrower="orders-api")
    assert isinstance(fresh, GenerationalConnection)
    assert fresh.generation == 2 and fresh.id == 5, (fresh.generation, fresh.id)
    assert fresh.is_valid() is True
    pool.release(fresh)
    assert pool.idle_count == 1 and pool.live_count == 1, (pool.idle_count, pool.live_count)
    print(f"refilled at generation {fresh.generation}: {fresh!r}, idle={pool.idle_count}")

    # -- the ordinary death path still works: the wrapper delegates ---------------------
    victim = pool.borrow()
    assert isinstance(victim, GenerationalConnection)
    raw = victim._inner
    assert isinstance(raw, FakeConnection)
    raw.kill()  # server hung up, generation is fine
    assert victim.is_stale() is False and victim.is_valid() is False
    pool.release(victim)
    assert pool.idle_count == 0 and pool.stats.destroyed == 5, pool.stats.destroyed
    print("server-side hangup still retires normally (stale is a second reason, not the only one)")

    pool.close()
    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

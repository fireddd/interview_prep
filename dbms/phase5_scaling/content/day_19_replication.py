"""
=============================================================================
Day 19 — Replication (leader/follower, sync vs async, lag, read-your-writes)
=============================================================================

Probed at: Uber, Amazon, Stripe, and every "we outgrew one database" story.

Replication keeps COPIES of the data on more than one machine. You do it for
three reasons: (1) READ SCALING — fan reads out across replicas; (2) HIGH
AVAILABILITY — a follower can be promoted if the leader dies; (3) LOCALITY —
put a replica near the users. The catch is that copies drift apart in time, and
that drift (REPLICATION LAG) is the source of almost every replication bug an
interviewer will probe.

We cannot spin up two real machines here, so this file is a clearly-labeled
IN-PROCESS SIMULATION: the "leader" and "follower" are plain Python objects and
the network between them is a queue with an injectable delay. No real sockets,
no threads, no wall-clock sleeps — time comes from a FakeClock so every stale
read is reproducible.

-----------------------------------------------------------------------------
LEADER / FOLLOWER (a.k.a. primary/replica, master/slave)
-----------------------------------------------------------------------------
One node is the LEADER: all writes go to it. It streams an ordered log of
changes (a REPLICATION LOG, keyed by a monotonically increasing LSN — log
sequence number) to one or more FOLLOWERS, which apply the same changes in the
same order and thus (eventually) hold the same data.

        writes                          reads (scaled out)
          |                               ^        ^
          v                               |        |
      +--------+   replication log   +----------+  +----------+
      | LEADER | ------------------> | FOLLOWER |  | FOLLOWER |
      +--------+  (ordered by LSN)   +----------+  +----------+
          ^ reads that need the freshest data go here too

-----------------------------------------------------------------------------
SYNCHRONOUS vs ASYNCHRONOUS  — the core tradeoff
-----------------------------------------------------------------------------
- SYNC: the leader waits for the follower to ACK the write before telling the
  client "committed". Guarantees the follower is current -> a read there is
  fresh. BUT the write is only as fast as the slowest follower, and if that
  follower stalls, writes BLOCK. Nobody runs fully-sync to many replicas.
- ASYNC: the leader commits and replies immediately; the follower catches up
  "soon". Fast and available, but the follower is STALE by the lag window, and
  if the leader dies before shipping the tail of its log, those acked writes
  are LOST (data loss on failover).
- SEMI-SYNC (the common real answer): wait for ONE follower to ack, stream to
  the rest async. Bounds data loss to the async replicas without paying the
  slowest-follower tax on every write.

-----------------------------------------------------------------------------
THE READ-YOUR-WRITES GOTCHA (the one they actually test)
-----------------------------------------------------------------------------
User updates their profile (write -> leader), then reloads the page (read ->
some async follower that has not applied the change yet) and sees the OLD data.
Their own write vanished from their view. This is a broken READ-YOUR-WRITES
(a.k.a. read-after-write) consistency guarantee. Fixes, cheapest first:
  1. Route reads that touch data the user just wrote to the LEADER for a short
     window after their write ("read from leader for N seconds after a write").
  2. Track the write's LSN on the client; only read from a follower whose
     applied LSN >= that LSN (wait or fall back to the leader otherwise).
  3. Sticky routing / monotonic reads so a user never goes "backwards" in time.
This is eventual consistency biting a user who expected to see their own edit.
=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Optional


# --- Injectable clock (deterministic time; never moves on its own) ----------

class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- One replicated change, ordered by LSN ----------------------------------

@dataclass(frozen=True)
class LogEntry:
    lsn: int          # log sequence number: strictly increasing, total order
    key: str
    value: Any
    deliver_at: float  # clock time the follower is allowed to apply it (= lag)


# --- The leader: owns all writes and the authoritative state ----------------

class Leader:
    """The primary. All writes land here first and are the source of truth.

    Each write bumps an LSN and is pushed onto every follower's replication
    link. A synchronous follower is applied inline (the write "waits" for it);
    asynchronous followers are handed the entry to apply later.
    """

    def __init__(self, clock: FakeClock):
        self._clock = clock
        self._data: dict[str, Any] = {}
        self._lsn = 0
        self._followers: list["Follower"] = []

    def add_follower(self, follower: "Follower") -> None:
        self._followers.append(follower)

    def write(self, key: str, value: Any) -> int:
        """Apply locally, then ship to followers. Returns the write's LSN."""
        self._lsn += 1
        self._data[key] = value
        for f in self._followers:
            entry = LogEntry(self._lsn, key, value,
                             deliver_at=self._clock.now() + f.lag)
            if f.synchronous:
                f.apply(entry)          # SYNC: applied before we return
            else:
                f.enqueue(entry)        # ASYNC: sits in the link until lag passes
        return self._lsn

    def read(self, key: str) -> Optional[Any]:
        """Reads from the leader are always fresh (read-your-writes safe)."""
        return self._data.get(key)

    @property
    def lsn(self) -> int:
        return self._lsn


# --- A follower: applies the log in order, possibly behind by `lag` ---------

class Follower:
    """A read replica. Applies the leader's log IN LSN ORDER.

    `lag` is the async replication delay in seconds: an entry becomes visible
    only once clock.now() >= entry.deliver_at. A synchronous follower has the
    leader apply entries inline, so it is never behind.
    """

    def __init__(self, name: str, clock: FakeClock,
                 lag: float = 0.0, synchronous: bool = False):
        self.name = name
        self._clock = clock
        self.lag = lag
        self.synchronous = synchronous
        self._data: dict[str, Any] = {}
        self._link: deque[LogEntry] = deque()   # in-flight entries (the network)
        self.applied_lsn = 0

    def enqueue(self, entry: LogEntry) -> None:
        self._link.append(entry)

    def apply(self, entry: LogEntry) -> None:
        self._data[entry.key] = entry.value
        self.applied_lsn = entry.lsn

    def catch_up(self) -> int:
        """Apply every in-flight entry whose delivery time has arrived.

        Called implicitly on read; returns how many entries were applied. This
        is where lag turns into staleness: entries still in `_link` are writes
        the leader has committed but this follower cannot see yet.
        """
        now = self._clock.now()
        applied = 0
        while self._link and self._link[0].deliver_at <= now:
            self.apply(self._link.popleft())
            applied += 1
        return applied

    def read(self, key: str) -> Optional[Any]:
        self.catch_up()
        return self._data.get(key)

    def lag_entries(self) -> int:
        """Committed-but-not-yet-visible writes = the current lag depth."""
        now = self._clock.now()
        return sum(1 for e in self._link if e.deliver_at > now)


def replication_lag_lsn(leader: Leader, follower: Follower) -> int:
    """Importable helper: how many LSNs the follower is BEHIND the leader.

    0 means caught up. This is the metric you page on in production
    ("replica lag") — deterministic here because time is a FakeClock.
    """
    follower.catch_up()
    return leader.lsn - follower.applied_lsn


# --- Demos ------------------------------------------------------------------

def demo_async_stale_read() -> None:
    print("Demo 1: async replication -> a STALE read from the follower")
    clock = FakeClock(1000.0)
    leader = Leader(clock)
    replica = Follower("replica-1", clock, lag=2.0, synchronous=False)
    leader.add_follower(replica)

    lsn = leader.write("profile:42", "name=Ada")
    print(f"  leader committed write LSN={lsn}; leader reads -> {leader.read('profile:42')!r}")
    # No time has passed: the entry is still traveling the async link.
    stale = replica.read("profile:42")
    print(f"  follower read at t={clock.now()} -> {stale!r}  (STALE: lag not elapsed)")
    assert leader.read("profile:42") == "name=Ada"
    assert stale is None                     # the write is invisible to the replica
    assert replication_lag_lsn(leader, replica) == 1

    clock.advance(2.0)                        # lag window elapses
    fresh = replica.read("profile:42")
    print(f"  follower read at t={clock.now()} -> {fresh!r}  (caught up)")
    assert fresh == "name=Ada"
    assert replication_lag_lsn(leader, replica) == 0


def demo_sync_vs_async() -> None:
    print("Demo 2: a SYNCHRONOUS follower is never behind (no lag window)")
    clock = FakeClock(0.0)
    leader = Leader(clock)
    sync_replica = Follower("sync", clock, lag=0.0, synchronous=True)
    async_replica = Follower("async", clock, lag=5.0, synchronous=False)
    leader.add_follower(sync_replica)
    leader.add_follower(async_replica)

    leader.write("order:1", "PLACED")
    # Sync follower applied inline during the write -> immediately visible.
    assert sync_replica.read("order:1") == "PLACED"
    # Async follower is still lagging by 5s.
    assert async_replica.read("order:1") is None
    print(f"  sync replica sees it now; async replica lag = "
          f"{async_replica.lag_entries()} entry(ies)")
    print("  tradeoff: sync = fresh but the write waits for the slowest ack;")
    print("            async = fast but readers can see stale data.")


def demo_read_your_writes() -> None:
    print("Demo 3: read-your-writes — the bug and the leader-read fix")
    clock = FakeClock(500.0)
    leader = Leader(clock)
    replica = Follower("replica-1", clock, lag=3.0, synchronous=False)
    leader.add_follower(replica)

    # A user updates their own profile...
    write_lsn = leader.write("profile:me", "bio=hello world")
    # ...and immediately reloads. Naive routing sends the read to a follower:
    naive = replica.read("profile:me")
    print(f"  BUG: user's reload hits the follower -> {naive!r} (their edit vanished)")
    assert naive is None

    # Fix 1: route reads to the leader until the follower's LSN catches up.
    if replica.applied_lsn < write_lsn:
        fixed = leader.read("profile:me")
    else:
        fixed = replica.read("profile:me")
    print(f"  FIX: read-your-writes routes to the leader -> {fixed!r}")
    assert fixed == "bio=hello world"


def main() -> None:
    demo_async_stale_read()
    print()
    demo_sync_vs_async()
    print()
    demo_read_your_writes()
    print("\nAll replication demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Leader/follower: writes go to ONE leader, which ships an LSN-ordered log to
#   followers that replay it. Followers scale reads and stand by for failover.
# - Sync = follower acks before commit (fresh reads, but the write waits for the
#   slowest follower and blocks if it stalls). Async = commit now, catch up soon
#   (fast + available, but stale reads and possible data loss on leader failure).
#   Semi-sync (ack ONE follower, stream the rest async) is the usual compromise.
# - Replication lag is the gap between what the leader committed and what a
#   follower has applied (here: leader.lsn - follower.applied_lsn). It is the
#   root of stale reads; you monitor and alert on it.
# - Read-your-writes breaks when a user's own write goes to the leader but their
#   next read hits a lagging follower. Fix by reading from the leader for a
#   window after a write, or gating follower reads on applied_lsn >= write_lsn.
# - Real engines (Postgres streaming replication, MySQL binlog, DynamoDB global
#   tables) differ in log format and failover, but the lag/staleness tradeoff
#   modeled here is identical — that tradeoff is what the interviewer is probing.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - MySQL manual — "Semisynchronous Replication" — why waiting for ONE
#   replica's ack bounds data loss without the slowest-follower tax —
#   https://dev.mysql.com/doc/refman/8.0/en/replication-semisync.html
# - PostgreSQL manual — "Synchronous Replication" — synchronous_commit plus
#   quorum standbys ('ANY 2 (s1, s2, s3)') turning async streaming into sync —
#   https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION
# - Jepsen — "Read Your Writes" — the exact consistency model behind the
#   reload-shows-old-data gotcha, and why it is only "sticky available" —
#   https://jepsen.io/consistency/models/read-your-writes
# =============================================================================

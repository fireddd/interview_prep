"""
=============================================================================
CAPSTONE — Coordination Kernel (one KV core, every recipe on top)
=============================================================================

Probed at: Google, Confluent, Uber, Amazon (EKS), HashiCorp-style infra, DE Shaw.

Phase 3 taught three coordination systems — ZooKeeper (day 08), etcd (day 09),
and Consul (day 10) — and the punchline is that they are the SAME small idea:
a replicated key-value core with revisions, leases, ephemeral keys, and
watches, out of which you BUILD leader election, distributed locks, a service
registry, and config distribution. This capstone builds that core once and
then derives every recipe from it, including the two failure modes that
separate a senior answer from a junior one: the ZOMBIE LEADER (fencing) and
the MINORITY PARTITION (quorum).

IMPORTANT — this is an IN-PROCESS SIMULATION. There is no Raft/ZAB engine, no
disk WAL, no network, no real ensemble. Lease expiry runs on an INJECTED clock
(no wall clock, no sleeps). A real deployment adds fsync-to-disk of the log on
a quorum before ack, randomized election timeouts, log replication, and gossip
(SWIM). We model the MECHANISM so the recipes and their failure modes are
deterministic and testable — never claim this *is* etcd/ZooKeeper/Consul.

-----------------------------------------------------------------------------
THE KV CORE (etcd-shaped)
-----------------------------------------------------------------------------
  - A single monotonically increasing REVISION stamps every write (MVCC).
  - A LEASE has a TTL; keys attached to a lease are EPHEMERAL and vanish the
    instant the lease expires unless it is kept alive.
  - create-only put (put-if-absent) is the atomic primitive every recipe needs.
  - WATCHES fire on any change to a key.

-----------------------------------------------------------------------------
RECIPES DERIVED FROM THE CORE
-----------------------------------------------------------------------------
  Leader election : campaign = create-only put of /leader with a lease. Exactly
                    one winner; when its lease expires the key vanishes and a
                    new leader is elected. The winning revision is a FENCING
                    TOKEN — a stale (zombie) leader's old token is rejected.
  Distributed lock: same create-only put on a lock key -> mutual exclusion.
  Service registry: register = ephemeral key under a lease kept alive by health
                    checks; an unhealthy instance stops renewing and is auto-
                    deregistered when its lease expires.
  Quorum          : a write commits only with a MAJORITY of members reachable;
                    a minority partition cannot commit.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --- Injected clock ---------------------------------------------------------

class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


# --- The KV core: revisions, leases, ephemeral keys, watches ----------------

@dataclass
class KeyValue:
    value: str
    mod_revision: int
    lease_id: int | None


@dataclass
class Lease:
    lease_id: int
    ttl: float
    expiry: float


class KVStore:
    """A replicated-KV MODEL with MVCC revisions and leases. Every recipe in
    this file is built purely from grant_lease / put(create_only) / get /
    watch — exactly how ZooKeeper, etcd, and Consul expose coordination."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.revision = 0
        self._data: dict[str, KeyValue] = {}
        self._leases: dict[int, Lease] = {}
        self._lease_seq = 0
        self._watches: list[tuple[str, list]] = []  # (key, event-list)

    # -- leases --
    def grant_lease(self, ttl: float) -> int:
        self._lease_seq += 1
        self._leases[self._lease_seq] = Lease(self._lease_seq, ttl,
                                              self.clock.now() + ttl)
        return self._lease_seq

    def keep_alive(self, lease_id: int) -> None:
        lease = self._leases.get(lease_id)
        if lease is not None:
            lease.expiry = self.clock.now() + lease.ttl

    def _reap(self) -> None:
        """Expire leases and delete their ephemeral keys. Called before every
        read/write so expiry is observed lazily but deterministically."""
        now = self.clock.now()
        dead = [lid for lid, ls in self._leases.items() if ls.expiry <= now]
        for lid in dead:
            del self._leases[lid]
        if not dead:
            return
        dead_set = set(dead)
        for key in [k for k, kv in self._data.items() if kv.lease_id in dead_set]:
            del self._data[key]
            self._fire(key, "DELETE", None)

    # -- writes / reads --
    def put(self, key: str, value: str, lease_id: int | None = None,
            create_only: bool = False) -> int | None:
        """Write key=value. With create_only, fail (return None) if the key
        already exists — the atomic put-if-absent every recipe relies on.
        Returns the new revision on success."""
        self._reap()
        if create_only and key in self._data:
            return None
        self.revision += 1
        self._data[key] = KeyValue(value, self.revision, lease_id)
        self._fire(key, "PUT", value)
        return self.revision

    def get(self, key: str) -> KeyValue | None:
        self._reap()
        return self._data.get(key)

    def delete(self, key: str) -> None:
        self._reap()
        if key in self._data:
            del self._data[key]
            self._fire(key, "DELETE", None)

    # -- watches --
    def watch(self, key: str) -> list:
        events: list = []
        self._watches.append((key, events))
        return events

    def _fire(self, key: str, kind: str, value: str | None) -> None:
        for wkey, events in self._watches:
            if wkey == key:
                events.append((kind, value, self.revision))


# --- Recipe: leader election with a fencing token ---------------------------

@dataclass
class LeaderCert:
    node_id: str
    lease_id: int
    token: int  # the revision at which leadership was won = fencing token


class Election:
    """Leader election as a create-only put of a well-known key under a lease.
    Exactly one campaigner wins; the winning revision is the fencing token."""

    def __init__(self, kv: KVStore, key: str = "/leader") -> None:
        self.kv = kv
        self.key = key

    def campaign(self, node_id: str, ttl: float) -> LeaderCert | None:
        lease = self.kv.grant_lease(ttl)
        rev = self.kv.put(self.key, node_id, lease_id=lease, create_only=True)
        if rev is None:
            return None  # someone already holds leadership
        return LeaderCert(node_id, lease, token=rev)

    def current_leader(self) -> str | None:
        kv = self.kv.get(self.key)
        return kv.value if kv else None


class FencedResource:
    """A downstream resource (e.g. a storage write) that only obeys the leader
    with the HIGHEST fencing token it has seen. A zombie leader whose lease
    expired campaigns no more, so its token is stale and its writes bounce —
    this is the fix for the classic 'two leaders' safety bug."""

    def __init__(self) -> None:
        self.value: str | None = None
        self.max_token = 0

    def write(self, token: int, value: str) -> bool:
        if token < self.max_token:
            return False  # fenced out: an older leader is talking
        self.max_token = token
        self.value = value
        return True


# --- Recipe: distributed lock -----------------------------------------------

class DistributedLock:
    """Mutual exclusion via the same create-only put. acquire() succeeds for
    exactly one holder; others fail until the lock key is released or its lease
    expires."""

    def __init__(self, kv: KVStore, key: str = "/lock") -> None:
        self.kv = kv
        self.key = key

    def acquire(self, holder: str, ttl: float) -> bool:
        lease = self.kv.grant_lease(ttl)
        return self.kv.put(self.key, holder, lease_id=lease,
                           create_only=True) is not None

    def release(self) -> None:
        self.kv.delete(self.key)


# --- Recipe: service registry with health-driven deregistration -------------

class ServiceRegistry:
    """Instances register as ephemeral keys under a lease renewed by passing
    health checks. Stop renewing (unhealthy) and the instance auto-deregisters
    when its lease expires — no central reaper needed."""

    def __init__(self, kv: KVStore) -> None:
        self.kv = kv
        self._leases: dict[str, int] = {}

    def register(self, service: str, addr: str, ttl: float) -> None:
        lease = self.kv.grant_lease(ttl)
        self._leases[addr] = lease
        self.kv.put(f"/svc/{service}/{addr}", addr, lease_id=lease)

    def heartbeat(self, addr: str) -> None:
        self.kv.keep_alive(self._leases[addr])

    def discover(self, service: str) -> list[str]:
        self.kv._reap()
        prefix = f"/svc/{service}/"
        return sorted(kv.value for k, kv in self.kv._data.items()
                      if k.startswith(prefix))


# --- Recipe: quorum -- a minority partition cannot commit -------------------

class QuorumCluster:
    """A write commits only when a MAJORITY of members acknowledge. A minority
    partition (fewer than floor(N/2)+1 reachable) cannot make progress — the
    safety property that prevents split-brain writes."""

    def __init__(self, members: list[str]) -> None:
        self.members = members
        self.committed: list[str] = []

    def majority(self) -> int:
        return len(self.members) // 2 + 1

    def write(self, value: str, reachable: set[str]) -> bool:
        acks = len(reachable & set(self.members))
        if acks >= self.majority():
            self.committed.append(value)
            return True
        return False


# --- Demos ------------------------------------------------------------------

def demo_ephemeral_key_expiry() -> None:
    print("Demo 1: ephemeral key vanishes when its lease expires (injected clock)")
    clock = FakeClock(now=0.0)
    kv = KVStore(clock)
    lease = kv.grant_lease(ttl=10)
    kv.put("/session/n1", "alive", lease_id=lease)
    assert kv.get("/session/n1") is not None
    kv.keep_alive(lease)          # renew at t=0 -> expiry pushes to 10
    clock.advance(9)
    assert kv.get("/session/n1") is not None, "still within TTL"
    clock.advance(2)              # t=11 > 10, no more renewals
    assert kv.get("/session/n1") is None, "ephemeral key gone after lease expiry"
    print("  key survived while lease renewed, then vanished at t=11 (TTL 10)")


def demo_watch_fires_on_change() -> None:
    print("Demo 2: a watch fires on every change to its key")
    clock = FakeClock()
    kv = KVStore(clock)
    events = kv.watch("/config/rate_limit")
    kv.put("/config/rate_limit", "100")
    kv.put("/config/rate_limit", "200")
    kinds = [(k, v) for (k, v, _rev) in events]
    assert kinds == [("PUT", "100"), ("PUT", "200")], kinds
    print(f"  watcher observed: {kinds}")


def demo_leader_election_and_failover() -> None:
    print("Demo 3: one leader at a time; leader dies -> new leader elected")
    clock = FakeClock()
    kv = KVStore(clock)
    el = Election(kv)
    a = el.campaign("node-A", ttl=10)
    b = el.campaign("node-B", ttl=10)   # loses: /leader already held
    assert a is not None and b is None, "exactly one leader"
    assert el.current_leader() == "node-A"
    print(f"  node-A won leadership (token={a.token}); node-B lost")

    clock.advance(11)  # A's lease expires; A didn't keep it alive
    c = el.campaign("node-C", ttl=10)
    assert c is not None and el.current_leader() == "node-C", "failover to C"
    assert c.token > a.token, "new leader has a strictly higher fencing token"
    print(f"  A's lease expired -> node-C elected (token={c.token} > {a.token})")


def demo_zombie_leader_is_fenced() -> None:
    print("Demo 4: a stale (zombie) leader whose lease expired is fenced out")
    clock = FakeClock()
    kv = KVStore(clock)
    el = Election(kv)
    resource = FencedResource()

    old = el.campaign("old-leader", ttl=10)
    assert resource.write(old.token, "written-by-old"), "old leader writes fine"

    # old-leader is partitioned and its lease expires; it does NOT know yet.
    clock.advance(11)
    new = el.campaign("new-leader", ttl=10)
    assert new is not None and new.token > old.token
    assert resource.write(new.token, "written-by-new"), "new leader writes fine"

    # Zombie old-leader wakes up and tries to write with its STALE token.
    accepted = resource.write(old.token, "zombie-write")
    assert accepted is False, "fencing rejected the stale leader"
    assert resource.value == "written-by-new", "state not corrupted by zombie"
    print(f"  zombie old-leader (token={old.token}) fenced; "
          f"resource still holds new leader's write")


def demo_distributed_lock() -> None:
    print("Demo 5: distributed lock gives mutual exclusion (no two holders)")
    clock = FakeClock()
    kv = KVStore(clock)
    lock = DistributedLock(kv)
    assert lock.acquire("worker-1", ttl=30) is True
    assert lock.acquire("worker-2", ttl=30) is False, "lock already held"
    lock.release()
    assert lock.acquire("worker-2", ttl=30) is True, "acquirable after release"
    print("  worker-1 held the lock, worker-2 blocked, then acquired post-release")


def demo_service_registry_health_deregistration() -> None:
    print("Demo 6: registry auto-deregisters an instance that stops heart-beating")
    clock = FakeClock()
    kv = KVStore(clock)
    reg = ServiceRegistry(kv)
    reg.register("api", "10.0.0.1", ttl=5)
    reg.register("api", "10.0.0.2", ttl=5)
    assert reg.discover("api") == ["10.0.0.1", "10.0.0.2"]

    # .1 keeps heart-beating; .2 goes unhealthy (stops renewing).
    clock.advance(4)
    reg.heartbeat("10.0.0.1")
    clock.advance(2)   # t=6: .2's lease (expiry 5) has expired; .1 renewed to 9
    assert reg.discover("api") == ["10.0.0.1"], "unhealthy instance deregistered"
    print("  .2 stopped heart-beating -> deregistered; discovery returns only .1")


def demo_quorum_minority_cannot_commit() -> None:
    print("Demo 7: writes need a majority; a minority partition cannot commit")
    cluster = QuorumCluster(["n1", "n2", "n3", "n4", "n5"])
    assert cluster.majority() == 3
    # Majority side (3 of 5) commits.
    assert cluster.write("v1", reachable={"n1", "n2", "n3"}) is True
    # Minority side (2 of 5) cannot.
    assert cluster.write("v2", reachable={"n4", "n5"}) is False
    assert cluster.committed == ["v1"], cluster.committed
    print("  3/5 reachable committed 'v1'; 2/5 minority rejected 'v2' (no split-brain)")


def main() -> None:
    demo_ephemeral_key_expiry()
    print()
    demo_watch_fires_on_change()
    print()
    demo_leader_election_and_failover()
    print()
    demo_zombie_leader_is_fenced()
    print()
    demo_distributed_lock()
    print()
    demo_service_registry_health_deregistration()
    print()
    demo_quorum_minority_cannot_commit()
    print("\nCapstone passed: MVCC leases + ephemeral keys, watches, leader election "
          "+ failover, fencing against zombie leaders, locks, health-driven "
          "deregistration, and quorum safety all proven from one KV core.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - One KV core (revisions + leases + create-only put + watches) is enough to
#   build leader election, locks, a service registry, and config distribution —
#   that's why ZooKeeper/etcd/Consul are interchangeable at the recipe level.
# - Ephemeral keys tied to a lease are the liveness primitive: stop renewing and
#   the key vanishes, which auto-deregisters dead sessions with no central reaper.
# - Leader election is a create-only put; the winning revision is a FENCING TOKEN.
# - A lease expiring does NOT tell the old leader it lost — you MUST fence with a
#   monotonic token so a partitioned 'zombie' leader's late writes are rejected.
# - Quorum is the anti-split-brain rule: a write needs floor(N/2)+1 acks, so a
#   minority partition cannot commit and two partitions can't both make progress.
# =============================================================================

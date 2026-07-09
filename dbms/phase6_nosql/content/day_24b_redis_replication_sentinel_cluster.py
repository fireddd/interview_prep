"""
=============================================================================
Day 24b — Redis in Production: Persistence, Replication, Sentinel, Cluster
=============================================================================

Probed at: Uber, Stripe, Twitter, Discord, Robinhood, DoorDash — the follow-up
questions after you say "I'd put it in Redis."

Day 24 covered Redis as a data-structure server: which type solves which
problem, TTL, eviction, cache-aside, pub/sub. Every one of those answers assumed
a single Redis process that never dies and holds the whole dataset. This file is
about what happens when that assumption breaks — which is the entire second half
of a Redis interview.

Four questions, in the order they get asked:
  1. The box reboots. What survived?           -> PERSISTENCE (RDB / AOF)
  2. The box dies. Who has a copy?             -> REPLICATION (async, lossy)
  3. Who notices, and who promotes a replica?  -> SENTINEL
  4. The data doesn't fit on one box.          -> CLUSTER (16384 hash slots)
And running underneath all four: "Redis is single-threaded, so I don't need
locks, right?" — the most common and most expensive misconception on the list.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No sockets, no fork(2), no
RESP protocol, no clock. Failures are injected explicitly. We model the STATE
MACHINES and the CONSISTENCY ARGUMENTS, which is the part being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) PERSISTENCE

   RDB — a point-in-time snapshot. On a trigger (`save 900 1`), Redis calls
   fork(). Parent and child share memory pages copy-on-write; the parent keeps
   serving, the child walks the dataset and writes a compact binary file, then
   atomically renames it over the old one.
     - COW is the thing to understand: pages are shared until the PARENT WRITES
       one, at which point the kernel copies it. So the memory overhead is
       proportional to the WRITE RATE DURING THE SNAPSHOT, not to the dataset.
       Idle box: near-zero overhead. Write-heavy 50 GB box: up to ~2x RSS, and
       that is how people OOM their Redis.
     - You lose everything since the last snapshot: minutes.

   AOF — an append-only log of every write command, in RESP.
     - `appendfsync always`   : fsync per command. Lose <=1 command. Slow.
     - `appendfsync everysec` : fsync once/sec on a background thread. Lose <=1s.
       This is the recommended setting.
     - `appendfsync no`       : the OS decides (~30s). Fast, and you will cry.
     - AOF grows without bound (a counter INCR'd a million times is a million
       commands). AOF REWRITE forks a child that reads the CURRENT dataset and
       writes the minimal command sequence to rebuild it (one SET, not 1M INCRs),
       while the parent buffers new commands to append at the end.

   Run BOTH. On restart Redis loads the AOF if it exists, because it is more
   complete (~1s stale vs. minutes). The RDB stays useful as a compact backup
   and for seeding replicas.

b) REPLICATION — one master, N replicas, ASYNCHRONOUS

   Every replica holds the FULL dataset (this is not sharding). Replicas are
   read-only by default. The write path:

       client -> master: SET k v
       master: apply in memory
       master -> client: +OK              <-- the write is "done" HERE
       master -> replicas: SET k v        <-- afterwards, in the background

   The gap between line 3 and line 4 is REPLICATION LAG, and it is a data-loss
   window: writes the master acked but had not yet streamed are GONE if it dies.
   Redis has no ISR concept like Kafka's — replicas are always a little behind.

   Catching up: the master keeps a REPLICATION BACKLOG, an in-memory ring buffer
   (default 1MB) of recent commands, and a global replication offset.
     - PARTIAL SYNC (PSYNC <replid> <offset>): the replica's offset is still in
       the backlog -> stream just the missing bytes. Fast.
     - FULL SYNC (PSYNC ? -1, or the offset has fallen out of the ring): the
       master forks an RDB, ships it, then ships everything buffered since. Slow
       and expensive.
   Size the backlog as `write_throughput x tolerable_disconnect`. Too small and a
   two-second network blip triggers a full resync of a 40 GB dataset.

   Safety nets, NOT guarantees: `min-replicas-to-write 1` + `min-replicas-max-lag
   10` make the master REFUSE writes if no replica has acked within 10s. `WAIT
   numreplicas timeout` blocks until N replicas ack the writes so far. Neither
   makes replication synchronous; both bound the loss.

c) SENTINEL — failure detection + failover + service discovery

   Sentinel is a separate process (run >=3, odd, for quorum). It does NOT proxy
   data. There is NO VIP: unlike the MariaDB/LVS setup where a virtual IP floats
   to the new primary and the app never notices, in Redis the MASTER'S ADDRESS
   CHANGES and the client must be told. That is why you need a Sentinel-aware
   client library.

       t=0    master dies
       t~5s   each Sentinel misses PINGs past down-after-milliseconds
              -> marks it SDOWN (Subjectively Down)
       t~5s   Sentinels ask each other; once a QUORUM agrees
              -> ODOWN (Objectively Down)
       t~6s   Sentinels elect a leader among themselves (Raft-like vote).
              Exactly one Sentinel runs the failover.
       t~6s   leader picks the best replica: drop unreachable ones, then order by
              replica-priority, then by largest replication OFFSET (least data
              loss), then by smallest runid.
       t~7s   REPLICAOF NO ONE on the winner -> it is the new master
              REPLICAOF <new> on the others
       t~7s   publish "+switch-master" on Sentinel's pub/sub channel
       t~7s   the client library sees it, drains its pool, reconnects
       Total: ~5-10s, dominated by the DETECTION window, not the promotion.

   Note the quorum is used for two different things: `quorum` config = how many
   Sentinels must agree the master is down (ODOWN). A MAJORITY of all Sentinels
   is separately required to authorize the failover. With 2 Sentinels and one
   down, the survivor can never get a majority — hence 3.

d) CLUSTER — sharding, and its own failover

   REPLICATION != SHARDING. Replication: every node has ALL the data (HA + read
   scaling), capped by one machine's RAM. Sharding: every master has DIFFERENT
   data (horizontal scale). Cluster gives you both: N masters, each with replicas.

   The keyspace is 16384 HASH SLOTS. `slot = CRC16(key) mod 16384`. Each master
   owns a slot range. There is NO PROXY: the client downloads the slot->node map
   (`CLUSTER SLOTS`), caches it, computes the slot LOCALLY on every command, and
   connects directly to the owner. The client IS the router ("smart client").

     MOVED <slot> <ip:port>  permanent: the slot lives elsewhere now. Update
                             your cached map (re-fetch it) and retry.
     ASK <slot> <ip:port>    temporary: this slot is MID-MIGRATION and this
                             particular key has already moved. Send ASKING then
                             the command to the target. Do NOT update the cache —
                             the next key in that slot may still be here.

   Multi-key commands (MGET, SINTER, MULTI over several keys) only work when all
   keys are in the SAME slot; otherwise CROSSSLOT error. HASH TAGS force it: only
   the substring inside the first `{...}` is hashed, so `{user:42}:profile` and
   `{user:42}:sessions` land on the same node. Beware: over-tagging recreates a
   hot shard.

   Failover is built in — masters gossip, a majority of MASTERS marks a peer
   failed, and its replica promotes itself. No Sentinel. Clients discover the new
   owner through a MOVED redirect. Note: a Cluster client library and a Sentinel
   client library are different code paths; you cannot point one at the other.

e) ATOMICITY — the misconception

   "Single-threaded" means COMMAND EXECUTION is serial: no two commands
   interleave. It does NOT mean your multi-command business logic is atomic.
   Between your GEOSEARCH and your SET, another connection's command runs.
   (Since 6.0 there are I/O threads for socket read/write, and background threads
   for RDB fork / AOF fsync / lazy free — but one command loop.)

     PIPELINING     N commands, 1 round trip. NOT atomic. Other clients
                    interleave. It is a latency optimization, nothing more.
     MULTI/EXEC     commands are QUEUED, then EXEC runs them back-to-back with
                    no interleaving. Gives ISOLATION but NOT atomicity: there is
                    NO ROLLBACK. If one command errors, the others still apply.
     WATCH+MULTI    optimistic locking / CAS. WATCH a key, read it, decide, then
                    MULTI/EXEC. If any watched key changed in between, EXEC
                    returns nil and nothing ran. You retry the whole thing.
     LUA / FUNCTION the entire script runs as one indivisible unit, and you can
                    read, branch and write inside it. True check-then-act
                    atomicity. Cost: it blocks the whole server — keep it short.

   And the workhorse: `SET lock:x <uuid> NX EX 30`. NX makes acquire atomic; EX
   bounds the damage if the holder crashes. Release must be a Lua script (GET,
   compare uuid, DEL) because those three steps are otherwise interleavable and
   you would delete someone else's lock. REDLOCK (quorum across N independent
   Redis instances) is contested — Kleppmann's critique is that it leans on
   bounded clock drift and pause times. For correctness-critical locks use
   ZooKeeper/etcd (real consensus + fencing tokens); for the common case a
   single-instance SET NX with a fencing token is fine.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Sentinel: the dataset fits comfortably in one machine's RAM, and you want HA
  plus read scaling. This is most deployments. Simpler; no slot management, no
  CROSSSLOT surprises, full multi-key semantics.
- Cluster: the dataset exceeds one machine's RAM, OR write throughput exceeds one
  master. Only then — you pay in operational complexity.
- AOF everysec + RDB: any Redis whose loss would hurt. Pure caches can run with
  no persistence at all and restart cold.
- Lua / SET NX: whenever a read-then-write across commands must be atomic.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Don't treat Redis as a system of record. Replication is async and failover is
  lossy BY DESIGN: an acked write can vanish. If losing it is unacceptable, the
  durable copy lives elsewhere and Redis is a derived view.
- Don't use Cluster when Sentinel would do. You lose cross-slot transactions and
  multi-key commands, and gain slot migration as a permanent operational chore.
- Don't run 2 Sentinels. No majority is reachable after one dies, so failover
  never fires and you have the complexity with none of the benefit.
- Don't put a long Lua script (or `KEYS *`, or a big `ZUNIONSTORE`) on a hot
  instance — the single command loop means one slow command stalls everybody.
- Don't reach for Redlock to protect money. Use a database transaction, or a
  fencing token the resource itself validates.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- `master_link_status` and `master_repl_offset` minus each replica's offset:
  REPLICATION LAG. This is your data-loss window, in bytes.
- `sync_full` / `sync_partial_err` — a rising full-sync count means the
  replication backlog is too small; each one forks the master.
- `rdb_last_bgsave_status`, `aof_last_bgrewrite_status`, and `rdb_changes_since_
  last_save`. A failing bgsave is silent until you need the file.
- `used_memory` vs `maxmemory`, `mem_fragmentation_ratio`, and `evicted_keys`.
  Eviction on a store (rather than a cache) means you are losing data.
- `blocked_clients`, `instantaneous_ops_per_sec`, and the SLOWLOG. One slow
  command on a single-threaded server is a latency incident for every client.
- `latency_percentiles_usec`, `connected_clients`, and Sentinel's
  `+sdown`/`+odown`/`+switch-master` events. Alert on switch-master.
- Cluster: `cluster_state`, slots assigned/failed, and MOVED/ASK redirect rates
  (a high steady MOVED rate means clients have a stale map).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Redis is single-threaded, so I don't need a lock. Right?"
   Wrong, and it's the classic. Each COMMAND is atomic; your multi-command logic
   is not. Two pods can both run GEOSEARCH, both see driver X free, and both
   claim him. You need `SET NX` (make claiming a single atomic command) or a Lua
   script (make the whole check-then-act one command). Python's GIL doesn't save
   you either — it's per-process, and it's released across the I/O await anyway.

Q: "Can Redis lose an acknowledged write?"
   Yes. Replication is asynchronous: the master replies +OK before streaming to
   replicas. If it dies with unreplicated writes and Sentinel promotes a replica,
   those writes are gone. `min-replicas-to-write` and `WAIT` bound the window but
   don't close it. This is a deliberate latency trade, and it's why Redis isn't
   your ledger.

Q: "MULTI/EXEC is a transaction like in SQL?"
   No. It guarantees no interleaving (isolation), not all-or-nothing (atomicity).
   There is no rollback: a command that fails at EXEC time returns an error and
   the rest still execute. For genuine all-or-nothing you write a Lua script and
   decide inside it, or use WATCH to abort before any of it runs.

Q: "How would you atomically check a balance and deduct?"
   WATCH balance; GET it; decide; MULTI; SET; EXEC. If anyone touched the key
   between WATCH and EXEC, EXEC returns nil and you retry — optimistic locking.
   Or one Lua script that reads, compares and writes, which is a single atomic
   unit and needs no retry loop.

Q: "MOVED vs ASK?"
   MOVED is permanent: the slot has been reassigned; update your cached slot map.
   ASK is transient: the slot is mid-migration and THIS key already moved; send
   ASKING + the command to the target and DON'T touch your cache, because the
   next key in that slot may still live on the source.

Q: "Sentinel or Cluster?"
   Sentinel if the data fits in one node's RAM: it's replication + automatic
   failover + client discovery, and you keep multi-key commands. Cluster once you
   outgrow one node's RAM or one master's write throughput: 16384 hash slots,
   smart clients, built-in failover — at the cost of CROSSSLOT and slot migration.

Q: "Why 3 Sentinels?"
   A majority of Sentinels must authorize a failover. With 2, losing one leaves
   the survivor unable to reach a majority, so no failover ever happens. Odd
   numbers avoid split votes.

Q: "Sentinel vs the LVS/VIP approach you used for MariaDB?"
   LVS floats a virtual IP via VRRP: server-side routing, the client keeps
   talking to one stable address and never learns a failover happened — any
   driver works. Sentinel is client-side discovery: the address changes, the
   client must ask Sentinel and reconnect, so it needs a Sentinel-aware library.
   LVS is simpler for the app; Sentinel gives the client topology knowledge (it
   can also discover replicas for read scaling). See Day 22d.

=============================================================================
SIMULATION (a model, not a real server)
=============================================================================
Below: the real CRC16-XMODEM used by Redis Cluster plus hash-tag extraction; a
replication backlog with PSYNC partial-vs-full sync; an async master/replica pair
that LOSES an acked write on failover; a Sentinel quorum running SDOWN -> ODOWN
-> leader election -> promote-highest-offset; a Cluster with MOVED and ASK
redirects, hash tags and CROSSSLOT; MULTI/EXEC proving there is no rollback;
WATCH proving optimistic-lock abort; and the ride-matching double-assignment race
fixed with SET NX.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


# =============================================================================
# Cluster key routing — the real algorithm
# =============================================================================
SLOT_COUNT = 16384


def crc16(data: bytes) -> int:
    """CRC-16/XMODEM (poly 0x1021, init 0x0000) — exactly what Redis Cluster uses.

    Bitwise, not table-driven, so you can read it. The standard check value for
    b"123456789" is 0x31C3, which `demo_crc16_matches_the_spec` asserts.
    """
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def hash_tag(key: str) -> str:
    """The substring Redis actually hashes.

    If the key contains `{`, and a `}` occurs after it with at least one
    character between them, ONLY that substring is hashed. Otherwise the whole
    key. This is what lets you co-locate related keys on one node.
    """
    start = key.find("{")
    if start == -1:
        return key
    end = key.find("}", start + 1)
    if end == -1 or end == start + 1:      # "{}" or unterminated -> whole key
        return key
    return key[start + 1:end]


def key_slot(key: str) -> int:
    """slot = CRC16(hash_tag(key)) mod 16384."""
    return crc16(hash_tag(key).encode()) % SLOT_COUNT


# =============================================================================
# Replication
# =============================================================================
class FullSyncRequired(Exception):
    """The replica's offset has fallen out of the backlog ring buffer."""


@dataclass
class ReplicationBacklog:
    """A ring buffer of recent write commands, indexed by replication offset.

    `capacity` is in commands here; in real Redis it is bytes (repl-backlog-size,
    default 1MB). The mechanic is identical: fall off the back and you pay a full
    resync.
    """
    capacity: int = 4
    buffer: list[tuple[int, str]] = field(default_factory=list)  # (offset, cmd)
    master_offset: int = 0

    def append(self, cmd: str) -> int:
        self.master_offset += 1
        self.buffer.append((self.master_offset, cmd))
        if len(self.buffer) > self.capacity:
            self.buffer.pop(0)              # oldest command falls out of the ring
        return self.master_offset

    def since(self, replica_offset: int) -> list[str]:
        """Commands the replica is missing, or FullSyncRequired if too far behind."""
        if replica_offset == self.master_offset:
            return []
        oldest = self.buffer[0][0] if self.buffer else self.master_offset + 1
        if replica_offset + 1 < oldest:
            raise FullSyncRequired(
                f"offset {replica_offset} predates backlog (oldest={oldest})")
        return [c for off, c in self.buffer if off > replica_offset]


@dataclass
class RedisNode:
    name: str
    data: dict[str, str] = field(default_factory=dict)
    offset: int = 0
    is_master: bool = True
    alive: bool = True
    priority: int = 100                     # lower wins; 0 = never promote

    def apply(self, cmd: str) -> None:
        _, k, v = cmd.split(" ", 2)
        self.data[k] = v
        self.offset += 1


@dataclass
class AsyncReplication:
    """One master, N replicas, replication is ASYNCHRONOUS.

    `write()` acks the client BEFORE `replicate()` ships anything. The commands
    sitting between the two are exactly the data-loss window.
    """
    master: RedisNode
    replicas: list[RedisNode]
    backlog: ReplicationBacklog = field(default_factory=ReplicationBacklog)
    min_replicas_to_write: int = 0
    max_lag: int = 0

    def write(self, key: str, value: str) -> str:
        if self.min_replicas_to_write:
            in_sync = sum(1 for r in self.replicas
                          if r.alive and self.backlog.master_offset - r.offset <= self.max_lag)
            if in_sync < self.min_replicas_to_write:
                raise RuntimeError("NOREPLICAS: refusing write, not enough healthy replicas")
        cmd = f"SET {key} {value}"
        self.master.apply(cmd)
        self.backlog.append(cmd)
        return "+OK"                        # <-- acked here, before replication

    def replicate(self, upto: Optional[int] = None) -> None:
        """Stream pending commands to replicas (optionally only the first `upto`)."""
        for r in self.replicas:
            if not r.alive:
                continue
            try:
                pending = self.backlog.since(r.offset)
            except FullSyncRequired:
                self.full_sync(r)
                continue
            if upto is not None:
                pending = pending[:upto]
            for cmd in pending:
                r.apply(cmd)

    def full_sync(self, replica: RedisNode) -> None:
        """Fork an RDB, ship the whole dataset, then resume streaming."""
        replica.data = dict(self.master.data)
        replica.offset = self.backlog.master_offset

    def psync(self, replica: RedisNode) -> str:
        """Returns 'partial' or 'full' — which path the reconnect took."""
        try:
            for cmd in self.backlog.since(replica.offset):
                replica.apply(cmd)
            return "partial"
        except FullSyncRequired:
            self.full_sync(replica)
            return "full"


# =============================================================================
# Sentinel
# =============================================================================
@dataclass
class Sentinel:
    name: str
    saw_master_down: bool = False


@dataclass
class SentinelSet:
    """>= 3 Sentinels. `quorum` agree to declare ODOWN; a MAJORITY authorizes
    the failover. Those are two different thresholds and people conflate them."""
    sentinels: list[Sentinel]
    quorum: int

    @property
    def majority(self) -> int:
        return len(self.sentinels) // 2 + 1

    def detect(self, master: RedisNode) -> str:
        """SDOWN on each sentinel, then ODOWN if `quorum` of them agree."""
        for s in self.sentinels:
            s.saw_master_down = not master.alive        # SDOWN (subjective)
        agreeing = sum(1 for s in self.sentinels if s.saw_master_down)
        return "ODOWN" if agreeing >= self.quorum else "UP"

    def can_failover(self) -> bool:
        """A majority of ALL sentinels must be alive to elect a failover leader."""
        return len([s for s in self.sentinels]) >= self.majority

    @staticmethod
    def pick_replica(replicas: list[RedisNode]) -> RedisNode:
        """Drop the unreachable; order by priority, then LARGEST offset (least
        data loss), then name as the runid tiebreak."""
        healthy = [r for r in replicas if r.alive and r.priority > 0]
        if not healthy:
            raise RuntimeError("no promotable replica")
        return sorted(healthy, key=lambda r: (r.priority, -r.offset, r.name))[0]

    def failover(self, repl: AsyncReplication) -> RedisNode:
        assert self.detect(repl.master) == "ODOWN", "master is not ODOWN"
        assert self.can_failover(), "no majority of sentinels: failover blocked"
        winner = self.pick_replica(repl.replicas)
        winner.is_master = True                                  # REPLICAOF NO ONE
        others = [r for r in repl.replicas if r is not winner]
        repl.master, repl.replicas = winner, others              # REPLICAOF <new>
        return winner                                            # +switch-master


# =============================================================================
# Cluster
# =============================================================================
class MovedError(Exception):
    def __init__(self, slot: int, node: str):
        super().__init__(f"MOVED {slot} {node}")
        self.slot, self.node = slot, node


class AskError(Exception):
    def __init__(self, slot: int, node: str):
        super().__init__(f"ASK {slot} {node}")
        self.slot, self.node = slot, node


class CrossSlotError(Exception):
    pass


@dataclass
class ClusterNode:
    name: str
    slots: set[int] = field(default_factory=set)
    data: dict[str, str] = field(default_factory=dict)
    migrating_out: dict[int, str] = field(default_factory=dict)  # slot -> target

    def get(self, key: str) -> str:
        slot = key_slot(key)
        if slot not in self.slots:
            raise MovedError(slot, "unknown")     # the cluster fills in the owner
        if slot in self.migrating_out and key not in self.data:
            # Slot is mid-migration and this key already moved: transient ASK.
            raise AskError(slot, self.migrating_out[slot])
        return self.data[key]


@dataclass
class ClusterClient:
    """A 'smart client': caches the slot map, routes locally, no proxy."""
    nodes: dict[str, ClusterNode]
    slot_map: dict[int, str] = field(default_factory=dict)
    moved_redirects: int = 0
    ask_redirects: int = 0

    def refresh(self) -> None:
        """CLUSTER SLOTS."""
        self.slot_map = {s: n.name for n in self.nodes.values() for s in n.slots}

    def get(self, key: str) -> str:
        slot = key_slot(key)
        node = self.nodes[self.slot_map[slot]]
        try:
            return node.get(key)
        except AskError as e:
            self.ask_redirects += 1
            # ASKING + retry on the target. Cache deliberately NOT updated.
            return self.nodes[e.node].data[key]
        except MovedError:
            self.moved_redirects += 1
            self.refresh()                        # permanent: re-download the map
            return self.nodes[self.slot_map[slot]].get(key)

    def mget(self, keys: list[str]) -> list[str]:
        slots = {key_slot(k) for k in keys}
        if len(slots) > 1:
            raise CrossSlotError(
                "CROSSSLOT Keys in request don't hash to the same slot")
        return [self.get(k) for k in keys]


# =============================================================================
# Atomicity: MULTI/EXEC, WATCH, Lua, SET NX
# =============================================================================
class WrongType(Exception):
    pass


@dataclass
class MiniRedis:
    """Just enough of a command loop to demonstrate the atomicity semantics."""
    data: dict[str, object] = field(default_factory=dict)
    _watched: dict[str, int] = field(default_factory=dict)
    _versions: dict[str, int] = field(default_factory=dict)

    # -- plain commands ------------------------------------------------------
    def set(self, k: str, v: object) -> str:
        self.data[k] = v
        self._versions[k] = self._versions.get(k, 0) + 1
        return "OK"

    def get(self, k: str) -> object:
        return self.data.get(k)

    def lpush(self, k: str, v: object) -> int:
        cur = self.data.get(k, [])
        if not isinstance(cur, list):
            raise WrongType("WRONGTYPE against a key holding the wrong kind of value")
        cur.insert(0, v)
        self.data[k] = cur
        self._versions[k] = self._versions.get(k, 0) + 1
        return len(cur)

    def set_nx(self, k: str, v: object) -> bool:
        """Atomic acquire. The whole point: test-and-set is ONE command."""
        if k in self.data:
            return False
        self.set(k, v)
        return True

    def delete(self, k: str) -> None:
        self.data.pop(k, None)

    # -- WATCH / MULTI / EXEC ------------------------------------------------
    def watch(self, *keys: str) -> None:
        for k in keys:
            self._watched[k] = self._versions.get(k, 0)

    def unwatch(self) -> None:
        self._watched.clear()

    def exec(self, queued: list[Callable[["MiniRedis"], object]]
             ) -> Optional[list[object]]:
        """EXEC. Returns None (nil) if a WATCHed key changed -> abort.

        Otherwise runs everything back-to-back. Note there is NO ROLLBACK: a
        command that raises is recorded as an error and the REST STILL RUN.
        """
        for k, seen in self._watched.items():
            if self._versions.get(k, 0) != seen:
                self.unwatch()
                return None                  # nil: transaction aborted, nothing ran
        self.unwatch()
        results: list[object] = []
        for cmd in queued:
            try:
                results.append(cmd(self))
            except Exception as e:           # noqa: BLE001 - modelling Redis behaviour
                results.append(e)            # error recorded; siblings still applied
        return results

    def eval(self, script: Callable[["MiniRedis"], object]) -> object:
        """A Lua script: one indivisible unit. Read, branch and write inside it."""
        return script(self)


# =============================================================================
# Demos — routing
# =============================================================================
def demo_crc16_matches_the_spec() -> None:
    assert crc16(b"123456789") == 0x31C3, hex(crc16(b"123456789"))
    assert 0 <= key_slot("foo") < SLOT_COUNT
    print("[ok] CRC16-XMODEM check value 0x31C3 — this is Redis Cluster's real "
          "slot function")


def demo_hash_tags_colocate_keys() -> None:
    a, b = "{user:42}:profile", "{user:42}:sessions"
    assert key_slot(a) == key_slot(b) == key_slot("user:42")
    # Without the tag, related keys scatter.
    assert key_slot("user:42:profile") != key_slot("user:42:sessions")
    # Degenerate forms fall back to hashing the whole key.
    assert key_slot("{}foo") == crc16(b"{}foo") % SLOT_COUNT
    print(f"[ok] hash tags: both {{user:42}} keys -> slot {key_slot(a)}; "
          f"untagged siblings land on different slots")


def demo_crossslot_is_rejected() -> None:
    n1 = ClusterNode("A", slots=set(range(0, 8192)))
    n2 = ClusterNode("B", slots=set(range(8192, SLOT_COUNT)))
    c = ClusterClient({"A": n1, "B": n2}); c.refresh()

    for key, val in [("{u}:a", "1"), ("{u}:b", "2")]:
        (n1 if key_slot(key) < 8192 else n2).data[key] = val
    assert key_slot("{u}:a") == key_slot("{u}:b")
    assert c.mget(["{u}:a", "{u}:b"]) == ["1", "2"]     # same slot -> allowed

    assert key_slot("alpha") != key_slot("omega"), "precondition for this demo"
    try:
        c.mget(["alpha", "omega"])                       # different slots
        raise AssertionError("expected CROSSSLOT")
    except CrossSlotError:
        pass
    print("[ok] CROSSSLOT: MGET across slots rejected; hash-tagged keys allowed")


def demo_moved_and_ask_redirects() -> None:
    n1 = ClusterNode("A", slots=set(range(0, 8192)))
    n2 = ClusterNode("B", slots=set(range(8192, SLOT_COUNT)))
    c = ClusterClient({"A": n1, "B": n2}); c.refresh()

    key = "orders:1"
    owner = n1 if key_slot(key) < 8192 else n2
    other = n2 if owner is n1 else n1
    owner.data[key] = "v1"
    assert c.get(key) == "v1" and c.moved_redirects == 0   # fast path, no redirect

    # (1) Resharding completed: the slot moved. Client's cached map is stale.
    slot = key_slot(key)
    owner.slots.remove(slot); owner.data.pop(key)
    other.slots.add(slot); other.data[key] = "v1"
    assert c.get(key) == "v1"
    assert c.moved_redirects == 1, "MOVED must refresh the cached slot map"
    assert c.slot_map[slot] == other.name

    # (2) Migration IN PROGRESS: this key already moved, the slot has not.
    target = ClusterNode("C")
    c.nodes["C"] = target
    other.migrating_out[slot] = "C"
    other.data.pop(key)
    target.data[key] = "v2"
    assert c.get(key) == "v2"
    assert c.ask_redirects == 1
    # ASK is transient: the client must NOT have repointed the slot.
    assert c.slot_map[slot] == other.name, "ASK must not update the cached map"
    print("[ok] MOVED -> refresh the slot map (permanent); ASK -> one-shot "
          "redirect, cache untouched (transient)")


# =============================================================================
# Demos — replication & failover
# =============================================================================
def demo_partial_vs_full_sync() -> None:
    m = RedisNode("master")
    r = RedisNode("replica", is_master=False)
    repl = AsyncReplication(m, [r], ReplicationBacklog(capacity=4))

    repl.write("a", "1"); repl.write("b", "2")
    repl.replicate()
    assert r.data == {"a": "1", "b": "2"}

    # Brief blip: 2 commands missed, still inside the 4-command backlog.
    repl.write("c", "3"); repl.write("d", "4")
    assert repl.psync(r) == "partial"
    assert r.data["d"] == "4"

    # Long blip: 5 commands while disconnected -> the offset falls out of the ring.
    for i in range(5):
        repl.write(f"k{i}", str(i))
    r.offset = 4                                   # stuck where it was
    assert repl.psync(r) == "full", "offset outside the backlog forces a full resync"
    assert r.data == m.data
    print("[ok] PSYNC: short blip -> partial sync from the backlog; long blip -> "
          "the offset ages out of the ring buffer and forces a full RDB resync")


def demo_async_replication_loses_acked_writes() -> None:
    """The interview answer: yes, Redis can lose a write it said +OK to."""
    m = RedisNode("master")
    r = RedisNode("replica", is_master=False)
    repl = AsyncReplication(m, [r], ReplicationBacklog(capacity=10))

    assert repl.write("w1", "a") == "+OK"
    assert repl.write("w2", "b") == "+OK"
    repl.replicate(upto=2)                         # w1, w2 reach the replica
    assert repl.write("w3", "c") == "+OK"          # acked to the client...
    m.alive = False                                # ...master dies before streaming

    sentinels = SentinelSet([Sentinel("s1"), Sentinel("s2"), Sentinel("s3")], quorum=2)
    new_master = sentinels.failover(repl)

    assert new_master is r and r.is_master
    assert r.data == {"w1": "a", "w2": "b"}
    assert "w3" not in r.data, "w3 was acked and is now gone — that's async repl"
    print("[ok] failover: w3 was ACKED to the client and LOST. Async replication "
          "trades durability for latency.")


def demo_min_replicas_to_write_bounds_the_loss() -> None:
    m = RedisNode("master")
    r = RedisNode("replica", is_master=False)
    repl = AsyncReplication(m, [r], ReplicationBacklog(capacity=10),
                            min_replicas_to_write=1, max_lag=0)
    repl.write("a", "1"); repl.replicate()         # replica caught up -> allowed

    r.alive = False                                # no healthy replica now
    try:
        repl.write("b", "2")
        raise AssertionError("expected the master to refuse the write")
    except RuntimeError as e:
        assert "NOREPLICAS" in str(e)
    print("[ok] min-replicas-to-write: master refuses writes it cannot replicate "
          "— it bounds the loss window, it does not make replication synchronous")


def demo_sentinel_promotes_the_most_up_to_date_replica() -> None:
    m = RedisNode("master"); m.alive = False
    lagging = RedisNode("replica-lagging", is_master=False, offset=5)
    current = RedisNode("replica-current", is_master=False, offset=9)
    never = RedisNode("replica-never", is_master=False, offset=99, priority=0)
    repl = AsyncReplication(m, [lagging, current, never])

    sset = SentinelSet([Sentinel("s1"), Sentinel("s2"), Sentinel("s3")], quorum=2)
    assert sset.detect(m) == "ODOWN"
    winner = sset.failover(repl)
    assert winner is current, "must pick the largest replication offset"
    assert never.priority == 0, "priority 0 is never promoted, even with the best offset"
    print(f"[ok] Sentinel: SDOWN -> ODOWN (quorum 2/3) -> promoted "
          f"{winner.name} (offset {winner.offset}); priority-0 replica skipped")


class _TwoSentinelDeployment(SentinelSet):
    """A deployment CONFIGURED with 2 Sentinels, one of which has died.

    `majority` is computed over the configured size (2), not over the survivors,
    which is precisely why the lone survivor can never authorize a failover.
    """

    @property
    def majority(self) -> int:
        return 2 // 2 + 1                    # = 2, of the ORIGINAL two


def demo_two_sentinels_cannot_failover() -> None:
    """Why the minimum is 3, and why it's odd."""
    m = RedisNode("master"); m.alive = False
    r = RedisNode("replica", is_master=False)
    repl = AsyncReplication(m, [r])

    s = _TwoSentinelDeployment([Sentinel("s1")], quorum=1)   # only s1 survives
    assert s.detect(m) == "ODOWN"            # the survivor agrees the master is down
    assert not s.can_failover(), "1 of 2 sentinels cannot reach a majority"

    failed_over = True
    try:
        s.failover(repl)
    except AssertionError:
        failed_over = False
    assert not failed_over, "failover must be blocked without a Sentinel majority"
    assert not r.is_master, "the replica must NOT have been promoted"
    print("[ok] 2 Sentinels: the survivor sees ODOWN but can never reach a "
          "majority -> failover blocked forever. Run 3.")


# =============================================================================
# Demos — atomicity
# =============================================================================
def demo_multi_exec_has_no_rollback() -> None:
    r = MiniRedis()
    r.set("counter", "1")                       # a STRING
    results = r.exec([
        lambda s: s.set("a", "1"),
        lambda s: s.lpush("counter", "x"),      # WRONGTYPE -> errors
        lambda s: s.set("b", "2"),
    ])
    assert results is not None
    assert results[0] == "OK"
    assert isinstance(results[1], WrongType)    # this one failed...
    assert results[2] == "OK"                   # ...and the next one ran anyway
    assert r.get("a") == "1" and r.get("b") == "2"
    print("[ok] MULTI/EXEC: one command errored, the others still applied. "
          "Isolation, yes. Atomicity/rollback, no.")


def demo_watch_aborts_on_concurrent_write() -> None:
    r = MiniRedis()
    r.set("balance", 500)

    r.watch("balance")
    balance = r.get("balance")                  # read outside MULTI
    assert balance == 500
    r.set("balance", 300)                       # another client sneaks in
    aborted = r.exec([lambda s: s.set("balance", balance - 100)])
    assert aborted is None, "EXEC must return nil when a watched key changed"
    assert r.get("balance") == 300, "our queued SET must not have run"

    # Retry the whole flow; this time nobody interferes.
    r.watch("balance")
    balance = r.get("balance")
    ok = r.exec([lambda s: s.set("balance", balance - 100)])
    assert ok == ["OK"] and r.get("balance") == 200
    print("[ok] WATCH: concurrent write -> EXEC returns nil, nothing ran; retry "
          "succeeds. That's optimistic locking (CAS).")


def demo_lua_is_true_check_then_act_atomicity() -> None:
    r = MiniRedis()
    r.set("balance", 100)

    def deduct(amount: int):
        def script(s: MiniRedis):
            bal = s.get("balance")
            if bal < amount:                     # read, branch and write, atomically
                return "INSUFFICIENT"
            s.set("balance", bal - amount)
            return "OK"
        return script

    assert r.eval(deduct(60)) == "OK" and r.get("balance") == 40
    assert r.eval(deduct(60)) == "INSUFFICIENT" and r.get("balance") == 40
    print("[ok] Lua: read + condition + write in one indivisible unit — no retry "
          "loop, no interleaving (and it blocks the server, so keep it short)")


def demo_ride_matching_double_assignment_race() -> None:
    """The single-threaded misconception, in the wild.

    Two pods GEOSEARCH, both see driver X. Each command was atomic; the
    check-then-act across two commands was not.
    """
    # GEOSEARCH returned the same free driver to BOTH pods. Each command was
    # atomic; the check-then-act spanning two commands was not.
    r = MiniRedis()

    # WRONG: read-then-write across commands.
    pod1_sees_free = r.get("assigned:driverX") is None
    pod2_sees_free = r.get("assigned:driverX") is None    # another pod interleaves
    assert pod1_sees_free and pod2_sees_free              # both "won"
    r.set("assigned:driverX", "ride1")
    r.set("assigned:driverX", "ride2")                    # ride1 silently clobbered
    assert r.get("assigned:driverX") == "ride2", "driverX double-assigned"

    # RIGHT: collapse the claim into a single atomic command (SET .. NX EX 30).
    r2 = MiniRedis()
    assert r2.set_nx("driver:notified:driverX", "ride1") is True    # pod 1 wins
    assert r2.set_nx("driver:notified:driverX", "ride2") is False   # pod 2 backs off
    assert r2.get("driver:notified:driverX") == "ride1"

    # Same trick on the accept side: first driver to tap Accept wins the ride.
    assert r2.set_nx("ride:accepted:ride1", "driverX") is True
    assert r2.set_nx("ride:accepted:ride1", "driverY") is False
    print("[ok] ride matching: read-then-write double-assigns driverX; SET NX "
          "makes the claim one atomic command so exactly one pod wins")


def demo_lock_release_needs_lua() -> None:
    """GET + compare + DEL is three commands — and that is a bug."""
    r = MiniRedis()
    r.set_nx("lock:res", "uuid-A")

    def release(owner: str):
        def script(s: MiniRedis):
            if s.get("lock:res") == owner:       # compare and delete, atomically
                s.delete("lock:res")
                return 1
            return 0
        return script

    assert r.eval(release("uuid-B")) == 0, "must not delete someone else's lock"
    assert r.get("lock:res") == "uuid-A"
    assert r.eval(release("uuid-A")) == 1
    assert r.get("lock:res") is None
    print("[ok] lock release via Lua: a non-owner cannot delete the lock; "
          "GET-then-DEL as separate commands could (TTL expiry between them)")


def demo_how_real_redis_differs() -> None:
    print(
        "[note] How the real system differs: real replication streams bytes of "
        "the RESP protocol over TCP with a byte-granular offset (our backlog "
        "counts commands); a full sync forks a real RDB child with copy-on-write "
        "memory pressure; Sentinel runs a genuine Raft-like leader election with "
        "epochs, config propagation and hysteresis rather than our one-shot "
        "quorum check; Redis Cluster nodes gossip over a binary bus port, need a "
        "majority of MASTERS to mark a peer failed, and migrate slots key-by-key "
        "with MIGRATE. Lua scripts really do block the single command loop. This "
        "file models the state machines and the consistency arguments, not the "
        "protocol, the fork, or the clock."
    )


def main() -> None:
    demo_crc16_matches_the_spec()
    demo_hash_tags_colocate_keys()
    demo_crossslot_is_rejected()
    demo_moved_and_ask_redirects()
    demo_partial_vs_full_sync()
    demo_async_replication_loses_acked_writes()
    demo_min_replicas_to_write_bounds_the_loss()
    demo_sentinel_promotes_the_most_up_to_date_replica()
    demo_two_sentinels_cannot_failover()
    demo_multi_exec_has_no_rollback()
    demo_watch_aborts_on_concurrent_write()
    demo_lua_is_true_check_then_act_atomicity()
    demo_ride_matching_double_assignment_race()
    demo_lock_release_needs_lua()
    demo_how_real_redis_differs()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - "Single-threaded" makes each COMMAND atomic, not your multi-command logic.
#   Between GEOSEARCH and SET, another client runs. Collapse check-then-act into
#   ONE command (`SET .. NX EX`) or ONE Lua script. Python's GIL is per-process
#   and released across I/O — it protects nothing here.
# - PERSISTENCE: RDB is a forked point-in-time snapshot whose memory cost is
#   copy-on-write proportional to the WRITE RATE during the dump (up to ~2x RSS).
#   AOF logs commands; `everysec` bounds loss to ~1s; AOF REWRITE forks a child to
#   compact it. Run both; Redis loads the AOF on restart because it's fresher.
# - REPLICATION IS ASYNCHRONOUS. The master acks before streaming, so a failover
#   LOSES acknowledged writes. `min-replicas-to-write` and `WAIT` bound the window
#   but never close it. Reconnects take a PARTIAL sync from the replication
#   backlog ring buffer, or a full RDB resync once the offset ages out of it.
# - SENTINEL = detection (SDOWN -> quorum -> ODOWN) + a Raft-like leader election
#   + promotion of the replica with the LARGEST offset + `+switch-master` so
#   clients can rediscover. Run >= 3, odd: a majority must authorize the failover,
#   which is a different threshold from the ODOWN quorum. There is NO VIP — unlike
#   LVS/VRRP, the address changes and the client must be Sentinel-aware.
# - CLUSTER = sharding: 16384 slots, `slot = CRC16(key) % 16384`, smart clients
#   that cache the slot map and route directly. MOVED is permanent (refresh the
#   map); ASK is transient mid-migration (don't). Multi-key commands need one
#   slot — force it with hash tags `{user:42}`, but don't recreate a hot shard.
# - MULTI/EXEC gives isolation, NOT rollback: a failing command doesn't undo its
#   siblings. WATCH+MULTI is optimistic locking (EXEC returns nil on conflict;
#   you retry). Lua is the only true check-then-act atomicity — and it blocks the
#   whole server, so keep it short.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Redis docs — Replication — the async model, the replication backlog,
#   PSYNC partial vs full resync, min-replicas-to-write —
#   https://redis.io/docs/latest/operate/oss_and_stack/management/replication/
# - Redis docs — High availability with Redis Sentinel — SDOWN/ODOWN, the quorum
#   vs. majority distinction, replica selection, +switch-master —
#   https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/
# - Redis docs — Cluster specification — the 16384 hash slots, CRC16, hash tags,
#   MOVED/ASK redirects and slot migration —
#   https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/
# - Redis docs — Transactions — why MULTI/EXEC has no rollback, and what WATCH
#   actually guarantees —
#   https://redis.io/docs/latest/develop/interact/transactions/
# - Kleppmann, "How to do distributed locking" — the Redlock critique: why timing
#   assumptions don't make a lock safe, and what fencing tokens are for —
#   https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html
# =============================================================================

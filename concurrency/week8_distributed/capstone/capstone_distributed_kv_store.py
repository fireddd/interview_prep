"""
Week 8 Capstone: Distributed Key-Value Store
==============================================
Combines all distributed concepts from Week 8.
"""
import threading, time, queue, hashlib, logging, bisect
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

logging.basicConfig(level=logging.INFO, datefmt="%H:%M:%S",
                    format="%(asctime)s [%(threadName)-14s] %(levelname)-5s %(message)s")
log = logging.getLogger("dkv")

REPLICATION = 2    # copies of each key across distinct nodes
VNODES      = 64   # virtual nodes per physical node (hash-ring balance)

# -- 1. KVNode: stores key-value pairs, handles GET/SET/DEL ----------------
class KVNode:
    """A single key-value storage node running in its own thread."""
    def __init__(self, node_id: int):
        self.node_id, self.alive = node_id, True
        self.store: dict[str, Any] = {}
        self.lock = threading.Lock()
        self.inbox: queue.Queue = queue.Queue()
        self.heartbeat_ts = time.time()
        self.stats = {"get": 0, "set": 0, "del": 0}
        self._thread = threading.Thread(
            target=self._run, name=f"Node-{node_id}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.alive = False

    def _run(self) -> None:
        while self.alive:
            try:
                msg = self.inbox.get(timeout=0.1)
            except queue.Empty:
                continue
            op, key, reply = msg["op"], msg["key"], msg["reply"]
            if op == "SET":
                with self.lock:
                    self.store[key] = msg["value"]
                    self.stats["set"] += 1
                reply.put({"ok": True})
            elif op == "GET":
                with self.lock:
                    self.stats["get"] += 1
                    reply.put({"ok": True, "value": self.store.get(key)})
            elif op == "DEL":
                with self.lock:
                    existed = self.store.pop(key, None) is not None
                    self.stats["del"] += 1
                reply.put({"ok": True, "existed": existed})
            elif op == "PING":
                self.heartbeat_ts = time.time()
                reply.put({"ok": True, "node_id": self.node_id})
            self.inbox.task_done()

# -- 2. Broker: routes requests to nodes, manages node registry -------------
class Broker:
    """Routes client requests using consistent hashing + replication.

    Keys are placed on a hash ring built from ALL registered nodes (with
    virtual nodes for balance). Each key lives on the next REPLICATION
    distinct physical nodes clockwise. Crucially, the ring is built from the
    fixed membership -- NOT just the currently-live set -- so losing a node
    does not remap every key (the bug in a naive `hash(key) % len(live)`
    scheme, where one death makes previously-stored keys unreachable). The
    surviving replica keeps serving the key.
    """
    def __init__(self, replication: int = REPLICATION):
        self.nodes: dict[int, KVNode] = {}
        self.lock = threading.RLock()
        self.request_count = 0
        self.replication = replication
        self._ring: list[tuple[int, int]] = []   # sorted (point, node_id)

    def register(self, node: KVNode) -> None:
        with self.lock:
            self.nodes[node.node_id] = node
            self._rebuild_ring()
            log.info("Broker: registered node %d (ring=%d points, R=%d)",
                     node.node_id, len(self._ring), self.replication)

    def _rebuild_ring(self) -> None:
        ring = []
        for nid in self.nodes:
            for v in range(VNODES):
                point = int(hashlib.md5(f"{nid}#{v}".encode()).hexdigest(), 16)
                ring.append((point, nid))
        ring.sort()
        self._ring = ring

    def _replica_ids(self, key: str) -> list[int]:
        """REPLICATION distinct nodes clockwise from the key's hash point.

        Stable across failures: derived from full membership, so a key's
        replica set does not change merely because a node went down.
        """
        with self.lock:
            if not self._ring:
                raise RuntimeError("No nodes registered")
            want = min(self.replication, len(self.nodes))
            h = int(hashlib.md5(key.encode()).hexdigest(), 16)
            start = bisect.bisect(self._ring, (h,))
            out: list[int] = []
            for i in range(len(self._ring)):
                _, nid = self._ring[(start + i) % len(self._ring)]
                if nid not in out:
                    out.append(nid)
                    if len(out) == want:
                        break
            return out

    def _live_replicas(self, key: str) -> list[KVNode]:
        with self.lock:
            return [self.nodes[nid] for nid in self._replica_ids(key)
                    if self.nodes[nid].alive]

    @staticmethod
    def _send(node: KVNode, op: str, key: str, value: Any) -> dict:
        rq: queue.Queue = queue.Queue()
        node.inbox.put({"op": op, "key": key, "value": value, "reply": rq})
        try:
            return rq.get(timeout=2.0)
        except queue.Empty:
            return {"ok": False, "error": "timeout"}

    def request(self, op: str, key: str, value: Any = None) -> dict:
        replicas = self._live_replicas(key)
        with self.lock:
            self.request_count += 1
        if not replicas:
            return {"ok": False, "error": "no live replica for key"}
        if op == "GET":
            # Read from the first live replica (read-repair left as an exercise).
            return self._send(replicas[0], op, key, value)
        # SET / DEL: write to ALL live replicas; succeed if at least one acks.
        resp, acked = {"ok": False, "error": "no replica acked"}, 0
        for node in replicas:
            r = self._send(node, op, key, value)
            if r.get("ok"):
                resp, acked = r, acked + 1
        resp = dict(resp)
        resp["replicas_acked"] = acked
        return resp

    def set(self, k: str, v: Any) -> dict: return self.request("SET", k, v)
    def get(self, k: str) -> dict: return self.request("GET", k)
    def delete(self, k: str) -> dict: return self.request("DEL", k)

    def ping(self, node_id: int) -> dict:
        with self.lock:
            node = self.nodes.get(node_id)
        if node is None or not node.alive:
            return {"ok": False, "error": "node dead"}
        rq: queue.Queue = queue.Queue()
        node.inbox.put({"op": "PING", "key": "", "value": None, "reply": rq})
        try:
            return rq.get(timeout=1.0)
        except queue.Empty:
            return {"ok": False, "error": "ping timeout"}

# -- 3. LeaderElector: bully algorithm to pick a coordinator ----------------
class ElectionState(Enum):
    IDLE = auto(); RUNNING = auto(); DECIDED = auto()

class LeaderElector:
    """Bully election: highest alive node ID wins."""
    def __init__(self, broker: Broker):
        self.broker = broker
        self.leader_id: int | None = None
        self.state = ElectionState.IDLE
        self.lock = threading.Lock()

    def elect(self) -> int:
        with self.lock:
            self.state = ElectionState.RUNNING
            log.info("Election: starting bully election")
        alive = []
        with self.broker.lock:
            for nid, node in self.broker.nodes.items():
                if node.alive and self.broker.ping(nid).get("ok"):
                    alive.append(nid)
        if not alive:
            raise RuntimeError("Election failed: no alive nodes")
        winner = max(alive)
        with self.lock:
            self.leader_id, self.state = winner, ElectionState.DECIDED
            log.info("Election: node %d elected as leader", winner)
        return winner

    @property
    def current_leader(self) -> int | None:
        with self.lock:
            return self.leader_id

# -- 4. DistributedLock: lock with expiry for cross-node coordination ------
class DistributedLock:
    """Named lock with automatic expiry to prevent deadlocks."""
    def __init__(self, name: str, ttl: float = 5.0):
        self.name, self.ttl = name, ttl
        self._owner: str | None = None
        self._expire_at = 0.0
        self._cond = threading.Condition(threading.Lock())

    def acquire(self, owner: str, timeout: float = 3.0) -> bool:
        deadline = time.time() + timeout
        with self._cond:
            while True:
                now = time.time()
                if self._owner and now >= self._expire_at:
                    log.info("DLock(%s): expired from %s", self.name, self._owner)
                    self._owner = None
                if self._owner is None:
                    self._owner, self._expire_at = owner, now + self.ttl
                    log.info("DLock(%s): acquired by %s", self.name, owner)
                    return True
                if deadline - now <= 0:
                    return False
                self._cond.wait(timeout=min(deadline - now, 0.2))

    def release(self, owner: str) -> bool:
        with self._cond:
            if self._owner == owner:
                self._owner, self._expire_at = None, 0.0
                self._cond.notify_all()
                log.info("DLock(%s): released by %s", self.name, owner)
                return True
            return False

# -- 5. SagaCoordinator: multi-key transactions with compensation ----------
@dataclass
class SagaStep:
    description: str
    action: Any       # callable -> bool
    compensate: Any   # callable for rollback

class SagaCoordinator:
    """Executes steps in order; on failure rolls back completed steps."""
    def __init__(self, name: str):
        self.name = name
        self.steps: list[SagaStep] = []
        self.completed: list[SagaStep] = []
        self.lock = threading.Lock()

    def add_step(self, desc: str, action, compensate) -> None:
        self.steps.append(SagaStep(desc, action, compensate))

    def execute(self) -> bool:
        with self.lock:
            self.completed.clear()
            log.info("Saga(%s): starting %d steps", self.name, len(self.steps))
            for i, step in enumerate(self.steps):
                log.info("Saga(%s): step %d -- %s", self.name, i+1, step.description)
                try:
                    ok = step.action()
                except Exception as exc:
                    log.error("Saga(%s): step %d raised %s", self.name, i+1, exc)
                    ok = False
                if ok:
                    self.completed.append(step)
                else:
                    log.warning("Saga(%s): step %d failed, compensating",
                                self.name, i+1)
                    for s in reversed(self.completed):
                        try:
                            s.compensate()
                        except Exception as e:
                            log.error("Saga(%s): undo error: %s", self.name, e)
                    return False
            log.info("Saga(%s): all steps succeeded", self.name)
            return True

# -- 6. Worker threads: process tasks with retry + dead letter queue --------
@dataclass
class Task:
    task_id: int
    payload: dict
    retries: int = 0
    max_retries: int = 3

class WorkerPool:
    """Pool of worker threads consuming tasks from a shared queue."""
    def __init__(self, num_workers: int, broker: Broker):
        self.broker = broker
        self.task_queue: queue.Queue[Task] = queue.Queue()
        self.dead_letter: queue.Queue[Task] = queue.Queue()
        self.results: list[dict] = []
        self._rl = threading.Lock()
        self._running = True
        self._workers = [
            threading.Thread(target=self._loop, name=f"Worker-{i}", daemon=True)
            for i in range(num_workers)]

    def start(self) -> None:
        for w in self._workers: w.start()
    def stop(self) -> None:
        self._running = False
    def submit(self, task: Task) -> None:
        self.task_queue.put(task)

    def _loop(self) -> None:
        while self._running:
            try:
                task = self.task_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if not self._process(task):
                task.retries += 1
                if task.retries <= task.max_retries:
                    log.info("Worker: retry task %d (%d/%d)",
                             task.task_id, task.retries, task.max_retries)
                    self.task_queue.put(task)
                else:
                    log.warning("Worker: task %d -> dead letter", task.task_id)
                    self.dead_letter.put(task)
            self.task_queue.task_done()

    def _process(self, task: Task) -> bool:
        key, value = task.payload.get("key", ""), task.payload.get("value")
        if task.payload.get("fail_until_retry", 0) > task.retries:
            return False
        try:
            resp = self.broker.request(task.payload.get("op", "SET"), key, value)
            with self._rl:
                self.results.append({"task_id": task.task_id, "resp": resp})
            return resp.get("ok", False)
        except RuntimeError:
            return False

# -- 7. HealthMonitor: periodic heartbeat checking -------------------------
class HealthMonitor:
    """Pings nodes periodically; triggers re-election when leader fails."""
    def __init__(self, broker: Broker, elector: LeaderElector, interval: float = 0.5):
        self.broker, self.elector, self.interval = broker, elector, interval
        self._running = True
        self.failure_log: list[dict] = []
        self._thread = threading.Thread(
            target=self._loop, name="HealthMonitor", daemon=True)

    def start(self) -> None: self._thread.start()
    def stop(self) -> None: self._running = False

    def _loop(self) -> None:
        while self._running:
            time.sleep(self.interval)
            with self.broker.lock:
                ids = list(self.broker.nodes.keys())
            for nid in ids:
                if not self.broker.ping(nid).get("ok"):
                    log.warning("HealthMonitor: node %d unresponsive", nid)
                    self.failure_log.append({"node_id": nid, "time": time.time()})
                    if self.elector.current_leader == nid:
                        log.warning("HealthMonitor: leader down, re-electing")
                        try:
                            self.elector.elect()
                        except RuntimeError:
                            log.error("HealthMonitor: re-election failed")

# -- Helpers ----------------------------------------------------------------
def make_transfer_saga(broker: Broker, src: str, dst: str, amount: int,
                       lock: "DistributedLock | None" = None,
                       owner: str | None = None) -> SagaCoordinator:
    """Build a saga that transfers an integer value between two keys.

    If a DistributedLock is supplied, the transfer ACQUIRES it first so the
    read-modify-write on both balances is atomic with respect to other
    concurrent transfers. Without the lock, two overlapping transfers can
    interleave their get()/set() and lose an update -- a classic TOCTOU race
    (get reads 1000, another txn also reads 1000, both write back). The lock
    is acquired as the first saga step (its compensator releases on any later
    failure) and released as the final step on the success path.
    """
    saga = SagaCoordinator(f"transfer-{src}->{dst}")
    owner = owner or saga.name
    def debit():
        cur = broker.get(src).get("value", 0) or 0
        if cur < amount:
            log.warning("Saga: insufficient balance %s (%d < %d)", src, cur, amount)
            return False
        broker.set(src, cur - amount); return True
    def credit():
        cur = broker.get(dst).get("value", 0) or 0
        broker.set(dst, cur + amount); return True
    def undo_debit():
        cur = broker.get(src).get("value", 0) or 0
        broker.set(src, cur + amount)
    def undo_credit():
        cur = broker.get(dst).get("value", 0) or 0
        broker.set(dst, cur - amount)
    if lock is not None:
        saga.add_step(f"Acquire lock '{lock.name}'",
                      lambda: lock.acquire(owner),
                      lambda: lock.release(owner))
    saga.add_step(f"Debit {amount} from {src}", debit, undo_debit)
    saga.add_step(f"Credit {amount} to {dst}", credit, undo_credit)
    if lock is not None:
        # release() is idempotent (owner-checked), so `or True` guarantees the
        # success-path release step never spuriously triggers compensation.
        saga.add_step(f"Release lock '{lock.name}'",
                      lambda: (lock.release(owner) or True),
                      lambda: None)
    return saga

def print_stats(broker, elector, monitor, pool) -> None:
    """Print a summary of the cluster state."""
    print("\n" + "=" * 60)
    print("CLUSTER STATISTICS")
    print("=" * 60)
    print(f"  Leader node      : {elector.current_leader}")
    print(f"  Broker requests  : {broker.request_count}")
    with broker.lock:
        for nid, node in sorted(broker.nodes.items()):
            s = "ALIVE" if node.alive else "DEAD"
            with node.lock:
                print(f"  Node {nid}: {s}  keys={len(node.store)}  stats={node.stats}")
    print(f"  Failures detected: {len(monitor.failure_log)}")
    print(f"  Worker results   : {len(pool.results)}")
    print(f"  Dead-letter tasks: {pool.dead_letter.qsize()}")
    print("=" * 60)

# -- Demo -------------------------------------------------------------------
def main() -> None:
    print("=" * 60 + "\n  Distributed Key-Value Store Capstone\n" + "=" * 60)
    # 1. Start 3 KV nodes
    nodes = [KVNode(i) for i in range(3)]
    broker = Broker()
    for n in nodes:
        n.start(); broker.register(n)

    # 2. Elect a leader, start health monitor and worker pool
    elector = LeaderElector(broker)
    leader = elector.elect()
    print(f"\n[1] Leader elected: node {leader}")
    monitor = HealthMonitor(broker, elector, interval=0.3)
    monitor.start()
    pool = WorkerPool(num_workers=2, broker=broker)
    pool.start()

    # 3. Perform SET/GET operations
    print("\n[2] Performing SET/GET operations...")
    broker.set("account_A", 1000); broker.set("account_B", 500)
    broker.set("config:version", "1.0.0")
    for k in ("account_A", "account_B", "config:version"):
        print(f"    {k} = {broker.get(k).get('value')}")

    # 4. Distributed lock (this same lock now guards the transfer sagas below)
    print("\n[3] Distributed lock demo...")
    dlock = DistributedLock("accounts", ttl=5.0)
    print(f"    Acquired: {dlock.acquire('saga-txn-1')}")
    print(f"    Released: {dlock.release('saga-txn-1')}")

    # 5. Run a multi-key saga (transfer value between keys), lock-guarded
    print("\n[4] Saga: transfer 200 from account_A -> account_B (lock-guarded)...")
    ok = make_transfer_saga(broker, "account_A", "account_B", 200,
                            lock=dlock).execute()
    print(f"    Success={ok}  A={broker.get('account_A')['value']}  "
          f"B={broker.get('account_B')['value']}")

    # 6. Failed saga with compensation (lock still released via compensation)
    print("\n[5] Saga: transfer 5000 (should fail + compensate)...")
    ok = make_transfer_saga(broker, "account_A", "account_B", 5000,
                            lock=dlock).execute()
    print(f"    Success={ok}  A={broker.get('account_A')['value']}  "
          f"B={broker.get('account_B')['value']}  (unchanged)")

    # 7. Worker tasks with retries and dead-letter
    print("\n[6] Submitting worker tasks...")
    pool.submit(Task(1, {"op": "SET", "key": "w1", "value": 42}))
    pool.submit(Task(2, {"op": "SET", "key": "w2", "value": 99}))
    pool.submit(Task(3, {"op": "SET", "key": "w3", "value": "retried",
                         "fail_until_retry": 2}))
    pool.submit(Task(4, {"op": "SET", "key": "w4", "value": "impossible",
                         "fail_until_retry": 99}))
    time.sleep(1.5)
    print(f"    Completed: {len(pool.results)}  Dead-letter: {pool.dead_letter.qsize()}")
    print(f"    w3 (retried) = {broker.get('w3').get('value')}")

    # 8. Simulate node failure and re-election
    print(f"\n[7] Simulating failure of leader node {leader}...")
    nodes[leader].stop()
    time.sleep(1.0)
    new_leader = elector.elect()
    print(f"    New leader: node {new_leader}")
    # Consistent hashing + replication: keys written BEFORE the failure survive
    # on their other replica instead of remapping/vanishing.
    print(f"    account_A (written pre-failure) = "
          f"{broker.get('account_A').get('value')}  <- survived node loss")
    broker.set("post_failure", "still_working")
    print(f"    post_failure = {broker.get('post_failure').get('value')}")

    # 9. Print stats and clean up
    print_stats(broker, elector, monitor, pool)
    monitor.stop(); pool.stop()
    for n in nodes: n.stop()
    time.sleep(0.3)
    print("\nAll done. Cluster shut down cleanly.\n")


if __name__ == "__main__":
    main()

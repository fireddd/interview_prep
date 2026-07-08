"""
Day 66: CAP Theorem, Consistency Models, and Idempotency
=========================================================

Topics Covered:
    CAP theorem, consistency models, vector clocks, delivery guarantees,
    idempotency patterns, CRDTs

This module takes the introductory distributed concepts from Day 46 and
deepens them considerably.  Where Day 46 sketched the CAP triangle and
delivery semantics, today we formalize consistency models from strongest
to weakest, implement vector clocks for causal ordering, build a full
idempotent payment processor, and introduce CRDTs -- data structures
designed to converge automatically across replicas.

1. CAP Theorem -- Deeper Look
------------------------------
The CAP theorem (Brewer, 2000; proven by Gilbert & Lynch, 2002) states:

    A distributed data store can provide at most TWO of three guarantees
    during a network partition.

            +---------------------------+
            |      Consistency (C)      |
            |  every read returns the   |
            |  most recent write        |
            +---------------------------+
                  /               \\
                 /                 \\
    +-----------------+    +---------------------+
    | Availability(A) |    | Partition-tolerance  |
    | every request   |    | (P)                  |
    | gets a non-     |    | system operates      |
    | error response  |    | despite network      |
    |                 |    | splits               |
    +-----------------+    +---------------------+

    The practical reality: network partitions WILL happen (cables get
    cut, switches fail, data-centre links saturate).  Therefore P is
    non-negotiable, and the real trade-off is:

        CP -- sacrifice Availability during partitions
              e.g. ZooKeeper, etcd, HBase, Google Spanner
              Reads/writes may FAIL but will NEVER return stale data.

        AP -- sacrifice Consistency during partitions
              e.g. Cassandra, DynamoDB (eventual mode), CouchDB, Riak
              Always available but may return STALE data.

        CA -- no partition tolerance.  This is a single-node database.
              Not truly distributed, so not meaningful in CAP terms.

    NOTE: CAP is about the DURING-PARTITION behaviour.  When there is no
    partition, a well-designed system can give you all three.

2. Consistency Models
----------------------
From strongest to weakest:

    STRONG (linearizability)
      |   Every read returns the most recent write across ALL nodes.
      |   All nodes agree on a single global order of operations.
      |   Example: a single-leader database with synchronous replication.
      |
    SEQUENTIAL
      |   Operations appear in SOME total order that is consistent with
      |   each thread's program order, but NOT necessarily real-time.
      |   Two clients may disagree about which write happened "first"
      |   in wall-clock time, but each sees a consistent sequence.
      |
    CAUSAL
      |   Causally related operations are seen in the same order by
      |   all nodes.  Concurrent (unrelated) operations may be seen
      |   in DIFFERENT orders by different nodes.
      |   Uses vector clocks or similar mechanisms to track causality.
      |
    EVENTUAL
      v   If no new updates arrive, all replicas will EVENTUALLY
          converge to the same value.  No ordering guarantees during
          convergence.

    INTERVIEW: "Explain the CAP theorem and how it applies to a trading system." -->
    CAP says a distributed data store can guarantee at most two of:
    Consistency (every read returns the latest write), Availability
    (every request gets a non-error response), and Partition tolerance
    (the system works despite network splits).  Since partitions are
    inevitable, you choose CP or AP.  A trading system's order book is
    CP -- you never want two nodes disagreeing on whether a fill happened.
    Market data distribution can be AP -- a slightly stale quote is better
    than no quote at all.  Most real systems are not purely one or the
    other; they tune per-operation (e.g., strong reads for balances,
    eventual reads for analytics).

    INTERVIEW: "What are vector clocks and when do you need them?" -->
    A vector clock is an array of counters, one per node, that tracks
    causal ordering of events.  Before sending a message, a node
    increments its own counter and attaches the full vector.  The
    receiver merges by taking the element-wise max.  If vector A is
    component-wise <= vector B, then A causally precedes B.  If neither
    dominates, the events are concurrent.  You need them when eventual
    consistency is acceptable but you must detect conflicts (e.g.,
    two users editing the same document on different replicas).

          The "E" in BASE (Basically Available, Soft
          state, Eventually consistent).

    Comparison timeline:

    Strong:      W(x=1) .... R(x) => always 1, on every node, immediately
    Sequential:  W(x=1) .... R(x) => 1, but read may be delayed until
                                      the write "slots in" to the order
    Causal:      W(x=1) ... if R(x)=1 then W(y=2) ... R(y) => 2
                 (because W(y) is causally after R(x))
    Eventual:    W(x=1) .... R(x) => maybe 0, maybe 1, eventually 1

3. Vector Clocks
-----------------
A vector clock is a list of logical counters, one per node, that lets
us determine whether two events are causally related or concurrent:

    Node A clock: {A:2, B:1, C:0}
    Node B clock: {A:1, B:3, C:1}

    Comparison rules:
      VC1 <= VC2  iff  every entry in VC1 <= corresponding entry in VC2
      VC1 < VC2   iff  VC1 <= VC2 AND VC1 != VC2  (causally before)
      CONCURRENT  iff  neither VC1 <= VC2 nor VC2 <= VC1

    Merge: element-wise max.

    Node A sends msg with clock {A:2, B:1}
    Node B receives, merges with its own {A:0, B:3}:
      merged = {A:max(2,0), B:max(1,3)} = {A:2, B:3}
    Then B increments its own entry: {A:2, B:4}

4. Delivery Guarantees
------------------------

    +------------------------------------------------------------------+
    | Guarantee     | Behaviour           | Duplicates? | Loss?         |
    +---------------+---------------------+-------------+---------------+
    | At-most-once  | Fire and forget     | No          | Yes           |
    |               | Send once, never    |             |               |
    |               | retry               |             |               |
    +---------------+---------------------+-------------+---------------+
    | At-least-once | Retry until ACK     | Yes         | No            |
    |               | Sender keeps trying |             | (eventually   |
    |               | until receiver      |             |  delivered)   |
    |               | acknowledges        |             |               |
    +---------------+---------------------+-------------+---------------+
    | Exactly-once  | At-least-once +     | No          | No            |
    |               | idempotent receiver |             |               |
    |               | (dedup on recv)     |             |               |
    +---------------+---------------------+-------------+---------------+

    Exactly-once is NOT a network property -- it is an APPLICATION-LEVEL
    guarantee achieved by combining retries with deduplication.

    Real-world examples:
      At-most-once:  UDP datagrams, fire-and-forget metrics
      At-least-once: SQS, RabbitMQ (default), most HTTP retries
      Exactly-once:  Kafka with idempotent producer + transactions

5. Idempotency
---------------
An operation is idempotent if applying it N times yields the same
result as applying it once:

    f(x) = f(f(x))     -- mathematical definition

    IDEMPOTENT:     PUT /user/123 {name: "Alice"}  (any number of times)
                    DELETE /item/456                (already gone? fine)
                    SET balance = 100               (always 100)

    NOT IDEMPOTENT: POST /orders                   (creates a new order)
                    balance += 10                   (accumulates)

    Patterns for making non-idempotent operations safe:

    a) Idempotency keys: client generates a unique ID per logical
       operation.  Server stores the ID and its result.  On retry,
       server returns the cached result without re-executing.

       Client                          Server
         |--- key=XYZ, charge $50 --->|  process, store (XYZ -> OK)
         |       (timeout)            |
         |--- key=XYZ, charge $50 --->|  XYZ seen, return cached OK
         |<---------- OK -------------|

    b) Natural idempotency: choose SET over INCREMENT when possible.

    c) Conditional writes (optimistic concurrency):
       UPDATE accounts SET balance = 90
       WHERE id = 123 AND version = 7;
       -- only succeeds if version still 7, preventing double-apply

6. CRDTs (Conflict-free Replicated Data Types)
------------------------------------------------
CRDTs are data structures designed so that replicas can be updated
independently and merged without conflicts.  Two families:

    State-based (CvRDT): replicas send full state, merge via a JOIN
    Operation-based (CmRDT): replicas send operations, which must
                             be commutative

    G-Counter (grow-only counter):
      Each node maintains its own counter in a vector.
      The total count = sum of all entries.
      Merge = element-wise max.

      Node A: {A:3, B:0, C:0}  total = 3
      Node B: {A:0, B:5, C:0}  total = 5
      Merge:  {A:3, B:5, C:0}  total = 8

    PN-Counter (positive-negative counter):
      Two G-Counters: one for increments (P), one for decrements (N).
      Value = sum(P) - sum(N).

    Other CRDTs: G-Set, OR-Set, LWW-Register, LWW-Map, etc.
"""

import threading
import time
import random
import uuid
import copy
from collections import defaultdict


# ---------------------------------------------------------------------------
# DEMO 1: CAP Theorem -- CP vs AP with a 3-Node Cluster
# ---------------------------------------------------------------------------

def demo_cap_theorem():
    """Simulate a 3-node cluster under network partition, comparing
    CP behaviour (reject writes) vs AP behaviour (accept with divergence)."""
    print("=" * 65)
    print("DEMO 1: CAP Theorem -- CP vs AP Under Partition")
    print("=" * 65)

    class Node:
        def __init__(self, name):
            self.name = name
            self.data = {"balance": 100}
            self.reachable = set()  # names of reachable peers

        def __repr__(self):
            return f"Node({self.name})"

    class ThreeNodeCluster:
        def __init__(self, mode):
            self.mode = mode  # "CP" or "AP"
            self.nodes = {n: Node(n) for n in ["A", "B", "C"]}
            self.lock = threading.Lock()
            # fully connected by default
            for n in self.nodes.values():
                n.reachable = {p for p in self.nodes if p != n.name}

        def partition(self, group1, group2):
            """Sever connectivity between two groups of node names."""
            for name in group1:
                self.nodes[name].reachable -= set(group2)
            for name in group2:
                self.nodes[name].reachable -= set(group1)

        def heal(self):
            """Restore full connectivity."""
            for n in self.nodes.values():
                n.reachable = {p for p in self.nodes if p != n.name}

        def write(self, node_name, key, value):
            """Attempt a write on the given node."""
            with self.lock:
                node = self.nodes[node_name]
                peers = [self.nodes[p] for p in node.reachable]

                if self.mode == "CP":
                    # Need majority (2 out of 3) to accept write
                    quorum_size = len(self.nodes) // 2 + 1
                    reachable_count = 1 + len(peers)  # self + peers
                    if reachable_count < quorum_size:
                        return False, "REJECTED: no quorum (CP mode)"
                    node.data[key] = value
                    for p in peers:
                        p.data[key] = value
                    return True, f"Write replicated to {reachable_count} nodes"
                else:  # AP
                    node.data[key] = value
                    # replicate only to reachable peers
                    for p in peers:
                        p.data[key] = value
                    unreachable = [n for n in self.nodes
                                   if n != node_name and n not in node.reachable]
                    if unreachable:
                        return True, (f"Write accepted locally + "
                                      f"{len(peers)} peers "
                                      f"(nodes {unreachable} diverged)")
                    return True, "Write replicated to all nodes"

        def read_all(self, key):
            return {n: node.data.get(key, "N/A")
                    for n, node in sorted(self.nodes.items())}

    # --- CP mode ---
    print("\n  --- CP Mode (Consistent + Partition-tolerant) ---")
    cp = ThreeNodeCluster("CP")
    print(f"  Before partition: {cp.read_all('balance')}")

    cp.partition(["A"], ["B", "C"])
    print("  Partition injected: A isolated from B,C")

    ok, msg = cp.write("A", "balance", 999)
    print(f"  Write to isolated Node A: success={ok}  ({msg})")

    ok, msg = cp.write("B", "balance", 200)
    print(f"  Write to majority Node B: success={ok}  ({msg})")

    print(f"  Reads during partition: {cp.read_all('balance')}")
    print(f"  --> Node A still shows 100 (write was rejected)")
    print(f"  --> Nodes B,C show 200 (quorum accepted the write)")

    # --- AP mode ---
    print("\n  --- AP Mode (Available + Partition-tolerant) ---")
    ap = ThreeNodeCluster("AP")
    print(f"  Before partition: {ap.read_all('balance')}")

    ap.partition(["A"], ["B", "C"])
    print("  Partition injected: A isolated from B,C")

    ok, msg = ap.write("A", "balance", 999)
    print(f"  Write to isolated Node A: success={ok}  ({msg})")

    ok, msg = ap.write("B", "balance", 200)
    print(f"  Write to majority Node B: success={ok}  ({msg})")

    print(f"  Reads during partition: {ap.read_all('balance')}")
    print(f"  --> DIVERGENCE: A=999, B=200, C=200")
    print(f"  --> AP accepted both writes, data is inconsistent")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Eventual Consistency -- Replica Convergence
# ---------------------------------------------------------------------------

def demo_eventual_consistency():
    """Simulate 3 replicas with eventual consistency: writes go to one
    replica and propagate lazily.  Show convergence after writes stop."""
    print("=" * 65)
    print("DEMO 2: Eventual Consistency -- Replica Convergence")
    print("=" * 65)

    class Replica:
        def __init__(self, name):
            self.name = name
            self.value = 0
            self.version = 0  # last-writer-wins version

        def write(self, value, version):
            if version > self.version:
                self.value = value
                self.version = version

        def __repr__(self):
            return f"{self.name}:v{self.version}={self.value}"

    replicas = [Replica("A"), Replica("B"), Replica("C")]
    lock = threading.Lock()
    timeline = []

    def snapshot():
        with lock:
            return {r.name: r.value for r in replicas}

    def gossip_round():
        """Each replica randomly talks to one peer, sharing its state."""
        with lock:
            for r in replicas:
                peer = random.choice([p for p in replicas if p is not r])
                # share state: peer adopts if version is higher
                if r.version > peer.version:
                    peer.value = r.value
                    peer.version = r.version

    # Write to only replica A
    print(f"\n  Initial state: {snapshot()}")
    replicas[0].write(42, version=1)
    timeline.append(("Write v=42 to A", snapshot()))

    print(f"  After write to A only: {snapshot()}")
    print("  (B and C are stale)")

    # Gossip rounds
    random.seed(73)
    for i in range(1, 6):
        gossip_round()
        snap = snapshot()
        timeline.append((f"Gossip round {i}", snap))
        converged = len(set(snap.values())) == 1
        marker = " <-- CONVERGED" if converged else ""
        print(f"  Gossip round {i}: {snap}{marker}")
        if converged:
            break

    # Second write to demonstrate re-convergence
    print()
    replicas[1].write(99, version=2)
    print(f"  New write v=99 to B: {snapshot()}")
    for i in range(1, 6):
        gossip_round()
        snap = snapshot()
        converged = len(set(snap.values())) == 1
        marker = " <-- CONVERGED" if converged else ""
        print(f"  Gossip round {i}: {snap}{marker}")
        if converged:
            break
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Vector Clocks -- Causal Ordering
# ---------------------------------------------------------------------------

def demo_vector_clocks():
    """Implement a VectorClock class and show causal vs concurrent events."""
    print("=" * 65)
    print("DEMO 3: Vector Clocks -- Causal Ordering")
    print("=" * 65)

    class VectorClock:
        """A vector clock for tracking causal ordering across nodes."""

        def __init__(self, node_id, nodes):
            self.node_id = node_id
            self.clock = {n: 0 for n in nodes}

        def tick(self):
            """Record a local event."""
            self.clock[self.node_id] += 1
            return dict(self.clock)

        def send(self):
            """Tick and return clock to attach to outgoing message."""
            self.tick()
            return dict(self.clock)

        def receive(self, other_clock):
            """Merge incoming clock with local, then tick."""
            for node, ts in other_clock.items():
                self.clock[node] = max(self.clock.get(node, 0), ts)
            self.clock[self.node_id] += 1
            return dict(self.clock)

        @staticmethod
        def compare(vc1, vc2):
            """Return 'BEFORE', 'AFTER', 'EQUAL', or 'CONCURRENT'."""
            all_keys = set(vc1) | set(vc2)
            leq_1_2 = all(vc1.get(k, 0) <= vc2.get(k, 0) for k in all_keys)
            leq_2_1 = all(vc2.get(k, 0) <= vc1.get(k, 0) for k in all_keys)

            if leq_1_2 and leq_2_1:
                return "EQUAL"
            elif leq_1_2:
                return "BEFORE"  # vc1 happened before vc2
            elif leq_2_1:
                return "AFTER"   # vc1 happened after vc2
            else:
                return "CONCURRENT"

        def __repr__(self):
            entries = ", ".join(f"{k}:{v}" for k, v in sorted(self.clock.items()))
            return f"VC({entries})"

    nodes = ["A", "B", "C"]
    vc_a = VectorClock("A", nodes)
    vc_b = VectorClock("B", nodes)
    vc_c = VectorClock("C", nodes)

    print(f"\n  Initial clocks:")
    print(f"    A: {vc_a}   B: {vc_b}   C: {vc_c}")

    # A does local work
    e1 = vc_a.tick()
    print(f"\n  Event 1: A does local work")
    print(f"    A: {vc_a}")

    # A sends message to B
    msg_clock = vc_a.send()
    print(f"\n  Event 2: A sends message to B (attached clock: {msg_clock})")
    vc_b.receive(msg_clock)
    print(f"    A: {vc_a}   B: {vc_b}")

    # Meanwhile C does independent local work
    e3 = vc_c.tick()
    e4 = vc_c.tick()
    print(f"\n  Events 3-4: C does two independent local operations")
    print(f"    C: {vc_c}")

    # Compare events
    a_clock = dict(vc_a.clock)
    b_clock = dict(vc_b.clock)
    c_clock = dict(vc_c.clock)

    print(f"\n  Comparing causal relationships:")
    rel_ab = VectorClock.compare(a_clock, b_clock)
    print(f"    A {a_clock} vs B {b_clock}: {rel_ab}")
    print(f"    (A happened BEFORE B -- A's message caused B's state)")

    rel_ac = VectorClock.compare(a_clock, c_clock)
    print(f"    A {a_clock} vs C {c_clock}: {rel_ac}")
    print(f"    (A and C are CONCURRENT -- neither caused the other)")

    rel_bc = VectorClock.compare(b_clock, c_clock)
    print(f"    B {b_clock} vs C {c_clock}: {rel_bc}")
    print(f"    (B and C are CONCURRENT -- independent operations)")

    # B sends to C, establishing causal link
    msg2 = vc_b.send()
    vc_c.receive(msg2)
    print(f"\n  Event 5: B sends message to C")
    print(f"    B: {vc_b}   C: {vc_c}")
    b_final = dict(vc_b.clock)
    c_final = dict(vc_c.clock)
    rel = VectorClock.compare(b_final, c_final)
    print(f"    B {b_final} vs C {c_final}: {rel}")
    print(f"    (Now B happened BEFORE C -- causal link established)")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Idempotent Payment Processor
# ---------------------------------------------------------------------------

def demo_idempotent_payments():
    """An idempotent payment processor using idempotency keys.
    Simulates client retries and concurrent duplicate submissions."""
    print("=" * 65)
    print("DEMO 4: Idempotent Payment Processor")
    print("=" * 65)

    class PaymentProcessor:
        """Processes payments idempotently using client-supplied keys."""

        def __init__(self):
            self.ledger = []            # list of processed payments
            self.balance = 10000        # starting balance
            self.processed = {}         # idempotency_key -> result
            self.lock = threading.Lock()
            self.attempt_count = 0

        def charge(self, idempotency_key, amount, description):
            """Process a charge.  If the key was seen before, return
            the cached result without charging again."""
            with self.lock:
                self.attempt_count += 1

                if idempotency_key in self.processed:
                    cached = self.processed[idempotency_key]
                    print(f"    [Server] DUPLICATE key={idempotency_key[:8]}... "
                          f"returning cached result (no charge)")
                    return cached

                # Process the payment
                self.balance -= amount
                result = {
                    "status": "charged",
                    "amount": amount,
                    "description": description,
                    "remaining_balance": self.balance,
                    "idempotency_key": idempotency_key,
                }
                self.ledger.append(result)
                self.processed[idempotency_key] = result
                print(f"    [Server] PROCESSED key={idempotency_key[:8]}... "
                      f"charged ${amount} for '{description}', "
                      f"balance=${self.balance}")
                return result

    processor = PaymentProcessor()

    # Simulate a client that retries due to network issues
    print(f"\n  Starting balance: ${processor.balance}")

    print("\n  --- Client 1: Single payment with retries ---")
    key1 = str(uuid.uuid4())
    for attempt in range(1, 4):
        result = processor.charge(key1, 50, "coffee subscription")
        # Client "doesn't see" first response (simulated timeout)
        if attempt < 3:
            print(f"    [Client] Attempt {attempt}: timeout, retrying...")

    print("\n  --- Client 2: Different payment ---")
    key2 = str(uuid.uuid4())
    processor.charge(key2, 200, "annual membership")

    print("\n  --- Client 1 retries the SAME first payment again ---")
    processor.charge(key1, 50, "coffee subscription")

    print(f"\n  Final state:")
    print(f"    Balance: ${processor.balance}")
    print(f"    Ledger entries: {len(processor.ledger)}")
    print(f"    Total attempts received: {processor.attempt_count}")
    print(f"    Unique payments processed: {len(processor.processed)}")

    for i, entry in enumerate(processor.ledger, 1):
        print(f"    {i}. ${entry['amount']} - {entry['description']}")

    # Concurrent duplicate test
    print("\n  --- Concurrent duplicate submission test ---")
    key3 = str(uuid.uuid4())
    results = []

    def concurrent_charge():
        r = processor.charge(key3, 75, "shipping fee")
        results.append(r)

    threads = [threading.Thread(target=concurrent_charge) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n    5 concurrent threads, same idempotency key:")
    print(f"    Unique results: {len(set(r['remaining_balance'] for r in results))}")
    print(f"    All returned same balance: "
          f"{all(r['remaining_balance'] == results[0]['remaining_balance'] for r in results)}")
    print(f"    Total ledger entries: {len(processor.ledger)} (should be 3)")
    print(f"    Final balance: ${processor.balance}")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: G-Counter CRDT -- Grow-Only Counter
# ---------------------------------------------------------------------------

def demo_g_counter_crdt():
    """Implement a G-Counter (grow-only counter) CRDT that merges
    across 3 replicas without conflicts."""
    print("=" * 65)
    print("DEMO 5: G-Counter CRDT (Conflict-Free Replicated Data Type)")
    print("=" * 65)

    class GCounter:
        """A grow-only counter CRDT.  Each node increments only its own
        slot.  The total value is the sum of all slots.  Merge is
        element-wise max, which is commutative, associative, and
        idempotent -- so replicas always converge."""

        def __init__(self, node_id, all_nodes):
            self.node_id = node_id
            self.counts = {n: 0 for n in all_nodes}

        def increment(self, amount=1):
            """Increment this node's slot."""
            self.counts[self.node_id] += amount

        def value(self):
            """The counter's total value."""
            return sum(self.counts.values())

        def merge(self, other):
            """Merge another replica's state into this one.
            Element-wise max ensures convergence."""
            for node, count in other.counts.items():
                self.counts[node] = max(self.counts.get(node, 0), count)

        def state(self):
            return dict(self.counts)

        def __repr__(self):
            entries = ", ".join(f"{k}:{v}"
                                for k, v in sorted(self.counts.items()))
            return f"GCounter({entries}, total={self.value()})"

    nodes = ["X", "Y", "Z"]
    gc_x = GCounter("X", nodes)
    gc_y = GCounter("Y", nodes)
    gc_z = GCounter("Z", nodes)

    print(f"\n  Initial state:")
    print(f"    {gc_x}")
    print(f"    {gc_y}")
    print(f"    {gc_z}")

    # Each node increments independently (simulating offline/partitioned)
    gc_x.increment(3)
    gc_x.increment(2)   # X total = 5
    gc_y.increment(7)   # Y total = 7
    gc_z.increment(1)
    gc_z.increment(4)   # Z total = 5

    print(f"\n  After independent increments (no communication):")
    print(f"    {gc_x}  (local view: {gc_x.value()})")
    print(f"    {gc_y}  (local view: {gc_y.value()})")
    print(f"    {gc_z}  (local view: {gc_z.value()})")
    print(f"    True total: {5 + 7 + 5} = 17")
    print(f"    But each node only sees its own increments!")

    # Merge X and Y
    gc_x.merge(gc_y)
    gc_y.merge(gc_x)
    print(f"\n  After X <-> Y merge:")
    print(f"    {gc_x}")
    print(f"    {gc_y}")
    print(f"    {gc_z}  (not yet merged)")

    # Merge Z with X (which already has Y's data)
    gc_z.merge(gc_x)
    gc_x.merge(gc_z)
    gc_y.merge(gc_z)
    print(f"\n  After full merge (all nodes):")
    print(f"    {gc_x}")
    print(f"    {gc_y}")
    print(f"    {gc_z}")

    all_same = (gc_x.value() == gc_y.value() == gc_z.value())
    print(f"\n    All converged: {all_same}")
    print(f"    Final total: {gc_x.value()}")
    print(f"    Merge is idempotent: merging again changes nothing...")

    gc_x.merge(gc_y)
    gc_x.merge(gc_z)
    print(f"    After redundant merges: {gc_x.value()} (unchanged)")

    # Concurrent increments with threaded simulation
    print(f"\n  --- Threaded concurrent increment test ---")
    gc_a = GCounter("A", ["A", "B", "C"])
    gc_b = GCounter("B", ["A", "B", "C"])
    gc_c = GCounter("C", ["A", "B", "C"])

    def increment_many(counter, n):
        for _ in range(n):
            counter.increment()
            time.sleep(random.uniform(0.001, 0.005))

    t1 = threading.Thread(target=increment_many, args=(gc_a, 100))
    t2 = threading.Thread(target=increment_many, args=(gc_b, 100))
    t3 = threading.Thread(target=increment_many, args=(gc_c, 100))
    t1.start(); t2.start(); t3.start()
    t1.join(); t2.join(); t3.join()

    print(f"    Before merge: A={gc_a.value()}, B={gc_b.value()}, "
          f"C={gc_c.value()}")

    gc_a.merge(gc_b); gc_a.merge(gc_c)
    gc_b.merge(gc_a)
    gc_c.merge(gc_a)

    print(f"    After merge:  A={gc_a.value()}, B={gc_b.value()}, "
          f"C={gc_c.value()}")
    print(f"    Expected: 300, Got: {gc_a.value()}")
    assert gc_a.value() == gc_b.value() == gc_c.value() == 300
    print(f"    CRDT convergence verified!")
    print()


# ---------------------------------------------------------------------------
# DEMO 6: Delivery Guarantees Comparison
# ---------------------------------------------------------------------------

def demo_delivery_guarantees():
    """Side-by-side comparison of at-most-once, at-least-once, and
    exactly-once delivery over a simulated lossy channel."""
    print("=" * 65)
    print("DEMO 6: Delivery Guarantees Comparison")
    print("=" * 65)

    random.seed(73)
    messages = [f"msg_{i}" for i in range(20)]
    drop_rate = 0.3

    def lossy_send(msg):
        """Returns True if message gets through (70% chance)."""
        return random.random() > drop_rate

    # At-most-once: send once, never retry
    def at_most_once(msgs):
        delivered = []
        for m in msgs:
            if lossy_send(m):
                delivered.append(m)
        return delivered

    # At-least-once: retry until success, but receiver may see dupes
    def at_least_once(msgs):
        received = []
        for m in msgs:
            attempts = 0
            while True:
                attempts += 1
                if lossy_send(m):
                    received.append(m)
                    break
                else:
                    # retransmit -- the receiver might have already got it
                    # on a previous attempt where the ACK was lost
                    received.append(m)  # simulating dup delivery
        return received

    # Exactly-once: at-least-once + dedup at receiver
    def exactly_once(msgs):
        received = []
        seen = set()
        for m in msgs:
            while True:
                if lossy_send(m):
                    if m not in seen:
                        received.append(m)
                        seen.add(m)
                    break
        return received

    r_amo = at_most_once(messages)
    r_alo = at_least_once(messages)
    r_eo = exactly_once(messages)

    print(f"\n  Sent {len(messages)} messages (drop rate = {drop_rate*100:.0f}%)\n")
    print(f"  At-most-once:  {len(r_amo):2d} delivered "
          f"({len(messages) - len(r_amo)} lost)")
    print(f"  At-least-once: {len(r_alo):2d} delivered "
          f"({len(r_alo) - len(messages)} duplicates)")
    print(f"  Exactly-once:  {len(r_eo):2d} delivered "
          f"(0 lost, 0 duplicates)")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("#" * 65)
    print("# DAY 66: CAP THEOREM, CONSISTENCY MODELS, AND IDEMPOTENCY")
    print("#" * 65)
    print()

    demo_cap_theorem()
    demo_eventual_consistency()
    demo_vector_clocks()
    demo_idempotent_payments()
    demo_g_counter_crdt()
    demo_delivery_guarantees()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. CAP theorem: during a network partition, you must choose between
       consistency (CP) and availability (AP).  Partitions are inevitable,
       so CA is not a real option for distributed systems.

    2. Consistency models form a spectrum: linearizability (strongest)
       guarantees real-time ordering, eventual consistency (weakest)
       only guarantees convergence.  Choose based on your use case.

    3. Vector clocks track causality across nodes.  Two events are
       CONCURRENT if neither's clock dominates the other's.  This is
       how systems detect conflicts without a global clock.

    4. Delivery guarantees are an APPLICATION concern, not a network one.
       Exactly-once = at-least-once delivery + idempotent processing.

    5. Idempotency keys are the standard pattern for safe retries: the
       client sends a unique ID, the server deduplicates and caches.

    6. CRDTs (like G-Counter) are data structures that always merge
       without conflicts.  They trade expressiveness for guaranteed
       convergence -- ideal for AP systems.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Jepsen, "Consistency Models" — a precise map from linearizable down to
#   eventual, with the guarantees each model does and does not give —
#   https://jepsen.io/consistency
# - Shapiro et al., "A Comprehensive Study of Convergent and Commutative
#   Replicated Data Types" (INRIA, PDF) — the theory behind CRDTs and why they
#   merge without conflicts in AP systems —
#   https://hal.inria.fr/inria-00609399/document
# - Wikipedia, "Vector clock" — how vector clocks capture causal ordering
#   that a single Lamport counter cannot —
#   https://en.wikipedia.org/wiki/Vector_clock
# =============================================================================

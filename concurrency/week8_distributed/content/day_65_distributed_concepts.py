"""
Day 65: Distributed Concurrency Concepts
========================================

Topics Covered:
    CAP theorem, network partitions, idempotency, delivery semantics

This module explores the foundational ideas that govern how concurrent
and distributed systems behave when spread across multiple machines
connected by an unreliable network.

1. The CAP Theorem
-------------------
The CAP theorem (Brewer, 2000) states that a distributed data store
can provide at most TWO of three guarantees simultaneously:

    +-------------------+
    |   Consistency (C)  |  <-- Every read gets the most recent write
    +-------------------+
           /        \\
          /          \\
    +----------+   +--------------+
    | Avail (A) |   | Part-Tol (P) |
    +----------+   +--------------+
      ^                    ^
      |                    |
    Always               System
    responds            survives
    to requests        network splits

    You pick TWO:
        CP  -->  Consistent + Partition-tolerant (may refuse requests)
        AP  -->  Available + Partition-tolerant (may serve stale data)
        CA  -->  Consistent + Available (no partition tolerance -- rare)

    In practice, network partitions DO happen, so the real choice is
    between CP (sacrifice availability) and AP (sacrifice consistency).

2. Network Partitions
----------------------
A network partition occurs when communication between groups of nodes
is disrupted while the nodes themselves remain operational:

    BEFORE PARTITION:
    [Node A] <--OK--> [Node B] <--OK--> [Node C]

    AFTER PARTITION:
        Partition 1          Partition 2
    +---------------+    +---------------+
    | [Node A]      |    |      [Node C] |
    | [Node B]      | XX |               |
    +---------------+    +---------------+
                     ^^^^
                  Network break

    Each partition can still serve clients locally, but they cannot
    coordinate with each other. When the partition heals, they must
    reconcile any divergent state.

3. Idempotency
--------------
An operation is idempotent if performing it multiple times produces
the same result as performing it once:

    IDEMPOTENT:        set(account_balance, 100)
                       Calling it 1x or 5x --> balance is 100

    NOT IDEMPOTENT:    increment(account_balance, 10)
                       Calling 1x --> +10, calling 5x --> +50

    Strategy: attach a unique request ID to each operation and
    track which IDs have already been processed:

    Client                          Server
      |--- req_id=ABC, set(100) --->|  (process, store ABC)
      |          (timeout)          |
      |--- req_id=ABC, set(100) --->|  (ABC seen, skip, return OK)
      |<-------- OK ----------------|

4. Delivery Semantics
---------------------
Messages between distributed components can be delivered with
different guarantees:

    AT-MOST-ONCE:   Fire and forget. May lose messages.
        send(msg) ---> maybe received, maybe not
        Use case: metrics, logging where loss is acceptable

    AT-LEAST-ONCE:  Retry until acknowledged. May duplicate.
        send(msg) ---> ACK? no --> retry --> ACK? yes --> done
        Use case: payment processing (with idempotency!)

    EXACTLY-ONCE:   Ideal but hard. Requires deduplication.
        send(msg) ---> dedup + ACK coordination
        Use case: bank transfers, inventory updates

5. Consistency Models
---------------------
    Strong ------> All nodes see the same data at the same time
    Eventual ----> All nodes converge to the same value ... eventually
    Causal ------> Operations that are causally related are seen in order

    Timeline view of eventual consistency:

    Time -->  t0      t1      t2      t3      t4
    Node A:   [v1]    [v2]    [v2]    [v2]    [v2]
    Node B:   [v1]    [v1]    [v1]    [v2]    [v2]   <-- catches up
    Node C:   [v1]    [v1]    [v2]    [v2]    [v2]

6. Split-Brain and Quorum
--------------------------
    When a partition happens, which side gets to keep writing?
    Answer: the side with a QUORUM (majority of nodes).

    5 nodes total, partition splits into 3 and 2:
    +-------------------+    +-------------+
    | A   B   C         |    |    D   E    |
    | (3 nodes = quorum)|    | (2 = no go) |
    +-------------------+    +-------------+
      Can accept writes        Rejects writes

    Quorum rule: need > N/2 nodes to agree (for N total nodes).

    INTERVIEW: "What is the difference between consistency and availability
    in the context of CAP?" -->
    Consistency means every read returns the most recent write -- all
    nodes agree on the same value at the same time.  Availability means
    every request receives a non-error response, even if the data might
    be stale.  During a network partition (which is inevitable), you must
    choose: reject requests to stay consistent (CP), or serve potentially
    stale data to stay available (AP).  In HFT, CP is typical for order
    state (you cannot tolerate stale fills), while AP may be acceptable
    for market data (a microsecond-old quote is better than no quote).

    INTERVIEW: "What is idempotency and why does it matter in distributed systems?" -->
    An idempotent operation produces the same result whether you execute
    it once or many times.  It matters because networks lose and duplicate
    messages -- if a client times out and retries, the server may receive
    the request twice.  Making operations idempotent (e.g., "set balance
    to 100" instead of "add 10 to balance") plus deduplication via unique
    request IDs gives you safe at-least-once delivery semantics.
"""

import threading
import time
import random
import hashlib
import uuid
from collections import defaultdict


# ---------------------------------------------------------------------------
# DEMO 1: CAP Theorem Trade-offs Simulation
# ---------------------------------------------------------------------------

def demo_cap_tradeoffs():
    """Simulate a two-node system choosing between CP and AP behavior
    when a network partition occurs."""
    print("=" * 60)
    print("DEMO: CAP Theorem Trade-offs")
    print("=" * 60)

    class DistributedStore:
        """A tiny key-value store spread across two nodes."""

        def __init__(self, mode="CP"):
            self.mode = mode  # "CP" or "AP"
            self.node_a_data = {"balance": 100}
            self.node_b_data = {"balance": 100}
            self.partitioned = False
            self.lock = threading.Lock()

        def write(self, node, key, value):
            """Write to a specific node; replication depends on partition state."""
            with self.lock:
                if node == "A":
                    self.node_a_data[key] = value
                else:
                    self.node_b_data[key] = value

                if not self.partitioned:
                    # No partition: replicate to the other node
                    if node == "A":
                        self.node_b_data[key] = value
                    else:
                        self.node_a_data[key] = value
                    return True, "Write replicated to both nodes"
                else:
                    # Partition active -- behavior depends on mode
                    if self.mode == "CP":
                        # Sacrifice availability: reject the write
                        if node == "A":
                            del self.node_a_data[key]
                        else:
                            del self.node_b_data[key]
                        return False, "REJECTED: cannot reach other node (CP mode)"
                    else:
                        # AP mode: accept write locally, risk inconsistency
                        return True, "Write accepted locally (AP mode, may diverge)"

        def read(self, node, key):
            data = self.node_a_data if node == "A" else self.node_b_data
            return data.get(key, None)

    # --- CP mode ---
    print("\n--- CP Mode (Consistent + Partition-tolerant) ---")
    store_cp = DistributedStore(mode="CP")
    store_cp.partitioned = True
    success, msg = store_cp.write("A", "balance", 200)
    print(f"  Write during partition: success={success}, {msg}")
    print(f"  Node A reads balance: {store_cp.read('A', 'balance')}")
    print(f"  Node B reads balance: {store_cp.read('B', 'balance')}")
    print(f"  Result: Both nodes still show 100 (consistent, but write refused)")

    # --- AP mode ---
    print("\n--- AP Mode (Available + Partition-tolerant) ---")
    store_ap = DistributedStore(mode="AP")
    store_ap.partitioned = True
    success, msg = store_ap.write("A", "balance", 200)
    print(f"  Write during partition: success={success}, {msg}")
    print(f"  Node A reads balance: {store_ap.read('A', 'balance')}")
    print(f"  Node B reads balance: {store_ap.read('B', 'balance')}")
    print(f"  Result: Nodes disagree! A=200, B=100 (available, but inconsistent)")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Idempotency with Request Deduplication
# ---------------------------------------------------------------------------

def demo_idempotency():
    """Show how idempotency keys prevent duplicate processing when
    clients retry requests."""
    print("=" * 60)
    print("DEMO: Idempotency with Request Deduplication")
    print("=" * 60)

    class IdempotentServer:
        """A server that tracks processed request IDs to avoid duplicates."""

        def __init__(self):
            self.balance = 1000
            self.processed_ids = {}  # request_id -> result
            self.lock = threading.Lock()
            self.process_count = 0

        def transfer(self, request_id, amount):
            with self.lock:
                if request_id in self.processed_ids:
                    print(f"    [Server] Duplicate request {request_id[:8]}... "
                          f"-- returning cached result")
                    return self.processed_ids[request_id]

                self.balance -= amount
                self.process_count += 1
                result = {
                    "status": "OK",
                    "new_balance": self.balance,
                    "processed": True,
                }
                self.processed_ids[request_id] = result
                print(f"    [Server] Processed {request_id[:8]}... "
                      f"transferred ${amount}, balance=${self.balance}")
                return result

    class RetryingClient:
        """A client that retries on simulated timeouts."""

        def __init__(self, server):
            self.server = server

        def send_transfer(self, amount, max_retries=3):
            request_id = str(uuid.uuid4())
            print(f"\n  [Client] Sending transfer ${amount} "
                  f"(id={request_id[:8]}...)")

            for attempt in range(1, max_retries + 1):
                result = self.server.transfer(request_id, amount)

                # Simulate: first attempt "times out" (client doesn't see response)
                if attempt == 1 and random.random() < 0.99:
                    print(f"    [Client] Attempt {attempt}: TIMEOUT "
                          f"(response lost in network)")
                    continue

                print(f"    [Client] Attempt {attempt}: received {result['status']}")
                return result

            # Final retry always succeeds in seeing the response
            result = self.server.transfer(request_id, amount)
            print(f"    [Client] Final retry: received {result['status']}")
            return result

    server = IdempotentServer()
    client = RetryingClient(server)

    print(f"\n  Starting balance: ${server.balance}")
    client.send_transfer(50)
    client.send_transfer(75)

    print(f"\n  Final balance: ${server.balance}")
    print(f"  Total operations actually processed: {server.process_count}")
    print(f"  Total request IDs tracked: {len(server.processed_ids)}")
    print(f"  Expected balance: ${1000 - 50 - 75} = $875")
    print(f"  Idempotency prevented duplicate deductions!\n")


# ---------------------------------------------------------------------------
# DEMO 3: Delivery Semantics Comparison
# ---------------------------------------------------------------------------

def demo_delivery_semantics():
    """Compare at-most-once, at-least-once, and exactly-once delivery
    using threads to simulate senders and receivers."""
    print("=" * 60)
    print("DEMO: Delivery Semantics Comparison")
    print("=" * 60)

    results = {}

    def unreliable_channel(message, drop_probability=0.3):
        """Simulate an unreliable network: randomly drops messages."""
        return random.random() > drop_probability

    # --- At-Most-Once ---
    def at_most_once(messages):
        delivered = []
        for msg in messages:
            if unreliable_channel(msg):
                delivered.append(msg)
            # No retry -- fire and forget
        return delivered

    # --- At-Least-Once ---
    def at_least_once(messages):
        delivered = []
        for msg in messages:
            retries = 0
            while True:
                if unreliable_channel(msg):
                    delivered.append(msg)
                    break
                retries += 1
                delivered.append(msg)  # duplicates possible on re-send
                if retries > 5:
                    delivered.append(msg)
                    break
        return delivered

    # --- Exactly-Once (using dedup) ---
    def exactly_once(messages):
        delivered = []
        seen_ids = set()
        for msg in messages:
            msg_id = hashlib.md5(msg.encode()).hexdigest()
            while True:
                if unreliable_channel(msg):
                    if msg_id not in seen_ids:
                        delivered.append(msg)
                        seen_ids.add(msg_id)
                    break
                # Retry but dedup will catch duplicates
        return delivered

    random.seed(42)
    messages = [f"order_{i}" for i in range(10)]

    r1 = at_most_once(messages)
    r2 = at_least_once(messages)
    r3 = exactly_once(messages)

    print(f"\n  Sent {len(messages)} messages through unreliable channel:\n")
    print(f"  AT-MOST-ONCE:  {len(r1):2d} delivered  "
          f"(may lose: {len(messages) - len(r1)} lost)")
    print(f"  AT-LEAST-ONCE: {len(r2):2d} delivered  "
          f"(may dupe: {len(r2) - len(messages)} extra)")
    print(f"  EXACTLY-ONCE:  {len(r3):2d} delivered  "
          f"(deduped, no loss)")

    print(f"\n  At-most-once items:  {r1}")
    print(f"  At-least-once items: {r2}")
    print(f"  Exactly-once items:  {r3}")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Quorum Voting for Partition Tolerance
# ---------------------------------------------------------------------------

def demo_quorum_voting():
    """Simulate a 5-node cluster that uses quorum voting to decide
    which partition may accept writes after a network split."""
    print("=" * 60)
    print("DEMO: Quorum Voting for Partition Tolerance")
    print("=" * 60)

    class ClusterNode:
        def __init__(self, name):
            self.name = name
            self.data = {"value": 0}
            self.alive = True

        def __repr__(self):
            return f"Node({self.name})"

    class Cluster:
        def __init__(self, node_names):
            self.nodes = {name: ClusterNode(name) for name in node_names}
            self.total = len(node_names)
            self.quorum_size = self.total // 2 + 1

        def attempt_write(self, partition_nodes, key, value):
            """Try to write using only the nodes in the given partition."""
            reachable = [n for n in partition_nodes if self.nodes[n].alive]
            have_quorum = len(reachable) >= self.quorum_size
            print(f"    Partition {[str(n) for n in partition_nodes]}: "
                  f"{len(reachable)}/{self.total} nodes reachable, "
                  f"quorum needs {self.quorum_size}")

            if have_quorum:
                for name in reachable:
                    self.nodes[name].data[key] = value
                print(f"    --> QUORUM MET: write accepted, "
                      f"{key}={value} on {len(reachable)} nodes")
                return True
            else:
                print(f"    --> NO QUORUM: write rejected to preserve consistency")
                return False

    cluster = Cluster(["A", "B", "C", "D", "E"])
    print(f"\n  Cluster of {cluster.total} nodes, "
          f"quorum requires {cluster.quorum_size} nodes\n")

    # Scenario 1: 3-2 split
    print("  Scenario 1: Network splits into [A,B,C] and [D,E]")
    cluster.attempt_write(["A", "B", "C"], "counter", 42)
    cluster.attempt_write(["D", "E"], "counter", 99)

    # Scenario 2: 2-2-1 split (three-way partition)
    print("\n  Scenario 2: Three-way split [A,B], [C,D], [E]")
    cluster.attempt_write(["A", "B"], "counter", 50)
    cluster.attempt_write(["C", "D"], "counter", 60)
    cluster.attempt_write(["E"], "counter", 70)

    # Scenario 3: No partition
    print("\n  Scenario 3: No partition, all 5 nodes reachable")
    cluster.attempt_write(["A", "B", "C", "D", "E"], "counter", 100)

    print(f"\n  Final node states:")
    for name, node in sorted(cluster.nodes.items()):
        print(f"    {node}: {node.data}")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("#" * 60)
    print("# DAY 65: DISTRIBUTED CONCURRENCY CONCEPTS")
    print("#" * 60)
    print()

    demo_cap_tradeoffs()
    demo_idempotency()
    demo_delivery_semantics()
    demo_quorum_voting()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. The CAP theorem forces a choice: during a network partition,
       you must sacrifice either consistency (AP) or availability (CP).

    2. Network partitions are inevitable in distributed systems.
       Design your system to handle them gracefully, not to avoid them.

    3. Idempotency is essential for safe retries. Assign unique IDs to
       requests and track which ones have been processed to prevent
       duplicate side effects.

    4. Delivery semantics matter: at-most-once is lossy, at-least-once
       may duplicate, and exactly-once requires careful deduplication.
       Pair at-least-once delivery with idempotent operations for a
       practical approach.

    5. Quorum voting (majority agreement) lets a partitioned cluster
       decide which side may continue writing, preventing split-brain
       scenarios where both sides diverge independently.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Gilbert & Lynch, "Brewer's Conjecture and the Feasibility of Consistent,
#   Available, Partition-Tolerant Web Services" (2002, PDF) — the formal proof
#   of the CAP theorem you sketched today —
#   https://groups.csail.mit.edu/tds/papers/Gilbert/Brewer2.pdf
# - Lamport, "Time, Clocks, and the Ordering of Events in a Distributed
#   System" (1978, PDF) — happens-before, logical clocks, and why there is no
#   global 'now' across machines —
#   https://lamport.azurewebsites.net/pubs/time-clocks.pdf
# - Stripe API, "Idempotent requests" — how a real payments API uses
#   idempotency keys to make retries safe under at-least-once delivery —
#   https://docs.stripe.com/api/idempotent_requests
# =============================================================================

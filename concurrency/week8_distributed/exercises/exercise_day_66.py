"""
Exercise -- Day 66: CAP Theorem, Consistency Models, and Idempotency
=====================================================================
Instructions: Answer the quiz questions, complete the exercises,
              then check your work against the solutions at the bottom.
"""
import threading, time, queue, random, copy, uuid

# ---------- QUIZ -- 5 Multiple-Choice Questions ----------
# Q1: In the CAP theorem, when a network partition occurs, what is
#     the REAL trade-off a distributed system must make?
#     A) Consistency vs Partition-tolerance
#     B) Consistency vs Availability
#     C) Availability vs Partition-tolerance
#     D) Latency vs Throughput
#
# Q2: Under which consistency model can two clients see causally
#     related writes in different orders?
#     A) Strong consistency (linearizability)
#     B) Sequential consistency
#     C) Causal consistency
#     D) Eventual consistency
#
# Q3: Given vector clocks VC1={A:3, B:2, C:1} and VC2={A:2, B:4, C:1},
#     what is their causal relationship?
#     A) VC1 happened before VC2
#     B) VC2 happened before VC1
#     C) They are concurrent (no causal relationship)
#     D) They are equal
#
# Q4: Which idempotency pattern works by having the client generate
#     a unique ID per logical operation, sent with every retry?
#     A) Natural idempotency
#     B) Conditional writes
#     C) Idempotency keys
#     D) Optimistic locking
#
# Q5: A G-Counter CRDT merges replicas by taking the element-wise
#     maximum of each node's counter.  Why does this guarantee
#     convergence without conflicts?
#     A) Because max is commutative, associative, and idempotent
#     B) Because it uses distributed locks
#     C) Because only one node can write at a time
#     D) Because it uses vector clocks internally
#
# ANSWERS: Q1=B, Q2=D, Q3=C, Q4=C, Q5=A
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ===================================================================
# EXERCISE 1: Classify Real Systems as CP or AP
#
# For each system below, fill in "CP" or "AP" and write a one-line
# explanation in the reason string.
#
# Hints:
#   - CP systems prioritize consistency: they may reject requests
#     during a partition to avoid serving stale data.
#   - AP systems prioritize availability: they always respond but
#     may return stale or divergent data during a partition.
# ===================================================================
def exercise_1_classify_systems():
    """Return a dict mapping system name to (classification, reason)."""
    classifications = {
        "Redis Cluster": (
            "",   # TODO: "CP" or "AP"
            "",   # TODO: one-line reason
        ),
        "PostgreSQL (single-leader replication)": (
            "",   # TODO: "CP" or "AP"
            "",   # TODO: one-line reason
        ),
        "DynamoDB (eventual consistency mode)": (
            "",   # TODO: "CP" or "AP"
            "",   # TODO: one-line reason
        ),
        "ZooKeeper": (
            "",   # TODO: "CP" or "AP"
            "",   # TODO: one-line reason
        ),
    }
    return classifications


# ===================================================================
# EXERCISE 2: Implement Vector Clocks
#
# Complete the VectorClock class with:
#   - tick(): increment this node's entry
#   - send(): tick and return a copy of the clock dict
#   - receive(other_clock): merge with incoming clock, then tick
#   - compare(vc1, vc2): return "BEFORE", "AFTER", "CONCURRENT",
#                         or "EQUAL"
#   - merge_clocks(vc1, vc2): return element-wise max (static)
# ===================================================================
class VectorClock:
    def __init__(self, node_id, all_nodes):
        self.node_id = node_id
        self.clock = {n: 0 for n in all_nodes}

    def tick(self):
        """Increment this node's logical clock entry by 1.
        Return the updated clock dict."""
        # TODO: increment self.clock[self.node_id]
        # TODO: return a copy of self.clock
        pass

    def send(self):
        """Prepare to send a message: tick first, then return clock."""
        # TODO: call tick, return the result
        pass

    def receive(self, other_clock):
        """Receive a message with the sender's clock.
        Merge (element-wise max), then tick own entry.
        Return updated clock dict."""
        # TODO: for each key in other_clock, take max with self.clock
        # TODO: then increment self.clock[self.node_id]
        # TODO: return a copy of self.clock
        pass

    @staticmethod
    def compare(vc1, vc2):
        """Compare two clock dicts.
        Return 'BEFORE' if vc1 < vc2 (vc1 happened before vc2),
               'AFTER'  if vc1 > vc2,
               'CONCURRENT' if neither dominates,
               'EQUAL' if identical."""
        # TODO: check if every entry of vc1 <= vc2 (call this leq_1_2)
        # TODO: check if every entry of vc2 <= vc1 (call this leq_2_1)
        # TODO: if both: EQUAL; if only leq_1_2: BEFORE;
        #       if only leq_2_1: AFTER; else: CONCURRENT
        pass

    @staticmethod
    def merge_clocks(vc1, vc2):
        """Return element-wise max of two clock dicts."""
        # TODO: return {k: max(vc1[k], vc2[k]) for all keys}
        pass

    def __repr__(self):
        entries = ", ".join(f"{k}:{v}" for k, v in sorted(self.clock.items()))
        return f"VC({entries})"


def exercise_2_vector_clocks():
    """Test your VectorClock implementation."""
    nodes = ["A", "B", "C"]
    vc_a = VectorClock("A", nodes)
    vc_b = VectorClock("B", nodes)

    # A does two local events
    vc_a.tick()
    vc_a.tick()
    # A sends to B
    msg = vc_a.send()
    vc_b.receive(msg)

    # TODO: print the clocks and compare them
    # TODO: assert that A happened BEFORE B
    # TODO: create vc_c, do a local tick, and assert it is
    #       CONCURRENT with both A and B
    pass


# ===================================================================
# EXERCISE 3: Idempotent HTTP Handler
#
# Build an IdempotentHandler that:
#   - Accepts (idempotency_key, operation_fn) pairs
#   - Executes operation_fn ONLY on the first call for a given key
#   - Returns the cached result on subsequent calls with the same key
#   - Is thread-safe (multiple threads may submit the same key)
# ===================================================================
class IdempotentHandler:
    def __init__(self):
        # TODO: initialize a cache dict and a threading.Lock
        pass

    def execute(self, idempotency_key, operation_fn):
        """Execute operation_fn only if idempotency_key is new.
        Return the result (fresh or cached)."""
        # TODO: acquire lock, check cache, execute if new, cache result
        pass


def exercise_3_idempotent_handler():
    """Test your IdempotentHandler."""
    handler = IdempotentHandler()
    call_count = {"n": 0}
    balance = {"amount": 1000}

    def charge_50():
        call_count["n"] += 1
        balance["amount"] -= 50
        return {"charged": 50, "balance": balance["amount"]}

    # TODO: call handler.execute with the SAME key 5 times
    # TODO: assert call_count["n"] == 1
    # TODO: assert balance["amount"] == 950 (charged only once)
    # TODO: assert all results are identical

    # TODO: test with a DIFFERENT key to confirm a new charge goes through
    # TODO: assert call_count["n"] == 2
    # TODO: assert balance["amount"] == 900

    # TODO: test thread-safety: launch 10 threads with the same NEW key
    # TODO: assert the operation ran exactly once
    pass


# ===================================================================
# EXERCISE 4: PN-Counter CRDT
#
# A PN-Counter supports both increment and decrement.  It uses TWO
# G-Counters internally: one for increments (P) and one for
# decrements (N).  The value is sum(P) - sum(N).
#
# Implement:
#   - increment(amount): add to this node's P counter
#   - decrement(amount): add to this node's N counter
#   - value(): return sum(P) - sum(N)
#   - merge(other): merge both P and N counters (element-wise max)
# ===================================================================
class PNCounter:
    def __init__(self, node_id, all_nodes):
        self.node_id = node_id
        # TODO: initialize P and N as dicts mapping each node to 0
        pass

    def increment(self, amount=1):
        """Increment this node's positive counter."""
        # TODO
        pass

    def decrement(self, amount=1):
        """Increment this node's negative counter (to represent decrement)."""
        # TODO
        pass

    def value(self):
        """Return sum(P) - sum(N)."""
        # TODO
        pass

    def merge(self, other):
        """Merge another PN-Counter: element-wise max on both P and N."""
        # TODO
        pass

    def __repr__(self):
        return f"PNCounter(node={self.node_id}, P={self.P}, N={self.N}, val={self.value()})"


def exercise_4_pn_counter():
    """Test your PNCounter implementation."""
    nodes = ["A", "B", "C"]
    pn_a = PNCounter("A", nodes)
    pn_b = PNCounter("B", nodes)
    pn_c = PNCounter("C", nodes)

    # TODO: A increments by 5, B increments by 3, C decrements by 2
    # TODO: merge all replicas together
    # TODO: assert all replicas have value() == 6  (5 + 3 - 2)

    # TODO: test that merging is idempotent (merge again, value unchanged)

    # TODO: test concurrent increments/decrements with threads
    #       e.g., 3 threads each incrementing their own replica 100 times
    #       and decrementing 30 times, then merge and verify
    #       expected value: 3 * (100 - 30) = 210
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
def solution_1():
    print("=== Solution 1: Classify Real Systems ===")
    classifications = {
        "Redis Cluster": (
            "CP",
            "Rejects writes when a master loses quorum; data consistency over availability",
        ),
        "PostgreSQL (single-leader replication)": (
            "CP",
            "Single leader rejects writes if unreachable; replicas may refuse reads to stay consistent",
        ),
        "DynamoDB (eventual consistency mode)": (
            "AP",
            "Always accepts reads/writes; replicas converge eventually but may serve stale data",
        ),
        "ZooKeeper": (
            "CP",
            "Uses ZAB consensus; minority partition stops serving to maintain consistency",
        ),
    }
    for system, (cls, reason) in classifications.items():
        print(f"  {system}: {cls}")
        print(f"    Reason: {reason}")
    print()


def solution_2():
    print("=== Solution 2: Vector Clocks ===")

    class SolvedVectorClock:
        def __init__(self, node_id, all_nodes):
            self.node_id = node_id
            self.clock = {n: 0 for n in all_nodes}

        def tick(self):
            self.clock[self.node_id] += 1
            return dict(self.clock)

        def send(self):
            self.tick()
            return dict(self.clock)

        def receive(self, other_clock):
            for node, ts in other_clock.items():
                self.clock[node] = max(self.clock.get(node, 0), ts)
            self.clock[self.node_id] += 1
            return dict(self.clock)

        @staticmethod
        def compare(vc1, vc2):
            all_keys = set(vc1) | set(vc2)
            leq_1_2 = all(vc1.get(k, 0) <= vc2.get(k, 0) for k in all_keys)
            leq_2_1 = all(vc2.get(k, 0) <= vc1.get(k, 0) for k in all_keys)
            if leq_1_2 and leq_2_1:
                return "EQUAL"
            elif leq_1_2:
                return "BEFORE"
            elif leq_2_1:
                return "AFTER"
            else:
                return "CONCURRENT"

        @staticmethod
        def merge_clocks(vc1, vc2):
            all_keys = set(vc1) | set(vc2)
            return {k: max(vc1.get(k, 0), vc2.get(k, 0)) for k in all_keys}

        def __repr__(self):
            entries = ", ".join(f"{k}:{v}" for k, v in sorted(self.clock.items()))
            return f"VC({entries})"

    nodes = ["A", "B", "C"]
    vc_a = SolvedVectorClock("A", nodes)
    vc_b = SolvedVectorClock("B", nodes)
    vc_c = SolvedVectorClock("C", nodes)

    # A does two local events
    vc_a.tick()
    vc_a.tick()
    print(f"  After A ticks twice: {vc_a}")

    # A sends to B
    msg = vc_a.send()
    vc_b.receive(msg)
    print(f"  After A sends to B:  A={vc_a}  B={vc_b}")

    rel = SolvedVectorClock.compare(dict(vc_a.clock), dict(vc_b.clock))
    print(f"  A vs B: {rel}")
    assert rel == "BEFORE", f"Expected BEFORE, got {rel}"

    # C does a local tick (independent)
    vc_c.tick()
    print(f"  C does independent tick: {vc_c}")

    rel_ac = SolvedVectorClock.compare(dict(vc_a.clock), dict(vc_c.clock))
    rel_bc = SolvedVectorClock.compare(dict(vc_b.clock), dict(vc_c.clock))
    print(f"  A vs C: {rel_ac}")
    print(f"  B vs C: {rel_bc}")
    assert rel_ac == "CONCURRENT"
    assert rel_bc == "CONCURRENT"

    merged = SolvedVectorClock.merge_clocks(dict(vc_a.clock), dict(vc_c.clock))
    print(f"  Merge A+C: {merged}")
    print("  Vector clock operations verified.\n")


def solution_3():
    print("=== Solution 3: Idempotent HTTP Handler ===")

    class SolvedHandler:
        def __init__(self):
            self._cache = {}
            self._lock = threading.Lock()

        def execute(self, idempotency_key, operation_fn):
            with self._lock:
                if idempotency_key in self._cache:
                    return self._cache[idempotency_key]
                result = operation_fn()
                self._cache[idempotency_key] = result
                return result

    handler = SolvedHandler()
    call_count = {"n": 0}
    balance = {"amount": 1000}

    def charge_50():
        call_count["n"] += 1
        balance["amount"] -= 50
        return {"charged": 50, "balance": balance["amount"]}

    # Same key 5 times
    key = "payment-abc-123"
    results = [handler.execute(key, charge_50) for _ in range(5)]
    assert call_count["n"] == 1, f"Expected 1 call, got {call_count['n']}"
    assert balance["amount"] == 950
    assert all(r == results[0] for r in results)
    print(f"  5 calls, same key: call_count={call_count['n']}, "
          f"balance=${balance['amount']}")

    # Different key
    key2 = "payment-def-456"
    handler.execute(key2, charge_50)
    assert call_count["n"] == 2
    assert balance["amount"] == 900
    print(f"  New key: call_count={call_count['n']}, balance=${balance['amount']}")

    # Thread-safety test
    key3 = "payment-ghi-789"
    thread_results = []
    call_before = call_count["n"]

    def thread_fn():
        r = handler.execute(key3, charge_50)
        thread_results.append(r)

    threads = [threading.Thread(target=thread_fn) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert call_count["n"] == call_before + 1
    assert len(set(r["balance"] for r in thread_results)) == 1
    print(f"  10 concurrent threads, same key: "
          f"call_count={call_count['n']}, balance=${balance['amount']}")
    print("  Idempotent handler verified.\n")


def solution_4():
    print("=== Solution 4: PN-Counter CRDT ===")

    class SolvedPNCounter:
        def __init__(self, node_id, all_nodes):
            self.node_id = node_id
            self.P = {n: 0 for n in all_nodes}
            self.N = {n: 0 for n in all_nodes}

        def increment(self, amount=1):
            self.P[self.node_id] += amount

        def decrement(self, amount=1):
            self.N[self.node_id] += amount

        def value(self):
            return sum(self.P.values()) - sum(self.N.values())

        def merge(self, other):
            for node in self.P:
                self.P[node] = max(self.P[node], other.P.get(node, 0))
                self.N[node] = max(self.N[node], other.N.get(node, 0))

        def __repr__(self):
            return (f"PNCounter(node={self.node_id}, P={self.P}, "
                    f"N={self.N}, val={self.value()})")

    nodes = ["A", "B", "C"]
    pn_a = SolvedPNCounter("A", nodes)
    pn_b = SolvedPNCounter("B", nodes)
    pn_c = SolvedPNCounter("C", nodes)

    pn_a.increment(5)
    pn_b.increment(3)
    pn_c.decrement(2)

    print(f"  Before merge:")
    print(f"    A: {pn_a}")
    print(f"    B: {pn_b}")
    print(f"    C: {pn_c}")

    # Full merge
    pn_a.merge(pn_b); pn_a.merge(pn_c)
    pn_b.merge(pn_a)
    pn_c.merge(pn_a)

    print(f"  After merge:")
    print(f"    A: {pn_a}")
    print(f"    B: {pn_b}")
    print(f"    C: {pn_c}")
    assert pn_a.value() == pn_b.value() == pn_c.value() == 6
    print(f"  All replicas converged to value={pn_a.value()} (5+3-2=6)")

    # Idempotent merge
    pn_a.merge(pn_b)
    pn_a.merge(pn_c)
    assert pn_a.value() == 6
    print(f"  After redundant merge: value={pn_a.value()} (idempotent)")

    # Threaded test
    pn2_a = SolvedPNCounter("A", nodes)
    pn2_b = SolvedPNCounter("B", nodes)
    pn2_c = SolvedPNCounter("C", nodes)

    def inc_dec(counter, incs, decs):
        for _ in range(incs):
            counter.increment()
        for _ in range(decs):
            counter.decrement()

    threads = [
        threading.Thread(target=inc_dec, args=(pn2_a, 100, 30)),
        threading.Thread(target=inc_dec, args=(pn2_b, 100, 30)),
        threading.Thread(target=inc_dec, args=(pn2_c, 100, 30)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    pn2_a.merge(pn2_b); pn2_a.merge(pn2_c)
    pn2_b.merge(pn2_a); pn2_c.merge(pn2_a)

    expected = 3 * (100 - 30)
    print(f"  Threaded test: value={pn2_a.value()}, expected={expected}")
    assert pn2_a.value() == pn2_b.value() == pn2_c.value() == expected
    print("  PN-Counter CRDT verified.\n")


# ===================================================================
if __name__ == "__main__":
    print("Day 73 -- CAP Theorem, Consistency Models, and Idempotency\n")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    print("All solutions completed successfully.")

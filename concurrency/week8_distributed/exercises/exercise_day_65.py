"""
Exercise -- Day 65: Distributed Concurrency Concepts
=====================================================
Instructions: Answer the quiz questions, complete the exercises,
              then check your work against the solutions at the bottom.
"""
import threading, time, queue, random

# ---------- QUIZ -- 5 Multiple-Choice Questions ----------
# Q1: The CAP theorem says a distributed system can guarantee at most
#     how many of Consistency, Availability, Partition-tolerance?
#     A) One   B) Two   C) Three   D) Depends on network latency
#
# Q2: During a network partition, a CP system will:
#     A) Serve stale data   B) Refuse requests until partition heals
#     C) Auto-merge data    D) Shut down permanently
#
# Q3: An operation is idempotent if:
#     A) It can only run once
#     B) Applying it many times gives the same result as once
#     C) It completes within a fixed time   D) It needs no network
#
# Q4: "At-least-once" delivery means:
#     A) Delivered exactly once   B) May be lost, never duplicated
#     C) Guaranteed to arrive, may arrive more than once
#     D) Delivered at most once
#
# Q5: Which strategy pairs with at-least-once for effectively-once?
#     A) More bandwidth   B) Deduplication using unique operation IDs
#     C) Smaller payloads   D) UDP instead of TCP
#
# QUIZ ANSWERS: Q1:B  Q2:B  Q3:B  Q4:C  Q5:B
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ===================================================================
# EXERCISE 1: Simulate a CP vs AP system
# Two "node" threads share a data store.  A partition (Event) blocks
# sync.  CP mode: refuse reads during partition.  AP mode: serve stale.
# ===================================================================
def exercise_1_cp_vs_ap():
    shared_value = {"v": 0}
    partition_active = threading.Event()
    results = {"cp": [], "ap": []}

    def cp_node():
        # TODO: loop 5 times, sleep 0.05s each.
        # If partitioned, append "ERROR"; else append shared_value["v"].
        pass

    def ap_node():
        # TODO: keep local_cache=0. Loop 5 times, sleep 0.05s.
        # If NOT partitioned, sync local_cache. Always append local_cache.
        pass

    # TODO: start threads, set shared_value["v"]=1 after 0.06s,
    # activate partition and set value=42 after another 0.06s,
    # clear partition after 0.12s, join, print results.
    pass

# ===================================================================
# EXERCISE 2: Implement an idempotent operation handler
# First call with an operation_id runs compute_fn and caches result.
# Subsequent calls with same id return cached result, skip compute_fn.
# ===================================================================
class IdempotentHandler:
    def __init__(self):
        pass  # TODO: init cache dict and lock

    def execute(self, operation_id, compute_fn):
        """Run compute_fn only if operation_id is new. Return result."""
        pass  # TODO

def exercise_2_idempotent_handler():
    handler = IdempotentHandler()
    call_count = {"n": 0}
    def expensive_work():
        call_count["n"] += 1
        return call_count["n"] * 10
    # TODO: call handler.execute("op-1", expensive_work) three times.
    # All must return 10 and call_count["n"] must be 1.
    pass

# ===================================================================
# EXERCISE 3: At-least-once delivery with deduplication
# Sender retries each message 1-3 times into a queue.
# Receiver deduplicates by message ID, records unique deliveries.
# ===================================================================
def exercise_3_delivery_dedup():
    msg_queue = queue.Queue()
    delivered, seen_ids = [], set()
    lock = threading.Lock()
    stop_event = threading.Event()

    def sender_thread(messages):
        pass  # TODO: for each (id, payload), put 1-3 copies in queue

    def receiver_thread():
        pass  # TODO: consume queue, skip seen ids, append unique msgs

    # TODO: create 5 messages, start threads, join, print & assert.
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
def solution_1():
    print("=== Solution 1: CP vs AP System ===")
    shared_value = {"v": 0}
    partition_active = threading.Event()
    results = {"cp": [], "ap": []}

    def cp_node():
        for _ in range(5):
            time.sleep(0.05)
            if partition_active.is_set():
                results["cp"].append("ERROR")
            else:
                results["cp"].append(shared_value["v"])

    def ap_node():
        local_cache = 0
        for _ in range(5):
            time.sleep(0.05)
            if not partition_active.is_set():
                local_cache = shared_value["v"]
            results["ap"].append(local_cache)

    t_cp = threading.Thread(target=cp_node)
    t_ap = threading.Thread(target=ap_node)
    t_cp.start(); t_ap.start()
    time.sleep(0.06); shared_value["v"] = 1
    time.sleep(0.06); partition_active.set(); shared_value["v"] = 42
    time.sleep(0.12); partition_active.clear()
    t_cp.join(); t_ap.join()
    print(f"  CP reads: {results['cp']}")
    print(f"  AP reads: {results['ap']}")
    print("  CP returned ERROR during partition (unavailable).")
    print("  AP returned stale data during partition (inconsistent).\n")

def solution_2():
    print("=== Solution 2: Idempotent Handler ===")

    class SolvedHandler:
        def __init__(self):
            self._cache, self._lock = {}, threading.Lock()
        def execute(self, op_id, compute_fn):
            with self._lock:
                if op_id in self._cache:
                    return self._cache[op_id]
                result = compute_fn()
                self._cache[op_id] = result
                return result

    handler = SolvedHandler()
    count = {"n": 0}
    def work():
        count["n"] += 1
        return count["n"] * 10

    r1 = handler.execute("op-1", work)
    r2 = handler.execute("op-1", work)
    r3 = handler.execute("op-1", work)
    print(f"  Results: {r1}, {r2}, {r3}  |  calls: {count['n']}")
    assert r1 == r2 == r3 == 10 and count["n"] == 1

    # Concurrent test
    h2, results, c2 = SolvedHandler(), [], {"n": 0}
    def cwork():
        c2["n"] += 1; time.sleep(0.01); return c2["n"] * 100
    def tfn():
        results.append(h2.execute("shared", cwork))
    threads = [threading.Thread(target=tfn) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()
    print(f"  Concurrent: {results}  |  all same: {len(set(results)) == 1}")
    print("  Idempotency verified.\n")

def solution_3():
    print("=== Solution 3: At-Least-Once Delivery with Dedup ===")
    msg_queue = queue.Queue()
    delivered, seen_ids = [], set()
    lock = threading.Lock()
    stop_event = threading.Event()

    def sender_thread(messages):
        for msg_id, payload in messages:
            for _ in range(random.randint(1, 3)):
                msg_queue.put((msg_id, payload))
                time.sleep(random.uniform(0.005, 0.02))
        time.sleep(0.1); stop_event.set()

    def receiver_thread():
        while not stop_event.is_set() or not msg_queue.empty():
            try:
                msg_id, payload = msg_queue.get(timeout=0.05)
            except queue.Empty:
                continue
            with lock:
                if msg_id not in seen_ids:
                    seen_ids.add(msg_id)
                    delivered.append((msg_id, payload))

    messages = [
        ("msg-1", "create_user_alice"), ("msg-2", "create_user_bob"),
        ("msg-3", "update_balance"),    ("msg-4", "send_welcome"),
        ("msg-5", "log_signup"),
    ]
    sender = threading.Thread(target=sender_thread, args=(messages,))
    receiver = threading.Thread(target=receiver_thread)
    sender.start(); receiver.start()
    sender.join(); receiver.join()
    print(f"  Original: {len(messages)}  |  Unique delivered: {len(delivered)}")
    for mid, p in delivered:
        print(f"    {mid}: {p}")
    assert len(delivered) == len(messages)
    assert len(set(d[0] for d in delivered)) == len(delivered)
    print("  Deduplication verified: each message processed exactly once.\n")

# ===================================================================
if __name__ == "__main__":
    print("Day 46 -- Distributed Concurrency Concepts\n")
    solution_1()
    solution_2()
    solution_3()
    print("All solutions completed successfully.")

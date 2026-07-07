"""
Exercise -- Day 7: Condition Variables
=======================================
Quiz and hands-on exercises covering wait/notify, spurious wakeups,
while vs if guards, notify vs notify_all, and coordination patterns.
"""

import threading
import time
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# QUIZ -- 5 Multiple-Choice Questions
# =============================================================================
# Q1: What happens if a thread calls cond.wait() WITHOUT holding the lock?
#     a) It silently does nothing         b) It raises RuntimeError
#     c) It acquires the lock, then waits d) It deadlocks
#
# Q2: Why must the wait condition be checked in a while loop, not an if?
#     a) A while loop is faster
#     b) The Condition object requires it by contract
#     c) Spurious wakeups can cause wait() to return even when the
#        condition is not yet true
#     d) notify() can only wake threads inside while loops
#
# Q3: What does cond.notify(1) do?
#     a) Wakes all waiting threads        b) Wakes exactly one waiting thread
#     c) Wakes the longest-waiting thread  d) Releases the underlying lock
#
# Q4: When should you prefer notify_all() over notify()?
#     a) Always -- notify() is deprecated
#     b) When multiple waiters may each be able to proceed
#     c) When you want better performance
#     d) Only when using RLock instead of Lock
#
# Q5: After cond.wait() returns, the calling thread:
#     a) Does not hold the lock           b) Holds the lock (re-acquired)
#     c) Holds a different lock            d) Must call cond.acquire() manually
#
# ANSWERS: Q1=b  Q2=c  Q3=b  Q4=b  Q5=b

# =============================================================================
# EXERCISE 1: Ping-Pong
# =============================================================================
# Two threads alternate "ping" and "pong" using a Condition variable.
# Return a list like ["ping", "pong", "ping", "pong", ...] for N rounds.

def exercise_1_ping_pong(rounds: int = 5) -> list[str]:
    """Two threads alternate 'ping' and 'pong' using a Condition."""
    result = []
    # TODO: implement
    return result

# =============================================================================
# EXERCISE 2: Bounded Buffer
# =============================================================================
# Implement a bounded buffer (capacity=5) with Condition. Producers block
# when full; consumers block when empty. Use while-loop guards.
# Spawn 2 producers (10 items each) and 2 consumers (10 items each).
# Return the sorted list of all consumed items.

class BoundedBuffer:
    def __init__(self, capacity: int = 5):
        pass  # TODO

    def put(self, item):
        pass  # TODO

    def get(self):
        pass  # TODO

def exercise_2_bounded_buffer() -> list[int]:
    consumed = []
    # TODO: implement
    return sorted(consumed)

# =============================================================================
# EXERCISE 3: Barrier with Condition
# =============================================================================
# Implement a barrier for N threads using Condition. Each thread calls wait()
# and blocks until all N have arrived. Return a list of time.monotonic()
# timestamps captured right after the barrier releases.

class SimpleBarrier:
    def __init__(self, parties: int):
        pass  # TODO

    def wait(self):
        pass  # TODO

def exercise_3_barrier_with_condition(n_threads: int = 4) -> list[float]:
    release_times = []
    # TODO: implement
    return release_times

# =============================================================================
# EXERCISE 4: Event Dispatcher
# =============================================================================
# Producer dispatches an event dict ({"type": ..., "data": ...}).
# Multiple consumers wait for the event via wait_for_event().
# Producer uses notify_all() so every consumer wakes up.
# Return sorted list of consumer result strings.

class EventDispatcher:
    def __init__(self):
        pass  # TODO

    def dispatch(self, event: dict):
        pass  # TODO

    def wait_for_event(self) -> dict:
        pass  # TODO

def exercise_4_event_dispatcher(n_consumers: int = 4) -> list[str]:
    results = []
    # TODO: implement
    return sorted(results)


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_ping_pong(rounds: int = 5) -> list[str]:
    result, turn, cond = [], {"v": "ping"}, threading.Condition()
    def run(label, other):
        for _ in range(rounds):
            with cond:
                while turn["v"] != label:
                    cond.wait()
                result.append(label)
                turn["v"] = other
                cond.notify()
    t1 = threading.Thread(target=run, args=("ping", "pong"))
    t2 = threading.Thread(target=run, args=("pong", "ping"))
    t1.start(); t2.start(); t1.join(); t2.join()
    return result

def solution_2_bounded_buffer() -> list[int]:
    class Buf:
        def __init__(self, cap=5):
            self.buf, self.cap, self.cond = [], cap, threading.Condition()
        def put(self, item):
            with self.cond:
                while len(self.buf) >= self.cap:
                    self.cond.wait()
                self.buf.append(item)
                self.cond.notify_all()
        def get(self):
            with self.cond:
                while not self.buf:
                    self.cond.wait()
                item = self.buf.pop(0)
                self.cond.notify_all()
                return item
    buf, consumed, lock = Buf(5), [], threading.Lock()
    def producer(start, n):
        for i in range(n):
            buf.put(start + i)
            time.sleep(random.uniform(0.001, 0.005))
    def consumer(n):
        for _ in range(n):
            with lock:
                consumed.append(buf.get())
    threads = [threading.Thread(target=producer, args=(0, 10)),
               threading.Thread(target=producer, args=(100, 10)),
               threading.Thread(target=consumer, args=(10,)),
               threading.Thread(target=consumer, args=(10,))]
    for t in threads: t.start()
    for t in threads: t.join()
    return sorted(consumed)

def solution_3_barrier_with_condition(n_threads: int = 4) -> list[float]:
    class Bar:
        def __init__(self, parties):
            self.parties, self.count, self.cond = parties, 0, threading.Condition()
        def wait(self):
            with self.cond:
                self.count += 1
                if self.count == self.parties:
                    self.cond.notify_all()
                else:
                    while self.count < self.parties:
                        self.cond.wait()
    barrier, times, lock = Bar(n_threads), [], threading.Lock()
    def worker():
        time.sleep(random.uniform(0.01, 0.05))
        barrier.wait()
        with lock:
            times.append(time.monotonic())
    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in threads: t.start()
    for t in threads: t.join()
    return times

def solution_4_event_dispatcher(n_consumers: int = 4) -> list[str]:
    class Disp:
        def __init__(self):
            self.event, self.cond = None, threading.Condition()
        def dispatch(self, event):
            with self.cond:
                self.event = event
                self.cond.notify_all()
        def wait_for_event(self):
            with self.cond:
                while self.event is None:
                    self.cond.wait()
                return self.event
    disp, results, lock = Disp(), [], threading.Lock()
    def consumer(cid):
        ev = disp.wait_for_event()
        with lock:
            results.append(f"consumer-{cid} got {ev['type']}: {ev['data']}")
    threads = [threading.Thread(target=consumer, args=(i,)) for i in range(n_consumers)]
    for t in threads: t.start()
    time.sleep(0.05)
    disp.dispatch({"type": "alert", "data": "system ready"})
    for t in threads: t.join()
    return sorted(results)


# =============================================================================
# MAIN -- Run and verify solutions
# =============================================================================

# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_producer_consumer_condvar():
    """
    Implement a producer-consumer pattern using a Condition variable
    with a bounded buffer of size 5.

    - 1 producer thread generates items 0..19 and puts them into the buffer.
      If the buffer is full (5 items), the producer waits.
    - 1 consumer thread takes items from the buffer and collects them.
      If the buffer is empty, the consumer waits.
    - After all 20 items are produced and consumed, assert the consumer
      got items 0..19 in order.

    Hint: See Day 7, Section 2 (Condition variable wait/notify) --
    use a while loop (not if) to guard against spurious wakeups.
    Always call cond.notify() after modifying the buffer.
    """
    import threading

    buffer = []
    BUFFER_SIZE = 5
    collected = []
    # TODO: Create a Condition variable
    # cond = ???

    def producer():
        for i in range(20):
            # TODO: Acquire the condition
            # TODO: While buffer is full, wait
            # TODO: Append i to buffer
            # TODO: Notify the consumer
            pass  # Replace with your implementation

    def consumer():
        for _ in range(20):
            # TODO: Acquire the condition
            # TODO: While buffer is empty, wait
            # TODO: Pop item from front of buffer (buffer.pop(0))
            # TODO: Notify the producer
            # TODO: Append item to collected
            pass  # Replace with your implementation

    prod = threading.Thread(target=producer)
    cons = threading.Thread(target=consumer)
    prod.start()
    cons.start()
    prod.join()
    cons.join()

    assert collected == list(range(20)), (
        f"Expected 0..19 in order, got {collected}"
    )
    print(f"PASSED: Producer-consumer with condvar collected {len(collected)} items!")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║              STOP — CODING-EXERCISE SOLUTIONS BELOW              ║
# ║   Try the coding exercises above before scrolling past here.     ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_coding_exercise_1_producer_consumer_condvar():
    buffer = []
    BUFFER_SIZE = 5
    collected = []
    cond = threading.Condition()

    def producer():
        for i in range(20):
            with cond:
                while len(buffer) >= BUFFER_SIZE:
                    cond.wait()
                buffer.append(i)
                cond.notify()

    def consumer():
        for _ in range(20):
            with cond:
                while len(buffer) == 0:
                    cond.wait()
                item = buffer.pop(0)
                cond.notify()
            collected.append(item)

    prod = threading.Thread(target=producer)
    cons = threading.Thread(target=consumer)
    prod.start()
    cons.start()
    prod.join()
    cons.join()

    assert collected == list(range(20)), (
        f"Expected 0..19 in order, got {collected}"
    )
    print(f"PASSED: Producer-consumer with condvar collected {len(collected)} items!")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 5 EXERCISES: CONDITION VARIABLES")
    print("=" * 60)

    print("\n--- Exercise 1: Ping-Pong ---")
    r1 = solution_1_ping_pong(5)
    assert r1 == ["ping", "pong"] * 5, f"Unexpected: {r1}"
    print(f"  Result: {r1}")
    print("  PASSED")

    print("\n--- Exercise 2: Bounded Buffer ---")
    r2 = solution_2_bounded_buffer()
    assert r2 == sorted(list(range(10)) + list(range(100, 110))), f"Unexpected: {r2}"
    print(f"  Consumed {len(r2)} items: {r2}")
    print("  PASSED")

    print("\n--- Exercise 3: Barrier with Condition ---")
    r3 = solution_3_barrier_with_condition(4)
    assert len(r3) == 4
    spread = max(r3) - min(r3)
    print(f"  Release times: {[f'{t:.6f}' for t in r3]}")
    print(f"  Spread: {spread:.6f}s (should be < 0.01s)")
    assert spread < 0.01, f"Spread too large: {spread:.6f}s"
    print("  PASSED")

    print("\n--- Exercise 4: Event Dispatcher ---")
    r4 = solution_4_event_dispatcher(4)
    assert len(r4) == 4
    for e in r4:
        assert "alert" in e and "system ready" in e
    for e in r4:
        print(f"    {e}")
    print("  PASSED")

    print("\n" + "=" * 60)
    print("  CODING EXERCISES")
    print("=" * 60)
    print("  Uncomment to run:")
    print("    coding_exercise_1_producer_consumer_condvar()")
    # coding_exercise_1_producer_consumer_condvar()
    print("\n--- Coding Exercise 1: Producer-Consumer Condvar ---")
    solution_coding_exercise_1_producer_consumer_condvar()

    print("\n" + "=" * 60)
    print("  ALL EXERCISES PASSED")
    print("=" * 60 + "\n")

"""
Exercise -- Day 59: Lock-Free Theory
=====================================

Lock-free programming replaces locks with Compare-And-Swap (CAS):
atomically check whether a location holds an expected value and, if so,
replace it.  On failure the caller retries in a loop.

Python has no hardware CAS, so we emulate it with a tiny internal lock
held only during the compare-and-swap itself.

QUIZ SECTION
------------
Q1: What does a CAS operation do atomically?
    A) Acquire a lock, write, release the lock
    B) Compare current value to expected; if equal, swap in the new value
    C) Increment a counter and return the old value
    D) Block all other threads until the write completes

Q2: In a CAS retry loop, what happens when the CAS fails?
    A) The thread raises an exception
    B) The thread sleeps for a random backoff period
    C) The thread re-reads the current value and retries
    D) The thread acquires a fallback mutex

Q3: What is the ABA problem?
    A) A deadlock caused by two threads acquiring locks in opposite order
    B) A race where a value changes A->B->A, fooling a CAS
    C) A livelock where threads keep retrying without progress
    D) An issue where atomic operations are not supported by the CPU

Q4: How does a stamped reference solve the ABA problem?
    A) It uses a mutex to serialize all writes
    B) It pairs the value with a monotonically increasing version so
       the CAS also checks the stamp
    C) It disables thread preemption during the CAS
    D) It copies the value into thread-local storage before comparing

Q5: Why is a CAS counter "lock-free" even though threads may retry?
    A) No thread blocks waiting for another to release a lock -- at
       least one thread always makes progress
    B) Retries never actually happen in practice
    C) The GIL already prevents true parallelism
    D) The counter uses wait-free memory barriers

QUIZ ANSWERS
------------
Q1: B -- CAS atomically compares and conditionally swaps in one step.
Q2: C -- The thread re-reads the latest value and retries.
Q3: B -- The value reverts to its original, hiding an intermediate change.
Q4: B -- The stamp changes on every write, so a stale (value, stamp)
         pair never matches even if the value recurs.
Q5: A -- Lock-freedom guarantees system-wide progress without blocking.
"""

import threading
import time

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISE 1 -- CAS Counter
# ---------------------------------------------------------------------------
# Implement CASCounter with _value and a tiny _cas_lock.
# compare_and_swap(expected, new_value) -> bool  (atomic check+set)
# increment() uses a CAS retry loop to add 1; get() returns value.
# Launch 8 threads each incrementing 1000 times. Return final value.

def exercise_1_cas_counter():
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 2 -- ABA Demonstration with Stamped Fix
# StampedValue holds (value, stamp); stamp starts 0, increments on CAS.
# cas(expected_value, expected_stamp, new_value) -> bool.
# Thread-1 reads (A,0), sleeps.  Thread-2: A->B.  Thread-3: B->A.
# Thread-1 wakes, tries CAS(A,0,C) -- must FAIL (stamp is now 2).
# Return {"aba_detected": bool, "final_value": str}.

def exercise_2_aba_demo():
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Generic Compare-and-Set Register
# CASRegister holds any Python object.
# compare_and_set(expected, new_value) -> bool.
# transform(fn): CAS retry loop -- read old, compute fn(old), CAS.
# 6 threads each append their id to a tuple via transform().
# Return the final tuple (length must be 6).

def exercise_3_compare_and_set():
    pass  # TODO

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ── C/C++ Reference Numbers ──────────────────────────────────────
# Python CAS simulation: ~1-10us per operation (lock overhead)
# C __sync_val_compare_and_swap: ~5-15ns per CAS (200-1000x faster)
# Python GIL serializes threads, hiding real contention patterns
# ─────────────────────────────────────────────────────────────────

class CASCounter:
    def __init__(self, initial=0):
        self._value = initial
        self._cas_lock = threading.Lock()

    def get(self):
        return self._value

    def compare_and_swap(self, expected, new_value):
        with self._cas_lock:
            if self._value == expected:
                self._value = new_value
                return True
            return False

    def increment(self):
        while True:
            old = self._value
            if self.compare_and_swap(old, old + 1):
                return old + 1


class StampedValue:
    def __init__(self, value, stamp=0):
        self._value = value
        self._stamp = stamp
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            return self._value, self._stamp

    def cas(self, expected_value, expected_stamp, new_value):
        with self._lock:
            if self._value == expected_value and self._stamp == expected_stamp:
                self._value = new_value
                self._stamp += 1
                return True
            return False


class CASRegister:
    def __init__(self, initial=None):
        self._value = initial
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            return self._value

    def compare_and_set(self, expected, new_value):
        with self._lock:
            if self._value == expected or self._value is expected:
                self._value = new_value
                return True
            return False

    def transform(self, fn):
        while True:
            old = self.get()
            if self.compare_and_set(old, fn(old)):
                return


# --- Solution 1 -------------------------------------------------------

def solution_1():
    counter = CASCounter(0)
    threads_n, per = 8, 1000

    def worker():
        for _ in range(per):
            counter.increment()

    ts = [threading.Thread(target=worker) for _ in range(threads_n)]
    for t in ts: t.start()
    for t in ts: t.join()

    final = counter.get()
    print("=== Solution 1: CAS Counter ===")
    print(f"  {threads_n} threads x {per} increments = {final} (expected {threads_n * per})")
    print(f"  Correct: {final == threads_n * per}\n")
    return final


# --- Solution 2 -------------------------------------------------------

def solution_2():
    sv = StampedValue("A", stamp=0)
    results = {}
    barrier = threading.Barrier(3)

    def thread_1():
        val, stamp = sv.get()          # reads (A, 0)
        barrier.wait()
        time.sleep(0.1)                # let ABA happen
        results["ok"] = sv.cas(val, stamp, "C")

    def thread_2():
        barrier.wait()
        while True:
            v, s = sv.get()
            if v == "A" and sv.cas("A", s, "B"):
                break

    def thread_3():
        barrier.wait()
        time.sleep(0.05)
        while True:
            v, s = sv.get()
            if v == "B" and sv.cas("B", s, "A"):
                break

    for t in [threading.Thread(target=f) for f in (thread_1, thread_2, thread_3)]:
        t.start()
    for t in threading.enumerate():
        if t is not threading.current_thread():
            t.join()

    final_val, final_stamp = sv.get()
    aba_detected = not results.get("ok", True)
    print("=== Solution 2: ABA Demonstration ===")
    print(f"  Thread-1 CAS succeeded: {results.get('ok')}")
    print(f"  ABA detected (blocked): {aba_detected}")
    print(f"  Final: value={final_val!r}, stamp={final_stamp}\n")
    return {"aba_detected": aba_detected, "final_value": final_val}


# --- Solution 3 -------------------------------------------------------

def solution_3():
    reg = CASRegister(initial=())

    def worker(tid):
        reg.transform(lambda cur: cur + (tid,))

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in ts: t.start()
    for t in ts: t.join()

    final = reg.get()
    print("=== Solution 3: Compare-and-Set Register ===")
    print(f"  Final tuple : {final}")
    print(f"  Length={len(final)}, all present={set(final) == set(range(6))}\n")
    return final


# ===================================================================
if __name__ == "__main__":
    print("Day 41 -- Lock-Free Theory\n")
    t0 = time.perf_counter()
    solution_1()
    solution_2()
    solution_3()
    print(f"All solutions completed in {time.perf_counter() - t0:.3f}s")

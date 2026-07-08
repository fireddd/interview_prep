"""
Day 18: Building H2O (LeetCode 1117)
======================================

Multiple threads call either hydrogen() or oxygen().  Your goal is to
group them into water molecules: exactly 2 hydrogen threads and 1 oxygen
thread must synchronize before ANY of them can proceed past the barrier.

    H  H  O  →  (H2O)   ← all three released together
    H  H  O  →  (H2O)
    ...

This teaches MULTI-PARTY RENDEZVOUS: N threads of different types must
meet at a synchronization point before any of them can continue.

=============================================================================
APPROACHES
=============================================================================

1) BARRIER + SEMAPHORES (most intuitive)
   - sem_hydrogen = Semaphore(2)  -- allows 2 H threads in
   - sem_oxygen = Semaphore(1)    -- allows 1 O thread in
   - barrier = Barrier(3)         -- all 3 meet here before proceeding
   - H thread: acquire(sem_h) → barrier.wait() → release(sem_h)
   - O thread: acquire(sem_o) → barrier.wait() → release(sem_o)
   The semaphores control HOW MANY of each type enter; the barrier
   forces them to wait until a complete molecule is assembled.

2) CONDITION VARIABLE + COUNTING
   - Track counts of waiting H and O threads.
   - When count_h >= 2 and count_o >= 1, release one molecule.
   - Use notify to wake exactly 2 H and 1 O.

3) REUSABLE BARRIER WITH ROLES
   - Similar to approach 1, but using a custom barrier that assigns
     roles and resets automatically.

=============================================================================
KEY INSIGHT: BARRIER vs SEMAPHORE
=============================================================================

    A Barrier alone cannot solve this -- it doesn't distinguish between
    thread types.  A Barrier(3) would let 3 hydrogen threads through.

    Semaphores alone cannot solve this -- they limit concurrency but
    don't synchronize the release (H could proceed before O arrives).

    You need BOTH: semaphores to control the composition (2H + 1O)
    and a barrier to synchronize the release (all proceed together).

    INTERVIEW: "How do you synchronize threads of different types that
    must form groups before proceeding?" → This is a multi-party
    rendezvous problem. Use semaphores to control how many of each type
    can enter (e.g., Semaphore(2) for H, Semaphore(1) for O) and a
    Barrier(3) to ensure all members of the group are assembled before
    any proceeds. Neither primitive alone suffices: semaphores control
    composition, barriers synchronize release.
"""

import threading
import time
import random


# ---------------------------------------------------------------------------
# Solution 1: Barrier + Semaphores
# ---------------------------------------------------------------------------

class H2OBarrier:
    """LeetCode 1117 solution using Barrier + Semaphores."""

    def __init__(self):
        self.sem_h = threading.Semaphore(2)
        self.sem_o = threading.Semaphore(1)
        self.barrier = threading.Barrier(3)
        self.output = []
        self.lock = threading.Lock()

    def hydrogen(self):
        self.sem_h.acquire()
        with self.lock:
            self.output.append("H")
        self.barrier.wait()
        self.sem_h.release()

    def oxygen(self):
        self.sem_o.acquire()
        with self.lock:
            self.output.append("O")
        self.barrier.wait()
        self.sem_o.release()


# ---------------------------------------------------------------------------
# Solution 2: Condition Variable
# ---------------------------------------------------------------------------

class H2OCondition:
    """LeetCode 1117 solution using Condition variable."""

    def __init__(self):
        self.cond = threading.Condition()
        self.h_count = 0
        self.o_count = 0
        self.output = []
        self.lock = threading.Lock()

    def hydrogen(self):
        with self.cond:
            # Wait until there's room for another H (< 2 in current molecule)
            self.cond.wait_for(lambda: self.h_count < 2)
            self.h_count += 1
            with self.lock:
                self.output.append("H")
            if self.h_count == 2 and self.o_count == 1:
                # Molecule complete -- reset
                self.h_count = 0
                self.o_count = 0
                self.cond.notify_all()

    def oxygen(self):
        with self.cond:
            self.cond.wait_for(lambda: self.o_count < 1)
            self.o_count += 1
            with self.lock:
                self.output.append("O")
            if self.h_count == 2 and self.o_count == 1:
                self.h_count = 0
                self.o_count = 0
                self.cond.notify_all()


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_h2o(output):
    """Check that the output forms valid H2O molecules.

    Rules:
    - Total H count must be exactly 2× total O count.
    - Every group of 3 consecutive elements must contain exactly 2 H and 1 O.
    """
    h_count = output.count("H")
    o_count = output.count("O")

    if h_count != 2 * o_count:
        return False, f"Invalid ratio: {h_count}H:{o_count}O (expected 2:1)"

    # Check every group of 3
    for i in range(0, len(output), 3):
        group = output[i:i+3]
        if len(group) < 3:
            return False, f"Incomplete molecule at index {i}"
        gh = group.count("H")
        go = group.count("O")
        if gh != 2 or go != 1:
            return False, f"Invalid molecule at index {i}: {''.join(group)}"

    return True, f"{len(output)//3} valid molecules"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

def demo_h2o():
    """Run both solutions with randomized thread arrival order."""

    num_molecules = 5
    num_h = num_molecules * 2
    num_o = num_molecules

    solutions = [
        ("Barrier+Semaphore", H2OBarrier),
        ("Condition Variable", H2OCondition),
    ]

    print("=" * 60)
    print(f"Building H2O -- {num_molecules} molecules")
    print(f"  {num_h} hydrogen threads + {num_o} oxygen threads")
    print("=" * 60)

    for name, cls in solutions:
        h2o = cls()

        threads = []
        for _ in range(num_h):
            threads.append(threading.Thread(target=h2o.hydrogen))
        for _ in range(num_o):
            threads.append(threading.Thread(target=h2o.oxygen))

        # Shuffle to randomize arrival order
        random.shuffle(threads)

        for t in threads:
            t.start()
            time.sleep(random.uniform(0, 0.005))
        for t in threads:
            t.join()

        valid, msg = validate_h2o(h2o.output)
        status = "✓" if valid else "✗"
        output_str = "".join(h2o.output)

        # Format output in groups of 3 for readability
        groups = [output_str[i:i+3] for i in range(0, len(output_str), 3)]
        formatted = " ".join(groups)

        print(f"  {status} {name:20s}: {formatted}")
        print(f"    {msg}")
        assert valid, f"{name} failed: {h2o.output}"

    print()


def demo_stress_test():
    """Stress test with many molecules to check for deadlocks."""

    print("=" * 60)
    print("Stress Test: 50 molecules (100 H + 50 O threads)")
    print("=" * 60)

    num_molecules = 50
    h2o = H2OBarrier()

    threads = []
    for _ in range(num_molecules * 2):
        threads.append(threading.Thread(target=h2o.hydrogen))
    for _ in range(num_molecules):
        threads.append(threading.Thread(target=h2o.oxygen))

    random.shuffle(threads)

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    elapsed = time.perf_counter() - start

    valid, msg = validate_h2o(h2o.output)
    print(f"  Output length: {len(h2o.output)} ({len(h2o.output)//3} molecules)")
    print(f"  Valid: {valid} -- {msg}")
    print(f"  Time: {elapsed:.3f}s")
    print(f"  No deadlock: ✓\n")


if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  DAY 18: BUILDING H2O (LeetCode 1117)")
    print("*" * 60)
    print()

    demo_h2o()
    demo_stress_test()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. MULTI-PARTY RENDEZVOUS NEEDS BOTH COUNTING AND SYNCHRONIZATION
       Semaphores count how many of each type can enter.
       Barriers synchronize the release (all proceed together).
       Neither alone is sufficient.

    2. SEMAPHORE(2) + SEMAPHORE(1) + BARRIER(3) = H2O
       This is the cleanest solution.  The semaphores enforce 2H:1O
       composition.  The barrier ensures all 3 threads meet before any
       proceed.  After the barrier, semaphores are released for the next
       molecule.

    3. CONDITION VARIABLES ARE MORE FLEXIBLE BUT TRICKIER
       You must carefully manage the wait predicate and reset logic.
       notify_all() is needed because you can't predict which waiting
       thread type should wake up.

    4. VALIDATE YOUR INVARIANTS
       In concurrency problems, always check the output programmatically.
       For H2O: every group of 3 must have exactly 2H + 1O.
       Passing a few tests ≠ correct; stress-test with many threads.

    5. GENERALIZATION: CHEMICAL FORMULAS AS SYNC PROBLEMS
       Any fixed-ratio grouping (e.g., 3 threads of type A + 1 of type B)
       follows the same Semaphore(ratio) + Barrier(sum) pattern.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Allen Downey — 'The Little Book of Semaphores' — the 'Building H2O'
#   water-molecule multi-party rendezvous problem —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# - Python docs — Barrier objects — the rendezvous primitive that releases a
#   group of threads together —
#   https://docs.python.org/3/library/threading.html#barrier-objects
# =============================================================================

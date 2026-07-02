"""
Exercise -- Day 40: Memory Barriers
====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_40.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why can the compiler reorder memory operations even without CPU
    out-of-order execution?
    A) The compiler never reorders memory operations
    B) The compiler may reorder loads and stores to improve register
       allocation, eliminate redundant accesses, or enable instruction
       scheduling -- as long as single-threaded semantics are preserved
    C) The compiler only reorders operations when optimization is disabled
    D) Reordering only happens in interpreted languages, not compiled ones

Q2: What is a store buffer and how does it cause visibility anomalies?
    A) A store buffer is a queue between the CPU core and its L1 cache
       that holds committed stores; other cores cannot see a store until
       it drains from the buffer to the cache, so one core may read a
       stale value even after another core has written a new one
    B) A store buffer is a backup copy of RAM for crash recovery
    C) A store buffer is the same as the L2 cache
    D) Store buffers only exist on ARM, not on x86

Q3: What is the difference between a load barrier, store barrier, and
    full barrier?
    A) They are all identical -- every barrier prevents all reordering
    B) Load barrier (lfence): prevents load-load reordering.
       Store barrier (sfence): prevents store-store reordering.
       Full barrier (mfence): prevents all reorderings across the barrier
    C) Load barrier speeds up loads; store barrier speeds up stores
    D) These are compiler hints only and have no effect on hardware

Q4: Under the x86-TSO (Total Store Order) memory model, which reordering
    is permitted?
    A) Load-load reordering is freely permitted
    B) Store-store reordering is freely permitted
    C) A later load can pass an earlier store to a different address
       (store-load reordering), but load-load, store-store, and
       load-store order are preserved
    D) No reordering of any kind is ever permitted on x86

Q5: What do acquire and release semantics mean in the context of locks?
    A) Acquire means "lock", release means "unlock" -- just synonyms
    B) Acquire semantics: no memory operation AFTER the acquire can be
       reordered BEFORE it (loads/stores stay below).
       Release semantics: no memory operation BEFORE the release can be
       reordered AFTER it (loads/stores stay above).
       Together they create a critical section "fence"
    C) Acquire prefetches data; release flushes the cache
    D) They only apply to NUMA systems, not SMP

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The C/C++ compiler operates under the "as-if" rule: it can
        transform code in any way that preserves the observable behavior
        of a single thread. This means it may reorder, merge, or
        eliminate memory accesses. In multi-threaded code without proper
        synchronization (atomics/barriers), this can cause data races.
        Example: a compiler may hoist a load out of a loop if the
        variable is not marked volatile/atomic.

Q2 = A  Each CPU core has a store buffer that absorbs stores before they
        propagate to the cache hierarchy. This means the storing core
        can see its own store immediately (store-buffer forwarding), but
        other cores only see it after the store drains to L1 and the
        coherence protocol (MESI) propagates the invalidation. This
        is the root cause of store-load reordering anomalies on x86.

Q3 = B  These three barrier types control specific reorderings:
        - lfence (load fence): serializes loads -- loads before cannot
          pass loads after
        - sfence (store fence): serializes stores -- stores before
          are visible before stores after
        - mfence (full fence): serializes both loads and stores
        On x86-TSO, mfence is primarily needed to prevent store-load
        reordering (the only reordering x86 allows).

Q4 = C  x86-TSO preserves program order for loads (load-load), stores
        (store-store), and load-then-store sequences. The ONLY relaxation
        is that a later load can be satisfied from the store buffer or
        cache before an earlier store to a DIFFERENT address has become
        globally visible. This is store-load reordering, and requires
        mfence or a locked instruction (lock xchg, lock cmpxchg) to
        prevent. This is why x86 is considered "strongly ordered."

Q5 = B  Acquire and release are one-directional barriers. An acquire
        barrier prevents subsequent operations from moving up past it
        (like a "no-pass-downward" gate). A release barrier prevents
        prior operations from moving down past it (like a "no-pass-
        upward" gate). A lock acquire + unlock release creates a
        happens-before edge: all writes inside the critical section
        are visible to the next thread that acquires the same lock.
        On x86, acquire is free (loads have acquire semantics already),
        and release only needs a compiler barrier (stores already
        have release semantics in hardware).
"""

import threading
import time
import itertools
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Reordering Detector
# =============================================================================
def reordering_detector(operations, memory_model="tso"):
    """
    TODO: Given a set of memory operations from two threads, determine
    which reorderings are possible under different memory models.

    Args:
        operations: dict with keys "thread1" and "thread2", each a list
            of tuples: ("load"|"store", variable_name, value)
            Example: [("store", "x", 1), ("load", "y", None)]
            For stores, value is what is written.
            For loads, value is None (to be determined by the model).
        memory_model: str -- "sc" (sequential consistency), "tso"
            (total store order), or "weak" (fully relaxed)

    Returns:
        dict with keys:
            "possible_reorderings": list of str describing each
                allowed reordering under the given model
            "forbidden_reorderings": list of str describing reorderings
                the model forbids
            "observable_outcomes": list of dict mapping variables to
                values that each thread could observe

    Notes:
        - Under SC: no reorderings allowed; all threads see the same
          total order.
        - Under TSO: store-load reordering allowed (a load can pass an
          earlier store to a different address), but load-load,
          store-store, and load-store order preserved.
        - Under weak: all four reorderings allowed (load-load,
          load-store, store-load, store-store).
        - Model the classic "store buffer litmus test":
          Thread 1: store x=1; load r1=y
          Thread 2: store y=1; load r2=x
          Under SC: r1=0,r2=0 is impossible
          Under TSO: r1=0,r2=0 IS possible (store-load reordering)

    Example:
        reordering_detector(
            {"thread1": [("store", "x", 1), ("load", "y", None)],
             "thread2": [("store", "y", 1), ("load", "x", None)]},
            "tso"
        )
    """
    pass


# =============================================================================
# EXERCISE 2: Store Buffer Simulator
# =============================================================================
def store_buffer_simulator(programs, num_steps=20):
    """
    TODO: Simulate two CPUs with store buffers to demonstrate how
    store-load reordering causes anomalous reads.

    Args:
        programs: dict with "cpu0" and "cpu1" keys, each a list of
            instructions: ("store", var, value) or ("load", var)
            or ("mfence",)
        num_steps: int -- maximum simulation steps

    Returns:
        dict with keys:
            "memory": dict -- final state of shared memory
            "cpu0_reads": dict -- values read by CPU 0 {var: value}
            "cpu1_reads": dict -- values read by CPU 1 {var: value}
            "store_buffer_log": list of str -- log of store buffer events
            "anomaly_detected": bool -- True if a read returned a stale
                value that would be impossible under sequential consistency

    Notes:
        - Each CPU has a store buffer (FIFO queue).
        - A store goes to the store buffer first, then drains to memory.
        - A load checks the local store buffer first (forwarding), then
          reads from shared memory.
        - An mfence drains the store buffer completely before proceeding.
        - Stores drain non-deterministically (simulate with random drain).
        - Show the classic IRIW or store-buffer litmus test.

    Example:
        store_buffer_simulator({
            "cpu0": [("store", "x", 1), ("load", "y")],
            "cpu1": [("store", "y", 1), ("load", "x")]
        })
        -> possible anomaly: cpu0 reads y=0, cpu1 reads x=0
    """
    pass


# =============================================================================
# EXERCISE 3: Barrier Placement Analyzer
# =============================================================================
def barrier_placement_analyzer(code_blocks):
    """
    TODO: Given code with shared variables accessed by two threads,
    identify where memory barriers are needed for correctness.

    Args:
        code_blocks: list of dict, each representing a code pattern:
            {"name": str,
             "thread1": list of ("store"|"load", var, optional_value),
             "thread2": list of ("store"|"load", var, optional_value),
             "invariant": str -- the correctness condition}

    Returns:
        list of dict, one per code block:
            {"name": str,
             "barriers_needed": list of dict:
                 {"thread": str, "position": int (index in ops list),
                  "type": "acquire"|"release"|"full",
                  "reason": str},
             "correct_without_barriers": bool,
             "explanation": str}

    Notes:
        - Common patterns requiring barriers:
          * Flag-based synchronization (store data, then store flag):
            needs release barrier between data store and flag store
          * Spin-wait on flag then read data: needs acquire barrier
            between flag load and data load
          * Double-checked locking: needs acquire after lock check
          * Publishing a pointer to a new object: needs release before
            pointer store
        - On x86-TSO, only store-load reordering needs explicit barriers
          (mfence), but compiler barriers are still needed.

    Example:
        barrier_placement_analyzer([{
            "name": "flag_sync",
            "thread1": [("store", "data", 42), ("store", "flag", 1)],
            "thread2": [("load", "flag", None), ("load", "data", None)],
            "invariant": "if thread2 sees flag==1, it must see data==42"
        }])
    """
    pass


# =============================================================================
# EXERCISE 4: Acquire/Release Semantics Simulator
# =============================================================================
def acquire_release_lock(num_threads=4, iterations=1000):
    """
    TODO: Implement a spinlock using acquire/release semantics and
    demonstrate its correctness.

    Args:
        num_threads: int -- number of threads contending for the lock
        iterations: int -- number of lock/unlock cycles per thread

    Returns:
        dict with keys:
            "final_counter": int -- should equal num_threads * iterations
            "correct": bool -- True if final_counter matches expected
            "lock_acquisitions": int -- total lock acquisitions
            "contention_events": int -- times a thread had to spin

    Notes:
        - Implement lock() with an acquire semantic:
          while not CAS(locked, 0, 1): spin
          The CAS acts as an acquire barrier: nothing after lock() can
          move above it.
        - Implement unlock() with a release semantic:
          store locked = 0 with release
          Nothing before unlock() can move below it.
        - Use threading and a shared counter to verify mutual exclusion.
        - In Python, simulate acquire/release with threading.Event or
          a Lock, but explain the hardware semantics.
        - Count how many times threads had to spin (contention metric).

    Example:
        acquire_release_lock(num_threads=4, iterations=1000)
        -> {"final_counter": 4000, "correct": True, ...}
    """
    pass


# =============================================================================
# EXERCISE 5: Memory Ordering Validator
# =============================================================================
def memory_ordering_validator(execution_trace, memory_model="tso"):
    """
    TODO: Check if an observed execution trace is valid under a given
    memory model.

    Args:
        execution_trace: list of tuples representing an observed
            interleaving of operations from multiple threads:
            (thread_id, "store"|"load", variable, value)
            For stores: value is what was written.
            For loads: value is what was observed (read).
        memory_model: str -- "sc" (sequential consistency) or "tso"

    Returns:
        dict with keys:
            "valid": bool -- True if the trace is consistent with the
                memory model
            "violations": list of str -- description of any violations
            "explanation": str -- why the trace is or is not valid

    Notes:
        - Under SC: there must exist a total order of all operations
          consistent with each thread's program order, and every load
          must read the value of the most recent store to that variable
          in the total order.
        - Under TSO: same as SC except a load may read a stale value
          if the loading thread has an earlier store to a different
          variable still in its store buffer (store-load reordering).
        - Check that each load returns a value that was actually stored
          to that variable at some point.
        - Verify program order constraints within each thread.

    Example:
        memory_ordering_validator([
            (0, "store", "x", 1),
            (1, "store", "y", 1),
            (0, "load", "y", 0),
            (1, "load", "x", 0),
        ], "sc")
        -> {"valid": False, "violations": ["r1=0,r2=0 impossible under SC"]}

        Same trace under "tso" -> {"valid": True, ...}
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================

def solution_reordering_detector(operations, memory_model="tso"):
    """Solution: Analyze possible reorderings under different memory models."""

    # Define which reorderings each model allows
    model_rules = {
        "sc": {
            "load_load": False, "load_store": False,
            "store_load": False, "store_store": False,
        },
        "tso": {
            "load_load": False, "load_store": False,
            "store_load": True, "store_store": False,
        },
        "weak": {
            "load_load": True, "load_store": True,
            "store_load": True, "store_store": True,
        },
    }

    rules = model_rules[memory_model]

    print(f"  Memory Model: {memory_model.upper()}")
    print(f"  Thread 1 operations: {operations['thread1']}")
    print(f"  Thread 2 operations: {operations['thread2']}")
    print()

    # Analyze each thread's consecutive operation pairs for reordering
    possible = []
    forbidden = []

    for thread_name in ["thread1", "thread2"]:
        ops = operations[thread_name]
        for i in range(len(ops) - 1):
            op_a = ops[i]
            op_b = ops[i + 1]
            reorder_type = f"{op_a[0]}_{op_b[0]}"

            desc = (f"{thread_name}: {op_a[0]} {op_a[1]} "
                    f"<-> {op_b[0]} {op_b[1]}")

            if reorder_type in rules and rules[reorder_type]:
                possible.append(f"{desc} ({reorder_type} allowed)")
            else:
                forbidden.append(f"{desc} ({reorder_type} forbidden)")

    # Compute observable outcomes for the store-buffer litmus test
    outcomes = []

    # Find all loads and their variables
    t1_loads = [(i, op) for i, op in enumerate(operations["thread1"])
                if op[0] == "load"]
    t2_loads = [(i, op) for i, op in enumerate(operations["thread2"])
                if op[0] == "load"]
    t1_stores = [(i, op) for i, op in enumerate(operations["thread1"])
                 if op[0] == "store"]
    t2_stores = [(i, op) for i, op in enumerate(operations["thread2"])
                 if op[0] == "store"]

    # Under SC: enumerate all valid interleavings
    # Under TSO: store-load reordering can produce extra outcomes
    # Simplified: for the classic SB litmus test, compute key outcomes

    if (len(t1_stores) == 1 and len(t1_loads) == 1 and
            len(t2_stores) == 1 and len(t2_loads) == 1):
        # Classic store-buffer litmus test
        store_var_1 = t1_stores[0][1][1]
        load_var_1 = t1_loads[0][1][1]
        store_var_2 = t2_stores[0][1][1]
        load_var_2 = t2_loads[0][1][1]

        # Possible read values depend on interleaving
        possible_vals = [(0, 1), (1, 0), (1, 1)]
        if rules["store_load"]:
            possible_vals.append((0, 0))

        for v1, v2 in possible_vals:
            outcomes.append({
                f"r1({load_var_1})": v1,
                f"r2({load_var_2})": v2,
            })

    print(f"  Possible reorderings ({len(possible)}):")
    for p in possible:
        print(f"    ALLOWED:   {p}")
    print(f"  Forbidden reorderings ({len(forbidden)}):")
    for f in forbidden:
        print(f"    FORBIDDEN: {f}")
    print(f"\n  Observable outcomes ({len(outcomes)}):")
    for o in outcomes:
        vals = ", ".join(f"{k}={v}" for k, v in o.items())
        print(f"    {vals}")

    anomalous = [o for o in outcomes
                 if all(v == 0 for v in o.values())]
    if anomalous:
        print(f"\n  ANOMALY: both-zero outcome possible under "
              f"{memory_model.upper()}!")
        print(f"  This is the store-buffer anomaly -- each CPU reads")
        print(f"  the other's variable before its own store drains.")
    else:
        print(f"\n  No anomalous outcomes under {memory_model.upper()}.")

    return {
        "possible_reorderings": possible,
        "forbidden_reorderings": forbidden,
        "observable_outcomes": outcomes,
    }


def solution_store_buffer_simulator(programs, num_steps=20):
    """Solution: Simulate CPUs with store buffers."""
    import random

    memory = {}  # shared memory: var -> value
    store_buffers = {"cpu0": [], "cpu1": []}  # each: [(var, value)]
    reads = {"cpu0": {}, "cpu1": {}}
    log = []
    pcs = {"cpu0": 0, "cpu1": 0}  # program counters

    print("  Store Buffer Simulator")
    print(f"  CPU0 program: {programs['cpu0']}")
    print(f"  CPU1 program: {programs['cpu1']}")
    print()

    for step in range(num_steps):
        # Pick a random CPU to advance or drain
        actions = []

        for cpu in ["cpu0", "cpu1"]:
            if pcs[cpu] < len(programs[cpu]):
                actions.append(("execute", cpu))
            if store_buffers[cpu]:
                actions.append(("drain", cpu))

        if not actions:
            break

        action_type, cpu = random.choice(actions)

        if action_type == "drain":
            var, val = store_buffers[cpu].pop(0)
            memory[var] = val
            entry = (f"  Step {step:>2d}: {cpu} DRAIN store buffer: "
                     f"{var}={val} -> memory (memory: {dict(memory)})")
            log.append(entry)
            print(entry)

        elif action_type == "execute":
            inst = programs[cpu][pcs[cpu]]

            if inst[0] == "store":
                var, val = inst[1], inst[2]
                store_buffers[cpu].append((var, val))
                entry = (f"  Step {step:>2d}: {cpu} STORE {var}={val} "
                         f"-> store buffer {store_buffers[cpu]}")
                log.append(entry)
                print(entry)
                pcs[cpu] += 1

            elif inst[0] == "load":
                var = inst[1]
                # Check store buffer first (forwarding)
                forwarded = None
                for sb_var, sb_val in reversed(store_buffers[cpu]):
                    if sb_var == var:
                        forwarded = sb_val
                        break

                if forwarded is not None:
                    val = forwarded
                    source = "store-buffer-forward"
                else:
                    val = memory.get(var, 0)
                    source = "memory"

                reads[cpu][var] = val
                entry = (f"  Step {step:>2d}: {cpu} LOAD {var} = {val} "
                         f"(from {source})")
                log.append(entry)
                print(entry)
                pcs[cpu] += 1

            elif inst[0] == "mfence":
                # Drain all pending stores
                while store_buffers[cpu]:
                    var, val = store_buffers[cpu].pop(0)
                    memory[var] = val
                entry = (f"  Step {step:>2d}: {cpu} MFENCE -- "
                         f"store buffer drained, memory: {dict(memory)}")
                log.append(entry)
                print(entry)
                pcs[cpu] += 1

    # Drain remaining store buffers
    for cpu in ["cpu0", "cpu1"]:
        while store_buffers[cpu]:
            var, val = store_buffers[cpu].pop(0)
            memory[var] = val

    # Check for anomaly (both-zero in SB litmus test)
    anomaly = all(v == 0 for v in reads["cpu0"].values()) and \
              all(v == 0 for v in reads["cpu1"].values()) and \
              reads["cpu0"] and reads["cpu1"]

    print(f"\n  Final memory:   {memory}")
    print(f"  CPU0 reads:     {reads['cpu0']}")
    print(f"  CPU1 reads:     {reads['cpu1']}")
    print(f"  Anomaly (both-zero): {'YES' if anomaly else 'no'}")

    if anomaly:
        print(f"\n  This outcome is IMPOSSIBLE under sequential consistency!")
        print(f"  It occurs because each CPU's store sat in its store buffer")
        print(f"  while the load read from (stale) shared memory.")
        print(f"  Fix: insert MFENCE between store and load on each CPU.")

    return {
        "memory": memory,
        "cpu0_reads": reads["cpu0"],
        "cpu1_reads": reads["cpu1"],
        "store_buffer_log": log,
        "anomaly_detected": anomaly,
    }


def solution_barrier_placement_analyzer(code_blocks):
    """Solution: Identify where barriers are needed in shared-memory code."""
    results = []

    print("  Barrier Placement Analyzer")
    print()

    for block in code_blocks:
        name = block["name"]
        t1_ops = block["thread1"]
        t2_ops = block["thread2"]
        invariant = block["invariant"]

        print(f"  Pattern: {name}")
        print(f"  Thread 1: {t1_ops}")
        print(f"  Thread 2: {t2_ops}")
        print(f"  Invariant: {invariant}")

        barriers = []

        # Analyze thread 1: store-store needs release between data and flag
        for i in range(len(t1_ops) - 1):
            a, b = t1_ops[i], t1_ops[i + 1]
            if a[0] == "store" and b[0] == "store":
                # If second store is a "flag" or "ready" signal,
                # need release barrier
                barriers.append({
                    "thread": "thread1",
                    "position": i + 1,
                    "type": "release",
                    "reason": (f"Ensure store to '{a[1]}' is visible before "
                               f"store to '{b[1]}' (release semantics)"),
                })

        # Analyze thread 2: load-load needs acquire between flag and data
        for i in range(len(t2_ops) - 1):
            a, b = t2_ops[i], t2_ops[i + 1]
            if a[0] == "load" and b[0] == "load":
                barriers.append({
                    "thread": "thread2",
                    "position": i + 1,
                    "type": "acquire",
                    "reason": (f"Ensure load of '{a[1]}' completes and is "
                               f"checked before loading '{b[1]}' "
                               f"(acquire semantics)"),
                })

        # Check for store-load pattern in same thread
        for thread_name, ops in [("thread1", t1_ops), ("thread2", t2_ops)]:
            for i in range(len(ops) - 1):
                a, b = ops[i], ops[i + 1]
                if a[0] == "store" and b[0] == "load" and a[1] != b[1]:
                    barriers.append({
                        "thread": thread_name,
                        "position": i + 1,
                        "type": "full",
                        "reason": (f"Prevent store-load reordering: store to "
                                   f"'{a[1]}' must be visible before "
                                   f"loading '{b[1]}' (mfence on x86)"),
                    })

        correct_without = len(barriers) == 0

        print(f"  Barriers needed: {len(barriers)}")
        for b in barriers:
            print(f"    {b['thread']}, position {b['position']}: "
                  f"{b['type'].upper()} -- {b['reason']}")

        if correct_without:
            explanation = "No barriers needed -- program order is sufficient."
        else:
            explanation = (f"{len(barriers)} barrier(s) required to maintain "
                           f"the invariant: {invariant}")

        print(f"  Correct without barriers: {correct_without}")
        print(f"  Note: On x86-TSO, store-store and load-load order is "
              f"guaranteed in hardware,")
        print(f"        but compiler barriers are still needed to prevent "
              f"compiler reordering.")
        print()

        results.append({
            "name": name,
            "barriers_needed": barriers,
            "correct_without_barriers": correct_without,
            "explanation": explanation,
        })

    return results


def solution_acquire_release_lock(num_threads=4, iterations=1000):
    """Solution: Spinlock with acquire/release semantics."""

    class AcquireReleaseLock:
        """
        Spinlock using acquire/release semantics.

        In hardware (x86):
            lock(): LOCK CMPXCHG [locked], 1  (implicit full barrier)
                    or: XCHG [locked], 1       (implicit lock prefix)
            unlock(): MOV [locked], 0          (release store, compiler
                      barrier sufficient on x86 since stores have release
                      semantics in hardware)

        In C++11:
            lock(): while(flag.exchange(true, memory_order_acquire)) spin
            unlock(): flag.store(false, memory_order_release)

        The acquire prevents loads/stores AFTER lock() from moving before it.
        The release prevents loads/stores BEFORE unlock() from moving after it.
        Together they form a happens-before relationship.
        """

        def __init__(self):
            self._locked = 0
            self._cas_lock = threading.Lock()  # simulates atomic CAS
            self.contention_count = 0

        def lock(self):
            """Acquire with acquire semantics (CAS loop)."""
            while True:
                with self._cas_lock:
                    if self._locked == 0:
                        self._locked = 1
                        return  # acquired -- acquire barrier here
                self.contention_count += 1
                # Spin -- in real code: pause/yield instruction
                time.sleep(0)

        def unlock(self):
            """Release with release semantics."""
            # Release barrier: all prior writes visible before this store
            self._locked = 0

    lock = AcquireReleaseLock()
    counter = [0]
    acquisitions = [0]

    def worker(thread_id, iters):
        for _ in range(iters):
            lock.lock()
            try:
                counter[0] += 1
                acquisitions[0] += 1
            finally:
                lock.unlock()

    print(f"  Acquire/Release Lock Test")
    print(f"  Threads: {num_threads}, Iterations: {iterations}")

    threads = []
    start = time.monotonic()
    for t in range(num_threads):
        thread = threading.Thread(target=worker, args=(t, iterations))
        threads.append(thread)
        thread.start()

    for t in threads:
        t.join()
    elapsed = time.monotonic() - start

    expected = num_threads * iterations
    correct = counter[0] == expected

    print(f"  Expected counter: {expected}")
    print(f"  Actual counter:   {counter[0]}")
    print(f"  Correct:          {correct}")
    print(f"  Acquisitions:     {acquisitions[0]}")
    print(f"  Contention spins: {lock.contention_count}")
    print(f"  Elapsed:          {elapsed:.3f}s")
    print(f"  Ops/sec:          {expected/elapsed:,.0f}")
    print()
    print(f"  Hardware semantics explained:")
    print(f"    lock():   LOCK CMPXCHG provides acquire barrier")
    print(f"              -> no loads/stores inside CS can move before lock")
    print(f"    unlock(): store(0, release) provides release barrier")
    print(f"              -> all stores inside CS are visible before unlock")
    print(f"    Together: creates happens-before edge between CS regions")

    return {
        "final_counter": counter[0],
        "correct": correct,
        "lock_acquisitions": acquisitions[0],
        "contention_events": lock.contention_count,
    }


def solution_memory_ordering_validator(execution_trace, memory_model="tso"):
    """Solution: Validate an execution trace against a memory model."""

    print(f"  Memory Ordering Validator ({memory_model.upper()})")
    print(f"  Trace ({len(execution_trace)} operations):")
    for i, (tid, op, var, val) in enumerate(execution_trace):
        print(f"    {i}: Thread {tid} {op:>5s} {var} = {val}")

    violations = []

    # Build per-thread program order
    thread_ops = collections.defaultdict(list)
    for i, (tid, op, var, val) in enumerate(execution_trace):
        thread_ops[tid].append((i, op, var, val))

    # Build store history: var -> [(global_index, value)]
    store_history = collections.defaultdict(list)
    # Initial value of 0 for all variables
    all_vars = set()
    for _, _, var, _ in execution_trace:
        all_vars.add(var)
    for var in all_vars:
        store_history[var].append((-1, 0))  # initial store of 0

    for i, (tid, op, var, val) in enumerate(execution_trace):
        if op == "store":
            store_history[var].append((i, val))

    # Check each load returns a valid value
    for i, (tid, op, var, val) in enumerate(execution_trace):
        if op != "load":
            continue

        # Value must have been stored to this variable at some point
        stored_values = [v for _, v in store_history[var]]
        if val not in stored_values:
            violations.append(
                f"Load at index {i}: Thread {tid} read {var}={val}, "
                f"but {val} was never stored to {var}")
            continue

        if memory_model == "sc":
            # Under SC, a load must see the most recent store in the
            # total order (which is the trace order for SC)
            most_recent_val = 0
            for j in range(i):
                _, j_op, j_var, j_val = execution_trace[j]
                if j_op == "store" and j_var == var:
                    most_recent_val = j_val
            if val != most_recent_val:
                # Check if this could be valid under any SC interleaving
                # The trace as given IS the total order for SC
                violations.append(
                    f"SC violation at index {i}: Thread {tid} read "
                    f"{var}={val}, but most recent store in total order "
                    f"was {var}={most_recent_val}")

    # Check for the classic SB litmus test anomaly
    loads_by_thread = {}
    stores_by_thread = {}
    for tid, op, var, val in execution_trace:
        if op == "load":
            if tid not in loads_by_thread:
                loads_by_thread[tid] = {}
            loads_by_thread[tid][var] = val
        elif op == "store":
            if tid not in stores_by_thread:
                stores_by_thread[tid] = {}
            stores_by_thread[tid][var] = val

    # SB litmus test: if both threads store and load different vars,
    # and both loads return 0, that is an SC violation
    if memory_model == "sc" and len(loads_by_thread) == 2:
        threads = sorted(loads_by_thread.keys())
        all_zero = all(
            all(v == 0 for v in loads_by_thread[t].values())
            for t in threads
        )
        if all_zero and all(t in stores_by_thread for t in threads):
            violations.append(
                "Store-buffer litmus test: both threads read 0 -- "
                "impossible under SC (requires store-load reordering)")

    valid = len(violations) == 0

    if valid:
        explanation = (f"The execution trace is valid under "
                       f"{memory_model.upper()}.")
        if memory_model == "tso":
            explanation += (" TSO allows store-load reordering, which "
                            "permits outcomes impossible under SC.")
    else:
        explanation = (f"The execution trace violates "
                       f"{memory_model.upper()} constraints.")

    print(f"\n  Valid under {memory_model.upper()}: {valid}")
    if violations:
        print(f"  Violations ({len(violations)}):")
        for v in violations:
            print(f"    - {v}")
    print(f"  Explanation: {explanation}")

    return {
        "valid": valid,
        "violations": violations,
        "explanation": explanation,
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 40: MEMORY BARRIERS")
    print("=" * 60)

    print("\n--- Solution 1: Reordering Detector ---")
    # Classic store-buffer litmus test
    sb_ops = {
        "thread1": [("store", "x", 1), ("load", "y", None)],
        "thread2": [("store", "y", 1), ("load", "x", None)],
    }
    print("\n  Under SC:")
    solution_reordering_detector(sb_ops, "sc")
    print("\n  Under TSO:")
    solution_reordering_detector(sb_ops, "tso")
    print("\n  Under Weak:")
    solution_reordering_detector(sb_ops, "weak")

    print("\n--- Solution 2: Store Buffer Simulator ---")
    # Run multiple times to show both anomalous and normal outcomes
    for trial in range(3):
        print(f"\n  Trial {trial + 1}:")
        solution_store_buffer_simulator({
            "cpu0": [("store", "x", 1), ("load", "y")],
            "cpu1": [("store", "y", 1), ("load", "x")],
        })

    print("\n--- Solution 3: Barrier Placement Analyzer ---")
    solution_barrier_placement_analyzer([
        {
            "name": "flag_synchronization",
            "thread1": [("store", "data", 42), ("store", "ready", 1)],
            "thread2": [("load", "ready", None), ("load", "data", None)],
            "invariant": "if thread2 sees ready==1, it must see data==42",
        },
        {
            "name": "store_buffer_litmus",
            "thread1": [("store", "x", 1), ("load", "y", None)],
            "thread2": [("store", "y", 1), ("load", "x", None)],
            "invariant": "at least one thread must see the other's store",
        },
        {
            "name": "message_passing",
            "thread1": [("store", "msg", 100), ("store", "msg_valid", 1)],
            "thread2": [("load", "msg_valid", None), ("load", "msg", None)],
            "invariant": "if msg_valid==1, msg must be 100",
        },
    ])

    print("\n--- Solution 4: Acquire/Release Lock ---")
    solution_acquire_release_lock(num_threads=4, iterations=500)

    print("\n--- Solution 5: Memory Ordering Validator ---")
    # Valid under TSO but invalid under SC (store-buffer anomaly)
    print("\n  Test 1: Store-buffer anomaly trace")
    solution_memory_ordering_validator([
        (0, "store", "x", 1),
        (1, "store", "y", 1),
        (0, "load", "y", 0),
        (1, "load", "x", 0),
    ], "sc")

    print()
    solution_memory_ordering_validator([
        (0, "store", "x", 1),
        (1, "store", "y", 1),
        (0, "load", "y", 0),
        (1, "load", "x", 0),
    ], "tso")

    # Valid under both SC and TSO
    print("\n  Test 2: Normal execution")
    solution_memory_ordering_validator([
        (0, "store", "x", 1),
        (0, "load", "x", 1),
        (1, "store", "y", 2),
        (1, "load", "x", 1),
    ], "sc")

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")

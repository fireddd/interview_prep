"""
===============================================================================
 DAY 35: ATOMIC OPERATIONS — Foundation of Lock-Free Programming
===============================================================================

An atomic operation is one that completes in a single, indivisible step from
the perspective of ALL other threads/cores. No thread can observe the operation
"halfway done." This is the bedrock upon which every lock-free data structure,
every spinlock, and every concurrent algorithm is built.

In HFT, atomic operations are the fastest synchronization primitive. When your
order book update must complete in < 100 ns, you cannot afford mutex overhead.
Understanding atomics at the hardware level separates the top candidates.

===============================================================================
 1. WHAT MAKES AN OPERATION "ATOMIC"?
===============================================================================

Hardware provides atomicity through several mechanisms:

  (a) Bus Locking (x86 LOCK prefix)
      The CPU asserts LOCK# on the memory bus, preventing other cores from
      accessing the cache line during the operation.

      Core 0                    Memory Bus                  Core 1
      ┌──────┐                 ┌──────────┐               ┌──────┐
      │ LOCK │────LOCK#────────│          │──────WAIT─────│      │
      │ ADD  │                 │ Cache    │               │ ...  │
      │      │────UNLOCK#──────│ Line     │──────GO───────│      │
      └──────┘                 └──────────┘               └──────┘

  (b) Cache Coherence (MESI Protocol)
      Modern CPUs don't actually lock the bus. Instead, a core acquires
      exclusive ownership of the cache line (Modified/Exclusive state in MESI)
      before performing the atomic RMW (Read-Modify-Write).

      Core 0 Cache    ←── Invalidate ───    Core 1 Cache
      ┌──────────┐                          ┌──────────┐
      │ Line: M  │   (Core 0 owns it)      │ Line: I  │
      │ val: 42  │                          │ (invalid)│
      └──────────┘                          └──────────┘

  (c) Single-instruction atomicity
      On x86, a naturally aligned load or store of up to 8 bytes is atomic
      even WITHOUT the LOCK prefix. But RMW operations (increment, CAS)
      always need LOCK.

===============================================================================
 2. COMPARE-AND-SWAP (CAS)
===============================================================================

The most important atomic primitive. Pseudo-code:

    bool CAS(addr, expected, desired):
        atomically:
            if *addr == expected:
                *addr = desired
                return true
            else:
                expected = *addr   // update expected for retry
                return false

CAS is the universal primitive — you can build any lock-free algorithm with it.

    CAS Loop Pattern (used in lock-free stacks, queues, counters):

    ┌─────────────────────────┐
    │ old = load(addr)        │ ◄──────────────────────┐
    ├─────────────────────────┤                        │
    │ new = f(old)            │  compute desired value  │
    ├─────────────────────────┤                        │
    │ success = CAS(addr,     │                        │
    │           old, new)     │                        │
    ├───────┬─────────────────┤                        │
    │  yes  │       no        │────── retry ───────────┘
    ├───────┘                 │
    │ done                    │
    └─────────────────────────┘

x86 instruction: CMPXCHG (with LOCK prefix)
ARM instruction: pair of LDXR/STXR (LL/SC model)

===============================================================================
 3. FETCH-AND-ADD
===============================================================================

    int fetch_and_add(addr, value):
        atomically:
            old = *addr
            *addr = old + value
            return old

x86: LOCK XADD
Used in: ticket locks, reference counting, concurrent counters.

Fetch-and-add is faster than CAS for simple increments because it NEVER fails
(no retry loop). CAS can fail spuriously under contention, causing retries.

===============================================================================
 4. LOAD-LINKED / STORE-CONDITIONAL (LL/SC)
===============================================================================

ARM, MIPS, RISC-V use LL/SC instead of CAS:

    val = load_linked(addr)       # Load and set exclusive monitor
    ...compute new value...
    ok = store_conditional(addr, new_val)  # Store only if monitor not tripped

    ┌───────────────────────────────────────────────┐
    │ Core 0                  Core 1                │
    │                                               │
    │ LDXR x0, [addr]                               │
    │   monitor set for addr                        │
    │                         STR [addr], x1        │
    │                           monitor TRIPPED!    │
    │ STXR w2, x3, [addr]                          │
    │   w2 = 1 (FAILED)                             │
    │   retry...                                    │
    └───────────────────────────────────────────────┘

Key differences from CAS:
  - LL/SC can SPURIOUSLY FAIL (e.g., context switch, cache eviction)
  - LL/SC does NOT suffer from ABA problem (monitors address, not value)
  - LL/SC cannot be used with arbitrary computation between LL and SC
    (must be short, no memory accesses, no branches in some ISAs)

===============================================================================
 5. WORD TEARING
===============================================================================

Word tearing occurs when a write to a multi-byte value is NOT atomic, and
another thread sees a partially-updated value.

    Thread A writes 0xDEADBEEF to addr (two 16-bit stores on old hardware):

    Time ──────────────────────────────────────►

    Thread A:  [write 0xDEAD to high]  [write 0xBEEF to low]
    Thread B:           │                       │
                   reads 0xDEAD____        or 0x____BEEF
                   (torn read!)

Modern x86/ARM guarantee atomic loads/stores for naturally aligned values up
to 8 bytes (64 bits). But:
  - Unaligned access may tear (crosses cache line boundary)
  - 128-bit values (e.g., pair of pointers) are NOT atomic without CMPXCHG16B
  - Struct fields packed across word boundaries can tear

===============================================================================
 6. MEMORY ORDERING AND ATOMICS
===============================================================================

Atomicity alone is not enough — you also need ORDERING guarantees:

  - Sequential Consistency (strongest): all threads see operations in the
    same total order. CAS on x86 provides this (LOCK prefix is a full barrier).

  - Acquire/Release: sufficient for most lock-free patterns.
    acquire = no loads/stores move BEFORE this point
    release = no loads/stores move AFTER this point

  - Relaxed: only guarantees atomicity, no ordering. Useful for counters
    where you don't need to synchronize other data.

    C++ memory orders:
    memory_order_seq_cst    (default, safest, slowest)
    memory_order_acquire    (for loads)
    memory_order_release    (for stores)
    memory_order_acq_rel    (for RMW)
    memory_order_relaxed    (just atomic, no ordering)

===============================================================================
 7. THE ABA PROBLEM
===============================================================================

The ABA problem is a subtle bug with CAS-based algorithms:

    Time ──────────────────────────────────────────────────►

    Thread 1:          Thread 2:

    read A
    (preempted)        pop A
                       push B
                       push A (same addr, reused!)
    CAS(addr, A, C)
    SUCCESS! ← BUG
    (A is there, but the
     structure changed)

    ┌─────────────────────────────────────────────────┐
    │ Lock-free Stack Example:                        │
    │                                                 │
    │ Initial:  top → [A] → [B] → [C]                │
    │                                                 │
    │ Thread 1: old_top = A, next = B                 │
    │           (preempted)                           │
    │                                                 │
    │ Thread 2: pop A     → top = [B] → [C]          │
    │           pop B     → top = [C]                 │
    │           push A    → top = [A] → [C]           │
    │                                                 │
    │ Thread 1: CAS(top, A, B) → SUCCESS              │
    │           But B was freed! top → [B] → ???       │
    │           CORRUPTION!                            │
    └─────────────────────────────────────────────────┘

Solutions:
  - Tagged pointers: pack a version counter with the pointer (DCAS/CMPXCHG16B)
  - Hazard pointers: defer freeing until no thread references the node
  - Epoch-based reclamation: batch deferred frees
  - LL/SC: immune to ABA (monitors address, not value)

===============================================================================
 INTERVIEW Q&A — HFT FOCUS
===============================================================================

Q: "What is CAS and where is it used?"
A: Compare-And-Swap atomically checks if a memory location holds an expected
   value and, if so, replaces it with a new value. It returns whether the swap
   succeeded. It's the foundation of lock-free programming — used in lock-free
   stacks, queues, hash maps, and in implementing spinlocks themselves.
   In HFT, CAS loops are used for lock-free order book updates where multiple
   threads process market data feeds concurrently.

Q: "Explain the ABA problem."
A: With CAS, if a value changes A→B→A, a concurrent CAS still sees A and
   succeeds, even though the underlying data structure may have changed
   completely. This is dangerous in lock-free data structures where nodes
   are recycled. Solutions include tagged/versioned pointers (CMPXCHG16B
   on x86-64), hazard pointers, or epoch-based reclamation.

Q: "CAS vs LL/SC tradeoffs?"
A: CAS (x86): single instruction, never spuriously fails, but susceptible
   to ABA problem. LL/SC (ARM/RISC-V): immune to ABA (monitors address, not
   value), but can spuriously fail due to cache eviction or context switch,
   requiring retry loops. LL/SC also restricts what can be done between the
   load-linked and store-conditional (no memory accesses on some ISAs).

Q: "Why are atomic operations expensive?"
A: Atomic RMW operations require exclusive cache line ownership (MESI E/M
   state). This means:
   1. Cache line must be invalidated on all other cores (invalidation storm)
   2. If another core has the line Modified, must write back first
   3. The LOCK prefix acts as a memory barrier, preventing reordering
   4. Under contention, multiple cores fight for the same cache line,
      causing cache line bouncing (ping-pong between L1 caches)
   Cost: ~5-50 ns uncontended, up to ~500+ ns under heavy contention.

Q: "How do atomics relate to cache coherence?"
A: Atomics piggyback on the cache coherence protocol (MESI/MOESI). An
   atomic RMW acquires the cache line in Exclusive/Modified state, performs
   the operation, and the coherence protocol ensures all other cores see
   the update. The LOCK prefix essentially says "give me exclusive ownership
   and don't let anyone else touch this line until I'm done."

===============================================================================
"""

import threading
import time
import random
import ctypes

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates CAS/atomic operations (compare-and-swap, fetch-and-add,
# word tearing) using lock-protected compare-and-swap and split read-modify-write.
# In production C/C++, you would use __sync_bool_compare_and_swap,
# __atomic_fetch_add, or std::atomic::compare_exchange_weak instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: Simulated CAS Loop — Retry Until Success
# =============================================================================

def demo_cas_loop():
    """
    Simulates Compare-And-Swap using a lock to make the CAS itself atomic.

    In real hardware, CAS is a single instruction (LOCK CMPXCHG on x86).
    Here we simulate the semantics: atomically compare and swap, with a
    retry loop for failed attempts.

    This demonstrates:
    - CAS semantics: only succeed if value matches expected
    - Retry loop: the fundamental CAS programming pattern
    - Contention: multiple threads competing to update the same location
    """
    print("=" * 70)
    print("DEMO 1: Simulated CAS Loop")
    print("=" * 70)

    class AtomicValue:
        """Simulates an atomic variable with CAS support."""
        def __init__(self, initial):
            self._value = initial
            self._lock = threading.Lock()  # Simulates hardware atomicity
            self.cas_attempts = 0
            self.cas_failures = 0

        def load(self):
            with self._lock:
                return self._value

        def compare_and_swap(self, expected, desired):
            """
            Atomically: if value == expected, set to desired, return True.
            Otherwise, return False.
            """
            with self._lock:
                self.cas_attempts += 1
                if self._value == expected:
                    self._value = desired
                    return True
                else:
                    self.cas_failures += 1
                    return False

    shared = AtomicValue(0)
    num_threads = 8
    increments_per_thread = 1000

    def cas_increment(atom, count):
        """Increment using CAS loop — the standard lock-free pattern."""
        for _ in range(count):
            while True:
                old = atom.load()
                new = old + 1
                if atom.compare_and_swap(old, new):
                    break  # CAS succeeded, move on
                # CAS failed — another thread changed the value, retry

    threads = []
    start = time.perf_counter()
    for _ in range(num_threads):
        t = threading.Thread(target=cas_increment, args=(shared, increments_per_thread))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = num_threads * increments_per_thread
    actual = shared.load()
    print(f"  Threads: {num_threads}, Increments/thread: {increments_per_thread}")
    print(f"  Expected: {expected}, Actual: {actual}, Correct: {actual == expected}")
    print(f"  CAS attempts: {shared.cas_attempts}, Failures: {shared.cas_failures}")
    print(f"  Failure rate: {shared.cas_failures / shared.cas_attempts:.1%}")
    print(f"  Time: {elapsed:.4f}s")
    print(f"  Key insight: CAS loops guarantee correctness without locks.")
    print(f"  Failures indicate contention — thread retried because another")
    print(f"  thread modified the value between load and CAS.")
    print()


# =============================================================================
# DEMO 2: Atomic Counter vs Non-Atomic Counter Race Condition
# =============================================================================

def demo_atomic_vs_nonatomic():
    """
    Shows the difference between an atomic counter (simulated with a lock)
    and a non-atomic counter under concurrent access.

    The non-atomic counter demonstrates the classic read-modify-write race:
      Thread A: read(x) = 5
      Thread B: read(x) = 5
      Thread A: write(x, 6)
      Thread B: write(x, 6)   ← lost update!

    Due to the GIL in CPython, we simulate non-atomicity by explicitly
    splitting the read-modify-write into separate steps with a yield point.
    """
    print("=" * 70)
    print("DEMO 2: Atomic vs Non-Atomic Counter")
    print("=" * 70)

    num_threads = 10
    increments_per_thread = 5000
    expected = num_threads * increments_per_thread

    # --- Non-atomic counter ---
    class NonAtomicCounter:
        def __init__(self):
            self.value = 0

        def increment(self):
            # Deliberately split read-modify-write to show race
            temp = self.value      # READ
            # Simulate instruction interleaving
            if random.random() < 0.001:
                time.sleep(0)      # yield to scheduler
            temp += 1              # MODIFY
            self.value = temp      # WRITE

    non_atomic = NonAtomicCounter()

    def non_atomic_worker(counter, count):
        for _ in range(count):
            counter.increment()

    threads = []
    for _ in range(num_threads):
        t = threading.Thread(target=non_atomic_worker, args=(non_atomic, increments_per_thread))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    print(f"  Non-Atomic Counter:")
    print(f"    Expected: {expected}")
    print(f"    Actual:   {non_atomic.value}")
    print(f"    Lost:     {expected - non_atomic.value} updates")
    print(f"    Correct:  {non_atomic.value == expected}")

    # --- Atomic counter (simulated) ---
    class AtomicCounter:
        def __init__(self):
            self.value = 0
            self._lock = threading.Lock()  # Simulates hardware atomicity

        def increment(self):
            with self._lock:  # Atomic RMW
                self.value += 1

    atomic = AtomicCounter()

    def atomic_worker(counter, count):
        for _ in range(count):
            counter.increment()

    threads = []
    for _ in range(num_threads):
        t = threading.Thread(target=atomic_worker, args=(atomic, increments_per_thread))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    print(f"  Atomic Counter:")
    print(f"    Expected: {expected}")
    print(f"    Actual:   {atomic.value}")
    print(f"    Lost:     {expected - atomic.value} updates")
    print(f"    Correct:  {atomic.value == expected}")
    print()
    print(f"  Key insight: Non-atomic RMW (read-modify-write) loses updates")
    print(f"  because two threads can read the same value, increment it,")
    print(f"  and write back — one increment is lost. Atomic operations")
    print(f"  make the entire RMW indivisible.")
    print()


# =============================================================================
# DEMO 3: ABA Problem Demonstration
# =============================================================================

def demo_aba_problem():
    """
    Demonstrates the ABA problem with a simulated lock-free stack.

    The ABA problem occurs when:
    1. Thread 1 reads value A from shared location
    2. Thread 1 is preempted
    3. Thread 2 changes A -> B -> A (value is A again, but state changed)
    4. Thread 1's CAS(A, new_val) succeeds even though the state is different

    This is a real bug in lock-free data structures where nodes are recycled.
    We show both the problem and a solution using versioned/tagged CAS.
    """
    print("=" * 70)
    print("DEMO 3: ABA Problem")
    print("=" * 70)

    # Simulated lock-free stack with ABA vulnerability
    class LockFreeStackNode:
        def __init__(self, value, next_node=None):
            self.value = value
            self.next = next_node

    class VulnerableStack:
        """Stack vulnerable to ABA problem."""
        def __init__(self):
            self.top = None
            self._lock = threading.Lock()  # For CAS simulation only

        def cas_top(self, expected, desired):
            with self._lock:
                if self.top is expected:  # Identity comparison (pointer check)
                    self.top = desired
                    return True
                return False

        def push(self, node):
            while True:
                old_top = self.top
                node.next = old_top
                if self.cas_top(old_top, node):
                    return

        def pop(self):
            while True:
                old_top = self.top
                if old_top is None:
                    return None
                new_top = old_top.next
                if self.cas_top(old_top, new_top):
                    return old_top

    # Demonstrate ABA
    print("  Simulating ABA problem on a lock-free stack:")
    print()

    node_a = LockFreeStackNode("A")
    node_b = LockFreeStackNode("B")
    node_c = LockFreeStackNode("C")

    stack = VulnerableStack()

    # Initial state: top -> A -> B -> C
    stack.top = node_a
    node_a.next = node_b
    node_b.next = node_c

    print("  Initial stack: top -> A -> B -> C")
    print()

    # Thread 1: reads top=A, next=B, wants to do CAS(top, A, B)
    # (This would make B the new top after popping A)
    t1_old_top = stack.top       # A
    t1_next = t1_old_top.next    # B
    print("  Thread 1: reads top=A, next=B (then gets preempted)")
    print()

    # Thread 2 runs while Thread 1 is preempted
    print("  Thread 2 runs:")
    popped_a = stack.pop()       # pop A -> top is now B
    print(f"    Pop A  -> stack: top -> B -> C")
    popped_b = stack.pop()       # pop B -> top is now C
    print(f"    Pop B  -> stack: top -> C")

    # Thread 2 pushes A back (reusing the same node!)
    node_a.next = node_c
    stack.push(node_a)
    print(f"    Push A -> stack: top -> A -> C")
    print(f"    (B is now freed/recycled, but Thread 1 still has a reference)")
    print()

    # Thread 1 resumes: CAS(top, A, B) — A is indeed top, so CAS succeeds!
    print("  Thread 1 resumes:")
    print(f"    CAS(top, A, B) -> checks: is top == A? YES!")
    success = stack.cas_top(t1_old_top, t1_next)  # A is top, CAS succeeds
    print(f"    CAS succeeded: {success}")
    print(f"    New top -> B, but B.next points to... C? freed memory?")
    print(f"    B was already popped! Stack is now CORRUPTED.")
    print()

    # --- Solution: Tagged/Versioned CAS ---
    print("  SOLUTION: Tagged CAS (version counter)")
    print("  ─" * 30)

    class TaggedStack:
        """Stack immune to ABA using version tags."""
        def __init__(self):
            self.top = None
            self.version = 0
            self._lock = threading.Lock()

        def cas_top(self, expected_top, expected_version, desired_top):
            with self._lock:
                if self.top is expected_top and self.version == expected_version:
                    self.top = desired_top
                    self.version += 1  # Bump version on every modification
                    return True
                return False

    tagged = TaggedStack()
    tagged.top = node_a
    node_a.next = node_b
    node_b.next = node_c

    # Thread 1 reads top AND version
    t1_top = tagged.top           # A
    t1_ver = tagged.version       # 0
    t1_next_node = t1_top.next    # B
    print(f"  Thread 1: reads top=A, version=0")

    # Thread 2 modifies (version increments each time)
    tagged.version += 1  # pop A (version -> 1)
    tagged.top = node_b
    tagged.version += 1  # pop B (version -> 2)
    tagged.top = node_c
    tagged.version += 1  # push A (version -> 3)
    node_a.next = node_c
    tagged.top = node_a
    print(f"  Thread 2: pop A, pop B, push A -> version is now {tagged.version}")

    # Thread 1 resumes with stale version
    result = tagged.cas_top(t1_top, t1_ver, t1_next_node)
    print(f"  Thread 1: CAS(top=A, version=0, new=B) -> {result}")
    print(f"  ABA detected! Version mismatch (expected 0, actual {tagged.version})")
    print()


# =============================================================================
# DEMO 4: Fetch-and-Add Simulation — Ticket Dispenser
# =============================================================================

def demo_fetch_and_add():
    """
    Simulates fetch-and-add, the primitive behind ticket locks and
    concurrent counters.

    fetch_and_add atomically reads the old value, adds to it, and returns
    the old value. Unlike CAS, it NEVER fails — no retry loop needed.

    We implement a ticket dispenser where each thread atomically gets a
    unique, sequential ticket number. This is exactly how ticket locks work.
    """
    print("=" * 70)
    print("DEMO 4: Fetch-and-Add — Ticket Dispenser")
    print("=" * 70)

    class AtomicFetchAdd:
        """Simulates atomic fetch-and-add using a lock."""
        def __init__(self, initial=0):
            self._value = initial
            self._lock = threading.Lock()
            self.total_ops = 0

        def fetch_and_add(self, delta=1):
            """Atomically: old = value; value += delta; return old."""
            with self._lock:
                old = self._value
                self._value = old + delta
                self.total_ops += 1
                return old

        def load(self):
            with self._lock:
                return self._value

    ticket_counter = AtomicFetchAdd(0)
    num_threads = 8
    tickets_per_thread = 100
    all_tickets = [[] for _ in range(num_threads)]

    def grab_tickets(thread_id, counter, count, result_list):
        for _ in range(count):
            ticket = counter.fetch_and_add(1)
            result_list[thread_id].append(ticket)

    threads = []
    start = time.perf_counter()
    for i in range(num_threads):
        t = threading.Thread(target=grab_tickets,
                             args=(i, ticket_counter, tickets_per_thread, all_tickets))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    # Verify: all tickets should be unique and form [0, N)
    all_flat = []
    for tlist in all_tickets:
        all_flat.extend(tlist)
    all_flat_sorted = sorted(all_flat)
    total = num_threads * tickets_per_thread
    expected_tickets = list(range(total))
    is_correct = all_flat_sorted == expected_tickets

    print(f"  Threads: {num_threads}, Tickets/thread: {tickets_per_thread}")
    print(f"  Total tickets issued: {len(all_flat)}")
    print(f"  All unique: {len(set(all_flat)) == len(all_flat)}")
    print(f"  Correct sequence [0..{total-1}]: {is_correct}")
    print(f"  Final counter value: {ticket_counter.load()}")
    print(f"  Time: {elapsed:.4f}s")
    print()
    print(f"  Sample tickets per thread (first 5):")
    for i in range(min(4, num_threads)):
        tickets_sample = all_tickets[i][:5]
        print(f"    Thread {i}: {tickets_sample}")
    print()
    print(f"  Key insight: Fetch-and-add never fails — each thread gets a")
    print(f"  unique value without retries. This is why ticket locks use it")
    print(f"  instead of CAS. In HFT, this means predictable latency with")
    print(f"  no retry-induced tail latency spikes.")
    print()


# =============================================================================
# DEMO 5: Word Tearing Simulation
# =============================================================================

def demo_word_tearing():
    """
    Simulates word tearing — what happens when a multi-byte write is not
    atomic and another thread reads a partially-updated value.

    On real hardware, this happens with:
    - Unaligned accesses crossing cache line boundaries
    - 128-bit writes on CPUs without CMPXCHG16B
    - Struct fields that straddle word boundaries

    We simulate this by representing a 64-bit value as two 32-bit halves,
    written non-atomically.
    """
    print("=" * 70)
    print("DEMO 5: Word Tearing Simulation")
    print("=" * 70)

    class TornValue:
        """
        Simulates a 64-bit value stored as two 32-bit halves.
        Non-atomic write: high and low halves written separately.
        """
        def __init__(self):
            self.high = 0x0000
            self.low = 0x0000
            self.torn_reads = 0
            self.total_reads = 0
            self._stop = False

        def write_non_atomic(self, value):
            """Write 64-bit value as two 32-bit stores (non-atomic)."""
            high = (value >> 16) & 0xFFFF
            low = value & 0xFFFF
            self.high = high
            # Window for tearing: another thread reads here
            # On real hardware, this gap is nanoseconds
            self.low = low

        def read(self):
            """Read both halves — may see torn value."""
            h = self.high
            l = self.low
            return (h << 16) | l

    # Valid values: we only write values where high == low
    # e.g., 0x00010001, 0x00020002, etc.
    # If we read high != low, we detected tearing.

    shared = TornValue()
    num_writers = 4
    num_readers = 4
    duration = 0.5  # seconds

    torn_count = 0
    total_reads = 0
    torn_lock = threading.Lock()

    def writer(sv, writer_id):
        """Write values where high half == low half."""
        val = writer_id * 1000
        while not sv._stop:
            val += 1
            # Write a value where high == low
            combined = ((val & 0xFFFF) << 16) | (val & 0xFFFF)
            sv.write_non_atomic(combined)

    def reader(sv):
        """Read and check for tearing (high != low)."""
        nonlocal torn_count, total_reads
        local_torn = 0
        local_total = 0
        while not sv._stop:
            val = sv.read()
            high = (val >> 16) & 0xFFFF
            low = val & 0xFFFF
            local_total += 1
            if high != low:
                local_torn += 1
        with torn_lock:
            torn_count += local_torn
            total_reads += local_total

    threads = []
    for i in range(num_writers):
        t = threading.Thread(target=writer, args=(shared, i))
        threads.append(t)
    for _ in range(num_readers):
        t = threading.Thread(target=reader, args=(shared,))
        threads.append(t)

    for t in threads:
        t.start()

    time.sleep(duration)
    shared._stop = True

    for t in threads:
        t.join()

    print(f"  Writers: {num_writers}, Readers: {num_readers}")
    print(f"  Duration: {duration}s")
    print(f"  Total reads: {total_reads:,}")
    print(f"  Torn reads detected: {torn_count:,}")
    if total_reads > 0:
        print(f"  Tear rate: {torn_count / total_reads:.4%}")
    print()
    print(f"  Explanation:")
    print(f"  We write values where high_half == low_half (e.g., 0x00050005).")
    print(f"  If a reader sees high_half != low_half, tearing occurred —")
    print(f"  it read the high half from one write and the low half from")
    print(f"  another.")
    print()
    if torn_count > 0:
        print(f"  TEARING DETECTED! This proves non-atomic multi-part writes")
        print(f"  are unsafe for concurrent access.")
    else:
        print(f"  No tearing detected in this run. In Python with the GIL,")
        print(f"  tearing is rare. On real hardware with unaligned accesses")
        print(f"  or 128-bit values, tearing is a real problem.")
    print()
    print(f"  In HFT: word tearing on price fields (double, 64-bit) or")
    print(f"  pointer-size pairs can cause reading garbage prices or")
    print(f"  dangling pointers. Always ensure natural alignment.")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("=" * 70)
    print("KEY TAKEAWAYS — DAY 35: ATOMIC OPERATIONS")
    print("=" * 70)
    print("""
  1. ATOMIC = INDIVISIBLE: Hardware guarantees no thread sees a partial
     update. On x86, aligned loads/stores up to 8 bytes are atomic; RMW
     operations need the LOCK prefix.

  2. CAS IS UNIVERSAL: compare_and_swap(addr, expected, desired) is the
     building block for all lock-free algorithms. Always used in a retry
     loop. Contention causes retries, not deadlocks.

  3. FETCH-AND-ADD NEVER FAILS: Unlike CAS, fetch-and-add always succeeds.
     Use it for counters, ticket locks, and anywhere you just need an
     atomic increment. More predictable latency than CAS under contention.

  4. ABA IS REAL: If you use CAS on pointers to reusable memory, ABA
     will corrupt your data structure. Use versioned pointers (DCAS),
     hazard pointers, or epoch-based reclamation.

  5. LL/SC vs CAS: ARM/RISC-V use LL/SC which is immune to ABA but can
     spuriously fail. Design your retry loops accordingly.

  6. WORD TEARING: Never assume multi-word writes are atomic. Ensure
     natural alignment. Use atomic types for shared variables.

  7. MEMORY ORDERING MATTERS: Atomicity without ordering is rarely useful.
     Understand acquire/release semantics for lock-free code. When in
     doubt, use sequential consistency (but measure the cost).

  HFT RELEVANCE: Every nanosecond counts. Atomic operations are 5-50 ns
  uncontended vs 500+ ns for a mutex. Lock-free order books, SPSC queues,
  and sequence locks all depend on correct use of atomics. Getting atomics
  wrong doesn't crash — it silently corrupts data at 3 AM.
""")


if __name__ == "__main__":
    demo_cas_loop()
    demo_atomic_vs_nonatomic()
    demo_aba_problem()
    demo_fetch_and_add()
    demo_word_tearing()
    print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Jeff Preshing, "Atomic vs. Non-Atomic Operations" -- what hardware
#   actually guarantees to be indivisible, store tearing, and why an
#   aligned word-sized load/store is atomic.
#   https://preshing.com/20130618/atomic-vs-non-atomic-operations/
# - cppreference: std::memory_order -- the C/C++11 memory model
#   (relaxed/acquire/release/seq_cst) that atomics are parameterized on.
#   https://en.cppreference.com/w/cpp/atomic/memory_order
# - Maurice Herlihy, "Wait-Free Synchronization" (1991, ACM TOPLAS
#   13(1)) -- the consensus hierarchy proving CAS is universal. (no URL)
# =============================================================================

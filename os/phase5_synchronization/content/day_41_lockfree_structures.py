"""
DAY 41: LOCK-FREE KERNEL STRUCTURES

================================================================================
LOCK-FREE DATA STRUCTURES AND MEMORY RECLAMATION
================================================================================

Lock-free programming eliminates mutual exclusion — no thread can block another
indefinitely. The kernel and HFT systems both rely on these techniques for
maximum throughput on shared data.

The central insight: replace locks with atomic operations (CAS — Compare-And-Swap).
But removing locks creates a much harder problem: MEMORY RECLAMATION.

================================================================================
1. PER-CPU DATA — THE SIMPLEST "LOCK-FREE" TECHNIQUE
================================================================================

If each CPU has its OWN copy of a variable, no synchronization is needed at all.
The kernel exploits this heavily.

    CPU 0           CPU 1           CPU 2           CPU 3
  ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐
  │counter=42│    │counter=17│    │counter=88│    │counter=5 │
  └─────────┘    └─────────┘    └─────────┘    └─────────┘
       │              │              │              │
       └──────────────┴──────────────┴──────────────┘
                           │
                    sum when needed
                    42 + 17 + 88 + 5 = 152

  - Writers:  increment LOCAL counter (no atomics, no locks!)
  - Readers:  sum all per-CPU counters (rare operation, can be slow)
  - Trade-off: fast writes, slower reads

Kernel examples:
  - Network packet counters (per-CPU, summed via /proc/net/dev)
  - Slab allocator per-CPU caches
  - vm_stat counters (page faults, allocations)
  - Softirq statistics

================================================================================
2. PER-CPU COUNTERS — SUM-ON-READ
================================================================================

    DEFINE_PER_CPU(unsigned long, packet_count);

    /* Fast path — called per packet, no locking */
    this_cpu_inc(packet_count);

    /* Slow path — called by /proc/net/dev reader */
    unsigned long total = 0;
    for_each_possible_cpu(cpu)
        total += per_cpu(packet_count, cpu);

Why this works:
  - preempt_disable() ensures a thread stays on its CPU during the increment
  - No cache-line bouncing between CPUs (each counter is on its own cache line)
  - Reading is eventually consistent — acceptable for stats

================================================================================
3. LOCK-FREE STACK — TREIBER STACK
================================================================================

Michael Treiber (1986). CAS on the head pointer.

  PUSH(node):                        POP():
  ┌──────────────────────┐          ┌──────────────────────┐
  │ loop:                │          │ loop:                │
  │   old_head = head    │          │   old_head = head    │
  │   node.next = old_head│         │   if old_head == NULL│
  │   if CAS(&head,      │          │     return NULL      │
  │          old_head,    │          │   new_head =         │
  │          node)        │          │     old_head.next    │
  │     break             │          │   if CAS(&head,      │
  │                       │          │          old_head,    │
  └──────────────────────┘          │          new_head)    │
                                    │     break             │
                                    │   return old_head     │
                                    └──────────────────────┘

  Before push(C):          After push(C):
  head ──► A ──► B ──► ∅    head ──► C ──► A ──► B ──► ∅

  Before pop():            After pop() returns A:
  head ──► A ──► B ──► ∅    head ──► B ──► ∅

  ABA Problem: Thread 1 reads head=A. Thread 2 pops A, pops B, pushes A back.
  Thread 1's CAS succeeds (head is still A) but B is gone — corrupted list.
  Solution: tagged pointers (version counter with the pointer).

================================================================================
4. LOCK-FREE QUEUE — MICHAEL-SCOTT QUEUE
================================================================================

Two CAS operations: one on HEAD (dequeue), one on TAIL (enqueue).
Uses a sentinel (dummy) node so head and tail never alias the same real node.

  Sentinel ──► Node1 ──► Node2 ──► ∅
    ▲                                ▲
    │                                │
   HEAD                            TAIL

  ENQUEUE(node):
    loop:
      tail = TAIL
      next = tail.next
      if next != NULL:
        CAS(&TAIL, tail, next)    # help advance tail
        continue
      if CAS(&tail.next, NULL, node):
        CAS(&TAIL, tail, node)    # advance tail (best-effort)
        break

  DEQUEUE():
    loop:
      head = HEAD
      tail = TAIL
      next = head.next
      if head == tail:
        if next == NULL: return EMPTY
        CAS(&TAIL, tail, next)    # help advance tail
      else:
        val = next.val
        if CAS(&HEAD, head, next):
          return val

================================================================================
5. THE HARD PROBLEM: MEMORY RECLAMATION
================================================================================

With locks, once you unlock, no one is in the critical section — safe to free.
Without locks, HOW DO YOU KNOW NO THREAD IS STILL READING A NODE YOU WANT TO FREE?

  Thread 1: reads node X ──────────────► dereferences X.next
                    ▲                           ▲
                    │                           │ CRASH if freed!
  Thread 2:        frees node X ───────────────┘

Three major solutions:
  a) Hazard Pointers  — reader announces "I'm using this pointer"
  b) Epoch-Based Reclamation — coarse-grained grace periods
  c) RCU (Read-Copy-Update) — kernel's solution (covered in Day 40)

================================================================================
6. HAZARD POINTERS
================================================================================

Each thread maintains a small array of "hazard pointers" — pointers it is
currently accessing. Before freeing, the reclaimer checks ALL threads' hazard
pointer lists.

  Thread 0 HP:  [ 0xA000, NULL ]
  Thread 1 HP:  [ 0xB000, 0xA000 ]     ← Thread 1 is using 0xA000!
  Thread 2 HP:  [ NULL,   NULL ]

  Reclaimer wants to free 0xA000:
    1. Scan all hazard pointers
    2. Found 0xA000 in Thread 1's list!
    3. DO NOT FREE — defer to retry list
    4. Try again later

  ┌─────────────────────────────────────────────────────────┐
  │                   HAZARD POINTER FLOW                   │
  │                                                         │
  │  Reader:                    Reclaimer:                  │
  │  ┌──────────────────┐      ┌──────────────────────┐    │
  │  │ hp[0] = node_ptr │      │ retire(old_node)     │    │
  │  │ memory_fence()   │      │ retired_list.add(old)│    │
  │  │ if node changed: │      │ if len > threshold:  │    │
  │  │   retry          │      │   scan_all_HPs()     │    │
  │  │ ... use node ... │      │   free nodes NOT in  │    │
  │  │ hp[0] = NULL     │      │   any HP list        │    │
  │  └──────────────────┘      └──────────────────────┘    │
  └─────────────────────────────────────────────────────────┘

  Properties:
  - O(N*K) scan per reclamation (N threads, K hazard pointers each)
  - Bounded memory overhead: at most N*K + retired_threshold unfreed nodes
  - Wait-free for readers (just a store)

================================================================================
7. EPOCH-BASED RECLAMATION (EBR)
================================================================================

Simpler than hazard pointers but less precise. Uses a global epoch counter.

  Global epoch: 2

  Thread 0: active=true, epoch=2    ← in epoch 2
  Thread 1: active=true, epoch=2    ← in epoch 2
  Thread 2: active=false            ← not in critical section

  Retirement buckets:
    epoch 0: [ node_X, node_Y ]  ← safe to free (all threads past epoch 0)
    epoch 1: [ node_Z ]          ← safe to free (all threads past epoch 1)
    epoch 2: [ node_W ]          ← NOT safe yet

  ┌───────────────────────────────────────────────────────┐
  │              EPOCH-BASED RECLAMATION                  │
  │                                                       │
  │  Time ──────────────────────────────────►             │
  │                                                       │
  │  Global:  ┌──E0──┬──E1──┬──E2──┬──E3──┐             │
  │           │      │      │      │      │             │
  │  Thread1: │  E0  │  E1  │  E2  │  E3  │             │
  │           │      │      │      │      │             │
  │  Thread2: │  E0  │ E0   │  E2  │  E3  │             │
  │           │      │(slow)│      │      │             │
  │           └──────┴──────┴──────┴──────┘             │
  │                                                       │
  │  Retire node in E1 ──► free when ALL threads ≥ E2    │
  │  Thread2 in E0 during E1 ──► blocks freeing E0 nodes │
  └───────────────────────────────────────────────────────┘

  Algorithm:
    1. Thread enters critical section: announce(epoch = global_epoch)
    2. Thread exits critical section: deactivate
    3. Reclaimer: try to advance global epoch
       - Can advance only if ALL active threads have seen current epoch
    4. When epoch advances from E to E+1: free all nodes retired in epoch E-1
       (because all threads have passed through E, so none can hold E-1 refs)

================================================================================
8. LINUX KERNEL USAGE
================================================================================

  Per-CPU data:
    - /proc/stat counters
    - Network interface statistics (struct pcpu_sw_netstats)
    - Memory management: vm_stat, zone page counts
    - Slab allocator: per-CPU partial lists

  Lock-free structures:
    - llist (lock-free linked list): single-producer, collect-all consumer
    - kfifo: lock-free single-producer single-consumer ring buffer
    - RCU (Read-Copy-Update): dominant kernel lock-free pattern

  Seqlocks:
    - Used for rarely-written, frequently-read data (jiffies, xtime)
    - Writer increments sequence counter, reader retries if counter changed

================================================================================
INTERVIEW Q&A — LOCK-FREE STRUCTURES
================================================================================

Q1: "What is the memory reclamation problem in lock-free programming?"
A1: In lock-based code, once you release the lock, you know no thread is in the
    critical section — safe to free memory. In lock-free code, there's no such
    boundary. A thread might have loaded a pointer to a node and be about to
    dereference it; if another thread frees that node, you get use-after-free.
    The core challenge: determining when it's safe to reclaim memory that has
    been logically removed from a data structure but might still be accessed
    by concurrent readers.

Q2: "Explain hazard pointers"
A2: Each thread maintains a small set of "hazard pointers" — pointers it is
    currently reading. Before freeing a removed node, the reclaimer scans all
    threads' hazard pointers. If ANY thread has the node in its hazard list,
    freeing is deferred. This gives O(N*K) worst-case unfreed nodes (N threads,
    K hazard pointers). It's wait-free for readers (just a pointer store +
    memory barrier) and lock-free for reclaimers.

Q3: "How does epoch-based reclamation work?"
A3: A global epoch counter divides time into epochs. When a thread enters a
    read-side critical section, it records the current epoch. To advance the
    epoch, the reclaimer checks that ALL active threads have observed the
    current epoch. Nodes retired in epoch E can be freed once the epoch reaches
    E+2 (meaning all threads have passed through E+1, guaranteeing no thread
    still holds references from epoch E). It's simpler than hazard pointers
    but a single stalled thread can prevent ALL reclamation.

Q4: "Why are per-CPU data structures useful?"
A4: They eliminate synchronization entirely for writes. Each CPU writes to its
    private copy; no cache-line bouncing, no atomics, no locks. The only cost
    is summing across CPUs when reading the aggregate, which is rare for
    statistics counters. The kernel uses them for packet counts, page fault
    stats, and slab allocator caches. The key requirement: disable preemption
    so a thread doesn't migrate CPUs mid-operation.

Q5: "HFT angle: per-core order books, lock-free queues between threads"
A5: HFT systems assign market data processing to specific cores (CPU pinning).
    Each core maintains its own order book state — a per-CPU pattern. Inter-core
    communication uses lock-free SPSC (single-producer single-consumer) queues,
    often implemented as ring buffers. The LMAX Disruptor pattern is a
    pre-allocated ring buffer with sequence barriers (not a linked-list
    queue like Michael-Scott). Lock-free queues between the market
    data thread and strategy thread minimize latency jitter.

Q6: "What is the ABA problem?"
A6: In CAS-based algorithms, a pointer might change from A→B→A. A thread that
    read A, then does CAS(expected=A, new=C), succeeds even though the
    structure changed underneath. The classic fix: pair the pointer with a
    monotonically increasing version counter (tagged pointer). Each CAS checks
    both pointer AND version, preventing ABA.

================================================================================
"""

import threading
import time
import random
import ctypes
import os
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates lock-free stacks (Treiber), queues (Michael-Scott), and
# memory reclamation using lock-protected CAS simulation (GIL-serialized ops).
# In production C/C++, you would use std::atomic::compare_exchange_weak or
# __sync_bool_compare_and_swap instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ==============================================================================
# DEMO 1: Per-CPU Counter Simulation
# ==============================================================================

def demo_per_cpu_counters():
    """
    Simulate per-CPU counters vs a shared atomic counter.

    Per-CPU counters give each 'CPU' (thread) its own counter.
    No synchronization needed for increments — just a local variable.
    Only sum when reading the aggregate.

    Contrast: a shared counter needs a lock or atomic for every increment,
    causing cache-line bouncing and contention.
    """
    print("=" * 70)
    print("DEMO 1: Per-CPU Counter Simulation")
    print("=" * 70)

    NUM_CPUS = 4
    INCREMENTS_PER_CPU = 100_000

    # --- Per-CPU approach ---
    per_cpu_counters = [0] * NUM_CPUS  # Each "CPU" has its own slot

    def per_cpu_worker(cpu_id):
        """Each worker only touches its own counter — no contention."""
        local_count = 0
        for _ in range(INCREMENTS_PER_CPU):
            local_count += 1
        per_cpu_counters[cpu_id] = local_count

    start = time.perf_counter()
    threads = []
    for cpu in range(NUM_CPUS):
        t = threading.Thread(target=per_cpu_worker, args=(cpu,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    per_cpu_time = time.perf_counter() - start
    per_cpu_total = sum(per_cpu_counters)

    # --- Shared counter with lock ---
    shared_counter = [0]
    lock = threading.Lock()

    def shared_worker():
        """Every increment contends on the lock."""
        for _ in range(INCREMENTS_PER_CPU):
            with lock:
                shared_counter[0] += 1

    start = time.perf_counter()
    threads = []
    for _ in range(NUM_CPUS):
        t = threading.Thread(target=shared_worker)
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    shared_time = time.perf_counter() - start

    print(f"\n  Per-CPU counters: {per_cpu_counters}")
    print(f"  Per-CPU total (sum-on-read): {per_cpu_total}")
    print(f"  Per-CPU time:   {per_cpu_time:.4f}s")
    print()
    print(f"  Shared counter: {shared_counter[0]}")
    print(f"  Shared time:    {shared_time:.4f}s")
    print(f"  Speedup:        {shared_time / per_cpu_time:.1f}x")
    print()
    print("  KEY INSIGHT: Per-CPU counters eliminate contention entirely.")
    print("  The kernel uses this for packet counts, page faults, etc.")
    print("  HFT: Per-core statistics, per-core order book snapshots.")
    print()


# ==============================================================================
# DEMO 2: Lock-Free Stack (Treiber Stack) with CAS
# ==============================================================================

def demo_treiber_stack():
    """
    Implement a Treiber stack — a lock-free stack using Compare-And-Swap.

    Python doesn't have native CAS, so we simulate it with a lock that
    represents the atomicity of the hardware CAS instruction. In real
    systems (C/C++/Rust), this would use __sync_bool_compare_and_swap
    or std::atomic::compare_exchange_weak.

    The algorithm:
      Push: set node.next = head, then CAS head from old to node
      Pop:  read head, CAS head from old_head to old_head.next
    """
    print("=" * 70)
    print("DEMO 2: Lock-Free Stack (Treiber Stack)")
    print("=" * 70)

    class Node:
        __slots__ = ('value', 'next')
        def __init__(self, value):
            self.value = value
            self.next = None

    class TreiberStack:
        """Lock-free stack using CAS on head pointer."""

        def __init__(self):
            self.head = None
            self._cas_lock = threading.Lock()  # Simulates atomic CAS
            self.push_retries = 0
            self.pop_retries = 0

        def _cas(self, expected, new_val):
            """
            Simulate atomic CAS: if head == expected, set head = new_val.
            Returns True if swap succeeded.
            In hardware: single instruction, no lock needed.
            """
            with self._cas_lock:
                if self.head is expected:
                    self.head = new_val
                    return True
                return False

        def push(self, value):
            """Lock-free push using CAS retry loop."""
            node = Node(value)
            retries = 0
            while True:
                old_head = self.head
                node.next = old_head
                if self._cas(old_head, node):
                    self.push_retries += retries
                    return
                retries += 1

        def pop(self):
            """Lock-free pop using CAS retry loop."""
            retries = 0
            while True:
                old_head = self.head
                if old_head is None:
                    return None
                new_head = old_head.next
                if self._cas(old_head, new_head):
                    self.pop_retries += retries
                    return old_head.value
                retries += 1

        def to_list(self):
            """Snapshot the stack (not thread-safe, for display only)."""
            result = []
            node = self.head
            while node:
                result.append(node.value)
                node = node.next
            return result

    stack = TreiberStack()
    NUM_THREADS = 4
    OPS_PER_THREAD = 5000
    popped_values = defaultdict(list)

    def worker(tid):
        """Push values, then pop them."""
        for i in range(OPS_PER_THREAD):
            stack.push(tid * OPS_PER_THREAD + i)
        for _ in range(OPS_PER_THREAD):
            val = stack.pop()
            if val is not None:
                popped_values[tid].append(val)

    start = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    total_pushed = NUM_THREADS * OPS_PER_THREAD
    total_popped = sum(len(v) for v in popped_values.values())
    remaining = len(stack.to_list())

    print(f"\n  Threads: {NUM_THREADS}, Ops/thread: {OPS_PER_THREAD}")
    print(f"  Total pushed:  {total_pushed}")
    print(f"  Total popped:  {total_popped}")
    print(f"  Remaining:     {remaining}")
    print(f"  Accounted for: {total_popped + remaining} (should = {total_pushed})")
    print(f"  CAS retries (push): {stack.push_retries}")
    print(f"  CAS retries (pop):  {stack.pop_retries}")
    print(f"  Time: {elapsed:.4f}s")
    print()
    print("  ALGORITHM:")
    print("    Push: node.next = head; CAS(&head, old, node)")
    print("    Pop:  new = head.next;  CAS(&head, old, new)")
    print("  No locks, no blocking — contention resolved by retrying CAS.")
    print()


# ==============================================================================
# DEMO 3: Hazard Pointer Simulation
# ==============================================================================

def demo_hazard_pointers():
    """
    Simulate hazard pointers for safe memory reclamation.

    The idea:
      - Each thread has a hazard pointer array (pointers it's actively using)
      - Before accessing a node, a reader publishes it in its hazard array
      - A reclaimer scans ALL hazard arrays before freeing a retired node
      - If any thread has the node hazarded, defer freeing

    This prevents use-after-free without locks on the read path.
    """
    print("=" * 70)
    print("DEMO 3: Hazard Pointer Simulation")
    print("=" * 70)

    MAX_THREADS = 4
    HP_PER_THREAD = 2  # Each thread can protect up to 2 pointers

    class HazardPointerDomain:
        """Manages hazard pointers for a group of threads."""

        def __init__(self, max_threads, hp_per_thread):
            self.max_threads = max_threads
            self.hp_per_thread = hp_per_thread
            # hazard_pointers[tid] = list of protected node IDs
            self.hazard_pointers = {
                tid: [None] * hp_per_thread for tid in range(max_threads)
            }
            self.retired_lists = {tid: [] for tid in range(max_threads)}
            self.freed_nodes = []
            self.deferred_count = 0
            self.lock = threading.Lock()  # Protects retired_lists and freed

        def protect(self, tid, slot, node_id):
            """Reader announces: 'I am accessing this node.'"""
            self.hazard_pointers[tid][slot] = node_id

        def release(self, tid, slot):
            """Reader done with node."""
            self.hazard_pointers[tid][slot] = None

        def retire(self, tid, node_id):
            """Mark a node for eventual reclamation."""
            with self.lock:
                self.retired_lists[tid].append(node_id)

        def scan_and_reclaim(self, tid):
            """
            Attempt to free retired nodes that are NOT in any hazard pointer.
            This is the key operation — O(N*K) scan.
            """
            with self.lock:
                # Collect all hazarded pointers from all threads
                hazarded = set()
                for t in range(self.max_threads):
                    for hp in self.hazard_pointers[t]:
                        if hp is not None:
                            hazarded.add(hp)

                # Try to free nodes in our retired list
                still_retired = []
                for node_id in self.retired_lists[tid]:
                    if node_id in hazarded:
                        still_retired.append(node_id)
                        self.deferred_count += 1
                    else:
                        self.freed_nodes.append(node_id)

                self.retired_lists[tid] = still_retired

    hp_domain = HazardPointerDomain(MAX_THREADS, HP_PER_THREAD)

    print("\n  Simulating hazard pointer lifecycle:\n")

    # Step 1: Thread 0 protects node 100
    hp_domain.protect(0, 0, 100)
    print("  [Thread 0] Protects node 100 (hp[0][0] = 100)")

    # Step 2: Thread 1 protects nodes 200 and 100
    hp_domain.protect(1, 0, 200)
    hp_domain.protect(1, 1, 100)
    print("  [Thread 1] Protects node 200 (hp[1][0] = 200)")
    print("  [Thread 1] Protects node 100 (hp[1][1] = 100)")

    # Step 3: Thread 2 retires nodes 100, 200, 300
    hp_domain.retire(2, 100)
    hp_domain.retire(2, 200)
    hp_domain.retire(2, 300)
    print("  [Thread 2] Retires nodes 100, 200, 300")

    # Step 4: Scan — can we free them?
    hp_domain.scan_and_reclaim(2)
    print(f"  [Thread 2] Scan result:")
    print(f"    Freed:    {hp_domain.freed_nodes}")
    print(f"    Deferred: {hp_domain.deferred_count} node(s) still hazarded")
    print(f"    Still retired: {hp_domain.retired_lists[2]}")

    # Step 5: Thread 0 and 1 release their hazard pointers
    hp_domain.release(0, 0)
    hp_domain.release(1, 0)
    hp_domain.release(1, 1)
    print("  [All threads release hazard pointers]")

    # Step 6: Scan again — now we can free
    hp_domain.scan_and_reclaim(2)
    print(f"  [Thread 2] Scan after release:")
    print(f"    Freed:    {hp_domain.freed_nodes}")
    print(f"    Still retired: {hp_domain.retired_lists[2]}")

    print()
    print("  KEY INSIGHT: Hazard pointers let readers announce what they're using.")
    print("  Reclaimer checks ALL hazard lists before freeing.")
    print("  Wait-free reads, lock-free reclamation.")
    print("  Bounded waste: at most N*K + R unfreed nodes (N=threads, K=HPs, R=retired batch).")
    print()


# ==============================================================================
# DEMO 4: Epoch-Based Reclamation
# ==============================================================================

def demo_epoch_based_reclamation():
    """
    Implement epoch-based reclamation (EBR).

    Simpler than hazard pointers:
      - Global epoch counter
      - Each thread records the epoch when it enters a critical section
      - Nodes are retired into the current epoch's bucket
      - Nodes in epoch E can be freed once all threads have passed epoch E+1
        (i.e., current epoch >= E+2)

    Trade-off vs hazard pointers:
      - Simpler implementation
      - But one stalled thread blocks ALL reclamation (not bounded)
    """
    print("=" * 70)
    print("DEMO 4: Epoch-Based Reclamation")
    print("=" * 70)

    class EpochBasedReclaimer:
        """Epoch-based memory reclamation system."""

        def __init__(self, num_threads):
            self.global_epoch = 0
            self.num_threads = num_threads
            # Per-thread state
            self.thread_epoch = [0] * num_threads
            self.thread_active = [False] * num_threads
            # Retirement buckets: epoch -> list of retired nodes
            self.retired = defaultdict(list)
            self.freed = []
            self.lock = threading.Lock()

        def enter_critical_section(self, tid):
            """Thread announces it's in a read-side critical section."""
            self.thread_active[tid] = True
            self.thread_epoch[tid] = self.global_epoch

        def exit_critical_section(self, tid):
            """Thread leaves the critical section."""
            self.thread_active[tid] = False

        def retire_node(self, node_id):
            """Retire a node into the current epoch's bucket."""
            with self.lock:
                self.retired[self.global_epoch].append(node_id)

        def try_advance_epoch(self):
            """
            Try to advance the global epoch.
            Can advance only if all active threads have seen the current epoch.
            """
            with self.lock:
                current = self.global_epoch
                can_advance = True
                for tid in range(self.num_threads):
                    if self.thread_active[tid] and self.thread_epoch[tid] < current:
                        can_advance = False
                        break

                if can_advance:
                    self.global_epoch += 1
                    # Free nodes from 2 epochs ago (safe — all threads past that point)
                    safe_epoch = self.global_epoch - 2
                    if safe_epoch in self.retired:
                        self.freed.extend(self.retired[safe_epoch])
                        del self.retired[safe_epoch]
                    return True
                return False

        def status(self):
            """Print current state."""
            print(f"    Global epoch: {self.global_epoch}")
            for tid in range(self.num_threads):
                state = f"active(e={self.thread_epoch[tid]})" if self.thread_active[tid] else "inactive"
                print(f"    Thread {tid}: {state}")
            for epoch, nodes in sorted(self.retired.items()):
                print(f"    Retired in epoch {epoch}: {nodes}")
            print(f"    Freed so far: {self.freed}")

    ebr = EpochBasedReclaimer(num_threads=3)

    print("\n  Step-by-step epoch-based reclamation:\n")

    # Epoch 0: all threads enter, retire some nodes
    print("  --- Epoch 0 ---")
    ebr.enter_critical_section(0)
    ebr.enter_critical_section(1)
    ebr.enter_critical_section(2)
    ebr.retire_node("A")
    ebr.retire_node("B")
    print("  All threads enter. Retire nodes A, B.")
    ebr.status()

    # All threads exit, advance epoch
    print("\n  --- Advance to Epoch 1 ---")
    ebr.exit_critical_section(0)
    ebr.exit_critical_section(1)
    ebr.exit_critical_section(2)
    ebr.try_advance_epoch()
    ebr.enter_critical_section(0)
    ebr.enter_critical_section(1)
    ebr.retire_node("C")
    print("  Threads 0,1 re-enter. Retire node C.")
    ebr.status()

    # Advance again
    print("\n  --- Advance to Epoch 2 ---")
    ebr.exit_critical_section(0)
    ebr.exit_critical_section(1)
    ebr.try_advance_epoch()
    ebr.enter_critical_section(0)
    ebr.retire_node("D")
    print("  Thread 0 re-enters. Retire node D. Nodes A,B freed (epoch 0, 2 behind).")
    ebr.status()

    # Advance once more
    print("\n  --- Advance to Epoch 3 ---")
    ebr.exit_critical_section(0)
    ebr.try_advance_epoch()
    print("  Node C freed (epoch 1, 2 behind).")
    ebr.status()

    print()
    print("  RULE: Nodes retired in epoch E are freed when global epoch >= E+2.")
    print("  This guarantees no active thread could still hold a reference.")
    print("  WEAKNESS: One stalled thread prevents ALL epoch advancement.")
    print()


# ==============================================================================
# DEMO 5: Lock-Free Queue (Michael-Scott Style)
# ==============================================================================

def demo_lockfree_queue():
    """
    Implement a Michael-Scott lock-free queue.

    Uses a sentinel (dummy) node so enqueue and dequeue operate on
    different ends and rarely contend. Two CAS operations:
      - Enqueue: CAS on tail.next (append) + CAS on tail (advance)
      - Dequeue: CAS on head (advance past sentinel)

    This is THE standard lock-free MPMC queue algorithm. Note: the LMAX
    Disruptor is a fundamentally different design -- a pre-allocated ring
    buffer with sequence barriers, not a linked-list queue. Aeron uses
    similar ring-buffer patterns for high-throughput messaging.
    """
    print("=" * 70)
    print("DEMO 5: Lock-Free Queue (Michael-Scott Style)")
    print("=" * 70)

    class QNode:
        __slots__ = ('value', 'next')
        def __init__(self, value=None):
            self.value = value
            self.next = None

    class MSQueue:
        """Michael-Scott lock-free queue with CAS simulation."""

        def __init__(self):
            sentinel = QNode()  # Dummy node
            self.head = sentinel
            self.tail = sentinel
            self._lock = threading.Lock()  # Simulates atomic CAS
            self.enqueue_retries = 0
            self.dequeue_retries = 0

        def _cas_next(self, node, expected, new_val):
            """CAS on node.next."""
            with self._lock:
                if node.next is expected:
                    node.next = new_val
                    return True
                return False

        def _cas_tail(self, expected, new_val):
            """CAS on self.tail."""
            with self._lock:
                if self.tail is expected:
                    self.tail = new_val
                    return True
                return False

        def _cas_head(self, expected, new_val):
            """CAS on self.head."""
            with self._lock:
                if self.head is expected:
                    self.head = new_val
                    return True
                return False

        def enqueue(self, value):
            """Lock-free enqueue."""
            node = QNode(value)
            retries = 0
            while True:
                tail = self.tail
                next_node = tail.next
                if tail is self.tail:  # Still consistent?
                    if next_node is None:
                        # Tail is really the last node, try to link
                        if self._cas_next(tail, None, node):
                            # Try to advance tail (best effort)
                            self._cas_tail(tail, node)
                            self.enqueue_retries += retries
                            return
                    else:
                        # Tail is lagging, help advance it
                        self._cas_tail(tail, next_node)
                retries += 1

        def dequeue(self):
            """Lock-free dequeue. Returns None if empty."""
            retries = 0
            while True:
                head = self.head
                tail = self.tail
                next_node = head.next
                if head is self.head:  # Still consistent?
                    if head is tail:
                        if next_node is None:
                            return None  # Queue is empty
                        # Tail lagging, help advance
                        self._cas_tail(tail, next_node)
                    else:
                        value = next_node.value
                        if self._cas_head(head, next_node):
                            self.dequeue_retries += retries
                            return value
                retries += 1

    queue = MSQueue()
    NUM_THREADS = 4
    OPS_PER_THREAD = 5000
    all_enqueued = defaultdict(list)
    all_dequeued = defaultdict(list)

    def producer(tid):
        for i in range(OPS_PER_THREAD):
            val = tid * OPS_PER_THREAD + i
            queue.enqueue(val)
            all_enqueued[tid].append(val)

    def consumer(tid):
        count = 0
        max_attempts = OPS_PER_THREAD * 3
        attempts = 0
        while count < OPS_PER_THREAD and attempts < max_attempts:
            val = queue.dequeue()
            if val is not None:
                all_dequeued[tid].append(val)
                count += 1
            attempts += 1

    start = time.perf_counter()

    # Start producers first, then consumers
    producers = [threading.Thread(target=producer, args=(i,)) for i in range(NUM_THREADS)]
    for t in producers:
        t.start()
    for t in producers:
        t.join()

    consumers = [threading.Thread(target=consumer, args=(i,)) for i in range(NUM_THREADS)]
    for t in consumers:
        t.start()
    for t in consumers:
        t.join()

    elapsed = time.perf_counter() - start

    total_enqueued = sum(len(v) for v in all_enqueued.values())
    total_dequeued = sum(len(v) for v in all_dequeued.values())

    # Drain remaining
    remaining = 0
    while queue.dequeue() is not None:
        remaining += 1

    print(f"\n  Threads: {NUM_THREADS} producers + {NUM_THREADS} consumers")
    print(f"  Total enqueued: {total_enqueued}")
    print(f"  Total dequeued: {total_dequeued}")
    print(f"  Remaining in queue: {remaining}")
    print(f"  Accounted for: {total_dequeued + remaining} (should = {total_enqueued})")
    print(f"  CAS retries (enqueue): {queue.enqueue_retries}")
    print(f"  CAS retries (dequeue): {queue.dequeue_retries}")
    print(f"  Time: {elapsed:.4f}s")
    print()

    # Verify FIFO ordering within each producer
    all_dequeued_flat = []
    for tid in range(NUM_THREADS):
        all_dequeued_flat.extend(all_dequeued[tid])

    # Check no duplicates
    dequeued_set = set(all_dequeued_flat)
    print(f"  Unique values dequeued: {len(dequeued_set)} (expect {total_dequeued})")
    print(f"  No duplicates: {len(dequeued_set) == len(all_dequeued_flat)}")
    print()
    print("  ALGORITHM:")
    print("    Enqueue: CAS(tail.next, NULL, node); CAS(TAIL, tail, node)")
    print("    Dequeue: CAS(HEAD, head, head.next); return head.next.val")
    print("    Sentinel node avoids head==tail aliasing on real data.")
    print("  HFT: SPSC variants of this (no CAS needed) used in Disruptor pattern.")
    print()


# ==============================================================================
# KEY TAKEAWAYS
# ==============================================================================

def print_takeaways():
    """Print key takeaways for lock-free structures."""
    print("=" * 70)
    print("KEY TAKEAWAYS — LOCK-FREE KERNEL STRUCTURES")
    print("=" * 70)
    print("""
  1. PER-CPU DATA eliminates synchronization entirely. Each CPU has a
     private copy; aggregate by summing on read. Used for kernel stats
     and HFT per-core data.

  2. TREIBER STACK: CAS on head pointer. Simple, well-understood,
     subject to ABA problem (use tagged pointers to fix).

  3. MICHAEL-SCOTT QUEUE: CAS on head and tail with sentinel node.
     The standard lock-free MPMC queue algorithm.

  4. MEMORY RECLAMATION is the hard problem:
     - Hazard Pointers: precise, bounded waste, complex
     - Epoch-Based: simpler, but one slow thread blocks everything
     - RCU: kernel's answer (see Day 40)

  5. CAS RETRY LOOPS are the backbone of lock-free algorithms.
     Contention shows up as retries, not as blocking.

  6. HFT CONNECTION: Per-core data, SPSC lock-free queues, and
     memory reclamation are all critical in trading systems.
     The LMAX Disruptor uses a pre-allocated ring buffer with
     sequence barriers (distinct from linked-list queues).
""")


# ==============================================================================
# MAIN
# ==============================================================================

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <atomic>
#include <vector>
#include <algorithm>
#include <cstddef>

// Hazard pointer implementation for safe memory reclamation.
// Replaces Python's HazardPointerDomain simulation.

static constexpr int MAX_THREADS = 64;
static constexpr int HP_PER_THREAD = 2;

// Per-thread hazard pointer slots (visible to all threads).
struct alignas(64) HPRecord {
    std::atomic<void*> hp[HP_PER_THREAD] = {};
};
HPRecord hp_records[MAX_THREADS];

// Reader: announce that you are accessing a node.
void hp_protect(int tid, int slot, void* ptr) {
    hp_records[tid].hp[slot].store(ptr, std::memory_order_release);
}

// Reader: done with node.
void hp_release(int tid, int slot) {
    hp_records[tid].hp[slot].store(nullptr, std::memory_order_release);
}

// Reclaimer: check if any thread protects this pointer.
bool is_hazarded(void* ptr) {
    for (int t = 0; t < MAX_THREADS; t++) {
        for (int s = 0; s < HP_PER_THREAD; s++) {
            if (hp_records[t].hp[s].load(std::memory_order_acquire) == ptr)
                return true;  // someone is using it -- do not free
        }
    }
    return false;
}

// Reclaimer: scan and free unprotected nodes.
void scan_and_reclaim(std::vector<void*>& retired) {
    auto it = retired.begin();
    while (it != retired.end()) {
        if (!is_hazarded(*it)) {
            free(*it);             // safe to free
            it = retired.erase(it);
        } else {
            ++it;                  // defer -- still hazarded
        }
    }
}

// KEY: Readers publish what they are using (wait-free store).
// Reclaimers scan all HP records before freeing (O(N*K) scan).
// Bounded waste: at most N*K + batch_size unfreed nodes.
"""

if __name__ == "__main__":
    print()
    print("DAY 41: LOCK-FREE KERNEL STRUCTURES")
    print("Lock-free stacks, queues, per-CPU data, and memory reclamation")
    print()

    demo_per_cpu_counters()
    demo_treiber_stack()
    demo_hazard_pointers()
    demo_epoch_based_reclamation()
    demo_lockfree_queue()
    print_takeaways()
    print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Michael & Scott, "Simple, Fast, and Practical Non-Blocking and Blocking
#   Concurrent Queue Algorithms" (1996, PODC) -- the classic lock-free
#   MS-queue built from CAS.
#   https://www.cs.rochester.edu/~scott/papers/1996_PODC_queues.pdf
# - Maged Michael, "Hazard Pointers: Safe Memory Reclamation for Lock-Free
#   Objects" (2004, IEEE TPDS) -- solving the reclamation/ABA problem.
#   https://www.cs.otago.ac.nz/cosc440/readings/hazard-pointers.pdf
# - Herlihy & Shavit, "The Art of Multiprocessor Programming" (2012) -- the
#   reference text for lock-free data structures. (no URL)
# =============================================================================

"""
Exercise -- Day 75: Mock Interview Practice (HFT Focus)
=========================================================

This is a TIMED MOCK INTERVIEW exercise simulating the style of questions
asked at top HFT firms (HRT, Jane Street, Jump Trading, Citadel, Two Sigma).

Instructions:
    1. Answer the 5 quiz questions first (warm-up, ~5 minutes total).
    2. For each timed exercise, start the timer and attempt a solution
       BEFORE looking at the answers. The time limits are realistic --
       interviewers at these firms expect concise, correct answers fast.
    3. Run this file:  python exercise_day_75.py
       It will present each exercise with a countdown and record your time.
    4. Solutions are at the bottom -- try before peeking!

HFT Relevance:
    - These firms test OS fundamentals because their systems run at the
      kernel/hardware boundary: DPDK, kernel bypass, CPU pinning, NUMA,
      lock-free structures, and cache-aware algorithms.
    - Expect whiteboard questions on process lifecycle, virtual memory,
      lock-free data structures, and low-latency system design.
    - Speed AND correctness matter: a 90% correct answer in 2 minutes
      beats a 100% correct answer in 10 minutes.

=============================================================================
QUIZ (5 Multiple Choice Questions) -- HFT Interview Warm-Up
=============================================================================

Q1: In a NUMA system, what is the primary performance penalty when a thread
    on socket 0 accesses memory allocated on socket 1?
    A) The memory access triggers a page fault
    B) The access must traverse the inter-socket interconnect (QPI/UPI),
       adding 40-100ns of latency
    C) The OS must migrate the thread to socket 1
    D) The data must be copied into a shared L3 cache first

Q2: A lock-free SPSC (Single-Producer Single-Consumer) queue avoids
    mutual exclusion by relying on:
    A) Compare-and-swap (CAS) loops with exponential backoff
    B) Monotonically advancing head/tail indices with acquire/release
       memory ordering and no shared writes to the same cache line
    C) Disabling interrupts during enqueue/dequeue
    D) Using a mutex that never actually contends

Q3: When you call write(fd, buf, len) on a TCP socket, the data:
    A) Is immediately transmitted on the wire
    B) Is copied into the kernel socket send buffer; the kernel sends it
       when the TCP window and Nagle algorithm permit
    C) Is memory-mapped directly from user space to the NIC
    D) Blocks until the remote side ACKs the data

Q4: Which of the following causes the WORST tail latency in a trading system?
    A) A TLB miss on a 4KB page
    B) A transparent huge page (THP) compaction event by the kernel
    C) An L1 cache miss hitting L2
    D) A branch misprediction on a hot path

Q5: The kernel's CFS (Completely Fair Scheduler) can harm HFT latency
    because:
    A) It does not support real-time priorities
    B) Its O(log n) red-black tree operations are too slow
    C) It may preempt a latency-critical thread to maintain fairness,
       and timer-tick granularity (1-4ms) delays rescheduling
    D) It cannot pin threads to specific CPU cores

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  NUMA remote access crosses the QPI/UPI interconnect. The memory
        controller on the remote socket services the request. Typical
        penalty: 40-100ns extra vs local access (~60-80ns). This is why
        HFT systems use numactl --membind and CPU pinning.

Q2 = B  SPSC queues need no CAS because there is exactly one writer to
        the head and one writer to the tail. Acquire/release semantics
        ensure visibility. The key optimization is padding head and tail
        to separate cache lines to avoid false sharing.

Q3 = B  write() copies data into the kernel send buffer (sk_buff). The
        kernel TCP stack decides when to transmit based on congestion
        window, Nagle (TCP_NODELAY disables this), and the NIC. HFT
        systems often bypass this entirely with DPDK/ef_vi.

Q4 = B  THP compaction can stall a process for milliseconds while the
        kernel defragments physical memory. This is why every HFT firm
        disables THP: echo never > /sys/kernel/mm/transparent_hugepage/enabled.
        TLB misses (~10ns), L1->L2 misses (~4ns), and branch mispredicts
        (~15 cycles) are all sub-microsecond.

Q5 = C  CFS is designed for throughput fairness, not latency. It can
        preempt your hot thread to give CPU time to a "starved" thread.
        HFT firms use SCHED_FIFO or isolcpus to avoid this. The tick
        granularity also means a preempted thread may wait 1-4ms.

=============================================================================
TIMED EXERCISES -- Mock Interview Format
=============================================================================
"""

import sys
import time
import threading
import textwrap

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise definitions
# ---------------------------------------------------------------------------

EXERCISES = [
    {
        "id": 1,
        "time_limit": 120,
        "title": "Process Creation: What happens when you type 'ls' and press Enter?",
        "prompt": textwrap.dedent("""\
            You have 2 MINUTES. Walk through every step from keystroke to
            output appearing on screen. Cover:
              - Shell parsing and PATH lookup
              - fork() / clone() and the new process address space
              - execve() and ELF loading
              - System calls made by 'ls' (getdents, stat, write)
              - Process termination and wait()

            Type your answer below (press Enter twice to finish):
        """),
    },
    {
        "id": 2,
        "time_limit": 180,
        "title": "Implement a Lock-Free SPSC Queue",
        "prompt": textwrap.dedent("""\
            You have 3 MINUTES. Implement a bounded single-producer
            single-consumer (SPSC) queue in Python that demonstrates the
            lock-free algorithm. Requirements:
              - Fixed-size ring buffer
              - Separate head (consumer) and tail (producer) indices
              - No locks or CAS -- SPSC allows simple load/store ordering
              - enqueue() returns False if full, dequeue() returns None if empty

            Write your implementation below (press Enter twice to finish):
        """),
    },
    {
        "id": 3,
        "time_limit": 120,
        "title": "Debug This Race Condition",
        "prompt": textwrap.dedent("""\
            You have 2 MINUTES. The following code has a race condition.
            Identify the bug, explain what can go wrong, and fix it.

            ```python
            import threading

            class Counter:
                def __init__(self):
                    self.value = 0

                def increment(self):
                    current = self.value   # READ
                    self.value = current + 1  # WRITE

            counter = Counter()
            threads = []
            for _ in range(10):
                t = threading.Thread(target=lambda: [counter.increment()
                                                      for _ in range(100000)])
                threads.append(t)
                t.start()
            for t in threads:
                t.join()
            print(counter.value)  # Expected: 1000000, Actual: < 1000000
            ```

            Type your answer below (press Enter twice to finish):
        """),
    },
    {
        "id": 4,
        "time_limit": 300,
        "title": "Design a Market Data Distribution System",
        "prompt": textwrap.dedent("""\
            You have 5 MINUTES. Design a system that receives market data
            from an exchange feed and distributes it to multiple strategy
            processes on the same machine. Address:
              - Feed handler: how to receive and parse (UDP multicast, kernel bypass)
              - IPC mechanism: shared memory vs sockets vs message queues
              - Data structure: lock-free ring buffer in shared memory
              - Latency budget: wire-to-strategy target < 5 microseconds
              - Fault tolerance: what happens if a consumer falls behind?
              - Memory layout: cache-line alignment, NUMA considerations

            Type your answer below (press Enter twice to finish):
        """),
    },
    {
        "id": 5,
        "time_limit": 180,
        "title": "Optimize This Function for Cache Performance",
        "prompt": textwrap.dedent("""\
            You have 3 MINUTES. The function below processes a 2D array but
            has terrible cache performance. Explain WHY it is slow and
            rewrite it for optimal cache behavior.

            ```python
            # BAD: ~10x slower than it should be
            def process_matrix(matrix, N):
                total = 0
                for col in range(N):
                    for row in range(N):
                        total += matrix[row][col]  # column-major traversal
                return total
            ```

            Explain the cache problem and write the optimized version.
            Type your answer below (press Enter twice to finish):
        """),
    },
]

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ---------------------------------------------------------------------------
# Solutions
# ---------------------------------------------------------------------------

SOLUTIONS = {
    1: textwrap.dedent("""\
    SOLUTION -- Exercise 1: What happens when you type 'ls'
    ========================================================

    1. KEYSTROKE TO SHELL:
       - Terminal driver receives keystrokes, buffers in line discipline
       - On Enter, the line is delivered to the shell process via read()

    2. SHELL PARSING:
       - Shell tokenizes input, expands globs/variables/aliases
       - Searches PATH directories for 'ls' executable (stat() on each)
       - Finds /usr/bin/ls (or /bin/ls)

    3. PROCESS CREATION -- fork():
       - Shell calls fork() -> kernel creates child process
       - Child gets copy-on-write clone of parent's address space
       - New task_struct, new PID, shared file descriptors
       - Child returns from fork() with pid=0

    4. PROGRAM LOADING -- execve():
       - Child calls execve("/usr/bin/ls", ["ls"], envp)
       - Kernel replaces address space: parses ELF header, maps .text/.data
       - Sets up stack with argc/argv/envp, sets instruction pointer to
         ELF entry point (_start -> __libc_start_main -> main)

    5. EXECUTION OF ls:
       - ls calls opendir()/getdents64() to read directory entries
       - Calls stat()/lstat() on each entry for metadata
       - Formats output, calls write(1, ...) to stdout (fd 1)

    6. TERMINATION:
       - ls calls exit() -> kernel reclaims resources
       - Sends SIGCHLD to parent shell
       - Shell's wait()/waitpid() reaps zombie, collects exit status
       - Shell prints next prompt
    """),

    2: textwrap.dedent("""\
    SOLUTION -- Exercise 2: Lock-Free SPSC Queue
    ==============================================

    class SPSCQueue:
        def __init__(self, capacity):
            # Power-of-2 capacity for fast modulo via bitmask
            self._capacity = capacity
            self._mask = capacity - 1
            self._buffer = [None] * capacity
            # Padded to separate cache lines in a real implementation
            self._head = 0  # consumer reads from here
            self._tail = 0  # producer writes here

        def enqueue(self, item):
            tail = self._tail
            next_tail = (tail + 1) & self._mask
            if next_tail == self._head:  # full -- consumer's head
                return False
            self._buffer[tail] = item
            # In C: atomic_store_explicit(&tail, next_tail, release)
            # Python's GIL provides sufficient ordering here
            self._tail = next_tail
            return True

        def dequeue(self):
            head = self._head
            if head == self._tail:  # empty -- producer's tail
                return None
            item = self._buffer[head]
            # In C: atomic_store_explicit(&head, next_head, release)
            self._head = (head + 1) & self._mask
            return item

    KEY INSIGHTS FOR INTERVIEW:
    - No locks needed: only one thread writes head, only one writes tail
    - One slot is always wasted (full = next_tail == head) to distinguish
      full from empty without a separate counter
    - In C/C++: use alignas(64) to put head/tail on separate cache lines
    - acquire/release ordering is sufficient (no seq_cst needed)
    - Power-of-2 size lets you use bitwise AND instead of modulo
    """),

    3: textwrap.dedent("""\
    SOLUTION -- Exercise 3: Debug the Race Condition
    ==================================================

    BUG: The increment() method performs a non-atomic read-modify-write.

    The TOCTOU (time-of-check-time-of-use) race:
      Thread A: current = self.value  (reads 42)
      Thread B: current = self.value  (reads 42)
      Thread A: self.value = 43       (writes 43)
      Thread B: self.value = 43       (writes 43 -- LOST UPDATE!)

    Both threads read the same value before either writes, so one
    increment is lost. With 10 threads x 100000 iterations, the final
    count will be significantly less than 1,000,000.

    NOTE: Even with Python's GIL, this is buggy! The GIL can release
    between the READ and WRITE lines (bytecode boundary).

    FIX -- Option 1: Use a lock
        def increment(self):
            with self._lock:
                self.value += 1

    FIX -- Option 2: Use an atomic counter (no lock needed)
        import threading
        # threading doesn't have atomic int, but for real HFT:
        # Use C++ std::atomic<int> or __sync_fetch_and_add

    FIX -- Option 3 (best for HFT): Per-thread counters, merge at end
        # Each thread increments its own counter (no sharing)
        # Final value = sum of all per-thread counters
        # Zero contention, perfect cache behavior
    """),

    4: textwrap.dedent("""\
    SOLUTION -- Exercise 4: Market Data Distribution System
    =========================================================

    ARCHITECTURE:

    [Exchange] --UDP multicast--> [Feed Handler] --shared memory--> [Strategy 1]
                                                                --> [Strategy 2]
                                                                --> [Strategy N]

    1. FEED HANDLER (wire to parsed struct):
       - Receive: kernel bypass NIC (Solarflare ef_vi / Mellanox VMA)
       - Alternative: raw UDP socket with SO_TIMESTAMPNS
       - Parse exchange protocol (e.g., ITCH 5.0) into normalized struct
       - Budget: < 1 microsecond for receive + parse

    2. IPC -- SHARED MEMORY RING BUFFER:
       - mmap() a file or use shm_open() for POSIX shared memory
       - Lock-free SPSC ring buffer per consumer (no fan-out lock)
       - Each message slot: 64-byte aligned (one cache line)
       - Sequence number in each slot for gap detection
       - Layout: [seq_no | timestamp | symbol | bid | ask | sizes]

    3. CONSUMER READS:
       - Each consumer polls its own ring buffer (busy-spin on seq_no)
       - When seq_no advances, read the slot (acquire fence)
       - If consumer falls behind: ring wraps, consumer detects gap
         via sequence number discontinuity -> request replay or skip

    4. CACHE / NUMA STRATEGY:
       - Feed handler and strategies on SAME NUMA node
       - Ring buffer memory allocated on that node (numactl --membind)
       - Data fits in L3 cache shared by all cores on the node
       - Cache-line pad all control variables (head/tail/seq_no)

    5. FAULT TOLERANCE:
       - Slow consumer: ring buffer overwrites old data (lossy)
       - Consumer detects gaps via sequence numbers
       - Heartbeat messages for liveness detection
       - Feed handler writes to /dev/shm -- survives consumer restart
    """),

    5: textwrap.dedent("""\
    SOLUTION -- Exercise 5: Cache-Optimal Matrix Traversal
    ========================================================

    PROBLEM: Column-major traversal in a row-major language.

    Python lists-of-lists store each row contiguously. When you iterate
    column-first (matrix[row][col] with col in outer loop), each access
    to the next row jumps to a different memory location:

        matrix[0][0] -> matrix[1][0] -> matrix[2][0] -> ...
        ^-- each jump skips an entire row (N * 8 bytes for floats)

    For N=4096 with 8-byte floats, each row is 32KB. Successive accesses
    are 32KB apart -- far exceeding the 64-byte cache line. Result:
    nearly every access is a cache MISS.

    Row-major traversal accesses sequential memory:
        matrix[0][0] -> matrix[0][1] -> matrix[0][2] -> ...
        ^-- 8 bytes apart, all in the same cache line

    OPTIMIZED VERSION:
    ```python
    def process_matrix_fast(matrix, N):
        total = 0
        for row in range(N):          # row in outer loop
            for col in range(N):       # col in inner loop
                total += matrix[row][col]  # sequential memory access
        return total
    ```

    FURTHER OPTIMIZATIONS (C/C++ interview bonus):
    - Loop tiling / blocking: process BxB sub-blocks that fit in L1
    - Prefetch hints: __builtin_prefetch(&matrix[row][col + 16])
    - SIMD: _mm256_load_ps for 8 floats at once
    - For column sums specifically: transpose first, then row-sum

    PERFORMANCE DIFFERENCE:
    - N=4096: column-major ~10x slower than row-major
    - Root cause: L1 cache is 32-64KB, each row is 32KB
    - Column traversal thrashes the cache on every single access
    """),
}


# ---------------------------------------------------------------------------
# Interactive runner
# ---------------------------------------------------------------------------

def read_multiline_input():
    """Read lines until two consecutive empty lines or EOF."""
    lines = []
    empty_count = 0
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == "":
            empty_count += 1
            if empty_count >= 2:
                break
        else:
            empty_count = 0
        lines.append(line)
    return "\n".join(lines)


def run_quiz():
    """Run the quiz section interactively."""
    answers = {"Q1": "B", "Q2": "B", "Q3": "B", "Q4": "B", "Q5": "C"}
    score = 0
    print("\n" + "=" * 60)
    print("  QUIZ SECTION -- 5 Questions (aim for < 1 minute each)")
    print("=" * 60)
    for i, (key, correct) in enumerate(answers.items(), 1):
        try:
            ans = input(f"\n{key}: Your answer (A/B/C/D): ").strip().upper()
        except EOFError:
            ans = ""
        if ans == correct:
            print(f"  CORRECT!")
            score += 1
        else:
            print(f"  INCORRECT -- answer is {correct}")
    print(f"\nQuiz score: {score}/5")
    return score


def run_timed_exercise(exercise):
    """Run a single timed exercise, tracking elapsed time."""
    print("\n" + "=" * 60)
    print(f"  EXERCISE {exercise['id']}: {exercise['title']}")
    print(f"  TIME LIMIT: {exercise['time_limit']} seconds")
    print("=" * 60)
    print()
    print(exercise["prompt"])

    start = time.time()
    response = read_multiline_input()
    elapsed = time.time() - start

    limit = exercise["time_limit"]
    if elapsed <= limit:
        verdict = f"WITHIN TIME ({elapsed:.1f}s / {limit}s)"
    else:
        over = elapsed - limit
        verdict = f"OVER TIME by {over:.1f}s ({elapsed:.1f}s / {limit}s)"

    print(f"\n  >> {verdict}")
    print(f"  >> Characters written: {len(response)}")
    return elapsed, response


def print_solution(exercise_id):
    """Print the solution for an exercise."""
    sol = SOLUTIONS.get(exercise_id, "No solution available.")
    print("\n" + "-" * 60)
    print(sol)
    print("-" * 60)


def main():
    print(textwrap.dedent("""\

    ╔══════════════════════════════════════════════════════════════╗
    ║     HFT MOCK INTERVIEW -- OS & Systems (Day 75)            ║
    ║     Target firms: HRT, Jane Street, Jump Trading           ║
    ╠══════════════════════════════════════════════════════════════╣
    ║  This session simulates a 30-minute technical screen.       ║
    ║  Each exercise has a strict time limit. Your elapsed time   ║
    ║  is tracked automatically.                                  ║
    ║                                                             ║
    ║  Grading (self-assess after seeing solutions):              ║
    ║    Strong Hire : correct + within time + key insights       ║
    ║    Hire        : mostly correct + within time               ║
    ║    Lean No Hire: partial answer or significantly over time  ║
    ║    No Hire     : unable to start or fundamentally wrong     ║
    ╚══════════════════════════════════════════════════════════════╝
    """))

    mode = "full"
    if len(sys.argv) > 1:
        if sys.argv[1] == "--quiz":
            mode = "quiz"
        elif sys.argv[1] == "--solutions":
            mode = "solutions"
        elif sys.argv[1] == "--exercise":
            mode = "single"

    if mode == "solutions":
        for eid in sorted(SOLUTIONS):
            print_solution(eid)
        return

    # --- Quiz ---
    quiz_score = run_quiz()

    if mode == "quiz":
        return

    # --- Timed exercises ---
    results = []
    exercises_to_run = EXERCISES

    if mode == "single" and len(sys.argv) > 2:
        try:
            target = int(sys.argv[2])
            exercises_to_run = [e for e in EXERCISES if e["id"] == target]
        except ValueError:
            pass

    for ex in exercises_to_run:
        elapsed, response = run_timed_exercise(ex)
        results.append((ex["id"], ex["title"], elapsed, ex["time_limit"]))

        try:
            show = input("\n  Show solution? (y/n): ").strip().lower()
        except EOFError:
            show = "y"
        if show == "y":
            print_solution(ex["id"])

    # --- Summary report ---
    print("\n" + "=" * 60)
    print("  SESSION SUMMARY")
    print("=" * 60)
    print(f"\n  Quiz score: {quiz_score}/5")
    print()
    total_elapsed = 0
    total_budget = 0
    for eid, title, elapsed, limit in results:
        status = "OK" if elapsed <= limit else "OVER"
        print(f"  Ex {eid}: {elapsed:6.1f}s / {limit:3d}s  [{status:4s}]  {title}")
        total_elapsed += elapsed
        total_budget += limit

    print(f"\n  Total time:  {total_elapsed:.1f}s / {total_budget}s budget")
    if total_elapsed <= total_budget:
        print("  Verdict: WITHIN OVERALL TIME BUDGET")
    else:
        print(f"  Verdict: OVER BUDGET by {total_elapsed - total_budget:.1f}s")

    print("\n  Self-assessment rubric:")
    print("    5/5 quiz + all exercises within time = Strong Hire")
    print("    4/5 quiz + most exercises within time = Hire")
    print("    3/5 quiz + some exercises over time = Lean No Hire")
    print("    < 3/5 quiz or unable to attempt exercises = No Hire")
    print()


if __name__ == "__main__":
    main()

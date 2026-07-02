"""
Day 74: Concurrency Interview Preparation
==========================================

Topics Covered:
    1. Rapid-Fire Conceptual Questions (15 Q&A)
    2. Spot-the-Bug Code Reviews (5 snippets)
    3. Timed Design Exercises (5 prompts, 20 min each)
    4. Behavioral / Depth Probes (5 scenarios)

HOW TO USE THIS FILE:
    This is a structured interview prep day. Work through it in stages:
    - Section 1: Read each question, try to answer aloud in 30-60 seconds,
      then check the model answer. Time yourself.
    - Section 2: Read each buggy snippet, find the bug, write your fix.
      Then check the answer comment block.
    - Section 3: Set a 20-minute timer per prompt. Design your solution on
      paper or in a scratch file. Then read the model approach.
    - Section 4: Practice talking through these scenarios out loud, as if
      you were in a real interview.

    INTERVIEW: "Walk me through threads vs multiprocessing vs asyncio." -->
    Threading for I/O-bound work with moderate concurrency (10-100 tasks),
    multiprocessing for CPU-bound work needing true parallelism (bypasses
    the GIL), asyncio for high-concurrency I/O (1000+ connections) where
    thread overhead matters.  In HFT: asyncio for market data feeds and
    order gateway I/O, multiprocessing for parallel risk calculations,
    threading rarely (GIL limits throughput for CPU work).

    INTERVIEW: "What is the most common concurrency bug you have seen?" -->
    The read-modify-write race.  Thread A reads a counter, yields, thread
    B reads the same value, both increment and store -- one update is
    lost.  The fix is a Lock around the compound operation, or an atomic
    primitive.  In async code, the equivalent is read-await-write on
    shared state without an asyncio.Lock.  Spot-the-bug exercises below
    drill exactly these patterns.

    INTERVIEW: "Design a thread-safe bounded queue with backpressure." -->
    Use a Lock + two Conditions (not_full, not_empty).  put() acquires
    the lock, waits on not_full if at capacity, appends the item, then
    notifies not_empty.  get() acquires the lock, waits on not_empty if
    empty, pops the item, then notifies not_full.  This is exactly what
    queue.Queue does internally.  For async, replace Lock/Condition with
    asyncio equivalents -- same algorithm, cooperative scheduling.

=============================================================================
1. RAPID-FIRE CONCEPTUAL QUESTIONS (15 Questions)
=============================================================================

These are the questions interviewers use to gauge your depth. Practice
answering each in 30-60 seconds — concise, precise, with an example.

-----------------------------------------------------------------------------
Q1: "What's the difference between concurrency and parallelism?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    Concurrency means multiple tasks make progress within overlapping time
    periods — they may interleave on a single core. Parallelism means tasks
    execute at the exact same instant on different cores. A web server handling
    multiple requests via async I/O is concurrent; a matrix multiplication
    split across 8 cores is parallel. You can have concurrency without
    parallelism (single-core scheduling) and parallelism without concurrency
    concerns (independent tasks on separate cores with no shared state).

-----------------------------------------------------------------------------
Q2: "Explain the GIL. Why does Python have it? What changes with
     free-threaded Python?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    The Global Interpreter Lock is a mutex that protects access to CPython's
    reference-counted objects. Only one thread can execute Python bytecodes at
    a time. CPython has it because reference counting is not thread-safe —
    every INCREF/DECREF would need atomic ops without it, which would slow
    down single-threaded code. The GIL is released during I/O, so I/O-bound
    threads still benefit from concurrency. Free-threaded Python (PEP 703,
    experimental in 3.13+) removes the GIL entirely by switching to biased
    reference counting, deferred reference counting, and per-object locking,
    enabling true multi-core parallelism for CPU-bound threads at the cost of
    ~5-10% single-threaded overhead.

-----------------------------------------------------------------------------
Q3: "When would you use threading vs multiprocessing vs asyncio?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    Use threading for I/O-bound work with moderate concurrency (10-100
    tasks) — file I/O, network calls, database queries. Use multiprocessing
    for CPU-bound work that needs true parallelism — data processing, image
    encoding, numerical computation. Use asyncio for high-concurrency I/O-
    bound work (1000+ connections) where thread overhead matters — web
    servers, chat systems, API gateways. Rule of thumb: if you are waiting,
    use async; if you are computing, use multiprocessing; if you need shared
    memory with moderate I/O concurrency, use threading.

-----------------------------------------------------------------------------
Q4: "What is a race condition? Give an example in Python."
-----------------------------------------------------------------------------

MODEL ANSWER:
    A race condition occurs when a program's correctness depends on the
    relative timing of concurrent operations. Classic example: two threads
    doing `counter += 1`. This compiles to LOAD_FAST, BINARY_ADD, STORE_FAST
    — the GIL can release between any of them. Thread A loads 5, thread B
    loads 5, both add 1, both store 6. The increment is lost. The fix is to
    protect the read-modify-write with a Lock, or use an atomic operation.
    Race conditions are dangerous because they are non-deterministic — they
    may pass tests 999 times and fail on the 1000th.

-----------------------------------------------------------------------------
Q5: "What are the four Coffman conditions for deadlock?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    All four must hold simultaneously for deadlock to occur:
    (1) Mutual Exclusion — at least one resource is non-shareable.
    (2) Hold and Wait — a thread holds one resource while waiting for another.
    (3) No Preemption — resources cannot be forcibly taken from a thread.
    (4) Circular Wait — a cycle exists in the resource-dependency graph
        (A waits for B, B waits for A).
    Breaking ANY one prevents deadlock. In practice, the easiest to break is
    circular wait via lock ordering — always acquire locks in a consistent
    global order.

-----------------------------------------------------------------------------
Q6: "What's the difference between deadlock and livelock?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    Deadlock: threads are blocked forever — no thread makes progress because
    each holds a resource the other needs. They are stuck and consume no CPU.
    Livelock: threads are NOT blocked — they keep running, keep responding to
    each other, but never make useful progress. Like two people in a hallway
    who keep stepping aside in the same direction. Livelocks are harder to
    detect because threads appear alive. Example: two threads detect deadlock,
    both release their locks, both retry, both re-acquire the same lock,
    repeat forever. Fix: add randomized backoff (jitter).

-----------------------------------------------------------------------------
Q7: "Explain memory ordering / happens-before."
-----------------------------------------------------------------------------

MODEL ANSWER:
    Modern CPUs and compilers reorder instructions for performance. Memory
    ordering defines which reorderings are legal. The "happens-before"
    relation is a partial order: if operation A happens-before B, then B is
    guaranteed to see A's effects. In Python, lock acquire/release establishes
    happens-before (any write before a lock release is visible to code after
    the next lock acquire). In C++, you choose ordering explicitly via
    std::memory_order (seq_cst, acquire, release, relaxed). Without proper
    ordering, one thread may see a stale value of a variable that another
    thread has already updated.

-----------------------------------------------------------------------------
Q8: "What is false sharing and why does it matter?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    False sharing occurs when two threads modify different variables that
    happen to reside on the same CPU cache line (typically 64 bytes). Even
    though there is no logical data sharing, the hardware coherence protocol
    (MESI/MOESI) bounces the cache line between cores on every write, causing
    dramatic slowdowns. Example: an array of per-thread counters packed
    contiguously — each increment invalidates other cores' caches. Fix: pad
    each variable to its own cache line (alignas(64) in C++, or use separate
    objects in Python/multiprocessing). False sharing can turn expected linear
    scaling into worse-than-single-threaded performance.

-----------------------------------------------------------------------------
Q9: "What is a compare-and-swap (CAS) operation?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    CAS is an atomic CPU instruction: atomically read a memory location,
    compare it to an expected value, and if they match, write a new value.
    Returns success/failure (or the old value). It is the foundation of all
    lock-free data structures. Pseudocode: CAS(addr, expected, desired) ->
    if *addr == expected: *addr = desired; return True; else return False.
    In a lock-free counter, you loop: read current value, compute new value,
    CAS — if it fails (another thread changed it), retry. CAS is available
    via C11 atomic_compare_exchange, Java AtomicInteger, and Python has no
    direct CAS (you simulate it with locks or use ctypes).

-----------------------------------------------------------------------------
Q10: "Explain the ABA problem."
-----------------------------------------------------------------------------

MODEL ANSWER:
    The ABA problem occurs with CAS-based algorithms. Thread 1 reads value A,
    gets preempted. Thread 2 changes it from A to B then back to A. Thread 1
    resumes, CAS succeeds (value is A), but the data structure may have
    changed underneath. Example: in a lock-free stack, node A is popped and
    freed, then a new node is allocated at the same address. A CAS on the
    head pointer succeeds but the stack is now corrupted. Fix: tagged pointers
    (attach a monotonically increasing counter to the pointer, so A with
    tag=1 differs from A with tag=2), or hazard pointers, or epoch-based
    reclamation.

-----------------------------------------------------------------------------
Q11: "What is linearizability?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    Linearizability is the strongest single-object consistency model. An
    operation appears to take effect atomically at some point between its
    invocation and its response (the "linearization point"). All operations
    can be arranged in a total order that is consistent with real-time
    ordering and the sequential specification of the object. In simpler
    terms: every concurrent operation looks as if it happened instantly at
    one moment in time, and that moment is within the operation's actual
    duration. CAS is linearizable. A lock-protected counter is linearizable.
    Linearizability is composable: if objects A and B are each linearizable,
    the system using both is also linearizable.

-----------------------------------------------------------------------------
Q12: "What is the CAP theorem? Give a real example."
-----------------------------------------------------------------------------

MODEL ANSWER:
    The CAP theorem (Brewer): a distributed data store cannot simultaneously
    provide more than two of: Consistency (all nodes see the same data at the
    same time), Availability (every request gets a response), and Partition
    tolerance (the system works despite network splits). Since network
    partitions are inevitable, the real choice is CP vs AP. Example: a
    banking system chooses CP — during a partition, it rejects writes rather
    than risk inconsistent balances. A social media feed chooses AP — during
    a partition, it shows possibly stale data rather than going down. In
    practice, PACELC extends this: even without partitions, there is a
    latency-consistency tradeoff.

-----------------------------------------------------------------------------
Q13: "What is eventual consistency?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    Eventual consistency guarantees that if no new updates are made, all
    replicas will eventually converge to the same value. There is no bound
    on how long "eventually" takes. Reads may return stale data. It is the
    weakest useful consistency model and the default for most distributed
    databases (DynamoDB, Cassandra, DNS). Use it when availability and
    performance matter more than immediate consistency. Stronger variants
    exist: read-your-writes consistency (you always see your own updates),
    monotonic reads (you never see time go backwards), causal consistency
    (causally related updates are seen in order).

-----------------------------------------------------------------------------
Q14: "How does asyncio work under the hood?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    asyncio is built on an event loop that uses OS-level I/O multiplexing
    (epoll on Linux, kqueue on macOS, IOCP on Windows). Coroutines (async
    def) are generator-like objects that yield control at each `await`. The
    event loop maintains a ready queue of coroutines and a set of I/O
    watchers. When a coroutine awaits a Future, it suspends and registers
    a callback. When the I/O completes, the callback resumes the coroutine.
    Everything runs in a single thread — concurrency comes from interleaving,
    not parallelism. The key insight: no preemption between awaits, so code
    between awaits runs atomically with respect to other coroutines. This
    eliminates most race conditions but means a CPU-heavy coroutine blocks
    the entire loop.

-----------------------------------------------------------------------------
Q15: "What is structured concurrency and why does it matter?"
-----------------------------------------------------------------------------

MODEL ANSWER:
    Structured concurrency is the principle that concurrent tasks have clear
    ownership, defined lifetimes, and guaranteed cleanup — just like
    structured programming replaced goto with blocks. A task group (asyncio
    TaskGroup, trio nursery, Java StructuredTaskScope) owns all child tasks.
    When the group exits, all children are awaited (or cancelled). No orphan
    tasks. No fire-and-forget. Errors propagate reliably. Benefits: (1) no
    resource leaks from forgotten tasks, (2) stack traces are meaningful,
    (3) cancellation is reliable, (4) code is easier to reason about.
    Python adopted TaskGroup in 3.11 (PEP 654, ExceptionGroup). It is the
    modern best practice over bare create_task().


=============================================================================
2. SPOT-THE-BUG CODE REVIEWS (5 Snippets)
=============================================================================

    For each snippet below, there is a concurrency bug.
    Try to find it BEFORE reading the answer block.

    Run: python day_75_interview_questions.py
    to see the demos and commentary.

=============================================================================
3. TIMED DESIGN EXERCISES (5 Prompts)
=============================================================================

    Set a 20-minute timer for each. Sketch your design on paper or in a
    scratch file. Then read the model approach below.

    See the design_exercise_X_prompt() functions and their accompanying
    model answer docstrings.

=============================================================================
4. BEHAVIORAL / DEPTH PROBES
=============================================================================

    Practice these out loud. Each has key points you should hit.

    See the behavioral_probe_X() functions below.

"""

import threading
import asyncio
import time
import queue
from collections import OrderedDict


# =============================================================================
# SECTION 2: SPOT-THE-BUG CODE REVIEWS
# =============================================================================

# ---- BUG 1: Race condition in a counter ----

def bug1_racy_counter():
    """
    SPOT THE BUG: This counter is supposed to reach exactly 200,000.
    Find the concurrency bug.
    """
    counter = {"value": 0}

    def increment():
        for _ in range(100_000):
            counter["value"] += 1   # BUG IS HERE

    t1 = threading.Thread(target=increment)
    t2 = threading.Thread(target=increment)
    t1.start(); t2.start()
    t1.join();  t2.join()
    return counter["value"]

    # -----------------------------------------------------------------
    # ANSWER: counter["value"] += 1 is not atomic. It is:
    #   temp = counter["value"]   (LOAD)
    #   temp = temp + 1           (ADD)
    #   counter["value"] = temp   (STORE)
    #
    # The GIL can release between any of these bytecodes. Two threads
    # can both LOAD the same value, both ADD 1, and both STORE —
    # losing one increment.
    #
    # FIX: Protect with a Lock:
    #   lock = threading.Lock()
    #   with lock:
    #       counter["value"] += 1
    # -----------------------------------------------------------------


# ---- BUG 2: Deadlock with nested locks ----

def bug2_deadlock_nested_locks():
    """
    SPOT THE BUG: Two threads transferring between accounts.
    This deadlocks intermittently.
    """
    lock_a = threading.Lock()
    lock_b = threading.Lock()
    account_a = {"balance": 1000}
    account_b = {"balance": 1000}
    deadlocked = threading.Event()

    def transfer_a_to_b():
        for _ in range(1000):
            if deadlocked.is_set():
                return
            lock_a.acquire()            # BUG: Thread 1 grabs A first
            lock_b.acquire()
            account_a["balance"] -= 10
            account_b["balance"] += 10
            lock_b.release()
            lock_a.release()

    def transfer_b_to_a():
        for _ in range(1000):
            if deadlocked.is_set():
                return
            lock_b.acquire()            # BUG: Thread 2 grabs B first
            lock_a.acquire()            # -> circular wait -> DEADLOCK
            account_b["balance"] -= 10
            account_a["balance"] += 10
            lock_a.release()
            lock_b.release()

    # -----------------------------------------------------------------
    # ANSWER: Classic circular wait deadlock. Thread 1 holds lock_a and
    # waits for lock_b. Thread 2 holds lock_b and waits for lock_a.
    #
    # FIX: Always acquire locks in the same global order:
    #   Both threads should acquire lock_a first, then lock_b.
    #   Or use: sorted([lock_a, lock_b], key=id)
    # -----------------------------------------------------------------

    # For the demo, we detect deadlock with a timeout instead of hanging
    t1 = threading.Thread(target=transfer_a_to_b, daemon=True)
    t2 = threading.Thread(target=transfer_b_to_a, daemon=True)
    t1.start(); t2.start()
    t1.join(timeout=2); t2.join(timeout=2)
    if t1.is_alive() or t2.is_alive():
        deadlocked.set()
        return "DEADLOCKED (as expected)"
    return f"Completed: A={account_a['balance']}, B={account_b['balance']}"


# ---- BUG 3: Asyncio function that blocks the event loop ----

def bug3_blocking_event_loop():
    """
    SPOT THE BUG: This async function should handle requests concurrently
    but one of them blocks the entire event loop.
    """
    import hashlib

    async def fetch_data(url):
        """Simulate a network fetch."""
        await asyncio.sleep(0.1)  # Simulated I/O
        return f"data from {url}"

    async def process_data(data):
        """BUG: CPU-heavy work directly in a coroutine."""
        # This blocks the event loop — no other coroutine can run
        result = hashlib.pbkdf2_hmac(
            'sha256', data.encode(), b'salt', 100_000    # BUG IS HERE
        )
        return result.hex()[:16]

    async def handle_request(url):
        data = await fetch_data(url)
        result = await process_data(data)     # Blocks the entire loop!
        return result

    async def main():
        urls = [f"http://example.com/{i}" for i in range(5)]
        start = time.perf_counter()
        results = await asyncio.gather(*(handle_request(u) for u in urls))
        elapsed = time.perf_counter() - start
        return elapsed, results

    elapsed, results = asyncio.run(main())
    return elapsed

    # -----------------------------------------------------------------
    # ANSWER: process_data() does CPU-heavy hashing (pbkdf2_hmac) in
    # a coroutine. Since asyncio is single-threaded, this blocks the
    # event loop. No other coroutine can run during the hash — the
    # "concurrent" requests run sequentially.
    #
    # FIX: Offload to a thread pool:
    #   loop = asyncio.get_event_loop()
    #   result = await loop.run_in_executor(None, compute_hash, data)
    #
    # Or for true CPU parallelism, use ProcessPoolExecutor.
    # -----------------------------------------------------------------


# ---- BUG 4: Producer-consumer with a resource leak ----

def bug4_resource_leak_producer_consumer():
    """
    SPOT THE BUG: Producer-consumer that leaks resources when the
    consumer crashes.
    """
    work_queue = queue.Queue(maxsize=10)
    results = []
    files_opened = []

    class FakeFile:
        """Simulates an opened file/connection resource."""
        def __init__(self, name):
            self.name = name
            self.closed = False
            files_opened.append(self)
        def read(self):
            return f"content of {self.name}"
        def close(self):
            self.closed = True

    def producer():
        for i in range(20):
            f = FakeFile(f"file_{i}.dat")
            work_queue.put(f)             # BUG: who closes f if consumer dies?

    def consumer():
        while True:
            try:
                f = work_queue.get(timeout=1)
            except queue.Empty:
                return
            data = f.read()
            results.append(data)
            # BUG: never calls f.close()!
            work_queue.task_done()

    t1 = threading.Thread(target=producer)
    t2 = threading.Thread(target=consumer)
    t1.start(); t2.start()
    t1.join(); t2.join()

    leaked = [f for f in files_opened if not f.closed]
    return len(leaked), len(files_opened)

    # -----------------------------------------------------------------
    # ANSWER: The consumer never closes the file/resource after
    # processing. If the consumer crashes mid-iteration, all remaining
    # files in the queue AND the current file are leaked. Even without
    # a crash, every single file is leaked because close() is never
    # called.
    #
    # FIX: Use try/finally in the consumer:
    #   f = work_queue.get(timeout=1)
    #   try:
    #       data = f.read()
    #       results.append(data)
    #   finally:
    #       f.close()
    #       work_queue.task_done()
    #
    # For the queue itself, drain and close remaining items on shutdown:
    #   while not work_queue.empty():
    #       f = work_queue.get_nowait()
    #       f.close()
    # -----------------------------------------------------------------


# ---- BUG 5: TOCTOU (time-of-check-to-time-of-use) ----

def bug5_toctou_cache():
    """
    SPOT THE BUG: This "thread-safe" LRU cache has a TOCTOU bug.
    """
    class ThreadSafeCache:
        def __init__(self, maxsize=3):
            self.cache = OrderedDict()
            self.maxsize = maxsize
            self.lock = threading.Lock()
            self.hits = 0
            self.misses = 0

        def get(self, key):
            with self.lock:
                if key in self.cache:       # CHECK (under lock)
                    self.hits += 1
                    return self.cache[key]
                self.misses += 1
                return None

        def put(self, key, value):
            with self.lock:
                if len(self.cache) >= self.maxsize:
                    self.cache.popitem(last=False)
                self.cache[key] = value

        def get_or_compute(self, key, compute_fn):
            """BUG IS HERE: check and use are not atomic."""
            value = self.get(key)           # CHECK: is it cached?
            if value is None:               # <-- another thread can insert
                value = compute_fn(key)     #     between check and put
                self.put(key, value)         # USE: put computed value
            return value
            # Two threads can both see None for the same key, both
            # compute the value (wasting CPU), and both insert (the
            # second silently overwrites the first). For expensive
            # compute_fn, this means double computation.

    cache = ThreadSafeCache(maxsize=3)
    computation_count = {"value": 0}
    compute_lock = threading.Lock()

    def expensive_compute(key):
        with compute_lock:
            computation_count["value"] += 1
        time.sleep(0.05)  # Simulate expensive work
        return f"result_{key}"

    def worker(keys):
        for k in keys:
            cache.get_or_compute(k, expensive_compute)

    threads = []
    for _ in range(4):
        t = threading.Thread(target=worker, args=([1, 2, 3],))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    return computation_count["value"]  # Should be 3, but will be more

    # -----------------------------------------------------------------
    # ANSWER: get_or_compute() does check-then-act without holding the
    # lock across both operations. Thread A calls get(key) -> None,
    # then thread B calls get(key) -> None. Both compute the value,
    # both call put(). The expensive computation runs twice (or more).
    #
    # FIX: Hold the lock across the entire get-or-compute:
    #   def get_or_compute(self, key, compute_fn):
    #       with self.lock:
    #           if key in self.cache:
    #               self.hits += 1
    #               return self.cache[key]
    #           value = compute_fn(key)
    #           self.put_unlocked(key, value)
    #           return value
    #
    # Or better, use a per-key lock/future pattern to avoid holding
    # the cache lock during computation.
    # -----------------------------------------------------------------


# =============================================================================
# SECTION 3: TIMED DESIGN EXERCISES
# =============================================================================

def design_exercise_1_bounded_queue():
    """
    DESIGN PROMPT (20 minutes):
    ===========================
    Design a thread-safe bounded blocking queue.

    Requirements:
        - Fixed capacity N
        - put(item) blocks if queue is full
        - get() blocks if queue is empty
        - Thread-safe for multiple producers and consumers
        - Support optional timeout on both put and get

    Key concurrency considerations:
        - How do you signal waiters when space/items become available?
        - How do you handle spurious wakeups?
        - What happens if a waiting thread is interrupted?

    MODEL APPROACH:
        Use a Lock + two Conditions (not_full, not_empty).
        The internal buffer can be a collections.deque or a list with
        head/tail indices (circular buffer).

        put(item):
            with lock:
                while len(buffer) == capacity:
                    not_full.wait()        # blocks until space
                buffer.append(item)
                not_empty.notify()         # wake one consumer

        get():
            with lock:
                while len(buffer) == 0:
                    not_empty.wait()        # blocks until item
                item = buffer.popleft()
                not_full.notify()           # wake one producer
                return item

        Key details:
        - Use `while` (not `if`) for the wait condition — spurious wakeups
        - Use notify() not notify_all() to avoid thundering herd
        - For timeout: pass timeout to wait(), check return value
        - The Condition's lock serializes access to the buffer
    """
    print("  [Design 1] Thread-Safe Bounded Blocking Queue")
    print("  See docstring for full prompt and model approach.")
    print("  Tip: Python's queue.Queue uses exactly this pattern internally.")


def design_exercise_2_rate_limiter():
    """
    DESIGN PROMPT (20 minutes):
    ===========================
    Design a rate limiter for an API.

    Requirements:
        - Allow at most N requests per time window T
        - Thread-safe for concurrent callers
        - Support both "fixed window" and "sliding window" variants
        - Return True (allowed) or False (rejected), or block until allowed

    Key concurrency considerations:
        - Time-based state requires careful locking
        - Multiple threads checking "am I within the limit?" simultaneously
        - Clock granularity and monotonic vs wall-clock time

    MODEL APPROACH (Token Bucket):
        Maintain a bucket with capacity N, refilling at rate N/T tokens
        per second. Each request consumes one token.

        class TokenBucketRateLimiter:
            def __init__(self, rate, capacity):
                self.rate = rate            # tokens per second
                self.capacity = capacity
                self.tokens = capacity
                self.last_refill = time.monotonic()
                self.lock = threading.Lock()

            def allow(self):
                with self.lock:
                    now = time.monotonic()
                    elapsed = now - self.last_refill
                    self.tokens = min(self.capacity,
                                     self.tokens + elapsed * self.rate)
                    self.last_refill = now
                    if self.tokens >= 1:
                        self.tokens -= 1
                        return True
                    return False

        Alternatives:
        - Sliding window log: store timestamp of each request, count
          those within the last T seconds. O(N) memory.
        - Sliding window counter: combine fixed windows with interpolation.
        - Leaky bucket: requests enter a FIFO queue, drained at fixed rate.
    """
    print("  [Design 2] API Rate Limiter")
    print("  See docstring for full prompt and model approach.")


def design_exercise_3_concurrent_crawler():
    """
    DESIGN PROMPT (20 minutes):
    ===========================
    Design a concurrent web crawler.

    Requirements:
        - Start from a seed URL, crawl up to max_pages
        - Extract links from each page, add to the crawl frontier
        - Deduplicate URLs (don't visit the same page twice)
        - Respect politeness (max N concurrent requests per domain)
        - Graceful shutdown

    Key concurrency considerations:
        - The "seen set" must be thread-safe
        - Work distribution: who decides what to crawl next?
        - How do you know when crawling is done? (all workers idle AND
          frontier empty)
        - Error handling: one failed page shouldn't stop the crawler

    MODEL APPROACH:
        Components:
        1. Frontier: thread-safe queue of URLs to visit
        2. Seen set: thread-safe set of visited URLs
        3. Worker pool: N threads pulling from the frontier
        4. Per-domain semaphores: limit concurrent requests per host

        Architecture:
            ┌─────────────┐     ┌───────────────┐
            │   Frontier   │◄────│  Link Extractor│
            │  (Queue)     │     │  (per worker)  │
            └──────┬───────┘     └───────────────┘
                   │
            ┌──────▼───────┐     ┌───────────────┐
            │  Worker Pool  │────►│  Seen Set      │
            │  (N threads)  │     │  (set + lock)  │
            └──────────────┘     └───────────────┘

        Termination detection:
        - Use an active_count. Increment when a worker takes a URL,
          decrement when done. When active_count == 0 AND frontier is
          empty, crawling is complete.

        Politeness:
        - Dict[domain -> Semaphore(max_per_domain)]
        - Acquire semaphore before request, release after.
    """
    print("  [Design 3] Concurrent Web Crawler")
    print("  See docstring for full prompt and model approach.")


def design_exercise_4_priority_thread_pool():
    """
    DESIGN PROMPT (20 minutes):
    ===========================
    Design a thread pool with task priorities.

    Requirements:
        - Submit tasks with a priority (higher = execute sooner)
        - Fixed number of worker threads
        - Tasks are callables; results retrievable via Future objects
        - Support graceful shutdown (finish pending tasks) and
          immediate shutdown (cancel pending, wait for running)

    Key concurrency considerations:
        - Priority inversion: a low-priority task holds a resource
          needed by a high-priority task
        - Starvation: low-priority tasks may never run
        - The work queue must be thread-safe AND priority-ordered

    MODEL APPROACH:
        Use a PriorityQueue (heap-based, thread-safe in Python's
        queue.PriorityQueue) as the work queue.

        class PriorityThreadPool:
            def __init__(self, num_workers):
                self.queue = queue.PriorityQueue()
                self.workers = []
                self.shutdown_event = threading.Event()
                for _ in range(num_workers):
                    t = threading.Thread(target=self._worker, daemon=True)
                    t.start()
                    self.workers.append(t)

            def submit(self, priority, fn, *args):
                future = Future()
                # Negate priority so higher = sooner (min-heap)
                self.queue.put((-priority, id(future), fn, args, future))
                return future

            def _worker(self):
                while not self.shutdown_event.is_set():
                    try:
                        _, _, fn, args, future = self.queue.get(timeout=0.1)
                        result = fn(*args)
                        future.set_result(result)
                    except queue.Empty:
                        continue

        Anti-starvation: age priorities — periodically boost priority
        of long-waiting tasks.
    """
    print("  [Design 4] Priority Thread Pool")
    print("  See docstring for full prompt and model approach.")


def design_exercise_5_distributed_scheduler():
    """
    DESIGN PROMPT (20 minutes):
    ===========================
    Design a distributed task scheduler.

    Requirements:
        - Tasks submitted to a central coordinator
        - Multiple worker nodes execute tasks
        - Support task dependencies (DAG)
        - Handle worker failures (retry, reassign)
        - At-least-once execution guarantee

    Key concurrency considerations:
        - Split-brain: coordinator thinks worker is dead, but it is not
        - Exactly-once vs at-least-once semantics
        - Task dependency resolution under concurrent completion
        - Idempotency of tasks for safe retries

    MODEL APPROACH:
        Components:
            ┌──────────────────────────────────────┐
            │           Coordinator                 │
            │  ┌──────────┐  ┌──────────────────┐  │
            │  │ Task DAG  │  │ Worker Registry   │  │
            │  │ (dep graph)│  │ (heartbeats)     │  │
            │  └──────────┘  └──────────────────┘  │
            └───────────┬──────────────────────────┘
                        │
              ┌─────────┼─────────┐
              ▼         ▼         ▼
          ┌───────┐ ┌───────┐ ┌───────┐
          │Worker1│ │Worker2│ │Worker3│
          └───────┘ └───────┘ └───────┘

        Task states: PENDING -> READY -> RUNNING -> COMPLETED / FAILED

        Dependency resolution:
        - When a task completes, check all dependents. If all deps of
          a dependent are COMPLETED, move it to READY.
        - Use a topological sort to validate the DAG at submission.

        Failure handling:
        - Workers send heartbeats every N seconds.
        - If no heartbeat for 3N seconds, mark worker as dead.
        - Reassign RUNNING tasks from dead workers (move to READY).
        - Tasks must be idempotent for safe retries.

        At-least-once guarantee:
        - Never delete a task until confirmed COMPLETED.
        - On worker failure, re-enqueue.
        - For exactly-once, add deduplication (task ID + result store).
    """
    print("  [Design 5] Distributed Task Scheduler")
    print("  See docstring for full prompt and model approach.")


# =============================================================================
# SECTION 4: BEHAVIORAL / DEPTH PROBES
# =============================================================================

def behavioral_probe_1():
    """
    INTERVIEWER: "You're seeing intermittent failures in a multithreaded
    test. How do you debug it?"

    KEY POINTS TO HIT:
        1. Recognize it as a concurrency bug — non-determinism is the clue.
        2. Increase iteration count / add stress to reproduce more reliably.
        3. Add logging with thread IDs and timestamps (but beware: logging
           changes timing and may hide the bug — Heisenbug).
        4. Use thread sanitizer (TSan) if available (C/C++/Go).
        5. Look for classic patterns: unprotected shared state, lock ordering
           issues, missing memory barriers.
        6. Use systematic tools: Python's `faulthandler`, `threading.settrace`,
           or record-and-replay tools (rr for C/C++).
        7. Write a minimal reproducer — strip away everything unrelated.
        8. Once found, write a deterministic unit test that forces the
           specific interleaving (e.g., using Events to synchronize threads).
    """
    print("  [Probe 1] Debugging Intermittent Multithreaded Test Failures")
    print("  Key: stress testing, TSan, logging with thread IDs, minimal repro")


def behavioral_probe_2():
    """
    INTERVIEWER: "Your async Python service is slow under load. Walk me
    through your investigation."

    KEY POINTS TO HIT:
        1. Check if the event loop is being blocked — look for synchronous
           calls (requests, time.sleep, heavy CPU work) in coroutines.
        2. Enable asyncio debug mode: PYTHONASYNCIODEBUG=1 — warns on
           coroutines that take >100ms without yielding.
        3. Profile the event loop: asyncio's built-in slow callback logging,
           or use py-spy / yappi in async mode.
        4. Check connection pool exhaustion — are you awaiting connections
           from a pool that is too small?
        5. Check for coroutine "fan-out" issues — are you spawning 100K
           tasks when you should use a semaphore to limit concurrency?
        6. Look at backpressure — is the producer faster than the consumer?
        7. Check DNS resolution — it is synchronous by default in some
           libraries and can block the loop.
        8. Consider: is async even the right model here, or would a
           multi-worker (uvicorn + gunicorn) setup be better?
    """
    print("  [Probe 2] Debugging Slow Async Service Under Load")
    print("  Key: blocked event loop, debug mode, connection pools, backpressure")


def behavioral_probe_3():
    """
    INTERVIEWER: "How would you migrate a synchronous Django app to
    handle 10x traffic?"

    KEY POINTS TO HIT:
        1. First: profile. Find the actual bottleneck before optimizing.
           Is it CPU, I/O, database, or external APIs?
        2. Quick wins without rewriting:
           - Add caching (Redis/Memcached) for repeated queries
           - Database optimization (indexes, query optimization, read replicas)
           - Use Django's async views (3.1+) for I/O-bound endpoints
           - Put long tasks in a task queue (Celery + Redis/RabbitMQ)
        3. Scaling the web layer:
           - Multiple gunicorn workers (1 per core for CPU, 2-4x for I/O)
           - Switch to uvicorn + ASGI for async endpoints
           - Add a load balancer (nginx) in front
        4. Incremental async migration:
           - Identify the hottest I/O-bound endpoints
           - Convert them to async views one at a time
           - Use sync_to_async for ORM calls (Django ORM is sync)
        5. If 10x is still not enough: microservice extraction for the
           hottest paths, or move to an async framework for those services.
    """
    print("  [Probe 3] Migrating Synchronous Django to 10x Traffic")
    print("  Key: profile first, cache, task queues, async views, scale workers")


def behavioral_probe_4():
    """
    INTERVIEWER: "You need to process 1M records. Walk me through your
    concurrency strategy."

    KEY POINTS TO HIT:
        1. First question: is the bottleneck I/O or CPU?
           - I/O (API calls, DB reads): async or threading
           - CPU (parsing, computation): multiprocessing
        2. Batch, don't process one-at-a-time:
           - Chunk into batches of 1000-10000
           - Process batches in parallel
        3. For I/O-bound (e.g., API calls):
           - asyncio with semaphore to limit concurrency (e.g., 50-100)
           - Or ThreadPoolExecutor with max_workers=50
           - Respect API rate limits
        4. For CPU-bound (e.g., data transformation):
           - multiprocessing.Pool with num_cores workers
           - Use Pool.imap_unordered for memory efficiency (don't load all
             1M records into memory at once)
        5. Progress tracking: tqdm, periodic logging, or a progress table
        6. Error handling: don't let one failure kill the whole job
           - Log failures, continue processing, retry failed items
        7. Checkpointing: save progress so you can resume after a crash
        8. Memory: stream records (generator/iterator), don't load all at once
    """
    print("  [Probe 4] Processing 1M Records — Concurrency Strategy")
    print("  Key: I/O vs CPU, batching, bounded concurrency, checkpointing")


def behavioral_probe_5():
    """
    INTERVIEWER: "A production service is deadlocking intermittently.
    How do you find and fix it?"

    KEY POINTS TO HIT:
        1. Confirm it is deadlock (not just slow):
           - Threads are alive but making no progress
           - CPU usage drops to 0 for those threads
           - Requests hang indefinitely (not just slowly)
        2. Get a thread dump:
           - Python: send SIGQUIT, or use faulthandler.dump_traceback()
           - Java: jstack, kill -3
           - Look for threads blocked on lock acquisition
        3. Identify the cycle:
           - Which threads hold which locks?
           - Which threads are waiting for which locks?
           - Draw the resource-dependency graph — find the cycle
        4. Root cause analysis:
           - Is it a lock ordering violation?
           - Is it a lock held across an I/O call (slow I/O increases
             the window for deadlock)?
           - Is it a callback that re-enters a lock?
        5. Fix:
           - Establish a global lock ordering (document it!)
           - Use trylock with timeout + backoff instead of blocking acquire
           - Reduce lock scope (hold locks for the minimum time)
           - Consider lock-free alternatives if applicable
        6. Prevention:
           - Lock ordering documentation and code review
           - Runtime deadlock detection in tests (lock dependency graph)
           - Use context managers (with lock:) to prevent forgetting release
    """
    print("  [Probe 5] Diagnosing Production Deadlock")
    print("  Key: thread dump, lock cycle, lock ordering, trylock + timeout")


# =============================================================================
# SECTION 5: BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS
# =============================================================================

BEHAVIORAL_PREP = """
=============================================================================
BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS
=============================================================================

This section covers behavioral interview preparation specifically tailored
for high-frequency trading firms. Use your concurrency projects and capstones
as concrete examples.

-----------------------------------------------------------------------------
1. TEN COMMON BEHAVIORAL QUESTIONS AT HFT FIRMS
-----------------------------------------------------------------------------

  1. "Tell me about a technically challenging project you've worked on"
     [Jane Street] -- They want depth and intellectual curiosity. Pick a
     project where you had to learn something new and made non-obvious
     decisions. Show your thought process, not just the result.

  2. "Describe a time you debugged a difficult production issue under pressure"
     [Two Sigma] -- They value systematic debugging. Walk through your
     methodology: reproduce, instrument, hypothesize, verify. Mention
     specific tools (perf, strace, gdb, ThreadSanitizer).

  3. "How do you approach learning a new technical domain quickly?"
     [Citadel] -- They want to see structured learning. Mention reading
     source code, building toy implementations, benchmarking to verify
     understanding, and writing up findings for the team.

  4. "Tell me about a time you disagreed with a teammate's technical approach"
     [HRT] -- They value data-driven resolution. Explain how you proposed
     benchmarks or prototypes instead of arguing from authority. Show
     willingness to be proven wrong.

  5. "Describe your most impactful performance optimization"
     [Jump] -- Lead with numbers: "reduced p99 latency from X to Y" or
     "improved throughput by Nx." Explain the profiling that identified the
     bottleneck and why your fix worked at a fundamental level.

  6. "How do you handle ambiguity in requirements?"
     [DE Shaw] -- Show that you ask clarifying questions, identify
     constraints, propose concrete alternatives with tradeoffs, and make
     a decision with incomplete information rather than waiting.

  7. "Tell me about a time you had to make a tradeoff between speed and
     correctness"
     [Tower] -- In concurrency, this comes up constantly (lock-free vs
     lock-based, eventual vs strong consistency). Show you understand the
     stakes and can articulate the tradeoff clearly.

  8. "Describe a project where you had to balance multiple competing
     priorities"
     [Optiver] -- They value pragmatism. Show how you prioritized,
     communicated tradeoffs to stakeholders, and delivered incrementally.

  9. "How do you stay current with new technologies and techniques?"
     [Five Rings] -- Mention specific sources: papers (LMAX Disruptor,
     Folly, Crossbeam), conferences (CppCon, Strange Loop), and hands-on
     experiments. They want practitioners, not passive readers.

 10. "Tell me about a time when your initial approach to a problem was wrong"
     [Virtu] -- Show intellectual honesty. Explain what you tried, why it
     failed, how you recognized it, and what you learned. Bonus: explain
     how you prevented the same mistake in the future.

-----------------------------------------------------------------------------
2. STAR FORMAT STRUCTURE
-----------------------------------------------------------------------------

Use STAR for every behavioral answer:

  S - SITUATION: Set the context in 1-2 sentences.
      "We had a market data feed handler dropping 0.1% of messages under
       peak load, causing stale quotes in the trading engine."

  T - TASK: What was your specific responsibility?
      "I was responsible for diagnosing the root cause and fixing it
       without increasing median latency."

  A - ACTION: What did you do? Be specific and technical.
      "I profiled the hot path with perf and found that our lock-based
       queue was causing cache-line bouncing between the producer and
       consumer threads. I replaced it with a lock-free SPSC ring buffer
       with 64-byte aligned read/write positions to eliminate false sharing."

  R - RESULT: Quantify the outcome.
      "Dropped messages went to zero. p99 latency improved from 12us to
       3us. The fix was deployed to production within 2 days."

  TIPS:
  - Keep S and T short (20% of time). Spend most time on A (50%) and R (30%).
  - Always quantify R with numbers. "It was faster" is weak. "p99 dropped
    from 50us to 8us" is strong.
  - Connect your action to a fundamental principle (cache behavior, memory
    ordering, scheduling theory) to show depth.

-----------------------------------------------------------------------------
3. MAPPING CAPSTONE PROJECTS TO BEHAVIORAL QUESTIONS
-----------------------------------------------------------------------------

Your concurrency capstone projects are goldmines for behavioral answers.
Map each capstone to the questions it can answer:

  Thread-Safe Data Structures (lock-free queue, concurrent hash map):
    -> Q1 (challenging project), Q5 (performance optimization),
       Q7 (speed vs correctness tradeoff)

  Producer-Consumer Pipeline / Rate Limiter:
    -> Q2 (debugging under pressure -- race conditions),
       Q8 (competing priorities -- throughput vs latency vs fairness)

  Async Web Server / Chat System:
    -> Q3 (learning async patterns quickly), Q6 (ambiguous requirements),
       Q8 (balancing features vs performance)

  Thread Pool / Task Scheduler:
    -> Q4 (disagreeing on design -- work stealing vs work sharing),
       Q5 (optimizing scheduler overhead)

  Distributed System Capstone (consensus, replication):
    -> Q1 (technically challenging), Q7 (speed vs correctness -- CAP),
       Q10 (initial approach was wrong -- underestimating failure modes)

  PREPARATION DRILL:
  For each capstone, write 2-3 STAR stories. Practice telling them in
  under 2 minutes. Record yourself and listen back -- eliminate filler
  words and vague language.

-----------------------------------------------------------------------------
4. FIRM-SPECIFIC BEHAVIORAL STYLES
-----------------------------------------------------------------------------

Each firm has a distinct interview culture. Tailor your delivery:

  JANE STREET -- Collaborative Problem-Solving
    Style: Interviewers work WITH you, not against you. They want to see
    your thinking in real time. Pause and think out loud. Ask clarifying
    questions. Propose approaches and evaluate them before committing.
    Red flag: jumping to a solution without considering alternatives.
    Tip: Treat it as a pair programming session, not an exam.

  TWO SIGMA -- Debugging Under Pressure, System Design Tradeoffs
    Style: They present realistic scenarios and watch how you reason.
    Emphasize systematic methodology over intuition. Show that you
    instrument before guessing. Discuss tradeoffs explicitly: "Option A
    gives us X but costs Y. Option B gives us Z but costs W."
    Red flag: guessing without data or ignoring failure modes.

  OPTIVER -- Teamwork, Pair Programming Assessment
    Style: Strong emphasis on collaboration. Some interviews involve
    actual pair programming. Communicate your intent before typing.
    Explain your reasoning as you go. Be receptive to hints -- they
    are testing whether you can work effectively on a team.
    Red flag: going silent for long periods or ignoring interviewer input.

  CITADEL -- Learning Speed, Handling Ambiguity
    Style: They may throw you into an unfamiliar domain and watch how
    you orient. Show your learning framework: identify primitives, build
    mental models, test understanding with edge cases. Be comfortable
    saying "I do not know, but here is how I would figure it out."
    Red flag: pretending to know something you don't.

  HRT (Hudson River Trading) -- Technical Depth, Disagreement Resolution
    Style: Deeply technical culture. They probe until they find the edge
    of your knowledge. Be honest about what you know and don't. When
    discussing disagreements, show that you use benchmarks and data,
    not seniority or opinion. They value people who change their mind
    when presented with evidence.
    Red flag: hand-waving or refusing to admit uncertainty.

=============================================================================
"""


# =============================================================================
# DEMO RUNNER
# =============================================================================

def demo_rapid_fire():
    """Print a summary of the 15 rapid-fire questions."""
    print("=" * 70)
    print("SECTION 1: RAPID-FIRE CONCEPTUAL QUESTIONS")
    print("=" * 70)
    print()
    questions = [
        "Q1:  Concurrency vs parallelism",
        "Q2:  The GIL and free-threaded Python",
        "Q3:  Threading vs multiprocessing vs asyncio",
        "Q4:  Race conditions with Python example",
        "Q5:  Four Coffman conditions for deadlock",
        "Q6:  Deadlock vs livelock",
        "Q7:  Memory ordering / happens-before",
        "Q8:  False sharing",
        "Q9:  Compare-and-swap (CAS)",
        "Q10: The ABA problem",
        "Q11: Linearizability",
        "Q12: CAP theorem with real example",
        "Q13: Eventual consistency",
        "Q14: How asyncio works under the hood",
        "Q15: Structured concurrency",
    ]
    print("  Practice answering each in 30-60 seconds:")
    print()
    for q in questions:
        print(f"    {q}")
    print()
    print("  Model answers are in the module docstring above.")
    print("  Read the question, answer aloud, then check.")
    print()


def demo_spot_the_bug():
    """Run all 5 buggy code snippets and show results."""
    print("=" * 70)
    print("SECTION 2: SPOT-THE-BUG CODE REVIEWS")
    print("=" * 70)
    print()

    # Bug 1: Racy counter
    print("  BUG 1: Racy Counter")
    result = bug1_racy_counter()
    print(f"    Expected: 200,000 | Actual: {result:,}")
    print(f"    Lost increments: {200_000 - result:,}")
    print(f"    Bug: unprotected read-modify-write")
    print()

    # Bug 2: Deadlock
    print("  BUG 2: Deadlock with Nested Locks")
    result = bug2_deadlock_nested_locks()
    print(f"    Result: {result}")
    print(f"    Bug: lock ordering violation -> circular wait")
    print()

    # Bug 3: Blocking event loop
    print("  BUG 3: Blocking the Event Loop")
    elapsed = bug3_blocking_event_loop()
    expected_concurrent = 0.1 + 0.05  # If truly concurrent
    print(f"    5 requests completed in {elapsed:.3f}s")
    print(f"    If truly concurrent: ~{expected_concurrent:.2f}s")
    print(f"    Bug: CPU work in coroutine blocks the loop")
    print()

    # Bug 4: Resource leak
    print("  BUG 4: Resource Leak in Producer-Consumer")
    leaked, total = bug4_resource_leak_producer_consumer()
    print(f"    Files opened: {total} | Files leaked (not closed): {leaked}")
    print(f"    Bug: consumer never calls close() on resources")
    print()

    # Bug 5: TOCTOU
    print("  BUG 5: TOCTOU in Thread-Safe Cache")
    computations = bug5_toctou_cache()
    print(f"    Unique keys: 3 | Actual computations: {computations}")
    print(f"    Wasted computations: {computations - 3}")
    print(f"    Bug: get-then-compute-then-put is not atomic")
    print()


def demo_design_exercises():
    """Print the 5 design exercise prompts."""
    print("=" * 70)
    print("SECTION 3: TIMED DESIGN EXERCISES (20 min each)")
    print("=" * 70)
    print()
    design_exercise_1_bounded_queue()
    print()
    design_exercise_2_rate_limiter()
    print()
    design_exercise_3_concurrent_crawler()
    print()
    design_exercise_4_priority_thread_pool()
    print()
    design_exercise_5_distributed_scheduler()
    print()
    print("  Instructions: Set a 20-minute timer per exercise.")
    print("  Design your solution BEFORE reading the model approach")
    print("  in each function's docstring.")
    print()


def demo_behavioral_probes():
    """Print the 5 behavioral/depth probe scenarios."""
    print("=" * 70)
    print("SECTION 4: BEHAVIORAL / DEPTH PROBES")
    print("=" * 70)
    print()
    print("  Practice answering these out loud (2-3 minutes each).")
    print("  Then check the key points in each function's docstring.")
    print()
    behavioral_probe_1()
    print()
    behavioral_probe_2()
    print()
    behavioral_probe_3()
    print()
    behavioral_probe_4()
    print()
    behavioral_probe_5()
    print()


if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  DAY 74: CONCURRENCY INTERVIEW PREPARATION                       *")
    print("*  Questions, Patterns, and Timed Drills                            *")
    print("*" * 70)
    print()

    demo_rapid_fire()
    demo_spot_the_bug()
    demo_design_exercises()
    demo_behavioral_probes()

    print()
    print("=" * 70)
    print("SECTION 5: BEHAVIORAL INTERVIEW PREP FOR HFT FIRMS")
    print("=" * 70)
    print(BEHAVIORAL_PREP)

    print("=" * 70)
    print("INTERVIEW PREP COMPLETE")
    print("=" * 70)
    print()
    print("  Next steps:")
    print("    1. Review any questions you struggled with")
    print("    2. Do the timed coding exercises in exercise_day_75.py")
    print("    3. Practice behavioral answers out loud with a timer")
    print("    4. Repeat this drill in 3-5 days for retention")
    print()

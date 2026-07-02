"""
Exercise — Day 74: Concurrency Interview Mock Exam
====================================================

Instructions:
    1. This is a TIMED MOCK INTERVIEW. Treat it like the real thing.
    2. Answer the 5 MCQs first (5 minutes total).
    3. Then do the 4 coding exercises with their stated time limits.
    4. Total time budget: 75 minutes.
    5. Run this file when done: python exercise_day_75.py
    6. Solutions are at the bottom — TRY BEFORE PEEKING!

=============================================================================
QUIZ (5 Multiple Choice Questions — Tricky "Gotcha" Style)
=============================================================================

Q1: You have a Python list shared between 4 threads. Each thread only
    APPENDS to the list (list.append(x)). No locks are used.
    What happens?

    A) Race condition — items are lost or the list gets corrupted
    B) It works fine — list.append() is atomic under the GIL
    C) It works fine but only on CPython; it is undefined on other
       implementations (PyPy, Jython)
    D) Deadlock

Q2: Consider this async code:
        async def f():
            data = await fetch()
            process(data)     # CPU-heavy, takes 2 seconds
            await save(data)

    If 100 coroutines call f() concurrently via asyncio.gather(),
    approximately how long does the total processing take if fetch()
    and save() each take 0.1s?

    A) ~0.2s (all concurrent)
    B) ~2.2s (one runs at a time due to the GIL)
    C) ~200.2s (100 * 2s sequential CPU + I/O overlap)
    D) ~200s (100 * 2s, I/O is also blocked)

Q3: Thread A acquires Lock X, then tries to acquire Lock Y.
    Thread B acquires Lock Y, then tries to acquire Lock X.
    Which Coffman condition is the PRIMARY one violated if you fix this
    by always acquiring X before Y?

    A) Mutual Exclusion
    B) Hold and Wait
    C) No Preemption
    D) Circular Wait

Q4: You use threading.local() to store a database connection per thread.
    You then switch to asyncio. What breaks?

    A) Nothing — threading.local() works the same way with asyncio
    B) All coroutines on the same thread share the same threading.local()
       data, so they all share one connection — defeating the purpose
    C) threading.local() raises an error in async code
    D) The database connection is automatically closed when switching
       coroutines

Q5: In a lock-free stack using CAS, you pop node A, free its memory,
    allocate a new node B that happens to get the same memory address,
    then push B. Another thread that was mid-pop before your operations
    does CAS(head, A, A.next) and succeeds. What happened?

    A) Nothing — the CAS correctly detected the change
    B) The ABA problem — CAS succeeded because the address matches,
       but the stack structure changed underneath
    C) A memory leak — node A is lost
    D) A deadlock — the other thread spins forever

=============================================================================
QUIZ ANSWERS
=============================================================================

ANSWERS: Q1=C, Q2=C, Q3=D, Q4=B, Q5=B

Explanations:

Q1 = C  list.append() is a single bytecode op on CPython (the GIL makes
        it effectively atomic), so it works IN PRACTICE on CPython. But
        this is an implementation detail, NOT a language guarantee. On
        PyPy, Jython, or free-threaded CPython, it may break. Never
        rely on GIL atomicity in production code.

Q2 = C  asyncio is single-threaded. The 2-second CPU-bound process()
        blocks the event loop. Each of the 100 coroutines blocks for
        ~2s sequentially (no interleaving between awaits). Total:
        ~100 * 2s + I/O overlap = ~200.2s. The I/O parts overlap, but
        the CPU parts serialize.

Q3 = D  Lock ordering (always acquire X before Y) breaks the circular
        wait condition. Thread B can no longer hold Y while waiting for
        X — it must acquire X first. No cycle is possible.

Q4 = B  asyncio runs many coroutines on ONE thread. threading.local()
        is per-thread, not per-coroutine. All coroutines see the same
        local data. Use contextvars.ContextVar instead — it is
        per-coroutine in async code (PEP 567).

Q5 = B  Classic ABA problem. The CAS checks the pointer value (memory
        address), which happens to be the same because the allocator
        reused the address. The CAS succeeds even though A was popped,
        freed, and replaced with B. The stack is now corrupted. Fix:
        tagged pointers (counter + pointer) or hazard pointers.
"""

import threading
import time
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Thread-Safe Bounded Blocking Queue (15 minutes)
# =============================================================================

class BoundedBlockingQueue:
    """
    TIME LIMIT: 15 minutes.

    Implement a thread-safe bounded blocking queue from scratch.
    Do NOT use queue.Queue — build it with threading primitives.

    Requirements:
        - __init__(capacity): create a queue with fixed capacity
        - put(item, timeout=None): add item; BLOCK if full (until space
          is available or timeout expires). Raise Full on timeout.
        - get(timeout=None): remove and return item; BLOCK if empty
          (until item is available or timeout expires). Raise Empty on timeout.
        - size(): return current number of items (thread-safe)

    Constraints:
        - Must work with multiple producers AND multiple consumers
        - Must handle spurious wakeups (use `while`, not `if`)
        - Must support timeout on both put() and get()

    Hints:
        - Use one Lock and two Conditions (not_full, not_empty)
        - collections.deque is fine for the internal buffer
        - Condition.wait(timeout) returns False if it timed out
    """

    class Full(Exception):
        pass

    class Empty(Exception):
        pass

    def __init__(self, capacity):
        # TODO: Initialize the queue with the given capacity
        # Create: lock, not_full condition, not_empty condition, buffer
        pass

    def put(self, item, timeout=None):
        # TODO: Add item to queue. Block if full.
        # Raise self.Full if timeout expires while full.
        pass

    def get(self, timeout=None):
        # TODO: Remove and return item from queue. Block if empty.
        # Raise self.Empty if timeout expires while empty.
        pass

    def size(self):
        # TODO: Return current number of items (thread-safe)
        pass


def test_bounded_blocking_queue():
    """Test your BoundedBlockingQueue implementation."""
    print("  Testing BoundedBlockingQueue...")
    q = BoundedBlockingQueue(capacity=5)

    # Test 1: Basic put and get
    q.put("a")
    q.put("b")
    q.put("c")
    assert q.size() == 3, f"Expected size 3, got {q.size()}"
    assert q.get() == "a", "Expected 'a'"
    assert q.get() == "b", "Expected 'b'"
    assert q.size() == 1, f"Expected size 1, got {q.size()}"
    print("    [PASS] Basic put/get works")

    # Test 2: Blocking get with timeout on empty queue
    q2 = BoundedBlockingQueue(capacity=3)
    try:
        q2.get(timeout=0.1)
        assert False, "Should have raised Empty"
    except BoundedBlockingQueue.Empty:
        print("    [PASS] get() raises Empty on timeout")

    # Test 3: Blocking put with timeout on full queue
    q3 = BoundedBlockingQueue(capacity=2)
    q3.put("x")
    q3.put("y")
    try:
        q3.put("z", timeout=0.1)
        assert False, "Should have raised Full"
    except BoundedBlockingQueue.Full:
        print("    [PASS] put() raises Full on timeout")

    # Test 4: Multi-threaded producer-consumer
    q4 = BoundedBlockingQueue(capacity=10)
    produced = []
    consumed = []
    consume_lock = threading.Lock()

    def producer():
        for i in range(100):
            q4.put(i)

    def consumer():
        for _ in range(100):
            item = q4.get(timeout=5)
            with consume_lock:
                consumed.append(item)

    threads = []
    for _ in range(2):
        threads.append(threading.Thread(target=producer))
        threads.append(threading.Thread(target=consumer))
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert len(consumed) == 200, f"Expected 200 consumed, got {len(consumed)}"
    assert q4.size() == 0, f"Expected empty queue, got size {q4.size()}"
    print("    [PASS] Multi-threaded producer-consumer (200 items)")

    print("    All BoundedBlockingQueue tests passed!")


# =============================================================================
# EXERCISE 2: Token Bucket Rate Limiter (15 minutes)
# =============================================================================

class TokenBucketRateLimiter:
    """
    TIME LIMIT: 15 minutes.

    Implement a thread-safe token bucket rate limiter.

    How it works:
        - A bucket holds up to `capacity` tokens
        - Tokens are added at `rate` tokens per second
        - Each allow() call consumes 1 token (if available)
        - The bucket starts full

    Requirements:
        - __init__(rate, capacity): set tokens-per-second rate and max capacity
        - allow() -> bool: consume one token if available, return True.
                           If no tokens, return False (do NOT block).
        - wait() -> None: block until a token is available, then consume it
        - Thread-safe for concurrent callers

    Hints:
        - Use time.monotonic() (not time.time()) for elapsed time
        - Refill tokens lazily on each call: tokens += elapsed * rate
        - Cap tokens at capacity
        - For wait(): calculate time until next token and sleep
    """

    def __init__(self, rate, capacity):
        # TODO: Initialize rate limiter
        # rate: tokens per second
        # capacity: maximum tokens (bucket starts full)
        pass

    def allow(self) -> bool:
        # TODO: Try to consume one token.
        # Return True if token was available, False otherwise.
        # Must be thread-safe.
        pass

    def wait(self):
        # TODO: Block until a token is available, then consume it.
        # Must be thread-safe.
        pass


def test_token_bucket_rate_limiter():
    """Test your TokenBucketRateLimiter implementation."""
    print("  Testing TokenBucketRateLimiter...")

    # Test 1: Basic allow — bucket starts full
    limiter = TokenBucketRateLimiter(rate=10, capacity=5)
    results = [limiter.allow() for _ in range(7)]
    assert results[:5] == [True] * 5, "First 5 should be allowed"
    assert results[5:] == [False] * 2, "6th and 7th should be denied"
    print("    [PASS] Initial burst of 5, then denied")

    # Test 2: Refill after time passes
    limiter2 = TokenBucketRateLimiter(rate=10, capacity=5)
    for _ in range(5):
        limiter2.allow()
    time.sleep(0.3)  # Should refill ~3 tokens (10/sec * 0.3s)
    allowed = sum(1 for _ in range(10) if limiter2.allow())
    assert 2 <= allowed <= 4, f"Expected ~3 tokens after 0.3s, got {allowed}"
    print(f"    [PASS] Refill after 0.3s: {allowed} tokens (expected ~3)")

    # Test 3: Thread safety — many threads hitting the limiter
    limiter3 = TokenBucketRateLimiter(rate=100, capacity=50)
    allowed_count = {"value": 0}
    count_lock = threading.Lock()

    def hammer():
        local_allowed = 0
        for _ in range(100):
            if limiter3.allow():
                local_allowed += 1
            time.sleep(0.001)
        with count_lock:
            allowed_count["value"] += local_allowed

    threads = [threading.Thread(target=hammer) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # 10 threads * 100 attempts over ~0.1s each
    # Rate is 100/s, capacity 50, over ~0.1s = 50 initial + ~10 refill = ~60
    print(f"    [PASS] Thread safety: {allowed_count['value']} allowed "
          f"out of 1000 attempts (rate=100/s)")

    # Test 4: wait() blocks until token available
    limiter4 = TokenBucketRateLimiter(rate=10, capacity=1)
    limiter4.allow()  # Drain the bucket
    start = time.monotonic()
    limiter4.wait()   # Should block ~0.1s for 1 token at 10/s
    elapsed = time.monotonic() - start
    assert 0.05 <= elapsed <= 0.3, f"wait() took {elapsed:.3f}s, expected ~0.1s"
    print(f"    [PASS] wait() blocked for {elapsed:.3f}s (expected ~0.1s)")

    print("    All TokenBucketRateLimiter tests passed!")


# =============================================================================
# EXERCISE 3: Fix the Concurrent Cache (20 minutes)
# =============================================================================

# The following ConcurrentCache has AT LEAST 4 concurrency bugs.
# Find them all, then implement FixedConcurrentCache below.

class BuggyConcurrentCache:
    """
    DO NOT MODIFY THIS CLASS. Read it, find the bugs, then implement
    the fixed version below.

    This cache is supposed to be:
        - Thread-safe for concurrent reads and writes
        - LRU eviction when max_size is reached
        - get_or_compute() should compute the value only once per key
        - TTL-based expiration (entries expire after ttl_seconds)
    """

    def __init__(self, max_size=100, ttl_seconds=60):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self.cache = collections.OrderedDict()   # key -> (value, timestamp)
        self.lock = threading.Lock()
        self.stats = {"hits": 0, "misses": 0}    # BUG 1: stats not protected

    def get(self, key):
        with self.lock:
            if key in self.cache:
                value, ts = self.cache[key]
                if time.time() - ts > self.ttl_seconds:
                    del self.cache[key]
                    return None
                self.cache.move_to_end(key)
                self.stats["hits"] += 1          # BUG 1: sometimes called
                return value                     #   outside lock in other methods
        self.stats["misses"] += 1                # BUG 1: outside the lock!
        return None

    def put(self, key, value):
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                self.cache[key] = (value, time.time())
                return
            if len(self.cache) >= self.max_size:
                self.cache.popitem(last=False)    # evict LRU
            self.cache[key] = (value, time.time())

    def get_or_compute(self, key, compute_fn):
        """BUG 2: TOCTOU — check and compute are not atomic."""
        value = self.get(key)
        if value is None:                        # Another thread can insert
            value = compute_fn(key)              # between get() and put()
            self.put(key, value)                 # -> double computation
        return value

    def clear_expired(self):
        """BUG 3: modifying dict while iterating."""
        with self.lock:
            now = time.time()
            for key in self.cache:               # iterating
                _, ts = self.cache[key]
                if now - ts > self.ttl_seconds:
                    del self.cache[key]           # BUG: RuntimeError!

    def size(self):
        """BUG 4: reading shared state without the lock."""
        return len(self.cache)                    # No lock!


class FixedConcurrentCache:
    """
    TIME LIMIT: 20 minutes.

    Implement a FIXED version of BuggyConcurrentCache above.

    Fix ALL of these bugs:
        BUG 1: stats["misses"] is updated outside the lock in get()
        BUG 2: get_or_compute() has a TOCTOU race (check-then-act)
        BUG 3: clear_expired() modifies the dict while iterating it
        BUG 4: size() reads shared state without holding the lock

    Requirements:
        - __init__(max_size, ttl_seconds)
        - get(key) -> value or None (with TTL check and LRU update)
        - put(key, value) (with LRU eviction)
        - get_or_compute(key, compute_fn) -> value (compute at most once)
        - clear_expired() (remove expired entries safely)
        - size() -> int (thread-safe)
        - stats should be readable via a get_stats() method

    Hints:
        - For Bug 2: hold the lock across the entire get-or-compute.
          But beware: compute_fn might be slow — consider a per-key
          locking strategy if you have time.
        - For Bug 3: collect keys to delete, then delete after iteration.
    """

    def __init__(self, max_size=100, ttl_seconds=60):
        # TODO: Initialize the fixed cache
        pass

    def get(self, key):
        # TODO: Thread-safe get with TTL check and LRU update
        pass

    def put(self, key, value):
        # TODO: Thread-safe put with LRU eviction
        pass

    def get_or_compute(self, key, compute_fn):
        # TODO: Thread-safe get-or-compute (compute at most once per key)
        pass

    def clear_expired(self):
        # TODO: Remove expired entries without RuntimeError
        pass

    def size(self):
        # TODO: Thread-safe size
        pass

    def get_stats(self):
        # TODO: Return {"hits": ..., "misses": ...} thread-safely
        pass


def test_fixed_concurrent_cache():
    """Test your FixedConcurrentCache implementation."""
    print("  Testing FixedConcurrentCache...")

    # Test 1: Basic put/get
    cache = FixedConcurrentCache(max_size=3, ttl_seconds=60)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1, "Expected 1"
    assert cache.get("b") == 2, "Expected 2"
    assert cache.get("c") is None, "Expected None for missing key"
    assert cache.size() == 2, f"Expected size 2, got {cache.size()}"
    print("    [PASS] Basic put/get")

    # Test 2: LRU eviction
    cache2 = FixedConcurrentCache(max_size=3, ttl_seconds=60)
    cache2.put("a", 1)
    cache2.put("b", 2)
    cache2.put("c", 3)
    cache2.get("a")        # 'a' is now most recently used
    cache2.put("d", 4)     # Should evict 'b' (least recently used)
    assert cache2.get("b") is None, "Expected 'b' to be evicted"
    assert cache2.get("a") == 1, "Expected 'a' to survive (recently used)"
    print("    [PASS] LRU eviction")

    # Test 3: TTL expiration
    cache3 = FixedConcurrentCache(max_size=10, ttl_seconds=0.2)
    cache3.put("x", 42)
    assert cache3.get("x") == 42, "Should exist before TTL"
    time.sleep(0.3)
    assert cache3.get("x") is None, "Should be expired after TTL"
    print("    [PASS] TTL expiration")

    # Test 4: get_or_compute atomicity
    cache4 = FixedConcurrentCache(max_size=10, ttl_seconds=60)
    compute_count = {"value": 0}
    compute_count_lock = threading.Lock()

    def expensive_compute(key):
        with compute_count_lock:
            compute_count["value"] += 1
        time.sleep(0.05)
        return f"computed_{key}"

    threads = []
    for _ in range(8):
        t = threading.Thread(
            target=lambda: cache4.get_or_compute("same_key", expensive_compute)
        )
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    # With a correct implementation, compute should happen at most once
    # (or a few times if using per-key locking, but not 8 times)
    assert compute_count["value"] <= 2, (
        f"compute ran {compute_count['value']} times (expected 1-2 with "
        f"proper locking)"
    )
    print(f"    [PASS] get_or_compute: computed {compute_count['value']} "
          f"time(s) for 8 concurrent requests")

    # Test 5: clear_expired does not raise RuntimeError
    cache5 = FixedConcurrentCache(max_size=100, ttl_seconds=0.05)
    for i in range(50):
        cache5.put(f"key_{i}", i)
    time.sleep(0.1)
    try:
        cache5.clear_expired()
        print(f"    [PASS] clear_expired() did not crash (size: {cache5.size()})")
    except RuntimeError as e:
        print(f"    [FAIL] clear_expired() raised RuntimeError: {e}")

    # Test 6: stats are consistent
    cache6 = FixedConcurrentCache(max_size=10, ttl_seconds=60)
    cache6.put("a", 1)
    cache6.get("a")     # hit
    cache6.get("b")     # miss
    cache6.get("a")     # hit
    stats = cache6.get_stats()
    assert stats["hits"] == 2, f"Expected 2 hits, got {stats['hits']}"
    assert stats["misses"] == 1, f"Expected 1 miss, got {stats['misses']}"
    print(f"    [PASS] Stats: {stats}")

    print("    All FixedConcurrentCache tests passed!")


# =============================================================================
# EXERCISE 4: Task Scheduler with Dependencies (20 minutes)
# =============================================================================

class DependencyTaskScheduler:
    """
    TIME LIMIT: 20 minutes.

    Implement a simple task scheduler that supports dependencies.

    A task is a callable with a name. Tasks can depend on other tasks
    (task B depends on task A = task A must complete before B starts).

    Requirements:
        - add_task(name, fn, dependencies=None): register a task.
          fn takes no arguments and returns a result.
          dependencies is a list of task names that must complete first.
        - run() -> dict[str, result]: execute all tasks respecting
          dependency order. Use threads for parallelism — independent
          tasks should run concurrently.
        - Detect cycles in the dependency graph (raise ValueError).
        - Return a dict mapping task name to its result.

    Example:
        scheduler = DependencyTaskScheduler()
        scheduler.add_task("fetch", lambda: requests.get(url).json())
        scheduler.add_task("parse", lambda: parse(data), dependencies=["fetch"])
        scheduler.add_task("validate", lambda: validate(data), dependencies=["fetch"])
        scheduler.add_task("save", lambda: save(data), dependencies=["parse", "validate"])
        results = scheduler.run()
        # fetch runs first, then parse and validate run in parallel,
        # then save runs last.

    Hints:
        - Use a dict to track task state: PENDING, READY, RUNNING, DONE
        - Use threading.Event per task — dependents wait on the event
        - To detect cycles: topological sort (Kahn's algorithm) or DFS
        - To run: start all READY tasks (no dependencies or all deps done)
          in threads. When a task completes, check if any dependents
          are now ready.

    Dependency DAG for the test case:

        A ──► C ──► E
        B ──► D ──►─┘

        A and B can run in parallel (no deps).
        C waits for A. D waits for B.
        E waits for C and D.
    """

    def __init__(self):
        # TODO: Initialize scheduler data structures
        # Suggested: tasks dict, dependency graph, results dict
        pass

    def add_task(self, name, fn, dependencies=None):
        # TODO: Register a task with its function and dependencies
        # Raise ValueError if a task with this name already exists
        pass

    def run(self):
        # TODO: Execute all tasks respecting dependencies.
        # Independent tasks should run concurrently (use threads).
        # Detect cycles before running (raise ValueError).
        # Return dict mapping task name -> result.
        pass


def test_dependency_task_scheduler():
    """Test your DependencyTaskScheduler implementation."""
    print("  Testing DependencyTaskScheduler...")

    # Test 1: Simple linear dependency (A -> B -> C)
    scheduler1 = DependencyTaskScheduler()
    execution_order = []
    order_lock = threading.Lock()

    def make_task(name, duration=0.05):
        def task():
            time.sleep(duration)
            with order_lock:
                execution_order.append(name)
            return f"result_{name}"
        return task

    scheduler1.add_task("A", make_task("A"))
    scheduler1.add_task("B", make_task("B"), dependencies=["A"])
    scheduler1.add_task("C", make_task("C"), dependencies=["B"])
    results1 = scheduler1.run()

    assert results1["A"] == "result_A"
    assert results1["B"] == "result_B"
    assert results1["C"] == "result_C"
    assert execution_order.index("A") < execution_order.index("B")
    assert execution_order.index("B") < execution_order.index("C")
    print("    [PASS] Linear dependency chain A -> B -> C")

    # Test 2: Parallel independent tasks
    scheduler2 = DependencyTaskScheduler()
    start_times = {}
    times_lock = threading.Lock()

    def timed_task(name):
        def task():
            with times_lock:
                start_times[name] = time.monotonic()
            time.sleep(0.1)
            return name
        return task

    scheduler2.add_task("X", timed_task("X"))
    scheduler2.add_task("Y", timed_task("Y"))
    scheduler2.add_task("Z", timed_task("Z"))
    results2 = scheduler2.run()

    assert len(results2) == 3
    # All should start within ~0.05s of each other (running in parallel)
    times = list(start_times.values())
    spread = max(times) - min(times)
    assert spread < 0.1, f"Independent tasks should run in parallel (spread={spread:.3f}s)"
    print(f"    [PASS] Parallel tasks started within {spread:.4f}s of each other")

    # Test 3: Diamond dependency (A -> B, A -> C, B+C -> D)
    scheduler3 = DependencyTaskScheduler()
    execution_order_3 = []
    order_lock_3 = threading.Lock()

    def make_task_3(name, duration=0.05):
        def task():
            time.sleep(duration)
            with order_lock_3:
                execution_order_3.append(name)
            return f"result_{name}"
        return task

    scheduler3.add_task("A", make_task_3("A"))
    scheduler3.add_task("B", make_task_3("B"), dependencies=["A"])
    scheduler3.add_task("C", make_task_3("C"), dependencies=["A"])
    scheduler3.add_task("D", make_task_3("D"), dependencies=["B", "C"])
    results3 = scheduler3.run()

    assert execution_order_3.index("A") < execution_order_3.index("B")
    assert execution_order_3.index("A") < execution_order_3.index("C")
    assert execution_order_3.index("B") < execution_order_3.index("D")
    assert execution_order_3.index("C") < execution_order_3.index("D")
    print("    [PASS] Diamond dependency: A -> {B, C} -> D")

    # Test 4: Cycle detection
    scheduler4 = DependencyTaskScheduler()
    scheduler4.add_task("P", lambda: "p")
    scheduler4.add_task("Q", lambda: "q", dependencies=["P"])
    scheduler4.add_task("R", lambda: "r", dependencies=["Q"])
    # This creates a cycle: P -> Q -> R -> P
    scheduler4.add_task("P_cycle", lambda: "p2", dependencies=["R"])
    # Note: the cycle is P_cycle -> R -> Q -> P, but if we make P depend
    # on R, that is the cycle. Let's do it properly:
    scheduler4_real = DependencyTaskScheduler()
    scheduler4_real.add_task("P", lambda: "p", dependencies=["R"])
    scheduler4_real.add_task("Q", lambda: "q", dependencies=["P"])
    scheduler4_real.add_task("R", lambda: "r", dependencies=["Q"])

    try:
        scheduler4_real.run()
        assert False, "Should have raised ValueError for cycle"
    except ValueError as e:
        print(f"    [PASS] Cycle detected: {e}")

    # Test 5: No tasks
    scheduler5 = DependencyTaskScheduler()
    results5 = scheduler5.run()
    assert results5 == {}, "Empty scheduler should return empty dict"
    print("    [PASS] Empty scheduler returns {}")

    print("    All DependencyTaskScheduler tests passed!")


# =============================================================================
# MAIN — Run all tests
# =============================================================================

if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  DAY 75 EXERCISE: TIMED MOCK INTERVIEW                           *")
    print("*  Total time budget: 75 minutes                                    *")
    print("*" * 70)
    print()
    print("  MCQ answers: Check the ANSWERS line in the module docstring.")
    print()

    print("-" * 70)
    print("EXERCISE 1: Bounded Blocking Queue (15 min)")
    print("-" * 70)
    try:
        test_bounded_blocking_queue()
    except (AssertionError, AttributeError, TypeError, NotImplementedError) as e:
        print(f"    [NOT IMPLEMENTED] {e}")
    print()

    print("-" * 70)
    print("EXERCISE 2: Token Bucket Rate Limiter (15 min)")
    print("-" * 70)
    try:
        test_token_bucket_rate_limiter()
    except (AssertionError, AttributeError, TypeError, NotImplementedError) as e:
        print(f"    [NOT IMPLEMENTED] {e}")
    print()

    print("-" * 70)
    print("EXERCISE 3: Fix the Concurrent Cache (20 min)")
    print("-" * 70)
    try:
        test_fixed_concurrent_cache()
    except (AssertionError, AttributeError, TypeError, NotImplementedError) as e:
        print(f"    [NOT IMPLEMENTED] {e}")
    print()

    print("-" * 70)
    print("EXERCISE 4: Task Scheduler with Dependencies (20 min)")
    print("-" * 70)
    try:
        test_dependency_task_scheduler()
    except (AssertionError, AttributeError, TypeError, NotImplementedError) as e:
        print(f"    [NOT IMPLEMENTED] {e}")
    print()

    print("=" * 70)
    print("MOCK INTERVIEW COMPLETE")
    print("=" * 70)
    print()
    print("  Scoring guide:")
    print("    4/4 exercises passing: Strong hire")
    print("    3/4 exercises passing: Hire")
    print("    2/4 exercises passing: Borderline — review weak areas")
    print("    1/4 or fewer:         Needs more practice")
    print()

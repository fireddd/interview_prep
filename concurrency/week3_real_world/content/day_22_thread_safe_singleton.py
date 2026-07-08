"""
Day 22: Thread-Safe Singleton
==============================

Topics Covered:
    1. Singleton pattern and why concurrency breaks naive implementations
    2. Race conditions in unsynchronized singleton creation
    3. Lock-based singleton, double-checked locking, metaclass approach

Theory:
    A Singleton ensures exactly ONE instance of a class exists. The naive
    check-then-create pattern breaks under concurrency: two threads can both
    pass the None check before either creates the instance.

    Lock fix: wrap get_instance with a Lock. Correct but every call pays
    lock overhead even after the instance exists.

    Double-Checked Locking (DCL): check once without the lock (fast path),
    then lock and check again. After creation the first check short-circuits.
    CPython's GIL makes the outer attribute read atomic.

    Metaclass: intercept __call__ with DCL inside. Classes using the
    metaclass become singletons automatically -- no get_instance() needed.

    INTERVIEW: "How do you implement a thread-safe singleton?" → Use
    double-checked locking: first check if the instance exists without the
    lock (fast path for the common case), then acquire the lock and check
    again before creating. This avoids lock overhead on every access while
    still preventing duplicate creation under concurrent first calls.

    INTERVIEW: "What is double-checked locking and why does it work in
    Python?" → The outer check reads a shared attribute without the lock; the
    inner check re-verifies under the lock before creating. In CPython the GIL
    makes the outer attribute read atomic (no torn pointer), so the fast path
    is safe. After the instance is set, all subsequent calls skip the lock
    entirely.
"""

import threading
import time


# =============================================================================
# DEMO 1: Broken Singleton (Race Condition)
# =============================================================================

def demo_broken_singleton():
    """Show how concurrent access creates multiple instances."""
    print("=" * 60)
    print("DEMO 1: BROKEN SINGLETON -- RACE CONDITION")
    print("=" * 60)

    class BrokenSingleton:
        _instance = None

        def __init__(self):
            time.sleep(0.01)  # Widen the race window
            self.creation_time = time.perf_counter()

        @classmethod
        def get_instance(cls):
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    instances = []
    barrier = threading.Barrier(8)

    def worker():
        barrier.wait()
        instance = BrokenSingleton.get_instance()
        instances.append(id(instance))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    unique_ids = set(instances)
    print(f"    Threads launched : 8")
    print(f"    Unique instances : {len(unique_ids)}")
    if len(unique_ids) > 1:
        print("    RESULT: RACE CONDITION -- multiple instances created!")
    else:
        print("    RESULT: Got lucky this run, but the code is still unsafe.")
    print()


# =============================================================================
# DEMO 2: Lock-Based Singleton
# =============================================================================

def demo_lock_singleton():
    """Fix the singleton with a Lock around instance creation."""
    print("=" * 60)
    print("DEMO 2: LOCK-BASED SINGLETON")
    print("=" * 60)

    class LockSingleton:
        _instance = None
        _lock = threading.Lock()

        def __init__(self):
            time.sleep(0.01)
            self.value = 0

        @classmethod
        def get_instance(cls):
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
                return cls._instance

    instances = []
    barrier = threading.Barrier(10)

    def worker():
        barrier.wait()
        instance = LockSingleton.get_instance()
        instances.append(id(instance))

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    unique_ids = set(instances)
    status = "OK" if len(unique_ids) == 1 else "FAIL"
    print(f"    Threads launched : 10")
    print(f"    Unique instances : {len(unique_ids)}  [{status}]")

    # Measure lock overhead on subsequent calls
    start = time.perf_counter()
    for _ in range(100_000):
        LockSingleton.get_instance()
    elapsed = time.perf_counter() - start
    print(f"    100k get_instance calls: {elapsed:.4f}s (lock acquired every time)")
    print()


# =============================================================================
# DEMO 3: Double-Checked Locking
# =============================================================================

def demo_double_checked_locking():
    """Optimized pattern: skip the lock once the instance exists."""
    print("=" * 60)
    print("DEMO 3: DOUBLE-CHECKED LOCKING")
    print("=" * 60)

    class DCLSingleton:
        _instance = None
        _lock = threading.Lock()

        def __init__(self):
            time.sleep(0.01)
            self.value = 0

        @classmethod
        def get_instance(cls):
            if cls._instance is None:           # First check (no lock)
                with cls._lock:
                    if cls._instance is None:   # Second check (under lock)
                        cls._instance = cls()
            return cls._instance

    instances = []
    barrier = threading.Barrier(10)

    def worker():
        barrier.wait()
        instance = DCLSingleton.get_instance()
        instances.append(id(instance))

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    unique_ids = set(instances)
    status = "OK" if len(unique_ids) == 1 else "FAIL"
    print(f"    Threads launched : 10")
    print(f"    Unique instances : {len(unique_ids)}  [{status}]")

    # Performance: lock is bypassed after creation
    start = time.perf_counter()
    for _ in range(100_000):
        DCLSingleton.get_instance()
    elapsed = time.perf_counter() - start
    print(f"    100k get_instance calls: {elapsed:.4f}s (lock bypassed after init)")

    # Baseline comparison
    dummy = DCLSingleton.get_instance()
    start = time.perf_counter()
    for _ in range(100_000):
        _ = dummy
    baseline = time.perf_counter() - start
    print(f"    100k attribute reads:    {baseline:.4f}s (baseline)")
    print()


# =============================================================================
# DEMO 4: Metaclass-Based Singleton
# =============================================================================

def demo_metaclass_singleton():
    """Thread-safe singleton via metaclass -- most Pythonic approach."""
    print("=" * 60)
    print("DEMO 4: METACLASS SINGLETON")
    print("=" * 60)

    class SingletonMeta(type):
        """Metaclass enforcing singleton with double-checked locking."""
        _instances = {}
        _lock = threading.Lock()

        def __call__(cls, *args, **kwargs):
            if cls not in cls._instances:
                with cls._lock:
                    if cls not in cls._instances:
                        instance = super().__call__(*args, **kwargs)
                        cls._instances[cls] = instance
            return cls._instances[cls]

    class DatabasePool(metaclass=SingletonMeta):
        def __init__(self):
            time.sleep(0.01)
            self.pool_id = id(self)

    class ConfigManager(metaclass=SingletonMeta):
        def __init__(self):
            self.settings = {"debug": False}

    # Stress test with two singleton classes simultaneously
    db_instances = []
    cfg_instances = []
    barrier = threading.Barrier(16)

    def db_worker():
        barrier.wait()
        db_instances.append(id(DatabasePool()))

    def cfg_worker():
        barrier.wait()
        cfg_instances.append(id(ConfigManager()))

    threads = []
    for _ in range(8):
        threads.append(threading.Thread(target=db_worker))
        threads.append(threading.Thread(target=cfg_worker))
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    db_unique = set(db_instances)
    cfg_unique = set(cfg_instances)
    db_status = "OK" if len(db_unique) == 1 else "FAIL"
    cfg_status = "OK" if len(cfg_unique) == 1 else "FAIL"

    print(f"    DatabasePool  -- 8 threads, {len(db_unique)} instance(s)  [{db_status}]")
    print(f"    ConfigManager -- 8 threads, {len(cfg_unique)} instance(s) [{cfg_status}]")

    # Two singletons are distinct from each other
    cross = "OK" if db_instances[0] != cfg_instances[0] else "FAIL"
    print(f"    Cross-class distinction: [{cross}]")

    # Transparent usage -- no get_instance() needed
    a = DatabasePool()
    b = DatabasePool()
    same = "OK" if a is b else "FAIL"
    print(f"    DatabasePool() is DatabasePool(): [{same}]")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 22: THREAD-SAFE SINGLETON")
    print("=" * 60 + "\n")

    demo_broken_singleton()
    demo_lock_singleton()
    demo_double_checked_locking()
    demo_metaclass_singleton()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. The naive singleton breaks under concurrency: two threads can
       both see _instance as None and create separate objects.

    2. A Lock around get_instance fixes the race but forces every call
       to acquire the lock, even after the instance exists.

    3. Double-checked locking checks once without the lock. If the
       instance exists it returns immediately. Only the first callers
       during creation enter the critical section.

    4. A metaclass intercepts __call__ with DCL inside. Classes using
       the metaclass become singletons automatically with zero
       boilerplate. Multiple classes share the metaclass independently.

    5. Prefer the metaclass approach for new code. It is Pythonic,
       clean, and hard to misuse.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Bacon, Pugh et al. — 'The Double-Checked Locking is Broken Declaration' —
#   why DCL is subtle and when it fails —
#   https://www.cs.umd.edu/~pugh/java/memoryModel/DoubleCheckedLocking.html
# - Python docs — Lock objects — the lock that serializes first-time instance
#   creation in a singleton —
#   https://docs.python.org/3/library/threading.html#lock-objects
# =============================================================================

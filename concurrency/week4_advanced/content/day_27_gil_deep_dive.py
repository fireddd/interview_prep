"""
Day 27: GIL Deep Dive
======================

Topics Covered:
    1. GIL Internals — what the GIL actually is at the C level
    2. sys.getswitchinterval / setswitchinterval mechanics
    3. GIL Release During I/O — why threading helps I/O-bound code
    4. dis Module Bytecodes — seeing where the GIL can switch
    5. Reference Counting — the fundamental reason the GIL exists
    6. PEP 703 — the road to a GIL-free (free-threaded) CPython

=============================================================================
1. GIL INTERNALS
=============================================================================

    The GIL is a boolean lock inside the CPython interpreter (ceval_gil.h).
    At any moment exactly ONE thread holds it and executes Python bytecodes.

    Simplified lifecycle:
        1. Thread wants to run Python code -> requests the GIL
        2. If free: thread acquires it and runs
        3. After running for `switch_interval` seconds (default 5 ms),
           the thread sets a `gil_drop_request` flag
        4. Holding thread sees the flag, releases GIL, signals a condition
           variable so a waiting thread can wake up
        5. Waiting thread acquires the GIL and runs

    ┌──────────────────────────────────────────────────┐
    │              CPython GIL Cycle                   │
    │                                                  │
    │   Thread A ──▶ [acquire GIL] ──▶ run bytecodes   │
    │                      5 ms expires                │
    │               [drop request flag set]            │
    │   Thread A ──▶ [release GIL] ──▶ wait            │
    │   Thread B ──▶ [acquire GIL] ──▶ run bytecodes   │
    └──────────────────────────────────────────────────┘

    Important: the GIL is released VOLUNTARILY during blocking I/O
    (socket read/write, file I/O, time.sleep, etc.), letting other
    threads run without waiting for the switch interval.

    INTERVIEW: "Explain the GIL" → The Global Interpreter Lock is a mutex
    in CPython that allows only one thread to execute Python bytecode at a
    time. It exists because Python's reference counting is not thread-safe --
    without it, two threads decrementing a refcount simultaneously could
    corrupt memory. The GIL is released during blocking I/O, which is why
    threading still helps I/O-bound workloads.

=============================================================================
2. sys.getswitchinterval / setswitchinterval
=============================================================================

    sys.getswitchinterval()  -> current interval in seconds (default 0.005)
    sys.setswitchinterval(s) -> set a new interval

    Smaller interval = more frequent thread switches = more overhead but
    fairer scheduling.  Larger interval = less overhead but threads may
    starve.

=============================================================================
3. GIL RELEASE DURING I/O
=============================================================================

    CPython releases the GIL around C-level blocking calls using the
    Py_BEGIN_ALLOW_THREADS / Py_END_ALLOW_THREADS macros.  This covers:
        - socket.recv / socket.send
        - file.read / file.write
        - time.sleep
        - many C-extension operations (NumPy matrix multiply, etc.)

    This is WHY multithreading is effective for I/O-bound Python programs
    even though only one thread runs Python bytecodes at a time.

=============================================================================
4. dis MODULE — BYTECODE INSPECTION
=============================================================================

    The `dis` module disassembles Python functions into CPython bytecodes.
    The GIL can be released between ANY two consecutive bytecodes, so a
    seemingly atomic statement like `counter += 1` is actually:

        LOAD_GLOBAL / LOAD_FAST   (read the current value)
        LOAD_CONST 1
        BINARY_ADD                (compute new value)
        STORE_GLOBAL / STORE_FAST (write back)

    A GIL switch between LOAD and STORE causes a lost update.

=============================================================================
5. REFERENCE COUNTING
=============================================================================

    Every Python object has a reference count (ob_refcnt in the C struct).
    When the count reaches zero, the object is freed immediately.

    Without the GIL, two threads could simultaneously decrement a refcount
    from 1 to 0, both free the object, and cause a double-free crash.
    The GIL serializes access so refcount operations are safe without
    per-object locking.

    sys.getrefcount(obj) returns the current refcount (adds +1 for the
    temporary reference passed to the function itself).

    INTERVIEW: "Does the GIL make Python thread-safe?" → No. The GIL makes
    individual bytecode operations atomic, but a Python statement like
    `counter += 1` compiles to multiple bytecodes (LOAD, ADD, STORE). A
    thread switch between LOAD and STORE causes a lost update. You still
    need explicit locks for compound operations.

=============================================================================
6. PEP 703 — FREE-THREADED CPYTHON
=============================================================================

    PEP 703 (accepted) introduces a build of CPython with the GIL removed.
    Key changes:
        - Biased reference counting (fast single-thread path, deferred
          for shared objects)
        - Per-object locking for dict, list, and other mutable containers
        - Immortal objects (small ints, True/False/None never freed)
        - Stop-the-world GC for cycle collection

    Status (as of CPython 3.13+):
        - Available as an experimental build flag: --disable-gil
        - Python 3.13t (free-threaded) ships alongside the default GIL build
        - Not yet the default; libraries need time to adapt

    You can check at runtime:
        import sys
        hasattr(sys, '_is_gil_enabled')   -> True on 3.13+
        sys._is_gil_enabled()             -> False if free-threaded build
"""

import threading
import time
import sys
import dis
import ctypes


# =============================================================================
# DEMO 1: Bytecode Inspection with dis
# =============================================================================

def demo_bytecode_inspection():
    """Use the dis module to show why 'counter += 1' is not atomic."""

    counter = 0

    def increment():
        nonlocal counter
        counter += 1

    def safe_append():
        items = []
        items.append(42)

    print("=" * 65)
    print("DEMO 1: BYTECODE INSPECTION — WHY counter += 1 IS NOT ATOMIC")
    print("=" * 65)

    print("\n  Disassembly of `counter += 1` (nonlocal):\n")
    dis.dis(increment)

    print("\n  Notice the multiple bytecodes: LOAD -> LOAD_CONST -> BINARY_OP")
    print("  -> STORE.  The GIL can release between any two of these,")
    print("  allowing another thread to read a stale value.\n")

    print("-" * 65)
    print("  Disassembly of `items.append(42)` (single bytecode call):\n")
    dis.dis(safe_append)

    print("\n  list.append is implemented in C and executes as a single")
    print("  bytecode (CALL). It is effectively atomic under the GIL,")
    print("  though you should not rely on this for correctness.\n")


# =============================================================================
# DEMO 2: I/O-bound vs CPU-bound Threading Benchmark
# =============================================================================

def demo_io_vs_cpu_bound():
    """Show that threads help I/O-bound work but not CPU-bound work."""

    ITERATIONS = 5_000_000

    # --- CPU-bound task ---
    def cpu_work():
        total = 0
        for i in range(ITERATIONS):
            total += i * i
        return total

    # --- I/O-bound task (simulated with sleep) ---
    def io_work(duration=0.15):
        time.sleep(duration)

    print("=" * 65)
    print("DEMO 2: I/O-BOUND vs CPU-BOUND THREADING BENCHMARK")
    print("=" * 65)

    # CPU-bound: sequential
    start = time.perf_counter()
    cpu_work()
    cpu_work()
    cpu_sequential = time.perf_counter() - start

    # CPU-bound: threaded
    start = time.perf_counter()
    t1 = threading.Thread(target=cpu_work)
    t2 = threading.Thread(target=cpu_work)
    t1.start(); t2.start()
    t1.join(); t2.join()
    cpu_threaded = time.perf_counter() - start

    print(f"\n  CPU-bound ({ITERATIONS:,} iterations x2):")
    print(f"    Sequential: {cpu_sequential:.3f}s")
    print(f"    Threaded:   {cpu_threaded:.3f}s")
    print(f"    Speedup:    {cpu_sequential / cpu_threaded:.2f}x")
    print(f"    -> Threads do NOT help (GIL prevents parallelism)")

    # I/O-bound: sequential
    start = time.perf_counter()
    io_work()
    io_work()
    io_sequential = time.perf_counter() - start

    # I/O-bound: threaded
    start = time.perf_counter()
    t1 = threading.Thread(target=io_work)
    t2 = threading.Thread(target=io_work)
    t1.start(); t2.start()
    t1.join(); t2.join()
    io_threaded = time.perf_counter() - start

    print(f"\n  I/O-bound (0.15s sleep x2):")
    print(f"    Sequential: {io_sequential:.3f}s")
    print(f"    Threaded:   {io_threaded:.3f}s")
    print(f"    Speedup:    {io_sequential / io_threaded:.2f}x")
    print(f"    -> Threads DO help (GIL released during I/O)")
    print()


# =============================================================================
# DEMO 3: Varying the Switch Interval
# =============================================================================

def demo_switch_interval():
    """Show how switch interval affects race condition severity."""

    THREADS = 4
    INCREMENTS = 200_000

    def run_race(interval):
        """Run a shared counter race with the given switch interval."""
        original = sys.getswitchinterval()
        sys.setswitchinterval(interval)

        counter = {"value": 0}

        def increment():
            for _ in range(INCREMENTS):
                counter["value"] += 1

        threads = [threading.Thread(target=increment) for _ in range(THREADS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        sys.setswitchinterval(original)  # always restore
        return counter["value"]

    print("=" * 65)
    print("DEMO 3: VARYING THE GIL SWITCH INTERVAL")
    print("=" * 65)

    expected = THREADS * INCREMENTS
    intervals = [0.0001, 0.001, 0.005, 0.05, 0.1]

    print(f"\n  Expected count: {expected:,}")
    print(f"  {THREADS} threads x {INCREMENTS:,} increments each\n")
    print(f"  {'Interval':>12s}  {'Actual':>12s}  {'Lost':>10s}  {'Loss %':>8s}")
    print(f"  {'-'*12}  {'-'*12}  {'-'*10}  {'-'*8}")

    for interval in intervals:
        actual = run_race(interval)
        lost = expected - actual
        pct = (lost / expected) * 100
        print(f"  {interval:>12.4f}s  {actual:>12,}  {lost:>10,}  {pct:>7.2f}%")

    print(f"\n  Current interval: {sys.getswitchinterval()}s (restored)")
    print("  Smaller intervals -> more context switches -> more lost updates")
    print("  This is NOT a tuning knob for correctness — use locks!\n")


# =============================================================================
# DEMO 4: Reference Counting — Why the GIL Exists
# =============================================================================

def demo_reference_counting():
    """Demonstrate Python's reference counting mechanism."""

    print("=" * 65)
    print("DEMO 4: REFERENCE COUNTING — WHY THE GIL EXISTS")
    print("=" * 65)

    # Basic refcount
    a = [1, 2, 3]
    rc_base = sys.getrefcount(a)  # +1 for the getrefcount argument itself
    print(f"\n  a = [1, 2, 3]")
    print(f"  sys.getrefcount(a) = {rc_base}  (includes +1 for the call arg)")

    b = a  # new reference
    rc_alias = sys.getrefcount(a)
    print(f"\n  b = a")
    print(f"  sys.getrefcount(a) = {rc_alias}  (one more reference)")

    c = [a, a, a]  # three more references inside the list
    rc_list = sys.getrefcount(a)
    print(f"\n  c = [a, a, a]")
    print(f"  sys.getrefcount(a) = {rc_list}  (three more from the list)")

    del b, c
    rc_after = sys.getrefcount(a)
    print(f"\n  del b, c")
    print(f"  sys.getrefcount(a) = {rc_after}  (back to base)")

    # Small integers are cached (immortal in 3.12+)
    x = 42
    rc_int = sys.getrefcount(x)
    print(f"\n  x = 42")
    print(f"  sys.getrefcount(42) = {rc_int}  (high — small ints are cached/shared)")

    # Why GIL matters for refcounting
    print(f"""
  WHY THIS MATTERS FOR THE GIL:

    Every assignment, function call, and container operation modifies
    reference counts.  In C, the refcount update is:

        obj->ob_refcnt++    // Py_INCREF
        obj->ob_refcnt--    // Py_DECREF

    Without the GIL, two threads doing Py_DECREF simultaneously on a
    refcount of 2 could BOTH read 2, both write 1, leaking the object.
    Or worse: both read 1, both write 0, both free it -> double free.

    The GIL serializes all bytecode execution, making these refcount
    operations safe without expensive per-object atomic operations.

    PEP 703 replaces this with biased reference counting: the owning
    thread uses fast non-atomic operations; other threads use deferred
    refcounting via a queue, processed during stop-the-world pauses.
    """)

    # Check for free-threaded build
    if hasattr(sys, '_is_gil_enabled'):
        gil_status = sys._is_gil_enabled()
        print(f"  Free-threaded check: sys._is_gil_enabled() = {gil_status}")
        if not gil_status:
            print("  You are running a free-threaded (no-GIL) build!")
        else:
            print("  GIL is enabled (standard build, but 3.13+ aware).")
    else:
        print(f"  Python {sys.version.split()[0]} — no free-threaded support yet.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  DAY 27: GIL DEEP DIVE")
    print("=" * 65 + "\n")

    demo_bytecode_inspection()
    demo_io_vs_cpu_bound()
    demo_switch_interval()
    demo_reference_counting()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. The GIL is a single mutex inside CPython that allows only one
       thread to execute Python bytecodes at a time.  It exists primarily
       to protect reference counting from race conditions.

    2. Use `dis.dis()` to see that simple operations like `x += 1` compile
       to multiple bytecodes.  The GIL can release between any two of them,
       causing race conditions in YOUR code.

    3. The GIL is released during blocking I/O (sleep, network, disk).
       This is why threading DOES speed up I/O-bound programs.

    4. sys.getswitchinterval() defaults to 5 ms.  Changing it affects
       scheduling fairness and overhead, NOT correctness — always use
       proper synchronization (locks, queues, etc.).

    5. Every Python object has a reference count.  Without the GIL,
       concurrent refcount updates would require per-object locks or
       atomic operations — expensive for single-threaded performance.

    6. PEP 703 introduces free-threaded CPython (3.13t+) with biased
       reference counting and per-object locks, removing the GIL while
       keeping single-threaded performance close to the default build.

    Tomorrow: Thread-local storage and concurrent data structures.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python Wiki: GlobalInterpreterLock — what the GIL actually is and why
#   refcounting forces it
#   https://wiki.python.org/moin/GlobalInterpreterLock
# - PEP 703 — making the GIL optional -- the free-threaded CPython plan
#   https://peps.python.org/pep-0703/
# - David Beazley — "Understanding the Python GIL" -- switching and contention
#   https://www.dabeaz.com/GIL/
# - Python docs: sys.setswitchinterval — tuning the interpreter thread-switch
#   interval
#   https://docs.python.org/3/library/sys.html#sys.setswitchinterval
# =============================================================================

"""
Day 32: Deadlock Detection
==========================

A deadlock occurs when two or more threads are each waiting for a resource
held by another thread in the group, forming a circular dependency. None of
them can make progress. Detecting deadlocks -- rather than merely preventing
them -- is a critical skill for debugging concurrent programs.

1) WAIT-FOR GRAPH
   --------------
   The classic model for reasoning about deadlocks is the wait-for graph:
     - Each thread is a NODE in a directed graph.
     - An EDGE from thread A to thread B means "A is waiting for a resource
       that B currently holds."
   A deadlock exists if and only if this graph contains a CYCLE. If thread A
   waits for B, B waits for C, and C waits for A, all three are deadlocked.

    INTERVIEW: "How do you detect a deadlock at runtime?" → Build a wait-for
    graph where threads are nodes and edges represent 'thread A is waiting
    for a resource held by thread B.' A cycle in this graph means deadlock.
    Use DFS with a three-color marking (unvisited, in-progress, visited) --
    encountering an in-progress node means you found a cycle. Time complexity
    is O(V + E).

2) CYCLE DETECTION (DFS)
   ----------------------
   To find cycles in a wait-for graph, we use depth-first search (DFS):
     - Maintain three sets: unvisited, in-progress (on the current DFS path),
       and fully visited.
     - When we encounter a node already in the in-progress set, we have found
       a cycle -- that cycle is a deadlock.
   Time complexity: O(V + E) where V = threads, E = wait-for edges.

3) TIMEOUT-BASED DETECTION
   ------------------------
   A pragmatic alternative: try to acquire every lock with a timeout. If
   acquire() does not succeed within the deadline, assume the thread is
   potentially deadlocked. This does not prove a cycle exists, but it is
   simple, language-portable, and catches most real deadlocks.

   Python's Lock.acquire(timeout=...) returns False on timeout rather than
   blocking forever, giving us a clean detection signal.

    INTERVIEW: "How do you prevent deadlocks?" → Four strategies: (1) always
    acquire locks in a consistent global order, (2) use timeout-based
    acquisition (Lock.acquire(timeout=N)) and back off on failure, (3) use a
    single coarse-grained lock instead of multiple fine-grained ones, (4)
    prefer lock-free designs (queues, actors) that eliminate the possibility
    structurally.

4) PROGRAMMATIC DETECTION (DEADLOCK DETECTOR CLASS)
   -------------------------------------------------
   We can build a runtime monitor that:
     a) Tracks which thread holds which lock (on acquire).
     b) Records which thread is waiting for which lock (before acquire).
     c) After every wait, rebuilds the wait-for graph and runs cycle
        detection.
   If a cycle is found, the detector can log it, raise an exception, or
   forcibly break the deadlock by releasing one of the locks.
"""

import threading
import time
from collections import defaultdict


# ---------------------------------------------------------------------------
# Demo 1: Build and visualize a wait-for graph
# ---------------------------------------------------------------------------

class WaitForGraph:
    """A directed graph where nodes are thread names and edges represent
    'waits-for' relationships."""

    def __init__(self):
        self._edges: dict[str, set[str]] = defaultdict(set)

    def add_edge(self, waiter: str, holder: str):
        """Record that 'waiter' is waiting for a resource held by 'holder'."""
        self._edges[waiter].add(holder)

    def remove_edge(self, waiter: str, holder: str):
        """Remove a wait-for relationship."""
        self._edges[waiter].discard(holder)
        if not self._edges[waiter]:
            del self._edges[waiter]

    def get_nodes(self) -> set[str]:
        """Return all nodes that participate in any edge."""
        nodes = set(self._edges.keys())
        for targets in self._edges.values():
            nodes.update(targets)
        return nodes

    def get_neighbors(self, node: str) -> set[str]:
        """Return the set of nodes that 'node' is waiting for."""
        return self._edges.get(node, set())

    def display(self):
        """Print a human-readable representation of the graph."""
        print("    Wait-for graph edges:")
        if not self._edges:
            print("      (empty)")
            return
        for waiter, holders in sorted(self._edges.items()):
            for holder in sorted(holders):
                print(f"      {waiter} --waits-for--> {holder}")


def demo_wait_for_graph():
    """Build a small wait-for graph and visualize it."""
    print("=" * 60)
    print("DEMO 1: Wait-For Graph -- Build and Visualize")
    print("=" * 60)

    graph = WaitForGraph()

    # Scenario: three threads with a circular dependency
    print("\n  Scenario: T1 holds Lock-A, wants Lock-B")
    print("            T2 holds Lock-B, wants Lock-C")
    print("            T3 holds Lock-C, wants Lock-A")
    print()

    graph.add_edge("T1", "T2")  # T1 waits for T2 (who holds Lock-B)
    graph.add_edge("T2", "T3")  # T2 waits for T3 (who holds Lock-C)
    graph.add_edge("T3", "T1")  # T3 waits for T1 (who holds Lock-A)

    graph.display()
    print(f"\n    Nodes in graph: {sorted(graph.get_nodes())}")
    print(f"    T1 waits for: {sorted(graph.get_neighbors('T1'))}")

    # Add a non-cyclic thread
    graph.add_edge("T4", "T2")
    print(f"\n    After adding T4 --waits-for--> T2:")
    graph.display()

    # Remove an edge
    graph.remove_edge("T4", "T2")
    print(f"\n    After removing T4's edge:")
    graph.display()
    print()


# ---------------------------------------------------------------------------
# Demo 2: Cycle detection using DFS
# ---------------------------------------------------------------------------

def find_cycles(graph: WaitForGraph) -> list[list[str]]:
    """Detect all cycles in a wait-for graph using iterative DFS.

    Returns a list of cycles, where each cycle is a list of node names
    forming the loop (e.g., ['T1', 'T2', 'T3', 'T1']).
    """
    WHITE, GRAY, BLACK = 0, 1, 2  # unvisited, in-progress, done
    color = {node: WHITE for node in graph.get_nodes()}
    parent = {}
    cycles = []

    def dfs(start):
        stack = [start]
        while stack:
            node = stack[-1]
            if color[node] == WHITE:
                color[node] = GRAY
                for neighbor in graph.get_neighbors(node):
                    if neighbor not in color:
                        color[neighbor] = WHITE
                    if color[neighbor] == WHITE:
                        parent[neighbor] = node
                        stack.append(neighbor)
                    elif color[neighbor] == GRAY:
                        # Found a cycle -- trace it back
                        cycle = [neighbor, node]
                        p = node
                        while p != neighbor:
                            p = parent.get(p)
                            if p is None:
                                break
                            cycle.append(p)
                        cycle.reverse()
                        cycles.append(cycle)
            else:
                stack.pop()
                color[node] = BLACK

    for node in list(color.keys()):
        if color[node] == WHITE:
            dfs(node)

    return cycles


def demo_cycle_detection():
    """Run cycle detection on graphs with and without deadlocks."""
    print("=" * 60)
    print("DEMO 2: Cycle Detection -- DFS Algorithm")
    print("=" * 60)

    # --- Case 1: graph WITH a cycle (deadlock) ---
    print("\n  Case 1: Graph with a cycle (deadlock)")
    g1 = WaitForGraph()
    g1.add_edge("T1", "T2")
    g1.add_edge("T2", "T3")
    g1.add_edge("T3", "T1")
    g1.display()

    cycles = find_cycles(g1)
    if cycles:
        print(f"    DEADLOCK DETECTED! Cycle(s): {cycles}")
    else:
        print("    No deadlock.")

    # --- Case 2: graph WITHOUT a cycle (safe) ---
    print("\n  Case 2: Graph without a cycle (safe)")
    g2 = WaitForGraph()
    g2.add_edge("T1", "T2")
    g2.add_edge("T3", "T2")
    g2.add_edge("T4", "T3")
    g2.display()

    cycles = find_cycles(g2)
    if cycles:
        print(f"    DEADLOCK DETECTED! Cycle(s): {cycles}")
    else:
        print("    No deadlock -- graph is acyclic.")

    # --- Case 3: two independent cycles ---
    print("\n  Case 3: Two independent cycles")
    g3 = WaitForGraph()
    g3.add_edge("A", "B")
    g3.add_edge("B", "A")  # cycle 1
    g3.add_edge("X", "Y")
    g3.add_edge("Y", "Z")
    g3.add_edge("Z", "X")  # cycle 2
    g3.display()

    cycles = find_cycles(g3)
    if cycles:
        print(f"    DEADLOCK DETECTED! {len(cycles)} cycle(s) found: {cycles}")
    else:
        print("    No deadlock.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Deadlock detector wrapper class
# ---------------------------------------------------------------------------

class DeadlockDetector:
    """Runtime deadlock detector that wraps lock acquisition with tracking.

    Usage:
        detector = DeadlockDetector()
        lock_a = threading.Lock()
        detector.acquire(lock_a, "Lock-A")   # instead of lock_a.acquire()
        detector.release(lock_a, "Lock-A")   # instead of lock_a.release()
    """

    def __init__(self):
        self._monitor_lock = threading.Lock()
        # lock_name -> thread_name that holds it
        self._lock_owner: dict[str, str] = {}
        # thread_name -> lock_name it is waiting for
        self._waiting_for: dict[str, str] = {}
        self.deadlocks_found: list[list[str]] = []

    def acquire(self, lock: threading.Lock, lock_name: str, timeout: float = 5.0) -> bool:
        """Acquire a lock with deadlock detection.

        Before blocking on the lock, we record the wait-for relationship
        and check for cycles. Returns True if acquired, False on timeout.
        """
        thread_name = threading.current_thread().name

        with self._monitor_lock:
            self._waiting_for[thread_name] = lock_name
            cycle = self._check_for_cycle(thread_name)
            if cycle:
                self.deadlocks_found.append(cycle)
                print(f"    [DETECTOR] Deadlock detected! Cycle: {cycle}")
                del self._waiting_for[thread_name]
                return False

        acquired = lock.acquire(timeout=timeout)

        with self._monitor_lock:
            self._waiting_for.pop(thread_name, None)
            if acquired:
                self._lock_owner[lock_name] = thread_name

        return acquired

    def release(self, lock: threading.Lock, lock_name: str):
        """Release a lock and update tracking."""
        thread_name = threading.current_thread().name
        with self._monitor_lock:
            self._lock_owner.pop(lock_name, None)
        lock.release()

    def _check_for_cycle(self, start_thread: str) -> list[str] | None:
        """Build a wait-for graph from current state and check for a cycle
        reachable from start_thread."""
        # Build edges: thread -> thread it waits for
        # If thread T is waiting for lock L, and lock L is held by thread U,
        # then T -> U
        graph: dict[str, str] = {}
        for thread, lock_name in self._waiting_for.items():
            holder = self._lock_owner.get(lock_name)
            if holder and holder != thread:
                graph[thread] = holder

        # Walk the chain from start_thread looking for a cycle
        visited = set()
        current = start_thread
        path = []
        while current in graph:
            if current in visited:
                # Found a cycle -- extract it
                cycle_start = path.index(current)
                return path[cycle_start:] + [current]
            visited.add(current)
            path.append(current)
            current = graph[current]

        return None


def demo_deadlock_detector():
    """Demonstrate the DeadlockDetector catching a real deadlock."""
    print("=" * 60)
    print("DEMO 3: DeadlockDetector -- Runtime Monitoring")
    print("=" * 60)

    detector = DeadlockDetector()
    lock_a = threading.Lock()
    lock_b = threading.Lock()

    barrier = threading.Barrier(2)

    def thread_1():
        detector.acquire(lock_a, "Lock-A")
        barrier.wait()  # ensure both threads hold one lock before proceeding
        time.sleep(0.05)
        result = detector.acquire(lock_b, "Lock-B", timeout=1.0)
        if not result:
            print("    [T1] Could not acquire Lock-B (deadlock avoided)")
        detector.release(lock_a, "Lock-A")

    def thread_2():
        detector.acquire(lock_b, "Lock-B")
        barrier.wait()
        time.sleep(0.05)
        result = detector.acquire(lock_a, "Lock-A", timeout=1.0)
        if not result:
            print("    [T2] Could not acquire Lock-A (deadlock avoided)")
        detector.release(lock_b, "Lock-B")

    print("\n  Starting two threads that would normally deadlock...")

    t1 = threading.Thread(target=thread_1, name="Thread-1")
    t2 = threading.Thread(target=thread_2, name="Thread-2")
    t1.start()
    t2.start()
    t1.join(timeout=3.0)
    t2.join(timeout=3.0)

    if detector.deadlocks_found:
        print(f"\n  Detector found {len(detector.deadlocks_found)} deadlock(s).")
        print("  Because the detector refused the second lock, threads were")
        print("  able to finish instead of hanging forever.")
    else:
        print("\n  No deadlock detected (resolved via timeout).")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Timeout-based deadlock detection
# ---------------------------------------------------------------------------

def demo_timeout_detection():
    """Show how lock timeouts serve as a simple deadlock detection mechanism."""
    print("=" * 60)
    print("DEMO 4: Timeout-Based Detection -- Pragmatic Approach")
    print("=" * 60)

    lock_x = threading.Lock()
    lock_y = threading.Lock()

    results = {"worker_a": None, "worker_b": None}
    barrier = threading.Barrier(2)

    def worker_a():
        lock_x.acquire()
        print("    [Worker-A] Acquired Lock-X")
        barrier.wait()
        time.sleep(0.05)

        print("    [Worker-A] Trying Lock-Y with 0.5s timeout...")
        got_it = lock_y.acquire(timeout=0.5)
        if got_it:
            print("    [Worker-A] Got Lock-Y (no deadlock)")
            lock_y.release()
            results["worker_a"] = "success"
        else:
            print("    [Worker-A] TIMEOUT acquiring Lock-Y -- possible deadlock!")
            results["worker_a"] = "timeout"

        lock_x.release()

    def worker_b():
        lock_y.acquire()
        print("    [Worker-B] Acquired Lock-Y")
        barrier.wait()
        time.sleep(0.05)

        print("    [Worker-B] Trying Lock-X with 0.5s timeout...")
        got_it = lock_x.acquire(timeout=0.5)
        if got_it:
            print("    [Worker-B] Got Lock-X (no deadlock)")
            lock_x.release()
            results["worker_b"] = "success"
        else:
            print("    [Worker-B] TIMEOUT acquiring Lock-X -- possible deadlock!")
            results["worker_b"] = "timeout"

        lock_y.release()

    print("\n  Two workers each hold one lock and try for the other...")
    print("  Without timeouts, this would hang forever.\n")

    ta = threading.Thread(target=worker_a, name="Worker-A")
    tb = threading.Thread(target=worker_b, name="Worker-B")
    ta.start()
    tb.start()
    ta.join(timeout=3.0)
    tb.join(timeout=3.0)

    print(f"\n  Results: {results}")
    timeout_count = sum(1 for v in results.values() if v == "timeout")
    print(f"  Timeouts detected: {timeout_count}")
    if timeout_count > 0:
        print("  Timeouts broke the circular wait -- both threads finished.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  Day 25: Deadlock Detection")
    print("*" * 60)
    print()

    demo_wait_for_graph()
    demo_cycle_detection()
    demo_deadlock_detector()
    demo_timeout_detection()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. A WAIT-FOR GRAPH models which threads are blocked on which
     other threads. Deadlocks appear as CYCLES in this graph.

  2. CYCLE DETECTION via DFS runs in O(V + E) time. Color nodes
     white/gray/black; a back-edge to a gray node means a cycle.

  3. A DEADLOCK DETECTOR class can wrap lock acquire/release calls,
     maintain a live wait-for graph, and check for cycles before
     every blocking acquire -- preventing deadlocks at runtime.

  4. TIMEOUT-BASED DETECTION is the simplest pragmatic approach:
     use lock.acquire(timeout=N). If it returns False, the thread
     was likely deadlocked. Back off, release held locks, and retry.

  5. Trade-offs:
       - Graph-based: precise, catches exact cycles, higher overhead
       - Timeout-based: simple, language-portable, may false-positive
       - Production systems often combine both approaches

  6. Prevention vs detection: Deadlock PREVENTION (lock ordering,
     try-lock patterns) avoids deadlocks entirely. Detection finds
     them after they form. Use prevention first, detection as a
     safety net.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Deadlock (computer science) — the four Coffman conditions and
#   wait-for cycles
#   https://en.wikipedia.org/wiki/Deadlock_(computer_science)
# - Python docs: threading — Lock/RLock semantics that create and avoid
#   deadlocks
#   https://docs.python.org/3/library/threading.html
# - Python docs: faulthandler — dump every thread's stack to diagnose a frozen
#   process
#   https://docs.python.org/3/library/faulthandler.html
# =============================================================================

"""
Exercise --- Day 32: Deadlock Detection
========================================

Deadlock occurs when two or more threads are each waiting for a resource
held by another, forming a circular wait. A wait-for graph models this:
nodes are threads (or tasks), directed edges point from a waiting thread
to the thread that holds the desired resource. A cycle in this graph
means deadlock.

Today you will:
  1. Build a wait-for graph from lock-acquisition records.
  2. Implement DFS-based cycle detection on that graph.
  3. Wrap everything in a DeadlockDetector class that can register
     lock events and report deadlocks on demand.

---------------------------------------------------------------------------
QUIZ  (5 multiple-choice questions)
---------------------------------------------------------------------------

Q1. In a wait-for graph, what does a directed edge A -> B mean?
    a) Thread A holds a lock that B wants
    b) Thread B holds a lock that A is waiting for
    c) Threads A and B share no resources
    d) Thread A finished before thread B

Q2. Deadlock is present in a wait-for graph when:
    a) The graph is fully connected
    b) The graph contains at least one cycle
    c) The graph has no edges
    d) Every node has exactly one outgoing edge

Q3. What is the time complexity of DFS-based cycle detection on a
    directed graph with V vertices and E edges?
    a) O(V)
    b) O(V * E)
    c) O(V + E)
    d) O(V^2 * E)

Q4. Which of the following is NOT a necessary condition for deadlock?
    a) Mutual exclusion
    b) Hold and wait
    c) Preemption
    d) Circular wait

Q5. If three threads T1, T2, T3 have edges T1->T2, T2->T3, T3->T1,
    how many threads are involved in the deadlock?
    a) 0
    b) 1
    c) 2
    d) 3

Answers: Q1-b, Q2-b, Q3-c, Q4-c, Q5-d
"""

import threading
import time
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =========================================================================
# Exercise 1 --- Build a wait-for graph
# =========================================================================
# Implement a function that takes a list of lock events and returns an
# adjacency list representing the wait-for graph.
#
# Each event is a tuple:  (thread_id, action, lock_id)
#   action is one of: "acquire", "wait", "release"
#
# Rules:
#   - "acquire" means the thread now holds the lock.
#   - "wait" means the thread is blocked waiting for the lock.
#   - "release" means the thread releases the lock.
#   - An edge waiter -> holder exists when one thread waits for a lock
#     held by another thread.
#
# Return: dict mapping each thread_id to a list of thread_ids it waits for.
# =========================================================================

def build_wait_for_graph(
    events: List[Tuple[str, str, str]],
) -> Dict[str, List[str]]:
    """Build a wait-for graph from lock events.

    >>> events = [
    ...     ("T1", "acquire", "L1"),
    ...     ("T2", "acquire", "L2"),
    ...     ("T1", "wait", "L2"),
    ...     ("T2", "wait", "L1"),
    ... ]
    >>> g = build_wait_for_graph(events)
    >>> sorted(g["T1"])
    ['T2']
    >>> sorted(g["T2"])
    ['T1']
    """
    # TODO: implement this function
    pass


# =========================================================================
# Exercise 2 --- DFS cycle detection
# =========================================================================
# Given an adjacency list (dict[str, list[str]]), return a list of nodes
# that form a cycle, or an empty list if no cycle exists. If multiple
# cycles exist, returning any one cycle is acceptable.
#
# Hint: use a recursive DFS with three coloring states:
#   WHITE (unvisited), GRAY (in current path), BLACK (fully explored).
# When you encounter a GRAY node, you have found a cycle --- trace back.
# =========================================================================

def detect_cycle(graph: Dict[str, List[str]]) -> List[str]:
    """Return nodes forming a cycle, or [] if none.

    >>> detect_cycle({"T1": ["T2"], "T2": ["T1"]})
    ['T1', 'T2']
    >>> detect_cycle({"T1": ["T2"], "T2": []})
    []
    """
    # TODO: implement this function
    pass


# =========================================================================
# Exercise 3 --- DeadlockDetector class
# =========================================================================
# Combine the pieces into a thread-safe class that:
#   - Tracks acquire / wait / release events via register_event().
#   - On each "wait" event, rebuilds the graph and checks for cycles.
#   - Stores detected deadlocks in self.deadlocks (list of lists).
#   - Provides check_now() to manually trigger detection.
# =========================================================================

class DeadlockDetector:
    """Thread-safe deadlock detector using wait-for graphs.

    >>> dd = DeadlockDetector()
    >>> dd.register_event("T1", "acquire", "L1")
    >>> dd.register_event("T2", "acquire", "L2")
    >>> dd.register_event("T1", "wait", "L2")
    >>> dd.register_event("T2", "wait", "L1")
    >>> len(dd.deadlocks) > 0
    True
    """

    def __init__(self):
        # TODO: initialize internal state
        pass

    def register_event(self, thread_id: str, action: str, lock_id: str):
        # TODO: record the event; on "wait", auto-check for deadlocks
        pass

    def check_now(self) -> Optional[List[str]]:
        # TODO: rebuild graph, detect cycle, store if found, return it
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def build_wait_for_graph_solution(
    events: List[Tuple[str, str, str]],
) -> Dict[str, List[str]]:
    lock_holders: Dict[str, str] = {}      # lock_id -> thread_id
    graph: Dict[str, List[str]] = defaultdict(list)

    for thread_id, action, lock_id in events:
        if action == "acquire":
            lock_holders[lock_id] = thread_id
            if thread_id not in graph:
                graph[thread_id] = []
        elif action == "release":
            if lock_id in lock_holders and lock_holders[lock_id] == thread_id:
                del lock_holders[lock_id]
        elif action == "wait":
            if thread_id not in graph:
                graph[thread_id] = []
            holder = lock_holders.get(lock_id)
            if holder and holder != thread_id:
                graph[thread_id].append(holder)

    return dict(graph)


def detect_cycle_solution(graph: Dict[str, List[str]]) -> List[str]:
    WHITE, GRAY, BLACK = 0, 1, 2
    color: Dict[str, int] = {node: WHITE for node in graph}
    parent: Dict[str, Optional[str]] = {node: None for node in graph}

    def dfs(node: str) -> List[str]:
        color[node] = GRAY
        for neighbor in graph.get(node, []):
            if neighbor not in color:
                color[neighbor] = WHITE
            if color[neighbor] == GRAY:
                cycle = [neighbor, node]
                current = node
                while current != neighbor:
                    current = parent[current]
                    if current is None or current == neighbor:
                        break
                    cycle.append(current)
                cycle_set = set(cycle)
                return sorted(cycle_set)
            if color[neighbor] == WHITE:
                parent[neighbor] = node
                result = dfs(neighbor)
                if result:
                    return result
        color[node] = BLACK
        return []

    for node in list(graph.keys()):
        if color.get(node, WHITE) == WHITE:
            result = dfs(node)
            if result:
                return result
    return []


class DeadlockDetectorSolution:
    def __init__(self):
        self._lock = threading.Lock()
        self._events: List[Tuple[str, str, str]] = []
        self.deadlocks: List[List[str]] = []

    def register_event(self, thread_id: str, action: str, lock_id: str):
        with self._lock:
            self._events.append((thread_id, action, lock_id))
            if action == "wait":
                cycle = self._check_internal()
                if cycle:
                    self.deadlocks.append(cycle)

    def check_now(self) -> Optional[List[str]]:
        with self._lock:
            cycle = self._check_internal()
            if cycle:
                self.deadlocks.append(cycle)
            return cycle if cycle else None

    def _check_internal(self) -> List[str]:
        graph = build_wait_for_graph_solution(self._events)
        return detect_cycle_solution(graph)


# =========================================================================
# Demonstration
# =========================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 25: Deadlock Detection")
    print("=" * 60)

    # --- Demo 1: build wait-for graph ---
    events = [
        ("T1", "acquire", "LockA"),
        ("T2", "acquire", "LockB"),
        ("T1", "wait", "LockB"),
        ("T2", "wait", "LockA"),
    ]
    graph = build_wait_for_graph_solution(events)
    print("\n[Graph] Wait-for graph:", dict(graph))

    # --- Demo 2: cycle detection ---
    cycle = detect_cycle_solution(graph)
    print("[Cycle] Detected cycle:", cycle)

    no_cycle_graph = {"T1": ["T2"], "T2": ["T3"], "T3": []}
    print("[Cycle] No-cycle graph result:", detect_cycle_solution(no_cycle_graph))

    # --- Demo 3: DeadlockDetector with threads ---
    print("\n--- DeadlockDetector live demo ---")
    detector = DeadlockDetectorSolution()
    lock_a = threading.Lock()
    lock_b = threading.Lock()

    def worker_one():
        detector.register_event("Worker-1", "acquire", "lock_a")
        lock_a.acquire()
        time.sleep(0.05)
        detector.register_event("Worker-1", "wait", "lock_b")

    def worker_two():
        detector.register_event("Worker-2", "acquire", "lock_b")
        lock_b.acquire()
        time.sleep(0.05)
        detector.register_event("Worker-2", "wait", "lock_a")

    t1 = threading.Thread(target=worker_one)
    t2 = threading.Thread(target=worker_two)
    t1.start()
    t2.start()
    t1.join(timeout=1)
    t2.join(timeout=1)

    if detector.deadlocks:
        print(f"[DEADLOCK] Detected {len(detector.deadlocks)} deadlock(s):")
        for i, dl in enumerate(detector.deadlocks, 1):
            print(f"  Deadlock {i}: {dl}")
    else:
        print("[OK] No deadlocks detected.")

    # --- Demo 4: three-way deadlock ---
    print("\n--- Three-way deadlock ---")
    det3 = DeadlockDetectorSolution()
    for tid, act, lid in [
        ("A", "acquire", "R1"),
        ("B", "acquire", "R2"),
        ("C", "acquire", "R3"),
        ("A", "wait", "R2"),
        ("B", "wait", "R3"),
        ("C", "wait", "R1"),
    ]:
        det3.register_event(tid, act, lid)

    if det3.deadlocks:
        print(f"Three-way deadlock among: {det3.deadlocks[-1]}")
    else:
        print("No deadlock (unexpected).")

    # Release locks from demo 3 so process can exit cleanly
    try:
        lock_a.release()
    except RuntimeError:
        pass
    try:
        lock_b.release()
    except RuntimeError:
        pass

    print("\n" + "=" * 60)
    print("Done. Review the TODO stubs and implement your solutions!")
    print("=" * 60)

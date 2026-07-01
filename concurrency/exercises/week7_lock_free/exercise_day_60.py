"""
Exercise -- Day 60: Lock-Free Stack
====================================

A Treiber stack uses a compare-and-swap (CAS) loop instead of a mutex.
Push/pop read the current head, build a new state, then CAS the head
from old to new -- retrying if another thread got there first.  We
simulate CAS with a tiny Lock-based helper; the stack code itself
never holds a lock across operations.

QUIZ SECTION
------------
Q1: In a Treiber stack, what does a push do in the CAS loop?
    A) Acquires a global lock, writes the node, releases the lock
    B) Reads head, creates a node pointing to it, CAS-swaps head
    C) Appends the node to the tail of a linked list
    D) Writes the node into a pre-allocated array slot

Q2: What happens when a CAS fails during push?
    A) The push raises an exception
    B) The node is lost and must be recreated
    C) The thread retries with the updated head value
    D) The stack enters a locked fallback mode

Q3: What is the ABA problem in lock-free stacks?
    A) Two threads always push the same value simultaneously
    B) Head changes A->B->A so a stale CAS succeeds on wrong state
    C) Threads read "A" but write "B" due to memory reordering
    D) The stack pointer wraps around the address space

Q4: A lock-free peek() must handle which situation?
    A) The top node is garbage-collected before reading
    B) Head may become None between read and value access
    C) Peek must acquire a write lock
    D) The stack auto-pops on read

Q5: How do you verify a lock-free stack under stress?
    A) Check that the stack is always sorted
    B) pushed_set == popped_set | remaining_set, no duplicates
    C) Stack size equals the number of threads
    D) Assert that no CAS retries occurred

QUIZ ANSWERS
------------
Q1: B -- Read head, link new node to it, CAS-swap head.
Q2: C -- Failed CAS means contention; re-read and retry.
Q3: B -- ABA lets a stale CAS succeed on changed structure.
Q4: B -- Another thread could pop the node between read and access.
Q5: B -- pushed_set == popped_set | remaining_set with no overlap.
"""
import threading, time, random

# -- Helpers ----------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

class CASRef:
    """Mutable reference supporting compare_and_swap."""
    def __init__(self, initial=None):
        self._val = initial
        self._lock = threading.Lock()
    def get(self):
        return self._val
    def cas(self, expected, new):
        with self._lock:
            if self._val is expected:
                self._val = new
                return True
            return False

class Node:
    __slots__ = ("value", "next")
    def __init__(self, value, nxt=None):
        self.value = value
        self.next = nxt

# ---------------------------------------------------------------------------
# EXERCISE 1 -- Treiber Stack (push / pop)
# ---------------------------------------------------------------------------
# - __init__: create self.head = CASRef(None)
# - push(value): CAS-loop to prepend a Node
# - pop(): CAS-loop to remove and return top value (None if empty)
# - __len__: walk the list and count nodes
# - to_list(): return values top-to-bottom

class TreiberStack:
    def __init__(self):       pass  # TODO
    def push(self, value):    pass  # TODO
    def pop(self):            pass  # TODO
    def __len__(self):        pass  # TODO
    def to_list(self):        pass  # TODO

def exercise_1_treiber_stack():
    pass  # TODO: push 1..5, pop twice, print remaining

# ---------------------------------------------------------------------------
# EXERCISE 2 -- Stress Test
# - Spawn num_pushers threads each pushing items_per_thread unique ints.
# - Then spawn num_poppers threads each popping until None.
# - Assert: popped_set | remaining_set == pushed_set, no duplicates.
# - Return (pushed_count, popped_count, remaining_count).

def exercise_2_stress_test(num_pushers=8, num_poppers=4, items_per_thread=500):
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Lock-Free peek()
# - Add peek(default=None) to the stack: read head, return head.value
#   or default.  Catch AttributeError for the race where head becomes
#   None between read and access.
# - Demo: writer threads push/pop randomly while reader threads peek.
# - Return (total_successful_peeks, total_default_returns).

def exercise_3_peek(num_writers=4, num_readers=4, iterations=2000):
    pass  # TODO

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SolStack:
    """Complete Treiber stack with peek."""
    def __init__(self):
        self.head = CASRef(None)

    def push(self, value):
        while True:
            old = self.head.get()
            if self.head.cas(old, Node(value, old)):
                return

    def pop(self):
        while True:
            old = self.head.get()
            if old is None:
                return None
            if self.head.cas(old, old.next):
                return old.value

    def peek(self, default=None):
        node = self.head.get()
        try:
            return node.value
        except AttributeError:
            return default

    def __len__(self):
        n, cur = 0, self.head.get()
        while cur:
            n += 1; cur = cur.next
        return n

    def to_list(self):
        out, cur = [], self.head.get()
        while cur:
            out.append(cur.value); cur = cur.next
        return out

def solution_1():
    s = SolStack()
    for v in range(1, 6):
        s.push(v)
    print("=== Solution 1: Treiber Stack ===")
    print(f"  After push 1..5: {s.to_list()}  len={len(s)}")
    a, b = s.pop(), s.pop()
    print(f"  Popped: {a}, {b}")
    print(f"  Remaining: {s.to_list()}  len={len(s)}\n")

def solution_2():
    NP, NPO, IPT = 8, 4, 500
    stack = SolStack()
    pushed = set()
    mu = threading.Lock()

    def pusher(idx):
        local = [idx * IPT + i for i in range(IPT)]
        for v in local:
            stack.push(v)
        with mu:
            pushed.update(local)

    ts = [threading.Thread(target=pusher, args=(i,)) for i in range(NP)]
    for t in ts: t.start()
    for t in ts: t.join()

    popped = []
    def popper():
        loc = []
        while True:
            v = stack.pop()
            if v is None: break
            loc.append(v)
        with mu:
            popped.extend(loc)

    ts = [threading.Thread(target=popper) for _ in range(NPO)]
    for t in ts: t.start()
    for t in ts: t.join()

    rem = set(stack.to_list())
    ps = set(popped)
    assert len(popped) == len(ps), "Duplicates!"
    assert ps | rem == pushed, "Lost values!"
    assert not (ps & rem), "Overlap!"
    print("=== Solution 2: Stress Test ===")
    print(f"  Pushed: {len(pushed)}  Popped: {len(popped)}  "
          f"Remaining: {len(rem)}  OK\n")

def solution_3():
    stack = SolStack()
    for v in range(10):
        stack.push(v)
    counts = {"ok": 0, "miss": 0}
    mu = threading.Lock()
    stop = threading.Event()

    def writer(iters):
        for _ in range(iters):
            if random.random() < 0.5:
                stack.push(random.randint(0, 9999))
            else:
                stack.pop()

    def reader():
        ok = miss = 0
        while not stop.is_set():
            if stack.peek(default="EMPTY") == "EMPTY":
                miss += 1
            else:
                ok += 1
        with mu:
            counts["ok"] += ok; counts["miss"] += miss

    NW, NR, IT = 4, 4, 2000
    ws = [threading.Thread(target=writer, args=(IT,)) for _ in range(NW)]
    rs = [threading.Thread(target=reader) for _ in range(NR)]
    for t in rs: t.start()
    for t in ws: t.start()
    for t in ws: t.join()
    stop.set()
    for t in rs: t.join()
    print("=== Solution 3: Lock-Free peek() ===")
    print(f"  Peeks: {counts['ok']}  Defaults: {counts['miss']}  "
          f"Stack size: {len(stack)}\n")

# ===================================================================
if __name__ == "__main__":
    print("Day 42 -- Lock-Free Stack\n")
    t0 = time.perf_counter()
    solution_1()
    solution_2()
    solution_3()
    print(f"All solutions completed in {time.perf_counter() - t0:.3f}s")

"""
Exercise -- Day 53: Inter-Process Communication
=================================================

Processes do not share memory, so IPC mechanisms are needed.
Key tools: Queue (FIFO), Pipe (two-endpoint), Value (shared ctypes),
and Manager (proxy objects via a server process).

QUIZ: 5 Multiple-Choice Questions
-----------------------------------

Q1. What happens if you call queue.get() on an empty Queue with no timeout?
    A) It returns None immediately
    B) It raises queue.Empty
    C) It blocks indefinitely until an item is available
    D) It raises a ValueError

Q2. A multiprocessing.Pipe() returns two Connection objects.
    Which statement is TRUE?
    A) Both ends can safely be used by many processes at once
    B) Each end can only send OR receive, not both
    C) Each end can send() and recv(), but sharing an end
       between multiple processes is not safe
    D) Pipe is slower than Queue for two-process communication

Q3. When using multiprocessing.Value('i', 0), what does 'i' mean?
    A) It sets the initial value to the integer i
    B) It selects the signed integer ctypes typecode
    C) It stands for "immutable"
    D) It tells Value to use an internal lock

Q4. How do you safely increment a shared Value from multiple processes?
    A) Just do val.value += 1 -- it is atomic
    B) Use val.get_lock() or a separate Lock around the read-modify-write
    C) Use val.increment(1)
    D) Wrap it in a Manager

Q5. What is a disadvantage of a Manager dict vs a regular dict?
    A) Manager dicts do not support string keys
    B) Every read/write goes through IPC to the manager server process
    C) Manager dicts cannot be shared between processes
    D) Manager dicts are limited to 256 entries

QUIZ ANSWERS
------------
Q1: C -- get() with no timeout blocks forever waiting for an item.
Q2: C -- Each end is bidirectional, but must not be shared unsafely.
Q3: B -- 'i' is the ctypes typecode for a signed C int.
Q4: B -- += is not atomic; you must hold the Value's lock explicitly.
Q5: B -- Manager proxies use IPC for every operation, adding overhead.

EXERCISES
---------
"""

import multiprocessing
from multiprocessing import Process, Queue, Pipe, Value, Manager
import os
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ===================================================================
# Exercise 1: Producer-Consumer with a Queue
# ===================================================================
# - Producer puts integers 0..n-1 into a Queue, then a None sentinel.
# - Consumer reads until None, sums all values, stores sum in a
#   shared Value('i', 0) so the parent can read the result.
# - exercise_1 creates queue + value, starts both, joins, prints sum.

def producer(q, n):
    """Put integers 0..n-1 into q, then put None as sentinel."""
    # TODO
    pass

def consumer(q, result_val):
    """Read from q until None, sum the values, store in result_val."""
    # TODO
    pass

def exercise_1_queue_ipc():
    """Demonstrate producer-consumer IPC with a Queue."""
    # TODO
    pass

# ===================================================================
# Exercise 2: Ping-Pong with a Pipe
# ===================================================================
# - Create a Pipe with two endpoints.
# - ping: send "ping", recv reply, repeat `rounds` times.
# - pong: recv message, send "pong", repeat `rounds` times.
# - exercise_2 starts both processes with rounds=5 and prints summary.

def ping(conn, rounds):
    """Send 'ping', receive reply, for `rounds` iterations."""
    # TODO
    pass

def pong(conn, rounds):
    """Receive message, send 'pong', for `rounds` iterations."""
    # TODO
    pass

def exercise_2_pipe_pingpong():
    """Demonstrate bidirectional Pipe communication."""
    # TODO
    pass

# ===================================================================
# Exercise 3: Shared Counter with Value and Manager Dict
# ===================================================================
# - Create Value('i', 0). Spawn 4 workers; each increments 1000 times
#   using val.get_lock(). After join, counter should be exactly 4000.
# - Create a Manager dict. Spawn 4 workers; each writes its PID and
#   increment count under key f"worker-{worker_id}". Print from parent.

def increment_counter(val, count):
    """Increment shared Value by 1, count times, using its lock."""
    # TODO
    pass

def record_work(shared_dict, worker_id, count):
    """Write worker info into the shared Manager dict."""
    # TODO
    pass

def exercise_3_value_and_manager():
    """Demonstrate shared Value with locking and Manager dict."""
    # TODO
    pass

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def producer_sol(q, n):
    for i in range(n):
        q.put(i)
    q.put(None)
    print(f"  [Producer PID={os.getpid()}] sent {n} items + sentinel")

def consumer_sol(q, result_val):
    total = 0
    count = 0
    while True:
        item = q.get()
        if item is None:
            break
        total += item
        count += 1
    with result_val.get_lock():
        result_val.value = total
    print(f"  [Consumer PID={os.getpid()}] received {count} items, sum={total}")

def solution_1():
    print("=" * 58)
    print("Exercise 1: Producer-Consumer with a Queue")
    print("=" * 58)
    n = 100
    q = Queue()
    result = Value('i', 0)
    prod = Process(target=producer_sol, args=(q, n))
    cons = Process(target=consumer_sol, args=(q, result))
    prod.start()
    cons.start()
    prod.join()
    cons.join()
    expected = sum(range(n))
    print(f"\n  Parent reads result: {result.value}")
    print(f"  Expected (sum 0..{n-1}): {expected}")
    print(f"  Match: {result.value == expected}\n")

def ping_sol(conn, rounds):
    for i in range(rounds):
        conn.send("ping")
        reply = conn.recv()
        print(f"  [Ping PID={os.getpid()}] round {i+1}: sent 'ping', got '{reply}'")
    conn.close()

def pong_sol(conn, rounds):
    for i in range(rounds):
        msg = conn.recv()
        conn.send("pong")
        print(f"  [Pong PID={os.getpid()}] round {i+1}: got '{msg}', sent 'pong'")
    conn.close()

def solution_2():
    print("=" * 58)
    print("Exercise 2: Ping-Pong with a Pipe")
    print("=" * 58)
    end_a, end_b = Pipe()
    rounds = 5
    p1 = Process(target=ping_sol, args=(end_a, rounds))
    p2 = Process(target=pong_sol, args=(end_b, rounds))
    p1.start()
    p2.start()
    p1.join()
    p2.join()
    print(f"\n  Completed {rounds} ping-pong rounds via Pipe.\n")

def increment_counter_sol(val, count):
    for _ in range(count):
        with val.get_lock():
            val.value += 1

def record_work_sol(shared_dict, worker_id, count):
    shared_dict[f"worker-{worker_id}"] = {
        "pid": os.getpid(),
        "increments": count,
    }

def solution_3():
    print("=" * 58)
    print("Exercise 3: Shared Counter (Value) + Manager Dict")
    print("=" * 58)
    counter = Value('i', 0)
    num_workers = 4
    increments_per_worker = 1000
    procs = []
    for _ in range(num_workers):
        p = Process(target=increment_counter_sol, args=(counter, increments_per_worker))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    expected = num_workers * increments_per_worker
    print(f"\n  Shared counter: {counter.value}  (expected {expected})")
    print(f"  Correct: {counter.value == expected}\n")
    with Manager() as mgr:
        shared_dict = mgr.dict()
        procs = []
        for wid in range(num_workers):
            p = Process(
                target=record_work_sol,
                args=(shared_dict, wid, increments_per_worker),
            )
            procs.append(p)
            p.start()
        for p in procs:
            p.join()
        print("  Manager dict contents:")
        for key in sorted(shared_dict.keys()):
            print(f"    {key}: {shared_dict[key]}")
    print()

# ===================================================================
# Main entry point
# ===================================================================

if __name__ == "__main__":
    print(f"Parent PID: {os.getpid()}")
    print(f"CPU cores:  {multiprocessing.cpu_count()}\n")
    solution_1()
    solution_2()
    solution_3()
    print("All exercises complete.")

"""
Exercise -- Day 50: I/O Multiplexing
======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_53.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What problem does I/O multiplexing solve?
    A) It makes CPU-bound code run faster
    B) It lets a single thread efficiently wait on many file descriptors
    C) It replaces the GIL
    D) It increases the speed of individual socket reads

Q2: What is the key advantage of epoll/kqueue over select?
    A) They work on Windows
    B) They support UDP but select doesn't
    C) They return only READY FDs, making each call O(ready) not O(total)
    D) They use less CPU for individual read operations

Q3: What does Python's selectors.DefaultSelector() return on Linux?
    A) SelectSelector
    B) PollSelector
    C) EpollSelector
    D) KqueueSelector

Q4: In level-triggered mode, when does select() report a socket as ready?
    A) Once per new data arrival
    B) As long as there is data in the buffer
    C) Only after all data has been read
    D) At fixed time intervals

Q5: How does asyncio use I/O multiplexing?
    A) It creates one thread per connection
    B) The event loop calls selector.select() to wait for I/O readiness,
       then resumes the coroutine whose FD became ready
    C) It bypasses the OS and polls sockets directly
    D) It uses busy-waiting on non-blocking sockets

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  One thread can watch hundreds of sockets without polling.
Q2 = C  Kernel tracks the interest set; returns only ready FDs.
Q3 = C  Linux uses EpollSelector for O(ready) performance.
Q4 = B  Level-triggered reports ready as long as buffer is non-empty.
Q5 = B  selector.select() is the blocking call inside the event loop.
"""

import selectors
import socket
import threading
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Build a chat server with selectors
# =============================================================================
def exercise_1_chat_server():
    """
    TODO:
    Build a simple chat server using the selectors module (no asyncio).
    When a client sends a message, broadcast it to ALL other connected
    clients.

    Steps:
    - Create a TCP server socket, set it non-blocking.
    - Register it with a DefaultSelector for EVENT_READ.
    - On accept: register the new client socket for EVENT_READ.
    - On client data: broadcast to all OTHER registered client sockets.
    - On client disconnect (empty recv): unregister and close.
    - Run the event loop for a fixed duration or until a stop signal.

    Test by spawning 3 client threads that each send a message and
    verify they receive messages from the other 2 clients.

    Return: list of (client_id, received_messages) tuples.
    """
    pass


# =============================================================================
# EXERCISE 2: Build an async timer wheel using selectors
# =============================================================================
def exercise_2_timer_wheel():
    """
    TODO:
    Implement a simple timer system using only selectors (no asyncio,
    no threading.Timer).

    - Maintain a list of (deadline, callback) timers.
    - In the event loop, use selector.select(timeout=next_deadline) to
      efficiently wait.
    - When a timer expires, call its callback.
    - Support adding new timers from within callbacks.

    Schedule these timers:
        - At 0.1s: append "A" to results
        - At 0.2s: append "B" to results
        - At 0.15s: append "C" to results
        - At 0.2s callback should also schedule a new timer at +0.05s
          that appends "D"

    Return: the results list (should be ["A", "C", "B", "D"]).
    """
    pass


# =============================================================================
# EXERCISE 3: Measure select vs poll vs best-available throughput
# =============================================================================
def exercise_3_backend_comparison():
    """
    TODO:
    Create N socket pairs (using socket.socketpair()).  Register all of
    them with a selector.  Write 1 byte to K randomly chosen sockets.
    Call select() and verify that exactly K sockets are returned as ready.

    Do this with:
    - selectors.SelectSelector (if available)
    - selectors.DefaultSelector (auto-best)

    For N=100 and K=10, time 1000 iterations of the write-select-read
    cycle with each backend.  Print the comparison.

    Return: dict {"select_ms": float, "default_ms": float}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_chat_server():
    sel = selectors.DefaultSelector()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    server.setblocking(False)
    port = server.getsockname()[1]

    clients = {}  # fd -> socket
    results = {}  # client_id -> list of received messages

    def accept(sock, mask):
        conn, addr = sock.accept()
        conn.setblocking(False)
        client_id = conn.fileno()
        clients[client_id] = conn
        sel.register(conn, selectors.EVENT_READ, handle_client)

    def handle_client(conn, mask):
        client_id = conn.fileno()
        try:
            data = conn.recv(1024)
        except ConnectionResetError:
            data = b""

        if data:
            for fd, other in list(clients.items()):
                if fd != client_id:
                    try:
                        other.sendall(data)
                    except (BrokenPipeError, OSError):
                        pass
        else:
            sel.unregister(conn)
            del clients[client_id]
            conn.close()

    sel.register(server, selectors.EVENT_READ, accept)

    # Test clients
    client_received = {0: [], 1: [], 2: []}

    def run_client(client_id, port, msg):
        time.sleep(0.05 * client_id + 0.05)
        c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c.connect(("127.0.0.1", port))
        c.settimeout(0.5)
        time.sleep(0.1)
        c.sendall(msg.encode())
        time.sleep(0.3)
        try:
            while True:
                data = c.recv(1024)
                if not data:
                    break
                client_received[client_id].append(data.decode())
        except socket.timeout:
            pass
        c.close()

    threads = []
    for i in range(3):
        t = threading.Thread(target=run_client, args=(i, port, f"msg-{i}"))
        threads.append(t)
        t.start()

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        events = sel.select(timeout=0.1)
        for key, mask in events:
            key.data(key.fileobj, mask)

    for t in threads:
        t.join(timeout=1)

    for fd, conn in list(clients.items()):
        sel.unregister(conn)
        conn.close()
    server.close()
    sel.close()

    result = [(cid, msgs) for cid, msgs in sorted(client_received.items())]
    print(f"[Solution 1] Chat results:")
    for cid, msgs in result:
        print(f"  Client {cid} received: {msgs}")
    return result


def solution_2_timer_wheel():
    results = []
    timers = []

    def add_timer(delay, callback):
        timers.append((time.monotonic() + delay, callback))
        timers.sort(key=lambda x: x[0])

    add_timer(0.1, lambda: results.append("A"))
    add_timer(0.15, lambda: results.append("C"))

    def b_callback():
        results.append("B")
        add_timer(0.05, lambda: results.append("D"))

    add_timer(0.2, b_callback)

    # Dummy socketpair so selector has something to watch
    r, w = socket.socketpair()
    r.setblocking(False)
    sel = selectors.DefaultSelector()
    sel.register(r, selectors.EVENT_READ)

    deadline = time.monotonic() + 0.5
    while timers and time.monotonic() < deadline:
        now = time.monotonic()
        # Fire expired timers
        while timers and timers[0][0] <= now:
            _, cb = timers.pop(0)
            cb()

        if not timers:
            break

        timeout = max(0, timers[0][0] - time.monotonic())
        sel.select(timeout=timeout)

    sel.unregister(r)
    sel.close()
    r.close()
    w.close()

    print(f"[Solution 2] Timer results: {results}")
    assert results == ["A", "C", "B", "D"], f"Expected ['A','C','B','D'], got {results}"
    return results


def solution_3_backend_comparison():
    import random

    N = 100
    K = 10
    ITERATIONS = 1000

    def benchmark(selector_class):
        pairs = [socket.socketpair() for _ in range(N)]
        sel = selector_class()
        readers = []
        writers = []
        for r, w in pairs:
            r.setblocking(False)
            w.setblocking(False)
            sel.register(r, selectors.EVENT_READ)
            readers.append(r)
            writers.append(w)

        t0 = time.perf_counter()
        for _ in range(ITERATIONS):
            chosen = random.sample(range(N), K)
            for idx in chosen:
                writers[idx].sendall(b"x")

            ready = sel.select(timeout=0.01)
            for key, mask in ready:
                key.fileobj.recv(1)

        elapsed = time.perf_counter() - t0

        for r in readers:
            sel.unregister(r)
        sel.close()
        for r, w in pairs:
            r.close()
            w.close()

        return elapsed * 1000 / ITERATIONS

    select_ms = benchmark(selectors.SelectSelector)
    default_ms = benchmark(selectors.DefaultSelector)

    result = {"select_ms": select_ms, "default_ms": default_ms}
    print(f"[Solution 3] Backend comparison (N={N}, K={K}):")
    print(f"  SelectSelector:  {select_ms:.3f} ms/iteration")
    print(f"  DefaultSelector: {default_ms:.3f} ms/iteration")
    print(f"  Default backend: {selectors.DefaultSelector().__class__.__name__}")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 53 Exercises -- I/O Multiplexing")
    print("=" * 60)

    print("\n--- Solution 1: Chat Server ---")
    solution_1_chat_server()

    print("\n--- Solution 2: Timer Wheel ---")
    solution_2_timer_wheel()

    print("\n--- Solution 3: Backend Comparison ---")
    solution_3_backend_comparison()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)

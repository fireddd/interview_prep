"""
Day 50: I/O Multiplexing -- The Engine Under asyncio
=====================================================

Before asyncio, before even the `select` module, network servers had two
choices: one-thread-per-connection (expensive) or non-blocking sockets
with manual polling (complex).  I/O multiplexing is the OS mechanism that
makes a single thread efficiently watch MANY file descriptors for readiness.

asyncio is built ON TOP of I/O multiplexing.  Understanding this layer
demystifies how `await` actually suspends and resumes, why asyncio can
handle 10k connections on one thread, and when it breaks down.

=============================================================================
1. THE PROBLEM: BLOCKING I/O vs BUSY POLLING
=============================================================================

    Blocking (one-thread-per-connection):
        sock.accept()         # thread blocks here
        data = sock.recv(4096) # thread blocks here too
        # Need N threads for N connections --> heavy at scale

    Non-blocking without multiplexing:
        sock.setblocking(False)
        while True:
            try:
                data = sock.recv(4096)  # returns EWOULDBLOCK if no data
            except BlockingIOError:
                pass  # busy-loop wastes CPU

    I/O multiplexing (the sweet spot):
        "OS, watch these 500 sockets.  Wake me when ANY of them is ready."
        ready = selector.select()  # blocks efficiently -- no CPU waste
        for sock in ready:
            data = sock.recv(4096)  # guaranteed not to block

=============================================================================
2. OS MECHANISMS: select → poll → epoll/kqueue
=============================================================================

    select (1983, POSIX):
        - Watches up to FD_SETSIZE (usually 1024) file descriptors.
        - Copies the entire FD set to kernel and back on every call.
        - O(n) scan on each call.  Fine for <100 FDs, terrible at scale.
        - Portable: works everywhere (Linux, macOS, Windows).

    poll (1986, POSIX):
        - No FD_SETSIZE limit.  Uses an array of pollfd structs.
        - Still O(n) -- kernel scans the entire list on each call.
        - Not available on Windows.

    epoll (Linux 2.5.44+):
        - Kernel maintains a persistent interest list.
        - epoll_create()  -> create an epoll instance
        - epoll_ctl()     -> add/modify/remove FDs (done once)
        - epoll_wait()    -> returns ONLY the ready FDs, O(ready) not O(total)
        - Scales to millions of connections.

    kqueue (BSD/macOS):
        - Similar to epoll: persistent registration, returns only ready events.
        - kqueue()    -> create instance
        - kevent()    -> register interest AND retrieve events in one call
        - Supports more event types than epoll (files, signals, processes).

    IOCP (Windows):
        - Completion-based (not readiness-based): the OS does the I/O and
          notifies you when it's DONE, not when the FD is ready.
        - Proactor model vs the reactor model of epoll/kqueue.
        - asyncio on Windows uses IOCP via ProactorEventLoop.

    Performance comparison (watching N sockets, K ready per call):
        select:  O(N) per call, FD limit ~1024
        poll:    O(N) per call, no FD limit
        epoll:   O(K) per call, no FD limit   <-- kernel tracks state
        kqueue:  O(K) per call, no FD limit   <-- kernel tracks state

=============================================================================
3. PYTHON's selectors MODULE -- PORTABLE I/O MULTIPLEXING
=============================================================================

    The `selectors` module (Python 3.4+) wraps select/poll/epoll/kqueue
    behind a uniform API.  It auto-selects the best backend for your OS:
        - Linux  -> EpollSelector
        - macOS  -> KqueueSelector
        - Others -> SelectSelector (fallback)

    API:
        sel = selectors.DefaultSelector()
        sel.register(sock, selectors.EVENT_READ, data=callback)
        events = sel.select(timeout=1.0)   # blocks until ready or timeout
        for key, mask in events:
            callback = key.data
            callback(key.fileobj, mask)
        sel.unregister(sock)
        sel.close()

=============================================================================
4. HOW asyncio USES THIS UNDER THE HOOD
=============================================================================

    asyncio.SelectorEventLoop (the default on Linux/macOS):
        1. Maintains a selectors.DefaultSelector instance.
        2. When you `await reader.read()`, the coroutine registers the
           socket's FD with the selector for EVENT_READ, then suspends.
        3. The event loop calls selector.select() -- this is where the
           thread actually blocks (efficiently, in the kernel).
        4. When data arrives, select() returns that FD as ready.
        5. The event loop resumes the coroutine that was waiting on it.

    This is why:
        - asyncio is single-threaded but handles thousands of connections.
        - A CPU-bound coroutine blocks the ENTIRE loop (no select() call).
        - asyncio.sleep() doesn't use time.sleep() -- it registers a timer
          with the event loop and yields.

=============================================================================
5. LEVEL-TRIGGERED vs EDGE-TRIGGERED
=============================================================================

    Level-triggered (default):
        select() reports a socket as ready AS LONG AS there is data in the
        buffer.  If you don't read all the data, it will be reported ready
        again on the next select() call.  Simpler, harder to miss data.

    Edge-triggered (epoll with EPOLLET):
        select() reports a socket as ready ONCE when new data arrives.  If
        you don't read ALL the data, you won't be notified again until MORE
        data arrives.  Faster (fewer wakeups) but you must drain the buffer
        completely on each notification.

    asyncio uses level-triggered by default.  Edge-triggered is an advanced
    optimisation used by high-performance servers (nginx, etc.).

    NOTE: Demo 2 in this file builds a socket-based event loop using the
    OS selector (epoll/kqueue) for real I/O readiness notification.  This
    is distinct from Day 43's coroutine scheduler, which uses generators
    and a sleep-heap with no sockets.  Day 43 teaches cooperative
    scheduling; this file teaches how the OS tells you when I/O is ready.

    INTERVIEW: "What is epoll and how does it differ from select?" -->
    epoll uses a kernel-maintained interest list with O(1) ready-event
    retrieval: you register FDs once with epoll_ctl, and epoll_wait
    returns ONLY the ready ones.  select copies the entire FD set to the
    kernel on every call, scans all of them (O(n)), and is limited to
    ~1024 FDs.  epoll scales to millions of connections; select breaks
    down past a few hundred.  kqueue (macOS/BSD) offers similar O(1)
    performance to epoll.

    INTERVIEW: "What is the difference between level-triggered and edge-triggered?" -->
    Level-triggered (default) re-reports a socket as ready on every
    select/epoll call as long as data remains in the buffer.  Edge-
    triggered reports it ONCE when new data arrives -- if you do not
    drain the buffer completely, you will not be notified again until
    more data comes.  Edge-triggered produces fewer wakeups but demands
    non-blocking reads in a loop until EAGAIN.  asyncio uses level-
    triggered by default; high-performance servers like nginx use edge.
"""

import selectors
import socket
import time
import threading
import sys


# ---------------------------------------------------------------------------
# Demo 1: Raw select-based echo server (low-level, educational)
# ---------------------------------------------------------------------------

def demo_raw_select():
    """Build a multi-client echo server using ONLY the selectors module.
    No asyncio, no threads -- one thread handles all clients."""

    print("=" * 65)
    print("DEMO 1: Multi-Client Echo Server with selectors (no threads)")
    print("=" * 65)

    sel = selectors.DefaultSelector()
    print(f"  Backend: {type(sel).__name__}")

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    server.setblocking(False)
    host, port = server.getsockname()
    print(f"  Server listening on {host}:{port}")

    client_count = [0]
    messages_echoed = [0]

    def accept_connection(sock, mask):
        conn, addr = sock.accept()
        conn.setblocking(False)
        client_count[0] += 1
        sel.register(conn, selectors.EVENT_READ, read_client)

    def read_client(conn, mask):
        try:
            data = conn.recv(1024)
        except ConnectionResetError:
            data = b""

        if data:
            conn.sendall(data)
            messages_echoed[0] += 1
        else:
            sel.unregister(conn)
            conn.close()

    sel.register(server, selectors.EVENT_READ, accept_connection)

    # Spawn test clients in a thread
    def run_clients():
        time.sleep(0.1)
        for i in range(3):
            c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            c.connect(("127.0.0.1", port))
            msg = f"Hello from client {i}".encode()
            c.sendall(msg)
            echo = c.recv(1024)
            print(f"  Client {i}: sent {msg!r}, got {echo!r}")
            c.close()
            time.sleep(0.05)
        # Send a signal to stop the server
        stopper = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        stopper.connect(("127.0.0.1", port))
        stopper.sendall(b"__STOP__")
        stopper.recv(1024)
        stopper.close()

    client_thread = threading.Thread(target=run_clients, daemon=True)
    client_thread.start()

    # Event loop -- this IS what asyncio does internally
    running = True
    while running:
        events = sel.select(timeout=2.0)
        for key, mask in events:
            callback = key.data
            callback(key.fileobj, mask)
            if messages_echoed[0] > 0 and messages_echoed[0] >= 4:
                running = False

    client_thread.join(timeout=2)
    server.close()
    sel.close()

    print(f"\n  Clients served: {client_count[0]}")
    print(f"  Messages echoed: {messages_echoed[0]}")
    print(f"  Threads used: 1 (server) + 1 (test driver) = 2")
    print(f"  Without multiplexing, we'd need 1 thread per client.\n")


# ---------------------------------------------------------------------------
# Demo 2: Building a socket-based event loop using selectors
# ---------------------------------------------------------------------------

def demo_mini_event_loop():
    """Build a socket-based event loop from scratch using selectors to show
    exactly what asyncio.run() does under the hood.

    NOTE: This is distinct from Day 43's coroutine scheduler, which uses
    generators and a sleep-heap with no sockets.  This event loop uses the
    OS selector (epoll/kqueue) to watch real socket FDs for I/O readiness."""

    print("=" * 65)
    print("DEMO 2: Socket-Based Event Loop -- What asyncio Does Under the Hood")
    print("=" * 65)

    class MiniEventLoop:
        """A toy event loop that demonstrates the core mechanics.

        Real asyncio adds: coroutine scheduling, timers, signal handling,
        error propagation, DNS resolution, TLS, and much more.  But the
        heart -- register FDs, select, dispatch callbacks -- is this."""

        def __init__(self):
            self._selector = selectors.DefaultSelector()
            self._timers = []    # (deadline, callback)
            self._ready = []     # callbacks ready to run now
            self._running = False

        def add_reader(self, fd, callback):
            """Register a file descriptor for read-readiness."""
            try:
                self._selector.register(fd, selectors.EVENT_READ, callback)
            except KeyError:
                self._selector.modify(fd, selectors.EVENT_READ, callback)

        def remove_reader(self, fd):
            try:
                self._selector.unregister(fd)
            except (KeyError, ValueError):
                pass

        def call_later(self, delay, callback):
            """Schedule a callback after `delay` seconds."""
            deadline = time.monotonic() + delay
            self._timers.append((deadline, callback))
            self._timers.sort(key=lambda x: x[0])

        def call_soon(self, callback):
            """Schedule a callback to run on the next loop iteration."""
            self._ready.append(callback)

        def stop(self):
            self._running = False

        def run_forever(self):
            """The core loop: run ready callbacks, poll for I/O, repeat."""
            self._running = True
            while self._running:
                # 1. Fire expired timers
                now = time.monotonic()
                while self._timers and self._timers[0][0] <= now:
                    _, cb = self._timers.pop(0)
                    self._ready.append(cb)

                # 2. Run all ready callbacks
                while self._ready:
                    cb = self._ready.pop(0)
                    cb()

                if not self._running:
                    break

                # 3. Calculate timeout for select
                if self._timers:
                    timeout = max(0, self._timers[0][0] - time.monotonic())
                elif self._selector.get_map():
                    timeout = 1.0
                else:
                    break

                # 4. Block in kernel waiting for I/O (THE key step)
                events = self._selector.select(timeout=timeout)
                for key, mask in events:
                    self._ready.append(key.data)

            self._selector.close()

    # Use the mini loop to run an echo server + clients
    loop = MiniEventLoop()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    server.setblocking(False)
    host, port = server.getsockname()

    events_log = []
    clients_done = [0]
    total_clients = 3

    def on_server_ready():
        conn, addr = server.accept()
        conn.setblocking(False)
        events_log.append(f"accepted {addr}")

        def on_client_data():
            data = conn.recv(1024)
            if data:
                conn.sendall(data)
                events_log.append(f"echoed {data!r}")
            else:
                loop.remove_reader(conn)
                conn.close()
                clients_done[0] += 1
                events_log.append("client disconnected")
                if clients_done[0] >= total_clients:
                    loop.remove_reader(server)
                    server.close()
                    loop.stop()

        loop.add_reader(conn, on_client_data)

    loop.add_reader(server, on_server_ready)

    # Test clients in a thread
    def run_clients():
        time.sleep(0.1)
        for i in range(total_clients):
            c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            c.connect(("127.0.0.1", port))
            c.sendall(f"ping-{i}".encode())
            c.recv(1024)
            c.close()
            time.sleep(0.05)

    t = threading.Thread(target=run_clients, daemon=True)
    t.start()

    print(f"  Running mini event loop on {host}:{port}...")
    loop.run_forever()
    t.join(timeout=2)

    print(f"  Events processed:")
    for e in events_log:
        print(f"    {e}")

    print(f"\n  This is the SAME pattern asyncio uses internally:")
    print(f"    1. Register FDs with the selector")
    print(f"    2. Call selector.select() -- block in kernel")
    print(f"    3. Dispatch callbacks for ready FDs")
    print(f"    4. Repeat\n")


# ---------------------------------------------------------------------------
# Demo 3: Comparing select vs epoll/kqueue performance characteristics
# ---------------------------------------------------------------------------

def demo_selector_backend_info():
    """Show which backend your OS uses and explain the performance
    implications."""

    print("=" * 65)
    print("DEMO 3: Your System's I/O Multiplexing Backend")
    print("=" * 65)

    sel = selectors.DefaultSelector()
    backend = type(sel).__name__
    sel.close()

    available = []
    if hasattr(selectors, "EpollSelector"):
        available.append("EpollSelector (Linux)")
    if hasattr(selectors, "KqueueSelector"):
        available.append("KqueueSelector (macOS/BSD)")
    if hasattr(selectors, "PollSelector"):
        available.append("PollSelector (Unix)")
    if hasattr(selectors, "SelectSelector"):
        available.append("SelectSelector (everywhere)")

    print(f"  Your OS:           {sys.platform}")
    print(f"  Default backend:   {backend}")
    print(f"  Available backends:")
    for b in available:
        print(f"    - {b}")

    print(f"""
  Performance at scale (watching N sockets, K ready):
    ┌──────────────────┬─────────────┬──────────────┬────────────┐
    │ Mechanism        │ per-call    │ FD limit     │ Setup cost │
    ├──────────────────┼─────────────┼──────────────┼────────────┤
    │ select           │ O(N)        │ ~1024        │ copy each  │
    │ poll             │ O(N)        │ unlimited    │ copy each  │
    │ epoll            │ O(K)        │ unlimited    │ one-time   │
    │ kqueue           │ O(K)        │ unlimited    │ one-time   │
    └──────────────────┴─────────────┴──────────────┴────────────┘

  asyncio uses {backend} on this machine, so:""")

    if "Epoll" in backend or "Kqueue" in backend:
        print(f"    ✓ O(ready-count) per event loop tick -- scales to 100k+ connections")
    elif "Poll" in backend:
        print(f"    ~ O(total-watched) per tick -- fine for thousands, not millions")
    else:
        print(f"    △ O(total-watched) per tick, limited to ~1024 FDs")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Level-triggered vs edge-triggered behavior
# ---------------------------------------------------------------------------

def demo_level_vs_edge():
    """Illustrate the difference between level-triggered and edge-triggered
    notifications using a pipe (simpler than sockets for this demo)."""

    print("=" * 65)
    print("DEMO 4: Level-Triggered vs Edge-Triggered (conceptual)")
    print("=" * 65)

    r, w = socket.socketpair()
    r.setblocking(False)
    w.setblocking(False)

    sel = selectors.DefaultSelector()
    sel.register(r, selectors.EVENT_READ)

    # Write data
    w.sendall(b"Hello World")
    time.sleep(0.05)

    # Level-triggered: select returns ready each time there's data in buffer
    ready_count = 0
    for _ in range(3):
        events = sel.select(timeout=0.01)
        if events:
            ready_count += 1
            # Intentionally read only 5 bytes, leaving data in buffer
            data = r.recv(5)

    print(f"  Level-triggered behavior:")
    print(f"    Wrote 11 bytes, read 5 bytes per select call")
    print(f"    select() returned ready {ready_count}/3 times")
    print(f"    --> Keeps reporting ready as long as buffer has data")

    # Drain remaining data
    try:
        while r.recv(1024):
            pass
    except BlockingIOError:
        pass

    print(f"""
  Edge-triggered (epoll with EPOLLET, not default):
    select() would return ready ONCE when data arrives.
    If you don't drain the buffer completely, remaining data
    is "invisible" until MORE new data arrives.
    --> Forces you to read in a loop until EWOULDBLOCK.
    --> Fewer wakeups but more complex application code.

  asyncio uses LEVEL-TRIGGERED -- simpler and less error-prone.
""")

    sel.unregister(r)
    sel.close()
    r.close()
    w.close()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 50: I/O MULTIPLEXING -- The Engine Under asyncio")
    print("*" * 65)
    print()

    demo_selector_backend_info()
    demo_raw_select()
    demo_mini_event_loop()
    demo_level_vs_edge()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. I/O MULTIPLEXING IS THE CORE OF asyncio
       asyncio's event loop calls selector.select() to efficiently wait
       for I/O readiness across many sockets on a single thread.  When
       you "await reader.read()", the coroutine suspends and the FD is
       registered with the selector.  When data arrives, the coroutine
       resumes.

    2. THE EVOLUTION: select → poll → epoll/kqueue
       select:  O(N) per call, ~1024 FD limit.  Fine for small servers.
       poll:    O(N) per call, no limit.  Better but still linear scan.
       epoll/kqueue: O(ready) per call.  Kernel tracks the interest set.
       Python's selectors module picks the best one for your OS.

    3. LEVEL vs EDGE TRIGGERED
       Level: "is there data?" -- returns ready as long as buffer ≠ empty.
       Edge:  "did new data arrive?" -- returns ready once per arrival.
       asyncio uses level-triggered.  Edge-triggered is an optimisation
       for C-level servers like nginx.

    4. WHY THIS MATTERS FOR YOUR CODE
       - A CPU-bound coroutine blocks the event loop because it never
         reaches selector.select().  Use run_in_executor().
       - asyncio can handle 10k+ connections because the kernel does the
         waiting, not Python.  Each connection is just a registered FD.
       - Understanding this layer helps you debug asyncio performance:
         if select() is never called, your loop is starved.

    5. THE selectors MODULE IS USABLE DIRECTLY
       You don't need asyncio to use I/O multiplexing.  The selectors
       module gives you a clean, portable API.  Useful for simple
       networking code where asyncio is overkill.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: selectors — high-level epoll/kqueue readiness API
#   https://docs.python.org/3/library/selectors.html
# - Python docs: select (epoll objects) — edge- vs level-triggered polling of
#   many fds
#   https://docs.python.org/3/library/select.html#epoll-objects
# - Dan Kegel — "The C10K problem" -- why event-driven I/O exists
#   http://www.kegel.com/c10k.html
# =============================================================================

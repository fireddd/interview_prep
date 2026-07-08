"""
Day 54: epoll Deep Dive (and kqueue on macOS)
==============================================

epoll is Linux's high-performance I/O event notification mechanism.
On macOS/BSD, the equivalent is kqueue. Both provide O(1) event delivery
for ready file descriptors, making them the backbone of every serious
event loop (nginx, Redis, Node.js, HFT matching engines).

=============================================================================
SELECT vs POLL vs EPOLL COMPARISON
=============================================================================

    +-----------+----------+---------+-----------+----------------------------+
    | Mechanism | fd limit | Kernel  | Ready-set | Complexity per wait call   |
    +-----------+----------+---------+-----------+----------------------------+
    | select()  | FD_SETSIZE| Copy   | Scan all  | O(n) where n = max fd      |
    |           | (1024)   | in/out  | each time | Must rebuild fd_sets       |
    +-----------+----------+---------+-----------+----------------------------+
    | poll()    | No limit | Copy    | Scan all  | O(n) where n = nfds        |
    |           |          | in/out  | each time | No rebuild, but still scan |
    +-----------+----------+---------+-----------+----------------------------+
    | epoll     | No limit | Register| Return    | O(k) where k = ready fds   |
    |           |          | once    | only ready| Registration is one-time   |
    +-----------+----------+---------+-----------+----------------------------+
    | kqueue    | No limit | Register| Return    | O(k) where k = ready fds   |
    |           |          | once    | only ready| BSD equivalent of epoll     |
    +-----------+----------+---------+-----------+----------------------------+

    Why this matters for HFT:
    - With 10,000 monitored connections, select/poll scan ALL 10,000 each call
    - epoll/kqueue only return the 3-5 that are actually ready
    - At microsecond timescales, O(n) vs O(k) is the difference between
      processing a market data update in 2us vs 200us

=============================================================================
EPOLL INTERNALS (Linux)
=============================================================================

    +------------------------------------------------------+
    |                    epoll instance                      |
    |                                                      |
    |  +------------------+    +------------------------+  |
    |  |   Red-Black Tree |    |      Ready List        |  |
    |  |  (monitored fds) |    |  (doubly-linked list)  |  |
    |  |                  |    |                        |  |
    |  |    [fd=5]        |    |  [fd=7] -> [fd=12] ->  |  |
    |  |   /      \\       |    |     (these have data)  |  |
    |  | [fd=3]  [fd=7]   |    +------------------------+  |
    |  |  / \\      \\      |                                |
    |  |[2] [4]   [12]   |    +------------------------+  |
    |  +------------------+    |     Wait Queue         |  |
    |                          |  (blocked threads)     |  |
    |  epoll_ctl(ADD/MOD/DEL)  |  [thread1] [thread2]   |  |
    |  modifies the rbtree     +------------------------+  |
    |                                                      |
    |  epoll_wait() sleeps on  wait queue, woken when      |
    |  ready list becomes non-empty                        |
    +------------------------------------------------------+

    Flow:
    1. epoll_ctl(EPOLL_CTL_ADD, fd, events) -> insert into rbtree
    2. Kernel callback fires when fd becomes ready -> move to ready list
    3. epoll_wait() -> drain ready list, copy to user, return count

=============================================================================
LEVEL-TRIGGERED vs EDGE-TRIGGERED
=============================================================================

    Level-Triggered (default):
    - epoll_wait returns fd as long as condition is true
    - "There IS data to read" (persistent notification)
    - Safe: if you don't read everything, you'll be notified again
    - More syscalls: may return the same fd multiple times

    Edge-Triggered (EPOLLET):
    - epoll_wait returns fd only when state CHANGES
    - "New data ARRIVED" (one-shot notification)
    - Dangerous: must read ALL data or you'll miss the notification
    - Fewer syscalls: each event delivered exactly once

    Time -->
    Data in buffer: [0][0][5][5][5][8][8][3][3][0][0]

    Level-triggered:         E  E  E  E  E  E  E
                            (fires every wait while data > 0)

    Edge-triggered:          E        E     E
                            (fires only on 0->5, 5->8, 8->3 transitions)

    EPOLLET rule: When edge-triggered fires, you MUST read in a loop
    until EAGAIN, otherwise remaining data is "stuck" with no new event.

=============================================================================
EPOLLONESHOT AND THUNDERING HERD
=============================================================================

    Thundering Herd Problem:
    - Multiple threads call epoll_wait() on same epoll instance
    - One fd becomes ready
    - ALL threads wake up (in level-triggered mode)
    - Only one thread can actually handle the fd
    - Wasted CPU from spurious wakeups

    Solution: EPOLLONESHOT
    - After an event is delivered, the fd is disabled
    - Must re-arm with epoll_ctl(EPOLL_CTL_MOD) after handling
    - Guarantees exactly one thread handles each event
    - Critical for multi-threaded HFT event loops

    Linux 4.5+ also has EPOLLEXCLUSIVE:
    - Only wake one thread (kernel chooses)
    - Less overhead than EPOLLONESHOT (no re-arm needed)
    - But less control over thread affinity

=============================================================================
INTERVIEW QUESTIONS & ANSWERS
=============================================================================

Q1: Why is epoll preferred over select/poll for HFT event loops?
A1: epoll_wait is O(k) where k = number of ready fds, while select/poll
    are O(n) where n = total monitored fds. In HFT, you monitor thousands
    of market data feeds but only a few are active at any instant. epoll
    returns only the ready ones. Additionally, epoll uses a registration
    model (epoll_ctl once) vs select requiring fd_set reconstruction on
    every call. The ready list is maintained by kernel callbacks, avoiding
    the linear scan entirely.

Q2: When would you use edge-triggered vs level-triggered in HFT?
A2: Edge-triggered (EPOLLET) is preferred in HFT because: (1) It generates
    fewer events -- one notification per state change vs continuous
    notifications. (2) It forces the application to drain the buffer
    completely, which naturally leads to processing all available market
    data in a burst, reducing syscall overhead. (3) Combined with
    EPOLLONESHOT, it prevents multiple threads from competing for the
    same fd. The downside is complexity -- you MUST handle EAGAIN properly
    or you'll miss data.

Q3: What is the thundering herd problem and how does EPOLLONESHOT solve it?
A3: When multiple threads wait on the same epoll instance, a single ready
    event can wake all threads (level-triggered) or multiple threads
    (implementation-dependent). EPOLLONESHOT ensures that after an event
    is delivered to one thread, the fd is automatically disabled until
    explicitly re-armed with epoll_ctl(MOD). This guarantees exactly-once
    delivery per event, eliminating wasted wakeups. The tradeoff is the
    overhead of the re-arm syscall.

Q4: How does kqueue differ from epoll?
A4: kqueue (BSD/macOS) is functionally similar to epoll but has key
    differences: (1) kqueue can monitor more event types (files, processes,
    signals, timers) vs epoll's fd-only focus. (2) kqueue batch-registers
    changes and retrieves events in a single kevent() call. (3) kqueue
    uses a filter-based model (EVFILT_READ, EVFILT_WRITE) vs epoll's
    bitmask (EPOLLIN, EPOLLOUT). Both are O(k) for ready events. For
    HFT on Linux, epoll is the only option; on macOS/FreeBSD, kqueue.

Q5: What happens if you forget to read until EAGAIN in edge-triggered mode?
A5: The data remains in the kernel buffer, but no new event will be
    generated until MORE data arrives (a new edge). If the remote end is
    waiting for your response before sending more data, you have a deadlock:
    you're waiting for an event that will never come because you didn't
    drain the buffer. This is the #1 bug in edge-triggered code.

KEY TAKEAWAYS FOR HFT
=====================
- epoll/kqueue: O(k) for ready fds vs O(n) for select/poll
- Edge-triggered + EPOLLONESHOT = optimal for multi-threaded event loops
- Always drain the buffer on edge-triggered events (read until EAGAIN)
- Internal rbtree + ready list + wait queue make epoll efficient
- kqueue on macOS/BSD, epoll on Linux -- same concept, different API
- Real HFT systems often bypass the kernel entirely (DPDK/kernel bypass)
"""

import socket
import select
import threading
import time
import sys
import os
import struct
import errno

# =============================================================================
# DEMO 1: select()-Based Echo Server (Cross-Platform)
# =============================================================================

def demo_1_select_echo_server():
    """Build a multi-client echo server using select() -- works everywhere."""

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    server.setblocking(False)
    port = server.getsockname()[1]

    print(f"  select() echo server on 127.0.0.1:{port}")

    stop_event = threading.Event()
    stats = {"total_msgs": 0, "max_clients": 0}

    def run_server():
        inputs = [server]
        outputs = []
        client_buffers = {}  # fd -> pending data

        while not stop_event.is_set():
            try:
                readable, writable, exceptional = select.select(
                    inputs, outputs, inputs, 0.2  # 200ms timeout
                )
            except (ValueError, OSError):
                break

            for s in readable:
                if s is server:
                    # New connection
                    try:
                        conn, addr = s.accept()
                        conn.setblocking(False)
                        inputs.append(conn)
                        client_buffers[conn] = b""
                        current = len(inputs) - 1  # exclude server
                        stats["max_clients"] = max(stats["max_clients"], current)
                    except OSError:
                        pass
                else:
                    # Data from existing client
                    try:
                        data = s.recv(4096)
                        if data:
                            client_buffers[s] += data
                            if s not in outputs:
                                outputs.append(s)
                            stats["total_msgs"] += 1
                        else:
                            # Client disconnected
                            if s in outputs:
                                outputs.remove(s)
                            inputs.remove(s)
                            del client_buffers[s]
                            s.close()
                    except OSError:
                        if s in outputs:
                            outputs.remove(s)
                        if s in inputs:
                            inputs.remove(s)
                        if s in client_buffers:
                            del client_buffers[s]
                        s.close()

            for s in writable:
                if s in client_buffers and client_buffers[s]:
                    try:
                        sent = s.send(client_buffers[s])
                        client_buffers[s] = client_buffers[s][sent:]
                        if not client_buffers[s]:
                            outputs.remove(s)
                    except OSError:
                        if s in outputs:
                            outputs.remove(s)
                        if s in inputs:
                            inputs.remove(s)
                        if s in client_buffers:
                            del client_buffers[s]
                        s.close()

            for s in exceptional:
                if s in inputs:
                    inputs.remove(s)
                if s in outputs:
                    outputs.remove(s)
                if s in client_buffers:
                    del client_buffers[s]
                s.close()

        # Cleanup
        for s in inputs:
            s.close()

    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()
    time.sleep(0.1)

    # Connect multiple clients
    NUM_CLIENTS = 5
    clients = []
    for i in range(NUM_CLIENTS):
        c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c.connect(("127.0.0.1", port))
        clients.append(c)

    print(f"  Connected {NUM_CLIENTS} clients simultaneously")

    # Each client sends a message
    for i, c in enumerate(clients):
        msg = f"Client-{i}: Hello from select() demo"
        c.sendall(msg.encode())

    time.sleep(0.2)

    # Receive echoes
    for i, c in enumerate(clients):
        c.settimeout(1.0)
        try:
            data = c.recv(4096)
            print(f"  Client-{i} received echo: {data.decode()[:50]}")
        except socket.timeout:
            print(f"  Client-{i} timeout")
        c.close()

    stop_event.set()
    server_thread.join(timeout=2)
    print(f"  Stats: {stats['total_msgs']} messages, peak {stats['max_clients']} concurrent")
    print(f"  Limitation: select() scans ALL {NUM_CLIENTS} fds every iteration (O(n))")


# =============================================================================
# DEMO 2: Platform-Native Event Loop (epoll on Linux, kqueue on macOS)
# =============================================================================

def demo_2_native_event_loop():
    """Build an echo server using the platform's best I/O multiplexer."""

    IS_LINUX = sys.platform.startswith("linux")
    IS_MACOS = sys.platform == "darwin"

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    server.setblocking(False)
    port = server.getsockname()[1]

    stop_event = threading.Event()
    stats = {"events_processed": 0}

    if IS_LINUX:
        print(f"  epoll echo server on 127.0.0.1:{port}")

        def run_server():
            ep = select.epoll()
            ep.register(server.fileno(), select.EPOLLIN)
            fd_to_socket = {server.fileno(): server}
            responses = {}

            try:
                while not stop_event.is_set():
                    events = ep.poll(timeout=0.2)
                    for fd, event in events:
                        stats["events_processed"] += 1
                        if fd == server.fileno():
                            conn, addr = server.accept()
                            conn.setblocking(False)
                            ep.register(conn.fileno(), select.EPOLLIN)
                            fd_to_socket[conn.fileno()] = conn
                            responses[conn.fileno()] = b""
                        elif event & select.EPOLLIN:
                            s = fd_to_socket.get(fd)
                            if s:
                                data = s.recv(4096)
                                if data:
                                    responses[fd] = data
                                    ep.modify(fd, select.EPOLLOUT)
                                else:
                                    ep.unregister(fd)
                                    s.close()
                                    del fd_to_socket[fd]
                                    responses.pop(fd, None)
                        elif event & select.EPOLLOUT:
                            s = fd_to_socket.get(fd)
                            if s and fd in responses:
                                s.send(responses[fd])
                                responses[fd] = b""
                                ep.modify(fd, select.EPOLLIN)
            finally:
                ep.close()
                for s in fd_to_socket.values():
                    s.close()

    elif IS_MACOS:
        print(f"  kqueue echo server on 127.0.0.1:{port}")

        def run_server():
            kq = select.kqueue()
            # Register server socket for read events
            kevent = select.kevent(
                server.fileno(),
                filter=select.KQ_FILTER_READ,
                flags=select.KQ_EV_ADD
            )
            kq.control([kevent], 0, 0)
            fd_to_socket = {server.fileno(): server}
            responses = {}

            try:
                while not stop_event.is_set():
                    events = kq.control(None, 32, 0.2)  # max 32 events, 200ms timeout
                    for ev in events:
                        stats["events_processed"] += 1
                        fd = ev.ident

                        if fd == server.fileno():
                            conn, addr = server.accept()
                            conn.setblocking(False)
                            fd_to_socket[conn.fileno()] = conn
                            responses[conn.fileno()] = b""
                            # Register for read
                            ke = select.kevent(
                                conn.fileno(),
                                filter=select.KQ_FILTER_READ,
                                flags=select.KQ_EV_ADD
                            )
                            kq.control([ke], 0, 0)
                        elif ev.filter == select.KQ_FILTER_READ:
                            s = fd_to_socket.get(fd)
                            if s:
                                try:
                                    data = s.recv(4096)
                                    if data:
                                        responses[fd] = data
                                        # Register for write
                                        ke = select.kevent(
                                            fd,
                                            filter=select.KQ_FILTER_WRITE,
                                            flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT
                                        )
                                        kq.control([ke], 0, 0)
                                    else:
                                        ke = select.kevent(
                                            fd,
                                            filter=select.KQ_FILTER_READ,
                                            flags=select.KQ_EV_DELETE
                                        )
                                        try:
                                            kq.control([ke], 0, 0)
                                        except OSError:
                                            pass
                                        s.close()
                                        del fd_to_socket[fd]
                                        responses.pop(fd, None)
                                except OSError:
                                    s.close()
                                    del fd_to_socket[fd]
                                    responses.pop(fd, None)
                        elif ev.filter == select.KQ_FILTER_WRITE:
                            s = fd_to_socket.get(fd)
                            if s and fd in responses and responses[fd]:
                                try:
                                    s.send(responses[fd])
                                    responses[fd] = b""
                                except OSError:
                                    pass
            finally:
                kq.close()
                for s in fd_to_socket.values():
                    s.close()
    else:
        print(f"  Unsupported platform: {sys.platform}")
        return

    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()
    time.sleep(0.1)

    # Test with clients
    NUM_CLIENTS = 5
    for i in range(NUM_CLIENTS):
        c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c.connect(("127.0.0.1", port))
        msg = f"Client-{i}: Testing {'epoll' if IS_LINUX else 'kqueue'}"
        c.sendall(msg.encode())
        c.settimeout(1.0)
        try:
            data = c.recv(4096)
            print(f"  Client-{i} echo: {data.decode()[:50]}")
        except socket.timeout:
            print(f"  Client-{i} timeout")
        c.close()

    stop_event.set()
    server_thread.join(timeout=2)
    mech = "epoll" if IS_LINUX else "kqueue"
    print(f"  {mech} processed {stats['events_processed']} events")
    print(f"  Key: {mech} only returns READY fds -- no scanning all monitored fds")


# =============================================================================
# DEMO 3: Level-Triggered vs Edge-Triggered Behavior (Simulated)
# =============================================================================

def demo_3_lt_vs_et():
    """Demonstrate the difference between LT and ET semantics."""

    print("  Simulating Level-Triggered vs Edge-Triggered behavior:")
    print()

    # Simulate a buffer that receives data over time
    # Each step: data arrives, then we call "wait" and optionally "read"

    class SimBuffer:
        def __init__(self):
            self.data = 0
            self.prev_data = 0

        def add(self, amount):
            self.prev_data = self.data
            self.data += amount

        def read(self, amount):
            taken = min(amount, self.data)
            self.data -= taken
            return taken

        def level_triggered_ready(self):
            """Returns True if there IS data (state-based)."""
            return self.data > 0

        def edge_triggered_ready(self):
            """Returns True only if data increased (transition-based)."""
            return self.data > self.prev_data

    buf = SimBuffer()

    # Scenario: data arrives, partial read, more data arrives
    steps = [
        ("arrive", 100, "100 bytes arrive"),
        ("wait", 0, "check for events"),
        ("read", 30, "read 30 bytes (70 remain)"),
        ("wait", 0, "check for events again"),
        ("wait", 0, "check again without reading"),
        ("arrive", 50, "50 more bytes arrive"),
        ("wait", 0, "check for events"),
        ("read", 120, "read all remaining (drain)"),
        ("wait", 0, "check for events"),
    ]

    lt_events = []
    et_events = []

    print(f"  {'Step':<8} {'Action':<30} {'Buf':>5} {'LT':>6} {'ET':>6}")
    print(f"  {'-'*8} {'-'*30} {'-'*5} {'-'*6} {'-'*6}")

    for i, (action, amount, desc) in enumerate(steps):
        if action == "arrive":
            buf.add(amount)
        elif action == "read":
            buf.read(amount)
            buf.prev_data = buf.data  # no edge from reading

        if action == "wait":
            lt = buf.level_triggered_ready()
            et = buf.edge_triggered_ready()
            lt_str = "EVENT" if lt else "-"
            et_str = "EVENT" if et else "-"
            lt_events.append(lt)
            et_events.append(et)
            # After checking ET, reset edge detection
            buf.prev_data = buf.data
        else:
            lt_str = ""
            et_str = ""

        print(f"  {i:<8} {desc:<30} {buf.data:>5} {lt_str:>6} {et_str:>6}")

    lt_count = sum(1 for e in lt_events if e)
    et_count = sum(1 for e in et_events if e)
    print(f"\n  Level-triggered events: {lt_count}")
    print(f"  Edge-triggered events:  {et_count}")
    print(f"\n  Key insight: LT fires repeatedly while data exists.")
    print(f"  ET fires only on NEW data arrival -- miss a read, miss the event!")
    print(f"  ET rule: ALWAYS read until EAGAIN after receiving an event.")


# =============================================================================
# DEMO 4: Benchmark select vs Native Multiplexer (Simulated Scaling)
# =============================================================================

def demo_4_benchmark_scaling():
    """Compare the cost of select() vs epoll/kqueue as fd count grows."""

    IS_LINUX = sys.platform.startswith("linux")
    IS_MACOS = sys.platform == "darwin"
    mech_name = "epoll" if IS_LINUX else "kqueue" if IS_MACOS else "poll"

    print(f"  Benchmarking select() vs {mech_name} with increasing fd count:")
    print()

    fd_counts = [10, 50, 100, 200, 500]
    results = []

    for n in fd_counts:
        # Create n socket pairs
        pairs = []
        for _ in range(n):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            port = s.getsockname()[1]

            c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            c.connect(("127.0.0.1", port))
            a, _ = s.accept()
            a.setblocking(False)
            c.setblocking(False)
            pairs.append((s, c, a))  # server_listen, client, accepted

        # Make one fd ready by sending data through one pair
        pairs[0][1].send(b"X")
        time.sleep(0.01)

        read_fds = [a for (_, _, a) in pairs]

        # Benchmark select()
        if n <= 500:  # select has practical limits
            ITERATIONS = 200
            start = time.perf_counter_ns()
            for _ in range(ITERATIONS):
                r, _, _ = select.select(read_fds, [], [], 0)
            select_ns = (time.perf_counter_ns() - start) / ITERATIONS
        else:
            select_ns = float("inf")

        # Benchmark native multiplexer
        if IS_LINUX:
            ep = select.epoll()
            for fd in read_fds:
                ep.register(fd.fileno(), select.EPOLLIN)
            start = time.perf_counter_ns()
            for _ in range(ITERATIONS):
                ep.poll(timeout=0)
            native_ns = (time.perf_counter_ns() - start) / ITERATIONS
            ep.close()
        elif IS_MACOS:
            kq = select.kqueue()
            kevents = [
                select.kevent(fd.fileno(), filter=select.KQ_FILTER_READ,
                              flags=select.KQ_EV_ADD)
                for fd in read_fds
            ]
            kq.control(kevents, 0, 0)
            start = time.perf_counter_ns()
            for _ in range(ITERATIONS):
                kq.control(None, n, 0)
            native_ns = (time.perf_counter_ns() - start) / ITERATIONS
            kq.close()
        else:
            native_ns = select_ns

        results.append((n, select_ns, native_ns))

        # Cleanup
        for (s, c, a) in pairs:
            a.close()
            c.close()
            s.close()

    # Print results
    print(f"  {'FDs':>6} {'select (us)':>14} {f'{mech_name} (us)':>14} {'Speedup':>10}")
    print(f"  {'-'*6} {'-'*14} {'-'*14} {'-'*10}")
    for n, sel_ns, nat_ns in results:
        speedup = sel_ns / nat_ns if nat_ns > 0 else 0
        print(f"  {n:>6} {sel_ns/1000:>14.2f} {nat_ns/1000:>14.2f} {speedup:>9.1f}x")

    print(f"\n  As fd count grows, {mech_name} maintains near-constant cost")
    print(f"  while select() cost grows linearly with total monitored fds.")


# =============================================================================
# DEMO 5: Thundering Herd Problem (Conceptual Demonstration)
# =============================================================================

def demo_5_thundering_herd():
    """Demonstrate the thundering herd problem with multiple waiting threads."""

    print("  Thundering Herd Demonstration:")
    print("  Multiple threads wait for events; only one can handle each event.")
    print()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    port = server.getsockname()[1]

    # Track which threads wake up and which actually handle work
    wake_log = []  # list of (thread_id, timestamp, got_work)
    lock = threading.Lock()
    stop_event = threading.Event()

    NUM_THREADS = 4

    def worker(thread_id):
        """Each worker uses select() to wait for the server socket."""
        while not stop_event.is_set():
            try:
                readable, _, _ = select.select([server], [], [], 0.3)
            except (OSError, ValueError):
                break

            if readable:
                wake_time = time.perf_counter()
                got_work = False
                try:
                    conn, addr = server.accept()
                    got_work = True
                    # Process the connection
                    data = conn.recv(1024)
                    conn.sendall(b"OK")
                    conn.close()
                except OSError:
                    # Another thread got it first
                    pass

                with lock:
                    wake_log.append((thread_id, wake_time, got_work))

    # Start worker threads
    threads = []
    for i in range(NUM_THREADS):
        t = threading.Thread(target=worker, args=(i,), daemon=True)
        t.start()
        threads.append(t)

    time.sleep(0.2)

    # Send connections one at a time
    NUM_CONNECTIONS = 8
    for i in range(NUM_CONNECTIONS):
        c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c.connect(("127.0.0.1", port))
        c.sendall(f"Request-{i}".encode())
        c.settimeout(1.0)
        try:
            c.recv(1024)
        except socket.timeout:
            pass
        c.close()
        time.sleep(0.05)  # Small gap between connections

    time.sleep(0.3)
    stop_event.set()
    for t in threads:
        t.join(timeout=2)
    server.close()

    # Analyze results
    total_wakes = len(wake_log)
    useful_wakes = sum(1 for _, _, got in wake_log if got)
    wasted_wakes = total_wakes - useful_wakes

    print(f"  {NUM_CONNECTIONS} connections, {NUM_THREADS} waiting threads:")
    print(f"  Total thread wakeups:  {total_wakes}")
    print(f"  Useful wakeups:        {useful_wakes}")
    print(f"  Wasted wakeups:        {wasted_wakes}")
    if total_wakes > 0:
        waste_pct = wasted_wakes / total_wakes * 100
        print(f"  Waste ratio:           {waste_pct:.1f}%")

    # Show per-thread stats
    print(f"\n  Per-thread breakdown:")
    for tid in range(NUM_THREADS):
        thread_wakes = [(t, g) for (i, t, g) in wake_log if i == tid]
        useful = sum(1 for _, g in thread_wakes if g)
        print(f"    Thread-{tid}: {len(thread_wakes)} wakes, {useful} useful")

    print(f"\n  Solution: EPOLLONESHOT (Linux) / EV_ONESHOT (kqueue)")
    print(f"    -> Disables fd after event delivery, preventing thundering herd")
    print(f"    -> Thread must re-arm fd with epoll_ctl(MOD) after handling")
    print(f"  Alternative: EPOLLEXCLUSIVE (Linux 4.5+) wakes exactly one thread")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  Day 54: epoll Deep Dive (and kqueue on macOS)")
    print("=" * 70)

    print("\n[Demo 1: select()-Based Echo Server]")
    demo_1_select_echo_server()

    print("\n[Demo 2: Platform-Native Event Loop (epoll/kqueue)]")
    demo_2_native_event_loop()

    print("\n[Demo 3: Level-Triggered vs Edge-Triggered]")
    demo_3_lt_vs_et()

    print("\n[Demo 4: Benchmark select vs epoll/kqueue Scaling]")
    demo_4_benchmark_scaling()

    print("\n[Demo 5: Thundering Herd Problem]")
    demo_5_thundering_herd()

    print("\n" + "=" * 70)
    print("  Key Takeaways:")
    print("  - select() is O(n), epoll/kqueue is O(k) for k ready fds")
    print("  - Edge-triggered: fewer events but MUST drain buffer fully")
    print("  - EPOLLONESHOT prevents thundering herd in multi-threaded servers")
    print("  - kqueue (macOS) and epoll (Linux) are conceptually equivalent")
    print("  - Real HFT event loops use edge-triggered + busy polling")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - epoll(7) — level- vs edge-triggered readiness notification, EPOLLONESHOT
#   / EPOLLEXCLUSIVE, and the C10K workhorse.
#   https://man7.org/linux/man-pages/man7/epoll.7.html
# - Marek Majkowski, "Epoll Is Fundamentally Broken 1/2" (2017) — why a
#   closed fd can keep firing events and the fd-vs-file-description trap.
#   https://idea.popcount.org/2017-02-20-epoll-is-fundamentally-broken-12/
# - Marek Majkowski, "Epoll Is Fundamentally Broken 2/2" (2017) — level-
#   triggered thundering herd and load balancing across worker threads.
#   https://idea.popcount.org/2017-03-20-epoll-is-fundamentally-broken-22/
# =============================================================================

"""
Exercise -- Day 54: epoll Deep Dive (and kqueue on macOS)
==========================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_54.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why is epoll/kqueue preferred over select() for HFT event loops?
    A) epoll uses less memory than select
    B) epoll supports UDP while select does not
    C) epoll returns only ready fds in O(k) where k is the number of ready
       fds, while select scans all monitored fds in O(n) every call
    D) epoll works on all operating systems while select is Linux-only

Q2: What happens if you use edge-triggered mode (EPOLLET / EV_CLEAR) and
    do NOT read until EAGAIN/EWOULDBLOCK?
    A) The kernel automatically switches to level-triggered mode
    B) The event fires repeatedly until data is consumed
    C) You miss subsequent data -- no new event fires until the next
       state transition (new data arrival), leaving unread data stranded
    D) The socket is automatically closed by the kernel

Q3: What data structures does epoll use internally in the Linux kernel?
    A) A hash table for monitoring and an array for results
    B) A red-black tree for the interest set and a linked list for the
       ready list
    C) A linked list for monitoring and a binary heap for priorities
    D) A B-tree for monitoring and a ring buffer for results

Q4: How does EPOLLONESHOT prevent the thundering herd problem?
    A) It closes the fd after one event so only one thread can use it
    B) After one event fires, the fd is disabled in epoll until explicitly
       re-armed with EPOLL_CTL_MOD, so only one thread handles each event
    C) It locks the fd so other threads cannot access it
    D) It removes the fd from the kernel entirely

Q5: What is the key difference between Linux epoll and BSD/macOS kqueue?
    A) kqueue cannot monitor sockets, only files
    B) epoll monitors only one event type per fd, while kqueue can monitor
       multiple event types (read, write, signal, timer, process) through
       a single interface using kevents
    C) kqueue is significantly slower than epoll in all benchmarks
    D) epoll supports edge-triggered mode but kqueue does not

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  select() must copy the entire fd_set to the kernel and scan every
        fd on each call -- O(n). epoll uses epoll_ctl() to register fds once
        into a red-black tree; epoll_wait() returns only the fds that are
        ready -- O(k). For 10,000 fds with 5 active, select scans 10,000
        while epoll returns 5.

Q2 = C  Edge-triggered mode fires only on state transitions (e.g., new data
        arriving). If you read only part of the buffer, no new event fires
        until MORE data arrives. The unread bytes are silently stranded.
        The correct pattern: read() in a loop until EAGAIN.

Q3 = B  The interest set (all monitored fds) is stored in a red-black tree
        for O(log n) add/remove. When an fd becomes ready (via a callback
        installed in the socket's wait queue), it is placed on a doubly-
        linked ready list. epoll_wait() drains this ready list.

Q4 = B  With EPOLLONESHOT, after an event fires the fd is automatically
        disabled in the epoll interest set. Only the thread that received
        the event processes it. After processing, the thread re-arms the
        fd with EPOLL_CTL_MOD. This prevents multiple threads from waking
        for the same event.

Q5 = B  kqueue is more general: a single kqueue fd can monitor sockets,
        files, signals, timers, process exits, and filesystem changes via
        different filter types (EVFILT_READ, EVFILT_WRITE, EVFILT_SIGNAL,
        EVFILT_TIMER, EVFILT_PROC, EVFILT_VNODE). epoll monitors only fds.
        Both support edge-triggered mode.
"""

import socket
import select
import threading
import time
import struct
import sys
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Build a select()-Based Echo Server
# =============================================================================
def exercise_1():
    """TODO: Build an echo server using select() that handles multiple clients.

    Requirements:
    - Server listens on a free port, uses select() to multiplex I/O
    - Maintain a list of connected client sockets
    - When a client sends data, echo it back
    - When a client disconnects, remove it from the list
    - Spawn N client threads (e.g., 5), each sending M messages
    - Report total messages echoed and any errors
    - Show the O(n) nature: select rebuilds fd_set every iteration
    """
    pass


# =============================================================================
# EXERCISE 2: Platform-Native Event Loop (kqueue on macOS, epoll on Linux)
# =============================================================================
def exercise_2():
    """TODO: Build the same echo server using the platform-native API.

    Requirements:
    - Detect platform: use select.kqueue() on macOS, select.epoll() on Linux
    - Register the server socket for read events
    - On accept, register new client socket for read events
    - On client data, echo back; on disconnect, unregister and close
    - Spawn the same N clients as exercise 1
    - Show the register-once model (no fd_set reconstruction each loop)
    """
    pass


# =============================================================================
# EXERCISE 3: Simulate Level-Triggered vs Edge-Triggered Behavior
# =============================================================================
def exercise_3():
    """TODO: Demonstrate the difference between level-triggered and
    edge-triggered event delivery.

    Requirements:
    - Create a socket pair (or use localhost TCP)
    - Send a chunk of data (e.g., 1000 bytes)
    - Level-triggered: poll for events, read only a small amount (e.g., 10
      bytes), poll again -- should report ready again because data remains
    - Edge-triggered: poll for events, read only a small amount, poll again
      with a short timeout -- should NOT report ready (no new state change)
    - Show that reading until EAGAIN in edge-triggered mode gets all data
    - Report event counts for each mode
    """
    pass


# =============================================================================
# EXERCISE 4: Benchmark select() vs kqueue/epoll as FD Count Grows
# =============================================================================
def exercise_4():
    """TODO: Measure how select() and kqueue/epoll scale with fd count.

    Requirements:
    - Create N socket pairs for N in [10, 50, 100, 200, 500]
    - Make one socket in each pair readable (send 1 byte through it)
    - Measure time for 1000 iterations of: poll all fds, process ready ones
    - Compare select() time vs kqueue/epoll time at each fd count
    - Plot the results as a text table showing scaling behavior
    """
    pass


# =============================================================================
# EXERCISE 5: Demonstrate Thundering Herd with Multiple Threads
# =============================================================================
def exercise_5():
    """TODO: Show the thundering herd problem with multiple threads waiting
    on the same server socket.

    Requirements:
    - Create a server socket
    - Spawn W worker threads (e.g., 4), each calling accept() or using
      select()/kqueue on the same listening socket
    - Have a client connect -- observe how many workers wake up
    - Compare: all workers using select() on the same socket (thundering
      herd) vs a single dispatcher that assigns connections (no thundering
      herd)
    - Report which threads woke up, how many wasted wakeups occurred
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """select()-based echo server with multiple clients."""
    NUM_CLIENTS = 5
    MSGS_PER_CLIENT = 20
    PAYLOAD = b"echo_test_data__"  # 16 bytes
    total_echoed = [0]
    server_ready = threading.Event()
    port_holder = [0]

    def echo_server_select():
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port_holder[0] = server.getsockname()[1]
        server.listen(NUM_CLIENTS + 2)
        server.setblocking(False)
        server_ready.set()

        clients = []
        select_calls = 0
        expected = NUM_CLIENTS * MSGS_PER_CLIENT

        while total_echoed[0] < expected:
            # O(n) -- must rebuild readable list every time
            readable = [server] + clients
            try:
                rlist, _, _ = select.select(readable, [], [], 1.0)
            except (ValueError, OSError):
                break
            select_calls += 1

            for sock in rlist:
                if sock is server:
                    try:
                        conn, addr = server.accept()
                        conn.setblocking(False)
                        clients.append(conn)
                    except BlockingIOError:
                        pass
                else:
                    try:
                        data = sock.recv(4096)
                        if data:
                            sock.sendall(data)
                            total_echoed[0] += 1
                        else:
                            clients.remove(sock)
                            sock.close()
                    except (BlockingIOError, ConnectionResetError):
                        pass
                    except OSError:
                        if sock in clients:
                            clients.remove(sock)
                        sock.close()

        for c in clients:
            c.close()
        server.close()
        print(f"  select() calls made: {select_calls} "
              f"(rebuilds fd_set each time -- O(n))")

    def client_worker(client_id):
        time.sleep(0.05)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect(("127.0.0.1", port_holder[0]))
        for i in range(MSGS_PER_CLIENT):
            sock.sendall(PAYLOAD)
            data = b""
            while len(data) < len(PAYLOAD):
                chunk = sock.recv(len(PAYLOAD) - len(data))
                if not chunk:
                    break
                data += chunk
        sock.close()

    srv_thread = threading.Thread(target=echo_server_select, daemon=True)
    srv_thread.start()
    server_ready.wait()

    client_threads = []
    for i in range(NUM_CLIENTS):
        t = threading.Thread(target=client_worker, args=(i,), daemon=True)
        client_threads.append(t)
        t.start()

    for t in client_threads:
        t.join(timeout=10)
    srv_thread.join(timeout=5)

    print(f"  Clients: {NUM_CLIENTS}, Messages per client: {MSGS_PER_CLIENT}")
    print(f"  Total echoed: {total_echoed[0]}")


def solution_2():
    """Platform-native echo server using kqueue (macOS) or epoll (Linux)."""
    NUM_CLIENTS = 5
    MSGS_PER_CLIENT = 20
    PAYLOAD = b"native_echo_data"
    total_echoed = [0]
    server_ready = threading.Event()
    port_holder = [0]

    has_kqueue = hasattr(select, "kqueue")
    has_epoll = hasattr(select, "epoll")

    if not has_kqueue and not has_epoll:
        print("  Neither kqueue nor epoll available -- skipping.")
        return

    backend_name = "kqueue" if has_kqueue else "epoll"

    def echo_server_native():
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port_holder[0] = server.getsockname()[1]
        server.listen(NUM_CLIENTS + 2)
        server.setblocking(False)
        server_ready.set()

        clients = {}
        expected = NUM_CLIENTS * MSGS_PER_CLIENT
        event_loop_iters = 0

        if has_kqueue:
            kq = select.kqueue()
            # Register server socket -- register once, not per iteration
            ev = select.kevent(server.fileno(),
                               filter=select.KQ_FILTER_READ,
                               flags=select.KQ_EV_ADD | select.KQ_EV_ENABLE)
            kq.control([ev], 0, 0)

            while total_echoed[0] < expected:
                events = kq.control(None, 32, 1.0)
                event_loop_iters += 1
                for event in events:
                    fd = event.ident
                    if fd == server.fileno():
                        try:
                            conn, addr = server.accept()
                            conn.setblocking(False)
                            clients[conn.fileno()] = conn
                            ev = select.kevent(
                                conn.fileno(),
                                filter=select.KQ_FILTER_READ,
                                flags=select.KQ_EV_ADD | select.KQ_EV_ENABLE)
                            kq.control([ev], 0, 0)
                        except BlockingIOError:
                            pass
                    elif fd in clients:
                        sock = clients[fd]
                        try:
                            data = sock.recv(4096)
                            if data:
                                sock.sendall(data)
                                total_echoed[0] += 1
                            else:
                                ev = select.kevent(
                                    fd,
                                    filter=select.KQ_FILTER_READ,
                                    flags=select.KQ_EV_DELETE)
                                try:
                                    kq.control([ev], 0, 0)
                                except OSError:
                                    pass
                                del clients[fd]
                                sock.close()
                        except (BlockingIOError, ConnectionResetError):
                            pass
                        except OSError:
                            if fd in clients:
                                del clients[fd]
                            sock.close()

            kq.close()

        else:  # epoll
            ep = select.epoll()
            ep.register(server.fileno(), select.EPOLLIN)

            while total_echoed[0] < expected:
                events = ep.poll(timeout=1.0, maxevents=32)
                event_loop_iters += 1
                for fd, event_mask in events:
                    if fd == server.fileno():
                        try:
                            conn, addr = server.accept()
                            conn.setblocking(False)
                            clients[conn.fileno()] = conn
                            ep.register(conn.fileno(), select.EPOLLIN)
                        except BlockingIOError:
                            pass
                    elif fd in clients:
                        sock = clients[fd]
                        if event_mask & select.EPOLLIN:
                            try:
                                data = sock.recv(4096)
                                if data:
                                    sock.sendall(data)
                                    total_echoed[0] += 1
                                else:
                                    ep.unregister(fd)
                                    del clients[fd]
                                    sock.close()
                            except (BlockingIOError, ConnectionResetError):
                                pass
                            except OSError:
                                try:
                                    ep.unregister(fd)
                                except OSError:
                                    pass
                                if fd in clients:
                                    del clients[fd]
                                sock.close()

            ep.close()

        for c in clients.values():
            c.close()
        server.close()
        print(f"  {backend_name} event loop iterations: {event_loop_iters} "
              f"(register-once model -- no fd_set rebuild)")

    def client_worker(client_id):
        time.sleep(0.05)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect(("127.0.0.1", port_holder[0]))
        for i in range(MSGS_PER_CLIENT):
            sock.sendall(PAYLOAD)
            data = b""
            while len(data) < len(PAYLOAD):
                chunk = sock.recv(len(PAYLOAD) - len(data))
                if not chunk:
                    break
                data += chunk
        sock.close()

    srv_thread = threading.Thread(target=echo_server_native, daemon=True)
    srv_thread.start()
    server_ready.wait()

    client_threads = []
    for i in range(NUM_CLIENTS):
        t = threading.Thread(target=client_worker, args=(i,), daemon=True)
        client_threads.append(t)
        t.start()

    for t in client_threads:
        t.join(timeout=10)
    srv_thread.join(timeout=5)

    print(f"  Backend: {backend_name}")
    print(f"  Clients: {NUM_CLIENTS}, Messages per client: {MSGS_PER_CLIENT}")
    print(f"  Total echoed: {total_echoed[0]}")


def solution_3():
    """Simulate level-triggered vs edge-triggered event delivery."""
    DATA_SIZE = 1000
    PARTIAL_READ = 10

    has_kqueue = hasattr(select, "kqueue")
    has_epoll = hasattr(select, "epoll")

    if not has_kqueue and not has_epoll:
        print("  Neither kqueue nor epoll available -- skipping.")
        return

    # Create a connected socket pair via localhost TCP
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(("127.0.0.1", 0))
    port = server_sock.getsockname()[1]
    server_sock.listen(1)

    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    conn, _ = server_sock.accept()
    conn.setblocking(False)

    # -- Level-Triggered Test --
    print("  -- Level-Triggered Mode --")
    client.sendall(b"L" * DATA_SIZE)
    time.sleep(0.05)

    lt_event_count = 0
    if has_kqueue:
        kq = select.kqueue()
        ev = select.kevent(conn.fileno(),
                           filter=select.KQ_FILTER_READ,
                           flags=select.KQ_EV_ADD | select.KQ_EV_ENABLE)
        kq.control([ev], 0, 0)

        for _ in range(5):
            events = kq.control(None, 10, 0.1)
            if events:
                lt_event_count += 1
                conn.recv(PARTIAL_READ)  # Read only a little
                print(f"    Poll #{lt_event_count}: event fired, "
                      f"read {PARTIAL_READ} bytes, "
                      f"~{DATA_SIZE - lt_event_count * PARTIAL_READ} remain")
        kq.close()
    else:
        ep = select.epoll()
        ep.register(conn.fileno(), select.EPOLLIN)  # Default: level-triggered
        for _ in range(5):
            events = ep.poll(timeout=0.1, maxevents=10)
            if events:
                lt_event_count += 1
                conn.recv(PARTIAL_READ)
                print(f"    Poll #{lt_event_count}: event fired, "
                      f"read {PARTIAL_READ} bytes, "
                      f"~{DATA_SIZE - lt_event_count * PARTIAL_READ} remain")
        ep.close()

    # Drain remaining
    while True:
        try:
            d = conn.recv(4096)
            if not d:
                break
        except BlockingIOError:
            break

    print(f"    Level-triggered events in 5 polls: {lt_event_count} "
          f"(fires every poll while data remains)")

    # -- Edge-Triggered Test --
    print("\n  -- Edge-Triggered Mode --")
    client.sendall(b"E" * DATA_SIZE)
    time.sleep(0.05)

    et_event_count = 0
    if has_kqueue:
        kq = select.kqueue()
        ev = select.kevent(conn.fileno(),
                           filter=select.KQ_FILTER_READ,
                           flags=(select.KQ_EV_ADD | select.KQ_EV_ENABLE
                                  | select.KQ_EV_CLEAR))  # EV_CLEAR = edge
        kq.control([ev], 0, 0)

        for i in range(5):
            events = kq.control(None, 10, 0.2)
            if events:
                et_event_count += 1
                conn.recv(PARTIAL_READ)  # Only partial read
                print(f"    Poll #{i+1}: event FIRED, read {PARTIAL_READ} "
                      f"bytes (but data remains)")
            else:
                print(f"    Poll #{i+1}: NO event (edge already consumed, "
                      f"data still in buffer)")

        # Now demonstrate the correct edge-triggered pattern: read until EAGAIN
        print("\n    Correct edge-triggered pattern: read until EAGAIN")
        total_drained = 0
        while True:
            try:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                total_drained += len(chunk)
            except BlockingIOError:
                break
        print(f"    Drained {total_drained} remaining bytes by looping "
              f"until EAGAIN")

        kq.close()
    else:
        ep = select.epoll()
        ep.register(conn.fileno(), select.EPOLLIN | select.EPOLLET)  # Edge

        for i in range(5):
            events = ep.poll(timeout=0.2, maxevents=10)
            if events:
                et_event_count += 1
                conn.recv(PARTIAL_READ)
                print(f"    Poll #{i+1}: event FIRED, read {PARTIAL_READ} "
                      f"bytes (but data remains)")
            else:
                print(f"    Poll #{i+1}: NO event (edge already consumed, "
                      f"data still in buffer)")

        print("\n    Correct edge-triggered pattern: read until EAGAIN")
        total_drained = 0
        while True:
            try:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                total_drained += len(chunk)
            except BlockingIOError:
                break
        print(f"    Drained {total_drained} remaining bytes by looping "
              f"until EAGAIN")
        ep.close()

    print(f"    Edge-triggered events in 5 polls: {et_event_count} "
          f"(fires only on state transition)")

    conn.close()
    client.close()
    server_sock.close()


def solution_4():
    """Benchmark select() vs kqueue/epoll as fd count grows."""
    has_kqueue = hasattr(select, "kqueue")
    has_epoll = hasattr(select, "epoll")

    if not has_kqueue and not has_epoll:
        print("  Neither kqueue nor epoll available -- skipping.")
        return

    backend_name = "kqueue" if has_kqueue else "epoll"
    FD_COUNTS = [10, 50, 100, 200, 500]
    ITERATIONS = 1000
    results = []

    for n in FD_COUNTS:
        # Create n socket pairs
        pairs = []
        for _ in range(n):
            s1, s2 = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
            s1.setblocking(False)
            s2.setblocking(False)
            pairs.append((s1, s2))

        # Make all readable by sending 1 byte through each
        for s1, s2 in pairs:
            s2.sendall(b"x")
        time.sleep(0.01)

        read_fds = [s1 for s1, s2 in pairs]

        # -- Benchmark select() --
        t0 = time.perf_counter()
        for _ in range(ITERATIONS):
            rlist, _, _ = select.select(read_fds, [], [], 0)
        select_time = time.perf_counter() - t0

        # -- Benchmark native --
        if has_kqueue:
            kq = select.kqueue()
            change_list = []
            for fd_obj in read_fds:
                ev = select.kevent(fd_obj.fileno(),
                                   filter=select.KQ_FILTER_READ,
                                   flags=select.KQ_EV_ADD | select.KQ_EV_ENABLE)
                change_list.append(ev)
            kq.control(change_list, 0, 0)

            t0 = time.perf_counter()
            for _ in range(ITERATIONS):
                kq.control(None, n, 0)
            native_time = time.perf_counter() - t0
            kq.close()
        else:
            ep = select.epoll()
            for fd_obj in read_fds:
                ep.register(fd_obj.fileno(), select.EPOLLIN)

            t0 = time.perf_counter()
            for _ in range(ITERATIONS):
                ep.poll(timeout=0, maxevents=n)
            native_time = time.perf_counter() - t0
            ep.close()

        ratio = select_time / native_time if native_time > 0 else float("inf")
        results.append((n, select_time * 1000, native_time * 1000, ratio))

        # Cleanup
        for s1, s2 in pairs:
            s1.close()
            s2.close()

    # Print results table
    print(f"  {'FDs':>6}  {'select (ms)':>12}  {backend_name + ' (ms)':>12}  "
          f"{'Ratio':>8}")
    print(f"  {'-' * 6}  {'-' * 12}  {'-' * 12}  {'-' * 8}")
    for n, sel_ms, nat_ms, ratio in results:
        print(f"  {n:>6}  {sel_ms:>12.2f}  {nat_ms:>12.2f}  "
              f"{ratio:>7.1f}x")

    print(f"\n  As fd count grows, select() time increases linearly (O(n))")
    print(f"  while {backend_name} stays relatively flat (O(k) where k = "
          f"ready fds).")
    if len(results) >= 2:
        sel_growth = results[-1][1] / results[0][1]
        nat_growth = results[-1][2] / results[0][2]
        print(f"  select() grew {sel_growth:.1f}x from {results[0][0]} to "
              f"{results[-1][0]} fds")
        print(f"  {backend_name} grew {nat_growth:.1f}x over same range")


def solution_5():
    """Demonstrate thundering herd with multiple threads on a listening socket."""
    NUM_WORKERS = 4
    NUM_CONNECTIONS = 5
    wakeup_log = []
    log_lock = threading.Lock()
    server_ready = threading.Event()
    port_holder = [0]
    stop_flag = threading.Event()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    port_holder[0] = server.getsockname()[1]
    server.listen(NUM_CONNECTIONS + 2)
    server.setblocking(False)

    # --- Thundering herd: all workers select() on same listening socket ---
    def herd_worker(worker_id):
        server_ready.wait()
        while not stop_flag.is_set():
            try:
                rlist, _, _ = select.select([server], [], [], 0.2)
            except (ValueError, OSError):
                break
            if rlist:
                with log_lock:
                    wakeup_log.append(worker_id)
                try:
                    conn, _ = server.accept()
                    conn.close()
                except (BlockingIOError, OSError):
                    # Another worker got it -- wasted wakeup
                    pass

    workers = []
    for i in range(NUM_WORKERS):
        t = threading.Thread(target=herd_worker, args=(i,), daemon=True)
        workers.append(t)
        t.start()

    server_ready.set()
    time.sleep(0.1)

    # Send connections one at a time
    for c in range(NUM_CONNECTIONS):
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.connect(("127.0.0.1", port_holder[0]))
        time.sleep(0.1)  # Let workers race
        client.close()

    stop_flag.set()
    for t in workers:
        t.join(timeout=3)
    server.close()

    print(f"  -- Thundering Herd Scenario --")
    print(f"  Workers: {NUM_WORKERS}, Connections: {NUM_CONNECTIONS}")
    print(f"  Total wakeups: {len(wakeup_log)} "
          f"(ideal: {NUM_CONNECTIONS}, one per connection)")
    wakeup_per_worker = {}
    for wid in wakeup_log:
        wakeup_per_worker[wid] = wakeup_per_worker.get(wid, 0) + 1
    for wid in range(NUM_WORKERS):
        count = wakeup_per_worker.get(wid, 0)
        print(f"    Worker {wid}: woke up {count} times")
    wasted = max(0, len(wakeup_log) - NUM_CONNECTIONS)
    print(f"  Wasted wakeups: {wasted}")

    # --- Single dispatcher: no thundering herd ---
    print(f"\n  -- Single Dispatcher (no thundering herd) --")
    server2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server2.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server2.bind(("127.0.0.1", 0))
    port2 = server2.getsockname()[1]
    server2.listen(NUM_CONNECTIONS + 2)
    server2.setblocking(False)

    dispatch_log = []
    dispatch_ready = threading.Event()
    dispatch_stop = threading.Event()
    assigned = [0]

    def dispatcher():
        dispatch_ready.set()
        while not dispatch_stop.is_set():
            try:
                rlist, _, _ = select.select([server2], [], [], 0.2)
            except (ValueError, OSError):
                break
            if rlist:
                try:
                    conn, _ = server2.accept()
                    worker_id = assigned[0] % NUM_WORKERS
                    assigned[0] += 1
                    dispatch_log.append(worker_id)
                    conn.close()
                except (BlockingIOError, OSError):
                    pass

    disp_t = threading.Thread(target=dispatcher, daemon=True)
    disp_t.start()
    dispatch_ready.wait()
    time.sleep(0.05)

    for c in range(NUM_CONNECTIONS):
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.connect(("127.0.0.1", port2))
        time.sleep(0.05)
        client.close()

    dispatch_stop.set()
    disp_t.join(timeout=3)
    server2.close()

    print(f"  Single dispatcher handled {len(dispatch_log)} connections")
    print(f"  Assigned to workers: {dispatch_log}")
    print(f"  Wasted wakeups: 0 (only dispatcher wakes, assigns round-robin)")
    print(f"\n  Takeaway: EPOLLONESHOT or single-dispatcher patterns avoid "
          f"thundering herd.")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 54: EPOLL DEEP DIVE (AND KQUEUE)")
    print("=" * 60)

    print("\n--- Solution 1: select()-Based Echo Server ---")
    solution_1()

    print("\n--- Solution 2: Platform-Native Echo Server ---")
    solution_2()

    print("\n--- Solution 3: Level-Triggered vs Edge-Triggered ---")
    solution_3()

    print("\n--- Solution 4: select() vs kqueue/epoll Scaling ---")
    solution_4()

    print("\n--- Solution 5: Thundering Herd Demo ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")

"""
================================================================================
DAY 53 - EPOLL AND KQUEUE: O(1) EVENT NOTIFICATION
================================================================================

Phase 7: Socket Programming | High-Performance I/O Multiplexing

Topics Covered:
  - Evolution from select/poll to epoll/kqueue
  - epoll API (Linux): epoll_create, epoll_ctl, epoll_wait
  - kqueue API (macOS/BSD): kqueue(), kevent()
  - Edge-triggered vs level-triggered semantics
  - HFT event loop design and busy polling

================================================================================
SECTION 1: EVOLUTION FROM SELECT/POLL TO EPOLL/KQUEUE
================================================================================

Why select() and poll() do not scale:

    select()/poll() on EVERY call:
    1. Copy the ENTIRE fd set from userspace to kernel
    2. Kernel scans ALL monitored fds linearly -- O(n)
    3. Copy the results back to userspace
    4. Application scans results to find ready fds -- O(n) again

    Total cost per call: O(n) even if only 1 fd is ready.

    With 10,000 connections, you scan 10,000 fds to find the 3 that are ready.

    +---------------------------------------------------------------------+
    | FD Count  | select()    | poll()      | epoll/kqueue               |
    |-----------|-------------|-------------|----------------------------|
    | 10        | ~2 us       | ~2 us       | ~1 us                      |
    | 100       | ~5 us       | ~4 us       | ~1 us                      |
    | 1,000     | ~40 us      | ~30 us      | ~1 us                      |
    | 10,000    | IMPOSSIBLE  | ~200 us     | ~1 us                      |
    | 100,000   | IMPOSSIBLE  | ~2 ms       | ~1 us                      |
    +---------------------------------------------------------------------+
                  O(n)           O(n)          O(1) per ready fd

    FD_SETSIZE limit (select only):
    - select() uses a fixed-size bitmap: FD_SETSIZE = 1024
    - Cannot monitor fd numbers >= 1024
    - This is a COMPILE-TIME constant -- not configurable at runtime
    - poll() removes this limit but is still O(n)

    The fundamental insight of epoll/kqueue:

    select/poll:  "Here are ALL my fds. Tell me which are ready."
                  (Repeated every call -- O(n) setup cost each time)

    epoll/kqueue: "I'll REGISTER fds once. You maintain the set.
                   Just tell me what CHANGED."
                  (Registration is amortized -- wait is O(ready))

    +------------------+          +------------------+
    | select()/poll()  |          | epoll/kqueue     |
    |                  |          |                  |
    | App -> Kernel:   |          | One-time setup:  |
    |   ALL fds        |          |   epoll_ctl(ADD) |
    |   EVERY call     |          |                  |
    |                  |          | Each wait:       |
    | Kernel -> App:   |          |   Only READY fds |
    |   ALL fds marked |          |   returned       |
    +------------------+          +------------------+
         O(n)                         O(ready)

[HFT Note] A feed handler monitoring 500 multicast groups with select()
    wastes ~25 us per call scanning idle sockets. With epoll, the wait
    cost is proportional only to the number of groups with pending data
    -- typically 1-5 at any instant. This difference is the gap between
    a 30 us and a 2 us event loop iteration.

================================================================================
SECTION 2: EPOLL API (LINUX)
================================================================================

    epoll uses three system calls:

    1. epoll_create(size) / epoll_create1(flags)
       - Creates an epoll instance (returns an fd)
       - The kernel allocates an internal data structure (red-black tree
         for registered fds, ready list for events)

    2. epoll_ctl(epfd, op, fd, event)
       - Modify the interest set
       - op: EPOLL_CTL_ADD, EPOLL_CTL_MOD, EPOLL_CTL_DEL
       - event: struct epoll_event { uint32_t events; epoll_data_t data; }

    3. epoll_wait(epfd, events, maxevents, timeout)
       - Wait for events on the epoll instance
       - Returns ONLY the ready fds (not all registered fds)
       - timeout: -1 = block, 0 = non-blocking, >0 = milliseconds

    Event flags:
    +------------+----------------------------------------------+
    | EPOLLIN    | Ready for read (data available)              |
    | EPOLLOUT   | Ready for write (buffer space available)     |
    | EPOLLERR   | Error condition on the fd                    |
    | EPOLLHUP   | Hang up (peer closed connection)             |
    | EPOLLRDHUP | Peer closed writing half (half-close)        |
    | EPOLLET    | Enable edge-triggered mode (default is LT)   |
    | EPOLLONESHOT| Disable fd after one event (must re-arm)    |
    +------------+----------------------------------------------+

    Architecture diagram:

    User Space                          Kernel Space
    +----------------+                  +---------------------------+
    |                |  epoll_ctl(ADD)  | epoll instance            |
    | Application    |---------------->| +---------------------+   |
    |                |                  | | Red-Black Tree      |   |
    |                |                  | | (all registered fds)|   |
    |                |                  | |  fd3 -- fd7 -- fd12 |   |
    |                |                  | |  /       \\          |   |
    |                |                  | | fd1      fd9        |   |
    |                |  epoll_wait()    | +---------------------+   |
    |                |<----------------| | Ready List           |   |
    |                |  returns only   | | fd7 -> fd12 -> NULL  |   |
    | [fd7, fd12]    |  READY fds      | +---------------------+   |
    +----------------+                  +---------------------------+

    When data arrives on fd7:
    1. NIC raises hardware interrupt
    2. Kernel driver moves data to socket receive buffer
    3. Kernel checks: is fd7 in any epoll instance?
       (via callback registered on the socket's wait queue)
    4. If yes, kernel adds fd7 to the epoll READY LIST
    5. Next epoll_wait() returns immediately with fd7

    This is why epoll_wait is O(1) per ready fd -- the kernel maintains
    the ready list incrementally via callbacks, not by scanning.

    Python access (Linux only):
        import select
        epfd = select.epoll()
        epfd.register(sock.fileno(), select.EPOLLIN)
        events = epfd.poll(timeout=1.0)  # returns [(fd, event_mask), ...]
        epfd.modify(sock.fileno(), select.EPOLLIN | select.EPOLLOUT)
        epfd.unregister(sock.fileno())
        epfd.close()

[HFT Note] epoll_create1(EPOLL_CLOEXEC) is preferred -- it sets close-on-exec
    atomically. In a multi-threaded feed handler, a fork() without CLOEXEC can
    leak the epoll fd to child processes, causing phantom event delivery.

================================================================================
SECTION 3: KQUEUE API (macOS/BSD)
================================================================================

    kqueue uses two system calls:

    1. kqueue()
       - Creates a new kernel event queue (returns an fd)

    2. kevent(kq, changelist, eventlist, timeout)
       - DUAL PURPOSE: register interest AND retrieve events in ONE call
       - changelist: array of changes to apply (register/unregister)
       - eventlist:  array to receive ready events
       - Can do both simultaneously (atomic modify + poll)

    struct kevent fields:
    +--------+----------------------------------------------------------+
    | ident  | Identifier: fd number, signal number, PID, timer id      |
    | filter | Event type: EVFILT_READ, EVFILT_WRITE, EVFILT_TIMER, ... |
    | flags  | Action: EV_ADD, EV_DELETE, EV_ENABLE, EV_ONESHOT, ...    |
    | fflags | Filter-specific flags                                    |
    | data   | Filter-specific data (e.g., bytes available to read)     |
    | udata  | User-defined opaque pointer                              |
    +--------+----------------------------------------------------------+

    Filter types (kqueue can monitor MORE than just sockets):
    +---------------+---------------------------------------------+
    | EVFILT_READ   | fd is readable (data available)             |
    | EVFILT_WRITE  | fd is writable (buffer space available)     |
    | EVFILT_TIMER  | Timer expiration (no fd needed!)            |
    | EVFILT_SIGNAL | Signal delivery                             |
    | EVFILT_PROC   | Process events (exit, fork, exec)           |
    | EVFILT_VNODE  | File system events (rename, delete, write)  |
    | EVFILT_AIO    | Async I/O completion                        |
    +---------------+---------------------------------------------+

    Python access (macOS/BSD only):
        import select
        kq = select.kqueue()
        ev = select.kevent(sock.fileno(), filter=select.KQ_FILTER_READ,
                           flags=select.KQ_EV_ADD)
        events = kq.control([ev], max_events=10, timeout=1.0)
        for e in events:
            print(e.ident, e.filter, e.data)
        kq.close()

    Comparison: epoll vs kqueue
    +---------------------+---------------------------+---------------------------+
    | Aspect              | epoll (Linux)             | kqueue (macOS/BSD)        |
    +---------------------+---------------------------+---------------------------+
    | Registration        | epoll_ctl() separate call | kevent() combines both    |
    | Wait                | epoll_wait() separate     | kevent() combines both    |
    | Event scope         | File descriptors only     | FDs, signals, timers,     |
    |                     |                           | processes, vnodes         |
    | Trigger modes       | Level + Edge (EPOLLET)    | Level + Edge (EV_CLEAR)   |
    | Batch register      | One fd per epoll_ctl()    | Multiple in one kevent()  |
    | Data returned       | Events mask               | Events + bytes available  |
    | Thread safety       | epoll_ctl is thread-safe  | kevent() is thread-safe   |
    | One-shot mode       | EPOLLONESHOT              | EV_ONESHOT                |
    +---------------------+---------------------------+---------------------------+

    kqueue advantage: kevent.data tells you HOW MANY bytes are available to
    read, so you can allocate the exact buffer size. epoll only tells you
    "readable" -- you must read in a loop to discover the amount.

[HFT Note] kqueue's batch registration (multiple changes in one kevent call)
    reduces syscall overhead when reconfiguring filters. An HFT system
    switching between market open/close states may need to add/remove
    hundreds of multicast groups atomically -- one kevent vs hundreds
    of epoll_ctl calls.

================================================================================
SECTION 4: EDGE-TRIGGERED VS LEVEL-TRIGGERED
================================================================================

    LEVEL-TRIGGERED (default for epoll, select, poll):
    "Notify me AS LONG AS the condition is true."

    EDGE-TRIGGERED (EPOLLET for epoll, EV_CLEAR for kqueue):
    "Notify me ONCE when the condition TRANSITIONS from false to true."

    State diagram:

    Level-Triggered:
    +---------+                        +---------+
    | No Data |--- data arrives ------>| Has Data|
    | (idle)  |<--- all data read ----| (READY) |
    +---------+                        +---------+
                                        ^      |
                                        |      | epoll_wait returns
                                        +------+ EVERY time while
                                                  data remains

    Edge-Triggered:
    +---------+                        +---------+
    | No Data |--- data arrives ------>| Has Data|
    | (idle)  |<--- all data read ----| (armed) |
    +---------+       ^                +---------+
                      |                     |
                      |                     | epoll_wait returns ONCE
                      |                     | on the TRANSITION
                      |                     v
                      |                +---------+
                      +--- must drain -| Pending |  <-- no more notifications
                           buffer      | (stale) |      until NEW data arrives
                                       +---------+

    Concrete example with 100 bytes arriving:

    Level-Triggered (LT):
    +-------+       +-------+       +-------+       +-------+
    | wait  |       | wait  |       | wait  |       | wait  |
    | READY |       | READY |       | READY |       | idle  |
    +-------+       +-------+       +-------+       +-------+
     100 bytes       read 30         read 30         read 40
     arrived         70 remain       40 remain        0 remain

    Edge-Triggered (ET):
    +-------+       +-------+       +-------+
    | wait  |       | wait  |       | wait  |
    | READY |       | idle  |       | READY |
    +-------+       +-------+       +-------+
     100 bytes       MUST read       new data
     arrived         ALL 100         arrives
                     in a loop!      (re-triggers)

    Edge-triggered read pattern (MANDATORY):

    while True:
        n = read(fd, buf, sizeof(buf))
        if n == -1:
            if errno == EAGAIN:
                break    # buffer fully drained -- safe to wait again
            else:
                handle_error()
        elif n == 0:
            handle_close()
            break

    If you do NOT drain the entire buffer:
    - Remaining data sits in the kernel buffer
    - epoll_wait will NOT notify you again for that fd
    - Your application stalls -- data is there but you never read it
    - This is the #1 bug with edge-triggered epoll

    Why use edge-triggered at all?

    +---------------------+-----------------------------+------------------------+
    | Aspect              | Level-Triggered             | Edge-Triggered         |
    +---------------------+-----------------------------+------------------------+
    | Notifications       | Every epoll_wait while data | Once per transition    |
    |                     | remains in buffer           |                        |
    | Read requirement    | Can read partial            | MUST drain buffer      |
    | Starvation risk     | Busy fd dominates if not    | All fds get fair       |
    |                     | careful with round-robin    | treatment (one shot)   |
    | Syscall overhead    | More epoll_wait returns     | Fewer returns          |
    | Programming ease    | Forgiving                   | Must handle EAGAIN     |
    | Multi-threaded      | Thundering herd possible    | Only one thread woken  |
    +---------------------+-----------------------------+------------------------+

[HFT Note] Edge-triggered is strongly preferred in HFT feed handlers:
    1. Fewer wakeups = fewer context switches = lower tail latency
    2. Forces disciplined buffer draining = deterministic processing
    3. With EPOLLONESHOT, exactly one thread processes each event,
       eliminating lock contention on the socket
    4. Combined with non-blocking I/O and tight read loops, edge-triggered
       achieves sub-microsecond event-to-process latency

================================================================================
SECTION 5: HFT CONSIDERATIONS
================================================================================

    Why epoll/kqueue matter for HFT feed handlers:

    A typical HFT system receives market data from 5-50 exchanges.
    Each exchange may have 10-100 multicast groups or TCP streams.
    Total: 50-5000 sockets, but at any instant only a handful have data.

    Pattern 1: Event-Driven (epoll_wait with timeout=0)
    +-------+       +-----------+       +-------+
    | epoll |       | process   |       | epoll |
    | wait  |------>| ready fds |------>| wait  |
    | (0ms) |       | (no lock) |       | (0ms) |
    +-------+       +-----------+       +-------+
     Returns          Handle 1-3         Returns
     immediately      events             immediately

    Pattern 2: Busy Polling (no syscall at all)
    while True:
        for fd in critical_fds:
            n = recv(fd, buf, NONBLOCK)   # poll each fd directly
            if n > 0:
                process(buf)
        # NO sleep, NO epoll_wait -- burn CPU for zero latency

    Pattern 3: Hybrid (busy poll + epoll fallback)
    for _ in range(SPIN_COUNT):           # try 1000 spins first
        data = recv(fd, NONBLOCK)
        if data: process(data); break
    else:
        epoll_wait(timeout=1)             # fall back if no data

    CPU affinity and thread pinning:
    - Pin the event loop thread to a dedicated CPU core
    - Disable CPU frequency scaling (set performance governor)
    - Isolate the core from scheduler (isolcpus kernel parameter)
    - Disable interrupts on that core (IRQ affinity)
    - Result: consistent sub-microsecond latency

    Single-threaded event loop advantages:
    - No locks, no contention, no cache line bouncing
    - Deterministic execution order
    - Cache-friendly: all data stays in L1/L2
    - Easier to reason about latency

    The latency spectrum:
    +-----------------------------+------------------+
    | Approach                    | Typical Latency  |
    +-----------------------------+------------------+
    | select/poll                 | 10-50 us         |
    | epoll/kqueue (LT)          | 2-10 us          |
    | epoll/kqueue (ET)          | 1-5 us           |
    | Busy polling (user space)  | 0.5-2 us         |
    | Kernel bypass (DPDK/ef_vi) | 0.1-0.5 us       |
    | FPGA                       | 0.01-0.1 us      |
    +-----------------------------+------------------+

[HFT Note] In practice, the most latency-critical path (order entry) uses
    kernel bypass or FPGA. Feed handlers often use epoll/kqueue in edge-
    triggered mode as the "fast enough" solution for market data, reserving
    kernel bypass for the order path where every nanosecond counts.

================================================================================
SECTION 6: HFT INTERVIEW Q&A
================================================================================

Q1: Explain the difference between level-triggered and edge-triggered epoll.

A1: Level-triggered (LT) is the default mode. epoll_wait will return a file
    descriptor as ready AS LONG AS the underlying condition holds -- for example,
    as long as there is data in the receive buffer. If you read only part of the
    data, the next epoll_wait will return the fd again.

    Edge-triggered (ET, enabled by EPOLLET flag) notifies only on TRANSITIONS.
    When new data arrives and the buffer goes from empty to non-empty, epoll_wait
    fires once. It will NOT fire again until the buffer is fully drained (EAGAIN)
    and new data arrives. This means you MUST read in a loop until EAGAIN to avoid
    losing notifications.

    LT is forgiving but generates more wakeups. ET requires careful programming
    (drain the buffer completely) but produces fewer syscalls and wakeups,
    making it preferred for latency-sensitive applications.

Q2: Why is epoll O(1) while select is O(n)?

A2: select copies the entire fd_set bitmap to the kernel on every call, and the
    kernel linearly scans all bits to find which fds are ready -- O(n) per call
    regardless of how many are actually ready.

    epoll separates registration from waiting. epoll_ctl(ADD) installs a callback
    on the fd's wait queue (one-time cost). When I/O becomes possible, the kernel
    callback adds the fd to a ready list. epoll_wait simply dequeues from this
    ready list -- it returns only the ready fds without scanning the rest.

    The key data structures: a red-black tree for O(log n) registration/removal,
    and a linked list for O(1) ready-set retrieval. The per-wait cost is O(k)
    where k is the number of READY fds, not the total registered count.

Q3: What happens if you don't fully read a buffer with edge-triggered epoll?

A3: The remaining data stays in the kernel receive buffer, but epoll_wait will
    NOT report the fd as ready again. The edge has already fired (transition from
    "no data" to "has data"), and since no new transition occurs, there is no new
    notification. Your application effectively "loses" the data -- it exists in
    the buffer but nothing will prompt you to read it.

    The fix: always read in a non-blocking loop until recv() returns EAGAIN,
    which indicates the buffer is fully drained. Only then is it safe to go back
    to epoll_wait, because the next data arrival will create a new edge.

    This is the single most common bug in edge-triggered epoll code and a
    frequent interview trap question. Level-triggered mode does not have this
    problem because it re-notifies on every epoll_wait as long as data remains.

Q4: How does kqueue differ from epoll architecturally?

A4: Four key architectural differences:

    1. API unification: kqueue combines registration and polling into a single
       kevent() syscall. epoll requires separate epoll_ctl() for registration
       and epoll_wait() for polling.

    2. Event scope: kqueue monitors more than file descriptors. It supports
       filters for signals (EVFILT_SIGNAL), timers (EVFILT_TIMER), process
       events (EVFILT_PROC), and filesystem changes (EVFILT_VNODE). epoll is
       limited to file descriptors; you need signalfd/timerfd for equivalent
       functionality.

    3. Batch registration: kqueue can register/modify multiple events in a
       single kevent() call via the changelist array. epoll requires one
       epoll_ctl() call per fd modification.

    4. Data richness: kevent.data returns filter-specific information, such as
       the number of bytes available to read. epoll only returns an event mask
       -- you must call ioctl(FIONREAD) separately to get the byte count.

Q5: In an HFT feed handler, would you use edge-triggered or level-triggered?
    Why?

A5: Edge-triggered, for several reasons:

    1. Fewer syscalls: LT re-fires on every epoll_wait while data remains. In a
       hot market, sockets almost always have data, so LT would return the same
       fds repeatedly. ET fires once, letting the handler process at its own pace.

    2. Deterministic scheduling: With ET + EPOLLONESHOT, exactly one thread
       processes each socket event. This eliminates thundering herd (multiple
       threads waking for the same fd) and avoids lock contention.

    3. Forced buffer draining: ET requires reading until EAGAIN, which naturally
       processes all available messages in a batch. This improves cache locality
       and reduces per-message overhead.

    4. Lower tail latency: Fewer redundant wakeups means more consistent
       iteration times in the event loop, reducing P99 latency jitter.

    The tradeoff is increased code complexity. You must handle EAGAIN correctly
    and use non-blocking I/O. But in HFT, latency gains justify the complexity.

Q6: What is busy polling and when is it preferred over epoll_wait?

A6: Busy polling means continuously calling recv() in a tight loop with non-
    blocking sockets, without ever calling epoll_wait or any blocking syscall.
    The thread never sleeps -- it burns 100% of a CPU core spinning.

    Advantages:
    - Zero syscall overhead (recv on a non-blocking socket is cheaper than
      epoll_wait + recv)
    - No kernel-to-user context switch latency
    - No scheduler involvement -- the thread never leaves the CPU
    - Achievable latency: 0.5-2 us vs 2-10 us for epoll

    When to use busy polling:
    - Ultra-low-latency order entry paths
    - When you have dedicated CPU cores to spare
    - When consistent latency matters more than throughput
    - When monitoring a small number of critical sockets (1-5)

    When NOT to use:
    - Monitoring hundreds of sockets (scanning overhead grows)
    - When CPU cores are shared with other workloads
    - When power consumption matters
    - For non-critical paths (logging, admin connections)

    The hybrid approach is common: busy-poll for N microseconds, then fall back
    to epoll_wait. This captures the latency benefit for immediate events while
    avoiding wasted CPU during idle periods.

================================================================================
DEMOS
================================================================================
"""

import socket
import select
import threading
import time
import sys
import os
import collections
import random


# ---------------------------------------------------------------------------
# Demo 1: Simulated select vs epoll scaling comparison
# ---------------------------------------------------------------------------

def demo_epoll_vs_select_scaling():
    """
    Simulate and compare scaling behavior of select vs epoll with
    increasing FD counts. Uses real socketpairs to show O(n) vs O(1)
    characteristic.
    """
    print("=" * 70)
    print("DEMO 1: select() vs epoll/kqueue Scaling Comparison")
    print("=" * 70)

    has_kqueue = hasattr(select, 'kqueue')
    has_epoll = hasattr(select, 'epoll')
    advanced = "kqueue" if has_kqueue else ("epoll" if has_epoll else None)

    fd_counts = [10, 50, 100, 250, 500]
    ITERATIONS = 300

    header = f"{'FDs':<8} {'select (us)':<15}"
    if advanced:
        header += f" {advanced + ' (us)':<15} {'Speedup':<10}"
    header += " Notes"
    print(f"\n{header}")
    print("-" * 70)

    for n_fds in fd_counts:
        # Create socket pairs
        pairs = []
        readers = []
        writers = []
        for _ in range(n_fds):
            r, w = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
            r.setblocking(False)
            pairs.append((r, w))
            readers.append(r)
            writers.append(w)

        # --- Benchmark select() ---
        select_times = []
        for i in range(ITERATIONS):
            target = i % n_fds
            writers[target].send(b"X")
            t0 = time.perf_counter_ns()
            readable, _, _ = select.select(readers, [], [], 0)
            t1 = time.perf_counter_ns()
            select_times.append(t1 - t0)
            for r in readable:
                try:
                    r.recv(1024)
                except BlockingIOError:
                    pass

        select_avg = sum(select_times) / len(select_times) / 1000.0

        # --- Benchmark kqueue or epoll ---
        adv_avg = None
        if has_kqueue:
            kq = select.kqueue()
            change_list = [
                select.kevent(r.fileno(), filter=select.KQ_FILTER_READ,
                              flags=select.KQ_EV_ADD)
                for r in readers
            ]
            kq.control(change_list, 0, 0)

            adv_times = []
            for i in range(ITERATIONS):
                target = i % n_fds
                writers[target].send(b"X")
                t0 = time.perf_counter_ns()
                events = kq.control(None, n_fds, 0)
                t1 = time.perf_counter_ns()
                adv_times.append(t1 - t0)
                for ev in events:
                    try:
                        os.read(ev.ident, 1024)
                    except BlockingIOError:
                        pass

            adv_avg = sum(adv_times) / len(adv_times) / 1000.0
            kq.close()

        elif has_epoll:
            epfd = select.epoll()
            for r in readers:
                epfd.register(r.fileno(), select.EPOLLIN)

            adv_times = []
            for i in range(ITERATIONS):
                target = i % n_fds
                writers[target].send(b"X")
                t0 = time.perf_counter_ns()
                events = epfd.poll(0, maxevents=n_fds)
                t1 = time.perf_counter_ns()
                adv_times.append(t1 - t0)
                for fd, ev in events:
                    try:
                        os.read(fd, 1024)
                    except BlockingIOError:
                        pass

            adv_avg = sum(adv_times) / len(adv_times) / 1000.0
            epfd.close()

        note = ""
        if n_fds >= 250:
            note = "<-- O(n) gap widens"

        line = f"{n_fds:<8} {select_avg:<15.1f}"
        if adv_avg is not None:
            speedup = select_avg / adv_avg if adv_avg > 0 else 0
            line += f" {adv_avg:<15.1f} {speedup:<10.1f}x"
        elif advanced:
            line += f" {'N/A':<15} {'N/A':<10}"
        print(f"{line} {note}")

        for r, w in pairs:
            r.close()
            w.close()

    print(f"\n[*] select() is O(n) -- cost grows with total FD count.")
    if advanced:
        print(f"[*] {advanced} cost stays near-constant regardless of FD count.")
    else:
        print("[*] Neither epoll nor kqueue available on this platform.")
        print("    On Linux, epoll would show near-constant cost at all FD counts.")
    print("[*] Demo 1 complete.\n")


# ---------------------------------------------------------------------------
# Demo 2: Level-triggered vs edge-triggered conceptual demonstration
# ---------------------------------------------------------------------------

def demo_level_vs_edge_triggered():
    """
    Demonstrate the conceptual difference between level-triggered and
    edge-triggered notification using a simulated buffer model.
    """
    print("=" * 70)
    print("DEMO 2: Level-Triggered vs Edge-Triggered Behavior")
    print("=" * 70)

    # Simulate a buffer with LT and ET notification semantics
    class SimulatedBuffer:
        """Simulates kernel socket buffer with LT/ET notification logic."""

        def __init__(self, mode="LT"):
            self.mode = mode
            self.buffer = 0           # bytes in buffer
            self.edge_armed = True    # for ET: whether next arrival triggers
            self.notifications = 0

        def data_arrives(self, nbytes):
            """Simulate data arriving from the network."""
            was_empty = (self.buffer == 0)
            self.buffer += nbytes
            if was_empty:
                self.edge_armed = True  # re-arm on empty-to-non-empty

        def check_ready(self):
            """Simulate epoll_wait: returns True if fd would be reported ready."""
            if self.mode == "LT":
                # Level-triggered: ready whenever data exists
                if self.buffer > 0:
                    self.notifications += 1
                    return True
                return False
            else:
                # Edge-triggered: ready only on transition
                if self.buffer > 0 and self.edge_armed:
                    self.edge_armed = False
                    self.notifications += 1
                    return True
                return False

        def read(self, nbytes):
            """Simulate reading from the buffer."""
            actual = min(nbytes, self.buffer)
            self.buffer -= actual
            return actual

    # --- Scenario: 100 bytes arrive, application reads 30 bytes at a time ---
    print("\nScenario: 100 bytes arrive, app reads 30 bytes per iteration\n")

    print("LEVEL-TRIGGERED:")
    lt = SimulatedBuffer("LT")
    lt.data_arrives(100)
    for i in range(5):
        ready = lt.check_ready()
        if ready:
            n = lt.read(30)
            print(f"  Iter {i+1}: READY -> read {n} bytes, {lt.buffer} remain")
        else:
            print(f"  Iter {i+1}: idle (buffer empty)")

    print(f"  Total notifications: {lt.notifications}")

    print("\nEDGE-TRIGGERED:")
    et = SimulatedBuffer("ET")
    et.data_arrives(100)
    for i in range(5):
        ready = et.check_ready()
        if ready:
            n = et.read(30)
            print(f"  Iter {i+1}: READY -> read {n} bytes, {et.buffer} remain")
        else:
            status = f"{et.buffer} bytes STUCK" if et.buffer > 0 else "buffer empty"
            print(f"  Iter {i+1}: idle ({status})")

    print(f"  Total notifications: {et.notifications}")
    print(f"  DATA LOST: {et.buffer} bytes remain unread!")

    # --- Correct ET pattern: drain the buffer ---
    print("\nEDGE-TRIGGERED (CORRECT -- drain on notification):")
    et2 = SimulatedBuffer("ET")
    et2.data_arrives(100)
    for i in range(5):
        ready = et2.check_ready()
        if ready:
            total_read = 0
            while et2.buffer > 0:
                n = et2.read(30)
                total_read += n
            print(f"  Iter {i+1}: READY -> drained {total_read} bytes (loop until empty)")
        else:
            print(f"  Iter {i+1}: idle (buffer empty, waiting for new data)")
            if i == 2:
                # Simulate new data arriving
                et2.data_arrives(50)
                print(f"           ... 50 new bytes arrive")

    print(f"  Total notifications: {et2.notifications}")

    # --- Real demonstration using socketpairs ---
    print("\n--- Real socket demonstration ---")
    r, w = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    r.setblocking(False)

    has_kqueue = hasattr(select, 'kqueue')
    has_epoll = hasattr(select, 'epoll')

    if has_kqueue:
        kq = select.kqueue()
        # Register with EV_CLEAR (edge-triggered equivalent)
        ev_add = select.kevent(r.fileno(), filter=select.KQ_FILTER_READ,
                               flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR)
        kq.control([ev_add], 0, 0)

        # Send data
        w.send(b"A" * 100)
        time.sleep(0.01)

        # First poll: should get the event
        events = kq.control(None, 10, 0)
        print(f"\n  kqueue (EV_CLEAR / edge-triggered):")
        print(f"  Poll 1 after 100 bytes sent: {len(events)} event(s)")
        # Read only 30 bytes
        data = r.recv(30)
        print(f"  Read {len(data)} bytes, 70 should remain")

        # Second poll: should NOT get event (edge already fired)
        events = kq.control(None, 10, 0)
        print(f"  Poll 2 (no new data):        {len(events)} event(s) "
              f"{'<-- edge: no re-notification' if len(events) == 0 else ''}")

        # Send new data to re-trigger
        w.send(b"B" * 10)
        time.sleep(0.01)
        events = kq.control(None, 10, 0)
        print(f"  Poll 3 (10 new bytes sent):  {len(events)} event(s) "
              f"{'<-- new edge triggered' if len(events) > 0 else ''}")

        # Drain
        while True:
            try:
                r.recv(4096)
            except BlockingIOError:
                break
        kq.close()

    elif has_epoll:
        epfd = select.epoll()
        epfd.register(r.fileno(), select.EPOLLIN | select.EPOLLET)

        w.send(b"A" * 100)
        time.sleep(0.01)

        events = epfd.poll(0)
        print(f"\n  epoll (EPOLLET / edge-triggered):")
        print(f"  Poll 1 after 100 bytes sent: {len(events)} event(s)")
        data = r.recv(30)
        print(f"  Read {len(data)} bytes, 70 should remain")

        events = epfd.poll(0)
        print(f"  Poll 2 (no new data):        {len(events)} event(s) "
              f"{'<-- edge: no re-notification' if len(events) == 0 else ''}")

        w.send(b"B" * 10)
        time.sleep(0.01)
        events = epfd.poll(0)
        print(f"  Poll 3 (10 new bytes sent):  {len(events)} event(s) "
              f"{'<-- new edge triggered' if len(events) > 0 else ''}")

        while True:
            try:
                r.recv(4096)
            except BlockingIOError:
                break
        epfd.close()

    else:
        print("\n  [!] Neither kqueue nor epoll available.")
        print("  Edge-triggered behavior demonstrated via simulation above.")

    r.close()
    w.close()
    print("[*] Demo 2 complete.\n")


# ---------------------------------------------------------------------------
# Demo 3: kqueue / epoll architecture exploration
# ---------------------------------------------------------------------------

def demo_kqueue_architecture():
    """
    Show kqueue kevent structure and filter types, or epoll equivalents
    on Linux. Compare the two architectures.
    """
    print("=" * 70)
    print("DEMO 3: kqueue / epoll Architecture and Event Structures")
    print("=" * 70)

    has_kqueue = hasattr(select, 'kqueue')
    has_epoll = hasattr(select, 'epoll')

    if has_kqueue:
        print("\n[*] Platform: macOS/BSD -- using kqueue\n")

        kq = select.kqueue()
        print(f"  kqueue fd: {kq.fileno()}")

        # Create a socket pair to demonstrate kevent fields
        r, w = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        r.setblocking(False)

        # Register for read events
        ev = select.kevent(
            ident=r.fileno(),
            filter=select.KQ_FILTER_READ,
            flags=select.KQ_EV_ADD | select.KQ_EV_ENABLE,
        )

        print(f"\n  Registered kevent:")
        print(f"    ident  = {ev.ident} (file descriptor)")
        print(f"    filter = {ev.filter} (KQ_FILTER_READ={select.KQ_FILTER_READ})")
        print(f"    flags  = {ev.flags}")

        # Send data and retrieve events
        w.send(b"Hello kqueue! " * 10)  # 140 bytes
        time.sleep(0.01)

        events = kq.control([ev], 4, 0)
        print(f"\n  Events returned: {len(events)}")
        for e in events:
            print(f"    ident  = {e.ident} (fd that is ready)")
            print(f"    filter = {e.filter}")
            print(f"    flags  = {e.flags}")
            print(f"    fflags = {e.fflags}")
            print(f"    data   = {e.data} (bytes available to read!)")
            print(f"    udata  = {e.udata}")

        # Demonstrate multiple filter types
        print("\n  Available kqueue filter constants:")
        filters = [
            ("KQ_FILTER_READ", "KQ_FILTER_READ"),
            ("KQ_FILTER_WRITE", "KQ_FILTER_WRITE"),
            ("KQ_FILTER_AIO", "KQ_FILTER_AIO"),
            ("KQ_FILTER_VNODE", "KQ_FILTER_VNODE"),
            ("KQ_FILTER_PROC", "KQ_FILTER_PROC"),
            ("KQ_FILTER_SIGNAL", "KQ_FILTER_SIGNAL"),
            ("KQ_FILTER_TIMER", "KQ_FILTER_TIMER"),
        ]
        for name, attr in filters:
            val = getattr(select, attr, None)
            status = f"= {val}" if val is not None else "(not available)"
            print(f"    {name:<25} {status}")

        # Demonstrate batch registration: register read + write in one call
        print("\n  Batch registration (one kevent call, two changes):")
        ev_read = select.kevent(r.fileno(), select.KQ_FILTER_READ,
                                select.KQ_EV_ADD)
        ev_write = select.kevent(w.fileno(), select.KQ_FILTER_WRITE,
                                 select.KQ_EV_ADD)
        events = kq.control([ev_read, ev_write], 4, 0)
        print(f"    Registered 2 filters in 1 syscall, got {len(events)} ready events")
        for e in events:
            kind = "READ" if e.filter == select.KQ_FILTER_READ else "WRITE"
            print(f"    fd={e.ident} filter={kind} data={e.data}")

        # Drain and cleanup
        while True:
            try:
                r.recv(4096)
            except BlockingIOError:
                break
        r.close()
        w.close()
        kq.close()

    elif has_epoll:
        print("\n[*] Platform: Linux -- using epoll\n")

        epfd = select.epoll()
        print(f"  epoll fd: {epfd.fileno()}")

        r, w = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        r.setblocking(False)

        # Register for read events
        epfd.register(r.fileno(), select.EPOLLIN)
        print(f"\n  Registered fd {r.fileno()} for EPOLLIN")

        w.send(b"Hello epoll! " * 10)
        time.sleep(0.01)

        events = epfd.poll(0, maxevents=10)
        print(f"\n  Events returned: {len(events)}")
        for fd, ev in events:
            flags = []
            if ev & select.EPOLLIN:
                flags.append("EPOLLIN")
            if ev & select.EPOLLOUT:
                flags.append("EPOLLOUT")
            if ev & select.EPOLLERR:
                flags.append("EPOLLERR")
            if ev & select.EPOLLHUP:
                flags.append("EPOLLHUP")
            print(f"    fd={fd} events={' | '.join(flags)}")

        print("\n  Available epoll event constants:")
        constants = [
            "EPOLLIN", "EPOLLOUT", "EPOLLERR", "EPOLLHUP",
            "EPOLLRDHUP", "EPOLLET", "EPOLLONESHOT",
            "EPOLLEXCLUSIVE", "EPOLLPRI",
        ]
        for name in constants:
            val = getattr(select, name, None)
            status = f"= 0x{val:08x}" if val is not None else "(not available)"
            print(f"    {name:<25} {status}")

        while True:
            try:
                r.recv(4096)
            except BlockingIOError:
                break
        r.close()
        w.close()
        epfd.close()

    else:
        print("\n[!] Neither kqueue nor epoll available on this platform.")
        print("    This demo requires macOS/BSD (kqueue) or Linux (epoll).")

    # Print comparison table regardless of platform
    print("\n  epoll vs kqueue comparison:")
    print("  +---------------------+-------------------------+-------------------------+")
    print("  | Feature             | epoll (Linux)           | kqueue (macOS/BSD)      |")
    print("  +---------------------+-------------------------+-------------------------+")
    print("  | Create              | epoll_create1()         | kqueue()                |")
    print("  | Register            | epoll_ctl(ADD/MOD/DEL)  | kevent(changelist)      |")
    print("  | Wait                | epoll_wait()            | kevent(eventlist)       |")
    print("  | Calls needed        | 2 (ctl + wait)          | 1 (kevent does both)   |")
    print("  | Edge-triggered      | EPOLLET flag            | EV_CLEAR flag           |")
    print("  | One-shot            | EPOLLONESHOT            | EV_ONESHOT              |")
    print("  | Bytes available     | Need ioctl(FIONREAD)    | kevent.data field       |")
    print("  | Non-fd events       | timerfd, signalfd, etc  | Built-in filters        |")
    print("  +---------------------+-------------------------+-------------------------+")
    print("[*] Demo 3 complete.\n")


# ---------------------------------------------------------------------------
# Demo 4: Event-driven server pattern
# ---------------------------------------------------------------------------

def demo_event_loop_patterns():
    """
    Show a typical event-driven server pattern using the best available
    mechanism (kqueue > epoll > select) with the architecture that maps
    to production epoll/kqueue designs.
    """
    print("=" * 70)
    print("DEMO 4: Event-Driven Server Pattern")
    print("=" * 70)

    HOST = "127.0.0.1"
    has_kqueue = hasattr(select, 'kqueue')
    has_epoll = hasattr(select, 'epoll')
    mechanism = "kqueue" if has_kqueue else ("epoll" if has_epoll else "select")
    print(f"\n[*] Using best available mechanism: {mechanism}")

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, 0))
    actual_port = server.getsockname()[1]
    server.listen(5)
    server.setblocking(False)
    print(f"[*] Echo server on {HOST}:{actual_port}")

    NUM_CLIENTS = 4
    MSGS_PER_CLIENT = 3

    def client_worker(client_id, port):
        time.sleep(0.05 * (client_id + 1))
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((HOST, port))
        for i in range(MSGS_PER_CLIENT):
            msg = f"[{mechanism}]Client{client_id}-Msg{i}"
            sock.send(msg.encode())
            echo = sock.recv(1024)
            print(f"    [Client {client_id}] {msg} -> {echo.decode()}")
            time.sleep(0.03)
        sock.close()

    threads = []
    for i in range(NUM_CLIENTS):
        t = threading.Thread(target=client_worker, args=(i, actual_port),
                             daemon=True)
        t.start()
        threads.append(t)

    # Event loop stats
    stats = {"iterations": 0, "events_processed": 0, "bytes_echoed": 0}
    client_sockets = set()
    deadline = time.time() + 5.0

    if has_kqueue:
        # --- kqueue event loop ---
        kq = select.kqueue()
        ev = select.kevent(server.fileno(), select.KQ_FILTER_READ,
                           select.KQ_EV_ADD)
        kq.control([ev], 0, 0)

        while time.time() < deadline:
            stats["iterations"] += 1
            events = kq.control(None, 32, 0.5)

            if not events and not client_sockets:
                if all(not t.is_alive() for t in threads):
                    break

            for e in events:
                stats["events_processed"] += 1
                fd = e.ident

                if fd == server.fileno():
                    conn, addr = server.accept()
                    conn.setblocking(False)
                    client_sockets.add(conn)
                    ev_c = select.kevent(conn.fileno(), select.KQ_FILTER_READ,
                                        select.KQ_EV_ADD)
                    kq.control([ev_c], 0, 0)
                else:
                    sock = None
                    for s in client_sockets:
                        if s.fileno() == fd:
                            sock = s
                            break
                    if sock is None:
                        continue
                    try:
                        data = sock.recv(4096)
                        if data:
                            sock.send(data)
                            stats["bytes_echoed"] += len(data)
                        else:
                            client_sockets.discard(sock)
                            sock.close()
                    except (ConnectionResetError, OSError):
                        client_sockets.discard(sock)
                        try:
                            sock.close()
                        except OSError:
                            pass

        kq.close()

    elif has_epoll:
        # --- epoll event loop ---
        epfd = select.epoll()
        epfd.register(server.fileno(), select.EPOLLIN)
        fd_to_sock = {server.fileno(): server}

        while time.time() < deadline:
            stats["iterations"] += 1
            events = epfd.poll(0.5, maxevents=32)

            if not events and len(fd_to_sock) == 1:
                if all(not t.is_alive() for t in threads):
                    break

            for fd, ev in events:
                stats["events_processed"] += 1
                if fd == server.fileno():
                    conn, addr = server.accept()
                    conn.setblocking(False)
                    client_sockets.add(conn)
                    fd_to_sock[conn.fileno()] = conn
                    epfd.register(conn.fileno(), select.EPOLLIN)
                else:
                    sock = fd_to_sock.get(fd)
                    if sock is None:
                        continue
                    try:
                        data = sock.recv(4096)
                        if data:
                            sock.send(data)
                            stats["bytes_echoed"] += len(data)
                        else:
                            epfd.unregister(fd)
                            del fd_to_sock[fd]
                            client_sockets.discard(sock)
                            sock.close()
                    except (ConnectionResetError, OSError):
                        try:
                            epfd.unregister(fd)
                        except Exception:
                            pass
                        fd_to_sock.pop(fd, None)
                        client_sockets.discard(sock)
                        try:
                            sock.close()
                        except OSError:
                            pass

        epfd.close()

    else:
        # --- select fallback ---
        inputs = [server]
        while time.time() < deadline:
            stats["iterations"] += 1
            readable, _, _ = select.select(inputs, [], [], 0.5)

            if not readable and len(inputs) == 1:
                if all(not t.is_alive() for t in threads):
                    break

            for s in readable:
                stats["events_processed"] += 1
                if s is server:
                    conn, addr = server.accept()
                    conn.setblocking(False)
                    inputs.append(conn)
                    client_sockets.add(conn)
                else:
                    try:
                        data = s.recv(4096)
                        if data:
                            s.send(data)
                            stats["bytes_echoed"] += len(data)
                        else:
                            inputs.remove(s)
                            client_sockets.discard(s)
                            s.close()
                    except (ConnectionResetError, OSError):
                        if s in inputs:
                            inputs.remove(s)
                        client_sockets.discard(s)
                        try:
                            s.close()
                        except OSError:
                            pass

    print(f"\n[*] Event loop stats ({mechanism}):")
    print(f"    Loop iterations:    {stats['iterations']}")
    print(f"    Events processed:   {stats['events_processed']}")
    print(f"    Bytes echoed:       {stats['bytes_echoed']}")
    print(f"    Clients served:     {NUM_CLIENTS}")
    print(f"    Msgs per client:    {MSGS_PER_CLIENT}")

    server.close()
    for s in client_sockets:
        try:
            s.close()
        except OSError:
            pass
    for t in threads:
        t.join(timeout=2)
    print("[*] Demo 4 complete.\n")


# ---------------------------------------------------------------------------
# Demo 5: HFT-style event loop with latency measurement
# ---------------------------------------------------------------------------

def demo_hft_event_loop():
    """
    Simulate an HFT-style event loop processing market data with
    latency measurement. Compares busy-poll vs event-driven approaches.
    """
    print("=" * 70)
    print("DEMO 5: HFT-Style Event Loop with Latency Measurement")
    print("=" * 70)

    HOST = "127.0.0.1"

    # --- Setup: simulated market data feed ---
    feed_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    feed_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    feed_sock.bind((HOST, 0))
    feed_port = feed_sock.getsockname()[1]
    feed_sock.listen(1)

    NUM_MESSAGES = 200
    results = {"event_driven": [], "busy_poll": []}
    ready_event = threading.Event()

    def market_data_producer(port, ready_ev, num_msgs):
        """Simulate exchange sending market data updates."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.connect((HOST, port))
        ready_ev.wait()
        for i in range(num_msgs):
            # Embed send timestamp in the message
            ts = time.perf_counter_ns()
            msg = f"{ts}|AAPL|{150.00 + random.random():.2f}|{random.randint(100, 10000)}"
            sock.send(msg.encode())
            # Simulate ~100us inter-message gap (realistic for busy symbol)
            time.sleep(0.0001)
        sock.close()

    # ---- Approach 1: Event-driven (select-based, simulating epoll behavior) ----
    print("\n[*] Approach 1: Event-driven (select with timeout=0)")
    producer = threading.Thread(
        target=market_data_producer,
        args=(feed_port, ready_event, NUM_MESSAGES),
        daemon=True,
    )
    producer.start()

    conn, _ = feed_sock.accept()
    conn.setblocking(False)
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    ready_event.set()
    received = 0
    event_latencies = []
    deadline = time.time() + 5.0
    idle_iterations = 0

    while received < NUM_MESSAGES and time.time() < deadline:
        readable, _, _ = select.select([conn], [], [], 0)  # non-blocking
        if readable:
            try:
                data = conn.recv(4096)
                recv_ts = time.perf_counter_ns()
                if not data:
                    break
                # Parse potentially multiple messages (TCP stream)
                for msg in data.decode(errors="replace").split("|AAPL|"):
                    parts = msg.split("|")
                    if len(parts) >= 1:
                        try:
                            send_ts = int(parts[0])
                            latency_us = (recv_ts - send_ts) / 1000.0
                            if 0 < latency_us < 100000:
                                event_latencies.append(latency_us)
                                received += 1
                        except (ValueError, IndexError):
                            pass
            except BlockingIOError:
                pass
        else:
            idle_iterations += 1

    conn.close()
    producer.join(timeout=2)

    # ---- Approach 2: Busy polling (tight recv loop, no select) ----
    print("[*] Approach 2: Busy polling (tight recv loop, no select)")

    feed_sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    feed_sock2.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    feed_sock2.bind((HOST, 0))
    feed_port2 = feed_sock2.getsockname()[1]
    feed_sock2.listen(1)

    ready_event2 = threading.Event()
    producer2 = threading.Thread(
        target=market_data_producer,
        args=(feed_port2, ready_event2, NUM_MESSAGES),
        daemon=True,
    )
    producer2.start()

    conn2, _ = feed_sock2.accept()
    conn2.setblocking(False)
    conn2.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    ready_event2.set()
    received2 = 0
    busy_latencies = []
    deadline = time.time() + 5.0
    spin_count = 0

    while received2 < NUM_MESSAGES and time.time() < deadline:
        spin_count += 1
        try:
            data = conn2.recv(4096)
            recv_ts = time.perf_counter_ns()
            if not data:
                break
            for msg in data.decode(errors="replace").split("|AAPL|"):
                parts = msg.split("|")
                if len(parts) >= 1:
                    try:
                        send_ts = int(parts[0])
                        latency_us = (recv_ts - send_ts) / 1000.0
                        if 0 < latency_us < 100000:
                            busy_latencies.append(latency_us)
                            received2 += 1
                    except (ValueError, IndexError):
                        pass
        except BlockingIOError:
            pass  # spin -- no sleep, no select

    conn2.close()
    producer2.join(timeout=2)
    feed_sock2.close()
    feed_sock.close()

    # ---- Results ----
    def print_stats(name, latencies):
        if not latencies:
            print(f"\n  {name}: No data collected")
            return
        latencies.sort()
        avg = sum(latencies) / len(latencies)
        p50 = latencies[len(latencies) // 2]
        p99 = latencies[int(len(latencies) * 0.99)]
        mn = latencies[0]
        mx = latencies[-1]
        print(f"\n  {name} ({len(latencies)} messages):")
        print(f"    Mean:   {avg:>10.1f} us")
        print(f"    P50:    {p50:>10.1f} us")
        print(f"    P99:    {p99:>10.1f} us")
        print(f"    Min:    {mn:>10.1f} us")
        print(f"    Max:    {mx:>10.1f} us")

    print_stats("Event-driven (select)", event_latencies)
    print(f"    Idle iterations: {idle_iterations}")
    print_stats("Busy polling (spin)", busy_latencies)
    print(f"    Total spins:     {spin_count}")

    print("\n  Analysis:")
    print("  +--------------------------+-----------------------------------+")
    print("  | Event-driven             | Busy polling                      |")
    print("  +--------------------------+-----------------------------------+")
    print("  | select/epoll_wait call   | Direct recv() in tight loop       |")
    print("  | CPU-efficient (sleeps)   | Burns 100% of one CPU core        |")
    print("  | Higher tail latency      | Lower, more consistent latency    |")
    print("  | Good for many sockets    | Best for 1-5 critical sockets     |")
    print("  | Production feed handlers | Ultra-low-latency order path      |")
    print("  +--------------------------+-----------------------------------+")

    print("[*] Demo 5 complete.\n")


# ---------------------------------------------------------------------------
# Key Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for interview preparation."""
    print("""
================================================================================
KEY TAKEAWAYS - EPOLL, KQUEUE, AND EVENT-DRIVEN I/O
================================================================================

1. epoll (Linux) and kqueue (macOS/BSD) achieve O(1) per-ready-fd notification
   by separating registration from waiting. The kernel maintains a ready list
   via callbacks -- no scanning of all monitored fds on each wait call.

2. Edge-triggered (EPOLLET / EV_CLEAR) fires ONCE on state transition. You
   MUST drain the entire buffer (read until EAGAIN) or data is silently lost.
   Level-triggered re-notifies on every wait while data remains -- forgiving
   but generates more syscalls.

3. select() is O(n) with an FD_SETSIZE=1024 hard limit. poll() removes the fd
   limit but is still O(n). epoll/kqueue scale to hundreds of thousands of
   connections with constant per-event cost.

4. kqueue is more versatile than epoll: it monitors signals, timers, processes,
   and filesystem events through a unified kevent interface. epoll achieves
   similar scope through companion mechanisms (timerfd, signalfd, inotify).

5. HFT feed handlers typically use edge-triggered epoll/kqueue for market data
   (1-5 us latency). The most latency-critical paths (order entry) use busy
   polling or kernel bypass (DPDK, ef_vi) for sub-microsecond latency.

6. INTERVIEW ESSENTIALS:
   - O(1) mechanism: kernel callbacks populate ready list (no scanning)
   - Edge vs level: edge fires once (must drain), level re-fires (forgiving)
   - kqueue batches registration + polling in one kevent() syscall
   - Busy polling trades CPU for latency (no syscall overhead)
   - EPOLLONESHOT prevents thundering herd in multi-threaded designs
   - Edge-triggered + non-blocking I/O = mandatory combination
================================================================================
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

CPP_REFERENCE = """
=== C/C++ REFERENCE IMPLEMENTATION ===

#include <sys/epoll.h>
#include <unistd.h>
#include <fcntl.h>
#include <cstring>

// Full epoll event loop -- replaces Python's selectors module.
// This is the core of every Linux high-performance server.

void epoll_event_loop(int listen_fd) {
    // 1. Create epoll instance (replaces selectors.DefaultSelector())
    int epfd = epoll_create1(0);

    // 2. Add listening socket with edge-triggered mode
    struct epoll_event ev;
    ev.events = EPOLLIN | EPOLLET;  // edge-triggered read
    ev.data.fd = listen_fd;
    epoll_ctl(epfd, EPOLL_CTL_ADD, listen_fd, &ev);

    // 3. Event loop
    struct epoll_event events[1024];
    for (;;) {
        // Block until events arrive (or use timeout=0 for busy poll)
        int nfds = epoll_wait(epfd, events, 1024, -1);

        for (int i = 0; i < nfds; i++) {
            int fd = events[i].data.fd;

            if (fd == listen_fd) {
                // Accept new connections
                int client = accept4(listen_fd, NULL, NULL, SOCK_NONBLOCK);
                ev.events = EPOLLIN | EPOLLET | EPOLLONESHOT;
                ev.data.fd = client;
                epoll_ctl(epfd, EPOLL_CTL_ADD, client, &ev);
            } else {
                // Handle client data (must drain buffer in ET mode)
                char buf[4096];
                ssize_t n;
                while ((n = read(fd, buf, sizeof(buf))) > 0) {
                    // process data
                }
                // Re-arm EPOLLONESHOT after handling
                ev.events = EPOLLIN | EPOLLET | EPOLLONESHOT;
                ev.data.fd = fd;
                epoll_ctl(epfd, EPOLL_CTL_MOD, fd, &ev);
            }
        }
    }
}

// KEY: epoll_wait is O(ready_fds), not O(total_fds) like select/poll.
// EPOLLET (edge-triggered): notifies once per state change, must drain.
// EPOLLONESHOT: prevents thundering herd in multi-threaded servers.
"""

if __name__ == "__main__":
    demos = {
        "1": ("select vs epoll/kqueue scaling", demo_epoll_vs_select_scaling),
        "2": ("Level vs edge-triggered", demo_level_vs_edge_triggered),
        "3": ("kqueue/epoll architecture", demo_kqueue_architecture),
        "4": ("Event-driven server pattern", demo_event_loop_patterns),
        "5": ("HFT event loop + latency", demo_hft_event_loop),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos):
                demos[key][1]()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        print("Day 53: epoll and kqueue Demos")
        print("-" * 40)
        for key, (desc, _) in sorted(demos.items()):
            print(f"  {key}. {desc}")
        print(f"\nUsage: python {sys.argv[0]} [1-5|all]")
        print("\nRunning all demos...\n")
        for key in sorted(demos):
            demos[key][1]()
        print_takeaways()
        print(CPP_REFERENCE)

# =============================================================================
# FURTHER READING
# =============================================================================
# - epoll(7) — Linux man page —
#   https://man7.org/linux/man-pages/man7/epoll.7.html
# - kqueue(2) — FreeBSD man page (BSD/macOS event notification) —
#   https://man.freebsd.org/cgi/man.cgi?kqueue
# - Dan Kegel, "The C10K problem" — http://www.kegel.com/c10k.html
# =============================================================================

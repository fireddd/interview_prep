# Recall — Phase 7: Socket Programming

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase7_socket_programming`.

## Day 48 — Socket Fundamentals
- Q: Why is a socket implemented as a file descriptor, and what does that buy you?
  A: The Unix kernel multiplexes all I/O through one unified descriptor table
     ("everything is a file descriptor"). Because a socket is just an fd,
     read/write/close work on it, and select/poll/epoll can monitor sockets
     alongside pipes, files, and timers through a single mechanism — so one
     event loop handles market data, order entry, and logging together.
- Q: Contrast AF_INET, AF_UNIX and the SOCK_STREAM vs SOCK_DGRAM socket types.
  A: Address families pick the protocol domain: AF_INET = IPv4, AF_INET6 =
     IPv6, AF_UNIX = local IPC over the filesystem (skips the TCP/IP stack).
     Socket types pick semantics: SOCK_STREAM = reliable ordered byte stream
     (TCP), SOCK_DGRAM = unreliable but boundary-preserving datagrams (UDP).
- Q: Why must you convert ports/addresses with htons/htonl, and what breaks otherwise?
  A: Network byte order is big-endian; most CPUs are little-endian. Without
     htons/htonl on the wire you'd send the byte-swapped value, so a peer on a
     different-endian host (or the network itself) interprets the wrong port
     or address. The ntoh* pair converts back on receive.
- Q: Walk the TCP server-side socket lifecycle in call order.
  A: socket() -> bind() (claim address/port) -> listen() (mark passive, set
     backlog) -> accept() (blocks, returns a NEW connected fd per client on
     the completed 3-way handshake) -> recv()/send() -> close() (sends FIN,
     4-way teardown). The client side skips bind/listen: socket() -> connect().

## Day 49 — TCP Client/Server Programming
- Q: Why are send() and recv() not one-message operations, and what's the standard bug?
  A: TCP is a byte stream with no message boundaries. send() returns once data
     is copied into the kernel send buffer (not delivered), and recv() returns
     whatever is currently in the receive buffer — possibly fewer bytes than
     one logical message, or several messages coalesced. The #1 bug is treating
     one recv() as one message; you must loop and handle partial reads/writes.
- Q: Since TCP has no message boundaries, how do you frame messages on the wire?
  A: Length-prefix framing (write an N-byte length header, then read exactly
     that many bytes — used by most exchange protocols) or a delimiter (e.g. a
     newline you scan for). Both let the receiver reconstruct logical messages
     from an arbitrary byte stream.
- Q: What does TCP_NODELAY disable and why is it mandatory for low-latency trading?
  A: It disables Nagle's algorithm, which buffers small writes waiting for an
     ACK to coalesce them. Combined with delayed ACKs this can stall a small
     message up to ~200ms. Trading sends tiny latency-critical orders, so you
     never want them held back — set TCP_NODELAY on every trading socket.
- Q: Distinguish shutdown(SHUT_WR) from close(), and when you'd use the half-close.
  A: shutdown(SHUT_WR) sends a FIN to signal "I'm done sending" but keeps the
     socket readable, so you can still recv() the peer's remaining response —
     a half-close. close() releases the fd entirely (once refcount hits zero).
     Use half-close for request/response where you finish sending then drain.

## Day 50 — UDP Client/Server Programming
- Q: What guarantees does UDP drop versus TCP, and what does it preserve in exchange?
  A: It drops the handshake, sequence numbers, flow control, and retransmission
     — so no ordering, delivery, or duplicate guarantees. In exchange each
     sendto() maps to exactly one datagram and recvfrom() returns exactly one
     complete datagram, so message boundaries are preserved, with only an
     8-byte header vs TCP's 20-60.
- Q: What does connect() on a SOCK_DGRAM socket actually do — does it handshake?
  A: No handshake. It sets a default peer so you can use send()/recv(), enables
     kernel-side source filtering (drops datagrams from other peers), caches
     the route, and — critically — lets the socket receive ICMP errors like
     port-unreachable delivered as ECONNREFUSED.
- Q: Why does an unconnected UDP socket never see a "port unreachable" error?
  A: ICMP Port Unreachable (Type 3, Code 3) is returned when a datagram hits a
     port with no listener, but the kernel can only deliver that error to a
     socket with a known peer. Unconnected sockets silently discard it; only
     connected UDP sockets get ECONNREFUSED — useful for fast failover.
- Q: What happens if your recvfrom() buffer is smaller than the datagram, and how to avoid it?
  A: The excess bytes are permanently discarded (truncated) — UDP won't refetch
     them. Size the buffer for the largest expected datagram, and keep payloads
     under the MTU (~1472 bytes) so a datagram fits in one IP packet and avoids
     fragmentation (where losing one fragment loses the whole datagram).

## Day 51 — Non-Blocking I/O
- Q: What does a non-blocking recv() do when no data is ready, and how do you detect it in Python?
  A: Instead of parking the thread, the kernel returns immediately with
     EAGAIN/EWOULDBLOCK. In Python 3 this surfaces as BlockingIOError, which
     you catch portably; it means "nothing right now, come back later," so the
     thread is free to do other work instead of sleeping.
- Q: A non-blocking connect() returns EINPROGRESS. How do you find out if it succeeded?
  A: connect() can't finish instantly, so it returns EINPROGRESS. You register
     the fd for writability in select/poll/epoll; when it signals ready you
     read SO_ERROR via getsockopt — 0 means connected, otherwise it holds the
     actual error (e.g. ECONNREFUSED).
- Q: In non-blocking mode why must you track bytes sent, and why loop accept() until EAGAIN?
  A: A non-blocking send() may accept only part of your buffer (the send buffer
     filled), so you must record how many bytes went and retry the remainder.
     Likewise accept() may have several pending connections; with edge-triggered
     epoll you're notified once, so you must loop accept() until EAGAIN or you
     silently strand connections.
- Q: Why does HFT prefer spin-polling non-blocking sockets over epoll, and what's the cost?
  A: Blocking/kernel-driven I/O injects the scheduler into the path, adding
     variable wakeup jitter. Busy-waiting on a non-blocking socket keeps the
     kernel scheduler out entirely, giving sub-microsecond, predictable latency.
     The cost is 100% CPU on a dedicated pinned core — acceptable for a few
     latency-critical feeds, not for thousands of connections (that's epoll's job).

## Day 52 — select() and poll()
- Q: What problem does I/O multiplexing solve that thread-per-client and busy-polling don't?
  A: Thread-per-client doesn't scale to thousands of threads (memory, context
     switches); a busy-poll loop burns CPU checking every socket. Multiplexing
     lets one thread hand the kernel a set of fds and ask "which are ready?" —
     the kernel returns only the ready ones, which you can then read without
     blocking.
- Q: What are the two key limits of select() and how does poll() differ?
  A: select() uses a fixed-size bitmap capped at FD_SETSIZE (1024) — it can't
     monitor an fd number >= 1024 — and is O(n): the kernel linearly scans
     every fd each call. poll() uses a pollfd array, removing the fd-number
     limit, but is still O(n) per call. select() wins on portability (Windows).
- Q: What does "level-triggered" mean for select/poll, and why does readiness ≠ completion?
  A: Level-triggered means a ready fd is re-reported on every call as long as
     the condition holds (data still buffered, send space still free) — it's
     forgiving; you can read partially and get told again. "Readable" only means
     SOME data is available, not a whole message, so you still loop and handle
     partial reads.
- Q: Given both are O(n), when is select/poll still the right tool in fast systems?
  A: For small fd counts (< ~50) the O(n) scan is negligible, and select is
     handy for connect-timeout patterns (wait on writability with a timeout)
     and for mixing socket types. Only at thousands of connections does the
     O(n) cost force a move to epoll/kqueue — and ultimately kernel bypass.

## Day 53 — epoll and kqueue
- Q: How do epoll/kqueue achieve O(1)-per-ready-fd where select/poll are O(n)?
  A: They separate registration from waiting: you epoll_ctl(ADD) fds once and
     the kernel maintains the interest set. On an event the kernel uses a
     callback to append the fd to a ready list, so epoll_wait returns only the
     ready fds — no rescanning all monitored fds, and no re-copying the whole
     set from userspace each call. Cost scales with events, not total fds.
- Q: Explain edge-triggered vs level-triggered, and the mandatory pairing for edge mode.
  A: Level-triggered re-notifies every wait while data remains (forgiving, more
     syscalls). Edge-triggered (EPOLLET / EV_CLEAR) fires ONCE on a state
     transition, so if you don't drain the buffer you never hear about the
     leftover data again. Edge-triggered therefore MUST be paired with
     non-blocking I/O and a read-until-EAGAIN loop.
- Q: What makes kqueue more versatile than bare epoll?
  A: kqueue's single kevent interface monitors sockets, timers, signals,
     process events, and filesystem changes uniformly, and batches registration
     plus polling in one syscall. epoll only does fds natively; it reaches the
     same scope via companion fds — timerfd, signalfd, inotify.
- Q: What does EPOLLONESHOT solve in a multi-threaded event loop?
  A: Without it, when several worker threads wait on the same epoll, one ready
     fd can wake multiple threads (thundering herd) that race on the same
     connection. EPOLLONESHOT disables the fd after one delivery until it's
     explicitly re-armed, guaranteeing exactly one thread handles it.

## Day 54 — Socket Options
- Q: What is TIME_WAIT, and what does SO_REUSEADDR let you do about it?
  A: The side sending the final FIN sits in TIME_WAIT for 2*MSL (~60s) so
     delayed duplicate packets from the old connection can't be mistaken for a
     new connection's data. During it the kernel refuses to rebind the same
     (addr, port), giving "Address already in use" on restart. SO_REUSEADDR
     permits the rebind immediately — essential so a restarting gateway isn't
     dark for 60s.
- Q: What does SO_REUSEPORT enable that SO_REUSEADDR does not?
  A: SO_REUSEPORT (Linux 3.9+) lets MULTIPLE sockets bind the same (addr, port);
     the kernel load-balances incoming connections/datagrams across them by
     hashing the source IP/port. It's kernel-level sharding across worker
     processes — SO_REUSEADDR is only about reclaiming a TIME_WAIT address.
- Q: Why tune SO_RCVBUF/SO_SNDBUF, and why re-read them with getsockopt after setting?
  A: Buffers must cover the bandwidth-delay product; too small and throughput
     collapses during bursts because there's nowhere to hold in-flight bytes.
     You re-read via getsockopt because the kernel may cap the value to a sysctl
     max or double your request for bookkeeping — always log the actual value.
- Q: What does SO_KEEPALIVE buy on an exchange connection, and why the default is inadequate?
  A: It has the kernel send periodic probes to detect a dead/half-open peer;
     without traffic a silently-dropped link would look alive forever. The
     default idle timer is 2+ hours — useless for trading — so you set
     aggressive keepalive timers to detect a dead exchange link in seconds.

## Day 55 — Advanced Sockets
- Q: Why are Unix domain sockets 5-10x faster than TCP over 127.0.0.1?
  A: TCP loopback still traverses the full TCP/IP stack — segmentation,
     checksums, sequence numbers, congestion control — even though it never
     leaves the box. AF_UNIX skips all of it: data is copied directly between
     kernel buffers, with no headers, routing, or ports (~1-2us vs ~10-20us).
- Q: What is SCM_RIGHTS fd passing, and which operational win does it unlock?
  A: Using sendmsg/recvmsg ancillary data, one process passes an open file
     descriptor to another over a Unix socket; the kernel duplicates it into the
     receiver's fd table (it's not just the number). This enables zero-downtime
     restarts — hand live client sockets to a new process instance without
     dropping connections.
- Q: What can sendmsg/recvmsg do that plain send/recv cannot?
  A: They carry ancillary/control data alongside the payload — kernel
     timestamps (for latency measurement) and fd passing via SCM_RIGHTS — and
     support scatter-gather I/O across multiple buffers in one call. Regular
     send/recv only move a single contiguous payload.
- Q: How does scatter-gather I/O (writev/sendmsg) reduce latency in protocol code?
  A: It sends a header buffer and a payload buffer (or more) in a single
     syscall, so you don't first memcpy them into one contiguous buffer. Fewer
     copies and one syscall instead of several cuts latency when assembling
     multi-part protocol messages.

## Day 56 — Connection Pooling
- Q: What handshake cost does a connection pool eliminate, and where does it hurt most?
  A: Every new TCP connection costs 1.5 RTT for the 3-way handshake before the
     first byte flows — ~150us in colocation, ~1.5ms cross-DC, ~75ms
     cross-region. A pool keeps connections pre-established so only startup pays
     the tax; requests skip straight to send/recv, keeping the handshake off
     the critical path.
- Q: Why check connections out LIFO rather than FIFO or round-robin?
  A: LIFO keeps a small set of connections hot: the most-recently-used one has
     the warmest TCP state (congestion window grown, not idle-reset) and the
     warmest CPU/cache state. Round-robin spreads use across all connections,
     keeping every one lukewarm; LIFO concentrates traffic and lets idle extras
     be reaped.
- Q: Why layer TCP keepalive AND application heartbeats instead of just one?
  A: Kernel keepalive detects a fully dead link but can miss an application that
     is hung yet whose TCP stack still ACKs; app-level heartbeats prove the peer
     process is actually processing. Together they catch both dead and half-open
     (stuck-application) connections robustly.
- Q: Why add jitter to exponential backoff, and what does a circuit breaker add on top?
  A: Pure exponential backoff makes many clients that failed together retry at
     the same instants — synchronized thundering-herd storms that re-crash the
     recovering service. Jitter randomizes the delays to spread retries. A
     circuit breaker goes further: after confirmed failures it fails requests
     fast instead of waiting on timeouts, saving microseconds on the hot path.

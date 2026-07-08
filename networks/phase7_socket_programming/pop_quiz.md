# Pop Quiz — Computer Networks, Phase 7: Socket Programming

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech sockets`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## The Sockets API — `day_48_socket_fundamentals.py`
1. What is a socket in one sentence, and why does "a socket is a file descriptor" matter?
2. Name the main address families (AF_INET, AF_INET6, AF_UNIX) and when you'd reach for AF_UNIX.
3. SOCK_STREAM vs SOCK_DGRAM — reliability, ordering, and message boundaries?
4. Why do HFT market data feeds use UDP multicast instead of TCP? Name three reasons.
5. What is network byte order, which conversion functions apply to ports vs addresses, and what's the classic bug if you forget `htons()`?
6. Walk the TCP socket lifecycle syscalls on the server side and the client side.
7. Why does `socket()` return a small integer, and what per-process limit applies?
8. What is kernel bypass (DPDK, ef_vi), what does it eliminate, and what do you give up?

## TCP Client/Server & Connection Handling — `day_49_tcp_client_server.py`
1. Why is "send() and recv() are not atomic message operations" the #1 socket bug?
2. TCP is a byte stream — what two framing strategies delimit messages, and which do exchange protocols use?
3. What does the `recv_exactly(sock, n)` loop do, and why is it necessary?
4. `sendall()` vs `send()` — what's the difference?
5. `shutdown(SHUT_WR)` vs `close()` — what does each do, and what is the half-close pattern for?
6. What is Nagle's algorithm, why is TCP_NODELAY mandatory in HFT, and what is TCP_QUICKACK?
7. What does SO_LINGER with `l_onoff=1, l_linger=0` do, and why is it dangerous?
8. How much does TCP connection establishment cost, and how do HFT systems avoid paying it repeatedly?
9. Name the key connection errors (ECONNREFUSED, ETIMEDOUT, ECONNRESET, EPIPE) — which is immediate vs expensive?

## UDP Client/Server — `day_50_udp_client_server.py`
1. `sendto`/`recvfrom` vs `send`/`recv` on a UDP socket — what does calling `connect()` on a UDP socket actually do?
2. Name the three things `connect()` on a UDP socket enables.
3. What happens when you send a UDP datagram to a closed port, and why do connected vs unconnected sockets behave differently?
4. What is the maximum UDP datagram size, and why is IP fragmentation bad for HFT?
5. If `recvfrom`'s buffer is smaller than the arriving datagram, what happens?
6. How do you detect packet loss on a UDP market data feed, and what are the recovery options?
7. What is UDP's header overhead vs TCP, and which guarantees does UDP NOT provide?

## Blocking vs Non-Blocking I/O — `day_51_nonblocking_io.py`
1. What does non-blocking mode change about recv/send/accept, and what error signals "would block"?
2. Name the two ways to set a socket non-blocking.
3. On Linux, what is the relationship between EAGAIN and EWOULDBLOCK, and which Python exception catches them?
4. How does non-blocking `connect()` work (EINPROGRESS), and how do you detect completion and check for an error?
5. Why is non-blocking connect critical when a trading system connects to many exchange gateways?
6. Why can't you use `sendall()` on a non-blocking socket, and how do HFT systems handle partial sends?
7. In edge-triggered epoll, why must `accept()` be called in a loop until EAGAIN?
8. Spin-polling vs blocking — the latency/CPU trade-off, and when would you NOT spin-poll?

## I/O Multiplexing: select & poll — `day_52_select_poll.py`
1. What problem does I/O multiplexing solve versus thread-per-client and a busy non-blocking loop?
2. How does `select()` work, and what are its two critical limitations?
3. How does `poll()` improve on `select()`, and which limitation does it still share?
4. What is the difference between readiness and completion (select/poll vs Windows IOCP)?
5. Level-triggered vs edge-triggered — define both.
6. Why do HFT systems prefer edge-triggered?
7. Name the three timeout modes, and the unit difference between `select.select` and `poll.poll` in Python.
8. How do you implement a connect timeout using non-blocking connect + `select`?

## epoll, kqueue & the C10K Problem — `day_53_epoll_kqueue.py`
1. Why don't `select`/`poll` scale — what's the cost per call at 10,000 fds?
2. What is the fundamental design shift of epoll/kqueue versus select/poll?
3. Name epoll's three syscalls and their roles.
4. Why is `epoll_wait` O(1) per ready fd rather than O(n)?
5. How does kqueue differ from epoll (single call, event scope, `kevent.data`)?
6. What is the mandatory read pattern under edge-triggered mode, and the #1 bug if you get it wrong?
7. What is the C10K problem, and how do epoll/kqueue solve it?
8. Describe the HFT event-loop patterns (event-driven, busy-poll, hybrid) and where kernel bypass fits.

## Socket Options — `day_54_socket_options.py`
1. SO_REUSEADDR — what problem does it solve, and why does TIME_WAIT exist in the first place?
2. SO_REUSEPORT vs SO_REUSEADDR — the difference, and what does SO_REUSEPORT enable?
3. TCP_NODELAY — what does it disable, and describe the deadly Nagle + delayed-ACK interaction.
4. When would you deliberately NOT disable Nagle?
5. SO_RCVBUF / SO_SNDBUF — how do they relate to throughput (BDP), and what does Linux do to the value you set?
6. SO_KEEPALIVE — default timers vs HFT-tuned, and why use it in addition to application heartbeats?
7. SO_LINGER with `l_onoff=1, l_linger=0` — behavior and risk?
8. Why are hardware timestamps (SO_TIMESTAMPING) the gold standard over software timestamps?

## Advanced Sockets: Unix Domain, Scatter-Gather, FD Passing — `day_55_advanced_sockets.py`
1. Why are Unix domain sockets faster than TCP loopback (127.0.0.1)?
2. When would you still choose TCP loopback over a Unix socket?
3. What is scatter-gather I/O (`writev`/`sendmsg`), and what two costs does it avoid?
4. What is ancillary data (cmsg), and what can `sendmsg`/`recvmsg` carry that `send`/`recv` cannot?
5. What does SCM_RIGHTS do, and how does it enable zero-downtime restarts?
6. After fd passing via SCM_RIGHTS, what happens to the original fd, and when is the kernel object freed?
7. Abstract-namespace vs filesystem-path Unix sockets (Linux) — the difference?

## Connection Pooling — `day_56_connection_pooling.py`
1. Why pool connections — what latency cost does pooling eliminate, and roughly how much?
2. Name the connection lifecycle states in a pool.
3. LIFO vs FIFO checkout — which do latency-sensitive systems prefer and why?
4. Name the three health-check strategies and their trade-offs.
5. Probe-on-checkout vs background probing — the trade-off, and the best-practice hybrid?
6. What is a half-open connection, what causes it, and how do you detect it?
7. How does pre-warming during pre-market help, and why does an idle connection add latency on its first send?
8. Pool sizing — the consequences of too few vs too many connections?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The Sockets API
1. A socket is a file descriptor that represents one endpoint of a network communication channel. Because it's an fd, the same read/write/close and the same select/poll/epoll machinery that works on files, pipes, and timers also works on sockets — the "everything is a file descriptor" philosophy — so one event loop can multiplex market data, order entry, and logging through a single epoll instance.
2. AF_INET (IPv4, 32-bit addrs), AF_INET6 (IPv6, 128-bit), AF_UNIX (local IPC via a filesystem path). Reach for AF_UNIX for co-located processes on the same machine (risk engine ↔ order gateway): it skips the entire TCP/IP stack (no checksum, routing, segmentation), giving ~1-2us IPC vs ~5-10us for AF_INET loopback.
3. SOCK_STREAM (TCP) is a reliable, ordered byte stream with NO message boundaries — two `send()`s may arrive as one `recv()` or vice versa. SOCK_DGRAM (UDP) preserves message boundaries (one `sendto` = one `recvfrom`) but is unreliable: packets may be lost, duplicated, or reordered.
4. (1) Fan-out — one multicast packet serves thousands of subscribers with no per-client connection state; (2) no retransmission delay — TCP retransmits add unpredictable latency spikes, and the app can request recovery on a side channel or skip stale data; (3) no head-of-line blocking — one lost packet doesn't stall later packets; (4) lower kernel overhead — no connection state, congestion control, or ACK processing.
5. Network byte order is big-endian; most CPUs (x86) are little-endian. Use `htons`/`ntohs` for 16-bit values (ports) and `htonl`/`ntohl` for 32-bit values (IPv4 addresses). Forgetting `htons()` on a port swaps the bytes: binding to port 80 (0x0050) without conversion on little-endian makes the kernel see 0x5000 = port 20480, so you listen on the wrong port.
6. Server: `socket()` → `bind()` → `listen()` → `accept()` (blocks; returns a NEW connection fd) → `recv()`/`send()` → `close()`. Client: `socket()` → `connect()` (triggers the SYN / SYN-ACK / ACK handshake) → `send()`/`recv()` → `close()`.
7. Because it's an index into the per-process file descriptor table (a simple array). Small integers are cheap to pass and to use with `select()` (a bitmap indexed by fd). The kernel enforces a per-process limit via `ulimit -n` (often 1024 by default).
8. Kernel bypass (DPDK, Solarflare ef_vi) maps NIC memory directly into userspace, eliminating syscall overhead (~200-500ns per send/recv) and the whole socket → TCP/IP → driver path. What you give up: there is NO file descriptor, so you cannot use epoll on a bypass "socket" — you lose the unified fd abstraction.

## TCP Client/Server & Connection Handling
1. Because TCP is a byte stream: `send()` may write fewer bytes than requested (buffer nearly full, EINTR), and `recv()` returns whatever is currently in the receive buffer — which may be more or fewer bytes than a single logical message. Treating one recv as one message silently corrupts framing.
2. (1) Length-prefix: first 2-4 bytes encode the payload length, then read exactly that many bytes — used by most exchange protocols (CME MDP3, NASDAQ ITCH). (2) Delimiter: messages end in a special byte (e.g. newline for FIX tag=value), so you buffer and scan for it. (Fixed-size framing is a rare third option.)
3. It loops calling `recv(n - len(buf))`, appending chunks until exactly `n` bytes are accumulated (raising if the peer closes early). It's necessary because a single `recv()` can return a partial message; you must reassemble the full frame yourself.
4. `send()` may perform a partial write (returns fewer bytes than given). `sendall()` loops internally until every byte is written (or it raises). Always prefer `sendall()` unless you need fine-grained control (e.g. on a non-blocking socket).
5. `close()` decrements the fd's refcount and, at zero, sends FIN and releases the fd (which becomes invalid). `shutdown(SHUT_WR)` sends a FIN but keeps the socket open for reading — a "half-close." The half-close pattern lets a client signal "I'm done sending" (server's `recv()` returns 0) while still receiving the server's response.
6. Nagle coalesces small writes: it holds a small segment waiting for the ACK of the previous one, adding up to ~200ms of latency to small messages. HFT orders are tiny (50-200 bytes) and must go out immediately, so TCP_NODELAY=1 is set on every trading socket. TCP_QUICKACK (Linux) disables delayed ACKs on the receiver side — set both to kill both halves of the Nagle/delayed-ACK deadlock (QUICKACK must be re-set after each recv).
7. It performs an abortive close: `close()` sends an RST immediately, discards any unsent data, and skips TIME_WAIT. Dangerous because unsent order confirmations are lost and the peer sees a reset — better to use SO_REUSEADDR/SO_REUSEPORT to avoid TIME_WAIT port exhaustion.
8. Establishment costs 1.5 RTT (SYN, SYN-ACK, ACK) — ~20-50us loopback, ~100-500us same-DC, tens of ms cross-continent. HFT systems keep persistent connections to exchanges, pre-established before market open, so no handshake latency sits on the trading path; if one drops, they reconnect with fixed short retries (not exponential backoff).
9. ConnectionRefused (ECONNREFUSED) — server not listening, RST received, immediate. Timeout (ETIMEDOUT) — SYN/data timeout, expensive (1-75s default). Reset (ECONNRESET) — peer sent RST (crash/abort/firewall), data may be lost, reconnect. BrokenPipe (EPIPE) — wrote to a peer that closed. Immediate = ConnectionRefused; expensive = Timeout.

## UDP Client/Server
1. `sendto`/`recvfrom` carry the peer address on every call, so one socket talks to many peers. `connect()` on a UDP socket does NOT open a connection (no handshake) — it just sets a default peer, enabling `send`/`recv` and kernel-side source filtering. Connected UDP is also slightly faster because the kernel caches the route lookup.
2. (1) Source filtering — only datagrams from the connected peer are delivered; (2) it lets you use `send()`/`recv()` instead of `sendto`/`recvfrom`; (3) ICMP error delivery — errors like ECONNREFUSED are raised on the socket instead of silently discarded.
3. The receiving host's kernel returns an ICMP Port Unreachable (Type 3, Code 3). A connected UDP socket has a single associated peer, so the kernel matches the error and the next `send`/`recv` raises ConnectionRefusedError. An unconnected socket may have sent to many destinations, so the kernel can't tell which socket the error belongs to — it's silently discarded. (Note firewalls often block ICMP, so don't rely on it in production.)
4. The UDP Length field is 16 bits, so max datagram = 65535 bytes (payload 65527 after the 8-byte header). Any datagram above the path MTU (~1472 bytes UDP payload on Ethernet) is IP-fragmented; losing one fragment forces the whole datagram to be resent and reassembly adds latency — HFT keeps messages below MTU to avoid fragmentation entirely.
5. The excess bytes are truncated and permanently discarded. Size the buffer to the expected message size (+ margin); use 65535 to always be safe, or a fixed exact size (market data messages are typically 64-512 bytes) to avoid waste and cache misses.
6. Application-layer sequence numbers: each message carries a monotonically increasing seq number, and the subscriber detects a gap. Recovery: request retransmission via a separate TCP channel, wait for a periodic snapshot to resync, or fill the gap from an A/B redundant feed. (CME MDP 3.0, NASDAQ ITCH all use this.)
7. UDP header is 8 bytes vs TCP's 20-60. UDP provides no connection setup, no reliability/retransmission, no ordering, no flow/congestion control, and no duplicate suppression — every datagram is independent.

## Blocking vs Non-Blocking I/O
1. If the operation can't complete immediately, the kernel returns an error (EAGAIN/EWOULDBLOCK) instead of blocking the thread. recv with no data, send with a full buffer, and accept with no pending connections all return EAGAIN; connect returns EINPROGRESS.
2. `sock.setblocking(False)` (equivalent to `settimeout(0.0)`), or `fcntl` setting the `O_NONBLOCK` flag on the fd. Both set the same `O_NONBLOCK` bit.
3. On Linux they are identical (both errno 11); on some BSDs they differ, so check for both. In Python 3, `BlockingIOError` (a subclass of OSError, PEP 3151) catches them cleanly.
4. A non-blocking `connect()` returns immediately with EINPROGRESS while the handshake proceeds in the background. You wait for the socket to become writable via select/poll/epoll, then check `getsockopt(SOL_SOCKET, SO_ERROR)` — 0 means connected, non-zero is the connection error.
5. Connecting sequentially to N gateways costs N × RTT. Non-blocking connect lets you fire ALL connections simultaneously and wait for them together, so total time collapses to roughly max(RTT_i) instead of the sum.
6. `sendall()` would loop and, on a non-blocking socket, raise BlockingIOError as soon as the send buffer fills. Instead HFT systems keep a per-connection write buffer: when `send()` returns fewer bytes than requested, the remainder is queued and drained when the socket next reports writable (via epoll/kqueue). This is the core pattern of every event-driven network library.
7. Edge-triggered fires only once per transition. A single notification can represent multiple queued connections, so you must `accept()` in a loop until EAGAIN to drain them all — otherwise the un-accepted connections sit there and the edge won't fire again until a NEW connection arrives.
8. Spin-polling gives the lowest latency (<1us, no wait, no context switch) but burns 100% of a CPU core; blocking sleeps the thread (low CPU) but adds wakeup/scheduling latency. Don't spin-poll when you have thousands of connections (web servers) — it only pays off on a handful of critical-path sockets (e.g. 1-5 exchange feeds) where you can dedicate cores.

## I/O Multiplexing: select & poll
1. Thread-per-client doesn't scale (10K threads = context-switch and memory blowup); a busy non-blocking loop burns CPU checking every socket. I/O multiplexing lets one thread hand the kernel a set of fds and be told exactly which are ready, so it acts only on those and each op is guaranteed not to block.
2. You pass three fd sets (read/write/exception); the kernel scans ALL of them linearly — O(n) — and returns the ready ones. Limitations: FD_SETSIZE = 1024 (a compile-time bitmap limit; can't monitor fd ≥ 1024), and the entire fd_set is copied to the kernel and back on EVERY call while the kernel scans every bit even if only two fds are set.
3. `poll()` uses an array of `pollfd` structs instead of a fixed bitmap, so it has NO fd-number limit and separates requested `events` from returned `revents` (it doesn't clobber the input). But it still scans all fds linearly — O(n) per call — same as select.
4. select/poll report READINESS: the fd is ready for a non-blocking op, but the op may still complete partially ("readable" just means recv will return ≥1 byte). Windows IOCP reports COMPLETION: the kernel tells you the I/O is already done and the data is in your buffer.
5. Level-triggered: as long as the condition holds (data remains in the buffer), each call keeps reporting the fd ready — forgiving, you can't miss data. Edge-triggered: reports only ONCE when the condition transitions false→true; you must drain everything or you won't be notified again until new data arrives.
6. Fewer syscalls/wakeups. With level-triggered, a socket you're not ready to fully process keeps getting returned every call (redundant notifications); edge-triggered fires once and lets you process at your own pace. Fewer wakeups = fewer context switches = lower tail latency.
7. Block forever (None / -1), non-blocking poll (0, return immediately), and timed wait (>0). `select.select` takes seconds as a float; `select.poll().poll` takes milliseconds as an int.
8. Set the socket non-blocking and call `connect()` (catches BlockingIOError/EINPROGRESS), then `select([], [sock], [], timeout)` — if the socket becomes writable, check `getsockopt(SOL_SOCKET, SO_ERROR)==0` for success; if select times out, the connect timed out. Standard pattern for connecting to many exchanges with strict timeouts without threads.

## epoll, kqueue & the C10K Problem
1. On every call they copy the entire fd set into the kernel, the kernel scans all monitored fds linearly (O(n)), and the app re-scans the results (O(n) again) — so even if 1 fd is ready you pay O(n). At 10,000 fds, select is impossible (FD_SETSIZE), poll costs ~200us; epoll stays ~1us.
2. select/poll say "here are ALL my fds, tell me which are ready" on every call. epoll/kqueue say "I'll REGISTER my fds once — you maintain the set — just tell me what CHANGED." Registration is amortized, so the wait cost is proportional only to the number of ready fds, not the total.
3. `epoll_create` (creates the instance, returns an fd; kernel keeps a red-black tree of registered fds + a ready list), `epoll_ctl` (ADD/MOD/DEL an fd in the interest set), and `epoll_wait` (returns ONLY the ready fds; timeout -1 block / 0 non-block / >0 ms).
4. Because the kernel maintains the ready list incrementally: when data arrives on an fd, a callback registered on the socket's wait queue adds that fd to the ready list. `epoll_wait` just returns the ready list — no scan of all registered fds.
5. kqueue uses one call, `kevent()`, that both registers changes (changelist) and retrieves events (eventlist) atomically, and it can batch many changes at once. Its event scope is broader — sockets, signals, timers, processes, vnodes — not just fds. And `kevent.data` tells you HOW MANY bytes are available, so you can size the buffer exactly; epoll only says "readable."
6. You MUST read in a loop until `recv` returns EAGAIN (buffer fully drained), because edge-triggered fires once per transition. The #1 bug: if you don't drain the buffer, leftover data sits in the kernel, `epoll_wait` never re-notifies for that fd, and your app stalls with data available but unread.
7. C10K is the challenge of handling ~10,000+ concurrent connections on one machine — thread-per-client and O(n) select/poll collapse under it. epoll/kqueue solve it by making the wait cost O(ready) instead of O(total) via one-time registration + a kernel-maintained ready list, so idle connections cost nothing.
8. (1) Event-driven: `epoll_wait(timeout=0)` → process the 1-3 ready fds → repeat. (2) Busy-poll: no syscall at all, `recv(NONBLOCK)` on each critical fd in a tight loop, burning CPU for zero latency. (3) Hybrid: spin N times, then fall back to `epoll_wait` if still idle. Kernel bypass (DPDK/ef_vi) or FPGA sits below all of these on the order path where every nanosecond counts; feed handlers often use edge-triggered epoll/kqueue as the "fast enough" option.

## Socket Options
1. After a connection closes, the side that sent the final FIN sits in TIME_WAIT for 2×MSL (~60s on Linux), during which the kernel refuses to rebind that (addr, port). SO_REUSEADDR lets a restart bind immediately. TIME_WAIT exists to absorb delayed duplicate packets from the old connection so a new connection on the same 4-tuple can't receive stale data.
2. SO_REUSEADDR only allows rebinding to a port stuck in TIME_WAIT. SO_REUSEPORT (Linux 3.9+) allows MULTIPLE active sockets to bind the same (addr, port) simultaneously, with the kernel load-balancing incoming connections/datagrams across them via a hash of source IP/port — enabling instant failover, multi-process multicast receivers, and fanout across cores with no user-space routing.
3. It disables Nagle's algorithm, which buffers/coalesces small writes until the previous segment is ACKed. The deadly interaction: sender (Nagle on) holds data waiting for an ACK, while the receiver (delayed ACK) waits ~40ms to piggyback that ACK on a response — adding up to ~40ms per round trip for nothing.
4. For bulk data transfer (file transfer, backups) where throughput matters more than per-message latency — Nagle coalesces small writes into full-MSS segments, reducing header overhead.
5. They cap in-flight data; throughput ≈ buffer / RTT, so the optimal size is the bandwidth-delay product (BDP = bandwidth × RTT). Too small → tiny advertised window → the sender stalls → throughput collapse. Linux DOUBLES the value you set (half is kernel bookkeeping), so `SO_RCVBUF=65536` actually allocates 131072.
6. Default keepalive is ~2 hours idle, then probes every 75s, 9 times — useless for trading. HFT tunes TCP_KEEPIDLE≈5s, KEEPINTVL≈1s, KEEPCNT≈3, detecting a dead peer in ~8s. Use it with app heartbeats because keepalive also catches a hung (deadlocked) application that the kernel still considers alive — belt and suspenders.
7. `close()` sends an RST immediately: no FIN, no TIME_WAIT, unsent data discarded (abortive close). Useful to avoid TIME_WAIT accumulation on a server with many short-lived connections, but dangerous because the peer gets a reset and any unread data is lost — only safe when you're certain the peer already consumed everything.
8. Software timestamps are taken in `recv()` in userspace, so they include kernel scheduling jitter (microseconds of noise). Hardware/NIC timestamps (SO_TIMESTAMPING) are stamped at the wire as the packet arrives, giving accurate, jitter-free latency measurement — essential for HFT latency accounting.

## Advanced Sockets: Unix Domain, Scatter-Gather, FD Passing
1. TCP loopback still traverses the full TCP/IP stack (segmentation, checksums, sequence numbers, congestion control); Unix domain sockets skip all of it and copy data directly between kernel buffers. Measured: ~2-5us for Unix sockets vs ~10-20us for TCP loopback — roughly 5-10x lower latency.
2. When the architecture may later span multiple machines, when you need TCP-specific features/monitoring (e.g. tcpdump), when processes run in different containers/namespaces without a shared filesystem, or when you want one code path for both local and remote.
3. It reads into (scatter) or writes from (gather) multiple non-contiguous buffers in a single syscall — e.g. `writev([header, payload, trailer])`. It avoids both the cost of multiple `write()` syscalls AND the memcpy cost of first concatenating everything into one contiguous buffer. Python exposes it via `sendmsg`/`recvmsg`.
4. Ancillary data (control messages / cmsg) is out-of-band metadata carried through the kernel alongside the payload in a separate control channel. `sendmsg`/`recvmsg` can carry things plain `send`/`recv` cannot: passed file descriptors (SCM_RIGHTS), process credentials (SCM_CREDENTIALS), kernel receive timestamps (SCM_TIMESTAMP), and packet info (IP_PKTINFO).
5. SCM_RIGHTS sends an open fd from one process to another over a Unix socket; the kernel duplicates it into the receiver's fd table. Zero-downtime restart: the old process passes its listening socket fd to a new process, which starts accepting on the same socket while the old one drains existing connections and exits — no dropped connections, no listening gap.
6. Both processes end up with independent fds pointing to the SAME underlying kernel socket object; either can use it. Closing the sender's fd does NOT close the receiver's. The kernel object is freed only when ALL fds referencing it are closed.
7. A filesystem-path socket (`/tmp/app.sock`) is visible in the filesystem, limited to ~108 chars, and must be manually unlinked on cleanup. An abstract-namespace socket (Linux only, leading `\0`) is not visible in the filesystem and is auto-removed when all references close — no stale-file cleanup needed.

## Connection Pooling
1. Every new TCP connection costs a 1.5-RTT handshake before data flows — ~150us at 100us colo RTT, ~1.5ms cross-DC, ~75ms cross-region. Pooling keeps pre-established connections ready, so only the one-time warm-up pays the handshake and every subsequent request skips it.
2. IDLE (in the pool, available for checkout), IN_USE (checked out by the app), STALE (idle too long, needs re-validation), and FAILED (error detected, discard and replace with a fresh connection).
3. LIFO (last-in, first-out). The most recently used connection is warmest — its data is fresh in CPU cache and its TCP congestion window is fully open (no slow-start penalty). Idle connections sink to the bottom and naturally age out, keeping the hot working set small. A connection idle 30s may trigger TCP slow-start on its first send.
4. (1) TCP keepalive (kernel-level): no app code, works on any TCP socket, but coarse and blind to app-layer health. (2) Application heartbeat (e.g. FIX Heartbeat/TestRequest): detects app-level failures like a hung process, but needs protocol support and adds traffic. (3) Probe-on-checkout vs background probing: a trade-off in when you pay the validation cost.
5. Probe-on-checkout validates the connection on every `acquire()` — safe but adds latency to every request. Background probing checks periodically so `acquire()` stays fast, but can miss a failure between probe intervals. Best practice: background probing plus a lightweight on-checkout check (e.g. only probe if a `last_validated` timestamp is stale).
6. A half-open connection is when one side has closed or crashed without sending FIN/RST while the other still thinks it's alive. Causes: remote host crash (no FIN), network partition (packets black-holed), firewall/NAT dropping the mapping. Detect via TCP keepalive probes, an application heartbeat timeout, or noticing that writes succeed but reads time out.
7. Pre-warming during pre-market establishes all connections (and TLS sessions) before the first quote arrives, so no handshake latency contaminates the critical path. An idle connection's TCP congestion window shrinks, so its first send after idling can trigger slow-start — extra round trips of ramp-up latency that a recently-used (LIFO) connection avoids.
8. Too few: requests queue waiting for a free connection, adding latency. Too many: file-descriptor exhaustion, wasted memory, and you may hit exchange-imposed connection limits. Tune min_size (warm standby kept alive when idle) and max_size (hard cap) to the workload.

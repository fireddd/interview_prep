# Networking internals

## TCP three-way handshake and connection teardown

### Handshake

Client sends `SYN` with an initial sequence number (ISN) and options (MSS, window scale, SACK-permitted, timestamps). Server replies `SYN-ACK` with its own ISN and its options. Client sends `ACK`. Options are only negotiated in the SYN/SYN-ACK — window scaling that isn't offered in the SYN can never be enabled later.

Client-side state: `SYN_SENT` → `ESTABLISHED`. Server-side: `LISTEN` → `SYN_RECV` → `ESTABLISHED`.

Cost: one RTT before the first byte of application data (TFO aside). With TLS on top that's 2–3 RTTs before an HTTP request leaves the box — the reason connection reuse matters more than any kernel tuning.

### Teardown

TCP closes each direction independently (it's two simplex streams). Active closer sends `FIN`, gets `ACK`, is now in `FIN_WAIT_2`; peer's app eventually calls `close()`, sends its own `FIN`, active closer `ACK`s and enters `TIME_WAIT`.

States worth naming in order: `FIN_WAIT_1` → `FIN_WAIT_2` → `TIME_WAIT` on the active side; `CLOSE_WAIT` → `LAST_ACK` → `CLOSED` on the passive side. `CLOSING` is the simultaneous-close case. `RST` is not part of this — it's an abort that skips the whole dance and discards any queued data.

```bash
ss -tan state all | awk '{print $1}' | sort | uniq -c | sort -rn
```

## TIME_WAIT vs CLOSE_WAIT

The single most-asked pair. Get the asymmetry right: **they are on opposite sides of the connection, and only one of them is a bug.**

### TIME_WAIT — on the side that called close() FIRST

Lasts 2*MSL, hardcoded to 60s on Linux (`TCP_TIMEWAIT_LEN`, not a sysctl). Two reasons it exists:

1. Absorb delayed duplicate segments so they don't land in a new incarnation of the same 4-tuple.
2. Guarantee the final ACK can be retransmitted if the peer's `FIN` is resent — without it, the peer gets an `RST` and thinks the close failed.

Thousands of TIME_WAIT sockets are **normal** on a busy client or a proxy that closes upstream connections. A TIME_WAIT socket holds no application resources — it is a small kernel entry, not an fd. The only real risk is **ephemeral port exhaustion**: you have ~28k ports by default (`net.ipv4.ip_local_port_range`), and if you open 5k connections/sec to a single destination IP:port, at 60s of TIME_WAIT you need 300k tuples and you run out. Note the exhaustion is per (src IP, src port, dst IP, dst port) — many destinations means no problem.

Fixes, in order of preference: connection pooling / keep-alive (make fewer connections), widen the port range, add source IPs or destinations, then:

```bash
sysctl net.ipv4.ip_local_port_range          # default 32768 60999
sysctl -w net.ipv4.tcp_tw_reuse=1            # client-side only, safe
```

`tcp_tw_reuse` lets the *outbound connect path* reuse a TIME_WAIT socket when timestamps prove the new ISN is newer. It only helps outgoing connections and it's safe.

`tcp_tw_recycle` was the dangerous one and was **removed in kernel 4.12**. It dropped TIME_WAIT aggressively based on per-remote-IP timestamps, which broke catastrophically behind NAT: multiple clients behind one NAT IP present non-monotonic timestamps, so the server silently dropped SYNs from some of them. Symptom was "some users behind that office can't connect, others can." Never recommend it; knowing *why* it broke is the actual answer they want.

### CLOSE_WAIT — on the side that received the FIN, and it's YOUR bug

The peer sent `FIN`, the kernel ACKed it, and the socket sits in `CLOSE_WAIT` until **your application calls `close()`**. The kernel cannot move past it. So a growing pile of CLOSE_WAIT means one thing: a leaked file descriptor — an exception path that skips close, a connection pool that never reaps, a `defer` that never runs, a response body never drained/closed. It ends in `EMFILE` / "too many open files".

```bash
ss -tan state close-wait | wc -l
ss -tanp state close-wait | head            # -p gives pid/fd — go straight to the process
ls -l /proc/<pid>/fd | wc -l ; cat /proc/<pid>/limits | grep files
```

One-liner for the interview: *TIME_WAIT is the kernel doing its job on the closer; CLOSE_WAIT is my app failing to do its job on the closee.*

## The accept path and backlog

Top staff-level question because most people think `listen(fd, backlog)` is one queue. It's two.

- **SYN queue** (half-open, `SYN_RECV`): sized by `net.ipv4.tcp_max_syn_backlog`. Overflow → SYN dropped, or SYN cookies if enabled.
- **Accept queue** (fully established, waiting for `accept()`): sized by `min(backlog, net.core.somaxconn)`. Overflow → by default the ACK is dropped silently (`tcp_abort_on_overflow=0`), the client thinks it's connected, the server retransmits SYN-ACK, and the client stalls ~1s, 3s, 7s. This is the classic "intermittent 1-second latency spikes under load."

An accept-queue overflow is an **application** problem: the app isn't calling `accept()` fast enough (blocking in the accept loop, GC pause, thread pool starved). Raising `somaxconn` buys headroom, it doesn't fix the cause.

```bash
ss -ltn                 # Recv-Q = current accept queue depth, Send-Q = its max
nstat -az | grep -E 'ListenOverflows|ListenDrops|SyncookiesSent|TCPReqQFullDrop'
netstat -s | grep -E 'listen|SYNs to LISTEN'
sysctl net.core.somaxconn net.ipv4.tcp_max_syn_backlog
```

`somaxconn` default was 128 for years, 4096 on modern kernels — but the app must also pass a large `backlog` to `listen()`, and many frameworks hardcode 128 (Node's default is 511, Python's `socket.listen()` with no arg uses a small default). Both must be raised.

**SYN cookies** (`net.ipv4.tcp_syncookies=1`, default): when the SYN queue is full, encode connection state into the SYN-ACK sequence number instead of allocating memory. Survives SYN floods, but costs you the negotiated options (window scale/SACK are partially recovered via timestamps). "Possible SYN flooding on port X" in dmesg usually isn't an attack — it's legitimate load overflowing the queue.

## "Why is my connection slow but not failing?"

### Bandwidth-delay product

Max throughput of a single TCP stream = window / RTT. 64 KB window over a 100 ms RTT caps you at ~5 Mbit/s no matter how fat the pipe. To fill 1 Gbit at 100 ms you need a ~12 MB window, which requires **window scaling** (`tcp_window_scaling=1`, negotiated in the SYN only) and buffers large enough to back it.

### Read the connection, don't guess

```bash
ss -ti dst 10.0.0.5      # per-connection: cwnd, rtt/rttvar, retrans, bytes_acked, pacing, ca state
```

What to look at in `ss -ti`:
- `rtt:120/15` — actual measured RTT and variance. High variance = queueing/bufferbloat somewhere.
- `cwnd:10` stuck low with `retrans:5/2000` — you're loss-limited; congestion control keeps collapsing the window.
- `send 4.5Mbps` far below link rate with no retransmits and a small `rwnd` — you're **receiver-limited**; the peer isn't reading fast enough or its buffer is too small.
- `unacked` pinned at cwnd = sender is cwnd-limited; `notsent` large = app-limited.

### Congestion control

`cubic` is the default: loss-based, fills buffers, suffers on lossy long-haul paths. `bbr` models bottleneck bandwidth and RTT, doesn't need loss as a signal, and usually wins on WAN/lossy links and against bufferbloat.

```bash
sysctl net.ipv4.tcp_congestion_control
sysctl -w net.ipv4.tcp_congestion_control=bbr   # needs fq qdisc for pacing on older kernels
nstat -az | grep -Ei 'retrans|dsack|lost|reorder'
```

Retransmits and dup-ACKs → fast retransmit / fast recovery halves the window; a real RTO (no dup ACKs, timeout) collapses cwnd to 1 and is far more expensive. `TCPTimeouts` climbing while `TCPFastRetrans` stays flat means loss is bursty or tail loss — check the tail-loss probe counters.

**Bufferbloat**: an oversized buffer at the bottleneck absorbs the loss signal, so cubic keeps growing the window and RTT climbs into hundreds of ms while throughput looks fine. Latency-under-load is the tell; `fq_codel`/`cake` on the egress qdisc is the fix.

## Nagle and delayed ACK — the 40 ms stall

Nagle (`TCP_NODELAY` off, i.e. Nagle on): don't send a small segment while an earlier small segment is unacknowledged — coalesce instead.

Delayed ACK: don't ACK immediately, wait for response data to piggyback the ACK on. Get the constants the right way round, because this is the detail an interviewer checks: `TCP_DELACK_MAX` is `HZ/5` = **200 ms** (the ceiling) and `TCP_DELACK_MIN` is `HZ/25` = **40 ms** (the floor). The famous 40 ms stall is the *minimum* ATO, not the maximum.

Interact them and you get the classic pathology: the sender writes a small header, then a small body in a second `write()`. Nagle holds the second write waiting for an ACK; the receiver holds the ACK waiting for data. Deadlock breaks only when the 40 ms delayed-ACK timer fires. Symptom: a request path that is fast in isolation and shows a suspiciously constant ~40 ms floor in production.

Fixes:
```c
setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);   // the usual answer
setsockopt(fd, IPPROTO_TCP, TCP_QUICKACK, &one, sizeof one);  // one-shot, must be re-armed
setsockopt(fd, IPPROTO_TCP, TCP_CORK, &one, sizeof one);      // deliberate batching, then uncork
```
The better fix is to stop issuing two small writes — use `writev()`/a single buffer. Every serious RPC library sets `TCP_NODELAY`; if you're writing one and you don't, this is the bug you'll ship.

## MTU, MSS, and PMTU black holes

MSS is negotiated in the SYN and is normally MTU − 40 (1460 for a 1500 MTU). Path MTU Discovery sets DF on packets; a router with a smaller MTU is supposed to return **ICMP Type 3 Code 4 "fragmentation needed"** carrying the next-hop MTU.

Block that ICMP — as trigger-happy firewalls routinely do — and you get a **PMTU black hole** with a very distinctive signature: **the handshake succeeds (small packets), small requests work, and the connection hangs the instant someone sends a full-size payload.** SSH connects then freezes on a big `ls`. HTTPS completes TCP but stalls in the TLS certificate exchange. Curl hangs after headers.

```bash
ping -M do -s 1472 host          # 1472 + 28 = 1500; halve until it passes to find real PMTU
tracepath host                   # reports pmtu per hop without needing root
ip route get 10.0.0.5            # shows cached mtu/advmss
ip link show dev eth0 | grep mtu
```

Common causes: VPN/IPsec (~1400), GRE/VXLAN overlays (Kubernetes CNI, typically 1450), PPPoE (1492). Fixes: fix the ICMP filter (the real fix), set the interface/tunnel MTU correctly, or **MSS clamping**:

```bash
iptables -t mangle -A FORWARD -p tcp --tcp-flags SYN,RST SYN \
  -j TCPMSS --clamp-mss-to-pmtu
```

`net.ipv4.tcp_mtu_probing=1` makes the kernel probe downward when it suspects a black hole — good defensive setting on tunnel-heavy fleets.

## Keepalive vs application heartbeats

TCP keepalive defaults are useless for liveness:

```bash
sysctl net.ipv4.tcp_keepalive_time      # 7200 — TWO HOURS of idle before the first probe
sysctl net.ipv4.tcp_keepalive_intvl     # 75
sysctl net.ipv4.tcp_keepalive_probes    # 9  → ~11 more minutes to declare death
```

So a peer that vanishes (power loss, VM kill, NAT/LB dropping the flow) leaves you with a socket that looks perfectly `ESTABLISHED` for over two hours. Meanwhile a stateful firewall or cloud NLB typically drops idle flows at 350 s (AWS NLB) / 4 min / 5 min and — critically — often **without sending an RST**, so both ends still believe the connection is live. You discover it on the next write, as a timeout or an `ECONNRESET`.

Practical answer: set per-socket keepalive well below the shortest idle timeout on the path (`TCP_KEEPIDLE` 60s, `TCP_KEEPINTVL` 10s, `TCP_KEEPCNT` 3), and/or use `TCP_USER_TIMEOUT` which bounds how long unacknowledged data may sit before the connection is torn down — that's the one that actually gives you a deterministic failure detection time. Application-level heartbeats (gRPC keepalive, Redis PING, AMQP heartbeat) are still preferable because they prove the *application* is alive, not just the TCP stack, and they keep middleboxes from reaping the flow.

## epoll vs select/poll

- `select()`/`poll()` are **O(n)**: you hand the whole fd set to the kernel on every call and the kernel walks it. `select` is additionally capped at `FD_SETSIZE` (1024) and destroys its fd set each call.
- `epoll` splits registration (`epoll_ctl`) from waiting (`epoll_wait`). The interest set lives in the kernel; the ready list is maintained by callbacks fired from the socket wakeups, so `epoll_wait` returns in **O(ready)**, independent of the 100k idle connections. That's the C10K answer.

**Level-triggered (default)**: `epoll_wait` reports the fd as long as data remains. Forgiving; you may do one `read()` per event.
**Edge-triggered (`EPOLLET`)**: reports only on a state *transition*, so you must drain until `EAGAIN` on a non-blocking fd, or you deadlock holding unread data. Fewer syscalls, more ways to shoot yourself.

**Thundering herd**: N processes/threads epoll the same listening socket; one connection arrives and wakes all of them, N−1 do a wasted `accept()` returning `EAGAIN`. `EPOLLEXCLUSIVE` (kernel 4.5+) makes the kernel wake only one waiter. The other approach is `SO_REUSEPORT` — each worker gets its own listening socket and its own accept queue, and the kernel hashes the 4-tuple to a socket, which also removes the shared-queue lock contention. Caveat: with `SO_REUSEPORT`, a worker that dies takes its queued-but-unaccepted connections with it.

This is what nginx (epoll + `SO_REUSEPORT`/`accept_mutex`), Node/libuv, Netty, and Envoy are all built on. Related: `io_uring` is the current generation — submission/completion rings that batch and remove syscalls entirely, not just the readiness notification.

## Socket buffers and zero-copy

```bash
sysctl net.core.rmem_max net.core.wmem_max
sysctl net.ipv4.tcp_rmem net.ipv4.tcp_wmem     # min / default / max — autotuning range
```

Linux **autotunes** receive and send buffers between min and max based on the connection's needs. Setting `SO_RCVBUF`/`SO_SNDBUF` explicitly **disables autotuning for that socket** — a very common self-inflicted throughput bug on high-BDP links. Raise `tcp_rmem[2]`/`tcp_wmem[2]` instead and let the kernel do it. (Also: the value you set is doubled by the kernel for bookkeeping; `SO_RCVBUF` above `rmem_max` is silently clamped unless you use `SO_RCVBUFFORCE` with `CAP_NET_ADMIN`.)

Zero-copy: `read()`+`write()` costs 4 context switches and 2 CPU copies through userspace. `sendfile(out, in, ...)` moves file→socket entirely in the kernel; `splice()` does the same via a pipe for arbitrary fd pairs; `MSG_ZEROCOPY` avoids the copy on plain `send()` for large buffers. This is why nginx serving static files, Kafka's log delivery, and Netty's `FileRegion` scale the way they do — and why enabling TLS termination in-process gives that up (unless you have kTLS).

`SO_REUSEPORT` is also the standard way to scale accept across cores and to do zero-downtime restarts (new binary binds the same port, old one drains).

## conntrack

Netfilter's connection tracker is what makes stateful firewalling and NAT possible — every flow gets an entry in a hash table. When it fills:

```
nf_conntrack: table full, dropping packet
```

Packets are **dropped**, so the symptom is random connection failures and timeouts under load with no application error and no obvious CPU/memory pressure. Extremely common in NAT-heavy environments and in Kubernetes, where kube-proxy in iptables mode puts every pod-to-service flow through conntrack.

```bash
sysctl net.netfilter.nf_conntrack_count net.netfilter.nf_conntrack_max
conntrack -S                     # per-cpu insert_failed / drop / invalid
conntrack -L | wc -l
sysctl net.netfilter.nf_conntrack_tcp_timeout_established   # 432000 = 5 DAYS by default
```

Fixes: raise `nf_conntrack_max` (and `nf_conntrack_buckets` to keep the hash chains short — memory is roughly 300 bytes/entry), lower the absurd 5-day established timeout, or bypass tracking entirely for flows that don't need it (`iptables -t raw -j NOTRACK`, or IPVS/eBPF-based kube-proxy replacement like Cilium). Also watch `insert_failed`, which is the fingerprint of the well-known Kubernetes SNAT race causing ~1 in 10k connection timeouts.

## DNS as a latency source

DNS is the most common "the network is slow" that isn't the network.

- Default glibc resolver timeout is **5 s per nameserver, 2 attempts** (`options timeout:2 attempts:2` is a much better setting). One unhealthy nameserver in `resolv.conf` turns into multi-second p99 spikes.
- **`ndots:5` in Kubernetes**: `/etc/resolv.conf` in a pod has `ndots:5` plus 3 search domains. Any name with fewer than 5 dots — i.e. essentially every real hostname, including `api.example.com` — is tried against **every search domain first**. So one lookup of an external name becomes 4+ queries, and with A + AAAA in parallel that's 8 packets to CoreDNS. Fix: use a fully-qualified name with a trailing dot (`api.example.com.`), or set `ndots:1` via `dnsConfig` in the pod spec, or run NodeLocal DNSCache.
- **musl vs glibc (Alpine)**: musl queries all nameservers **in parallel** and takes the first response rather than trying them in order, has no `single-request` fallback, historically ignored `search`/`ndots` semantics that glibc honors, and until recently had no TCP fallback for truncated responses. Net effect: containers that resolve fine on Debian behave differently on Alpine. Standard advice for Java/Go/Python images with fussy DNS is to use a glibc-based base image.

```bash
dig +stats api.example.com                  # Query time, which server answered
dig +search +short api.example.com          # exercise the search path
grep -E 'nameserver|options|search' /etc/resolv.conf
resolvectl statistics                       # systemd-resolved cache hit rate
tcpdump -ni any port 53                     # count how many queries one connect() really makes
```

Also check whether the client caches at all — a JVM with `networkaddress.cache.ttl=-1` caches forever and won't follow a failover; a Go binary caches nothing and hammers the resolver.

## Debugging playbook: "the network is slow"

Work outward from the local socket. Each step should rule something in or out before you reach for tcpdump.

```bash
# 1. Socket census — is this a connection-count problem at all?
ss -s                                  # totals by state: huge TIME_WAIT? growing CLOSE_WAIT?
```
Rules in: fd leak (CLOSE_WAIT), port exhaustion (TIME_WAIT + failing connects), orphan sockets.

```bash
# 2. Who owns them, and is the app accepting?
ss -tanp state close-wait
ss -ltn                                # Recv-Q > 0 on a LISTEN socket = app not accept()ing
```
Rules in: application-level stall (thread pool, GC, blocking call in the accept loop).

```bash
# 3. Kernel-level drop counters — the single highest-yield command
nstat -az | grep -Ei 'listen|overflow|drop|retrans|timeout|prune|memory|synco'
netstat -s | grep -Ei 'listen|retransmit|pruned|collapse'
```
`ListenOverflows` → accept queue. `TCPBacklogDrop`/`PruneCalled`/`RcvPruned` → socket memory pressure. `TCPRetrans*`/`TCPTimeouts` → real path loss. Zero everywhere → not the TCP stack.

```bash
# 4. Per-connection detail on a slow flow
ss -tim dst <ip>                       # rtt, cwnd, retrans, rwnd, congestion algo, send rate
```
Distinguishes receiver-limited (small rwnd) vs loss-limited (retrans, small cwnd) vs app-limited (notsent).

```bash
# 5. NIC / driver / qdisc
ip -s link show dev eth0               # RX/TX errors, dropped, overrun
ethtool -S eth0 | grep -Ei 'drop|err|miss|discard|fifo'
tc -s qdisc show dev eth0              # qdisc backlog and drops
```
Rules in: hardware, ring buffer too small, offload bugs, egress shaping.

```bash
# 6. conntrack, if there's NAT/k8s/iptables in the path
conntrack -S ; sysctl net.netfilter.nf_conntrack_{count,max}
```

```bash
# 7. Is it the path or the endpoint?
mtr -rwzbc 100 <host>                  # per-hop loss AND latency over 100 probes
```
Read it correctly: loss at an intermediate hop that doesn't persist to the final hop is ICMP rate-limiting, not real loss. Only loss that continues to the destination counts.

```bash
# 8. Is it DNS?
dig +stats <name> ; tcpdump -ni any port 53 -c 50
```

```bash
# 9. Only now, look at packets
tcpdump -ni any -s0 -c 2000 'host 10.0.0.5 and port 443' -w /tmp/cap.pcap
tcpdump -nr /tmp/cap.pcap 'tcp[tcpflags] & (tcp-rst|tcp-fin) != 0'
```
Look for: who sent the first `FIN`/`RST` (whose fault is the close), gaps between the last request byte and the first response byte (server think-time, not network), SYN retransmits (dropped SYN), zero-window advertisements (receiver stalled), and the time delta pattern — a clean 1s/3s/7s or a flat 40 ms tells you the answer without any deeper analysis.

Cross-cut with `curl -w '%{time_namelookup} %{time_connect} %{time_appconnect} %{time_starttransfer} %{time_total}\n'` to bucket the latency into DNS / TCP / TLS / server-think / transfer in one shot — often step 0 in practice.

## Questions you'll actually get

**"You see 30,000 sockets in TIME_WAIT. Is that a problem?"**
Checking whether you panic-tune sysctls or recognize it's usually normal and ask about port range and destination diversity first.

**"CLOSE_WAIT is climbing on our service. What's happening?"**
Checking that you know it's an application fd leak, not a kernel or peer issue.

**"Why was `tcp_tw_recycle` removed?"**
Checking depth: per-IP timestamp tracking silently breaks clients behind NAT.

**"Walk me through what happens between `listen()` and `accept()`."**
Checking you know there are two queues, what sizes them, and what overflow looks like from the client's perspective.

**"Clients report random 1-second latency spikes under load. Nothing in the app logs."**
Checking you go to `ss -ltn` Recv-Q and `nstat ListenOverflows` — dropped ACK, SYN-ACK retransmit timer.

**"A connection to our API completes the handshake and then hangs forever on large POSTs. Small ones work."**
Checking PMTU black hole recognition — blocked ICMP frag-needed, MSS clamping.

**"Your app shows a consistent 40 ms floor on request latency. Explain."**
Checking Nagle + delayed ACK and that you'd reach for `TCP_NODELAY` / a single write.

**"Transfer between two datacenters caps at 5 Mbit/s on a 10 Gbit link with no packet loss. Why?"**
Checking bandwidth-delay product, window scaling, and buffer autotuning — and that you'd confirm with `ss -ti` before tuning.

**"Why is epoll faster than poll? When would edge-triggered bite you?"**
Checking O(1) vs O(n) and that ET requires draining to `EAGAIN` on non-blocking fds.

**"Random connection timeouts in our Kubernetes cluster, ~1 in 10,000, no pattern."**
Checking conntrack — table pressure or `insert_failed` from the SNAT race.

**"A pod resolves external hostnames slowly. `dig` from the node is instant."**
Checking `ndots:5` plus search domains multiplying queries, and musl vs glibc if it's Alpine.

**"How long after a peer's machine loses power do you notice the connection is dead?"**
Checking that TCP keepalive defaults to 2 hours and that real answers are `TCP_USER_TIMEOUT` or application heartbeats.

**"You're paged: 'the network is slow.' First five commands?"**
Checking method — a repeatable outward-in sequence beats a lucky `tcpdump`.

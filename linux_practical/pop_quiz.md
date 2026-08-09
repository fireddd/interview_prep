# Pop Quiz — Practical Linux & Networking

Sixty-nine questions across the twelve areas in this track. Answer out loud before opening the toggle.

## Shell, globbing, and signals

**Q1.** In a directory containing exactly two files, what does `mv *` do?

<details><summary>Answer</summary>

The shell expands `*` to the two filenames before `mv` ever runs, so `mv` receives `mv fileA fileB` — a two-argument rename. It renames `fileA` over `fileB`, destroying `fileB`'s contents. There is no prompt unless `mv -i` is set, and no "move to where?" error, because the command is syntactically perfectly valid.

</details>

**Q2.** Why does `echo *` still list your files after someone has deleted `/bin/ls`?

<details><summary>Answer</summary>

Glob expansion is done by the shell, not by the command — the shell calls `getdents64` on the directory itself and substitutes the matching names. And `echo` is a shell builtin, so no `execve` happens at all. The whole operation is one process reading a directory and writing to stdout. `printf '%s\n' *` is the better form since it handles one-per-line output and doesn't mangle names starting with `-`.

</details>

**Q3.** Why does `cmd 2>&1 > file` not send stderr to the file?

<details><summary>Answer</summary>

Redirections are applied left to right and `2>&1` is a `dup2` of the *current* target of fd 1, which at that moment is still the terminal. So stderr is pointed at the terminal, and only then is stdout moved to the file. The correct order is `cmd > file 2>&1`, or use bash's `cmd &> file`.

</details>

**Q4.** A process ignores `kill <pid>`. Name two distinct reasons.

<details><summary>Answer</summary>

(1) It installed a SIGTERM handler and the handler is broken, blocked, or deliberately slow — the signal was delivered and swallowed. (2) It's in uninterruptible sleep (`D` state) inside a syscall, typically blocked on disk or NFS I/O; signals are not delivered until it leaves that state, and `SIGKILL` won't help either. A third case: it's already a zombie (`Z`) — it's dead, and only the parent reaping it via `wait()` removes the entry.

</details>

**Q5.** Which signals cannot be caught, blocked, or ignored, and what is the consequence for cleanup?

<details><summary>Answer</summary>

`SIGKILL` (9) and `SIGSTOP` (19) are handled entirely by the kernel and never reach userspace. The process gets no chance to flush buffers, remove PID/lock files, close sockets cleanly, or checkpoint state — which is why `SIGTERM` first, then `SIGKILL` after a grace period, is the standard shutdown pattern (`systemd`'s `TimeoutStopSec`, Kubernetes' `terminationGracePeriodSeconds`).

</details>

**Q6.** What is the difference in kernel objects between `a > f` and `a | b`?

<details><summary>Answer</summary>

Redirection opens a file and `dup2`s the descriptor onto fd 1 — one process, one inode on disk, seekable, and the data is durable. A pipe creates an anonymous kernel ring buffer (64 KiB by default) with two ends, forks both processes concurrently, and connects the write end to `a`'s fd 1 and the read end to `b`'s fd 0. The pipe isn't seekable, holds no filesystem name, and provides flow control: `a` blocks on `write()` when the buffer fills and `b` blocks on `read()` when it empties.

</details>

## Inodes and the filesystem

**Q7.** What does an inode contain, and what does it conspicuously *not* contain?

<details><summary>Answer</summary>

It holds all the file's metadata — type, permission bits, uid/gid, link count, size, timestamps, and the pointers to the data blocks. It does *not* contain the filename. Names live in directory entries, which are just (name → inode number) mappings, which is exactly why one inode can have many names.

</details>

**Q8.** `df` reports the disk full, but `du -sh /` accounts for far less. Give two different causes.

<details><summary>Answer</summary>

(1) A deleted-but-still-open file: something called `unlink()` while a process held the fd, so the directory entry is gone (invisible to `du`) but the inode and its blocks are pinned until the last descriptor closes. Find it with `lsof +L1` or `ls -l /proc/<pid>/fd`; truncating via `> /proc/<pid>/fd/N` reclaims the space without restarting. (2) A separate failure entirely: inode exhaustion — plenty of bytes free, zero inodes free, from millions of tiny files. `df -i` is the check, and no amount of deleting large files fixes it.

</details>

**Q9.** Why can't a hard link cross a filesystem boundary, while a symlink can?

<details><summary>Answer</summary>

A hard link is a directory entry pointing at an inode *number*, and inode numbers are only meaningful within one filesystem — number 4711 on `/home` has nothing to do with 4711 on `/var`. A symlink stores a path string that is resolved fresh at lookup time by the VFS, so it can point anywhere, including at nothing.

</details>

**Q10.** Why is `ls -l` on a directory with 100,000 files so much slower than plain `ls`?

<details><summary>Answer</summary>

Plain `ls` only needs the directory's own contents (`getdents64`), where names and inode numbers already sit together. `-l` needs metadata, so it issues one `lstat` per entry — 100,000 extra syscalls scattered across the inode table. Worse, it resolves each uid/gid to a name, and if NSS is configured for LDAP or SSSD those lookups can go over the network. `ls -ln` (numeric ids) or `ls -U` (skip the sort) are the mitigations.

</details>

**Q11.** Why does `ls | cat` print one filename per line while bare `ls` prints columns?

<details><summary>Answer</summary>

`ls` calls `isatty(1)`. On a terminal it queries the width with the `TIOCGWINSZ` ioctl and columnizes, plus adds color if configured. Piped to `cat`, fd 1 is a pipe, `isatty` returns false, and `ls` falls back to one-per-line with no escape codes — which is what makes its output parseable, and also why `ls --color=always | grep` produces surprising garbage.

</details>

**Q12.** Where does the shell go looking for a program when you type `ls`, and what happens before the ELF's `main()` runs?

<details><summary>Answer</summary>

The shell checks aliases, functions, and builtins, then walks `$PATH` (using its hash table cache) to find `/bin/ls`, then `fork`s and `execve`s it. The kernel maps the ELF, sees a `PT_INTERP` header, and loads `/lib64/ld-linux-x86-64.so.2` first; the dynamic linker maps `libc.so.6` (and for GNU `ls`, `libselinux`, `libpcre2`, `libcap`), resolves relocations lazily via the PLT/GOT, and only then jumps to `_start` → `main`. `strace -f ls` and `ldd /bin/ls` show both halves.

</details>

## URL to pixels, and DNS

**Q13.** Name three caches that can answer a DNS query before any packet leaves your machine.

<details><summary>Answer</summary>

The browser's own in-process DNS cache, the OS stub resolver cache (`systemd-resolved` or `nscd`/`dnsmasq` on Linux), and `/etc/hosts` — which isn't a cache but is consulted first per `/etc/nsswitch.conf`'s `hosts:` line. Only after all three miss does a UDP query go to the configured recursive resolver.

</details>

**Q14.** Your stub resolver does a recursive query; your ISP resolver does iterative ones. Explain the distinction.

<details><summary>Answer</summary>

The stub sends one query with the RD (recursion desired) bit set and expects a final answer — it does no walking itself. The recursive resolver does the walking: it asks a root server, gets a referral to the TLD nameservers, asks those, gets a referral to the zone's authoritative servers, and asks those for the final record. Each of those steps is an *iterative* query (RD clear), answered with a referral rather than an answer. `dig +trace` reproduces exactly that walk from your machine.

</details>

**Q15.** Why can't a CNAME exist at a zone apex (`example.com` itself)?

<details><summary>Answer</summary>

RFC 1034 requires that if a name has a CNAME, it can have *no other records* — the CNAME is an alias for the entire name. But a zone apex must carry SOA and NS records to exist as a zone at all, so the two requirements are contradictory. Providers work around it with non-standard `ALIAS`/`ANAME`/`CNAME flattening`, which resolves the target server-side and returns A/AAAA records.

</details>

**Q16.** You lowered a record's TTL an hour ago and traffic still hits the old IP. Why?

<details><summary>Answer</summary>

The TTL change only takes effect after the *old* TTL expires everywhere — resolvers that cached the record before your edit hold it for the full original duration. That's why cutovers require lowering the TTL well in advance (typically 24-48 hours ahead, longer than the old TTL), then changing the record. Some resolvers also clamp or ignore very low TTLs, and browsers pin DNS for the life of a connection regardless.

</details>

**Q17.** After DNS resolves, what happens before the first byte of the HTTP request is sent?

<details><summary>Answer</summary>

ARP or NDP to find the next-hop MAC (if not cached), then the TCP three-way handshake to port 443, then the TLS handshake — one round trip for TLS 1.3, two for 1.2 — including certificate validation and ALPN negotiation of `h2` or `http/1.1`. Over QUIC/HTTP3 the transport and crypto handshakes are merged into one. Only then does the request go out, typically as HPACK/QPACK-compressed HTTP/2 headers rather than plaintext.

</details>

**Q18.** Why does the browser's rendering block on CSS but not (necessarily) on images?

<details><summary>Answer</summary>

The render tree requires both the DOM and the CSSOM, so a stylesheet in `<head>` is render-blocking — painting before it arrives would flash unstyled content. Images are fetched asynchronously and painted as they arrive; they only affect layout if they lack intrinsic dimensions (which is what causes layout shift). Synchronous `<script>` is worse than CSS: it blocks the parser entirely, since it might call `document.write`.

</details>

## TLS

**Q19.** Why is TLS 1.3 one round trip when 1.2 was two?

<details><summary>Answer</summary>

1.3 removes the negotiation round trip by cutting the options down to (EC)DHE-only key exchange with a small fixed set of groups, so the client can *guess* the group and send its key share speculatively in the ClientHello. The server replies with its own share plus the certificate and Finished, already encrypted. In 1.2 the client had to learn the chosen cipher suite from ServerHello before it knew what key exchange message to send, costing an extra trip.

</details>

**Q20.** What does certificate validation actually prove, and what does it not?

<details><summary>Answer</summary>

It proves the peer holds the private key matching a public key that a CA in your trust store has vouched for, bound to a name matching the one you asked for (checked against the SAN extension — CN has been ignored for years), within the validity window and not revoked. It proves nothing about the operator's honesty, the application's security, or whether the CA was tricked or coerced — which is what Certificate Transparency and pinning exist to constrain.

</details>

**Q21.** In TLS 1.3, why is 0-RTT early data risky?

<details><summary>Answer</summary>

Early data is encrypted with a key derived purely from the cached PSK, so it carries no fresh entropy: it is not forward-secret, and an attacker who captures it can *replay* it to the server, which cannot distinguish the copy from the original. It's safe only for idempotent requests — never a POST, never anything that mutates state or charges a card.

</details>

**Q22.** A site loads fine in Chrome but `curl` fails with an unknown-issuer error. What is the usual cause?

<details><summary>Answer</summary>

The server is misconfigured and not sending the intermediate certificate, so the chain to the trusted root is incomplete. Browsers paper over it: they cache intermediates from previous sites and will fetch a missing one from the URL in the certificate's Authority Information Access extension. `curl` and OpenSSL do neither — they validate exactly what was sent. `openssl s_client -connect host:443 -showcerts` reveals the truncated chain.

</details>

**Q23.** What is SNI, why is it needed, and what does it leak?

<details><summary>Answer</summary>

Server Name Indication is the hostname sent in the ClientHello extension so a server hosting many sites on one IP knows which certificate to present — without it, the server would have to choose before it knew who you were asking for. It's plaintext, so a network observer learns exactly which site you're visiting even though everything else is encrypted. Encrypted Client Hello (ECH) is the fix, and it depends on DNS to distribute the public key.

</details>

**Q24.** Session resumption saves a round trip — what does it cost?

<details><summary>Answer</summary>

Ticket-based resumption reuses a pre-shared key, so if the server's ticket-encryption key (STEK) leaks, past sessions that used it are decryptable — forward secrecy is weakened unless tickets are rotated frequently and the resumed handshake includes a fresh (EC)DHE exchange (`psk_dhe_ke`, which TLS 1.3 supports and you should require). Tickets are also a tracking vector, since a reused ticket links sessions to the same client.

</details>

## Debugging a slow server

**Q25.** What is the USE method, and why is it a *method* rather than a checklist?

<details><summary>Answer</summary>

For every resource — CPU, memory, disks, network interfaces, and the interconnects — check **U**tilization, **S**aturation, and **E**rrors. It's a method because it starts from a complete list of resources and asks the same three questions of each, so you can't leave a whole subsystem unexamined; a checklist of favorite commands can. Saturation is the part people skip and usually the part that hurts: a disk at 80% utilization with a deep queue is already the bottleneck.

</details>

**Q26.** Load average is 40 on an 8-core box but `top` shows CPU mostly idle. What's happening?

<details><summary>Answer</summary>

Linux's load average, unlike other Unixes, counts tasks in uninterruptible sleep (`D` state) as well as runnable ones. So a high load with idle CPU almost always means processes are blocked on I/O — a saturated disk, or a hung NFS mount. Confirm with `ps -eo state,pid,cmd | grep '^D'`, then `iostat -xz 1` for device queue depth and await.

</details>

**Q27.** In `free -m`, what's the difference between the `free` and `available` columns, and which do you act on?

<details><summary>Answer</summary>

`free` is memory the kernel is holding entirely unused — on a healthy long-running server it is *supposed* to be near zero, because unused RAM is wasted RAM. `available` estimates what a new process could obtain without swapping, counting reclaimable page cache and slab. `available` is the number that matters; alerting on `free` generates permanent false alarms.

</details>

**Q28.** Hundreds of sockets sitting in `CLOSE_WAIT`. Whose bug is it?

<details><summary>Answer</summary>

Yours. `CLOSE_WAIT` means the peer sent FIN and the kernel ACKed it, and the socket is now waiting for *your application* to call `close()`. It will sit there forever — it has no timeout — until you close the fd or the process dies, eventually exhausting the fd limit. Contrast with `TIME_WAIT`, which is normal, self-clearing in 2×MSL, and belongs to whichever side closed first.

</details>

**Q29.** Name the commands for memory and network state, and what each is actually good for.

<details><summary>Answer</summary>

Memory: `free -m` (available vs free), `vmstat 1` (the `si`/`so` columns for swap thrash, `r`/`b` for run and block queues), `/proc/meminfo` for detail, `ps aux --sort=-%mem`, `smem`/`pmap` to separate RSS from shared, and `dmesg -T | grep -i oom` for kills. Network: `ss -tanp` for socket states and owning process (`ss` reads netlink; `netstat` walks `/proc` and is far slower at scale), `ss -s` for a summary, `ip -s link` for interface errors and drops, `sar -n DEV 1` or `nstat` for throughput, and `tcpdump`/`mtr` when you need the wire.

</details>

**Q30.** You have 60 seconds on a slow box. What do you run, and what is each telling you?

<details><summary>Answer</summary>

Netflix's checklist: `uptime` (load trend), `dmesg -T | tail` (OOM kills, driver errors), `vmstat 1` (run queue, swap, user/sys/idle split), `mpstat -P ALL 1` (one hot core vs all cores), `pidstat 1` (which process, over time — not a single top snapshot), `iostat -xz 1` (per-device await and utilization), `free -m` (available memory), `sar -n DEV 1` and `sar -n TCP,ETCP 1` (throughput, retransmits), and `top` last. The point of the order is to narrow from "which resource" to "which process" before you start forming theories.

</details>

## Memory internals

**Q31.** You summed RSS across every process and got more than the machine has physical RAM. What did you do wrong?

<details><summary>Answer</summary>

RSS counts *shared* pages in full for every process that maps them, so forty nginx workers each reporting 200 MB are largely counting the same binary, libc, and copy-on-write parent pages forty times. The metric that sums correctly is **PSS** (proportional set size: private pages plus each shared page divided by the number of mappers). Use `smem -k -s pss` or `/proc/<pid>/smaps_rollup`; use USS if the question is "how much do I get back if I kill this".

</details>

**Q32.** Your service frees a gigabyte and RSS doesn't move. Is it a leak?

<details><summary>Answer</summary>

Usually not — it's fragmentation. glibc grows the heap with `brk` and can only trim from the *top*, so one surviving allocation at the high-water mark pins the entire region; the memory is free to your process and will be reused, but it is never returned to the OS. It's amplified by per-thread **arenas** (up to `8 × nproc`, so 512 on a 64-core box), each with its own untrimmable top-of-heap — which is why the "leak" appears in production and not on a 4-core staging box. The tells: RSS plateaus rather than climbing forever, and `pmap` shows many ~64 MB `[anon]` mappings. Mitigate with `MALLOC_ARENA_MAX=2`, `malloc_trim()`, or jemalloc/tcmalloc.

</details>

**Q33.** Why does `malloc` almost never return NULL on Linux, and how would you make it fail honestly?

<details><summary>Answer</summary>

**Overcommit.** With the default `vm.overcommit_memory=0` the kernel applies a loose heuristic and hands out address space it has no ability to back, discovering the lie only when you *touch* a page and the fault can't be satisfied. By then the only remedy is the OOM killer, so the failure arrives as an unhandleable `SIGKILL` rather than as an allocation error your code could have caught. `vm.overcommit_memory=2` with an `overcommit_ratio` enforces `CommitLimit` up front, making `malloc` fail deterministically — at the cost of refusing allocations that would have been fine.

</details>

**Q34.** How does the kernel choose an OOM victim, and why does it so often pick the wrong process?

<details><summary>Answer</summary>

`oom_badness()` scores each eligible task roughly as (RSS + swap + page-table pages) normalized to thousandths of total memory, plus `oom_score_adj` (−1000 to +1000, where −1000 is immunity). That is essentially "biggest resident process wins", so a 24 GB Postgres is a far larger target than the 200 MB sidecar whose leak actually caused the pressure — the leaker survives and the database dies. The fixes are `oom_score_adj` on what must survive and a per-cgroup `memory.max`/`memory.high` on what you don't trust; the `dmesg` kill table (invoking task, constraint, per-task RSS, victim) is the receipt you read afterwards.

</details>

**Q35.** In `vmstat`, what do `si`/`so` mean, and how do they differ from how much swap is *used*?

<details><summary>Answer</summary>

`si`/`so` are pages swapped **in** and **out** per second — swap *traffic*. Swap *used* (from `free`) is a stock: a box with 2 GB parked in swap and `si`/`so` at zero is perfectly healthy, because those are cold pages and you got 2 GB of RAM back for free. A box with only 100 MB swapped but `si`/`so` in the thousands is thrashing and effectively down. Alert on the rate, never on the amount used.

</details>

**Q36.** Why do Mongo, Redis, and Oracle all tell you to disable transparent huge pages?

<details><summary>Answer</summary>

With `enabled=always` and `defrag=always`, a fault that needs a 2 MB page can trigger **synchronous compaction** — the process blocks while the kernel shuffles physical memory, producing multi-hundred-millisecond stalls uncorrelated with anything in the application. `khugepaged` adds periodic background CPU and lock activity, and sparse access patterns bloat RSS because touching 8 KB pins the whole 2 MB. Redis's case is the sharpest: during a fork-based `BGSAVE`, one 8-byte write copies 2 MB instead of 4 KB. `madvise` is the sane middle ground — off by default, on for processes that ask.

</details>

## Networking internals

**Q37.** You see 30,000 sockets in `TIME_WAIT`. Which side are they on, and is it a problem?

<details><summary>Answer</summary>

`TIME_WAIT` is always on the side that called `close()` **first**, and it exists to absorb delayed duplicate segments and to be able to retransmit the final ACK — so a busy client or a proxy that closes upstream connections is *supposed* to have thousands. It lasts 2×MSL, hardcoded to 60 s on Linux (`TCP_TIMEWAIT_LEN`, not a sysctl), and holds no fd or application resource. The only real risk is ephemeral port exhaustion against a single destination 4-tuple; the fix order is connection pooling, then a wider `ip_local_port_range`, then `tcp_tw_reuse` — never `tcp_tw_recycle`, which was removed in 4.12 for silently dropping SYNs from clients behind NAT.

</details>

**Q38.** `CLOSE_WAIT` is climbing on your service. Whose bug is it and what happens next?

<details><summary>Answer</summary>

Yours. `CLOSE_WAIT` is on the side that *received* the FIN: the kernel already ACKed it and is waiting for **your application to call `close()`**, which it cannot do on your behalf. There is no timeout — the socket sits there until the fd is closed or the process dies — so the trajectory is fd exhaustion and `EMFILE`. It's always a leaked descriptor: an exception path that skips close, an unreaped pool, an undrained response body. `ss -tanp state close-wait` gives you the pid and fd directly.

</details>

**Q39.** `listen(fd, backlog)` — what are the two queues, and what does `ListenOverflows` tell you?

<details><summary>Answer</summary>

The **SYN queue** holds half-open connections in `SYN_RECV` and is sized by `tcp_max_syn_backlog`; overflow drops SYNs or falls back to SYN cookies. The **accept queue** holds fully established connections waiting for `accept()` and is sized by `min(backlog, net.core.somaxconn)`; overflow (with the default `tcp_abort_on_overflow=0`) silently drops the client's ACK, so the client believes it is connected while the server retransmits SYN-ACK — producing the classic 1 s / 3 s / 7 s latency spikes with nothing in the application log. `nstat -az | grep ListenOverflows` incrementing means the **application** isn't calling `accept()` fast enough (GC pause, blocked accept loop, starved thread pool); raising `somaxconn` buys headroom, not a fix, and the app must also pass a large `backlog`.

</details>

**Q40.** Your request path shows a suspiciously constant ~40 ms floor. Explain it.

<details><summary>Answer</summary>

Nagle interacting with delayed ACK. The sender does two small `write()`s — a header then a body; Nagle refuses to send the second small segment while the first is unacknowledged, and the receiver's delayed-ACK timer withholds the ACK hoping to piggyback it on response data. Neither side moves until the delayed-ACK timer fires, and 40 ms is `TCP_DELACK_MIN` (`HZ/25`), the **floor** of the ATO — not `TCP_DELACK_MAX`, which is `HZ/5` = 200 ms. Fix with `TCP_NODELAY`, but the better fix is to stop issuing two small writes (`writev()` or a single buffer).

</details>

**Q41.** A client completes the TLS handshake to your API, then hangs forever on large POSTs. Small ones work. What is it?

<details><summary>Answer</summary>

A **PMTU black hole**. Path MTU Discovery sets DF and relies on a router returning ICMP Type 3 Code 4 "fragmentation needed" with the next-hop MTU; a firewall blocking that ICMP means full-size segments vanish with no feedback. The signature is exactly this asymmetry — handshakes and small requests are small packets and succeed, and the connection dies the instant anyone sends a full MSS. Confirm with `ping -M do -s 1472 host` and `tracepath`; the usual culprits are VPN/IPsec, GRE/VXLAN CNI overlays (~1450), and PPPoE. Real fix is unblocking the ICMP or setting the tunnel MTU; MSS clamping (`--clamp-mss-to-pmtu`) and `tcp_mtu_probing=1` are the defensive workarounds.

</details>

**Q42.** A peer's machine loses power. How long before your `ESTABLISHED` socket notices?

<details><summary>Answer</summary>

With defaults, over two hours: `tcp_keepalive_time` is 7200 s before the *first* probe, then `tcp_keepalive_intvl` 75 s × `tcp_keepalive_probes` 9 to declare death. Meanwhile a stateful firewall or cloud NLB typically reaps the idle flow at 350 s / 4 min / 5 min and often **without an RST**, so both ends still believe the connection is live and you discover it on the next write as a timeout or `ECONNRESET`. The real answers are per-socket `TCP_KEEPIDLE`/`INTVL`/`CNT` set below the shortest idle timeout on the path, `TCP_USER_TIMEOUT` for a deterministic bound, and application-level heartbeats — which additionally prove the *application* is alive, not just its TCP stack.

</details>

## Tracing and profiling

**Q43.** Why shouldn't you attach `strace` to a hot production process?

<details><summary>Answer</summary>

`strace` uses `ptrace(2)`, which stops the tracee on **entry to and exit from every syscall** — two stops plus several context switches and a cross-address-space read per call. On a syscall-heavy workload that's a 10–100× slowdown, so attaching to a service doing 200k syscalls/sec times out health checks and causes the outage you were investigating. Two more traps: a process can have only one tracer, and an uncleanly dying strace can leave the tracee stopped. Reach for `perf trace` or eBPF instead; if you must use strace, filter it and bound it with `timeout`.

</details>

**Q44.** What does the x-axis of a flame graph represent?

<details><summary>Answer</summary>

**Not time.** It is an alphabetical merge of stack frames, so left-to-right ordering carries no meaning at all and "it starts here and moves right" is the classic disqualifying misread. Width is the fraction of samples in which that frame was present — i.e. time in that function *and its children* — and the y-axis is stack depth with the root at the bottom. What you look for is wide plateaus near the top: a leaf actually burning CPU, as opposed to a wide frame with one equally wide child, which is just a pass-through.

</details>

**Q45.** A service has a p99 of 800 ms, but its CPU flame graph is flat and nearly empty. Where is the time?

<details><summary>Answer</summary>

Off-CPU. A CPU flame graph only samples threads that are *running*, so time blocked on a mutex, a disk read, or a downstream RPC is invisible by construction — an empty profile is evidence of blocking, not of health. Build an off-CPU flame graph by tracing scheduler switch-outs and attributing the time until switch-in with the stack captured at block time (`offcputime -df -p PID 30`). On-CPU plus off-CPU is the complete accounting of wall-clock time; wakeup/chain graphs go one better by attributing the block to the thread that eventually woke you, which is how you find the lock *holder* rather than the waiter.

</details>

**Q46.** Why is eBPF safe to run in production when `strace` isn't?

<details><summary>Answer</summary>

Because eBPF **aggregates in kernel space** instead of copying every event to userspace: `biolatency` increments a bucket in a BPF map and only exports the histogram at the end, so there is no process stopping, no ptrace round trip, and per-event cost measured in nanoseconds — typically well under 1% overhead. The programs are also verified (bounded loops, no arbitrary memory access, can't panic the kernel) and JIT-compiled. The caveats worth naming are operational, not safety: kernel version (BTF/CO-RE wants 5.2+), `CAP_BPF`+`CAP_PERFMON` or root, and old enterprise kernels where you fall back to `perf` and `ftrace`.

</details>

**Q47.** What is coordinated omission, and why does it make your p99 a lie?

<details><summary>Answer</summary>

A closed-loop load generator sends a request, waits for the response, and only then sends the next — so when the server stalls for a second, the generator *stops issuing requests during the stall*. Every slow request that should have occurred was never issued and never measured, so the reported p99 looks excellent while production is on fire. The fix is a fixed schedule of intended start times, measuring latency from the **intended** start rather than from when you got around to sending (`wrk2`, HdrHistogram's corrected recording, Gatling's open workload model). The same trap appears in monitoring: averaging pre-aggregated percentiles across hosts, or a per-minute p99 that hides a five-second stall.

</details>

## Containers and cgroups

**Q48.** What is a container, in kernel terms?

<details><summary>Answer</summary>

There is no container object in the kernel — no `struct container`, no `create_container()` syscall. A container is an ordinary process that the kernel has been told to lie to: **namespaces** control what it can *see* (mnt, pid, net, uts, ipc, user, cgroup, time), **cgroups** control what it can *use*, a layered **overlayfs** root plus `pivot_root` gives it its own `/`, and capabilities/seccomp/LSM narrow what it may *do*. `runc` is just a program that calls `clone(2)` with the right `CLONE_NEW*` flags, writes some cgroup files, mounts an overlay, and `execve`s your binary — which is why containers start in milliseconds and why a kernel CVE is a shared blast radius.

</details>

**Q49.** A container averages 40% CPU but its p99 latency is terrible. Explain.

<details><summary>Answer</summary>

CFS bandwidth control is not a rate governor that smooths you to a percentage — `cpu.max` ("50000 100000" = 50 ms of CPU per 100 ms period) is a bucket that all runnable threads burn from *simultaneously*. A ten-thread app with a 0.5 CPU limit exhausts its 50 ms quota in 5 ms of wall clock, then every thread is dequeued and the cgroup **stalls for the remaining 95 ms**, so the average reads 45% while any request landing in the stalled window eats up to ~95 ms of pure waiting. Confirm with `cpu.stat`: `nr_throttled / nr_periods` above a few percent matters, and 20% routinely turns a 30 ms p99 into 130 ms.

</details>

**Q50.** A pod shows exit code 137 while the node reports 40 GB free. What happened?

<details><summary>Answer</summary>

137 = 128 + 9, i.e. the process was `SIGKILL`ed — here by the **cgroup** OOM killer, which fires when *this cgroup* exceeds its `memory.max` and reclaim fails, and picks a victim from inside the cgroup only. The host's free memory is irrelevant to that decision; the global OOM killer is a separate mechanism that fires under system-wide pressure and can score a process in an entirely innocent cgroup. Distinguish them from the node: a non-zero and climbing `oom_kill` counter in `memory.events` means you hit your own limit, while `oom_kill` at 0 with a killed container points at node pressure. `dmesg -T | grep -i "memory cgroup out of memory"` names the cgroup path and the victim's RSS.

</details>

**Q51.** Your app ignores `docker stop` and takes the full grace period to die every deploy. Why?

<details><summary>Answer</summary>

Inside a PID namespace your app is PID 1, and the kernel deliberately does **not** deliver signals whose default action is terminate to PID 1 unless it has installed an explicit handler — a protection for init that here means SIGTERM is simply dropped. Docker (or the kubelet) then waits out the grace period — 10 s by default, `terminationGracePeriodSeconds` 30 s in Kubernetes — and SIGKILLs, so every shutdown cuts connections mid-flight with no drain or flush. The second trap is shell-form `CMD python app.py`, which makes `/bin/sh` PID 1 and sh doesn't forward SIGTERM. Fixes: exec-form `CMD`/`ENTRYPOINT` (or `exec` in the wrapper script), an explicit SIGTERM handler that drains, and a real init like tini (`docker run --init`), which also reaps zombies.

</details>

**Q52.** With `cpu.max` set to one CPU, why does `nproc` inside the container still report 96?

<details><summary>Answer</summary>

Because `cpu.max` is a **bandwidth** limit, not an affinity mask, and coreutils `nproc` (like Go's `runtime.NumCPU()`) asks `sched_getaffinity(2)`, which CFS quota never touches — so it faithfully reports every CPU the task is allowed to run on. A **cpuset** limit *would* change what `nproc` reports, because that genuinely narrows the affinity mask. (Node's `os.cpus()` is the odd one out: it reads `/proc/cpuinfo`, which isn't namespaced.) The consequence is a Go binary spinning up 96 P's or a JVM sizing pools for 96 cores against 1 CPU of quota, thrashing and instantly exhausting the bucket — hence `GOMAXPROCS`/`automaxprocs` and `-XX:+UseContainerSupport` / `ActiveProcessorCount`.

</details>

**Q53.** Why is the first write to a large file inherited from an image layer so slow?

<details><summary>Answer</summary>

Overlayfs stacks read-only image layers (`lowerdir`) under one writable `upperdir`, and the first write to any file living in a lower layer triggers a **copy-up**: the *entire file* is copied into the upper layer before the write is applied. Appending one byte to a 5 GB file copies 5 GB first. The same mechanism means a `chmod`/`chown` across an inherited directory tree silently duplicates it and doubles image size — and it's why write-heavy workloads and databases must use a volume or bind mount, which bypasses the union filesystem entirely.

</details>

## Processes and scheduling

**Q54.** Why does Linux's load average count uninterruptible sleep, and what does load 40 with an idle CPU mean?

<details><summary>Answer</summary>

Unlike other Unixes, Linux has counted `D`-state tasks alongside runnable ones since a deliberate 1993 change, so the number reflects total system *demand* rather than CPU demand alone. High load with idle CPU therefore means processes are blocked in the kernel on I/O — a saturated or dying disk, a hung NFS server — and a single wedged mount can drive load into the hundreds on a bored box. Two further caveats: it's an exponentially damped moving average sampled every ~5 s, so compare 1/5/15 for direction rather than reading it as a mean, and it isn't normalized by core count. PSI (`/proc/pressure/{cpu,io,memory}`) disambiguates in one read what load average conflates.

</details>

**Q55.** A process is stuck and `kill -9` does nothing. What's happening, and is that always true?

<details><summary>Answer</summary>

It's in `D` state — uninterruptible sleep inside a kernel wait, typically a hung NFS mount, a dying disk with long retries, a stuck FUSE daemon, or a saturated device queue. The signal is *recorded as pending* but the task never returns to userspace to act on it, so `SIGKILL` appears to be ignored until the wait completes. **This is not universal:** many waits now use `TASK_KILLABLE`, which still shows as `D` but does accept `SIGKILL` — NFS converted most of its waits precisely because unkillable mounts were so painful, and a `wchan` ending in `_killable` (e.g. `nfs_wait_bit_killable`) is telling you exactly that. Diagnose with `/proc/<pid>/wchan` and `/proc/<pid>/stack`, and fix the underlying I/O rather than the process.

</details>

**Q56.** You have 5,000 zombie processes. How do you kill them?

<details><summary>Answer</summary>

You can't — they're already dead. A zombie is a child that has exited and whose memory, fds, and address space the kernel has already freed; all that remains is a process-table entry holding the exit status until the parent calls `wait()`/`waitpid()`. It consumes no CPU and essentially no memory, but it holds a PID slot, and `kernel.pid_max` is finite, so a flood ends in `fork()` returning `EAGAIN`. The bug is the parent: it needs a `SIGCHLD` handler looping `waitpid(-1, &st, WNOHANG)`, or `SIG_IGN`/`SA_NOCLDWAIT` for kernel auto-reaping. Killing the parent works too — the zombies reparent to PID 1, which reaps them.

</details>

**Q57.** Voluntary vs involuntary context switches — what does each tell you?

<details><summary>Answer</summary>

**Voluntary** means the task gave up the CPU itself: it blocked on I/O, a socket read, a sleep, **or a lock** — a contended futex parks the loser in the kernel, so lock contention shows up as *voluntary*, not involuntary. **Involuntary** (`nonvoluntary_ctxt_switches`) means the scheduler preempted it because its slice expired or something higher-priority woke, which points at CPU contention — more runnable work than cores. So high voluntary with low CPU says "waiting on something external"; high involuntary says "waiting for a CPU". Read them from `/proc/<pid>/status` or `pidstat -w 1`, and remember the indirect cost — evicted L1/L2/LLC and TLB working set — dwarfs the ~1–3 µs of direct switch work.

</details>

**Q58.** What replaced CFS in 6.6, and what happened to the scheduler tunables?

<details><summary>Answer</summary>

**EEVDF** — Earliest Eligible Virtual Deadline First — replaced CFS's core picking logic in 6.6. Each task accumulates *lag* (positive means it's owed CPU); a task is *eligible* when lag ≥ 0, and among eligible tasks the scheduler picks the earliest virtual deadline, where deadline = eligible time + requested slice. That gives short, frequent, latency-sensitive tasks better wakeup latency without CFS's accumulated wakeup-preemption heuristics. Get the tunables the right way round: 6.6 **removed** `sched_latency_ns`, `sched_min_granularity_ns`, and `sched_wakeup_granularity_ns`, replacing them with a single `base_slice_ns` (`/sys/kernel/debug/sched/`, default 3 ms); per-task slice hints via `sched_setattr()` landed later, in 6.12.

</details>

**Q59.** What is run-queue latency, and why is it a better signal than load average?

<details><summary>Answer</summary>

Run-queue latency is the time from a task becoming *runnable* to actually getting a CPU — the delay your p99 actually experiences. Utilization tells you cores are busy; load average conflates CPU demand with blocked I/O and is an unnormalized EWMA. Run-queue latency is neither: a box at 60% CPU with a 40 ms `runqlat` p99 is starved, usually by cgroup CPU throttling, an affinity/NUMA imbalance, or bursty arrivals. Measure with bcc `runqlat`/`runqslower`, or without eBPF from `/proc/<pid>/schedstat` (field 2 is cumulative run-queue wait in ns; delta it and divide by the timeslice count).

</details>

## Filesystem and storage

**Q60.** `write()` returned the full byte count. Is the data on disk?

<details><summary>Answer</summary>

No. The bytes were copied into the page cache and the page marked dirty; that's it. Any process reading the file sees the new data (the page cache is coherent), but a power loss at that instant loses it, and the device I/O happens later from a writeback context whose errors surface somewhere you aren't looking. Durability requires an explicit `fsync` (data + inode metadata + a device cache flush) or `fdatasync` (skips metadata not needed to read the data back — meaningfully cheaper on a preallocated WAL where the file size doesn't change). Note `O_DIRECT` is *not* durability: it bypasses the page cache, not the device write cache.

</details>

**Q61.** You write a temp file and `rename()` it over the real one. Is that crash-safe?

<details><summary>Answer</summary>

Not by itself. `rename()` is **atomic** with respect to concurrent readers — nobody sees a half-written file — but atomicity is not durability. The rename is a change to the *parent directory's* metadata, so you need `fsync(file)` → `rename()` → **`fsync(parent directory fd)`**; skip the last step and a crash can leave you with the old file or, in some configurations, a zero-length new one. The same applies to `creat`, `link`, `unlink`, `mkdir`, and `rmdir`, and a cross-directory rename needs both parents fsynced. ext4's `auto_da_alloc` heuristic papers over the common case because so much userspace got this wrong, but it's a mitigation, not a contract, and XFS/btrfs owe you nothing.

</details>

**Q62.** What does an ext4 journal actually protect you from?

<details><summary>Answer</summary>

**Metadata consistency, not your data.** Before mutating the inode table, bitmaps, or directory blocks in place, ext4 writes the intended change to a write-ahead log and flushes it, so a crash is repaired by replaying the journal in seconds instead of an hours-long `fsck` over every inode. After that replay the filesystem mounts clean and your last N seconds of un-fsynced writes are simply gone — the journal never promised otherwise. The data modes only change ordering: `data=ordered` (default) forces data blocks out before the metadata referencing them, preventing files that point at someone else's deleted data; `data=writeback` drops even that; `data=journal` logs data too and roughly halves write bandwidth. XFS is metadata-journal-only by design and has never had a data mode.

</details>

**Q63.** The disk is full. Walk the decision tree.

<details><summary>Answer</summary>

`df -h` — is it actually bytes? Then `df -i` — inode exhaustion gives you `ENOSPC` with 40% of the space free (a build cache or mail spool of millions of tiny files; ext4 fixes the inode count at mkfs time, XFS allocates dynamically). If `df` says full and `du` can't find the bytes, it's one of: **deleted-but-still-open** files, where the directory entry is gone but the inode is pinned by an open fd — `lsof +L1`, and reclaim with `> /proc/<pid>/fd/<n>` rather than more `rm`; files **hidden under a mountpoint**, written before the volume was mounted over them and invisible until you `mount --bind /` somewhere and look; ext4's 5% **root-reserved blocks**; or snapshots and thin provisioning that no path accounts for. Otherwise just walk it with `du -x --max-depth=1` (the `-x` keeps you on one filesystem).

</details>

**Q64.** `%util` reads 100% on your NVMe drive. Is it saturated?

<details><summary>Answer</summary>

Almost certainly not. `%util` measures only the fraction of time at least *one* request was in flight — a meaningful saturation signal for a spinning disk that serviced one request at a time, and meaningless for a device with 64 hardware queues, which can sit at 100% while running at 5% of capacity. Trust `r_await`/`w_await` (queue time included, and split reads from writes since cached writes complete in µs while reads queue behind them) and `aqu-sz`, where rising queue depth against flat throughput is real saturation by Little's law. And because `await` is an average that hides the tail, use `biolatency` histograms to spot the bimodal distribution that's actually breaking your SLO.

</details>

## Tool selection and triage

**Q65.** What three questions do you answer before typing any command?

<details><summary>Answer</summary>

**(1) Resource problem or logic problem?** Resource problems saturate something and scale with load, showing up in counters; logic problems — a bad deploy, a flipped config, a poisoned cache, a retry storm — don't correlate with load, and no amount of `iostat` will find them. The tell: if traffic dropped 50% and latency stayed bad, it's logic. **(2) Steady-state or an event?** You cannot `perf record` the past; a spike that ended at 14:32 routes to metrics, logs, `sar` history, traces, and monotonic cgroup counters, and running live tools on a now-healthy system teaches you nothing. **(3) One host or the whole fleet?** — the one people skip, and the one that changes everything.

</details>

**Q66.** All 200 hosts are slow. Why is logging into one of them the wrong move?

<details><summary>Answer</summary>

Because 200 machines do not spontaneously develop the same kernel-level pathology in the same minute. Uniform badness means something *common* changed: a deploy, a config push, a feature flag, an upstream dependency (database, cache, third-party API), a traffic shift, a schema migration, a certificate, a DNS change. Running `strace` on one box while the fleet is down is the classic wasted twenty minutes — you'll discover the process is waiting on the database, which the dashboard would have told you in five seconds. Check the *shape* of the badness across hosts first: uniform means go up a layer; one host, one AZ, or one instance type means go down.

</details>

**Q67.** Sampling or tracing — which question does each answer?

<details><summary>Answer</summary>

Sampling interrupts at a fixed frequency and records a stack, so its cost scales with the sample rate rather than the workload — safe at scale, but statistical, and it answers the *distribution* question: "which code paths consume the CPU." Tracing fires on every event, so it is exact but its cost scales with event rate, and it answers the *individual* question: "why was this one call slow." `perf record -F 99` will never explain a single 4-second request; for that you need a distributed trace span, a `funclatency` histogram with outlier capture, or `biosnoop` showing the exact 900 ms I/O. Decide which question you actually have before you pick the tool.

</details>

**Q68.** What is the observer effect in production debugging, and how does it mislead you?

<details><summary>Answer</summary>

A tool that perturbs the target changes the answer. `strace`'s ptrace stops, verbose or synchronously-flushed debug logging, debug builds, and very high-frequency `perf` sampling all add overhead that, under load, becomes the bottleneck — so you end up diagnosing your own instrumentation, or you mask the original problem entirely. The specific trap: if enabling debug logging appears to "fix" or "worsen" the symptom, that is evidence the bug is *timing-sensitive*, not a measurement you can trust. Prefer in-kernel aggregation (bpftrace, `biolatency`) over per-event dumps on anything hot, and read counters before you reach for a tracer.

</details>

**Q69.** When do you stop diagnosing and start mitigating?

<details><summary>Answer</summary>

Set a timer — roughly fifteen minutes. If tooling hasn't narrowed the problem and users are affected, mitigate: roll back the last deploy, shed load, fail over, scale out, restart the wedged instance. But **capture state first** — `/proc/<pid>/stack`, a thread dump, a core, the last few minutes of metrics — because the restart fixes the symptom and destroys the evidence, and you'll be paged again next week with nothing new. Diagnosis and mitigation are separate jobs, and mitigation wins during an incident; you diagnose from the artifacts afterwards with the pressure off.

</details>

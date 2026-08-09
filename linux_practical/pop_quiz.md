# Pop Quiz — Practical Linux & Networking

Thirty questions across the five areas in this track. Answer out loud before opening the toggle.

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

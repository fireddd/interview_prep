# Pop Quiz — Operating Systems, Phase 6: I/O & Filesystems

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech page_cache`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## File Descriptors & the VFS — `day_43_file_descriptors_vfs.py`
1. Trace `open("/path", O_RDONLY)` end to end. What does the kernel do, and roughly how long cached vs. needing a disk read?
2. What is the difference between a file descriptor and an open file description, and why does it matter after `dup()` or `fork()`?
3. Walk the three-table architecture. Which table holds the current offset?
4. After `fork()`, parent and child both write through an inherited fd — do the writes overwrite or interleave, and why?
5. How does the kernel allocate fd numbers, and what subtle bug does that cause?
6. Name the three fd limits, and which errno tells you which one you hit.
7. What is the dentry cache (and a negative dentry), and why does it matter for latency?
8. Why does "everything is a file" make a single `epoll` loop over sockets, pipes, and timerfds possible? How does VFS implement it?
9. What is `O_CLOEXEC` and why is it security-critical in a forking process supervisor?

## Block I/O Layer — `day_44_block_io.py`
1. Where does the block layer sit in the I/O path, and what does it transform?
2. What is a BIO, and what does it contain?
3. blk-mq: what are software vs. hardware queues, and what problem did multi-queue solve?
4. Name the main I/O schedulers and when each fits.
5. Why choose the `none` scheduler on NVMe for an HFT system?
6. What is I/O merging (front-merge / back-merge), and what is the trade-off?
7. What is queue plugging, and when would you want to avoid it?
8. Sequential vs. random I/O: what's the penalty ratio on HDD vs. NVMe, and why the difference?
9. How do you bypass the block layer, and what does `O_DIRECT` still go through?

## Page Cache — `day_45_page_cache.py`
1. What is the page cache, and what I/O passes through it by default?
2. Why is the second read of a file so much faster than the first? Give the bandwidth intuition.
3. Walk the buffered write path: when does `write()` return, and when does data actually reach disk?
4. What happens when `dirty_ratio` is reached, and why is it a latency problem?
5. Name the key writeback tunables and what each controls.
6. What is readahead — when does it help, and when does it hurt?
7. Name three scenarios where you'd want to bypass the page cache entirely.
8. How does the page cache interact with `mmap()`, and why does `msync()` exist?

## Direct I/O & Sync Semantics — `day_46_direct_io.py`
1. `O_DIRECT` vs. `O_SYNC` — what different problems do they solve, and can you combine them?
2. Why does `O_DIRECT` require aligned buffers? What are the three alignment rules?
3. `O_SYNC` vs. `O_DSYNC` — the difference?
4. `fsync()` vs. `fdatasync()` — which is cheaper and why?
5. Why is `fdatasync` roughly 50% cheaper for an append-to-preallocated-file workload?
6. What is the approximate cost of `fsync` on NVMe SSD vs. SATA SSD vs. HDD?
7. Why do HFT systems open log files with `O_DIRECT`?
8. How do you create a properly aligned buffer in user space?

## io_uring — `day_47_io_uring.py`
1. What core problem does io_uring solve compared to the "one syscall per I/O" model?
2. Describe the two-ring architecture. Why is there no data copy for submissions or completions?
3. What's in an SQE and a CQE, and how do you correlate a completion with its submission?
4. Reading 1000 chunks: how many syscalls for a plain read loop vs. epoll+read vs. batched io_uring vs. SQPOLL?
5. What is SQPOLL mode, and what is its trade-off?
6. What are fixed buffers and fixed files, and what overhead do they eliminate?
7. io_uring vs. epoll — why does io_uring need fewer syscalls per I/O?
8. io_uring vs. DPDK for networking — the trade-off?
9. What range of operations does io_uring support compared to old Linux AIO?

## Filesystem Internals — `day_48_filesystem_internals.py`
1. Describe the ext4 block group layout. What bookkeeping structures live in each group?
2. What does an inode contain — and what is notably NOT in it?
3. Extents vs. indirect blocks — why are extents better for large files?
4. Name the ext4 journaling modes and their safety/speed trade-offs.
5. What does `fsync()` guarantee (the three things it does)?
6. The fsync trap: why is `fsync` on a newly created file not enough for crash safety?
7. How can you run out of inodes before running out of disk space?
8. Why pre-allocate log files with `fallocate()` in an HFT system?

## Signals — `day_49_signals.py`
1. Walk the signal delivery mechanism from `kill()` to the handler running.
2. Which signals cannot be caught, blocked, or ignored?
3. `signal()` vs. `sigaction()` — why prefer `sigaction`?
4. What does "async-signal-safe" mean, and what breaks if you call `malloc()` or `printf()` in a handler?
5. Why are signals problematic in multi-threaded programs, and what's the best practice?
6. What is `signalfd`, and why is it useful for an event-loop-based system?
7. Why must a network program handle `SIGPIPE`, and how?
8. What is a signal mask, and how is it inherited across threads and `fork()`?

## IPC Mechanisms — `day_50_ipc.py`
1. Rank the main IPC mechanisms by latency and explain the ordering.
2. Why is shared memory the fastest, and what is its major downside?
3. Why use Unix domain sockets over TCP loopback for local IPC?
4. Pipe vs. FIFO (named pipe) — what's the difference?
5. How many kernel copies does a pipe do vs. a Unix domain socket vs. shared memory?
6. What is `eventfd` used for, and what does semaphore mode change?
7. What is `memfd_create`, and what does sealing buy you?
8. Design the IPC between a market-data handler and a strategy process. What do you pick and why?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## File Descriptors & the VFS
1. Syscall enters the VFS. The kernel resolves the path component by component
   via the dentry cache (dcache hit = instant; miss = call the filesystem's
   `.lookup()` to read directory blocks). It permission-checks against the
   inode's mode + caller uid/gid, allocates a new `struct file` (offset 0, flags,
   `f_op` pointing at the fs's file_operations), finds the lowest free fd number,
   points it at the struct file, and returns the fd. ~1-2 us when cached, ~50+ us
   if a disk read is needed.
2. The fd is a per-process integer index into that process's fd table (just a
   number like 3). The open file description (`struct file`) is a kernel object
   holding the offset, access flags, and inode pointer. Multiple fds can point at
   the SAME description (via `dup()` or `fork()`), sharing the offset — that's why
   inherited writes interleave rather than overwrite.
3. fd table (per-process, index → struct file) → system-wide open file table
   (struct file entries with offset + flags + inode pointer) → inode table
   (on-disk metadata + in-memory cache: size, perms, block pointers, link count).
   The OFFSET lives in the middle table (the open file description), not the fd
   table or the inode.
4. They interleave, not overwrite. After `fork()`, the child's fd points at the
   SAME open file description as the parent, so they share one offset counter.
   Each write advances that shared offset, so writes append sequentially rather
   than clobbering each other.
5. The kernel always allocates the LOWEST available fd number. So after
   `close(3)`, the next `open()` reuses fd 3. Subtle bug: if you close fd 0/1/2
   and then open a file, it silently takes over stdin/stdout/stderr — later code
   that writes to "stdout" writes to your file instead.
6. Per-process soft limit (`ulimit -n`, default often 1024, raisable up to hard),
   per-process hard limit (only root raises it), and the system-wide limit
   (`/proc/sys/fs/file-max`). `EMFILE` = per-process limit reached; `ENFILE` =
   system-wide limit reached.
7. The dcache maps pathname components to inodes in memory so `open()` doesn't
   read directory blocks from disk on every lookup. A negative dentry caches the
   fact that a file does NOT exist, so repeated failed lookups don't hit disk.
   Critical for config hot-reload and log rotation without latency spikes.
8. Every fd type implements its own `file_operations` vtable (including `.poll()`).
   Because sockets, pipes, timerfds, eventfds, and epoll fds all expose the same
   `read`/`write`/`poll` interface through VFS, one `epoll` call can monitor them
   all uniformly. The VFS dispatch layer is what provides that uniform vtable.
9. `O_CLOEXEC` (FD_CLOEXEC) marks an fd to be automatically closed on `exec()`.
   In a supervisor that forks then execs workers, without it the child inherits
   sensitive fds (exchange sockets, risk-management connections) and could
   read/write on them or send unauthorized orders. Set it at open/socket time to
   close the inheritance race.

## Block I/O Layer
1. Between the VFS/page-cache and the device drivers. It transforms file-level
   read/write operations into optimized sequences of block-level transfers
   (BIO creation, merging, sorting, scheduling) before they hit the driver.
2. A BIO is the kernel's fundamental unit of block I/O. It holds the starting
   sector number, a device reference, the direction (read/write), and a vector
   of memory pages (`bi_io_vec`) holding the actual data. Multiple BIOs can be
   merged into a single request.
3. Modern Linux uses blk-mq: per-CPU software queues (lock-free insertion) that
   dispatch into per-device hardware queues mapped to the device's submission
   queues (e.g., one per NVMe queue). Multi-queue solved the single-queue lock
   contention that throttled high-IOPS SSDs — the old single request queue had a
   global lock that serialized submissions.
4. `none` (FIFO, zero reordering — best for NVMe/SSD), `mq-deadline` (per-request
   read/write deadlines — bounded latency for mixed R/W), `BFQ` (per-process
   bandwidth budgets — fairness for desktops/containers), `kyber` (token-based,
   adaptive — fast SSDs).
5. NVMe has no mechanical seek, so reordering/sorting adds zero benefit and pure
   CPU overhead + latency variance. `none` is FIFO with no sorting — it gives the
   most deterministic latency. Switching mq-deadline → none on NVMe can cut p99
   I/O latency ~5-15%.
6. Merging combines adjacent-sector requests into one larger request (back-merge =
   new request right after an existing one; front-merge = right before). Instead
   of two 4KB reads it issues one 8KB read — fewer interrupts, DMA setups, and
   queue entries. Trade-off: a tiny wait (the plug window) for adjacent requests
   to arrive.
7. Plugging "corks" the request queue for a short window (a few microseconds) so
   requests accumulate and the scheduler gets better merge/sort opportunities.
   It adds latency to the first request in a batch, so for latency-critical paths
   you avoid it (REQ_NOWAIT, io_uring with IOPOLL); on NVMe+none it's minimal
   anyway since there's no sorting benefit.
8. On HDD, random I/O is ~100-200x slower than sequential because of mechanical
   seek time. On NVMe SSD it's only ~2-5x slower — there's no seek, so the penalty
   comes from lost readahead/merge locality, not head movement. This is why
   scheduling matters on HDD and barely on NVMe.
9. Use `O_DIRECT` to skip the page cache, io_uring for async submission (fewer
   syscalls), or SPDK for full userspace NVMe access (bypasses the kernel
   entirely). `O_DIRECT` still goes THROUGH the block layer — only SPDK/userspace
   drivers skip it fully.

## Page Cache
1. The kernel's cache of disk contents in RAM. Every buffered (default) read and
   write passes through it; it accelerates repeated reads and batches writes.
   Only `O_DIRECT` bypasses it.
2. The first read misses: the kernel issues I/O to the device, waits, allocates a
   page, copies data in, then copies to userspace. The second read hits the cache
   — a pure memory-to-memory copy. RAM bandwidth (~10-50 GB/s) vs. disk (SSD
   ~0.5-7 GB/s, HDD ~100-200 MB/s); on HDD the second read can be ~100x faster.
3. `write()` copies data into a page-cache page, marks it dirty, and returns
   immediately (the write "appears instant"). Background writeback threads flush
   dirty pages to disk asynchronously based on tunable thresholds and age.
4. The writing process is forced into SYNCHRONOUS writeback — it blocks in the
   kernel flushing dirty pages until the dirty count drops below the threshold.
   That's a major, unpredictable latency-spike source; in HFT it can stall the
   logging (and thus trading) thread for milliseconds.
5. `dirty_ratio` (% RAM dirty before sync writeback / process blocks, def ~20%),
   `dirty_background_ratio` (% before async writeback starts, def ~10%),
   `dirty_expire_centisecs` (max dirty-page age before flush, def 30s),
   `dirty_writeback_centisecs` (writeback thread wakeup interval, def 5s).
6. When the kernel detects sequential access (adjacent page faults) it issues
   async read-ahead for upcoming pages; the window grows up to `read_ahead_kb`.
   Helps throughput hugely for sequential workloads (log/market-data replay).
   Hurts random workloads — prefetched pages are never used, wasting bandwidth
   and polluting the cache.
7. (a) Deterministic latency — HFT logging/order entry use `O_DIRECT` to avoid
   writeback stalls and eviction storms. (b) One-shot data — read-once streaming
   ingest gains nothing from caching and would evict useful pages. (c) App-managed
   caching — databases run their own buffer pool and use `O_DIRECT` to avoid
   double-caching.
8. `mmap()` maps page-cache pages directly into the process address space; reads
   and writes fault pages in on demand, avoiding the read/write copy between
   kernel and user buffers. Modified mapped pages are marked dirty and flushed by
   the same writeback mechanism — `msync()` exists to force those dirty mapped
   pages to disk explicitly.

## Direct I/O & Sync Semantics
1. They solve different problems. `O_DIRECT` controls the DATA PATH — it bypasses
   the page cache so data DMAs directly between the user buffer and the device;
   it says nothing about durability (data could sit in the drive's volatile write
   cache). `O_SYNC` controls DURABILITY — every write blocks until data (and
   metadata) are on persistent storage; data still flows through the page cache.
   Combine them (`O_DIRECT | O_SYNC`) for cache bypass AND per-write durability.
2. Because the kernel programs the DMA engine to transfer straight to/from the
   user buffer, and DMA controllers require block-size alignment. Three rules:
   the buffer address, the file offset, and the transfer size must each be a
   multiple of the logical block size (512 or 4096). Violation → `EINVAL`.
3. `O_SYNC`: each write blocks until data AND all metadata (timestamps, inode,
   etc.) are persisted. `O_DSYNC`: each write blocks until data is persisted, and
   metadata only if it's needed to read the data back (e.g., a file-size change is
   flushed, but `mtime` is not). `O_DSYNC` is slightly cheaper.
4. `fdatasync` is cheaper. `fsync` flushes data + ALL metadata (mtime, atime,
   ctime, block mappings). `fdatasync` flushes data + metadata only if the file
   size changed, skipping the extra metadata write for in-place overwrites.
5. In that workload the file was pre-allocated with `fallocate`, so appends don't
   change the file size. Since size doesn't change, `fdatasync` skips the metadata
   write entirely — saving one disk I/O per sync (~50% of sync cost on HDD,
   measurable on SSD).
6. ~0.1-1 ms on NVMe SSD, ~1-5 ms on SATA SSD, ~5-15 ms on HDD. Even 0.1 ms is
   unacceptable on the hot path — log asynchronously or batch.
7. Two reasons: (a) HFT logging is write-once/read-never during trading, so
   buffered writes pollute the page cache and evict hot data (order books, state);
   `O_DIRECT` avoids that. (b) Deterministic write latency — no surprise writeback
   storms; the app controls when data moves. Combined with pre-allocated files +
   `fdatasync` it gives crash-safe logging with minimal overhead.
8. Get memory whose start address is a multiple of the block size: `posix_memalign`
   / `aligned_alloc` in C, or `mmap` with `MAP_ANONYMOUS` (returns page-aligned
   memory that satisfies any block size). In Python, `mmap.mmap(-1, size)` gives
   page-aligned anonymous memory, or call `posix_memalign` via `ctypes`.

## io_uring
1. It replaces "one syscall per I/O operation" with two shared-memory ring buffers.
   Userspace submits I/O by writing entries into a shared queue instead of making
   a syscall per op — batching many I/Os into one (or zero) syscalls, eliminating
   syscall overhead on the fast path.
2. A Submission Queue (SQ) and a Completion Queue (CQ), both `mmap`'d into shared
   memory between userspace and kernel. Userspace writes SQEs and advances the SQ
   tail; the kernel reads them from the SAME memory (no copy), executes the I/O,
   and writes CQEs into the CQ, which userspace reads directly (no copy). Both
   sides communicate via shared memory + atomic pointer updates.
3. An SQE (64 bytes) holds the opcode, fd, offset, buffer address, length, flags,
   and a `user_data` cookie. A CQE (16 bytes) holds the `user_data` (copied from
   the SQE), the result (`res` — bytes transferred or negative errno), and flags.
   You correlate by matching the `user_data` value the kernel echoes back.
4. Plain read loop = 1000 `read()` syscalls; epoll+read = ~2000 (1000
   `epoll_wait` + 1000 read); batched io_uring = ~10 `io_uring_enter()` (batches
   of ~100); SQPOLL = 0 syscalls on the fast path.
5. In SQPOLL mode the kernel runs a dedicated thread that continuously polls the
   SQ, so userspace never calls `io_uring_enter()` — it just writes SQEs. Trade-off:
   that polling thread burns an entire CPU core. In HFT, where latency beats CPU
   cost, you pin it to a dedicated core for zero-syscall submission.
6. Fixed (pre-registered) buffers are mapped once via `io_uring_register()` and
   referenced by index, eliminating the per-I/O DMA map/unmap cycle. Fixed files
   register fds once and reference them by index, eliminating per-I/O fd lookup
   and refcount overhead. Both remove microseconds per op at high IOPS.
7. epoll only tells you an fd is READY — you still need a separate `read()`/
   `write()` syscall afterward (≥2 syscalls per op). io_uring performs the actual
   I/O: you submit a read SQE and the kernel does the read and posts the result to
   the CQ, so one submission triggers the whole operation.
8. DPDK bypasses the kernel entirely with a poll-mode userspace driver — lowest
   latency (sub-microsecond) but needs dedicated NICs, core pinning, and gives up
   kernel networking (firewall, routing). io_uring still goes through the kernel
   stack but minimizes syscall overhead via shared rings and SQPOLL — a good
   middle ground when you want kernel integration with low overhead.
9. Almost everything: read, write, readv/writev, fsync/fdatasync, poll,
   accept, connect, send/recv, sendmsg/recvmsg, openat, close, statx, fallocate,
   fadvise, madvise, splice, cancel, timeouts, linked ops. Old Linux AIO
   supported only `O_DIRECT` read/write — no buffered I/O, no networking, no fsync.

## Filesystem Internals
1. ext4 is divided into fixed-size block groups. Each group holds a superblock copy
   (sparse — only in groups 0, 1, and powers of 3/5/7), group descriptors, a block
   bitmap (1 bit/data block), an inode bitmap (1 bit/inode slot), the inode table
   (fixed-size 256-byte inodes), and the data blocks. Keeping metadata near its
   data limits seek distance.
2. Mode/type, owner uid/gid, size, timestamps (atime/ctime/mtime/deletion), link
   count, block count, flags, and 60 bytes of block pointers / extent tree, plus
   extended attributes. It does NOT contain the filename — directories are special
   files mapping names → inode numbers.
3. An extent maps a contiguous range of logical blocks to a contiguous range of
   physical blocks in ~12 bytes (logical block, length, physical block), so one
   extent can cover thousands of blocks. Indirect blocks need a 4-byte pointer per
   block plus intermediate indirect blocks for large files. Extents drastically
   cut metadata overhead and improve sequential performance — ideal for market
   data logs.
4. `journal`: data + metadata both written to the journal first — safest, ~2x
   write amplification. `ordered` (default): only metadata journaled, but data is
   written to its final location BEFORE the metadata commit, so metadata always
   points to valid data after a crash. `writeback`: only metadata journaled with
   no data ordering — fastest, but after a crash newly allocated blocks may hold
   stale/garbage data.
5. (1) Flush all dirty data pages for the fd to the device, (2) persist all updated
   metadata (size, timestamps, block mappings), and (3) issue a cache-flush
   command (FLUSH CACHE / FUA) so data leaves the drive's volatile write cache and
   reaches non-volatile media. It returns only after all of this.
6. `fsync` on a new file guarantees the file's data + metadata, but NOT the parent
   directory entry (the name → inode mapping lives in the directory file, which has
   its own dirty pages). Without also `fsync`-ing the parent directory, a crash can
   leave the data on disk but the directory entry lost — the file becomes an orphan.
7. The inode count is fixed at `mkfs` time (roughly one inode per 16 KB by
   default). Creating millions of tiny files (maildir, per-symbol/per-timestamp
   logs without rotation) exhausts inodes while data blocks stay free. `df -i`
   shows inode usage.
8. `fallocate()` reserves contiguous extents BEFORE trading starts, so the hot path
   never triggers extent allocation (which can cause journal writes and block-group
   searches). It also keeps the file contiguous (less fragmentation) and lets
   `fdatasync` skip metadata writes since the size never changes.

## Signals
1. The kernel sets a PENDING bit in the target's `task_struct`. If the signal is
   blocked (in the signal mask) it stays pending. On the next return to userspace
   (syscall return, interrupt return, context switch) the kernel checks for
   pending, unblocked signals; if found it modifies the process stack to run the
   handler, and after the handler returns, normal execution resumes where it was
   interrupted.
2. `SIGKILL` (9) and `SIGSTOP` (19) — they cannot be caught, blocked, or ignored.
3. `signal()` is simple but unreliable across platforms (on some systems the
   handler resets to default after each delivery, creating a re-install race, and
   it gives no control over the mask during the handler). `sigaction()` is
   portable and reliable, controls which signals are blocked during the handler,
   and offers flags like `SA_RESTART` (restart interrupted slow syscalls) and
   `SA_SIGINFO` (extra info: sender PID, fault address).
4. Async-signal-safe = a function safe to call from a handler, because the handler
   can interrupt ANY instruction — including the middle of `malloc()` or `printf()`.
   Re-entering `malloc` corrupts heap metadata or deadlocks on its lock; re-entering
   `printf` corrupts the stdio buffer or deadlocks on the stream lock. Only
   functions in signal-safety(7) (`write`, `_exit`, `signal`, etc.) are safe — in
   practice a handler should just set a `volatile sig_atomic_t` flag and return.
5. A process-directed signal (e.g., `kill(pid, SIGTERM)`) is delivered to an
   ARBITRARY thread that hasn't blocked it — non-deterministic. Best practice:
   block the signals in all worker threads with `pthread_sigmask(SIG_BLOCK, ...)`
   and either dedicate one thread to `sigwait()`/`sigwaitinfo()`, or use
   `signalfd()` + epoll in the event-loop thread.
6. `signalfd()` (Linux) creates an fd that becomes readable when a target signal
   arrives, so signals are handled SYNCHRONOUSLY in a poll/epoll event loop
   alongside sockets/timers/orders. No async-signal-safety worries, and the signal
   info (sender PID, signal number) comes as a struct you read from the fd.
   (macOS: use kqueue `EVFILT_SIGNAL`.)
7. Writing to a socket/pipe whose peer has closed sends `SIGPIPE`, whose default
   action terminates the process — so a dropped trading connection would kill the
   program. Always ignore it: `signal(SIGPIPE, SIG_IGN)` (then `write` returns
   `EPIPE` you can handle).
8. Each thread has a signal mask: the set of signals currently blocked; blocked
   signals stay pending until unblocked (`pthread_sigmask` with SIG_BLOCK/
   SIG_UNBLOCK/SIG_SETMASK). A new thread inherits the mask of the thread that
   created it, and `fork()` inherits the mask too.

## IPC Mechanisms
1. Shared memory (~100 ns) < eventfd/Unix domain socket (~1-5 us) < pipe/FIFO
   (~2-5 us) < TCP loopback (~10-50 us). Ordering follows kernel involvement:
   shared memory needs zero syscalls for transfer after setup; a Unix socket does
   one kernel copy with no protocol processing; a pipe does two kernel copies
   (write buffer → read buffer); TCP loopback runs the full TCP/IP stack
   (checksums, sequence numbers, congestion control, ACKs) even though data never
   leaves the machine.
2. After the initial `mmap()`, no syscalls are needed for data transfer — process A
   writes a memory address, process B reads the same physical page. The only cost
   is cache coherency (~40-80 ns cache-line transfer across cores). Downside: you
   must implement your own synchronization (atomics, memory barriers, lock-free
   structures), there's no built-in flow control, and a crashed process can leave
   the region in a torn/inconsistent state.
3. Unix domain sockets skip the entire TCP/IP stack — no checksums, congestion
   control, sequence numbers, or routing — so the kernel does a single buffer copy,
   giving ~5-10x lower latency than TCP loopback. They also support passing file
   descriptors between processes (`SCM_RIGHTS`), which TCP cannot.
4. Both are unidirectional kernel buffers with the same latency. A pipe is
   anonymous — created by `pipe()` and shared only via `fork()` (no filesystem
   name). A FIFO is created by `mkfifo()`, has a filesystem path, and any process
   can open it by name; it persists until unlinked.
5. A pipe does two kernel copies (user→kernel on write, kernel→user on read); a
   Unix domain socket does one kernel copy; shared memory does zero (direct memory
   access after mmap).
6. `eventfd` is a lightweight Linux signaling primitive — an 8-byte counter that
   `write()` increments and `read()` drains, and it's pollable with epoll, so it
   fits event loops. It's cheaper than a pipe for a pure "new data ready" poke (no
   payload). Semaphore mode (`EFD_SEMAPHORE`) makes each `read()` decrement by 1
   instead of draining the whole counter.
7. `memfd_create()` creates an anonymous file backed by RAM (no filesystem path),
   returning an fd you can `mmap` or share via `fork()` or Unix-socket fd-passing.
   Sealing (`F_SEAL_WRITE`, `F_SEAL_SHRINK`, etc.) locks the memory against
   modification/truncation — useful for securely sharing immutable data between
   processes without a tmpfs file.
8. A shared-memory ring buffer, single-producer/single-consumer (SPSC): the handler
   writes to the ring head, the strategy reads from the tail, cache-line aligned
   (64 B) to avoid false sharing. For notification either busy-poll on the sequence
   number (lowest latency, burns CPU) or use `eventfd` (slightly higher latency,
   CPU-friendly). Sub-microsecond, no kernel involvement after setup.

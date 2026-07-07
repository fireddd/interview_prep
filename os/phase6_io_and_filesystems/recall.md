# Recall — Phase 6: I/O & Filesystems

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase6_io_and_filesystems`.

## Day 43 — File Descriptors & the Virtual File System (VFS)
- Q: Describe the three-table architecture behind a file descriptor.
  A: A per-process fd table (fd is just an integer index) → the system-wide open
     file table (each entry is a struct file = an "open file description" holding
     the current offset + access flags) → the inode table (metadata: size, perms,
     block pointers, link count — but NOT the filename). Multiple fds can point at
     one open file description.
- Q: After fork() or dup(), why do the two fds share a file offset, but opening the
     same file twice does not?
  A: dup()/fork() create new fd-table entries pointing to the SAME open file
     description, so they share the offset — concurrent writes interleave/append
     sequentially instead of overwriting. Opening the same file twice creates two
     INDEPENDENT descriptions with separate offsets.
- Q: How does the VFS make "everything is a file" work, and why does that let one
     epoll call watch sockets, pipes, and timerfds together?
  A: Each fd type supplies its own file_operations vtable (ext4, pipefifo, socket,
     null, eventfd, timerfd, eventpoll…). Because they all implement .poll(), a
     single epoll/select call can monitor any mix of them. VFS objects: superblock
     (mounted fs), inode (a file, no name), dentry (name→inode, cached in dcache
     incl. negative dentries for "doesn't exist"), file (an open description).
- Q: Why are fd limits production-critical, and what's the difference between
     EMFILE and ENFILE?
  A: Each TCP connection, pipe, timerfd, eventfd, and epoll instance consumes an
     fd; a market-data gateway may need 10,000+ (set 1M in prod). The default soft
     limit is often 1024. EMFILE = this process hit its per-process limit; ENFILE =
     the system-wide /proc/sys/fs/file-max limit was hit. Use O_CLOEXEC so forked
     children don't leak inherited exchange/risk sockets across exec().

## Day 44 — Block I/O Layer
- Q: What is a BIO and how does blk-mq route it from CPU to device?
  A: A BIO is the kernel's fundamental unit of block I/O: sector number, device
     ref, direction (read/write), and a vector of memory pages holding the data.
     blk-mq (multi-queue) has per-CPU software queues (lock-free insertion) feeding
     per-device hardware queues mapped to device submission queues (e.g. NVMe
     queues). Multiple BIOs merge into one request; nr_requests = queue depth.
- Q: Contrast the none, mq-deadline, BFQ, and kyber I/O schedulers — and which you
     pick for an NVMe HFT box.
  A: none/noop = FIFO, zero reordering, lowest tail latency → pick this for
     NVMe/SSD. mq-deadline = deadline-ordered (e.g. ~500 ms reads / 5 s writes),
     dispatches in sector order but promotes expired requests → bounded latency for
     SATA SSD. BFQ = per-process fairness (desktop/containers). kyber = token-based
     adaptive throttle for fast SSDs.
- Q: What do request merging and plugging do, and what's the latency cost?
  A: Merging combines adjacent-sector requests (front/back merge) into one larger
     I/O → fewer interrupts, DMA setups, and NVMe commands (and avoids HDD seeks).
     Plugging briefly "corks" the queue (a few µs) to accumulate requests for better
     merge/sort opportunities. Both add a small delay to the first request in a
     batch; avoid with REQ_NOWAIT or io_uring IOPOLL when latency > throughput.
- Q: Why is random I/O far worse on HDD than NVMe, and where does the block layer
     sit in the latency stack?
  A: HDD random is 100-200x slower than sequential due to mechanical seeks; NVMe is
     only 2-5x (no moving parts). Per-I/O stack: VFS ~0.5 µs, block layer +
     scheduler 1-5 µs, driver 0.5-2 µs, device 10-100 µs (NVMe) or 2-10 ms (HDD).
     Bypass the ~1-5 µs block-layer overhead with io_uring or SPDK (full userspace
     NVMe).

## Day 45 — Page Cache
- Q: Trace the buffered read and write paths through the page cache.
  A: Read: check cache → hit is a memory-to-memory copy (~10-50 GB/s RAM); miss
     allocates a page, reads from disk, populates the cache, copies to user — so the
     second read is up to 100x faster on HDD. Write: copy into the cache, mark the
     page DIRTY, return immediately (write looks instant); background writeback
     threads (flush kworkers) flush dirty pages asynchronously.
- Q: What are dirty_background_ratio and dirty_ratio, and which one causes latency
     spikes?
  A: dirty_background_ratio (default 10%) is where async writeback STARTS. dirty_ratio
     (default 20%) is the hard wall: once dirty pages exceed it, the writing process
     is forced into SYNCHRONOUS writeback and BLOCKS until pages flush — a major
     latency-spike source. HFT sets both low so writeback stays small and gradual.
- Q: What is readahead and when does it hurt?
  A: The kernel detects sequential access (consecutive adjacent page faults) and
     prefetches upcoming pages, growing the window up to read_ahead_kb (default
     128 KB). It boosts sequential throughput (log/market-data replay) but wastes
     I/O and pollutes the cache on random workloads — you fetch pages you never use.
- Q: Why does HFT reach for O_DIRECT, and what is page-cache pollution?
  A: O_DIRECT bypasses the page cache for deterministic write latency (avoiding
     unpredictable writeback stalls), lower throughput but minimal variance — used
     for order-entry logging. Pollution: a large one-shot scan fills the cache and
     evicts the trading process's hot pages; mitigate with fadvise(POSIX_FADV_DONTNEED)
     or O_DIRECT. (Also: always drop_caches between benchmark runs or you measure
     cache hits, not I/O.)

## Day 46 — Direct I/O & Sync Semantics
- Q: What does O_DIRECT do, what does it NOT guarantee, and what becomes the app's
     responsibility?
  A: It bypasses the page cache and DMAs data directly between the user buffer and
     the device. It says NOTHING about durability — data may still sit in the
     drive's volatile write cache, so you still need fsync/fdatasync. And because
     the kernel programs the DMA engine straight to your buffer, YOU must satisfy
     alignment.
- Q: State the three O_DIRECT alignment constraints and why they exist.
  A: Buffer address, file offset, and transfer size must each be a multiple of the
     logical block size (512 or 4096 B); violating any → EINVAL on Linux. Reason:
     with the page cache out of the loop, DMA controllers require aligned addresses
     and lengths to transfer directly to/from the user buffer.
- Q: fsync vs fdatasync, and O_SYNC vs O_DSYNC — the cost differences.
  A: fsync flushes data + ALL metadata; fdatasync flushes data + metadata only if
     the file size changed — so appends to a PRE-ALLOCATED file (size unchanged)
     skip the metadata write (~50% cheaper on HDD). O_SYNC/O_DSYNC make every write
     durable (essentially an fsync per write): O_SYNC waits for data + all metadata,
     O_DSYNC for data + only metadata needed to read it back. Never on the hot path.
- Q: What is the deterministic-latency HFT logging pattern that combines these?
  A: Pre-allocate the log file with fallocate() at startup (reserve contiguous
     extents), open O_DIRECT, write aligned block-sized chunks, and fdatasync at
     CONTROLLED intervals (not every write) → crash-safe, no cache pollution, no
     surprise writeback stalls. O_DIRECT | O_SYNC gives max safety (bypass +
     per-write durability) at min performance.

## Day 47 — io_uring: The Future of Async I/O
- Q: What are the two rings and why do they eliminate data copies?
  A: A Submission Queue (SQ) where userspace writes SQEs and advances the tail, and
     a Completion Queue (CQ) where the kernel writes CQEs and advances the tail —
     both in memory mmap'd and shared between userspace and kernel, so submission
     and completion involve NO data copy across the boundary.
- Q: How are a submission and its completion correlated, and what's in each entry?
  A: An SQE (64 B) holds opcode, fd, offset, buffer address, length, flags, and a
     64-bit user_data cookie. The CQE (16 B) echoes that user_data back plus res
     (bytes transferred or -errno). You match them by user_data — like matching
     client order IDs to execution reports. Ring index = raw_counter & (size-1),
     with ever-incrementing head/tail counters that wrap via overflow to resolve
     full-vs-empty.
- Q: What does SQPOLL mode achieve and what does it cost?
  A: A dedicated kernel thread continuously polls the SQ, so userspace just writes
     SQEs and needs ZERO syscalls on the fast path (vs batched submit = one
     io_uring_enter per N ops). Cost: it burns one CPU core and needs CAP_SYS_NICE/
     root — pin it with isolcpus. Fixed buffers (pre-registered) and fixed files
     also cut per-I/O DMA mapping (~1-5 µs) and fd lookup.
- Q: Why does io_uring beat read()/write() and epoll for I/O count?
  A: read()/write() = one synchronous syscall each. epoll only signals READINESS,
     so you still issue a read/write → ≥2 syscalls per I/O. io_uring does the actual
     I/O for any operation and batches: 1000 reads = 1000 syscalls traditionally,
     2000 with epoll+read, ~10 with io_uring batching, 0 with SQPOLL (each syscall
     ~100-300 ns). Hierarchy: DPDK > io_uring SQPOLL > io_uring batched > epoll >
     blocking I/O.

## Day 48 — File System Internals
- Q: Describe the ext4 block-group layout and what an inode does (and doesn't)
     store.
  A: The disk is split into block groups, each with a superblock copy (sparse:
     groups 0,1 and powers of 3/5/7), group descriptors, a block bitmap (1 bit/data
     block), an inode bitmap, an inode table (fixed 256-byte inodes), and data
     blocks. The inode stores mode, UID/GID, size, timestamps, link count, and 60
     bytes of block pointers/extent tree — but NOT the filename. Directories are
     special files mapping names → inode numbers (which is what enables hard links).
- Q: Why do ext4 extents beat ext2/3 indirect block pointers for large files?
  A: An extent = {logical_block, length, physical_block} = 12 bytes and maps a
     contiguous range of thousands of blocks in ONE entry (up to 4 fit inline in the
     inode, overflow to a B-tree). Indirect blocks needed one 4-byte pointer PER
     block plus indirect/double-indirect blocks — far more metadata lookups. Extents
     give better sequential performance; pre-allocate with fallocate() for
     contiguous extents.
- Q: Compare the ext4 journaling modes journal / ordered / writeback.
  A: journal = data + metadata journaled (safest, ~2x write amplification, rare).
     ordered (default) = metadata journaled, but data is written to its final
     location BEFORE the metadata commit, so after a crash metadata always points to
     valid data. writeback = metadata only, no data ordering (fastest, but newly
     allocated blocks may hold stale/garbage data after a crash — use only with your
     own checksummed WAL).
- Q: What are the two subtle fsync traps?
  A: (1) fsync on a NEW file does NOT persist its directory entry — you must also
     fsync the PARENT directory fd, or a crash leaves the data on disk but the file
     "vanishes." (2) fsync must issue a cache-flush (FLUSH CACHE/FUA) to push data
     out of the drive's volatile cache; some cheap SSDs ignore it (violating fsync),
     and macOS needs fcntl(F_FULLFSYNC) for a true flush. Also: inode count is fixed
     at mkfs, so millions of tiny files can exhaust inodes (df -i) while blocks are
     free.

## Day 49 — Signals
- Q: Trace how a signal is delivered from the kernel to a handler.
  A: The kernel sets a pending bit in the target's task_struct. If the signal is
     blocked (in the mask) it stays pending. On RETURN TO USERSPACE (syscall/interrupt
     return, context switch) the kernel checks pending unblocked signals and rewrites
     the stack to run the handler (on the process stack or an alternate signal
     stack); after the handler returns, normal execution resumes.
- Q: What is async-signal-safety and what's the safe handler pattern?
  A: A handler can interrupt ANY function mid-execution, so calling non-reentrant
     functions can deadlock or corrupt state — malloc/printf/pthread_mutex_lock are
     UNSAFE (re-entering a locked malloc/mutex → deadlock/heap corruption); write/
     _exit/read/close/kill are SAFE. Best practice: the handler just sets a
     `volatile sig_atomic_t` flag and returns; the main loop checks it.
- Q: Why prefer sigaction() over signal(), and how should multi-threaded programs
     handle signals?
  A: signal() is unreliable — on System V the handler resets to SIG_DFL after each
     delivery (a re-install race) and gives no mask/info control. sigaction() keeps
     the handler installed and offers SA_RESTART (auto-restart interrupted slow
     syscalls), SA_SIGINFO (sender PID/uid/fault addr), and sa_mask. Multi-threaded:
     a process-directed signal hits an arbitrary thread, so block signals in ALL
     worker threads and handle them in ONE dedicated thread via sigwait() or
     signalfd() + epoll.
- Q: Why must network programs ignore SIGPIPE, and why don't standard signals queue?
  A: Writing to a closed socket/broken pipe raises SIGPIPE, whose default action
     KILLS the process — so ignore it (SIG_IGN) and the write returns EPIPE you can
     handle instead. Standard signals don't queue: five SIGUSR1s while blocked
     collapse to ONE delivery on unblock (only a pending BIT, not a count); real-time
     signals (SIGRTMIN..MAX, Linux only) do queue. signalfd turns signals into fd
     events for epoll, sidestepping async-signal-safety entirely.

## Day 50 — IPC Mechanisms
- Q: Give the IPC latency hierarchy and the mechanism reason behind the ordering.
  A: Shared memory ~100 ns < Unix domain socket ~1-5 µs < pipe ~2-5 µs < TCP
     loopback ~10-50 µs. Why: shared memory needs zero syscalls after mmap (only
     ~40-80 ns cache coherency); a Unix socket = one kernel copy, no protocol stack;
     a pipe = TWO kernel copies (user→kernel, kernel→user); TCP loopback runs the
     full TCP/IP stack (checksums, sequence numbers, congestion control, ACKs) even
     though data never leaves the box.
- Q: Shared memory is fastest — so what's the catch, and what's the HFT pattern?
  A: After mmap there's no kernel involvement, so YOU own correctness: synchronize
     with atomics/futexes/semaphores, respect memory ordering (x86 TSO forgiving,
     ARM not), and there's no built-in flow control (a producer can overwrite unread
     data), plus a crash can leave torn writes. The pattern: a single-producer
     single-consumer (SPSC) ring buffer, cache-line (64 B) aligned to avoid false
     sharing, notified by busy-poll (lowest latency, burns CPU) or eventfd
     (CPU-friendly, +~1 µs).
- Q: Compare pipes, FIFOs, and Unix domain sockets — capabilities and gotchas.
  A: Pipe: unidirectional, anonymous (needs fork to share), ~64 KB buffer (16 KB on
     macOS), two kernel copies; writes ≤ PIPE_BUF are atomic (4096 B Linux / 512 B
     macOS). FIFO (mkfifo): a filesystem path so unrelated processes connect, still
     unidirectional, open-for-write blocks until a reader appears. Unix domain
     socket: bidirectional, stream or datagram (with message boundaries), one kernel
     copy, ~5-10x faster than TCP loopback, and uniquely can PASS file descriptors.
- Q: What does SCM_RIGHTS fd-passing actually do, and name an HFT use.
  A: sendmsg with ancillary data makes the kernel DUPLICATE the fd into the
     receiver's fd table — a new fd number pointing at the SAME open file
     description, closed independently. Uses: the acceptor pattern (one process
     accepts connections and hands fds to workers), passing a shm/memfd fd to set up
     shared memory with an unrelated process, and zero-downtime restarts (pass the
     listening socket to the new process). (eventfd = an 8-byte counter for cheap
     "data ready" pokes; memfd_create = an anonymous, sealable RAM-backed fd — both
     Linux-only.)

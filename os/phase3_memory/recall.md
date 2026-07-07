# Recall — Phase 3: Memory Management

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase3_memory`.

## Day 17 — Virtual Memory
- Q: Virtual memory exists for three reasons — name them and why isolation is non-negotiable.
  A: ISOLATION (a crash/write in one process can't corrupt another — required for
     stability/security), ABSTRACTION (every process sees the same linear space),
     and OVERCOMMIT/SHARING (promise more memory than RAM; share physical pages).
- Q: Walk a memory access from virtual address to data, naming both fast and slow paths.
  A: CPU emits a VA -> MMU checks the TLB. Hit: physical address in ~1 cycle.
     Miss: walk the page table (4 memory reads on x86-64). If PTE present, fill
     TLB and continue; if not present, page fault -> kernel loads from disk
     (major) or allocates a zero page (minor), updates PTE, retries.
- Q: For 4KB pages on a 48-bit VA, how is the address split and why 12 bits of offset?
  A: Lower 12 bits = page offset (2^12 = 4096 bytes within a page); upper 36 bits
     = virtual page number identifying which page. Offset width is fixed by page size.
- Q: What is demand paging and overcommit, and why must HFT pre-touch pages?
  A: malloc/mmap only reserve virtual addresses; physical frames are assigned
     lazily on first write, so the OS can promise more than RAM exists. HFT
     pre-touches all pages at startup so no page fault stalls the hot path.

## Day 18 — Page Tables
- Q: Why is a single flat page table impossible for a 48-bit address space?
  A: 2^48/2^12 = 2^36 entries x 8 bytes = 512GB of page tables per process — most
     of it mapping unused space. Absurd.
- Q: How do multi-level page tables exploit sparsity to shrink that to kilobytes?
  A: If a top-level (PML4) entry is "not present," the entire 512GB subtree below
     it needs no sub-tables allocated. A process using 256MB needs ~260KB of page
     tables instead of 512GB. Cost: 4 memory reads per translation vs 1.
- Q: Why does each x86-64 page-table level have exactly 512 entries?
  A: 9 index bits per level (2^9 = 512), and 512 * 8-byte entries = 4096 bytes =
     exactly one 4KB page, so every table fits in a single frame.
- Q: Which PTE bits does the OS rely on for page replacement and security, and how?
  A: Accessed (hardware-set on read) and Dirty (hardware-set on write) drive
     clock/LRU replacement and write-back. NX/XD marks data pages non-executable
     (DEP/W^X) to block code injection. Present/RW/User enforce access control.

## Day 19 — TLB (Translation Lookaside Buffer)
- Q: Why is a TLB miss so costly, and how far can 64 4KB entries actually reach?
  A: A miss triggers a 4-level page walk = 4 memory accesses (~20-100ns depending
     on cache level hit). 64 L1 DTLB entries x 4KB = only 256KB of coverage before
     misses begin — trivially exceeded by real working sets.
- Q: Rank the TLB cost ladder from L1 hit to a walk that hits RAM.
  A: L1 hit ~1 cycle (0.3ns) -> L2 STLB hit ~7 cycles (2.3ns) -> miss with cached
     walk ~20 cycles (7ns) -> walk hits L3 ~50ns -> walk hits RAM ~100ns. In a
     10us tick-to-trade budget, one RAM-walk miss burns ~1%.
- Q: What events flush the TLB, and how does PCID rescue context-switch performance?
  A: Flushes on: context switch (CR3 load flushes non-global entries), page-table
     changes (INVLPG), cross-core shootdowns (IPI). PCID/ASID tags entries with a
     process ID so a CR3 switch hides other processes' entries WITHOUT flushing —
     a recently-run process keeps warm TLB entries.
- Q: Why do sequential access patterns beat random ones for the TLB?
  A: Sequential access reuses each translated page many times before the entry is
     evicted (high spatial locality); random access across many sparse pages
     thrashes the TLB, forcing a walk almost every access.

## Day 20 — Page Faults
- Q: Contrast a minor and a major page fault by cause and cost.
  A: MINOR (soft): the page is already in RAM but this process's PTE isn't set up
     (demand paging, shared lib, unwritten CoW) — ~1-10us, just kernel bookkeeping.
     MAJOR (hard): the page must be read from disk/swap — ~1-10ms, ~1000x worse.
- Q: Trace the page-fault handler from trap to return.
  A: TLB miss -> page-table walk finds PTE not present -> CPU traps to kernel ->
     handler finds the VMA and checks permissions (no VMA -> SIGSEGV) -> minor:
     allocate/zero/share a frame; major: read from disk -> update PTE, flush the
     stale TLB entry, return to userspace and retry the instruction.
- Q: How does copy-on-write turn fork() from a copy into a fault?
  A: fork() shares all parent pages read-only in both PTEs. The first write traps
     (PTE is R/O), the kernel recognizes a CoW page, allocates a new frame, copies
     the data, and remaps that PTE R/W — only touched pages are ever copied.
- Q: Why is even a minor fault unacceptable on the HFT hot path, and how is it prevented?
  A: A minor fault still costs microseconds, blowing a 1-5us tick-to-trade budget.
     Prevent with MAP_POPULATE (fault at mmap time), mlock/mlockall (pin + no
     swap), and manually touching every page during init — all faults happen before trading.

## Day 21 — Memory Allocation
- Q: Is malloc a syscall? Trace malloc(16) and where a syscall might occur.
  A: No — malloc is a libc function managing a userspace heap. It checks the
     thread cache/fastbins (fast path ~20-50ns, no syscall), then bins, and only
     if nothing fits does it extend the heap via a syscall: brk() for small,
     mmap() for large.
- Q: Why does glibc switch from brk() to mmap() at ~128KB?
  A: brk() just bumps the heap-end pointer (fast) but can only return memory from
     the top, so a live high chunk pins everything below it. mmap() gives each
     large allocation its own VMA that munmap() can free individually — at the
     cost of a syscall + VMA + page-table entries each time.
- Q: External vs internal fragmentation — define both and why fragmentation is an allocator's #1 enemy.
  A: External: free memory exists but isn't contiguous, so a large request fails
     despite enough total free. Internal: an allocated block is bigger than
     requested (wasted slack). Over a long run either starves the allocator or bloats RSS.
- Q: How do the buddy system and slab allocator each fight fragmentation in the kernel?
  A: Buddy: manages physical pages in power-of-2 blocks, splitting on alloc and
     coalescing with the free "buddy" on free — kills external fragmentation at
     the cost of internal waste. Slab: fixed-size object caches giving O(1) alloc,
     zero external fragmentation, and constructor caching.

## Day 22 — Huge Pages
- Q: How much more memory does a single 2MB (or 1GB) TLB entry cover vs 4KB, and why does that matter?
  A: 64 entries x 4KB = 256KB coverage (easily blown); x 2MB = 128MB (512x); x
     1GB = 64GB (262,144x). More coverage per entry means the working set fits in
     the TLB, so hot-path accesses stop triggering page walks.
- Q: Besides coverage, how do huge pages speed up the page walk itself?
  A: They short-circuit levels: a 2MB page makes the PD entry a leaf (3 reads
     instead of 4), a 1GB page makes the PDP a leaf (2 reads). Each eliminated
     level saves ~5-25ns per TLB miss.
- Q: Why does HFT ban Transparent Huge Pages and use explicit HugeTLB instead?
  A: THP's khugepaged can trigger memory COMPACTION when no contiguous 2MB region
     exists — a 10-100+ms stall that can hit any allocation unpredictably. HugeTLB
     pages are pre-reserved, pinned, never compacted or swapped; failure is a
     deterministic ENOMEM, not a stall.
- Q: Name two hidden downsides of huge pages beyond compaction.
  A: Memory bloat/internal fragmentation (1 byte allocated consumes 2MB, misleading
     RSS) and slower page-fault-in (zeroing a 2MB page takes ~5us vs ~10ns for 4KB).

## Day 23 — Memory-Mapped Files (mmap)
- Q: MAP_SHARED vs MAP_PRIVATE — how do writes behave differently?
  A: MAP_SHARED: writes are visible to other processes mapping the region and are
     written through to the backing file — used for IPC and persistence.
     MAP_PRIVATE: copy-on-write, so the first write makes a private page copy;
     changes are invisible to others and never reach the file (loading executables).
- Q: When does mmap beat read/write, and when does read/write win?
  A: mmap wins for random access to large files (no seek+read), shared files (one
     page-cache copy across processes), and zero-copy access. read/write wins for
     small sequential reads, precise I/O timing control, and network filesystems
     where mmap semantics are murky.
- Q: Why is mmap + shared memory the fastest IPC for market data, and how is it made hot-path safe?
  A: Two processes mmap the same region; one writes, the other reads — no
     per-message syscall and no kernel copy. Combine MAP_POPULATE (pre-fault),
     huge pages, and lock-free structures for sub-microsecond producer-consumer.
- Q: What does madvise() buy you, and give two opposite hints.
  A: It tells the kernel your access pattern so it optimizes paging.
     MADV_SEQUENTIAL enables aggressive readahead; MADV_RANDOM disables it;
     MADV_WILLNEED pre-faults; MADV_DONTNEED lets the kernel free pages.

## Day 24 — NUMA (Non-Uniform Memory Access)
- Q: What makes memory access "non-uniform," and what's the typical penalty?
  A: Each CPU socket (node) has its own local DRAM (~80-100ns); accessing another
     node's DRAM crosses the interconnect (QPI/UPI/Infinity Fabric) at ~150-300ns
     — a 1.5-3x penalty per remote access.
- Q: Explain first-touch allocation and the classic bug it causes.
  A: A physical page is placed on the NUMA node of the thread that FIRST touches
     it, not at malloc time. Bug: main thread on node 0 does malloc + memset (first
     touch pins pages to node 0), then hands the buffer to a worker pinned to node 1
     — every worker access now pays the remote penalty forever.
- Q: What's the correct pattern to keep a worker's memory local?
  A: Create the thread, pin it to its node FIRST, then have it malloc and
     memset/touch its own buffer — first-touch then places pages on the worker's
     node. Alternatives: MAP_POPULATE after pinning, per-thread memset, or
     mbind(MPOL_BIND, MPOL_MF_MOVE) to migrate existing pages.
- Q: Compare the four allocation policies and when to use each.
  A: Local (default): node of the running thread — best with pinning. Bind
     (MPOL_BIND): force specific nodes, OOM if full — guaranteed locality.
     Interleave: round-robin pages across nodes — for data all nodes read equally.
     Preferred: try a node, fall back if full — softer than bind.

## Day 25 — Memory Protection
- Q: How does paging-based protection enforce access rules on every memory access?
  A: Each PTE carries R/W (writable?), U/S (user-accessible?), and NX (executable?)
     bits; the MMU checks them on every access. A violation raises a page fault and
     the kernel delivers SIGSEGV. Modern x86-64 relies on paging, not segmentation
     (which is flat: base=0, limit=max).
- Q: What is W^X, and why must a JIT compiler follow a specific mmap/mprotect dance?
  A: Write XOR Execute: a page may be writable OR executable, never both, so an
     attacker can't write shellcode then run it. A JIT must mmap PROT_READ|WRITE to
     emit code, then mprotect to PROT_READ|EXEC before running it — never RWX at once.
- Q: How do guard pages and stack canaries each catch overflow, and at what point?
  A: A guard page is a PROT_NONE page at a stack boundary — any access instantly
     faults (SIGSEGV), catching overflow before it corrupts neighbors. A stack
     canary is a random value between locals and the return address, checked at
     function return; if a buffer overflow altered it, the program aborts.
- Q: What does ASLR randomize, and how does it downgrade an attack?
  A: The base addresses of stack, heap, mmap region (libs), and PIE executable
     differ each run, so ROP/JOP attacks that depend on fixed addresses become
     probabilistic guesses rather than deterministic. Relative layout is preserved.

## Day 26 — Swapping and OOM
- Q: Why is any swap activity catastrophic for HFT, and how is it eliminated?
  A: A swapped page fault reads from disk — ~10ms vs ~100ns for RAM, ~100,000x
     slower. Eliminate with swapoff -a and vm.swappiness=0, and pin critical pages
     with mlockall(MCL_CURRENT | MCL_FUTURE) so they can never be swapped out.
- Q: How does Linux approximate LRU without timestamping every access?
  A: Two lists: an active list (hot pages) and an inactive list (eviction
     candidates). New pages enter inactive; re-access promotes to active; when
     active grows too large, pages demote to inactive; eviction takes the inactive
     tail. The clock algorithm similarly uses a reference bit + second chance for O(1).
- Q: How does the OOM killer pick its victim, and how do you protect the trading engine?
  A: It scores processes mainly by RSS, adjusted by oom_score_adj (-1000 to +1000),
     and sends SIGKILL (uncatchable) to the highest scorer when RAM + swap are
     exhausted. Set the trading engine to oom_score_adj=-1000 to make it OOM-immune.
- Q: What early-warning signal does PSI give that the OOM killer doesn't?
  A: /proc/pressure/memory quantifies stall time BEFORE OOM — "some" = % time at
     least one task stalled on memory, "full" = % time all tasks stalled. Watching
     avg10 lets you react to pressure before any kill occurs.

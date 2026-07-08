# Pop Quiz — Operating Systems, Phase 3: Memory

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech tlb`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Virtual Memory — `day_17_virtual_memory.py`
1. What is virtual memory in one sentence, and what three problems does it solve?
2. Walk through what happens on a single memory access, from virtual address to data — where does the TLB and page table fit?
3. How is a virtual address decomposed, and for 4KB pages how many bits are the offset vs the page number?
4. Two processes both read virtual address `0x7FFF1000` and get different data. How is that possible?
5. What is memory overcommit, and how can a process allocate more virtual memory than the machine has RAM?
6. What's the difference between allocation and commitment, and when does a physical frame actually get assigned?
7. On x86-64, how many bits wide is a virtual address vs a physical address, and what is the "non-canonical hole"?
8. What is ASLR, and what does it randomize while still preserving relative layout?
9. Why does virtual memory matter for HFT specifically — what's the one runtime cost you must eliminate?

## Page Tables — `day_18_page_tables.py`
1. Why can't you use a single flat page table on x86-64 — what would it cost per process?
2. How does a 4-level page table save that memory?
3. Walk the x86-64 4-level page table translation: what does CR3 point to, and how many memory accesses does a walk cost?
4. Why does each page table level have exactly 512 entries?
5. Name the key bits in a PTE and what each is used for.
6. How do the Accessed and Dirty bits get set, and who uses them?
7. How do huge pages short-circuit the page table walk?
8. What does the NX bit do, and what attack class does it defend against?
9. Why do contiguous allocations need fewer page table pages than scattered ones?

## TLB (Translation Lookaside Buffer) — `day_19_tlb.py`
1. What is the TLB and why is it critical for performance?
2. What does a TLB miss actually cost, and why?
3. Roughly how much memory does a 64-entry L1 DTLB cover with 4KB pages, and why is that a problem?
4. When does the TLB get flushed? Name the main events.
5. What is PCID/ASID and what problem does it solve?
6. How do huge pages help TLB performance — give the two distinct benefits?
7. Why is sequential memory access more TLB-friendly than random access?
8. What's the "TLB coverage cliff," and where would you expect inflection points?
9. In HFT, what are the concrete tactics to avoid TLB-related latency?

## Page Faults & Demand Paging — `day_20_page_faults.py`
1. What's the difference between a minor and a major page fault, and roughly what does each cost?
2. What is demand paging, and why does `malloc(1GB)` use ~0 physical RAM initially?
3. Explain copy-on-write and exactly when it triggers.
4. Why does CoW make `fork()` cheap — what's the complexity of the copy?
5. In the CoW demo, why do read-only accesses cause few faults but writes cause many?
6. What does the kernel page fault handler do, step by step, and when does it deliver SIGSEGV instead?
7. Name the techniques to pre-fault memory and why HFT systems do it.
8. What's the difference between `MAP_POPULATE` and `mlock` for pre-faulting?
9. Why is even a minor fault unacceptable on an HFT hot path?

## Memory Allocation — `day_21_memory_allocation.py`
1. What happens, step by step, when you call `malloc(16)`?
2. Is `malloc` a syscall? What syscalls sit underneath it?
3. What's the difference between `brk` and `mmap` for allocation, and what's the threshold?
4. Why can `brk` fail to return memory to the OS even after you free?
5. What are fastbins/tcache, and why are they the fast path?
6. Distinguish internal vs external fragmentation.
7. How does the buddy system allocator work, and what fragmentation does it prevent vs incur?
8. What's a slab allocator and what problem does it solve in the kernel?
9. Why is `malloc` banned on the HFT hot path, and what replaces it?
10. Compare ptmalloc2 vs jemalloc vs tcmalloc at a high level.

## Huge Pages — `day_22_huge_pages.py`
1. What are huge pages, and what's the core reason they improve performance?
2. Give the TLB coverage numbers: 64 entries at 4KB vs 2MB vs 1GB.
3. What's the difference between THP and explicit HugeTLB pages?
4. Which would you use in a latency-sensitive system, and why is THP dangerous?
5. How do huge pages reduce page table walk depth for 2MB and 1GB pages?
6. What are the trade-offs of 1GB pages vs 2MB pages?
7. Why does DPDK require huge pages?
8. How do huge pages interact with NUMA?
9. How would you diagnose a TLB-related performance problem?

## Memory-Mapped Files (mmap) — `day_23_mmap.py`
1. What does `mmap` do, and what overhead does it eliminate vs read/write?
2. What's the difference between `MAP_SHARED` and `MAP_PRIVATE`?
3. What's the difference between a file-backed and an anonymous mapping?
4. When would you use `mmap` over `read`/`write`, and when the reverse?
5. How is `mmap` used for the fastest IPC in HFT systems?
6. What does `madvise` do — name the key hints and their effect?
7. What does `msync` do, and what happens if you skip it?
8. What happens on a page fault to an mmap'd region, for file-backed vs anonymous?

## NUMA — `day_24_numa.py`
1. What is NUMA and why does it matter for latency-sensitive code?
2. What are the rough local vs remote memory access latencies, and the penalty ratio?
3. What physically happens when a thread accesses memory on a remote node?
4. What is the first-touch allocation policy, and why is it dangerous?
5. A developer mallocs a big buffer, memsets it on the main thread, then spawns NUMA-pinned workers. What goes wrong and how do you fix it?
6. Name the four NUMA allocation policies and when each fits.
7. How do you guarantee NUMA-local allocation for a trading thread?
8. How does `MAP_POPULATE` interact with first-touch?
9. How do you monitor for bad NUMA locality, and why does NIC placement matter?

## Memory Protection — `day_25_memory_protection.py`
1. How does paging-based protection work — what bits does the MMU check on each access?
2. What is ASLR and how does it improve security?
3. Explain W^X — why can't memory be both writable and executable, and how do JIT compilers cope?
4. What is a guard page and what does it detect?
5. What are protection rings, and how does a process transition from Ring 3 to Ring 0?
6. What is a stack canary and when is it checked?
7. What does `mprotect` do, and what are its uses?
8. What exactly happens when you access a protected region — trace it to SIGSEGV.
9. Name the common causes of a SIGSEGV.

## Swapping & OOM — `day_26_swapping_oom.py`
1. Why do HFT systems disable swap? Quantify the latency cost.
2. What page replacement algorithm does Linux actually use, and how does it approximate LRU cheaply?
3. Explain the Clock (second-chance) algorithm.
4. What is Belady's anomaly and which algorithm suffers from it?
5. How does the OOM killer choose which process to kill?
6. What is `oom_score_adj` and how would you protect a trading engine?
7. What do `mlock` / `mlockall` do, and what flags do HFT systems use?
8. What does `swappiness` control, and what value do you set for HFT?
9. What is PSI (Pressure Stall Information) and why is it useful?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Virtual Memory
1. A hardware+OS abstraction giving each process the illusion of a private, contiguous address space. It solves: (1) ISOLATION — processes can't corrupt each other, (2) ABSTRACTION — programs ignore physical layout, (3) EFFICIENCY — overcommit + page-to-disk + sharing.
2. CPU emits a virtual address → MMU checks the TLB. TLB hit → physical address in ~1 cycle. TLB miss → MMU walks the page table (4 accesses on x86-64). If the PTE is present, translation completes and the TLB is filled; if not present, a page fault traps to the kernel, which loads/allocates the page, updates the PTE, and retries.
3. Lower bits = page offset, upper bits = virtual page number (VPN). For 4KB pages: 12-bit offset (0–4095), the remaining upper bits are the VPN.
4. Virtual addresses are per-process. Each process has its own page tables, so the same virtual address maps to different physical frames. The MMU + OS keep the mappings separate.
5. The OS promises more virtual address space than physical RAM exists. It works because virtual allocation is just an address-space reservation; physical frames aren't backed until a page is actually written (demand paging). A 16GB virtual process might use 200MB physical.
6. Allocation reserves virtual addresses (cheap, instant); commitment assigns a physical frame. The frame is assigned lazily on the FIRST write to a page — a minor page fault.
7. x86-64 uses 48-bit virtual addresses (256TB); physical is hardware-dependent, typically ~46 bits (64TB). The non-canonical hole is the gap between the low and high halves — bits 48–63 must sign-extend bit 47, and any other value faults.
8. Address Space Layout Randomization randomizes base addresses (stack, heap, mmap/libs, PIE executable) each run to defeat address-dependent attacks, but the relative layout (code < heap < mmap < stack) is preserved.
9. The runtime page fault — even a minor fault costs microseconds. Pre-fault/pre-touch (and mlock) all memory before trading starts so the hot path never faults.

## Page Tables
1. Most of the 48-bit address space is unused, but a flat table needs one entry per page: 2^36 entries × 8 bytes = 512GB per process. Impossible.
2. It's a tree: an unused (not-present) entry at a high level skips an entire subtree with no sub-tables allocated. A process mapping 256MB needs ~260KB of tables, not 512GB.
3. CR3 (per process) points to the PML4 base. Bits [47:39] index PML4 → PDPT, [38:30] index PDPT → PD, [29:21] index PD → PT, [20:12] index PT → the page frame, [11:0] is the offset. Four memory accesses for the walk, plus the final data access.
4. 512 entries = 2^9 (9 index bits per level), and 512 × 8-byte entries = 4096 bytes = exactly one 4KB page. Perfect fit.
5. Present (in RAM?), Read/Write (writable?), User/Supervisor (userspace-accessible?), Accessed (touched?), Dirty (written?), NX/XD (non-executable?), plus the physical frame address in bits [12:51] and some OS-available bits.
6. Hardware sets Accessed on any access and Dirty on a write. The OS uses Accessed for page-replacement (clock/LRU approximation) and Dirty to know whether an evicted page must be written back.
7. A 2MB page sets PS=1 at the PD level, making the PD entry a leaf — 3 accesses instead of 4. A 1GB page sets PS=1 at PDPT — 2 accesses. Fewer levels = cheaper walk.
8. No-Execute: marks a page as non-executable. It defends against code-injection (writing shellcode into a data page then jumping to it) — the basis of DEP / W^X.
9. Contiguous virtual pages share the same upper-level table entries, so they pack into few PT/PD pages. Scattered pages spread across many PD regions, each needing its own PT — far more table pages (the demo shows scattered using several× more).

## TLB (Translation Lookaside Buffer)
1. A small, fast CPU cache of recent virtual→physical translations. Without it every access would need a 4-level page walk (4 extra memory reads). It's critical because if ~99% of accesses hit it, the walk cost is amortized away.
2. 4 memory accesses for the page walk. Cost ranges ~20ns (page-table pages cached) to ~100ns (walk misses out to RAM). L1 hit is ~1 cycle, L2 STLB hit ~7 cycles.
3. 64 × 4KB = 256KB. Any working set bigger than a quarter-megabyte (most order books / market-data structures) starts missing constantly.
4. (1) Context switch — loading a new CR3 flushes all non-global entries. (2) Page-table changes (munmap/mprotect) — targeted INVLPG. (3) Cross-core TLB shootdown via IPI. (4) Full flush on CR3 write.
5. Process Context ID / Address Space ID — a tag on each TLB entry. It lets entries survive a context switch (only differently-tagged entries are invisible) instead of flushing, avoiding a cold-start burst of page walks after every switch.
6. (1) Coverage: each 2MB entry covers 512× more memory (64 entries → 128MB vs 256KB), so far fewer misses. (2) Cheaper misses: fewer page-table levels (3 vs 4), so each miss resolves faster.
7. Sequential access reuses a page many times before moving on (each TLB entry earns many hits), and the hardware prefetcher helps. Random access across many pages evicts entries before reuse — TLB thrashing.
8. As you touch more distinct pages, access time steps up once you exceed a TLB level's capacity. Inflection points ~64 pages (L1 DTLB) and ~1024–2048 pages (L2 STLB).
9. Use 2MB/1GB huge pages, keep working sets contiguous and spatially local, pin threads to isolated cores (no CR3 switches / shootdowns), pre-fault memory, and use a PCID-aware kernel.

## Page Faults & Demand Paging
1. MINOR (soft): the data is already in RAM but the PTE isn't set up — kernel just updates the PTE (~1–10µs). MAJOR (hard): the page must be read from disk (swap or file) — ~1–10ms, roughly 1000× worse.
2. The kernel allocates physical frames lazily. `malloc`/`mmap` only create a VMA (reserve virtual addresses); a physical page is assigned on first access via a minor fault. So 1GB allocated but untouched = ~0 RAM.
3. After `fork()`, parent and child share the same physical pages marked read-only in both PTEs. The first WRITE to a shared page faults; the kernel allocates a new frame, copies the contents, and points the writer's PTE at the private copy (R/W).
4. `fork()` only copies page tables, not the memory — O(page_table_size) instead of O(memory_size). This makes fork()+exec() efficient since the child rarely writes much before exec.
5. Read-only access just shares the parent's already-resident pages (few/no faults). Every write triggers a CoW fault that copies a page — so write faults ≫ read faults.
6. (1) Find the VMA for the faulting address; (2) check permissions (r/w/x); (3) if no VMA or a permission violation → SIGSEGV. Otherwise minor: allocate/zero/share a frame; major: read from disk. Then update the PTE, flush the stale TLB entry, and return to retry the instruction.
7. `MAP_POPULATE` (fault all pages at mmap time), `mlock`/`mlockall` (pin in RAM, also forces allocation), manual touch/memset of every page during init, and `madvise(MADV_WILLNEED)`. HFT does this so all faults happen before the hot path begins.
8. `MAP_POPULATE` pre-faults pages at mmap time but doesn't keep them pinned; `mlock` both forces allocation AND pins pages in RAM so they're never swapped out. Use both (belt-and-suspenders).
9. A minor fault costs microseconds; with a tick-to-trade budget of 1–5µs, a single fault blows the whole budget and causes jitter / missed fills.

## Memory Allocation
1. The allocator checks its thread-local cache (tcache/fastbin) for a chunk — hit returns in ~20ns. Miss → search small/unsorted/large bins, splitting a larger chunk if needed. If nothing fits, extend the heap via `brk` (16 < 128KB). The returned pointer has a small metadata header before it; the chunk is rounded up to a minimum size.
2. No — `malloc` is a C-library function managing a user-space heap. Underneath it uses `brk`/`sbrk` (extend the heap) and `mmap`/`munmap` (large allocations) syscalls.
3. `brk` extends the contiguous heap — fast but can only return memory to the OS if the TOP is free. `mmap` gives each large allocation its own VMA that can be individually `munmap`'d back, but each call is a syscall. glibc default threshold: <128KB → brk, ≥128KB → mmap (tunable via `M_MMAP_THRESHOLD`).
4. The heap can only shrink from the top. If a live chunk sits above freed chunks, the freed space can't be released to the OS until the high chunk is freed.
5. Thread-local free-chunk caches (glibc tcache/fastbins). They're per-thread (no lock) and LIFO single-linked, so alloc/free is ~20ns with no syscall — the common-case fast path.
6. Internal: the allocated block is larger than requested (rounding/size classes) — wasted space inside a block. External: enough total free memory exists but it's not contiguous, so a large request fails.
7. Manages physical pages in power-of-2 blocks (order 0 = 1 page … order 10 = 4MB). Allocation finds the smallest block ≥ request and splits; free merges (coalesces) with the buddy if the buddy is free. Prevents external fragmentation at the cost of internal waste (rounding up to a power of 2).
8. A kernel object cache: per-type caches of fixed-size, pre-initialized objects (inodes, task_structs). Allocation grabs a free object from a partial slab in O(1) with zero external fragmentation and constructor caching.
9. Unbounded worst-case latency: it may hit a syscall (brk/mmap), trigger page faults, or contend on an arena lock — even the fast path adds jitter. Replace with pre-allocated fixed-size memory pools, ring buffers, bump/arena allocators, and object pools created at startup.
10. ptmalloc2 (glibc default): arenas with locks — simple but higher contention/fragmentation. jemalloc (FB/Redis): size classes + thread caches, lower fragmentation, good multithread scaling. tcmalloc (Google/Chrome): per-thread caches + central page heap, typically lowest small-alloc latency. jemalloc/tcmalloc are drop-in via LD_PRELOAD.

## Huge Pages
1. Pages larger than 4KB (typically 2MB or 1GB). Core benefit: each TLB entry covers far more memory, so the TLB — which has a fixed entry count — covers a much larger working set, drastically cutting TLB misses.
2. 64 × 4KB = 256KB. 64 × 2MB = 128MB (512× improvement). 64 × 1GB = 64GB (262,144×).
3. THP (Transparent Huge Pages) is automatic — the khugepaged daemon merges 4KB pages into 2MB pages behind the scenes. HugeTLB pages are explicitly reserved (boot or runtime) and mapped via `mmap(MAP_HUGETLB)` or hugetlbfs.
4. Always HugeTLB. THP causes unpredictable latency spikes: memory compaction (10–100ms) when no contiguous 2MB region exists, khugepaged CPU/cache overhead, and slower 2MB page-fault zeroing. HugeTLB is pre-allocated and pinned — O(1) from the pool, and failure is an immediate deterministic ENOMEM, not a stall.
5. 4KB = 4-level walk. A 2MB page makes the PD entry the leaf → 3 reads (saves 1 level, ~5–25ns). A 1GB page makes the PDPT entry the leaf → 2 reads (saves 2 levels).
6. 1GB: max coverage (64 entries = 64GB), min walk depth, but severe internal fragmentation (1 byte → 1GB), must be reserved at boot (can't find 1GB contiguous at runtime), and reserved memory is unusable for anything else. 2MB: practical middle ground — 128MB coverage, moderate fragmentation, runtime-reservable. HFT: 1GB for DPDK pools, 2MB for app working sets.
7. DPDK does kernel bypass, DMA-ing packets between NIC and userspace. DMA needs physically contiguous memory (guaranteed by huge pages), and its large pre-allocated packet pools must never be swapped or moved — HugeTLB pages are pinned and never compacted.
8. Reserve huge pages per NUMA node. If pages are all on node 0 but the thread runs on node 1, every access crosses the interconnect (+40–80ns). Use per-node `nr_hugepages` and `numactl --membind`/`mbind` to keep them local; DPDK has NUMA-aware huge-page support.
9. Use perf hardware counters (`dtlb-load-misses`, walk-duration) to confirm high miss rate; check whether huge pages are in use (`/proc/<pid>/smaps` AnonHugePages); if the access pattern is random over a huge range, restructure data for spatial locality since even huge pages may not help.

## Memory-Mapped Files (mmap)
1. Maps a file or anonymous memory directly into the process's virtual address space so you access it like an array. It eliminates the per-call read/write syscall overhead and the kernel↔user buffer copy (zero-copy via the page cache).
2. `MAP_SHARED`: writes are visible to other processes mapping the region and are written through to the backing file — used for IPC and persistence. `MAP_PRIVATE`: copy-on-write — the first write makes a private copy, invisible to others and never written to the file — used for loading executables and scratch memory.
3. File-backed (fd ≥ 0): maps a file's contents through the page cache. Anonymous (`MAP_ANONYMOUS`, fd = -1): not backed by any file, zero-initialized — used for heap and, with MAP_SHARED after fork, shared memory.
4. `mmap` wins for random access to large files (no seek+read), sharing one page-cache copy across processes, and zero-copy access. read/write wins for small sequential reads, precise I/O timing control, or network filesystems where mmap semantics are murky.
5. Two processes mmap the same shared region (a file in /dev/shm or MAP_SHARED|MAP_ANONYMOUS after fork). The producer writes market data, the consumer reads it directly — no syscall per message, no kernel copy. Combined with lock-free SPSC ring buffers, huge pages, and MAP_POPULATE, this gives sub-microsecond IPC.
6. Tells the kernel your access pattern so it can optimize: `MADV_SEQUENTIAL` (aggressive readahead), `MADV_RANDOM` (disable readahead), `MADV_WILLNEED` (pre-fault/prefetch), `MADV_DONTNEED` (drop pages), `MADV_HUGEPAGE` (eligible for THP).
7. Forces dirty pages of a mapping to be written back to the backing file (`MS_SYNC` synchronous, `MS_ASYNC` scheduled). Without it, changes may be lost if the process crashes before the kernel writes them back.
8. The kernel finds the VMA for the faulting address. File-backed: read the page from disk into the page cache and map it. Anonymous: allocate a zero-filled page and map it. Then update the PTE and return to userspace transparently.

## NUMA
1. Non-Uniform Memory Access: in multi-socket systems each socket has local DRAM plus remote DRAM reached over an interconnect (QPI/UPI / Infinity Fabric). Access latency depends on which CPU touches which memory — a big deal for latency-sensitive code.
2. Local DRAM ~80–100ns; remote DRAM ~150–300ns. Penalty ratio ~1.5–3×. A remote access can roughly double an operation's memory latency.
3. The memory controller sees the physical address belongs to another node and routes the request across the interconnect; the remote controller services it and returns the data. Total ~150–300ns vs ~80–100ns local, and interconnect bandwidth is shared across all cores.
4. First-touch: the kernel places a physical page on the NUMA node of the thread that FIRST accesses it (not where malloc was called — malloc only reserves virtual space). Dangerous because if the wrong thread touches a page first, that page lives on the wrong node for its whole lifetime.
5. All pages get faulted in on the main thread's node (node 0) during memset, so workers on other nodes pay remote-access latency on every access. Fixes: (1) allocate + initialize inside each worker AFTER pinning it, letting first-touch place pages locally; (2) `numactl --interleave=all` for init then MPOL_BIND per thread; (3) each worker memsets its own slice after pinning.
6. Local (default — on the running thread's node; best when threads stay put), Bind/MPOL_BIND (force specific nodes, OOM if full — strict locality), Interleave/MPOL_INTERLEAVE (round-robin across nodes — good for data all threads share equally), Preferred/MPOL_PREFERRED (try a node, fall back — soft, no OOM).
7. Three complementary steps: pin the thread to cores on a node (`sched_setaffinity` / `numactl --cpunodebind`), bind memory to the same node (`mbind` / `--membind`), and allocate AFTER pinning so default local policy places pages there. Also set NIC IRQ affinity to that node and use huge pages.
8. `MAP_POPULATE` pre-faults all pages at mmap time, so pages land on the node where the calling thread runs at mmap() time. Pin the thread first, then mmap with MAP_POPULATE, for deterministic local placement — without it, lazy faults could land pages on different nodes if the thread migrates.
9. Monitor `numa_hit` vs `numa_miss`/`numa_foreign` in /proc/vmstat and per-node breakdown via `numastat`; a high miss count signals poor locality. NIC placement matters because packets DMA into memory near the NIC's PCIe node — pin network threads/IRQs to the NIC's NUMA node (`/sys/class/net/<if>/device/numa_node`).

## Memory Protection
1. The MMU checks the PTE permission bits on every access: R/W (writable?), U/S (user vs supervisor), and NX (executable?). A violation raises a page fault that the kernel turns into a SIGSEGV.
2. Address Space Layout Randomization randomizes base addresses of stack, heap, mmap/libraries, and the PIE executable each run. It breaks ROP/return-to-libc attacks that depend on known addresses — the attacker must leak addresses first.
3. Write XOR eXecute: a page is writable OR executable, never both. It stops the classic exploit of writing shellcode into a writable buffer and then executing it. JIT compilers write code with PROT_READ|PROT_WRITE, then `mprotect` to PROT_READ|PROT_EXEC before running it — never RWX at once.
4. An unmapped PROT_NONE page placed at a region boundary (e.g., below a thread stack). Any access to it instantly faults (SIGSEGV), catching stack overflow before it corrupts adjacent memory.
5. Privilege levels: Ring 0 (kernel, full access) to Ring 3 (user, restricted — no I/O ports or privileged instructions). A process enters Ring 0 via a `syscall`/`sysenter` instruction and returns via `sysret`/`iret` — the controlled transition mechanism.
6. A compiler-inserted random value placed between local variables and the saved return address. On function return, generated code verifies it; if a buffer overflow overwrote it, the program aborts (`__stack_chk_fail`). Cost ~0.01%.
7. Changes the protection (PROT_READ/WRITE/EXEC/NONE) of a page-aligned region at runtime. Uses: guard pages (PROT_NONE), JIT W^X transitions, read-only-ing CoW pages, and custom protection around critical data.
8. The MMU checks PTE permission bits and finds a violation (write to R/O, execute NX, user→supervisor, or no mapping) → raises a page fault. The handler sees it's a protection violation (not a lazy/CoW fault) and delivers SIGSEGV; the process's handler runs, or it's killed (possibly with a core dump).
9. NULL/near-NULL pointer dereference, use-after-free (dangling pointer), buffer overflow past a mapped region, writing to read-only memory, executing an NX page, and accessing a kernel address from user mode.

## Swapping & OOM
1. Swap moves pages from RAM (~100ns) to disk (~10ms even on fast SSD/NVMe) — a ~100,000× latency jump. One swap fault during order processing adds milliseconds → missed fills / adverse selection. So HFT disables swap (`swapoff -a`, `vm.swappiness=0`) and mlocks critical memory.
2. A two-list LRU approximation: an active list (hot pages) and an inactive list (eviction candidates). New pages go to inactive; re-access promotes to active; eviction takes from the tail of inactive; an oversized active list demotes its tail. It uses the PTE Accessed bit (scanned by kswapd) instead of updating a timestamp on every access.
3. Pages sit in a circular list, each with a reference bit. On a fault the hand advances: if the reference bit is 1, clear it (second chance) and move on; if 0, evict that page. Approximates LRU with O(1) per-page overhead.
4. Belady's anomaly: adding more frames can INCREASE the number of page faults. FIFO suffers from it (LRU and Optimal are stack algorithms and don't).
5. When RAM + swap are exhausted, it scores each process — base score proportional to RSS — adjusted by `oom_score_adj` (−1000…+1000). The highest effective score gets an uncatchable SIGKILL. Within a memory cgroup only that cgroup's processes are candidates.
6. An adjustment (−1000 to +1000) added to a process's OOM score. Set the trading engine to −1000 (OOM-immune) and non-critical processes (e.g., logging) to a high positive value so they're killed first.
7. `mlock(addr,len)` pins specific pages in RAM; `mlockall(flags)` pins all of the process's pages — both prevent swap-out (and force allocation). HFT uses `mlockall(MCL_CURRENT | MCL_FUTURE)` at startup to lock everything now and forever (needs RLIMIT_MEMLOCK unlimited).
8. `vm.swappiness` (0–100) is the kernel's tendency to swap anonymous pages vs reclaim page cache. 0 = avoid swapping process memory, 60 = default, 100 = aggressive. HFT sets 0.
9. Pressure Stall Information (`/proc/pressure/memory`): "some" = % of time at least one task stalled on memory, "full" = % time all tasks stalled, over 10s/60s/300s averages. It gives early warning of memory pressure BEFORE an OOM kill — alert on any "some" > 0.

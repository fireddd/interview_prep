# Pop Quiz — Operating Systems, Bonus

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech simd`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## SIMD & Vectorization — `bonus_01_simd_vectorization.py`
1. What is SIMD, and how many floats do SSE / AVX2 / AVX-512 process per instruction?
2. AoS vs SoA — the difference, and why does SoA win for SIMD?
3. What conditions must a loop meet to be auto-vectorized by the compiler?
4. How does memory alignment affect SIMD performance — when is unaligned actually slow?
5. Why does branchless code enable vectorization?
6. Why might AVX-512 NOT be faster than AVX2 (the HFT caveat)?
7. In an HFT order-book scan, when do you use branchless SIMD vs early-exit?
8. Name two HFT workloads that are natural SIMD candidates.

## "What Happens When" Deep Dives — `bonus_02_what_happens_when.py`
1. Walk the `malloc(16)` path from the fast path down to physical memory.
2. What's the brk vs mmap threshold, and when does each get used?
3. Walk the `send()` path on a TCP socket from userspace to the wire.
4. What makes a context switch expensive — the main cost components?
5. Why is a thread switch cheaper than a process switch, and what does PCID change?
6. Walk the packet-receive path from NIC to application.
7. Why do HFT firms prefer jemalloc/tcmalloc over glibc ptmalloc2?
8. What are the rough numbers for: cached malloc, page fault, kernel send(), context switch, kernel packet recv?

## TSC & Hardware Timestamps — `bonus_03_tsc_timestamps.py`
1. What is the TSC and why is it the fastest timestamp source?
2. RDTSC vs RDTSCP — the difference, and what's the LFENCE+RDTSC pattern for?
3. What is invariant/constant TSC and why does HFT require it?
4. Why must you calibrate the TSC, and how (best method)?
5. What is the vDSO and how does it speed up `clock_gettime`?
6. Rank the clock sources by overhead: RDTSC, vDSO clock_gettime, syscall clock_gettime, HPET, ACPI PM timer.
7. What's the TSC synchronization problem across sockets, and the practical fix?
8. Why not just use `gettimeofday()`?

## Hardware Performance Counters (perf_event_open) — `bonus_04_perf_event_open.py`
1. What is `perf_event_open` and what does it return / how do you control it?
2. How do hardware PMU counters work, and why is their overhead near-zero?
3. RDPMC vs `read()` on the perf fd — the overhead difference?
4. What is IPC, how do you measure it, and why must the two counters be in a group?
5. What happens when you request more events than physical counters (multiplexing), and how do you scale the result?
6. What does the sorted-vs-unsorted branch benchmark reveal, and which counter shows it?
7. What's the rough latency of L1 vs LLC vs DRAM vs a branch miss?
8. How does an HFT system embed counters in the trading loop?

## Dynamic Instrumentation — `bonus_05_dynamic_instrumentation.py`
1. How does a kprobe work at the instruction level?
2. How does a uprobe differ from a kprobe, and why is it more expensive?
3. How does ftrace instrument functions, and why is it near-zero cost when disabled?
4. What is `function_graph` and why is it the go-to for latency debugging?
5. Tracepoints vs kprobes — static vs dynamic; overhead and stability tradeoff?
6. What is eBPF and why is it the modern production tracing standard?
7. Rank the tracing mechanisms by overhead.
8. How do you debug a production latency spike WITHOUT restarting the engine?

## TCP Offloads (TSO/GRO/GSO) — `bonus_06_tcp_offloads.py`
1. What does TSO do, and what does the CPU hand the NIC?
2. What does GRO do, and why is it the worst offload for HFT?
3. GSO vs TSO — what's the difference and why bother with GSO?
4. The fundamental tradeoff: offloads optimize for WHAT at the cost of WHAT?
5. Why might checksum offload be acceptable to keep ON in HFT?
6. How do you check and disable offloads on Linux?
7. Why are segmentation offloads (TSO/GSO) mostly moot for HFT order messages?
8. Why must you re-verify offload settings after every boot?

## XDP Deep Dive — `bonus_07_xdp_deep_dive.py`
1. Where does an XDP program run, and what expensive step does it happen before?
2. Name the five XDP actions and what each does.
3. XDP native vs generic vs offloaded mode — the difference and which is production?
4. How does AF_XDP achieve zero-copy delivery to userspace (UMEM + rings)?
5. Name the four AF_XDP rings and their direction.
6. XDP vs DPDK — latency, kernel coexistence, and when you pick each?
7. What are BPF maps used for in XDP, and why per-CPU arrays?
8. What are the main limitations of XDP programs?

## NVMe & Storage Performance — `bonus_08_nvme_storage.py`
1. Describe NVMe's submission/completion queue architecture and the doorbell.
2. Why does NVMe crush SATA — queues, interrupts, protocol overhead?
3. What is SPDK and how does it relate to DPDK?
4. What is fsync latency, and how do HFT systems amortize it?
5. What does O_DIRECT do and when do you use it?
6. What is write amplification and why does it cause tail-latency spikes?
7. Sketch the storage latency ladder from register to HDD (rough numbers).
8. How does NVMe's queue model parallel io_uring?

## Crash Analysis & Debugging — `bonus_09_crash_analysis.py`
1. What is a core dump, what does it contain, and how do you enable one BEFORE a crash?
2. What's your FIRST stop after a production crash, and what do you look for?
3. Decode a segfault error code — what do the three bits mean (e.g. "error 6")?
4. What key `/proc/[pid]` files give you live telemetry, and why is reading them free?
5. What is PSI and why is it strictly better than load average?
6. Why must you NEVER use strace/ltrace on a production hot path, and what do you use instead?
7. How do you diagnose a memory leak in a running process without restarting it?
8. VmSize is 40 GB but VmRSS is 8 GB — should you worry?

## Co-location & Exchange Connectivity — `bonus_10_colocation_architecture.py`
1. Why does physical proximity matter — what's the speed of light in fiber (per meter)?
2. Why do exchanges equalize cable lengths in a colo facility?
3. Cross-connect vs shared switch — the difference and latency impact?
4. What do FPGAs do in HFT, and what tick-to-trade do they achieve vs software?
5. FIX vs ITCH — format, parse speed, and typical use of each?
6. How does A/B feed arbitration work (the sequence-number algorithm)?
7. What is price-time priority, and why does it make latency matter?
8. Name the common order types: Limit, Market, IOC, FOK, GTC.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## SIMD & Vectorization
1. SIMD = Single Instruction, Multiple Data — one instruction operates on many elements at once. SSE (128-bit) = 4 floats, AVX2 (256-bit) = 8 floats, AVX-512 (512-bit) = 16 floats (or 8/4/2 doubles respectively).
2. AoS (Array of Structures) stores each element's fields together `{x,y,z}{x,y,z}...`; SoA (Structure of Arrays) stores each field contiguously `{x,x,...}{y,y,...}`. SoA wins because SIMD needs CONTIGUOUS same-type data to fill a register in one aligned load; AoS requires expensive gather/shuffle (3–10× slower).
3. Countable trip count known at entry; no data-dependent exits (no break/return on computed values); no loop-carried dependencies (each iteration independent); no opaque function calls (inline/intrinsic only); stride-1 contiguous access; no pointer aliasing (`__restrict` helps).
4. SIMD peaks when the address is aligned to the register width (16/32/64 B). On modern CPUs (Haswell+) unaligned loads are near-free UNLESS they cross a 64-byte cache-line boundary (~doubles latency — two lines fetched and merged) or, worse, a 4 KB page boundary (~100 cycles).
5. Branches make different SIMD lanes want different code paths (divergence), which blocks vectorization. Branchless code (arithmetic masks / conditional select) makes every lane execute the same instruction sequence, so the compiler can emit VCMP + VAND + VADD and process all lanes together.
6. AVX-512 can trigger frequency throttling — executing it drops the core (or chip) to a lower clock tier. If the workload isn't purely compute-bound, the frequency penalty offsets the wider SIMD. The transition itself also adds latency jitter, so many HFT firms use AVX2 on the hot path and reserve AVX-512 for batch risk calcs.
7. For the latency-critical matching-engine fast path, use early-exit (stop as soon as the order fills) — lowest latency but not vectorizable. For risk/analytics where you scan ALL levels and throughput matters, use branchless SIMD (processes ~4 levels/cycle in AVX2). Always use SoA for the layout.
8. Any of: order-book price-level scanning (compare N prices to a threshold), risk calculations across positions (delta·price_change multiply-accumulate), Greeks computation (same formula, many strikes), market-data normalization, signal processing (moving averages/filters).

## "What Happens When" Deep Dives
1. `malloc(16)`: (1) thread-local cache (tcache/tcmalloc thread cache) — hit returns in ~5–10 ns, no lock; (2) miss → arena bins (fastbin→smallbin→unsorted), ~20–50 ns with a possible arena lock; (3) split a larger/top chunk, ~30–100 ns; (4) exhausted → `brk`/`mmap` syscall (~1–10 µs); the kernel creates/extends the VMA and page tables but NO physical page yet; (5) first ACCESS triggers a page fault → kernel allocates + zero-fills a physical page (~1–5 µs).
2. The mmap threshold (default 128 KB, tunable via `M_MMAP_THRESHOLD`). Small allocations (< 128 KB) extend the heap via `brk` — contiguous, cached, fast, but `brk` rarely shrinks. Large allocations (≥ 128 KB) get their own `mmap` region — scattered, ~2–10× slower (syscall + VMA), but can be returned to the OS independently.
3. `send()`: syscall + `copy_from_user` into kernel; socket layer appends to sk_write_queue (check SO_SNDBUF); TCP segments into MSS chunks, adds headers, manages cwnd/retransmit queue; IP adds header + route (FIB) lookup; neighbor/ARP resolves next-hop MAC + adds Ethernet header; qdisc queues and calls the driver's `ndo_start_xmit`; driver writes a TX descriptor, NIC DMAs the packet and serializes to the wire. Total ~5–15 µs.
4. Save GP registers (~50 cycles); XSAVE FPU/SSE/AVX state (~50–200 cycles); switch kernel stack; write CR3 to switch page tables (~50–100 cycles); TLB flush (~3000 cycles of refill without PCID, ~0 with PCID); restore new state; then pipeline flush + stale branch predictor + cold L1i/L1d "warmup" (~1000–2000 cycles). Total ~1–5 µs including cache warmup.
5. A thread switch stays in the SAME address space — no CR3 write, no TLB flush. A process switch changes address space (CR3 write + TLB flush). PCID (Process-Context IDentifiers) tags TLB entries by process so the switch doesn't need a full flush, cutting the biggest cost to near-zero.
6. NIC checks FCS and DMAs the frame into a pre-allocated ring; raises a hardware IRQ; the hard-IRQ handler does minimal work and schedules NAPI (softirq); NAPI polls up to a budget (64) packets, allocating sk_buffs; the packet traverses Ethernet (strip L2) → IP (validate/route/netfilter) → TCP (4-tuple socket lookup, seq/checksum); data is enqueued on the socket receive buffer; a blocked process is woken (context switch); `recv()` does `copy_to_user`. Total ~5–20 µs.
7. glibc ptmalloc2 uses per-arena mutexes; under heavy multithreaded allocation threads contend on the arena lock, causing 10–100 µs latency spikes. jemalloc uses per-size-class locks (finer grained) and tcmalloc uses per-thread caches with lock-free fast paths; both fragment less and return memory to the OS more aggressively. HFT cares about predictable worst-case allocation latency.
8. Cached malloc ~5–10 ns; malloc via brk ~1–10 µs; page fault ~1–5 µs; kernel `send()` ~5–15 µs (bypass ~0.3–1 µs); context switch ~1–5 µs; kernel packet recv ~5–20 µs (bypass ~0.2–1 µs).

## TSC & Hardware Timestamps
1. The TSC is a 64-bit register in every x86 core counting cycles (or a fixed reference), read via RDTSC/RDTSCP in ~20–25 cycles (~7–8 ns) with no syscall and no kernel transition — the fastest, highest-resolution time source available.
2. RDTSC can be reordered by out-of-order execution (imprecise boundaries); RDTSCP partially serializes (waits for prior instructions) and also returns IA32_TSC_AUX (the core ID). Use `LFENCE; RDTSC` for the START (LFENCE serializes prior loads so nothing reorders into the region) and RDTSCP for the END.
3. Non-invariant TSC changes frequency with P-states/C-states (useless for timing). Invariant TSC ticks at a constant rate (base frequency) regardless of power state; constant = invariant + nonstop in deep sleep. HFT needs invariant (`constant_tsc`/`nonstop_tsc` flags) so timestamps are stable and comparable.
4. Raw TSC ticks are cycle counts, not time units — you must convert: `ns = ticks × (1e9 / tsc_freq)`. Best method: CPUID leaf 0x15 gives the exact crystal ratio on modern Intel; otherwise the kernel's boot calibration (`dmesg | grep tsc`). 1 ppm calibration error = 1 µs drift per second.
5. The vDSO (virtual Dynamic Shared Object) is a kernel-mapped page containing `__vdso_clock_gettime`, which reads the TSC plus kernel time data (vvar page) entirely in userspace — NO syscall / ring transition. That drops `clock_gettime` from ~50–80 ns (syscall) to ~15–25 ns.
6. RDTSC/RDTSCP ~7–25 ns → vDSO clock_gettime ~15–25 ns → syscall clock_gettime ~50–80 ns → ACPI PM timer ~300+ ns → HPET ~500+ ns. Only RDTSC or vDSO clock_gettime are acceptable in the hot path.
7. Within a socket TSCs share a clock domain (synced); across sockets they MAY drift, so a timestamp taken on core 0 isn't directly comparable to one on core 4. Modern CPUs sync invariant TSC at reset (verify `constant_tsc`+`nonstop_tsc`); the practical fix is to pin critical threads to a single socket, and use RDTSCP's core ID to detect migration.
8. Three problems: microsecond resolution (HFT needs nanoseconds); subject to NTP step/slew so it can jump backward; even via vDSO it returns `struct timeval` (seconds+µs). Use `clock_gettime(CLOCK_MONOTONIC_RAW)` or RDTSC instead.

## Hardware Performance Counters (perf_event_open)
1. `perf_event_open` is the raw Linux syscall underpinning all of `perf stat`/`record`/`report`. It takes a `perf_event_attr` (what to count) plus pid/cpu/group_fd and returns a file descriptor. `read(fd)` gets the count, `ioctl(fd, ENABLE/DISABLE/RESET)` controls it, `close` stops.
2. Each core's PMU has dedicated counter registers (fixed + programmable) that increment on microarchitectural events (cache miss, branch miss, instruction retired) at hardware speed with zero overhead to the running program. The OS programs them via MSR writes.
3. RDPMC reads a counter directly from userspace in ~20 cycles (requires exclude_kernel/pinned + CR4.PCE). `read()` on the perf fd is a syscall at ~200 cycles. RDPMC is used for the lowest-overhead per-order reads.
4. IPC = instructions retired / CPU cycles — how well the superscalar pipeline is used (IPC < 1 = memory-bound, > 2 = compute-bound). Open two counters (HW_INSTRUCTIONS + HW_CPU_CYCLES) in the SAME group (group_fd) so they're co-scheduled on the PMU; otherwise multiplexing counts them in different windows and the ratio is meaningless.
5. The kernel time-shares (multiplexes) the physical counters — each event counts only a fraction of the time. It tracks `time_enabled` and `time_running`, so you scale: `scaled = raw × (time_enabled / time_running)`. This adds statistical error; avoid it with counter groups, the `pinned` flag, or fewer simultaneous events.
6. It shows branch prediction cost: sorted data has a learnable branch pattern (FFF...TTT → ~1 miss), unsorted is random (~25–50% miss rate), and each miss costs ~15–20 cycles of pipeline flush — a 2–5× slowdown. The `PERF_COUNT_HW_BRANCH_MISSES` counter reveals it. Fix: branchless code.
7. L1-dcache ~4 cycles; LLC ~40 cycles; DRAM ~200 cycles; dTLB miss ~7–100 cycles; branch miss ~15–20 cycles. Each miss type needs a different fix.
8. Open counters once at startup; then per order do `ioctl(RESET)`, `ioctl(ENABLE)`, `process_order()`, `ioctl(DISABLE)`, `read()` — or use RDPMC for ~20-cycle reads. This gives per-trade L1/LLC/branch misses and IPC at negligible cost, catching microarchitectural regressions invisible to the wall clock.

## Dynamic Instrumentation
1. A kprobe saves the first byte of the target instruction and replaces it with INT3 (0xCC). When the CPU hits INT3 it traps to the kernel, which runs the pre_handler, single-steps the original instruction, runs the post_handler, then resumes. Overhead ~100–300 ns; can probe ~90% of kernel functions. (kretprobes swap the stack return address for a trampoline to capture return values.)
2. A uprobe uses the same INT3 mechanism but on a userspace binary's text page (copy-on-write). It's more expensive (~1–2 µs) because each hit requires a user→kernel→handler→user transition. It works on any ELF binary without recompilation.
3. ftrace uses compiler instrumentation: `-pg`/`-mfentry` inserts a call to `__fentry__`/mcount at every function entry, compiled as a NOP when disabled. Enabling patches the NOP to call the tracer — near-zero cost when off, ~10–20 ns when on.
4. `function_graph` is an ftrace tracer that logs both entry AND exit with call depth and per-function duration, producing a call tree with timings. It's the go-to for latency analysis: you can see exactly which function took anomalously long.
5. Tracepoints are STATIC, pre-defined hook points compiled into the kernel (static-key NOP when off) — ~1–5 ns overhead and a STABLE ABI across kernel versions. kprobes are DYNAMIC (any instruction) but ~100–300 ns and FRAGILE (depend on internal layout that changes between versions). Prefer tracepoints for production monitoring, kprobes for ad-hoc debugging.
6. eBPF = JIT-compiled, verified-safe bytecode that attaches to kprobes, tracepoints, uprobes, and perf events. The verifier guarantees termination (no unbounded loops), bounded memory access, and no arbitrary kernel writes — so it's safe to run in production with near-zero overhead. The modern standard.
7. tracepoints (~1–5 ns) < ftrace (~10–20 ns) < kprobes (~100–300 ns) < uprobes (~1–2 µs). Choose the lightest tool that answers the question.
8. Attach at RUNTIME — no restart. Enable `ftrace function_graph` filtered to the suspected path, reproduce the spike, read the trace buffer to see which function took too long. For targeted capture, attach a kprobe/eBPF program to that function to grab arguments/return values into a perf ring buffer. For ongoing monitoring, use eBPF.

## TCP Offloads (TSO/GRO/GSO)
1. TSO (TCP Segmentation Offload): the CPU hands the NIC ONE large "super-segment" (up to 64 KB) plus a template TCP/IP header and MSS hint; the NIC splits it into MSS-sized segments and generates per-segment headers/checksums in hardware. Saves the CPU dozens of header constructions.
2. GRO (Generic Receive Offload): the driver WAITS to coalesce multiple same-flow packets into one large buffer before passing them up the stack. It's the worst for HFT because the batching adds 10–50 µs of VARIABLE delay, and the FIRST packet in each batch (often the price update you need) suffers most.
3. GSO is the software fallback for TSO: the TCP stack keeps ONE large super-segment traversing the whole stack (firewall, routing, qdisc processed once), and segments it into MSS chunks at the LAST moment before the driver. Bother because you defer segmentation while still processing the packet once through the stack.
4. Offloads optimize for THROUGHPUT (higher bulk bandwidth, lower CPU) at the cost of LATENCY and DETERMINISM — exactly the opposite of what HFT wants. HFT cares about first-packet latency, not bulk throughput.
5. Checksum offload is a FIXED-TIME per-packet HW operation (~<100 ns, no batching, no variable-length processing), so it adds minimal, predictable latency. The NIC computes it as data flows through anyway. Most firms keep RX checksum ON (saves CPU); TX is more debatable.
6. `ethtool -k <iface>` (lowercase) shows current offload settings; `ethtool -K <iface>` (uppercase) sets them, e.g. `ethtool -K eth0 tso off gso off gro off lro off`. Note dependencies — disabling scatter-gather may force TSO off; re-verify with `-k`.
7. HFT order messages are small (~50–200 bytes) — smaller than one MSS — so there's nothing to segment. The CPU segmentation cost is negligible on the hot path, making TSO/GSO irrelevant for order traffic.
8. Offload defaults often RESET after a driver reload or system update, silently re-enabling GRO/TSO. Always re-verify with `ethtool -k` after every boot so batching jitter isn't reintroduced.

## XDP Deep Dive
1. An XDP program (eBPF) runs at the NIC driver's receive hook — the earliest point — BEFORE the kernel allocates an sk_buff (saving ~300 ns/packet), so decisions on dropped/redirected packets skip the whole stack.
2. XDP_PASS (continue to the normal kernel stack), XDP_DROP (drop at driver level, 10–20× faster than iptables), XDP_TX (bounce the packet back out the same NIC — hairpin), XDP_REDIRECT (send to another NIC, CPU, or AF_XDP socket), XDP_ABORTED (error case — drop + trace event, never intentional).
3. Native = runs in the driver's NAPI loop pre-sk_buff (~24 Mpps, best software, supports zero-copy AF_XDP). Generic = kernel allocates sk_buff THEN runs XDP (~5 Mpps, defeats the purpose, dev/test only). Offloaded = JIT-compiled onto SmartNIC hardware (~40+ Mpps, no CPU). Native is the production choice for HFT.
4. AF_XDP shares a UMEM (contiguous memory mapped into both kernel and userspace); the NIC DMAs packets directly into UMEM frames. Four ring buffers exchange only frame DESCRIPTORS (addresses), never the packet data — so nothing is copied; the app reads packets in place from the shared UMEM.
5. Fill Ring (user→kernel: "here are empty frames"), RX Ring (kernel→user: "these frames have packets"), TX Ring (user→kernel: "send these"), Completion Ring (kernel→user: "TX done, reuse these").
6. XDP ~2–5 µs, coexists with the kernel stack (tcpdump/tc still work), no dedicated cores, just load an eBPF program. DPDK ~1–2 µs but the NIC is fully bound to userspace (invisible to kernel tools) and burns dedicated poll-mode cores. Pick DPDK for a dedicated market-data feed handler needing the lowest latency; XDP when you need selective fast-path alongside normal networking (~80% of DPDK perf, ~30% of the complexity).
7. BPF maps persist state across XDP invocations. Per-CPU arrays give lock-free counters (each CPU has its own copy — no locking needed). Hash/LRU-hash maps do flow tracking (5-tuple → state) with bounded memory; XSKMAP maps queue→AF_XDP socket; DEVMAP maps index→NIC.
8. eBPF restrictions: bounded program size (verifier instruction limit); only a subset of kernel helpers; no unbounded loops (bounded only on newer kernels); one packet per invocation (no batching); manual header parsing (no kernel protocol dissection); native XDP not supported by all drivers (falls back to slow generic mode).

## NVMe & Storage Performance
1. NVMe uses paired submission (SQ) and completion (CQ) queues, up to 64K queue pairs × 64K entries, ideally one per CPU core. Flow: host writes a command to the SQ tail and rings a DOORBELL register (an MMIO store to the PCIe BAR); the controller DMA-fetches the command, executes the I/O, writes a completion to the CQ, and sends an MSI-X interrupt to that specific core; the host reads the CQ and rings the CQ-head doorbell. Per-core queues = no cross-core locking.
2. NVMe talks directly over PCIe (vs SATA's extra chipset/AHCI hop), has 64K queues × 64K entries (vs SATA's 1 queue × 32 NCQ), gives MSI-X interrupts per core (vs one shared line), ~2500 cycles/IO protocol overhead (vs ~6000), ~1M+ IOPS and ~7 GB/s (vs ~100K IOPS, ~600 MB/s), ~10 µs latency (vs ~100 µs).
3. SPDK (Storage Performance Development Kit) is DPDK for storage: it moves the NVMe driver entirely into userspace, unbinds the device (UIO/VFIO), polls the completion queues instead of using interrupts, and uses hugepages for DMA — ~2 µs/IO vs ~10 µs kernel. Use it on dedicated storage/logging boxes where you can dedicate cores and the device.
4. `fsync()` forces buffered writes to persistent storage — ~10–50 µs on NVMe, ~100–500 µs SATA, ~5–15 ms HDD. Per-trade fsync is unacceptable; HFT batches many entries and fsyncs once per batch (e.g. every 50–100 entries) to amortize the cost, or moves logging off the critical path entirely.
5. O_DIRECT bypasses the page cache — data goes App→disk via DMA (single copy) instead of App→page-cache→disk (double copy). It avoids page-cache pollution and writeback-storm jitter, giving predictable latency; it requires aligned buffers (typically 4 KB). Use it for trade logs and market-data capture (streaming writes not reread soon).
6. SSDs write in pages (4 KB) but erase in blocks (256 KB–1 MB), so overwriting requires read-modify-erase-write — the SSD does MORE physical writes than requested (WAF > 1). This wears NAND faster AND, when garbage collection runs to reclaim blocks, I/O latency spikes from ~10 µs to 1 ms+ — devastating for tail latency. Mitigate with sequential/append-only writes, enterprise SSDs with high overprovisioning, and WAF monitoring.
7. Register ~0.3 ns → L1 ~1 ns → L2 ~3 ns → L3 ~10 ns → DRAM ~100 ns → PMEM/Optane ~300 ns → NVMe SSD ~10 µs → SATA SSD ~100 µs → HDD ~10 ms. Each level is ~3–10× slower; the DRAM→NVMe jump is the biggest cliff.
8. Both use the submission/completion queue pattern with a notification mechanism: NVMe writes commands to the SQ and rings an MMIO doorbell; io_uring writes SQEs to a shared-memory SQ ring and calls `io_uring_enter()` (or uses SQPOLL). Both get parallelism from multiple queue pairs. io_uring was directly inspired by NVMe's design (Jens Axboe cited it).

## Crash Analysis & Debugging
1. A core dump is a snapshot of the crashed process: CPU registers (NT_PRSTATUS), process info, FPU/SSE state, the signal that killed it, plus memory segments (stack, heap, BSS, data, mmap). Enable BEFORE you need it: `ulimit -c unlimited` and set `/proc/sys/kernel/core_pattern` (e.g. `/tmp/core.%e.%p.%t`). Tune `coredump_filter` for huge processes. Analyze with `gdb binary core` → `bt`, `info registers`, `info threads`.
2. `dmesg -T` (kernel ring buffer) — the kernel saw the crash. Look for OOM kills, segfaults (with address + error code), MCE (machine check / hardware error), NMI watchdog hard/soft lockups, and network link-down messages near the crash time.
3. Three bits: bit 0 = 0 no page found / 1 protection violation; bit 1 = 0 read / 1 write; bit 2 = 0 kernel mode / 1 user mode. "error 6" = binary 110 = user-mode WRITE to an unmapped/protected page.
4. `/proc/[pid]/status` (VmRSS, VmSwap, Threads, context switches), `smaps` (per-mapping RSS/PSS/Private_Dirty), `maps`, `io`, `sched`, `fd/`, `limits`. Reading /proc is ZERO overhead — it's passive observation of kernel data structures, not instrumentation of the process — so it's safe in production.
5. PSI (Pressure Stall Information, Linux 4.20+, `/proc/pressure/{cpu,memory,io}`) measures the actual TIME tasks spent stalled waiting for a resource, broken down by resource and by severity (`some` = at least one task stalled, `full` = all stalled). Load average just counts runnable + D-state tasks (load 4 on 4 cores = full but 0 stalls, no resource breakdown). PSI directly reveals contention load average misses.
6. strace/ltrace use `ptrace()`, which injects a SIGSTOP/SIGCONT for EVERY intercepted call — 10–100× slowdown, catastrophic on the hot path. Use eBPF-based tools (bpftrace, perf trace) or ftrace, which run in kernel space with near-zero overhead. Most HFT firms ban strace/ltrace from production.
7. Use live /proc telemetry: poll `/proc/[pid]/status` VmRSS over time — monotonic growth = leak (VmSwap should be 0). Diff consecutive `smaps` snapshots to find which mapping grows (watch Private_Dirty). `pmap -x`. For malloc leaks, briefly `ltrace -e malloc+free -p PID` (not hot path) or, in production, eBPF (`uprobe` on malloc capturing stacks) with near-zero overhead.
8. Not necessarily. VmSize (virtual) includes mmap'd files not yet faulted in, shared libraries, and reserved-but-uncommitted regions. VmRSS (8 GB physical) is what matters. Watch VmSwap (should be 0 — non-zero is bad for HFT) and Private_Dirty. BUT if VmSize grows unboundedly it can signal a virtual leak (mmap without munmap) that eventually exhausts address space even with stable RSS.

## Co-location & Exchange Connectivity
1. Light in fiber travels at ~2/3 of c ≈ 200,000 km/s ≈ ~5 ns per meter. So a 100 m cable-length difference = 500 ns — which decides who gets filled first. That's why firms pay $10–20K/month for a rack in the exchange colo.
2. Fairness. Racks sit at different physical distances from the exchange switch; without equalization a closer firm gets data 10–100 ns earlier. Exchanges mandate all cables be the SAME length (e.g. 30 m), coiling shorter runs to pad — so the edge comes from technology, not physical placement.
3. Cross-connect = a dedicated private fiber straight from the exchange switch to your rack (no intermediate switch) — saves ~100–300 ns by eliminating a hop, ~$500–2000/mo, used by top-tier firms. Shared switch = a common facility switch multiple participants use — cheaper but adds 100–300 ns per hop.
4. FPGAs (on the NIC) parse binary market data (ITCH/SBE) and even generate orders in hardware at wire speed — deterministic, no OS jitter, no cache misses, no GC. Tick-to-trade ~1–5 µs (FPGA) vs ~10–50 µs (software). Downside: HDL (VHDL/Verilog) development takes weeks vs hours for software.
5. FIX is text-based tag=value pairs separated by SOH — human-readable/flexible but slow to parse (~1–10 µs, string scanning), used mostly for order entry/session. ITCH is binary fixed-length messages (read N bytes, decode fixed offsets) — ~100–500 ns, ~10× faster, used by NASDAQ for market data.
6. Both A and B multicast feeds carry identical data with the same sequence numbers. The arbitrator tracks the expected next seq. On each arriving message: seq == expected → accept, deliver, increment; seq < expected → duplicate (already seen on the other line), discard; seq > expected → gap detected (messages lost) → buffer and wait briefly for the other line, then fall back to TCP retransmission or snapshot recovery. Accept whichever line delivers first — speed + reliability.
7. Price-time priority: orders at BETTER prices execute first (higher bid / lower ask); at the SAME price, EARLIER orders execute first (FIFO). This is why latency matters — getting your order in first at a price level means a better queue position and therefore earlier fill.
8. Limit (buy/sell at a specified price or better, rests in the book); Market (execute immediately at best available price); IOC (Immediate-Or-Cancel — fill what you can now, cancel the rest); FOK (Fill-Or-Kill — fill entirely or cancel entirely); GTC (Good-Till-Cancel — rests until filled or explicitly canceled).

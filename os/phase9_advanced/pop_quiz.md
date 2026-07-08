# Pop Quiz — Operating Systems, Phase 9: Advanced

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech virtualization`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Virtualization — `day_69_virtualization.py`
1. Type-1 vs. Type-2 hypervisor — the difference, and give examples of each.
2. Where does KVM fit (why is it a hybrid), and how does it differ architecturally from Xen?
3. What is a VM exit, and why is it expensive? Give a rough cycle/latency cost.
4. What is EPT, and why can a single TLB miss cost up to ~24 memory accesses under it?
5. How do large / huge pages reduce virtualization overhead?
6. What is VPID, and what problem does it solve?
7. What is SR-IOV (PF vs. VF), and why does it beat virtio emulation for latency?
8. Why do HFT firms avoid running trading systems inside VMs? Name the sources of non-determinism.

## eBPF — `day_70_ebpf.py`
1. What is eBPF, and how does it differ from classic (cBPF) packet-filter BPF?
2. Name the three ways eBPF fundamentally differs from a kernel module.
3. What does the eBPF verifier guarantee before a program is loaded?
4. What are BPF maps for?
5. Name the key eBPF program types and a use case for each.
6. What is XDP, and why does it achieve lower latency than the normal kernel network stack?
7. Name the XDP modes (offload / native / generic) and the XDP return actions.
8. eBPF/XDP vs. DPDK/OpenOnload — when would an HFT firm reach for each?

## Security Side Channels — `day_71_side_channels.py`
1. What is a side-channel attack, and why do the mitigations matter specifically for HFT?
2. How does Meltdown work, step by step?
3. What is KPTI, and what is its performance cost?
4. Spectre V1 (bounds-check bypass) — walk the mechanism.
5. Spectre V2 (branch target injection) — the mechanism, and name the mitigations.
6. What is Rowhammer, and how does double-sided hammering exploit it?
7. What is the cache-timing primitive that underlies all these microarchitectural attacks?
8. Why is the probe array laid out with a 4096-byte stride between entries?

## Modern Kernel Features — `day_72_modern_kernel.py`
1. cgroups v1 vs. v2 — what problem did the unified hierarchy solve?
2. What was the cgroups v2 "no internal process" constraint, and what relaxed it?
3. What is PSI, and why is it superior to CPU utilization for capacity planning?
4. PSI "some" vs. "full" — what does each mean?
5. How would you use cgroups v2 to isolate an HFT trading engine from other workloads?
6. What is memory tiering (CXL / NUMA extensions)? Name the tiers and rough latencies.
7. What are PSI triggers, and why use them instead of polling?
8. Name the key cgroups v2 control files for CPU, memory, and I/O.

## HFT System Architecture — `day_73_hft_architecture.py`
1. What single goal does the entire HFT OS stack (scheduling, memory, NUMA, huge pages, IPC) serve?
2. Walk the pipeline from photon (packet at NIC) to fill (order sent) — name the stages.
3. What connects the stages, and why not locks or OS pipes?
4. Walk the tick-to-trade latency budget with rough per-stage numbers.
5. Why SPSC ring buffers instead of a mutex-protected queue? Give three reasons.
6. Describe the SPSC ring buffer: full/empty conditions and the false-sharing fix.
7. What is the Disruptor (LMAX) pattern, and what is shared-nothing-per-instrument?
8. What is the startup sequence for a hot-path trading process?
9. How do you achieve deterministic replay of the trading system?

## Containers & Isolation — `day_74_containers.py`
1. What are Linux namespaces, and name the main types.
2. Which three syscalls manipulate namespace membership, and what does each do?
3. What is seccomp, and what are its two modes?
4. What is a seccomp BPF filter, and what actions can it return?
5. What are Linux capabilities, and why are they better than the root/UID-0 model?
6. Which capabilities does an HFT container typically need, and why?
7. What is OverlayFS, and how does copy-on-write work in it?
8. Walk the container runtime stack from CLI down to the kernel.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Virtualization
1. Type-1 (bare metal) runs directly on hardware with no host OS underneath — the
   hypervisor IS the OS layer (KVM, Xen, VMware ESXi, Hyper-V). Type-2 (hosted)
   runs as an application on a conventional host OS (VirtualBox, VMware
   Workstation, Parallels, QEMU without KVM), adding an extra layer every
   privileged guest operation must traverse.
2. KVM turns the Linux kernel itself into a Type-1 hypervisor by loading `kvm.ko`;
   each VM is a normal Linux process (QEMU) that enters guest mode (VMX non-root)
   via ioctls on `/dev/kvm`, and Linux's CFS scheduler manages vCPU threads like
   ordinary threads. Xen uses a microkernel: a thin hypervisor owns the hardware
   and a privileged VM (Dom0) handles device I/O for unprivileged guests (DomU)
   via split frontend/backend drivers. KVM inherits all Linux kernel improvements;
   Xen's advantage is a smaller hypervisor TCB (stronger isolation).
3. A VM exit is a transition from guest (VMX non-root) to hypervisor (root) that
   happens when the guest does something the hypervisor must handle (I/O port
   access, MSR read/write, CPUID, control-register writes, EPT violation, external
   interrupt, HLT). The CPU saves full guest state to the VMCS, loads host state,
   and jumps to the exit handler — ~1000-3000 cycles (~0.5-1.5 us at 2 GHz).
4. EPT (Extended Page Tables; NPT on AMD) is a second level of hardware page tables
   mapping Guest-Physical → Host-Physical, so the guest manages its own GVA→GPA
   tables and the hypervisor manages GPA→HPA — no shadow page tables. Cost: a TLB
   miss now walks BOTH sets. A 4-level guest walk where each guest PTE lookup must
   itself be translated through a 4-level EPT walk = up to ~24 memory accesses
   worst case.
5. Fewer page-table levels and fewer TLB entries. With 2MB pages the guest walk
   drops to 3 levels and the EPT walk to 3 levels per guest level (~12 accesses
   worst case vs. 24); 1GB pages drop it further. More importantly, each TLB entry
   covers far more memory, slashing the TLB miss rate. HFT pre-allocates and pins
   huge pages (hugetlbfs) to cut both EPT walk cost and page faults.
6. VPID (Virtual Processor Identifier) tags TLB entries with a per-vCPU ID. Without
   it, every VM entry/exit flushes the TLB because guest and host use different
   address spaces; with it the TLB survives transitions. Essential for latency —
   TLB flushes are devastating.
7. SR-IOV lets one physical NIC present as many virtual NICs. The PF (Physical
   Function) is the full PCIe function managed by the host that creates/manages VFs
   (Virtual Functions); each VF is assigned directly to a VM via VFIO passthrough.
   That gives the guest near-direct hardware access, avoiding the VM exits and host
   kernel context switches of virtio/e1000 emulation — dropping per-packet latency
   from ~20-50 us to near bare-metal.
8. VMs add non-deterministic latency from: (1) VM exits on privileged instructions
   (~1-5 us each), (2) EPT violations / nested page-table walks (~100-200 ns per
   TLB miss), (3) interrupt virtualization — physical interrupts must be injected
   into the guest, delaying NIC/market-data handling, and (4) shared resources —
   the hypervisor schedules vCPUs, so a noisy-neighbor VM steals cycles. Most firms
   run bare-metal Linux with kernel bypass (DPDK/ef_vi) to remove every layer.

## eBPF
1. eBPF is an in-kernel virtual machine that runs safe, verified programs at kernel
   speed. Classic BPF (1992) was a tiny packet filter: 2 registers, 32-bit,
   read-only packet access, only used for filtering (tcpdump). eBPF (Linux 3.15,
   2014) has 11 64-bit registers, 100+ instructions, function/tail calls, access to
   kernel data structures (not just packets), many program types, in-kernel maps,
   and JIT compilation to native code.
2. (1) Safety — eBPF is verified before loading (proven to terminate, no invalid
   memory access, can't crash the kernel); a kernel module bug can panic the
   kernel. (2) Sandboxing — eBPF can only call approved helper functions, not
   arbitrary kernel functions, with a 512-byte stack limit. (3) Hot-loading — eBPF
   programs load/unload at runtime with no reboot or recompile, so you can add
   observability to a live trading system with zero downtime.
3. That the program terminates (no infinite loops), never accesses invalid or
   out-of-bounds memory, has a bounded stack, and only calls permitted helpers — so
   it cannot crash or hang the kernel.
4. BPF maps are in-kernel key/value data structures used for state and for
   communication between the eBPF program (kernel side) and the userspace program
   (which reads/writes them via the `bpf()` syscall) — e.g., counters, histograms,
   config, or a perf/ring buffer for streaming events to userspace.
5. `SOCKET_FILTER` (classic packet filtering — tcpdump), `KPROBE` (dynamic tracing
   of any kernel function entry/exit), `TRACEPOINT` (stable static trace points),
   `XDP` (ultra-fast packet processing at the NIC driver — HFT-critical),
   `SCHED_CLS`/tc (packet shaping, rate limiting), `CGROUP_SKB` (per-container
   network policy — Kubernetes), `PERF_EVENT` (CPU profiling), `LSM` (custom
   security policy).
6. XDP (eXpress Data Path) runs an eBPF program at the earliest point in the
   receive path — in the NIC driver, BEFORE the kernel allocates an `sk_buff`. That
   skips sk_buff allocation (~240 bytes/packet), the whole network stack (routing,
   netfilter), and works zero-copy directly on the DMA buffer, with NAPI batching.
   Market-data packets in ~2-5 us vs. ~10-20+ us through the full stack.
7. Modes: `XDP_OFFLOAD` (runs on SmartNIC hardware — fastest, no CPU), `XDP_NATIVE`
   (in the NIC driver before sk_buff — very fast), `XDP_GENERIC` (after sk_buff —
   fallback for drivers without XDP support). Actions: `XDP_DROP` (drop at NIC —
   DDoS mitigation), `XDP_PASS` (into the normal stack), `XDP_TX` (bounce back out
   the same NIC), `XDP_REDIRECT` (to another NIC/CPU), `XDP_ABORTED` (error, drop +
   log).
8. DPDK/OpenOnload = full kernel bypass, sub-microsecond, but needs dedicated NICs,
   polling cores, and complex userspace networking — used on the absolute hot
   (order) path. eBPF/XDP stays in the kernel but before the stack, single-digit
   microseconds, needs no dedicated polling core, coexists with normal networking,
   and deploys without restart — used for auxiliary paths (market-data fan-out,
   risk monitoring, drop-copy) and to observe DPDK systems without perturbing them.

## Security Side Channels
1. A side-channel attack extracts secrets not from the intended interface but from
   the physical implementation — timing, power, EM emissions, or microarchitectural
   state (cache). It matters for HFT because the post-Meltdown/Spectre mitigations
   carry a direct performance cost (5-30% on syscall-heavy workloads), so you must
   know exactly what you're paying for and when it's safe to disable.
2. (1) The CPU speculatively reads a kernel address user code can't access — the
   permission check runs in parallel but the read is already issued to the cache.
   (2) Before the fault is raised, speculative instructions use the leaked byte as
   an index into a probe array, loading one cache line. (3) The CPU detects the
   fault and rolls back architectural state — but the CACHE state is not rolled
   back. (4) The attacker times accesses across the probe array; the one fast
   (cached) line reveals the leaked byte value.
3. KPTI (Kernel Page Table Isolation) unmaps kernel pages while running in user
   mode — the kernel gets its own page table, so speculative reads of kernel
   addresses have nothing mapped to leak. Cost: every syscall/interrupt must switch
   CR3 (page-table base) and flush TLB entries, adding ~0.5-5 us per syscall —
   5-30% on syscall-heavy workloads, ~15% on I/O-heavy, ~0% on compute-bound.
4. Victim code: `if (x < array1_size) y = array2[array1[x] * 256]`. The attacker
   (1) trains the branch predictor to "taken" by calling with valid `x`, (2)
   flushes `array1_size` from cache so the bounds check is slow to resolve (long
   speculation window), (3) calls with an out-of-bounds `x` pointing at a secret,
   (4) the CPU speculates "taken", reads the secret byte, and touches
   `array2[secret*256]`, tainting the cache; (5) the branch resolves and rolls
   back, but (6) probing `array2` reveals which line is cached = the secret byte.
5. V2 poisons the Branch Target Buffer: the attacker trains the BTB (in their own
   address space, at matching addresses) so an indirect branch in the victim
   speculatively jumps to an attacker-chosen gadget that leaks data via the cache.
   Mitigations: retpoline (replace indirect jumps with a return-based sequence the
   predictor can't usefully predict, ~5-10%), IBRS (microcode restricting branch
   prediction across privilege boundaries, ~2-8%), IBPB (flush predictor state on
   context switch, ~1-5%), STIBP (stop a sibling hyperthread from poisoning the
   predictor, ~5-10% with SMT).
6. Rowhammer is a DRAM physics attack: cells are so dense that rapidly, repeatedly
   activating one row causes electrical interference that flips bits in adjacent
   rows. Double-sided hammering maps large contiguous memory, identifies two
   aggressor rows in the same bank on either side of a victim row (N and N+2 around
   N+1), and hammers both while bypassing cache (clflush) until the victim row's
   capacitors leak and a bit flips. Exploits: flip a PTE bit for kernel write
   access, an opcode bit, or an RSA key bit.
7. Cache timing: the ability to measure whether data is in cache (fast, ~4 ns) or
   main memory (slow, ~100+ ns). That timing difference is the covert channel that
   turns speculative/microarchitectural state into observable bits for Meltdown,
   Spectre, and cache attacks (Flush+Reload, Prime+Probe).
8. Each probe entry sits a full page (4096 bytes) apart so that the hardware
   prefetcher — which prefetches nearby cache lines — doesn't accidentally load
   neighboring entries and pollute the timing signal. One page per entry keeps each
   line's cached/uncached state independent so the probe reads a clean value.

## Modern Kernel Features
1. In v1, each controller (cpu, memory, blkio, …) had its own independent
   hierarchy, so a process could be in `cpu/groupA` but `memory/groupB` —
   inconsistent, race-prone, and impossible for cross-controller decisions (e.g.,
   an OOM killer weighing both memory and CPU priority). v2 uses ONE unified
   hierarchy: a process is in exactly one cgroup and ALL controllers apply there.
   That consistency also enables PSI per-cgroup.
2. Originally a cgroup with children could not directly contain processes —
   processes could only live in LEAF cgroups — to keep resource distribution clean.
   Kernel 6.x relaxed this with "threaded" cgroups.
3. PSI (Pressure Stall Information) measures the fraction of time tasks are STALLED
   waiting for a resource (CPU, memory, I/O), not just how busy the resource is.
   A CPU at 80% could be zero-contention (tasks just working) or severe contention
   (tasks queued) — utilization can't tell them apart. PSI directly measures the
   user-visible impact (stall time), so even 1% "some" CPU pressure on the trading
   cgroup means an order was delayed — a p99 spike to investigate. It's also
   per-cgroup.
4. "some" = the % of time at least ONE task is stalled waiting for the resource;
   "full" = the % of time ALL tasks are stalled (complete halt). Both are reported
   as avg10/avg60/avg300 EWMAs plus a cumulative total (microseconds).
5. Put the trading engine in a dedicated cgroup with (1) `cpu.max` guaranteeing
   bandwidth or cpuset-pinned cores, (2) `memory.max` high enough to never OOM but
   capping runaway allocation, and (3) `io.latency` prioritizing its disk I/O. Put
   non-critical workloads (monitoring, log shipping, batch analytics) in a separate
   cgroup with lower limits, so a misbehaving batch job can't steal CPU/memory/I/O
   from the latency-sensitive path. Monitor the trading cgroup's PSI — any non-zero
   "some" pressure signals contention.
6. Servers now have heterogeneous memory managed as tiers, and the kernel can
   demote cold pages to slower tiers / promote hot ones: Tier 0 HBM (on-package,
   fastest), Tier 1 local DRAM (~80-100 ns), Tier 2 remote/cross-NUMA DRAM
   (~120-200 ns), Tier 3 CXL-attached memory (~200-400 ns), Tier 4 persistent
   memory / PMEM (~300-500 ns), Tier 5 NVMe block storage (~10,000 ns+).
7. PSI triggers are poll()-able notifications you register by writing a level,
   threshold, and window to the pressure file (e.g., `echo "some 150000 1000000" >
   /proc/pressure/memory` = notify when "some" memory pressure exceeds 150 ms per
   1 s window). They let you react to contention event-driven instead of constantly
   polling the files.
8. CPU: `cpu.max` (bandwidth quota/period). Memory: `memory.max` (hard cap),
   `memory.current` (usage). I/O: `io.max` (bandwidth limit), `io.latency` (latency
   target), `io.cost.qos` (cost-model QoS). Plus per-resource `cpu.pressure` /
   `memory.pressure` / `io.pressure` (PSI) and `cgroup.procs` (member PIDs).

## HFT System Architecture
1. One goal: minimize the time from "market data arrives at the NIC" to "order
   leaves the NIC" (tick-to-trade). Every OS technique — scheduling, memory, NUMA,
   huge pages, CPU pinning, lock-free IPC — exists to shave that latency and make
   it deterministic.
2. NIC/kernel-bypass input → packet parser (Ethernet/IP/UDP → market-data protocol
   like ITCH/PITCH/MDP3) → order book (maintain L3 book per instrument) → strategy
   engine (fair value, decide to quote/aggress) → risk manager (position/rate/
   price-band checks, kill switch) → order sender/gateway (serialize to FIX/OUCH/
   BOE, transmit). Each stage is a thread/process pinned to its own core.
3. SPSC (single-producer/single-consumer) lock-free ring buffers in shared memory
   between stages. Not locks: a mutex is ~25 ns uncontended but ~100 ns+ contended
   with priority-inversion and convoying risk, vs. ~5-10 ns for SPSC. Not OS
   pipes/sockets: a pipe costs a ~1 us kernel transition vs. ~10 ns pure-userspace
   ring buffer — ~100x slower.
4. Roughly: receiver detects packet ~100 ns → parse headers/protocol ~50 ns → order
   book update + top-of-book check ~100 ns → strategy model eval ~200 ns → risk
   checks ~50 ns → serialize + transmit via bypass ~100 ns. Total ~650 ns
   tick-to-trade.
5. (1) Latency — SPSC needs only atomic stores with release/acquire (~5 ns) vs. a
   futex syscall under contention (~100 ns+). (2) Determinism — SPSC has bounded,
   predictable latency; mutexes can cause priority inversion and unbounded
   blocking. (3) No syscalls — staying in userspace avoids context switches, TLB
   flushes, and cache pollution from kernel code.
6. A power-of-2-sized array with a `read_idx` and `write_idx`. Producer writes at
   write_idx and advances it (atomic store); consumer reads at read_idx and
   advances it. Empty: `write_idx == read_idx`. Full: `(write_idx + 1) % capacity
   == read_idx`. No CAS is needed (single producer, single consumer). Cache-line
   pad between the two indices so producer and consumer don't share a cache line
   (false sharing).
7. Disruptor (LMAX): a single writer publishes monotonically increasing sequence
   numbers into a ring buffer; multiple consumers each track their own read position
   with no locks, cache-line padded, and consumers can depend on each other ("don't
   read past what Risk validated"). Shared-nothing-per-instrument: each instrument
   gets its own order book / strategy / risk state, partitioned by instrument hash
   across cores, so there's zero contention between instruments.
8. (1) Allocate huge pages (hugetlbfs or `MAP_HUGETLB`), (2) pin threads to
   isolated cores (`sched_setaffinity`), (3) lock all memory (`mlockall`), (4)
   pre-fault all pages (memset), (5) set `SCHED_FIFO` priority, (6) move IRQs off
   the hot cores (IRQ affinity), (7) connect to the exchange and subscribe to
   market data, (8) enter the hot loop (spin, never sleep). All allocation happens
   at startup — zero allocations in the hot path.
9. Make the strategy engine a pure function: given the same sequence of market-data
   inputs it produces the same orders. Log every input (and any nondeterministic
   source) in order, then feed the identical sequence back through the same engine
   to reproduce the exact orders for backtesting/debugging.

## Containers & Isolation
1. Namespaces are the kernel primitive behind containers: each isolates one
   category of system resources so processes inside see their own private copy. The
   main types (8 as of 5.6+): PID (process IDs — init is PID 1), NET (interfaces/
   routes/iptables), MNT (mount points), UTS (hostname), IPC (SysV IPC / POSIX msg
   queues), USER (uid/gid mappings — unprivileged containers), CGROUP (cgroup root),
   TIME (boot/monotonic clocks).
2. `clone()` — create a child process in new namespaces (e.g., `CLONE_NEWPID |
   CLONE_NEWNET`). `unshare()` — move the current process into a new namespace
   (e.g., `CLONE_NEWUTS`). `setns()` — join an existing namespace via an fd from
   `/proc/[pid]/ns/*`.
3. seccomp (secure computing mode) restricts which syscalls a process may make.
   Two modes: STRICT (only read, write, _exit, sigreturn allowed; anything else =
   SIGKILL) and FILTER (a BPF program inspects each syscall and decides ALLOW,
   KILL, TRAP, ERRNO, TRACE, or LOG).
4. A BPF program attached via `prctl(PR_SET_SECCOMP)` / `seccomp(SECCOMP_SET_MODE_
   FILTER)` that inspects each syscall's number, architecture, and arguments, then
   returns an action: ALLOW (run normally), ERRNO (fail with -EPERM without
   running), KILL (SIGKILL), TRAP (SIGSYS to a handler), or LOG (audit). Docker's
   default profile blocks ~44 of 330+ syscalls (mount, reboot, kexec_load, module
   ops, ptrace, etc.).
5. Capabilities split root's all-or-nothing power into ~40 distinct privileges so a
   process gets only what it needs instead of full UID-0. Examples:
   CAP_NET_BIND_SERVICE (bind ports <1024), CAP_NET_RAW (raw sockets),
   CAP_SYS_NICE (real-time scheduling), CAP_IPC_LOCK (mlock), CAP_SYS_RAWIO
   (direct port I/O), CAP_SYS_ADMIN (mount, etc.). Each process has effective,
   permitted, inheritable, bounding, and ambient sets.
6. CAP_SYS_NICE (set SCHED_FIFO / real-time priority), CAP_IPC_LOCK (`mlockall` to
   prevent page faults), CAP_NET_RAW (raw sockets for kernel bypass),
   CAP_NET_BIND_SERVICE (bind privileged ports), and CAP_SYS_RAWIO (direct NIC
   register / hardware access). Everything else is dropped.
7. OverlayFS merges a read-only "lower" layer (the shared base image, possibly many
   stacked layers) with a writable "upper" layer, presenting a unified view.
   Copy-on-write: reading a file from lower is zero-copy; the first write to a lower
   file copies it up to the writable upper layer, and deletes create "whiteout"
   files in upper. This lets many containers share one base image efficiently.
8. Docker CLI / Podman / nerdctl (user interface) → containerd / CRI-O (container
   manager) → runc / crun / kata-containers (OCI runtime that does the heavy
   lifting) → the Linux kernel providing namespaces + cgroups + seccomp for the
   actual isolation.

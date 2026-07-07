# Recall — Phase 9: Advanced

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase9_advanced`.

## Day 69 — Virtualization
- Q: Why do HFT firms avoid running trading systems inside VMs? Name the latency sources.
  A: VM exits — a privileged guest instruction traps to the hypervisor (~0.5-1.5us
     each); EPT/nested-page-table walks add overhead per TLB miss; interrupt
     virtualization injects physical IRQs into the guest, delaying the market-data path;
     and shared-resource scheduling lets a noisy-neighbor VM steal vCPU cycles. Bare
     metal + kernel bypass removes all of it.
- Q: What is a VM exit and why is it expensive?
  A: It's a transition from guest (VMX non-root) to hypervisor (root) triggered when the
     guest does something the hypervisor must handle — I/O port access, MSR read/write,
     CPUID, EPT violation, external interrupt, HLT. The CPU saves full guest state to the
     VMCS, loads host state, and jumps to the exit handler: ~1000-3000 cycles.
- Q: Why do EPT (nested page tables) make TLB misses so costly, and how do huge pages help?
  A: With EPT, a TLB miss walks both the guest page tables (GVA->GPA) and the EPT
     (GPA->HPA), and each guest PTE lookup must itself walk the EPT — up to ~24 memory
     accesses with 4KB pages. 2MB pages cut both walks by a level (~12 accesses) and need
     far fewer TLB entries; 1GB cuts further. Pinned hugepages avoid both EPT overhead
     and page faults.
- Q: How does SR-IOV give a VM near-native NIC latency, and what does VPID contribute?
  A: SR-IOV presents one physical NIC as many Virtual Functions, each assigned straight to
     a VM via VFIO passthrough — the guest talks to hardware directly, skipping virtio
     emulation and its VM exits (~1-2us vs ~20-50us). VPID tags TLB entries per-vCPU so
     the TLB isn't flushed on every VM entry/exit — critical, since flushes are
     devastating for latency.

## Day 70 — eBPF
- Q: What makes eBPF fundamentally safer than a kernel module?
  A: A verifier proves each program terminates (no infinite loops), never accesses invalid
     memory, and can't crash the kernel — a module has no such guarantee. Programs are
     sandboxed to approved helper functions and a 512-byte stack, and can be hot-loaded
     and unloaded at runtime with no reboot, so you can add observability to a live
     trading system with zero downtime.
- Q: Why is XDP faster than the normal kernel network path for packet processing?
  A: XDP runs the eBPF program in the NIC driver, BEFORE the kernel allocates an sk_buff.
     That skips the ~240-byte sk_buff allocation/metadata/refcounting, skips the whole
     stack traversal (routing, netfilter), works zero-copy directly on the DMA buffer, and
     amortizes interrupt cost via NAPI batching — ~2-5us vs 10-20+us.
- Q: When would an HFT firm reach for eBPF/XDP instead of DPDK, and vice versa?
  A: DPDK for the absolute hot path (order entry, market data) — sub-microsecond but needs
     dedicated NICs, polling cores, and its own userspace stack. eBPF/XDP for auxiliary
     paths — single-digit microseconds, no dedicated cores, coexists with normal kernel
     networking, deployable without restart. Firms even use eBPF as the monitoring plane
     for DPDK systems: observe without perturbing.
- Q: Name the XDP return actions and what each does.
  A: XDP_DROP (drop at the NIC — DDoS mitigation), XDP_PASS (hand to the normal stack),
     XDP_TX (bounce back out the same NIC — hairpin), XDP_REDIRECT (send to another NIC or
     CPU, or an AF_XDP socket), XDP_ABORTED (error — drop and log).

## Day 71 — Security Side Channels
- Q: How does Meltdown leak kernel memory, and why does the fault not save you?
  A: Out-of-order execution speculatively reads a kernel byte and uses it as an index into
     a probe array before the permission check raises the fault. The CPU rolls back
     architectural state on the fault — but NOT the cache state. The attacker then times
     accesses across the probe array; the fast (cached) line reveals the leaked byte.
- Q: What does KPTI cost, and which workloads feel it most?
  A: KPTI unmaps kernel pages while in user mode, so every syscall must switch CR3 and
     flush TLB entries — adding ~0.5-5us per syscall. Syscall-heavy and I/O-intensive
     workloads regress 5-30% (~15% for I/O), while compute-bound code with no syscalls is
     near 0%. This directly taxes HFT's syscall paths.
- Q: How does Spectre v1 differ from Meltdown, and what's the mitigation flavor?
  A: Spectre v1 (bounds-check bypass) trains the branch predictor to speculate past a
     bounds check, so the CPU speculatively reads out-of-bounds and leaks it via a cache
     side effect — it abuses branch prediction, not a permission bypass, and hits nearly
     all CPUs. Mitigations target speculation: retpolines for indirect branches, IBRS/IBPB/
     STIBP microcode barriers — each costing a few percent on branch/context-switch-heavy code.
- Q: What is Rowhammer, physically, and what can it corrupt?
  A: DRAM is dense enough that rapidly hammering one row electrically disturbs adjacent
     rows, draining capacitors until bits flip in a victim row you never wrote. Double-sided
     Rowhammer hammers rows N and N+2 to flip N+1. It can flip a page-table entry (gain
     kernel write access), an opcode, or an RSA key bit. Mitigations: ECC and TRR (the
     latter broken by TRRespass).

## Day 72 — Modern Kernel Features
- Q: What problem did cgroups v2's unified hierarchy solve over v1?
  A: In v1 each controller had its own hierarchy, so a process could be in cpu/groupA but
     memory/groupB — cross-controller decisions (e.g. the OOM killer weighing memory and
     CPU priority together) were inconsistent or impossible. v2 uses one tree: a process is
     in exactly one cgroup and all controllers apply there, which also enables per-cgroup PSI.
- Q: What does PSI measure that CPU utilization can't, and why does HFT care?
  A: PSI measures STALL time — the fraction of time tasks are blocked waiting for a resource
     — reported as "some" (≥1 task stalled) and "full" (all stalled). 80% CPU could be zero
     contention or severe queuing; utilization can't tell you, PSI can. For HFT, even 1%
     "some" pressure on the trading cgroup means an order was delayed — a p99 spike to chase.
     PSI is also per-cgroup, so you can separate trading pressure from batch pressure.
- Q: How would you use cgroups v2 to protect a trading engine on shared hardware?
  A: Give the engine a dedicated cgroup: cpu.max (or cpuset pinning) to guarantee bandwidth,
     memory.max high enough to never OOM but capping runaway allocation, io.latency to
     prioritize its disk I/O. Put monitoring, log shipping, and batch analytics in a separate
     lower-limit cgroup, and watch the trading cgroup's PSI — any non-zero "some" pressure
     signals contention.
- Q: Why is PSI's "full" vs "some" distinction useful for capacity planning?
  A: "some" rising toward a threshold (say 20%) is an early warning that tasks are starting to
     wait — you can shed load or add capacity before it degrades — while "full" means every
     task is stalled (complete starvation). Together they let you act on user-visible impact
     before a naive utilization number would even look alarming.

## Day 73 — HFT System Architecture
- Q: Walk the tick-to-trade pipeline and its stages.
  A: NIC/kernel-bypass input -> packet parser (Ethernet/IP/UDP -> exchange protocol like
     ITCH/PITCH/MDP3 into a normalized struct) -> order book (L3 book per instrument) ->
     strategy engine (fair value, quotes, aggress decision) -> risk manager (position/rate/
     price-band checks) -> order sender (serialize to FIX/OUCH/BOE, transmit). Each stage is a
     thread pinned to its own core, linked by SPSC ring buffers; ~650ns total.
- Q: Why SPSC ring buffers between stages instead of mutex queues or OS pipes?
  A: Latency: SPSC is ~5-10ns (atomic store, release/acquire) vs ~100ns+ for a contended
     futex/mutex and ~1us for a pipe's kernel transition. Determinism: bounded latency, no
     priority inversion or convoying. And staying in userspace means no syscalls, context
     switches, TLB flushes, or cache pollution from kernel code.
- Q: What is the startup sequence that makes the hot loop allocation-free and jitter-free?
  A: Allocate huge pages (hugetlbfs/MAP_HUGETLB), pin threads to isolated cores, mlockall to
     lock memory, pre-fault all pages (memset), set SCHED_FIFO priority, steer IRQs off the hot
     cores, connect and subscribe to market data — then enter a spin loop that never sleeps.
     All memory is allocated up front; zero allocations occur in the hot path.
- Q: What is the shared-nothing-per-instrument pattern and why use it?
  A: Each instrument gets its own order book, strategy, and risk state, partitioned by
     instrument hash across cores. There's zero contention between instruments — no shared
     mutable state to lock — so cores scale independently and stay cache-local.

## Day 74 — Containers & Isolation
- Q: What kernel primitive underlies containers, and what does each key namespace isolate?
  A: Namespaces — each isolates a resource category so processes see a private copy: PID
     (process IDs, own init=1), NET (interfaces/routes/iptables), MNT (filesystem tree), UTS
     (hostname), IPC (SysV IPC/message queues), USER (UID/GID mappings), CGROUP (cgroup root),
     TIME (boot/monotonic clocks). clone/unshare/setns manipulate membership via the
     task_struct's nsproxy.
- Q: What does seccomp do, and which syscalls must an HFT trading engine keep allowed?
  A: seccomp restricts which syscalls a process may make (STRICT mode, or a BPF filter that
     returns ALLOW/ERRNO/KILL/TRAP/LOG per call) — defense in depth even after code execution.
     An HFT allowlist must keep clock_gettime/gettimeofday (timestamping), read/write/recvmsg/
     sendmsg (I/O), epoll_wait/poll, mmap/mprotect/munmap, futex, and sched_setaffinity (CPU
     pinning), blocking the rest.
- Q: Why split root into capabilities, and which does an HFT container need?
  A: Traditional root (UID 0) can do everything — too coarse; capabilities carve it into ~40
     grants so a container gets only what it needs. HFT typically needs CAP_SYS_NICE (SCHED_FIFO/
     RT priority), CAP_IPC_LOCK (mlockall), CAP_NET_RAW (raw sockets for bypass),
     CAP_NET_BIND_SERVICE (privileged ports), and CAP_SYS_RAWIO (direct NIC register access).
- Q: How does OverlayFS present a container's root, and what is copy-on-write here?
  A: It merges a read-only lower layer (the shared base image, itself stacked layers) with a
     writable upper layer into one view. Reads from lower are zero-copy; the first write to a
     file copies it up to the upper layer (copy-on-write); deletes create "whiteout" markers in
     upper. This lets many containers share one base image efficiently.

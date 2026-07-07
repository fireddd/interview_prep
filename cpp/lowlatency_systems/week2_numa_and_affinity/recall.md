# Recall — Low-Latency Week 2: NUMA and Affinity

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/lowlatency_systems/week2_numa_and_affinity`.

## Day 04 — NUMA: Nodes, First-Touch, Local vs Remote
- Q: What physically makes a remote NUMA access slower than a local one, and by how much?
  A: A 2-socket server is really two computers sharing an address space; each
     socket has its own memory controller and DIMMs. A local load hits that
     socket's DRAM (~80-100ns); a remote load crosses the inter-socket link (Intel
     UPI / AMD Infinity Fabric) at ~130-200ns — typically 1.4-2x worse, and worse
     under contention because the link saturates before local bandwidth does.

- Q: What is the first-touch rule and why does malloc NOT decide placement?
  A: Linux allocates virtual address space at malloc/mmap time but gives a 4KB
     page physical memory only when it is first WRITTEN — on the NUMA node of the
     CPU that did the writing. So placement is decided by whoever touches first,
     not by the allocator.

- Q: What is the worker-first-touch initialization idiom, and what breaks without it?
  A: Pin each worker first, then let EACH worker first-touch and initialize ITS
     OWN partition, so every worker's data lands on its own node. The anti-pattern
     — the main thread memsets the whole buffer at startup then hands partitions to
     workers pinned across sockets — puts all pages on the main thread's node, so
     half the workers pay a remote tax for the entire run.

- Q: How do you MEASURE local vs remote latency, and what tools place memory on a chosen node?
  A: A dependent pointer chase over a DRAM-sized working set (Sattolo shuffle → one
     full cycle), so each load feeds the next and latency can't hide behind
     prefetch or out-of-order. Run it with CPU and memory on the same node, then
     split. Tools: `numactl --cpunodebind/--membind/--interleave` for whole
     processes; libnuma (numa_alloc_onnode, numa_run_on_node, mbind, move_pages)
     for surgical placement.

- Q: When do you want numactl --interleave?
  A: When a large shared structure is accessed by threads on all nodes: interleave
     round-robins pages across nodes, trading best-case local latency for
     aggregate bandwidth and predictability, avoiding one node's controller
     becoming a hotspot.

## Day 05 — Thread Affinity: Pinning, QoS, Line Ping-Pong
- Q: How do you hard-pin a thread on Linux, and how do you PROVE it worked?
  A: Build a cpu_set_t with a single CPU bit and call pthread_setaffinity_np (or
     sched_setaffinity) — a single-bit mask means the kernel may only run the
     thread there. Prove it two ways: pthread_getaffinity_np returns the same
     one-CPU mask, and sched_getcpu() returns that core. Production adds isolcpus +
     nohz_full + IRQ affinity steering to make the core private.

- Q: Why does pinning reduce tail-latency JITTER, not just average latency?
  A: The scheduler's default is to migrate threads freely; every migration throws
     away the L1/L2 the thread warmed, restarts branch-predictor history, and (on
     NUMA) can strand it a socket away from its first-touched memory. Pinning
     forbids migration, so there are no cold-cache refills mid-burst and no
     scheduler-quantum surprises — the p99 collapses toward the p50.

- Q: Can you pin threads on Apple Silicon macOS, and what do you get instead?
  A: No — arm64 Darwin has no thread-to-core affinity API (Mach
     THREAD_AFFINITY_POLICY is unsupported; the kernel owns P-core/E-core
     placement for power). Instead you get QoS classes (USER_INTERACTIVE > ... >
     BACKGROUND) that bias which core TYPE you run on and are settable AND
     readable, so the round-trip is assertable. QoS is an arbitration rule under
     contention, not pinning and not a speed knob on an idle box.

- Q: What does a single cache-line handoff between cores cost, and how is it measured?
  A: Tens of ns same-die (100ns+ cross-socket). Measure with a ping-pong: two
     threads alternately increment one shared atomic (A on even, B on odd), so
     every op forces the line to migrate core-to-core (M state moves) — compared
     against the identical protocol on ONE thread with zero coherence traffic. The
     gap is the physical unit cost behind false sharing and every cross-core queue op.

- Q: What placement rules of thumb follow from the ping-pong cost?
  A: Communicating pair → same socket (share L3, avoid the cross-socket 2-4x tax);
     independent writers → separate cache lines (alignas(64) /
     hardware_destructive_interference_size to kill false sharing); a thread and
     its data → same node (day 04's first-touch). This is why shared-nothing
     designs pin communicating stage pairs onto the same socket.

# Firm-attributed questions — quant and HFT

## How to read this

Every question below is labelled **Tier A** or **Tier B**. Tier A means I found the question in a public, self-reported source (Glassdoor, Blind, GeeksforGeeks interview experiences, Medium write-ups, a firm's own site) and the URL is inline next to it. Tier B means no public report was found and the question is *representative of that firm's published focus areas* — its job specs, engineering blog, conference talks — **not a reported question**. No firm publishes its interview questions; Glassdoor/Blind reports are self-reported, frequently garbled in the retelling, often years stale, and increasingly laundered through SEO prep sites that invent plausible-sounding "company question banks" wholesale. Treat the *topic clusters* as reliable and any individual attribution as weak evidence.

**Tier A here is thin, and that is the honest result.** Searching specifically for Linux/systems/debugging questions attributed to these twenty-odd firms turned up only a handful of concrete, sourced items. Most public "HRT interview questions" or "Optiver interview questions" pages are generated content with no primary source behind them; I have excluded them rather than pad this section. Study the clusters in Tier B and the firm-focus table. Do not memorise attributions — you will not be asked "the HRT question", you will be asked something from a cluster HRT cares about, and the interviewer will follow up until you run out of depth.

## What each firm actually optimises for

Grounded in public job specs, engineering blogs, and talks — not in interview reports.

| Firm | Stack / focus | What the systems round tends to probe |
|---|---|---|
| **HRT** | C++/Python on Linux, kernel-bypass NICs, FPGA, own long-haul network between venues | Cache hierarchy and false sharing, NUMA placement, lock-free queues, memory ordering, hugepages, the NIC-to-userspace path, nanosecond timestamping |
| **Jane Street** | OCaml + massive Linux fleet; hires dedicated Linux/systems engineers ([Linux Engineer posting](https://www.janestreet.com/join-jane-street/position/4276248002/), [interview-process blog post](https://blog.janestreet.com/jane-street-interview-process-2020/)) | Reasoning from first principles under questioning; "how would you find out?" debugging; OS mechanism (paging, scheduling, syscalls) explained rather than recited |
| **Jump Trading** | C++, kernel bypass, FPGA, microwave/wireless links, hardware team | Deterministic latency, jitter sources, clock sync and PTP, tail latency vs mean, wire-to-wire measurement |
| **Optiver** | C++ on Linux; job specs explicitly list 10G Ethernet, UDP/TCP, Linux networking, performance-critical systems ([role spec](https://optiver.com/join-us/jobs/technology/sydney/low-latency-execution-systems-engineer-c-plus-plus/)) | Memory layout and allocation cost, cache lines, virtual dispatch cost, concurrency, CPU pinning and busy-wait tradeoffs, multicast market data |
| **IMC** | C++ / FPGA / Python, options market making | Same low-latency core as Optiver; plus risk-system correctness and recovery under load |
| **Citadel / Citadel Securities** | C++ on Linux; both large research infra and latency-sensitive execution | Split by team: latency-sensitive C++ and OS internals on the securities side; distributed systems, storage and production debugging on the fund side |
| **Two Sigma** | Very large Linux/HPC research compute estate, containerised batch scheduling | Resource scheduling, cgroups and isolation, filesystem/storage behaviour, distributed job failure modes — throughput and fairness more than nanoseconds |
| **DE Shaw** | Multi-strategy; large Linux estate, dedicated Systems Engineer track (notably in India) | Practical Linux administration and troubleshooting, scripting, OS theory (paging, scheduling, deadlock), networking fundamentals |
| **DRW** | C++/Java/Python, trad + crypto, in-house infra and network engineering | Linux tuning, network path and packet capture, latency measurement, reliability of always-on systems |
| **Tower Research (Limestone)** | C++ colo infra, latency-focused | Kernel bypass, cache/NUMA, exchange connectivity, feed handler design |
| **Squarepoint** | Multi-strat, heavy Python + C++, large data infra | Linux command-line trivia, git, scripting, OS concepts and memory layout in CV deep-dives |
| **Millennium / Point72 / AQR** | Pod / systematic shops; infra, market data and platform engineering | Production Linux operations, data pipelines, market-data capture and replay, monitoring — latency matters but rarely at the nanosecond level |
| **Akuna Capital** | C++/Python options MM, Chicago | C++ object model and memory, OS fundamentals, concurrency |
| **Flow Traders / Virtu** | ETF and multi-asset MM at scale; C++/FPGA | Feed handling throughput, failover and kill-switch behaviour, latency under burst |
| **Quadeye / Graviton / AlphaGrep / NK Securities** | India-based HFT; C++ on Linux, colo in NSE/BSE | Heavy CS-fundamentals screening: OS theory, computer organisation and architecture, networks, C++ internals, alongside hard DSA |

## Tier A — reported questions

Small by design. Each item has a source; wording is close to how it was reported.

### Quadeye
Source: [Medium — placement interview experience with Quadeye](https://medium.com/@vaibhavpoddar/placement-interview-experience-with-quadeye-fc190afae97f)

- "Explain the working of different system calls, with as many details as you know."
- Computer organisation and architecture questions, tied to the candidate's own COA/processor project.
- TCP vs UDP.
- Virtual classes in C++, pointer behaviour, and questions on optimising given code.
- Theoretical questions on compilers.
- The online test itself is split into probability, systems, and coding sections.

### Graviton Research Capital (Application Reliability Engineer)
Source: [GeeksforGeeks interview experience](https://www.geeksforgeeks.org/interview-experiences/graviton-research-capital-interview-experience-for-application-reliability-engineer/)

- Conceptual questions across `awk`, `grep`, `sudo`, `mkdir`, `touch`, `cat`, `cp`, `wget`, `chmod` — the reporter stresses the interviewer wanted understanding, not flag memorisation.
- A production log-triage scenario: find the error timestamp efficiently in a large log, described as applying binary-search thinking to logs.
- Infrastructure discussion of Kubernetes, Docker and Devtron in a later architect round.

### Squarepoint Capital
Sources: [Glassdoor](https://www.glassdoor.sg/Interview/Squarepoint-Capital-Software-Engineer-Interview-Questions-EI_IE1442647.0,19_KO20,37.htm), [everythingquant forum](https://everythingquant.com/forum/post/squarepoint-capital-software-engineer-internship-interview/)

- A HackerRank screen described as including Python trivia, plus one easy coding problem. (Reported as a category, not as question text. An earlier draft of this file put the phrase "general trivia about Linux, git and Python" in quotation marks — that wording appears on neither cited page and has been removed. Treat the Linux component here as unconfirmed.)
- Follow-up rounds described as deep dives on CS fundamentals: OOP, OS concepts, hashing, **memory layout**, SQL, and language-specific features.

### Hudson River Trading
Source: [Glassdoor](https://www.glassdoor.com/Interview/Hudson-River-Trading-Interview-Questions-E470937.htm)

- Aggregate reports describe an early ~45-minute technical round that includes Linux commands and systems questions. No specific question text is reliably reported. Treat this as evidence that the round exists, not as a question list.

### Jane Street
Source: [Linux Engineer posting](https://www.janestreet.com/join-jane-street/position/4276248002/), [a second Linux Engineer posting](https://www.janestreet.com/join-jane-street/position/8626260002/), [official interview-process blog post (2020)](https://blog.janestreet.com/jane-street-interview-process-2020/). A [Glassdoor Linux Engineer Intern page](https://www.glassdoor.com/Interview/Jane-Street-Linux-Engineer-Intern-Interview-Questions-EI_IE255549.0,11_KO12,33.htm) exists but returns 403 to automated fetch.

- Jane Street runs a distinct **Linux Engineer** track with its own interview loop — that much is public and documented in the live postings above. I could not retrieve reported question text for it. Note that their public interviewing page describes disciplines and says they "focus on collaborative problem solving"; it does *not* describe a Linux or systems track, so do not infer the round's shape from it. The Linux Engineer postings themselves are the
better artifact: read them as the syllabus, the way OpenAI's compute-infrastructure posting is
used in the sibling file.

One more citable datapoint at cluster level, from a Blind thread rather than any question bank:
practitioners report that Citadel and Two Sigma both "dig super deep into the OS" in their
systems rounds. That is topic-level evidence, not question text — but it is real evidence, and
it is consistent with the Tier B clusters below.

### Negative findings worth knowing
- AlphaGrep and Graviton **online assessments** as reported on GeeksforGeeks are pure DSA (trees, bit manipulation, subsequence problems) — the Linux/OS material appears in later human rounds, not the OA.
- DE Shaw reports describe MCQ sections on OS, DBMS and computer networks fundamentals, but individual questions are not reliably reported.
- No credible sourced Linux/systems question text was found for Citadel, Two Sigma, Jump, Optiver, IMC, DRW, Tower, Millennium, Point72, AQR, Akuna, Flow Traders, Virtu, or NK Securities. Everything for those firms below is Tier B.

## Tier B — representative questions by topic cluster

Not reported questions. These are what the firms' published stacks and job specs imply they will probe.

### Kernel bypass and the NIC path
*Emphasised by HRT, Jump, Tower, Optiver, IMC, Flow Traders, Virtu — they measure wire-to-wire and the kernel network stack is the single largest removable cost.* See `../07_networking_internals/`.

1. Trace a UDP multicast market-data packet from the wire to your handler through the normal kernel path. Name every copy and every context switch.
2. What does kernel bypass (Onload, DPDK, ef_vi, VMA) actually remove, and what does it cost you in exchange?
3. Why is `recvmsg` on a busy-polled socket still not as good as bypass? What does `SO_BUSY_POLL` / `NAPI` busy polling get you?
4. How does `AF_XDP` differ from DPDK, and when would you prefer it?
5. You need both bypass for market data and a normal kernel socket for control traffic on the same NIC. How?
6. What is interrupt coalescing doing to your latency distribution, and why might you turn it off?
7. Explain RSS and flow steering. How do you pin a specific multicast group's traffic to a specific core?
8. TCP for orders, UDP multicast for data — why that split, and what do you do about gaps in a sequenced UDP feed?

### NUMA and cache
*HRT, Jump, Optiver, Tower, Akuna — throughput per core is not the metric; consistent single-thread latency is.* See `../06_memory_internals/`.

1. What is false sharing? Show me a data structure that has it and fix it.
2. Your producer and consumer are on different NUMA nodes. Describe what the cache-coherence traffic actually does to your p99.
3. How do you find out which NUMA node a NIC is attached to, and why do you care?
4. Cost, in rough cycles, of an L1 hit, L3 hit, local DRAM, remote DRAM, and a TLB miss.
5. Why do hugepages help a latency-sensitive process, and what is the downside?
6. Explain a cache-line-aligned SPSC ring buffer. Where do the head and tail indices live and why?
7. What does `perf stat` tell you about whether you are memory-bound or frontend-bound?

### Scheduling determinism and jitter
*Jump, HRT, Optiver, DRW — the tail is the product. Also DE Shaw and Two Sigma from the opposite direction: fair sharing on a big fleet.* See `../10_processes_and_scheduling/`.

1. `SCHED_FIFO` vs `SCHED_OTHER` (CFS/EEVDF). When does a real-time priority actively hurt you?
2. What is `isolcpus` and why is `nohz_full` usually paired with it? What still interrupts an isolated core?
3. Where do the remaining interrupts on a "quiet" core come from, and how do you move them off?
4. Busy-wait vs block-and-wake for a consumer thread: latency, power, and hyperthread-sibling effects.
5. Why can a context switch cost far more than the scheduler's own overhead?
6. Your process occasionally sees a 200 µs stall with no syscall in sight. Give me five candidate causes.
7. What does the C-state / P-state governor do to your first packet after an idle period?

### Memory allocation and page faults
*Optiver and Akuna probe this through C++; HRT and Jump through the latency lens.* See `../06_memory_internals/`.

1. Minor vs major fault. Which one can still bite a process with no swap configured?
2. Why does `malloc` in the hot path get banned, and what replaces it?
3. What does `mlockall(MCL_CURRENT|MCL_FUTURE)` do, and why pre-touch pages after it?
4. Copy-on-write after `fork` — how can a fork cause a latency spike in the parent?
5. Explain the difference between RSS, VSZ and PSS, and which one tells you about memory pressure.
6. Overcommit and the OOM killer: how do you make sure your trading process is never the victim?
7. Where does transparent hugepage compaction show up in a latency profile?

### IPC and shared memory
*Every firm on the list runs multi-process architectures for fault isolation.*

1. Design a shared-memory SPSC queue between a feed handler and a strategy. What memory ordering do you need on each side?
2. Why `shm_open`/`mmap` over a Unix socket for a market-data bus? When is the socket actually fine?
3. How does a reader detect that the writer died mid-message?
4. What breaks if you put a `std::mutex` in shared memory across processes?
5. Explain `MAP_SHARED` vs `MAP_PRIVATE` vs `MAP_ANONYMOUS`.
6. How would you do zero-copy handoff of a packet buffer between two processes?

### Timing, clocks and PTP
*Jump, HRT, Virtu, Flow Traders — regulatory timestamping plus real measurement need.*

1. `CLOCK_MONOTONIC` vs `CLOCK_REALTIME` vs `CLOCK_MONOTONIC_RAW` — which do you measure latency with and why?
2. What is the vDSO and why does `clock_gettime` usually not enter the kernel?
3. `rdtsc` — what invariant TSC guarantees, and what goes wrong across cores or sockets?
4. NTP vs PTP: what does PTP hardware timestamping actually do differently?
5. How do you get a NIC hardware timestamp on an inbound packet, and why is it better than a userspace timestamp?
6. You see negative latency in your logs (response before request). Explain how.

### Profiling under latency constraints
*Jane Street, HRT, Two Sigma — the shared skill is "how would you find out".* See `../08_tracing_and_profiling/`.

1. You cannot afford the overhead of `strace` on a production trading process. What do you use instead?
2. How does `perf record` sampling work, and why does it lie about very short events?
3. When do you reach for eBPF over perf, and what does the verifier stop you doing?
4. Why does mean latency improve while p99.9 gets worse after an "optimisation"? How do you catch that?
5. How do you attribute a latency spike to a specific cache miss or branch mispredict?
6. Off-CPU profiling: what question does it answer that on-CPU profiling cannot?
7. Design a latency histogram that costs you under 50 ns per sample in the hot path.

### Failure modes under load
*Citadel, Two Sigma, DE Shaw, Millennium, Point72, Virtu, DRW — reliability rounds.* See `../12_incident_scenarios/` and `../09_containers_and_cgroups/`.

1. Market open, feed volume 10×. Your handler falls behind. Where does the backpressure go, and what breaks first?
2. Socket receive buffer overflow — how do you detect it, and what counter tells you?
3. TCP retransmits on the order path: what is your failure policy? Do you resend the order?
4. A container hits its cgroup memory limit. Walk through what the kernel does.
5. Disk fills on the logging volume mid-session. What is your degradation plan?
6. A single slow consumer on a shared-memory bus stalls every producer. Fix the design.
7. How do you distinguish "the network is slow" from "our process is slow" in under two minutes?

## The 20 questions to actually prepare

Ranked by expected value across this whole firm list.

1. **Trace a packet from wire to application, then say what kernel bypass removes.** Strong answer: DMA into ring buffer, interrupt/NAPI poll, sk_buff alloc, protocol stack, socket queue, copy to userspace, wake-up. Bypass removes the copy, the stack, and the wake-up — at the cost of a dedicated polling core and losing kernel firewalling/tooling.
2. **False sharing: identify and fix.** Two hot variables in one 64-byte line; coherence ping-pong. Fix by padding/alignment, or by removing the sharing (per-core counters, single-writer).
3. **Minor vs major page fault, and how to eliminate faults from the hot path.** Minor = page exists, mapping missing (COW, first touch of anon memory). `mlockall` + pre-touch + hugepages + no allocation in the hot path.
4. **How do you find out where a latency spike came from?** Name the ladder: histogram in-process → `perf` counters → off-CPU / scheduler tracing → eBPF probe on the suspect path. Say what you would rule out at each step.
5. **`SCHED_FIFO`, `isolcpus`, `nohz_full` — what each buys and what still perturbs the core.** Remaining: IPIs, timer ticks if not fully isolated, RCU callbacks, SMIs (which the OS cannot see at all).
6. **NUMA: how do you place a thread, its memory, and the NIC on the same node, and how do you verify it?** `numactl`, `/sys/class/net/*/device/numa_node`, `numastat`, IRQ affinity.
7. **TCP vs UDP for market data and orders.** Multicast UDP for one-to-many, sequenced with gap-fill/recovery channels; TCP for order entry where you need ordering and delivery — plus what Nagle and delayed ACK do to you (`TCP_NODELAY`).
8. **Design a lock-free SPSC ring buffer, with the memory ordering.** Acquire on read of the other side's index, release on publish; head and tail on separate cache lines; capacity power-of-two for masking.
9. **`CLOCK_MONOTONIC` vs `rdtsc` vs NIC hardware timestamps.** Which for measurement, which for wall-clock correlation, what invariant TSC guarantees, and why vDSO matters.
10. **Why did mean latency improve but p99.9 regress?** Batching, allocation amortisation, or a new lock. You catch it only with full distributions, never averages.
11. **Virtual memory end to end: address → TLB → page walk → physical.** Include what a TLB miss and a hugepage do to that path, and what happens on a context switch to `CR3`/ASID.
12. **What happens between `fork()` and `exec()`, and why can `fork` hurt a low-latency parent?** Page-table copy, COW faults on subsequent writes; `vfork`/`posix_spawn` as mitigations.
13. **Your process stalls for 200 µs occasionally — enumerate causes.** Page fault, TLB shootdown, THP compaction, IRQ, scheduler preemption, C-state exit, hyperthread contention, GC/allocator, SMI.
14. **How do you debug a production process you must not stop?** `perf`, eBPF/bpftrace, `/proc` reads, existing counters — and why `strace`/`gdb` are the wrong tools here (ptrace stops the process per syscall).
15. **Shared memory between processes: mapping, lifetime, and crash safety.** `shm_open` + `ftruncate` + `mmap`, sequence numbers or generation counters so a reader detects a dead or restarted writer.
16. **Socket buffer sizing and drop detection.** `SO_RCVBUF`, `net.core.rmem_max`, and reading drops from `ss -i`, `/proc/net/udp`, `netstat -su`, and NIC counters via `ethtool -S`.
17. **cgroup v2 CPU and memory controls, and what happens at the limit.** Throttling vs OOM kill; why CPU quota causes tail latency even when average utilisation is low.
18. **Explain the cost of a virtual call, and when it matters.** Indirect branch + potential I-cache/BTB miss; matters in the hot path, is noise elsewhere. Alternatives: CRTP, tag dispatch, devirtualisation.
19. **Design a latency measurement that costs under 50 ns per sample.** `rdtsc` deltas into a pre-allocated per-thread HDR-style histogram; no allocation, no locks, no syscalls; convert to time offline.
20. **What breaks first at 10× volume, and how do you shed load gracefully?** Know your queue depths, your drop policy, and that dropping deterministically beats degrading unpredictably.

**Cross-references:** `../06_memory_internals/` (items 3, 6, 11), `../07_networking_internals/` (1, 7, 16), `../08_tracing_and_profiling/` (4, 10, 14, 19), `../10_processes_and_scheduling/` (5, 12, 13), `../09_containers_and_cgroups/` (17), `../12_incident_scenarios/` (20).

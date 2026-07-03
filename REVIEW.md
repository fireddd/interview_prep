# HFT Interview Prep — Comprehensive Curriculum Review

**Date:** 2026-07-01
**Scope:** All three curricula (Networks, OS, Concurrency Python) reviewed by 4 independent agents — one deep-diving into each curriculum's content/exercises/capstones, one doing cross-curriculum gap analysis.

---

## Overall Verdict

This is an **exceptionally strong self-study curriculum** — better than most university courses and commercial prep material for HFT systems interviews. The HFT contextualization throughout ("why does this matter for trading?") is a genuine differentiator. That said, there are concrete issues to fix and gaps to fill before relying on it exclusively.

| Dimension | Networks | OS | Concurrency | Cross-Curriculum |
|-----------|---------|-----|-------------|-----------------|
| Content Accuracy | B+ | 8.5/10 | A- | — |
| Content Depth | A- | 9/10 | A- | — |
| Exercise Quality | B | 7/10 | B | — |
| Capstone Realism | B- | 8.5/10 | B+ | — |
| HFT Interview Relevance | B | 9.5/10 | B+ | — |
| Interview Readiness (as-is) | B | 8/10 | C+ | B |

---

## STATUS UPDATE — 2026-07-03

This review was the 2026-07-01 baseline. Most of what it flagged has since been addressed; read the
sections below as the *original findings* with these deltas applied:

- **§1 Factual errors — all 10 fixed** (verified in-repo): `mce=off` removed, `tcp_low_latency` removed,
  io_uring zero-copy updated, LMAX-Disruptor description corrected, eager-XSAVE, Nagle `has_unacked`
  logic, ITCH Add-Order reconciled to 36 B, false-sharing indices, "sorted-array (binary search)" rename,
  explicit `side` field in the market-data capstone.
- **§2 / §7 / §11 Gap 4 — the CRITICAL "C/C++ companion" gap is resolved.** A full **`cpp/` track** now
  exists: `cpp/fundamentals/` (week0 on-ramp + weeks 1–8) and `cpp/concurrency/` (weeks 1–8), plus
  `cross_curriculum/cpp_drills/` (7 timed stub+solution drills incl. SPSC ring, Treiber stack, TTAS
  spinlock, ITCH parser, order book) and `python_cpp_rosetta.md` (a Python↔C++ concept map with fidelity
  labels). Every `.cpp` compiles clean under `-std=c++20 -Wall -Wextra`; lock-free files are TSan-clean.
- **§6 Capstones — addressed:** new **ITCH feed-handler capstone** (the "#1 coding question" gap, §6.2),
  FIX now uses SOH + full session recovery, real-multicast mode added, latency labels corrected.
- **§7 Missing topics — added:** FPGA-CPU interface supplement, Raft internals (`day_69b`), system-design
  methodology, structured debugging playbook, NUMA first-touch, LMAX Disruptor deep-dive, BPF CO-RE,
  back-of-envelope estimation, hazard pointers + **bounded MPMC** (in C++), a C++ perf/measurement day.
- **§5 Exercises — partially addressed:** pytest harnesses for OS + Networks + the new `quant/` track (50
  tests passing); difficulty/time tags added; C++ track uses stub + separate `solutions/`. Still open: a
  concurrency `tests/` dir and a behavioral/STAR bank.
- **§11 Gap 5 (Jane Street / options-MM: probability, estimation, market-making) — addressed:** a new
  top-level **`quant/` track** (10 phases: mental math, combinatorics, probability/Bayes, EV, distributions,
  random processes, brainteasers/Kelly, market making, options, and a timed scored mock) covers the
  probability / EV / market-making-game / mental-math rounds that gate Optiver, IMC, SIG, Akuna, Five
  Rings, and Jane Street. (OCaml coding for Jane Street remains uncovered.)

The detailed sections below are preserved as the historical baseline. For the live status of remaining
work, see `COACH_REVIEW.md` (Tier 2/3 lists + Changelogs) and `PLAN.md` (phase status table).

---

## 1. FACTUAL ERRORS TO FIX (Priority: Immediate) — ✅ ALL FIXED (2026-07-03)

These could undermine credibility if a student cites them in an interview. **All ten are now fixed**
(see Status Update above); the table is retained as the record of what was corrected:

| # | File | Issue | Fix |
|---|------|-------|-----|
| 1 | `os/content/.../day_68_tuning_checklist.py` | Recommends `mce=off` boot parameter — **dangerous**, disables hardware error reporting | Remove it |
| 2 | `os/content/.../day_57_af_xdp.py` + `day_68` | `net.ipv4.tcp_low_latency = 1` — removed from kernel in 4.14 | Remove or note as deprecated |
| 3 | `os/content/.../day_57_af_xdp.py` | Claims io_uring lacks zero-copy — `IORING_OP_SEND_ZC` exists since Linux 6.0 | Update |
| 4 | `os/content/.../day_41_lockfree_structures.py` | Says LMAX Disruptor is a "variant of Michael-Scott queue" — it's a ring buffer, fundamentally different | Fix description |
| 5 | `os/content/.../day_13_context_switching.py` | Describes lazy FPU saving via CR0.TS — modern kernels use eager XSAVE (since ~4.14) | Update |
| 6 | `networks/exercises/.../exercise_day_29.py` | Nagle simulation solution has dead code — `has_unacked` never set to True, simulates TCP_NODELAY instead | Fix logic |
| 7 | `networks/content/.../day_45_itch_ouch.py` vs `exercise_day_45.py` | Content says ITCH Add Order is 36 bytes, exercise defines it as 32 bytes | Reconcile to spec (36 bytes) |
| 8 | `os/exercises/.../exercise_day_29.py` | False sharing exercise claims indices 0 and 7 in int64[8] are on different cache lines — they're not (64 bytes = 1 cache line) | Fix indices |
| 9 | `os/capstone/.../capstone_cache_aware_data_structures.py` | Labels sorted-array binary search as "cache-oblivious" — incorrect use of the term | Rename to "sorted-array (binary search)" |
| 10 | `networks/capstone/.../capstone_market_data_feed.py` | `OrderBook.apply()` uses `price < 100` to determine side — nonsensical | Use explicit side field |

---

## 2. THE BIG ELEPHANT: PYTHON AS TEACHING LANGUAGE

This is the **single most important limitation** across all three curricula.

### What Python handles well

- Algorithm and data structure logic (SPSC ring buffers, order books, protocol parsers)
- Conceptual explanations with runnable demos
- Multiprocessing for demonstrating true parallelism (bypasses GIL)
- `ctypes` for contiguous memory allocation

### What Python fundamentally cannot demonstrate

- Real CAS/atomic operations (simulated with locks under the GIL)
- Memory ordering effects (GIL serializes everything)
- Cache-level performance differences (Python bytecode overhead ~50-500ns drowns out ~1-100ns hardware effects)
- Actual kernel bypass (DPDK, AF_XDP, io_uring)
- Real lock contention profiles

### The risk

A student who completes all three curricula in Python will be able to *explain* every concept correctly but may struggle to *implement* them in C/C++ under interview time pressure. Most HFT firms interview in C/C++.

### The curriculum's handling

Generally good — most files acknowledge Python limitations, Phase 8 of concurrency has a prominent "PYTHON REALITY CHECK" block, and the OS curriculum provides C snippets in docstrings. But this caveat needs to be louder and more consistent.

---

## 3. CONTENT STRENGTHS (What's Working)

### Networks

- **TCP Phase (Days 23-32)** is outstanding — 10 dedicated days covering every angle interviewers probe
- **DPDK/AF_XDP/RDMA coverage (Phase 9)** goes to production-grade depth
- **Supplementary files** (BFD, BGP path selection, CME MDP3, vendor kernel bypass) fill real gaps
- **Binary protocol coverage** (FIX, ITCH, OUCH, SBE) is rare in any curriculum

### OS

- **CPU isolation stack** (isolcpus + SCHED_FIFO + nohz_full + rcu_nocbs + IRQ affinity) in Day 14/62 mirrors real production configs
- **Futex internals (Day 37)** — the three-state encoding matches actual glibc NPTL design
- **Spinlock progression** (TAS -> TTAS -> Ticket -> MCS) in Day 36 is textbook-correct
- **HFT architecture pipeline (Day 73)** with stage latency budgets is the best single file in the curriculum

### Concurrency

- **GIL deep dive (Day 27)** covers ceval_gil.h internals, PEP 703, and biased reference counting
- **Low-latency patterns (Day 39)** is the crown jewel — huge pages, CPU pinning, NUMA, spin locks, cache warming, all in one file
- **Order matching engine (Day 73)** with per-symbol sharding and deterministic replay is interview-ready
- **Ring buffer coverage (Day 64)** with Disruptor pattern and wait strategy comparison is strong

---

## 4. CONTENT WEAKNESSES (Per-Curriculum)

### Networks

- **day_29 Nagle simulation logic is broken** — `has_unacked` never set to True, simulates TCP_NODELAY instead of Nagle
- **DPDK latency claims are imprecise** — "kernel path 5-30us" is outdated for modern kernels with SO_BUSY_POLL (~2-5us); "DPDK 0.3us" is only achievable with specific NICs
- **TCP tuning (day_31) recommends deprecated sysctls** without kernel version context (`net.ipv4.tcp_low_latency` removed in 4.14)
- **FIX protocol benchmark claims ~2-5us** without clarifying this is Python overhead, not protocol overhead (C++ parsers do 200-500ns)
- **AF_XDP coverage (day_67) is entirely theoretical** — the actual 12-step socket creation is described but demos are pure simulation
- **RDMA coverage (day_68) lacks connection setup walkthrough** — how to exchange QPN/LID/GID via out-of-band channel

### OS

- **day_13 context switching**: describes lazy FPU saving via CR0.TS — modern kernels use eager XSAVE (Spectre mitigations)
- **day_24 NUMA**: first-touch allocation policy not explicitly explained (common interview topic)
- **day_41 lock-free structures**: incorrectly describes LMAX Disruptor as a Michael-Scott queue variant
- **day_57 AF_XDP**: outdated io_uring zero-copy characterization
- **day_62 CPU isolation**: claims "no kernel thread will ever land on isolated cores" — some per-CPU kthreads still run
- **day_68 tuning checklist**: dangerous `mce=off` recommendation; oversimplified prefetcher advice; obsolete tcp_low_latency
- **Exercise duplication**: SPSC ring buffer implemented 3 times (days 41, 56, 66); CAS counter appears twice
- **Race condition in exercise_day_41**: stats accumulation from multiple threads without synchronization

### Concurrency

- **Day number inconsistency in print statements**: day_04 prints "DAY 59", day_05 prints "DAY 3", etc. Content is correct but banners show old numbers
- **Simulated CAS never produces real contention profiles** — retry loops under GIL are deterministic, unlike real hardware CAS
- **Python spin locks use threading.Lock internally** — a "spin lock" that acquires a mutex isn't actually spinning
- **CAP theorem (day_66)** could benefit from PACELC framework and concrete trading-system examples
- **TreiberStack capstone has subtle atomicity issue** — size update not atomic with CAS operation
- **MichaelScottQueue capstone uses single lock for all CAS operations** — effectively lock-based, benchmark comparisons are misleading

---

## 5. EXERCISE WEAKNESSES (Cross-Curriculum)

Consistent issues across all three curricula:

1. **No automated test harnesses.** All verification is print-based visual inspection. Concurrency exercises especially need stress tests with assertions to catch subtle bugs.

2. **Solutions in the same file.** Too easy to peek. A separate solutions file or reveal mechanism would improve learning.

3. **No time pressure guidance.** HFT interviews give 20-30 minutes for coding. None of the exercises indicate expected completion time.

4. **No C/C++ pseudocode exercises.** Even a few exercises asking "write the C version of this" would bridge the gap to interview reality.

5. **Benchmark exercises produce misleading numbers.** Python overhead drowns out the hardware effects being measured. The exercises acknowledge this but don't provide C reference numbers for calibration.

6. **Missing edge case testing.** Exercise files don't test boundary conditions (empty payloads, truncated messages, max field values). Interview coding questions often test boundary awareness.

7. **SPSC ring buffer implemented 3+ times across curricula.** Duplication wastes exercise slots that could cover hazard pointers, epoch-based reclamation, or memory-mapped I/O.

---

## 6. CAPSTONE WEAKNESSES

1. **Market Data Feed capstone (Networks Phase 5) uses in-memory queues, not actual multicast sockets.** The student never calls `socket(AF_INET, SOCK_DGRAM)`, joins a multicast group, or deals with real packet loss. This is the most critical capstone gap.

2. **No ITCH feed handler capstone.** ITCH binary parsing is the #1 coding question at HFT firms, but there's no capstone that builds a complete ITCH parser from binary stream to order book.

3. **FIX Engine capstone uses `|` instead of SOH (0x01).** CheckSum calculation won't match real FIX messages.

4. **Lock-free capstones (Concurrency) use Python's GIL for correctness.** The Treiber stack and Michael-Scott queue "work" but only because the GIL prevents true concurrent access.

5. **Market Data Handler capstone (OS Phase 7) uses `time.time_ns()` instead of `time.monotonic_ns()`** for latency measurement — wall-clock time is subject to NTP slewing.

6. **Cache-aware capstone (OS Phase 4) mislabels sorted-array binary search as "cache-oblivious"** — cache-oblivious algorithms (van Emde Boas layout) are a specific concept.

7. **Low-Latency Receiver capstone (Networks Phase 9) reports "Wire-to-Application Latency"** but measures localhost UDP timing — conflates kernel scheduling jitter with network latency.

---

## 7. MISSING TOPICS

*(2026-07-03: the CRITICAL and most HIGH/MEDIUM rows below are now addressed — see Status Update. Table
kept as the original gap analysis; ✅ marks resolved.)*

| Topic | Risk Level | Where to Add | Which Firms Ask |
|-------|-----------|--------------|-----------------|
| **C/C++ companion implementations** ✅ | CRITICAL → done | Full `cpp/` track + `cpp_drills/` (SPSC ring, ITCH parser, spinlock, order book, …) + `python_cpp_rosetta.md` | Every firm |
| **FPGA-CPU interface** (BAR registers, DMA, MMIO) | HIGH | OS or Networks supplement | Headlands, Jump, Citadel |
| **Raft/Paxos consensus internals** | HIGH | Concurrency Phase 9, before Day 69 | DE Shaw, Rubrik, Five Rings |
| **System design methodology** | HIGH | Cross-curriculum supplement | Citadel, Jane Street, HRT |
| **Structured debugging playbook** | HIGH | OS Phase 8 or supplement | Jane Street, HRT, QRT |
| **First-touch NUMA allocation** | MEDIUM | OS Day 24 (currently implicit) | Jump, HRT, Graviton |
| **LMAX Disruptor deep dive** | MEDIUM | Concurrency Phase 8 or OS Phase 5 | HRT, Jump |
| **BPF CO-RE** | MEDIUM | OS Phase 9 Day 70 | QRT, Graviton |
| **Back-of-envelope estimation** | MEDIUM | Networks Phase 1 or interview prep | Jump, HRT, Five Rings |
| **Behavioral interview prep** | MEDIUM | Each interview prep day | Jane Street, Two Sigma, Optiver |
| **`std::atomic` memory orders systematic treatment** | MEDIUM | OS Phase 5 or Concurrency Phase 8 | Jump, HRT, Citadel |
| **LMAX Disruptor vs Michael-Scott queue distinction** | MEDIUM | OS Phase 5 Day 41 | HRT, Jump |
| **PCIe architecture basics** | LOW | OS supplement | Jump, Headlands |
| **Order book data structures deep dive** | LOW | Concurrency Phase 9, before Day 73 | Flow Traders, Headlands, QRT |
| **Linux qspinlock implementation** | LOW | OS Phase 5 | DE Shaw, Five Rings |
| **DCTCP/BBR congestion control** | LOW | Networks Phase 4 | Two Sigma, Citadel |
| **`perf c2c` output interpretation** | LOW | OS Phase 4 | Quadeye, NK Securities |
| **SO_TIMESTAMPING walkthrough** | LOW | Networks Phase 9 Day 69 | HRT, Jump |

---

## 8. COVERAGE COMPLETENESS (Must-Have Topics)

| Topic | Networks | OS | Concurrency | Verdict |
|-------|---------|-----|-------------|---------|
| TCP/IP stack (handshake, congestion, Nagle, TIME_WAIT) | Phase 4, Days 23-32 (10 days) | Phase 7, Day 52 | — | EXCELLENT |
| UDP multicast (IGMP, A/B arbitration) | Phase 5, Days 33-39 (7 days) | Phase 7, Day 53 | — | EXCELLENT |
| Kernel bypass (DPDK, AF_XDP, OpenOnload, ef_vi) | Phase 9, Days 66-67 + Supp S4 | Phase 7, Days 56-57 | — | EXCELLENT |
| RDMA (one-sided vs two-sided) | Phase 9, Day 68 | Phase 7, Day 58 | — | GOOD |
| Binary protocols (FIX, ITCH, OUCH, SBE, CME MDP3) | Phase 6, Days 44-47 + Supp S3 | — | — | EXCELLENT |
| CPU isolation (isolcpus, nohz_full, rcu_nocbs) | — | Phase 2 Day 14 + Phase 8 Day 62 | Phase 5 Day 39 | EXCELLENT |
| NUMA topology | — | Phase 3 Day 24 + Phase 8 Day 63 | Phase 5 Day 39 | EXCELLENT |
| Huge pages (2MB, 1GB, THP vs HugeTLB) | Phase 9 Day 66 | Phase 3 Day 22 + Phase 8 Day 64 | Phase 5 Day 39 | EXCELLENT |
| Cache optimization (false sharing, alignment) | — | Phase 4, Days 27-34 (8 days) | Phase 1 Day 4 | EXCELLENT |
| Lock-free structures (SPSC/MPMC, CAS, ABA) | — | Phase 5 + Phase 8 Day 66 | Phase 8, Days 58-64 | EXCELLENT |
| Memory ordering (acquire/release, seq_cst, TSO) | — | Phase 4 Day 33 + Phase 5 Day 40 | Phase 8 Day 58 | EXCELLENT |
| Scheduling (CFS, SCHED_FIFO, SCHED_DEADLINE) | — | Phase 2, Days 9-16 (8 days) | — | EXCELLENT |
| io_uring and epoll | — | Phase 6 Day 47 + Phase 7 Day 54 | Phase 6 Day 50 | EXCELLENT |
| eBPF/XDP | Phase 9 Day 67 | Phase 9 Day 70 + Bonus B7 | — | GOOD |
| PTP/clock synchronization | Phase 9 Day 69 | Phase 7 Day 59 + Bonus B3 | — | EXCELLENT |
| GIL and workarounds | — | — | Phase 4 Days 27+30 | EXCELLENT |
| Distributed systems (CAP, CRDTs) | — | — | Phase 9, Days 65-73 | GOOD |
| FPGA networking | Only in questions | — | — | GAP |
| Raft/Paxos consensus | — | — | Day 69 (leader election only) | GAP |
| BPF CO-RE | — | — | — | GAP |

---

## 9. OVERLAP AND REDUNDANCY

### Intentional reinforcement (KEEP)

- **TCP**: Networks Phase 4 (protocol mechanics) vs OS Phase 7 Day 52 (kernel internals) — different perspectives, both valuable
- **Epoll**: Networks Phase 7 Day 53, OS Phase 7 Day 54, Concurrency Phase 6 Day 50 — three angles justified because epoll is asked at every firm
- **False sharing**: OS Phase 4 Day 29 (hardware mechanics) vs Concurrency Phase 1 Day 4 (practical demo)
- **Memory ordering**: OS Phase 4/5 (hardware) vs Concurrency Phase 8 (application-level)
- **Lock-free**: OS Phase 5 (kernel primitives) vs Concurrency Phase 8 (application data structures)

### Potentially wasteful (CONSIDER TRIMMING)

- **RDMA**: Networks Day 68 and OS Day 58 cover essentially the same content. Make Networks primary; shorten OS to kernel-level memory registration focus.
- **DPDK/AF_XDP**: Networks Days 66-67 and OS Days 56-57 have significant overlap. Networks should focus on configuration for market data; OS should focus on kernel bypass mechanics.
- **PTP/timestamps**: Networks Day 69 and OS Day 59 both cover SO_TIMESTAMPING and PTP. Networks should own PTP; OS should focus on TSC/kernel timestamping.

### What to skip if time-constrained

- **Networks Phase 8 (Security/TLS)**: 7 days -> 3-4 days. Security questions are rare at HFT firms. Keep TLS 1.3 handshake, conntrack, secure design.
- **Concurrency Phase 2 (Classic Problems)**: Days 13-18 (LeetCode concurrency) are rarely asked at HFT firms. Keep producer-consumer and readers-writers.
- **Concurrency Phase 6 (Async)**: Days 45-49 (TaskGroups, cancellation) are less HFT-critical. Keep coroutine internals and epoll/I/O multiplexing.
- **OS Phase 7**: Could be skipped entirely if Networks is done thoroughly. Unique content (sk_buff, NAPI, container networking) can be read as supplementary.

---

## 10. PACING & ORDERING

### Sequential total: ~42 months (3.5 years) — NOT REALISTIC

### Recommended parallel approach

- Networks + OS on alternating weekends -> 15 months
- Start Concurrency once OS Phase 5 is done (overlap last ~8 months)
- **Total: ~18-20 months** for everything

### Optimal ordering

Networks -> OS -> Concurrency is correct. However:

- **Prerequisite risk**: Networks Phase 9 (DPDK, huge pages, CPU pinning) depends on OS concepts (virtual memory, page tables, DMA) taught in OS Phases 1-4. If doing Networks first, Phase 9 may be harder without OS background.
- **Alternative**: Do Networks Phases 1-8 and OS Phases 1-6 in parallel (alternating weekends), then Networks Phase 9-10 and OS Phases 7-9 together (they heavily overlap), then Concurrency last.

### 6-month sprint (minimum viable subset)

For someone with a CS background targeting an HFT interview in 6 months:

**Networks (~25 days):**
- Phase 1: Days 1, 4 (layered model, latency components)
- Phase 4: Days 24, 25, 27, 29, 31 (TCP handshake, state machine, congestion, Nagle, tuning)
- Phase 5: Days 33-34, 37-38 (UDP multicast, gap detection, A/B arbitration)
- Phase 6: Days 44-46 (FIX, ITCH/OUCH, SBE)
- Phase 7: Days 53-54 (epoll, socket options)
- Phase 9: Days 64, 66-69 (latency anatomy, DPDK, AF_XDP, RDMA, PTP)
- Phase 10: Day 75 (market data architecture)

**OS (~25 days):**
- Phase 2: Days 11-14 (CFS, real-time scheduling, context switching, CPU isolation)
- Phase 3: Days 17-22, 24 (virtual memory, page tables, TLB, page faults, malloc, huge pages, NUMA)
- Phase 4: Days 27-30, 33-34 (cache hierarchy, false sharing, MESI, memory ordering, perf)
- Phase 5: Days 35-37, 40 (atomics, spinlocks, futexes, memory barriers)
- Phase 6: Day 47 (io_uring)
- Phase 8: Days 61-62, 66, 68 (latency anatomy, CPU isolation, SPSC ring buffer, tuning checklist)

**Concurrency (~15 days):**
- Phase 1: Days 1-2, 4-5, 9 (fundamentals, caches, locks, deadlocks)
- Phase 4: Day 27 (GIL)
- Phase 5: Day 39 (low-latency patterns)
- Phase 8: Days 58-59, 64 (memory ordering, lock-free theory, SPSC/MPMC ring buffers)
- Phase 9: Days 65-66, 73 (distributed concepts, CAP, matching engine)

**Total: ~65 days across ~33 weekends (~8 months realistically)**

---

## 11. INTERVIEW READINESS GAPS

### Gap 1: System Design Framework

The curricula cover individual components deeply but lack a structured approach to HFT system design questions. When Citadel asks "Design a network architecture for a multi-strategy firm," the student needs to synthesize knowledge from multiple phases.

**What's missing**: A dedicated system design methodology day covering:
- How to structure a 45-minute system design answer
- Common HFT system design archetypes (market data pipeline, order routing, risk management, position tracking, reconciliation)
- How to estimate latency budgets per component
- How to draw architecture diagrams under interview pressure

### Gap 2: Debugging/Troubleshooting Methodology

The curricula mention debugging tools (perf, strace, tcpdump, eBPF) throughout but lack a systematic "debugging under pressure" framework. Firms love questions like:
- "Your p99 latency spiked from 5us to 50us at 2pm. Walk me through your debugging process." (Jane Street, HRT, QRT)
- "You're losing 0.1% of market data packets. How do you find where?" (HRT, NK Securities)
- "A trader reports that orders are arriving in bursts. Debug this." (Jump Trading)

### Gap 3: Behavioral Interview Preparation

None of the three curricula include behavioral content. Many firms have behavioral rounds:
- Jane Street: "Tell me about a technically challenging project"
- Two Sigma: "Describe a time you had to debug something under pressure"
- Optiver: Collaborative problem-solving assessment

### Gap 4: C/C++ Implementation Readiness — ✅ RESOLVED (2026-07-03)

Originally all three curricula were Python-only while most HFT firms interview in C/C++. This is now
covered by the **`cpp/` track** (fundamentals wk0–8 + concurrency wk1–8) and **`cpp_drills/`**:
- HRT: "Implement SPSC ring buffer" → `cpp/concurrency/week6 day_44` + `cpp_drills/spsc_ring`
- Jump Trading: "free-list allocator" → `cpp_drills/object_pool` + `cpp/fundamentals/week5 allocators`
- Citadel: "epoll-based TCP server" → covered conceptually in `cpp/concurrency/week4 day_35_async_io`
  (real epoll/kqueue drills remain a good hands-on add-on on Linux)
- Plus: real `std::atomic`/`memory_order`, Treiber/Michael-Scott/hazard-pointer/MPMC/seqlock, ITCH parser
  (`cpp_drills/itch_parser`), and a latency-measurement day (TSC, p99.9, `perf c2c` commentary).

### Gap 5: Firm-Style Specific Gaps

- **Jane Street**: Probability, estimation, and mathematical reasoning alongside systems — not covered
- **Five Rings Capital**: Algorithm design questions (not just systems) — not covered
- **Rubrik**: Distributed storage deep dive (erasure coding, consistent hashing) — superficial coverage
- **Point72**: Infrastructure observability architectures — no dedicated content day
- **Virtu Financial**: Very few dedicated questions; market microstructure focus is only in Concurrency Phase 9 Day 73
- **IMC Trading**: Grouped with Optiver but has distinct focus on Linux systems tuning and FPGA

---

## 12. QUESTION COVERAGE ANALYSIS

### Firm coverage assessment

| Firm | Total Questions (est.) | Assessment |
|------|----------------------|------------|
| HRT | 26+ | Excellent |
| Jump Trading | 26+ | Excellent |
| Citadel | 21+ | Excellent |
| Graviton | 24 | Excellent |
| Headlands | 24 | Excellent |
| Flow Traders | 22 | Excellent |
| Squarepoint | 23 | Excellent |
| QRT | 24 | Excellent |
| AQR | 22 | Excellent |
| Five Rings | 24 | Excellent |
| DE Shaw | 24 | Excellent |
| SIG | 23 | Excellent |
| Jane Street | 16+ | Good |
| Tower Research | 11+ | Adequate |
| Two Sigma | 12+ | Adequate |
| Optiver/IMC | 12+ | Adequate |
| DRW | 9+ | Adequate |
| Virtu | ~6 | Light |

### Missing question types

1. **Live coding under time pressure**: No timed coding drills
2. **Pair programming / collaborative debugging**: Some firms (Jane Street, Optiver) test this format
3. **Architecture critique**: "Here's our system diagram — what would you change?" style not practiced
4. **Estimation/back-of-envelope**: "How many bytes/sec does CME market data generate?" — common warm-up, lightly covered

---

## 13. TOP 10 RECOMMENDATIONS

### Must-do before interviews

1. **Rewrite 5-6 key exercises in C/C++**: SPSC ring buffer with `std::atomic`, ITCH binary parser with `memcpy`, epoll TCP server, spinlock (TTAS/MCS), false sharing benchmark with `perf c2c`

2. **Fix the 10 factual errors** listed in Section 1 — especially `mce=off` and the Nagle simulation bug

3. **Run `perf stat`, `perf record`, `perf c2c` on real Linux** — reading about profiling tools is not the same as using them

4. **Build one real project in C**: A multicast receiver that parses binary messages and maintains an order book. This single project covers more interview surface area than any three Python capstones

5. **Practice explaining concepts aloud in 30 seconds** — interviewers judge clarity as much as correctness

### Should-do for stronger preparation

6. **Read the LMAX Disruptor paper** and Jeff Preshing's blog (preshing.com) on lock-free programming

7. **Study `std::memory_order` semantics** — know when each is safe on x86 vs ARM

8. **Add a system design methodology** — practice drawing HFT architecture diagrams (market data pipeline, order routing, risk checks) under time pressure

9. **Download actual exchange specs** (NASDAQ ITCH 5.0, CME MDP3) and read the message format tables

10. **Do mock interviews aloud** — the Day 74/75/79 rapid-fire questions are good but need to be practiced verbally, not just read

---

## 14. DETAILED PER-FILE ASSESSMENTS

### Networks — Content Files Sampled

| File | Lines | Rating | Key Strengths | Key Weaknesses |
|------|-------|--------|---------------|----------------|
| `day_29_nagle_delayed_ack.py` | 1094 | 9/10 | ASCII timing diagram, 200ms trap walkthrough | — |
| `day_31_tcp_tuning.py` | ~900 | 8/10 | Comprehensive sysctl reference | Recommends deprecated `tcp_low_latency` |
| `day_38_market_data_feeds.py` | ~800 | 9/10 | A/B feed arbitration, gap detection | — |
| `day_44_fix_protocol.py` | ~700 | 8.5/10 | Session layer detail, CheckSum calculation | Benchmark claims misleading for Python |
| `day_45_itch_ouch.py` | ~800 | 8.5/10 | Binary format tables, SoupBinTCP | Message size inconsistency with exercise |
| `day_46_sbe_flatbuffers.py` | ~700 | 8/10 | Zero-copy deserialization comparison | — |
| `day_66_dpdk.py` | 1106 | 9/10 | EAL init, mbuf pool, hugepage TLB math | Imprecise latency claims |
| `day_67_af_xdp.py` | ~800 | 7.5/10 | 12-step socket creation described | Entirely theoretical, pure simulation |
| `day_68_rdma.py` | ~800 | 8.5/10 | Verbs API flow, QP state machine | Missing connection setup walkthrough |
| `day_72_network_debugging.py` | ~900 | 8/10 | tcpdump, ss, ethtool coverage | No SO_TIMESTAMPING coverage |
| `day_73_exchange_connectivity.py` | ~800 | 9/10 | Cross-connect, A/B paths, failover | — |
| `supp_03_cme_mdp3.py` | ~350 | 9/10 | SBE encoding, A/B feed arbitration | — |
| `supp_04_vendor_kernel_bypass.py` | ~350 | 9/10 | OpenOnload env vars, vendor comparison | — |

### OS — Content Files Sampled

| File | Lines | Rating | Key Strengths | Key Weaknesses |
|------|-------|--------|---------------|----------------|
| `day_12_realtime_scheduling.py` | ~900 | 9/10 | SCHED_FIFO/RR/DEADLINE, RT throttling | Minor: CFS described as "throughput-optimized" |
| `day_13_context_switching.py` | ~800 | 8.5/10 | Register save list for x86-64 | Outdated lazy FPU saving description |
| `day_14_cpu_affinity.py` | ~900 | 9.5/10 | Production core assignment table | — |
| `day_19_tlb.py` | ~800 | 9/10 | PCID simulation, quantitative HFT tie-in | — |
| `day_22_huge_pages.py` | ~900 | 9.5/10 | THP vs HugeTLB comparison | Minor: 4KB zeroing time stated too low |
| `day_24_numa.py` | ~800 | 8/10 | Allocation policies correct | Missing first-touch explanation |
| `day_29_false_sharing.py` | ~700 | 9/10 | MESI state transition trace | No perf c2c output example |
| `day_33_memory_ordering.py` | ~800 | 9/10 | Store buffer diagram, 3-arch comparison | Simulation amplifies reordering for pedagogy |
| `day_36_spinlocks.py` | ~800 | 9.5/10 | TAS->TTAS->Ticket->MCS progression | Missing Linux qspinlock details |
| `day_37_futexes.py` | ~900 | 9.5/10 | Three-state glibc NPTL design | — |
| `day_39_rcu.py` | ~700 | 9/10 | Read-side cost comparison, grace periods | — |
| `day_40_memory_barriers.py` | ~800 | 9/10 | Hardware barriers, acquire/release | — |
| `day_41_lockfree_structures.py` | ~900 | 8.5/10 | Epoch-based reclamation | Disruptor mischaracterized as MS queue variant |
| `day_56_dpdk.py` | ~800 | 9/10 | Per-core mbuf caching, rte_ring | Missing RSS/Flow Director |
| `day_57_af_xdp.py` | ~700 | 8/10 | Four-ring design accurate | Outdated io_uring characterization, obsolete sysctl |
| `day_62_cpu_pinning_isolation.py` | ~800 | 9/10 | Multi-layered isolation stack | Minor: per-CPU kthreads caveat |
| `day_66_lockfree_patterns.py` | ~700 | 9/10 | SPSC ring buffer acquire/release | — |
| `day_68_tuning_checklist.py` | ~800 | 8.5/10 | Five-layer tuning stack | Dangerous mce=off; obsolete tcp_low_latency |
| `day_73_hft_architecture.py` | ~900 | 9.5/10 | Three architecture patterns, latency budgets | — |

### Concurrency — Content Files Sampled

| File | Lines | Rating | Key Strengths | Key Weaknesses |
|------|-------|--------|---------------|----------------|
| `day_04_cache_and_false_sharing.py` | ~700 | 9/10 | MESI transitions, perf c2c reference | Print banner shows wrong day number |
| `day_05_locks.py` | ~600 | 8/10 | Lock mechanics | Simulated spin lock uses Lock internally |
| `day_09_deadlocks.py` | ~700 | 8.5/10 | Four conditions, prevention strategies | — |
| `day_27_gil_deep_dive.py` | ~900 | 9/10 | ceval_gil.h, PEP 703, biased refcounting | — |
| `day_29_threads_vs_processes.py` | ~700 | 8.5/10 | Brian Goetz formula, quantitative comparison | Asyncio characterization slightly loose |
| `day_39_low_latency_patterns.py` | ~800 | 9.5/10 | Crown jewel: huge pages, pinning, NUMA, spin | — |
| `day_41_profiling.py` | ~600 | 8/10 | cProfile, py-spy, perf stat | — |
| `day_58_memory_ordering.py` | ~800 | 9/10 | Acquire/release, x86 TSO table, volatile | — |
| `day_59_lock_free_theory.py` | ~700 | 8.5/10 | Python reality check prominent | Simulated CAS lacks real contention |
| `day_64_ring_buffers.py` | ~800 | 9/10 | SPSC/MPSC/MPMC, Disruptor, wait strategies | — |
| `day_66_cap_crdts.py` | ~700 | 8/10 | CAP correct, CRDT examples | Missing PACELC framework |
| `day_73_order_matching_engine.py` | ~800 | 9/10 | Price-time priority, deterministic replay | — |
| `day_74_interview_prep.py` | ~600 | 8/10 | Rapid-fire format | Needs verbal practice, not just reading |

---

## 15. RECOMMENDED READING (Beyond the Curriculum)

### Books
- "C++ Concurrency in Action" (Anthony Williams) — Chapter 5 (memory model) is essential
- "The Art of Multiprocessor Programming" (Herlihy & Shavit) — lock-free data structures bible
- "Systems Performance" (Brendan Gregg) — perf tooling deep dive
- "What Every Programmer Should Know About Memory" (Ulrich Drepper) — cache, NUMA, TLB
- "Is Parallel Programming Hard, And, If So, What Can You Do About It?" (Paul McKenney) — RCU deep dive

### Blogs & Papers
- Jeff Preshing's blog (preshing.com) — gold standard for lock-free programming
- Martin Thompson's Mechanical Sympathy blog — LMAX Disruptor, cache-friendly design
- HRT Tech Blog, Jane Street Tech Blog — firm-specific engineering perspectives
- LMAX Disruptor paper (LMAX Exchange)
- Solarflare/Xilinx application notes on ef_vi

### Specifications
- NASDAQ ITCH 5.0 specification (publicly available)
- CME MDP3 specification
- CBOE PITCH specification
- FIX protocol specification (fixtrading.org)

### Labs
- MIT 6.5840 (formerly 6.824) distributed systems labs — Raft implementation
- Stanford CS149 parallel computing assignments

---

## Summary

**As of 2026-07-03 this curriculum will get you ~90% of the way to passing HFT systems interviews at
C++/low-latency firms.** The conceptual coverage is comprehensive, the interview question bank is
outstanding (700+ firm-tagged questions across 26 firms), the HFT contextualization is genuinely rare —
and the original biggest gap, C/C++ implementation, is now closed by a full `cpp/` track (compiling,
TSan-clean, drilled under a stub+solution harness) with a Python↔C++ language map.

**The remaining ~10% is now:** (1) hands-on Linux profiling and kernel-bypass on real hardware — the perf
work (`perf c2c`, TSC timing, DPDK/AF_XDP) can't be finished inside a repo; and (2) verbal practice — the
market-making game, mental-math, and probability rounds must be drilled *out loud, under a clock*, which
the `quant/` track scaffolds (timed generators, a scored market-making game, a readiness gate) but can't
replace. The probability / EV / mental-math track that used to be the options-MM gap now exists. A student
who completes the Python curricula, the C++ track, **and** the `quant/` track, then practices the
profiling on real Linux and the games out loud, is well-prepared across systems, C++, and options-MM
loops. (Original 2026-07-01 assessment was "70–80%, remaining 20–30% requires C/C++ practice + Linux
profiling + fixing factual errors" — the C/C++, quant, and factual-error items are done.)

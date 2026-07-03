# Action Plan — Addressing REVIEW.md Issues

**Created:** 2026-07-01
**Source:** REVIEW.md comprehensive curriculum review
**Structure:** 6 phases, ordered by priority. Each item has effort estimate and dependency info.

---

## STATUS — 2026-07-03

This plan is **substantially complete**, and the work has gone *beyond* it. Phase-level state:

| Phase | Status | Notes |
|-------|--------|-------|
| 1. Factual errors | ✅ Done | All 10 REVIEW errors + the minor fixes resolved (verified: no `mce=off`, no `tcp_low_latency`, eager-XSAVE, Nagle `has_unacked` set, ITCH 36B reconciled, cache-oblivious renamed, market-data side field). |
| 2. Missing content | ✅ Done | FPGA supp, Raft internals (`day_69b`), system-design methodology, debugging playbook, estimation, NUMA first-touch, Disruptor, BPF CO-RE all present. |
| 3. Capstone fixes | ✅ Done | Real-multicast mode, **new ITCH feed-handler capstone**, FIX SOH + session recovery, latency-labeling, lock-free atomicity notes. |
| 4. Exercise quality | ◑ Mostly | pytest harnesses for OS + Networks (24 passing); difficulty/time tags added; C++ track ships stub+`solutions/` separation by design. Concurrency still lacks a `tests/` dir. |
| 5. Behavioral & estimation | ◑ Partial | Estimation + timed drills done; behavioral/STAR still thin. |
| 6. Python↔C++ bridge | ✅ Done+ | Python-limitation warnings + C/C++ reference sections in place — and superseded by a **full `cpp/` track** (fundamentals wk0–8, concurrency wk1–8, `cpp_drills/`, `python_cpp_rosetta.md`), which was not in the original plan. |

**Beyond-plan additions (2026-07-03):** bounded MPMC queue (`cpp/concurrency/week6 day_45c`, TSan-clean),
C++ latency-measurement day (`cpp/fundamentals/week7 day_37`), and ITCH Order-Delete/attributed-Add/
Executed-with-Price + O(1) order index in the feed-handler capstone (+7 regression tests). **And a whole
new `quant/` track** (probability / EV / market-making / mental math) — 10 phases, 4 capstones (incl. the
Optiver-style timed arithmetic test, a scored market-making game, an options calculator, and a full
scored mock), and a 26-test pytest harness — which closes the "biggest strategic gap" the earlier status
named.

**Remaining open:** a concurrency `tests/` dir; a real behavioral/STAR bank (now the biggest remaining
gap); OCaml for Jane Street. Tracked in COACH_REVIEW.md Tier 3.

Item-level detail below is retained as the historical baseline.

---

## Phase 1: Fix Factual Errors (Priority: IMMEDIATE)

These are credibility-damaging bugs. Fix before studying the affected material.

**Estimated effort:** 1-2 sessions (~2-3 hours total)

| # | File | What to Fix | Effort |
|---|------|-------------|--------|
| 1.1 | `os/phase8_low_latency/content/day_68_tuning_checklist.py` | Remove `mce=off` from boot parameters. Add note: "Never disable MCE in production — hardware errors go unreported" | 10 min |
| 1.2 | `os/phase7_network_stack/content/day_57_af_xdp.py` | Remove `net.ipv4.tcp_low_latency = 1` (deleted from kernel 4.14). Also check `day_68_tuning_checklist.py` for same sysctl | 15 min |
| 1.3 | `os/phase7_network_stack/content/day_57_af_xdp.py` | Update io_uring zero-copy section: `IORING_OP_SEND_ZC` available since Linux 6.0, `IORING_OP_RECV_ZC` in development | 15 min |
| 1.4 | `os/phase5_synchronization/content/day_41_lockfree_structures.py` | Fix LMAX Disruptor description: it's a ring buffer with sequence barriers, NOT a Michael-Scott queue variant. Rewrite the paragraph to explain the distinction | 20 min |
| 1.5 | `os/phase2_scheduling/content/day_13_context_switching.py` | Update FPU save section: modern kernels (since ~4.14) use eager XSAVE instead of lazy FPU via CR0.TS (Spectre mitigations drove this change) | 20 min |
| 1.6 | `networks/phase4_tcp/exercises/exercise_day_29.py` | Fix Nagle simulation: `has_unacked` is never set to True, making the else branch dead code. Add proper ACK tracking so the simulation actually demonstrates Nagle buffering | 30 min |
| 1.7 | `networks/phase6_application_protocols/content/day_45_itch_ouch.py` + `networks/phase6_application_protocols/exercises/exercise_day_45.py` | Reconcile ITCH Add Order size: content says 36 bytes, exercise uses 32. ITCH 5.0 spec has Add Order 'A' at 36 bytes (including message type + stock locate + tracking number). Fix exercise to match | 20 min |
| 1.8 | `os/phase4_cache_cpu/exercises/exercise_day_29.py` | Fix false sharing exercise: indices 0 and 7 in int64[8] are on the SAME cache line (8 x 8 = 64 bytes). Change to indices 0 and 8 (or use int64[16] with indices 0 and 8) to actually cross cache line boundary | 15 min |
| 1.9 | `os/phase4_cache_cpu/capstone/capstone_cache_aware_data_structures.py` | Rename "cache-oblivious" to "sorted-array (binary search)" throughout. Add a comment explaining what actual cache-oblivious algorithms are (van Emde Boas layout) for reference | 15 min |
| 1.10 | `networks/phase5_udp_multicast/capstone/capstone_market_data_feed.py` | Fix `OrderBook.apply()` — remove `price < 100` heuristic for side determination. Make `side` a required parameter. Update all callers | 20 min |

**Additional minor fixes discovered during review:**

| # | File | What to Fix | Effort |
|---|------|-------------|--------|
| 1.11 | `concurrency/*/content/day_*.py` (multiple) | Fix day number inconsistency in `__main__` print banners — day_04 prints "DAY 59", day_05 prints "DAY 3", etc. Audit all content files and fix banners to match actual day numbers | 45 min |
| 1.12 | `os/phase7_network_stack/content/day_57_af_xdp.py` | Remove obsolete `net.ipv4.tcp_low_latency = 1` sysctl reference (same as 1.2 but ensure all occurrences) | 10 min |
| 1.13 | `os/phase5_synchronization/exercises/exercise_day_41.py` | Fix race condition: stats accumulation `total_attempts[0] += attempts` from multiple threads without synchronization | 10 min |
| 1.14 | `os/phase7_network_stack/capstone/capstone_market_data_handler.py` | Switch `time.time_ns()` to `time.monotonic_ns()` for latency measurement (wall-clock time subject to NTP slewing) | 10 min |

---

## Phase 2: Add Missing Content — HIGH Priority Topics

These are topics that interviewers at target firms actively ask about.

**Estimated effort:** 3-4 sessions (~6-8 hours total)

### 2.1 FPGA-CPU Interface Supplementary Topic
- **Where:** `os/supplementary/content/supp_fpga_cpu_interface.py` (new file)
- **Why:** Headlands, Jump, Citadel ask about this. Currently only in interview questions, no content.
- **Content to cover:**
  - PCIe BAR registers and MMIO for device communication
  - DMA to host memory (CMA — Contiguous Memory Allocator)
  - FPGA-based feed handlers and order entry
  - Latency comparison: FPGA (~1-5us tick-to-trade) vs DPDK (~5-20us) vs kernel (~50-200us)
  - How software engineers interface with FPGA teams
  - Xilinx Alveo, Intel Stratix, Achronix Speedster references
- **Effort:** 1.5 hours
- **Add to:** OS SCHEDULE.md supplementary topics table

### 2.2 Raft Consensus Internals
- **Where:** `concurrency/week8_distributed/content/day_69b_raft_internals.py` (new file, or expand existing day_69)
- **Why:** DE Shaw, Rubrik, Five Rings ask about this. Current day_69 covers generic leader election (bully algorithm) but not Raft.
- **Content to cover:**
  - Raft leader election protocol (terms, RequestVote RPC)
  - Log replication (AppendEntries RPC, commit index)
  - Safety properties and proofs (election safety, leader completeness)
  - Comparison with Paxos (Raft is easier to understand, Paxos more flexible)
  - Joint consensus for membership changes
  - Real-world: etcd, CockroachDB, TiKV
  - Interview Q&A: "Walk through what happens when the leader crashes mid-replication"
- **Effort:** 1.5 hours
- **Add to:** Concurrency SCHEDULE.md Phase 9 table

### 2.3 System Design Methodology
- **Where:** `cross_curriculum/system_design_methodology.py` (new directory + file)
- **Why:** Citadel, Jane Street, HRT all ask system design. Students need a framework, not just component knowledge.
- **Content to cover:**
  - 45-minute system design answer structure (clarify → estimate → high-level → deep-dive → tradeoffs)
  - HFT system archetypes:
    - Market data pipeline (NIC → parser → normalizer → strategy → OMS)
    - Order routing (risk check → smart router → exchange gateway → ack path)
    - Position/risk management (real-time P&L, margin calculation)
    - Reconciliation (trade drops, exchange vs internal state)
  - Latency budget estimation per component
  - Drawing architecture diagrams: colo racks, cross-connects, A/B feeds, failover paths
  - 5 practice problems with model answers
- **Effort:** 2 hours
- **Add to:** All three SCHEDULE.md files as cross-curriculum supplement

### 2.4 Structured Debugging Playbook
- **Where:** `cross_curriculum/debugging_playbook.py` (new file)
- **Why:** Jane Street, HRT, QRT love "how would you debug X" questions. No systematic methodology taught.
- **Content to cover:**
  - Symptom categorization: latency spike, packet loss, throughput drop, CPU spike, memory leak
  - Tool hierarchy per symptom:
    - Latency spike: `perf record` → flamegraph → `perf sched` → `cyclictest` → `ftrace`
    - Packet loss: `ethtool -S` → `ss -s` → `netstat -su` → `tcpdump` → `perf c2c`
    - CPU spike: `top/htop` → `perf top` → `perf record` → `strace -c`
    - Memory: `/proc/meminfo` → `numastat` → `perf mem` → `valgrind`
  - Elimination methodology (binary search the problem space)
  - 10 practice scenarios with step-by-step walkthroughs:
    - "p99 latency spiked from 5us to 50us at 2pm"
    - "Losing 0.1% of market data packets"
    - "Orders arriving in bursts"
    - "Thread CPU usage is 100% but throughput is low"
    - etc.
- **Effort:** 1.5 hours
- **Add to:** All three SCHEDULE.md files

### 2.5 First-Touch NUMA Allocation
- **Where:** `os/phase3_memory/content/day_24_numa.py` (edit existing file)
- **Why:** Jump, HRT, Graviton ask about this. Currently implicit but not explicitly taught.
- **Content to add:**
  - Explain first-touch policy: physical page allocated on first access, NOT at mmap/malloc time
  - Common pitfall: allocating memory before pinning threads → all memory on node 0
  - Fix patterns: `numactl --interleave=all` for init, then `set_mempolicy(MPOL_BIND)` per thread
  - Pre-faulting with `MAP_POPULATE` after thread pinning
  - Demo showing wrong-node allocation and latency impact
- **Effort:** 30 min

### 2.6 LMAX Disruptor Deep Dive
- **Where:** Expand `concurrency/week7_lock_free/content/day_64_ring_buffers.py` OR create new supplementary file
- **Why:** HRT, Jump ask about this. Currently mentioned but not fully explained.
- **Content to add:**
  - Disruptor vs traditional queue: no locks, no CAS on the critical path (single producer)
  - Sequence barriers and the cursor/gating mechanism
  - Multi-consumer coordination (EventProcessors tracking their own sequence)
  - Wait strategies in detail (BusySpin, Yield, Sleep, Block) with latency/CPU tradeoff
  - Batching: process all available events up to the cursor
  - Why it's faster: mechanical sympathy (sequential memory access, no false sharing, no lock contention)
- **Effort:** 45 min

### 2.7 BPF CO-RE Section
- **Where:** `os/phase9_advanced/content/day_70_*.py` (edit existing eBPF file)
- **Why:** QRT, Graviton ask about eBPF at depth where CO-RE awareness matters.
- **Content to add:**
  - BPF CO-RE: Compile Once, Run Everywhere
  - BTF (BPF Type Format) for portable struct access
  - `bpf_core_read()` vs direct pointer dereference
  - libbpf skeleton API
  - Why this matters: eBPF programs that work across kernel versions without recompilation
- **Effort:** 30 min

---

## Phase 3: Fix Capstone Issues

**Estimated effort:** 2-3 sessions (~4-5 hours total)

### 3.1 Add Real Multicast to Market Data Feed Capstone (Networks Phase 5)
- **File:** `networks/phase5_udp_multicast/capstone/capstone_market_data_feed.py`
- **Problem:** Uses in-memory queues, student never touches real sockets
- **Fix:** Add a "real networking" mode alongside the simulation:
  - Publisher process: `socket(AF_INET, SOCK_DGRAM)` → `setsockopt(IP_MULTICAST_TTL)` → `sendto()`
  - Subscriber process: `socket()` → `setsockopt(IP_ADD_MEMBERSHIP)` → `setsockopt(SO_RCVBUF)` → `recvfrom()`
  - Binary message format using `struct.pack/unpack`
  - Sequence number gap detection on real UDP
  - Keep simulation mode as fallback for environments without multicast
- **Effort:** 1.5 hours

### 3.2 Create ITCH Feed Handler Capstone (Networks Phase 6)
- **File:** `networks/phase6_application_protocols/capstone/capstone_itch_feed_handler.py` (new file)
- **Why:** ITCH parsing is the #1 coding question at HFT firms. No existing capstone covers this end-to-end.
- **Content:**
  - SoupBinTCP framing (2-byte length prefix)
  - ITCH 5.0 message type dispatch (Add Order, Execute, Cancel, Replace, Trade)
  - Order book construction from ITCH messages (bid/ask price levels, quantity tracking)
  - Best bid/offer (BBO) calculation
  - Statistics: messages/sec, book depth, top-of-book changes
  - Optional: feed from a file of raw binary messages (downloadable ITCH sample data exists)
- **Effort:** 2 hours

### 3.3 Fix FIX Engine Capstone Delimiter
- **File:** `networks/phase6_application_protocols/capstone/capstone_fix_engine.py`
- **Fix:** Add constant `SOH = '\x01'` and use it throughout. Keep `|` as display format but compute CheckSum with SOH. Add note explaining the difference.
- **Effort:** 30 min

### 3.4 Fix Low-Latency Receiver Latency Labeling
- **File:** `networks/phase9_low_latency_networking/capstone/capstone_low_latency_receiver.py`
- **Fix:** Rename "Wire-to-Application Latency" to "Software Pipeline Latency". Add section explaining how hardware timestamps (SO_TIMESTAMPNS, NIC PTP) differ from `time.perf_counter_ns()` measurements.
- **Effort:** 15 min

### 3.5 Fix Concurrency Capstone Atomicity Issues
- **File:** `concurrency/week7_lock_free/capstone/capstone_lock_free_library.py`
- **Fixes:**
  - TreiberStack: make size tracking atomic with CAS, or remove size() and document why
  - MichaelScottQueue: add prominent comment that all three "CAS" operations share one lock, making this effectively lock-based. Add a note about what would change in C++ with real atomics
- **Effort:** 30 min

---

## Phase 4: Improve Exercise Quality

**Estimated effort:** 4-5 sessions (~8-10 hours total)

### 4.1 Add pytest Test Harnesses to Critical Exercises
- **Scope:** Create `tests/` directories in each curriculum with pytest files for the most important exercises
- **Priority exercises to add tests for:**
  - Networks: exercise_day_29 (Nagle), exercise_day_38 (market data), exercise_day_45 (ITCH), exercise_day_66 (DPDK mbuf pool)
  - OS: exercise_day_22 (huge pages), exercise_day_29 (false sharing), exercise_day_37 (futex), exercise_day_41 (lock-free), exercise_day_66 (SPSC)
  - Concurrency: exercise_day_27 (GIL), exercise_day_58 (memory ordering), exercise_day_64 (ring buffers), exercise_day_73 (matching engine)
- **Test pattern:** Import the exercise module, call solution functions with known inputs, assert outputs. For concurrency exercises, add stress tests with threading.
- **Effort:** 4-5 hours (12-15 test files)

### 4.2 Add Edge Case Tests to Binary Protocol Exercises
- **Files:** `networks/phase6_application_protocols/exercises/exercise_day_44.py`, `exercise_day_45.py`, `exercise_day_46.py`
- **Add test cases for:**
  - Empty payload
  - Truncated messages (partial header, partial body)
  - Invalid message type bytes
  - Maximum field values (uint32_max prices, uint64_max quantities)
  - Messages at exact buffer boundary
- **Effort:** 1 hour

### 4.3 Add Time Pressure Guidance
- **Scope:** Add a comment block at the top of each exercise file:
  ```python
  # INTERVIEW SIMULATION:
  # Easy exercises: 10 minutes
  # Medium exercises: 20 minutes
  # Hard exercises: 30 minutes
  # Set a timer. No peeking at solutions until time is up.
  ```
- **Also add difficulty tags:** `# Difficulty: Easy/Medium/Hard` to each exercise
- **Effort:** 2 hours (across ~80 exercise files — can be scripted)

### 4.4 Separate Solutions from Exercise Files
- **Approach:** Move solutions to a `solutions/` directory mirroring the exercise structure. Leave `# See solutions/phase4_tcp/solution_day_29.py` pointers in exercise files.
- **Alternative (simpler):** Add a `SOLUTIONS_BELOW` marker with a large visual separator (80 `#` characters) so the student sees a clear "stop here" boundary when scrolling.
- **Effort:** 3 hours for full separation, 1 hour for separator approach
- **Recommendation:** Start with the separator approach — lower effort, same learning benefit

### 4.5 Replace Duplicate SPSC Ring Buffer Exercises
- **Problem:** SPSC ring buffer is implemented 3 times across curricula (OS days 41, 56, 66)
- **Fix:** Keep the best implementation (day_66), replace the other two with:
  - Day 41: Hazard pointer implementation exercise
  - Day 56: Memory-mapped I/O ring buffer exercise (using mmap for IPC between processes)
- **Effort:** 2 hours

---

## Phase 5: Add Behavioral & Estimation Content

**Estimated effort:** 1-2 sessions (~2-3 hours total)

### 5.1 Behavioral Interview Prep Section
- **Where:** Add to each curriculum's interview prep day (Networks day_79, OS day_75, Concurrency day_74)
- **Content:**
  - 10 common behavioral questions at HFT firms
  - STAR format structure (Situation, Task, Action, Result)
  - How to use capstone projects as behavioral examples
  - Firm-specific behavioral styles:
    - Jane Street: "Tell me about a technically challenging project"
    - Two Sigma: "Describe debugging under pressure"
    - Optiver: Collaborative problem-solving assessment
    - Citadel: "How do you approach learning a new domain?"
- **Effort:** 45 min per file × 3 = 2.25 hours

### 5.2 Back-of-Envelope Estimation Practice
- **Where:** `cross_curriculum/estimation_practice.py` (new file)
- **Content:**
  - "How many bytes/sec does CME market data generate?" (answer: ~2-5 GB/s across all channels)
  - "What's the minimum latency from Chicago to New Jersey?" (answer: ~4ms fiber, ~3.9ms microwave)
  - "How many ITCH messages does NASDAQ send per day?" (answer: ~10-20 billion on busy days)
  - "How much memory does an order book for 8000 instruments need?" (estimate from price levels × entries × field sizes)
  - "What's the cost of a TLB miss in tick-to-trade time?" (answer: 4KB page walk = ~50ns = ~10% of a 500ns budget)
  - 10-15 estimation problems with worked solutions
- **Effort:** 1 hour

---

## Phase 6: Python Limitation Mitigations

**Estimated effort:** 3-4 sessions (~6-8 hours total)

### 6.1 Add Python Limitation Warnings Consistently
- **Scope:** Audit all content files in OS Phase 5 (synchronization), OS Phase 8 (low-latency), Concurrency Phase 8 (lock-free) for missing Python limitation warnings
- **Pattern:** Add a prominent block at the top of any file that simulates hardware-level behavior:
  ```python
  # ⚠ PYTHON LIMITATION: This demo simulates [X] using [Y].
  # In production C/C++, you would use [Z] instead.
  # The GIL makes this "work" but masks real concurrency issues.
  # See the C/C++ pseudocode section at the end for the real implementation.
  ```
- **Effort:** 2 hours

### 6.2 Add C/C++ Pseudocode Sections to Key Files
- **Scope:** Add a `# === C/C++ REFERENCE ===` section at the end of the most interview-critical files showing the equivalent C++ code
- **Priority files (15 files):**
  - Concurrency: day_58 (memory ordering → `std::atomic` + `memory_order`), day_59 (CAS → `compare_exchange_weak`), day_64 (ring buffer → `std::atomic<uint64_t>`)
  - OS: day_36 (spinlock → `__atomic_test_and_set`), day_37 (futex → `syscall(SYS_futex, ...)`), day_66 (SPSC → `std::atomic` with `memory_order_release/acquire`)
  - Networks: day_45 (ITCH parser → `memcpy` + `ntohs/ntohl`), day_53 (epoll → `epoll_create1/epoll_ctl/epoll_wait`), day_66 (DPDK → `rte_mbuf` + `rte_eth_rx_burst`)
- **Effort:** 3-4 hours (15 × 15 min each)

### 6.3 Add C Reference Numbers to Benchmark Exercises
- **Scope:** In exercises that benchmark Python performance, add comments with expected C/C++ numbers for comparison
- **Example:**
  ```python
  # Python struct.unpack: ~1-5us per ITCH message
  # C memcpy-based parser: ~50-200ns per ITCH message
  # The 10-50x gap is Python interpreter overhead, not protocol overhead
  ```
- **Priority:** exercise_day_44 (FIX), exercise_day_45 (ITCH), exercise_day_29 (false sharing benchmark), exercise_day_22 (TLB stride)
- **Effort:** 1 hour

---

## Execution Schedule

### Sprint 1 (Session 1-2): Factual Errors
- All items from Phase 1 (1.1-1.14)
- Quick wins, highest credibility impact
- **Estimated time:** 2-3 hours

### Sprint 2 (Session 3-5): Missing Content
- Phase 2 items: FPGA supplement, Raft, system design methodology, debugging playbook
- These are new files, most impactful for interview readiness
- **Estimated time:** 6-8 hours

### Sprint 3 (Session 6-8): Capstone Fixes
- Phase 3 items: real multicast, ITCH capstone, FIX delimiter, labeling fixes
- **Estimated time:** 4-5 hours

### Sprint 4 (Session 9-12): Exercise Quality
- Phase 4 items: test harnesses, edge cases, time guidance, solution separation
- Largest effort block but improves day-to-day learning quality
- **Estimated time:** 8-10 hours

### Sprint 5 (Session 13-14): Behavioral & Estimation
- Phase 5 items: behavioral prep, estimation practice
- Smaller effort, fills soft-skill gaps
- **Estimated time:** 2-3 hours

### Sprint 6 (Session 15-17): Python Mitigations
- Phase 6 items: limitation warnings, C/C++ pseudocode, reference numbers
- Important for bridging Python→C++ interview gap
- **Estimated time:** 6-8 hours

---

## Total Effort Summary

| Phase | Items | Estimated Hours | Priority |
|-------|-------|----------------|----------|
| Phase 1: Factual Errors | 14 | 2-3 | IMMEDIATE |
| Phase 2: Missing Content | 7 | 6-8 | HIGH |
| Phase 3: Capstone Fixes | 5 | 4-5 | HIGH |
| Phase 4: Exercise Quality | 5 | 8-10 | MEDIUM |
| Phase 5: Behavioral/Estimation | 2 | 2-3 | MEDIUM |
| Phase 6: Python Mitigations | 3 | 6-8 | MEDIUM |
| **TOTAL** | **36 items** | **~28-37 hours** | |

At 2-3 hours per session, this is **~12-17 sessions** of focused work.

---

## Success Criteria

Target scores from the original plan, with the 2026-07-03 achieved column:

| Dimension | Original | Target | Achieved (2026-07-03) |
|-----------|----------|--------|-----------------------|
| Content Accuracy | B+/8.5 | A/9.5 | ~A-/9 (all listed factual errors fixed) |
| Exercise Quality | B/7 | A-/8.5 | ~B+/8 (pytest for OS+Networks; C++ stub+solution harness; concurrency `tests/` still open) |
| Capstone Realism | B-/8.5 | B+/9 | ~B+/9 (ITCH feed-handler + FIX recovery + real-multicast mode) |
| Interview Readiness | B/8/C+ | A-/9/B+ | ~A-/9 for C++/systems firms (C++ track closes the coding-round gap); options-MM still gated by the missing probability track |

The original plan noted the residual gap would always be "practice in C/C++ on real Linux hardware." Half
of that is now closed inside the repo — a full C++ track exists — but the **hardware** half stands: the
perf/measurement work (`perf c2c`, real TSC timing, kernel-bypass) still requires a real Linux box, and
the pure options/market-making firms still require the (not-yet-built) probability + mental-math track.

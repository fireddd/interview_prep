# HFT Interview-Prep Curriculum — Comprehensive Coach's Review

**Reviewers:** four independent passes (concurrency, networks, OS, program-level), each reading the
actual content/exercises/capstones — every capstone in full — graded against what the named target
HFT/quant firms actually test. Coverage is a deep sample, not all 525 files; treat the *patterns* as
authoritative and the per-file bug list as a starting set.

## Executive verdict

| Track | Score | One-line |
|---|---|---|
| Concurrency | 8/10 | Broad, interview-accurate, best-in-class honesty about Python's limits; a few real capstone bugs |
| Networks | 8/10 | Strongly HFT-tuned, protocol formats largely correct; depth gaps in FIX recovery / vendor stacks / FPGA |
| Operating Systems | 8/10 | Deepest track; two files over-claim hardware effects Python can't show |
| **Program as a whole** | ~5.5/10 | Excellent *systems knowledge*; incomplete as a *complete offer-getting program* |

**Thesis:** Outstanding systems-fundamentals body of work, unusually honest about where Python simulates
rather than demonstrates. "Will it get the student hired?" depends on **which firms**, and as a
standalone program it had three strategic holes: **no C++/OCaml coding track**, **no probability /
market-making / mental-math prep**, and **no mock-interview / readiness loop**. (The last one is now
addressed — see Changelog.)

**Segment by firm type (the key coaching insight):**
- **Python-heavy quant/research** (Two Sigma, AQR, DE Shaw, WorldQuant, Squarepoint, Point72, Rubrik,
  Citadel research): strong fit. This + probability + mocks ≈ ready.
- **C++ low-latency shops** (HRT, Jump, Optiver, IMC, Tower, Headlands, Akuna, Flow Traders, Citadel
  Securities core): concepts strong, coding round unprepared — the lock-free/atomics material is
  simulated Python; the live coding round is C++. Must add a C++ track.
- **Options / market-making** (Optiver, IMC, SIG, Akuna, Five Rings, Jane Street): probability / EV /
  market-making games / timed mental math are a hard gate — historically zero coverage. Jane Street also
  codes in OCaml (uncovered).

---

## 1. Concurrency — 8/10
**Strengths:** best-in-class Python-honesty (every lock-free file has a `PYTHON LIMITATION WARNING`,
"CAS simulated with a tiny lock", real C/C++ `std::atomic`+`memory_order` references). Strong: GIL
(`day_27`), memory ordering/TSO (`day_58`), CAS/ABA (`day_60`), Treiber + Michael-Scott, SPSC/Disruptor
(`day_64`), false sharing (`day_04`). Excellent firm-tagged question bank.

**Concrete errors:**
- [Med/High] `week8_distributed/capstone/capstone_distributed_kv_store.py` — naive `hash % len(live)`
  sharding remaps all keys on node loss; no replication (node death = data loss); `DistributedLock`
  defined but not wired into the transfer saga (TOCTOU race). **[FIXED]**
- [Med] `week8_distributed/content/day_69b_raft_internals.py` — sim appends unconditionally, no
  `prevLogIndex/prevLogTerm` check, never shows log divergence/repair (what DE Shaw/Five Rings probe).
  Prose/Q&A correct. *(open — Tier 2)*
- [Low] exercise header/title mislabels (`exercise_day_64` said "Day 62"; `exercise_day_04` said
  "Day 59"), int-size math contradiction, dead SPSC block. **[FIXED]**

**Gaps (thin):** hazard pointers / epoch reclamation (Headlands, Quantbox ask you to implement);
MPMC ring buffer (HRT, Headlands, Five Rings); linearizability-proof depth.

**Capstones:** `lock_free_library` strong (honest, stress-tested); `distributed_kv_store` was
design-flawed **(now fixed)**.

## 2. Networks — 8/10
**Strengths:** HFT-tuned; protocol sizes check out (ITCH `A`=36/`P`=44/`D`=19/`O`=49; MoldUDP64 hdr=20;
6-byte ns timestamp; 4-dp price). Strong UDP multicast + market data (A/B, gap recovery). Kernel-bypass
honestly labeled sim + C reference.

**Concrete errors:**
- [Med] `phase6/capstone/capstone_fix_engine.py` serialized the body with a pure numeric tag sort,
  putting 34 before 35 — real FIX requires 35=MsgType first. **[FIXED]**
- [Low] Python parse-timing benchmarks not authoritative (caveated). [Low] market-data capstone is
  in-memory, not real multicast (disclosed).

**Gaps:** FIX session recovery (ResendRequest/SequenceReset-GapFill/PossDup) thin; Solarflare
Onload/ef_vi/TCPDirect only name-dropped; FPGA/tick-to-trade thin; L3/queue-position light. *(open — Tier 2)*

**Capstones:** `market_data_feed` solid (in-memory); `fix_engine` good (recovery gap remains);
`low_latency_receiver` strong (real UDP, SPSC ring, p50/p99/p99.9).

## 3. Operating Systems — 8/10
**Strengths:** deepest track. DPDK/AF_XDP/Onload, TSC/PTP timestamping, NUMA, huge pages, futexes,
memory ordering, side-channels, FPGA supplement. `day_33_memory_ordering` and `day_37_futexes` are
interview-gold.

**Concrete errors:**
- [Med] `phase4/capstone/capstone_cache_aware_data_structures.py` attributed benchmark wins to hardware
  cache/prefetch effects CPython can't isolate (interpreter dispatch dominates). **[FIXED — disclaimer added]**
- [Med] `phase4/content/day_29_false_sharing.py` claimed the effect is "clearly visible" though
  interpreter overhead masks it. **[FIXED — honest caveat added]**
- [Low] `phase8/content/day_62_cpu_pinning_isolation.py` used cgroups v1 layout. **[FIXED — v2 added]**
- [Low] `idle=poll` recommended without caveat (max power → thermal throttling → more jitter) in
  `day_07`/`day_16`/`day_62`. **[FIXED — caveats added]**

**Gaps:** no cohesive lock-free-structures day; no standalone NUMA deep-dive capstone; real atomics/CAS
by reference only (inherent Python limit). *(open — Tier 2)*

**Capstones:** `futex_from_scratch` strong (real `SYS_futex` via ctypes); `cache_aware_data_structures`
ok **(now honestly caveated)**; `low_latency_gateway` strong architecture.

---

## 4. Program-level — strategic risks

**Interview-format coverage:**

| Format | Status | Note |
|---|---|---|
| Systems fundamentals (conc/os/net) | Strong | the core |
| Low-latency system design | Strong | `system_design_methodology.py` + capstones |
| "How would you debug X" | Strong | `debugging_playbook.py` |
| Back-of-envelope estimation | **Upgraded** | `estimation_practice.py` — now 23 problems + timed drill |
| Concurrency coding (LeetCode) | **Upgraded** | new `leetcode_concurrency.py` — 6 problems, self-checking, timed |
| General DS&algo coding | Missing | use NeetCode/LeetCode alongside |
| Probability / EV / market-making games | Missing | biggest gap for options/MM firms |
| Timed mental-math drills | Missing | Optiver 80-in-8, SIG sequences |
| Behavioral / STAR | Thin | small section in interview-prep day files |
| C++ / OCaml coding | Missing | program is 100% Python |
| Mock interviews / timed practice + scoring | **Added** | new `mock_interview.py` — profiles, timing, scorecard, readiness gate |
| Readiness self-assessment | **Added** | `mock_interview.py` verdict: ≥80% overall & no section <60% |

**The Python-vs-C++ problem (biggest single risk):** half the target list codes low-latency in C++;
Jane Street in OCaml. The lock-free/atomics/memory-ordering material is simulated Python — fine for the
conversation, insufficient for the coding screen. Needs a C++ bridge track + a per-firm language map.

**Question-bank caution:** firm attributions ("— HRT (Day 4)") read as fact but are largely
unverifiable. Frame as "representative of the *style* firm X asks," not "asked verbatim."

**`cross_curriculum/`:** debugging (strong), estimation (now stronger), system design (solid). Still
missing: probability/brainteasers, market-making games, mental-math, a real behavioral/STAR bank, C++
bridge, portfolio/GitHub guide, company one-pagers.

---

## Priority action list

**Tier 1 — correctness bugs (all now FIXED this session):** KV sharding+replication+lock;
false-sharing + cache-capstone honesty disclaimers; FIX field ordering; cgroups v2 + `idle=poll`
caveats; exercise mislabels/dead code.

**Tier 2 — depth additions (open):** FIX session recovery; Solarflare Onload/ef_vi; FPGA tick-to-trade;
hazard-pointer + MPMC implementations; Raft log-repair; cohesive lock-free-structures day; NUMA
capstone; C/asm companion snippets for atomics/fences.

**Tier 3 — strategic (partially addressed):**
- **[DONE]** Mock-interview + scoring + readiness gate (`mock_interview.py`).
- **[DONE]** Timed estimation drill + more problems (`estimation_practice.py`).
- **[DONE]** Timed, self-checking LeetCode-concurrency set (`leetcode_concurrency.py`).
- **[Open]** Probability / market-making-games / mental-math track.
- **[Open]** C++ bridge track + per-firm language map.
- **[Open]** Behavioral/STAR bank; reframe firm attributions; portfolio/GitHub guide.

---

## Changelog — addressed in this session

**Concrete-error fixes (Tier 1):**
- `concurrency/week8_distributed/capstone/capstone_distributed_kv_store.py` — consistent-hashing ring
  with virtual nodes + `REPLICATION=2`; writes to all live replicas, reads from first live replica so a
  node loss no longer remaps/loses keys; `DistributedLock` wired into `make_transfer_saga` (acquire
  first, release on success, compensate-release on failure). Verified: `account_A` survives node loss.
- `networks/phase6_application_protocols/capstone/capstone_fix_engine.py` — `serialize()` now emits
  35=MsgType first, then canonical header order (49,56,34,52), then remaining tags. Verified round-trip.
- `os/phase4_cache_and_cpu/capstone/capstone_cache_aware_data_structures.py` — added an explicit HONESTY
  DISCLAIMER (CPython overhead dominates; use `perf c2c`/`perf stat` on a C port).
- `os/phase4_cache_and_cpu/content/day_29_false_sharing.py` — replaced "clearly visible" with an honest
  caveat about interpreter overhead masking the effect.
- `os/phase8_low_latency/content/day_62_cpu_pinning_isolation.py` — added cgroups v2 unified-hierarchy
  equivalents (`cpuset.cpus.partition=root`, `cgroup.procs`), noted `isolcpus` is legacy.
- `os/phase1_foundations/content/day_07_boot_process.py`, `os/phase2_scheduling/content/day_16_low_latency_scheduling.py`
  — added `idle=poll` caveats (max power → thermal throttling → more jitter; prefer max_cstate=1 / PM-QoS).
- `concurrency/week7_lock_free/exercises/exercise_day_64.py` & `week1_foundations/exercises/exercise_day_04.py`
  — fixed run-file/title mislabels, int-size math, removed dead SPSC block.

**New / upgraded interview-practice tooling (Tier 3):**
- `cross_curriculum/mock_interview.py` — NEW. Timed, scored mock loop with 3 profiles (hft_systems,
  market_making, quant_dev), per-section rubric grading, and a readiness gate (≥80% overall & no
  section <60%). Orchestrates the sibling tools.
- `cross_curriculum/leetcode_concurrency.py` — NEW. The 6 canonical LC concurrency problems (1114,
  1115, 1116, 1117, 1195, 1226) with stubs, hidden reference solutions, and concurrent validators
  (incl. deadlock-freedom + fork mutual-exclusion for dining philosophers) + a timed runner.
- `cross_curriculum/estimation_practice.py` — UPGRADED. 15 → 23 problems, plus `run_timed_drill()`
  (per-problem clock + self-scoring + readiness message).

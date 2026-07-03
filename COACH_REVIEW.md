# HFT Interview-Prep Curriculum — Comprehensive Coach's Review

**Reviewers:** four independent passes (concurrency, networks, OS, program-level), each reading the
actual content/exercises/capstones — every capstone in full — graded against what the named target
HFT/quant firms actually test. Coverage is a deep sample; treat the *patterns* as authoritative and the
per-file bug list as a starting set.

> **STATUS — 2026-07-03 (updated).** The single biggest hole this review named — *no C++ coding track* —
> is now filled: a full **`cpp/` track** exists (`cpp/fundamentals/` week0 on-ramp + weeks 1–8;
> `cpp/concurrency/` weeks 1–8) plus **`cross_curriculum/cpp_drills/`** (7 timed stub+solution drills)
> and **`python_cpp_rosetta.md`** (a Python↔C++ concept map with per-topic fidelity labels). Every `.cpp`
> compiles clean under `-std=c++20 -Wall -Wextra`; the lock-free files are ThreadSanitizer-clean. The
> Tier-1 correctness bugs are fixed, and most Tier-2 depth items (hazard pointers, **bounded MPMC**,
> seqlock, FIX session recovery, Raft log-repair, a C++ perf/measurement day, the ITCH feed-handler
> capstone incl. Order-Delete) have landed. The **probability / market-making / mental-math gate is now
> covered too** — a new top-level **`quant/` track** (10 phases, 4 capstones incl. an Optiver-style timed
> arithmetic test, a scored market-making game, and a full mock; 26-test pytest harness). All three
> original strategic holes are filled; residual gaps are OCaml and a deeper behavioral/STAR bank. See the
> three Changelog sections at the bottom.

## Executive verdict

| Track | Score | One-line |
|---|---|---|
| Concurrency (Python) | 8.5/10 | Broad, interview-accurate, best-in-class honesty about Python's limits; capstone bugs fixed |
| Networks | 8.5/10 | Strongly HFT-tuned, protocol formats correct; FIX recovery + ITCH-Delete now covered |
| Operating Systems | 8.5/10 | Deepest track; the two over-claim files now carry honest caveats |
| **C++ (fundamentals + concurrency + drills)** | 8/10 | Idiomatic C++17/20, compiles clean, deep on memory model / lock-free / cache / allocators; concurrency weeks 4–5/7–8 are low-yield-for-HFT ported material |
| **Quant (probability / EV / market-making / mental math)** | 8/10 | New `quant/` track: 10 phases, mental-math + probability + EV + distributions + random processes + brainteasers + market-making + options + a scored timed mock; runnable & test-covered |
| **Program as a whole** | ~8.5/10 | A near-complete offer-getting program across systems, C++, AND options-MM firms; residual gaps are behavioral/STAR depth and OCaml |

**Thesis:** Outstanding systems-fundamentals body of work, unusually honest about where Python simulates
rather than demonstrates — now paired with a real C++ coding track (the live coding round) AND a
probability / market-making / mental-math track (the options-MM gate). **All three of the original
strategic holes are now filled** — C++ coding, the mock-interview / readiness loop, and the
quant/market-making track. Residual: OCaml (Jane Street's language) and a deeper behavioral/STAR bank.

**Segment by firm type (the key coaching insight):**
- **Python-heavy quant/research** (Two Sigma, AQR, DE Shaw, WorldQuant, Squarepoint, Point72, Rubrik,
  Citadel research): strong fit. This + probability + mocks ≈ ready.
- **C++ low-latency shops** (HRT, Jump, Optiver, IMC, Tower, Headlands, Akuna, Flow Traders, Citadel
  Securities core): now addressable — the `cpp/` track teaches the memory model, atomics, lock-free
  (Treiber, Michael-Scott, hazard pointers, bounded MPMC, seqlock), cache, move semantics and allocators
  for real, with `cpp_drills/` timed under a stub+solution harness. Do `cpp/fundamentals` + the drills +
  concurrency weeks 1–3/6; skim concurrency weeks 4/5/7/8 (ported async/distributed material, low-yield
  for HFT). Pair with real Linux hardware for the perf work.
- **Options / market-making** (Optiver, IMC, SIG, Akuna, Five Rings, Jane Street): now addressable — the
  new `quant/` track covers the timed arithmetic screen (Optiver 80-in-8 style, with a generator+grader
  capstone), probability/EV/Bayes, distributions, random processes, brainteasers + Kelly, a scored
  **market-making game** capstone, options/parity/Greeks, and a full timed mock with a readiness gate.
  Jane Street's OCaml coding round is still uncovered (use `cpp/` for the language-agnostic systems prep).

---

## 1. Concurrency — 8.5/10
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

**Gaps (thin):** in *Python*, hazard pointers / epoch reclamation and MPMC are still simulation-only
(inherent GIL limit) — but both are now implemented **for real in the C++ track**: hazard pointers in
`cpp/concurrency/week6 day_45b`, and a bounded MPMC (Vyukov array) in `cpp/concurrency/week6 day_45c`.
Remaining thin spot: linearizability-proof depth.

**Capstones:** `lock_free_library` strong (honest, stress-tested); `distributed_kv_store` was
design-flawed **(now fixed)**.

## 2. Networks — 8.5/10
**Strengths:** HFT-tuned; protocol sizes check out (ITCH `A`=36/`P`=44/`D`=19/`O`=49; MoldUDP64 hdr=20;
6-byte ns timestamp; 4-dp price). Strong UDP multicast + market data (A/B, gap recovery). Kernel-bypass
honestly labeled sim + C reference.

**Concrete errors:**
- [Med] `phase6/capstone/capstone_fix_engine.py` serialized the body with a pure numeric tag sort,
  putting 34 before 35 — real FIX requires 35=MsgType first. **[FIXED]**
- [Low] Python parse-timing benchmarks not authoritative (caveated). [Low] market-data capstone is
  in-memory, not real multicast (disclosed).

**Gaps:** FIX session recovery **now implemented** (ResendRequest / SequenceReset-GapFill / PossDup +
OrigSendingTime, run-collapsing) in `capstone_fix_engine.py`; an **ITCH feed-handler capstone**
(`capstone_itch_feed_handler.py`) now covers Add/Delete/Execute/Cancel/Replace incl. Order-Delete ('D'),
attributed-Add ('F'), Executed-with-Price ('C') and an O(1) `order_ref→stock` index. Still thin:
Solarflare Onload/ef_vi/TCPDirect beyond the vendor supplement; FPGA/tick-to-trade; L3/queue-position.

**Capstones:** `market_data_feed` solid (in-memory); `fix_engine` strong (recovery now covered);
`itch_feed_handler` strong (full message set, self-verifying); `low_latency_receiver` strong
(real UDP, SPSC ring, p50/p99/p99.9).

## 3. Operating Systems — 8.5/10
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
| Probability / EV / market-making games | **Added** | `quant/` phases 3-8 + a scored market-making-game capstone |
| Timed mental-math drills | **Added** | `quant/` phase 1 + Optiver-80-in-8 generator/grader capstone |
| Behavioral / STAR | Thin | small section in interview-prep day files — **now the biggest remaining gap** |
| C++ coding | **Added** | full `cpp/` track (fundamentals wk0–8 + concurrency wk1–8) + `cpp_drills/` timed stub+solution set + `python_cpp_rosetta.md` language map |
| OCaml coding (Jane Street) | Missing | still uncovered |
| Mock interviews / timed practice + scoring | **Added** | `mock_interview.py` — profiles, timing, scorecard, readiness gate |
| Readiness self-assessment | **Added** | `mock_interview.py` verdict: ≥80% overall & no section <60% |

**The Python-vs-C++ problem (was the biggest single risk — now largely addressed):** half the target
list codes low-latency in C++. That coding screen is now covered by the `cpp/` track: real
`std::atomic`/`memory_order`, Treiber/Michael-Scott/hazard-pointer/MPMC/seqlock, cache/false-sharing,
move semantics, allocators, UB — all compiling, with a `cpp_drills/` set (order book, SPSC ring, Treiber
stack, TTAS spinlock, object pool, LRU, ITCH parser) drilled under a stub+solution harness, and
`python_cpp_rosetta.md` mapping each Python concept to "the C++ file that implements it for real" and
which language each firm's coding round uses. Residual: OCaml (Jane Street) is still uncovered, and the
perf/measurement work needs real Linux hardware to land.

**Question-bank caution:** firm attributions ("— HRT (Day 4)") read as fact but are largely
unverifiable. Frame as "representative of the *style* firm X asks," not "asked verbatim."

**`cross_curriculum/`:** debugging (strong), estimation (now stronger), system design (solid), C++
bridge **now present** (`cpp_drills/` + `cpp_interview_coding.py` + `python_cpp_rosetta.md`). Still
missing: probability/brainteasers, market-making games, mental-math, a real behavioral/STAR bank,
portfolio/GitHub guide, company one-pagers.

---

## Priority action list

**Tier 1 — correctness bugs (all now FIXED this session):** KV sharding+replication+lock;
false-sharing + cache-capstone honesty disclaimers; FIX field ordering; cgroups v2 + `idle=poll`
caveats; exercise mislabels/dead code.

**Tier 2 — depth additions:**
- **[DONE]** FIX session recovery (`capstone_fix_engine.py` — ResendRequest/GapFill/PossDup).
- **[DONE]** Hazard-pointer implementation (`cpp/concurrency/week6 day_45b`, real concurrent free).
- **[DONE]** Bounded MPMC (`cpp/concurrency/week6 day_45c`, Vyukov array, TSan-clean) + seqlock
  (`cpp/concurrency/week6 day_44`).
- **[DONE]** Raft log-repair (`concurrency/week8_distributed/content/day_69b_raft_internals.py`).
- **[DONE]** C++ perf/measurement day (`cpp/fundamentals/week7 day_37` — TSC/rdtscp/cntvct, DCE
  barriers, p50/p99/p99.9, perf stat/c2c commentary).
- **[DONE]** ITCH feed-handler capstone incl. Order-Delete/attributed-Add/Executed-with-Price + O(1)
  order index (`networks/.../capstone_itch_feed_handler.py`).
- **[Open]** Solarflare Onload/ef_vi beyond the vendor supplement; FPGA tick-to-trade; a standalone NUMA
  capstone; deeper linearizability-proof treatment.

**Tier 3 — strategic (mostly addressed):**
- **[DONE]** Mock-interview + scoring + readiness gate (`mock_interview.py`).
- **[DONE]** Timed estimation drill + more problems (`estimation_practice.py`).
- **[DONE]** Timed, self-checking LeetCode-concurrency set (`leetcode_concurrency.py`).
- **[DONE]** C++ coding track + per-firm language map (`cpp/` + `cpp_drills/` +
  `python_cpp_rosetta.md`).
- **[DONE]** Probability / market-making-games / mental-math track (`quant/` — 10 phases + 4 capstones
  incl. the Optiver-style timed arithmetic test, the market-making game, and a scored mock).
- **[Open]** OCaml coverage for Jane Street.
- **[Open]** Behavioral/STAR bank (now the biggest remaining gap); reframe firm attributions;
  portfolio/GitHub guide.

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

---

## Changelog — 2026-07-03 (C++ track + depth additions)

**New C++ track (`cpp/`)** — the review's #1 gap ("no C++ coding track"), now built to a written
`cpp/CONTENT_STANDARD.md` (must implement its titled topic, no dead code, compile clean under
`-std=c++20 -Wall -Wextra`, run deterministically):
- `cpp/fundamentals/` — week0 on-ramp + weeks 1–8: object model, RAII/smart pointers, move semantics,
  templates/generics, STL, modern idioms, UB & performance, error handling (`std::expected`).
- `cpp/concurrency/` — weeks 1–8: foundations, mutexes/sync, atomics & the C++ memory model, async/
  futures, parallel algorithms, advanced lock-free (Treiber, Michael-Scott, hazard pointers, bounded
  MPMC, seqlock), architecture patterns, distributed. Lock-free files verified ThreadSanitizer-clean.
- `cross_curriculum/cpp_drills/` — 7 timed stub+solution drills (order book, SPSC ring, Treiber stack,
  TTAS spinlock, object pool, LRU cache, ITCH parser); all solutions compile clean and self-test.
- `cross_curriculum/python_cpp_rosetta.md` — concept map with **Full / Logic-only / Simulated** fidelity
  labels and the language each firm's coding round uses.

**Depth additions this session:**
- `cpp/concurrency/week6_advanced_lock_free/{content,exercises,solutions}/*day_45c*` — NEW bounded MPMC
  queue (Vyukov array, per-cell sequence numbers, `alignas(64)` false-sharing padding); 4P×4C stress +
  TSan-clean. Fixed two bugs found while building it (multi-consumer termination deadlock; all-N-slots
  capacity).
- `cpp/fundamentals/week7_ub_performance/{content,exercises,solutions}/*day_37*` — NEW latency-measurement
  day: TSC/`rdtscp`/`cntvct_el0`, `do_not_optimize`/`clobber_memory` DCE barriers, warmup, p50/p99/p99.9,
  and `perf stat`/`perf c2c`/Google Benchmark commentary. `SCHEDULE.md`/`README.md` updated.
- `networks/phase6_application_protocols/capstone/capstone_itch_feed_handler.py` — added Order-Delete
  ('D', 19B), attributed Add ('F', 40B), Executed-with-Price ('C', 36B) — sizes match the ITCH 5.0 spec —
  and replaced the O(N) symbol scan with an O(1) global `order_ref→stock` index (the realism lesson:
  E/C/X/D/U carry only an order_ref, never a symbol).
- `networks/tests/test_networks_exercises.py` — +7 tests (9 → 16) covering the new message types and the
  cross-stock O(1) routing. Full Python suite: 24 passing.
- `cpp/concurrency/COVERAGE.md`, `cpp/fundamentals/SCHEDULE.md` & `README.md` — updated to list the new
  days (44 seqlock/SPSC corrected, 45c MPMC, 37 measurement).

---

## Changelog — 2026-07-03 (new `quant/` track: probability, EV, market-making, mental math)

The last of the three original strategic holes — the options / market-making gate — is now filled by a
new top-level **`quant/` track** (same phase pattern as `os/`/`networks/`: `content/` + `exercises/` +
`capstone/` + `interview_questions.md` per phase, plus `SCHEDULE.md`, `PROGRESS.md`, `tests/`). Ten
phases, 18 content days, 9 exercise files (quiz + stubs + reference solutions), 4 capstones, 10
firm-attributed question banks. Every `.py` runs clean; a `quant/tests/` pytest harness (26 tests) checks
the reference solutions.

- **Phase 1 Mental Math** — arithmetic toolkit (difference of squares, anchors, x5/x9/x11/x25), fractions
  ↔ decimals ↔ %, tick/PnL math, Fermi estimation. Capstone: **Optiver 80-in-8 timed test** generator +
  grader (80% pass bar).
- **Phase 2 Combinatorics** — permutations/combinations, inclusion-exclusion, stars & bars, pigeonhole.
- **Phase 3 Probability** — sample spaces, conditional probability, independence, Bayes / base-rate
  fallacy / Monty Hall.
- **Phase 4 Expected Value** — EV, linearity, indicator RVs, variance, LOTUS, tower law, the reroll-die
  (EV 4.25).
- **Phase 5 Distributions** — Bernoulli/binomial/geometric/Poisson; uniform/exponential/normal + CLT.
- **Phase 6 Random Processes** — random walk, gambler's ruin, Markov chains / stationary distribution,
  martingales / optional stopping.
- **Phase 7 Brainteasers & Betting** — invariants/symmetry/casework, canonical puzzles, Kelly criterion.
- **Phase 8 Market Making** — fair value, spread, adverse selection, inventory/skew, edge vs variance.
  Capstone: a **scored market-making game** (quote two-sided vs an informed/uninformed flow mix).
- **Phase 9 Options** — payoffs, put-call parity, no-arb, Greeks, binomial + Black-Scholes intuition.
  Capstone: **options fair-value & Greeks calculator** (BS + N-step binomial convergence + parity check).
- **Phase 10 Mock Interview** — the loop structure + a full **scored timed mock** with a readiness gate
  (arithmetic ≥ 80%, probability/EV ≥ 70%, positive market-making PnL).

Built partly via parallel subagents (one per phase 4-9) against a fixed reference-solution contract, then
independently verified: all files run, all 9 exercise self-tests and all 26 harness tests pass.
Remaining program-level gaps: OCaml (Jane Street) and a deeper behavioral/STAR bank.

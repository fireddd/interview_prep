# HFT Interview-Prep Curriculum — Coach's Readiness Review

A firm-readiness assessment of the curriculum **as it currently stands**, graded against what the named
target HFT/quant firms actually test. This is the "are you ready, and for whom?" view; the companion
[`REVIEW.md`](REVIEW.md) is the detailed per-track content review, and [`PLAN.md`](PLAN.md) tracks the
remaining open work.

## Executive verdict

| Track | Score | One-line |
|---|---|---|
| Concurrency (Python) | 8.5/10 | Broad, interview-accurate, best-in-class honesty about Python's limits |
| Networks | 8.5/10 | Strongly HFT-tuned; protocol formats correct; FIX recovery + ITCH feed handler covered |
| Operating Systems | 8.5/10 | Deepest systems track; kernel-bypass, TSC/PTP, NUMA, futexes, cache |
| C++ (fundamentals + concurrency + drills) | 8/10 | Idiomatic C++20, compiles clean, deep on memory model / lock-free / cache / allocators |
| Quant (probability / EV / market-making / mental math) | 8/10 | Mental math + probability + EV + distributions + market making + options + a scored mock |
| LLD / design (Python) | 8.5/10 | Python object model, SOLID, all 23 GoF patterns, real-world + machine-coding + distributed + concurrent LLD |
| **Program as a whole** | ~8.5/10 | A near-complete offer-getting program across systems, C++, options-MM, and object-modeling loops |

**Thesis:** An outstanding systems-fundamentals body of work, unusually honest about where Python
*simulates* rather than *demonstrates* — paired with a real C++ coding track (the live-coding round), a
probability / market-making / mental-math track (the options-MM gate), and a low-level-design track (the
object-modeling and machine-coding rounds). The residual gaps are OCaml (Jane Street's language), a
deeper behavioral/STAR bank, and the hands-on Linux profiling that can only be done on real hardware.

## Readiness by firm type

- **Python-heavy quant/research** (Two Sigma, AQR, DE Shaw, WorldQuant, Squarepoint, Point72, Citadel
  research): strong fit. Concurrency + networks + OS + the `quant/` probability track + mocks ≈ ready.
- **C++ low-latency shops** (HRT, Jump, Optiver, IMC, Tower, Headlands, Akuna, Flow Traders, Citadel
  Securities core): addressable via the `cpp/` track — memory model, atomics, lock-free (Treiber,
  Michael-Scott, hazard pointers, bounded MPMC, seqlock), cache, move semantics, allocators — plus the
  `cross_curriculum/cpp_drills/` timed stub+solution set. Do `cpp/fundamentals` + the drills +
  `cpp/concurrency` weeks 1–3/6; skim concurrency weeks 4/5/7/8 (lower-yield for HFT). Pair the perf work
  with real Linux hardware.
- **Options / market-making** (Optiver, IMC, SIG, Akuna, Five Rings, Jane Street): the `quant/` track
  covers the timed arithmetic screen (Optiver 80-in-8 generator+grader), probability/EV/Bayes,
  distributions, random processes, brainteasers + Kelly, a scored **market-making game**, options/parity/
  Greeks, and a full scored mock with a readiness gate. Jane Street's OCaml round is still uncovered (use
  `cpp/` for the language-agnostic systems prep).
- **Software-engineering / platform loops at trading & product firms** (Flipkart, Meesho, Swiggy,
  PhonePe, Uber, Databricks, Stripe, Google, plus trading-firm dev roles): the `lld/` track covers the
  object-modeling round (SOLID + the 23 GoF patterns), the Indian-firm machine-coding round (timed 90-min
  builds), systems-flavored LLD (distributed cache, message queue, idempotent APIs, feature flags), and
  the thread-safe "design a concurrent X" round.

## Interview-format coverage

| Format | Status | Where |
|---|---|---|
| Systems fundamentals (concurrency / OS / networks) | Strong | the three systems tracks |
| Low-latency system design | Strong | `cross_curriculum/system_design_methodology.py` + capstones |
| "How would you debug X" | Strong | `cross_curriculum/debugging_playbook.py` |
| Back-of-envelope estimation | Strong | `cross_curriculum/estimation_practice.py` (timed drill) |
| Concurrency coding (LeetCode) | Strong | `cross_curriculum/leetcode_concurrency.py` (6 problems, timed, self-checking) |
| Probability / EV / market-making games | Strong | `quant/` phases 3–8 + a scored market-making-game capstone |
| Timed mental-math drills | Strong | `quant/` phase 1 + the Optiver-80-in-8 generator/grader |
| C++ coding | Strong | `cpp/` (fundamentals + concurrency) + `cpp_drills/` + `python_cpp_rosetta.md` |
| Object-modeling / design-patterns (LLD) | Strong | `lld/` phases 0–7 (OOP, SOLID, 23 GoF, real-world, testing, memory) |
| Machine-coding rounds (timed builds) | Strong | `lld/` phases 8–10 (Indian-firm, distributed/systems, thread-safe) |
| Mock interviews / timed practice + scoring | Strong | `cross_curriculum/mock_interview.py` (profiles, scorecard, readiness gate) |
| General DS&algo coding | External | drill LeetCode/NeetCode alongside |
| Behavioral / STAR | Thin | small sections in interview-prep day files — the biggest remaining gap |
| OCaml coding (Jane Street) | Missing | uncovered |

## Per-track notes

- **Concurrency (Python)** — best-in-class Python-honesty (every lock-free file carries a limitation
  warning and a real C/C++ `std::atomic`/`memory_order` reference). Strong on the GIL, memory ordering,
  CAS/ABA, Treiber & Michael-Scott, SPSC/Disruptor, false sharing, with a firm-tagged question bank. In
  *Python*, hazard pointers / epoch reclamation and MPMC remain simulation-only (an inherent GIL limit) —
  both are implemented for real in the C++ track. This is the one systems track **without a `tests/`
  harness**.
- **Networks** — HFT-tuned; protocol sizes are correct (ITCH `A`=36/`P`=44/`D`=19; MoldUDP64; 6-byte ns
  timestamps). Strong UDP multicast + market data (A/B feeds, gap recovery), FIX session recovery
  (ResendRequest / GapFill / PossDup), and an ITCH feed-handler capstone (Add/Delete/Execute/Cancel/
  Replace with an O(1) order index). Kernel-bypass is honestly labeled as simulation with C references.
- **Operating Systems** — the deepest systems track: DPDK/AF_XDP/Onload, TSC/PTP timestamping, NUMA, huge
  pages, futexes (`SYS_futex` via ctypes), memory ordering, side channels, an FPGA supplement. Files that
  can't isolate a hardware effect under CPython carry honest disclaimers.
- **C++** — built to a written `cpp/CONTENT_STANDARD.md` (implements its titled topic, no dead code,
  compiles clean under `-std=c++20 -Wall -Wextra`, runs deterministically). Covers the object model,
  RAII/smart pointers, move semantics, templates, STL, modern idioms, UB & performance (incl. a latency-
  measurement day: TSC/`rdtscp`, DCE barriers, p50/p99/p99.9), and error handling; the concurrency track
  goes to advanced lock-free (hazard pointers, bounded MPMC, seqlock), verified ThreadSanitizer-clean.
- **Quant** — mental math (with the Optiver timed test), combinatorics, probability, EV, distributions,
  random processes, brainteasers + Kelly, market making (scored game), and options (fair-value & Greeks
  calculator), ending in a scored timed mock with a readiness gate. Runnable and test-covered (pytest).
- **LLD** — Python object model, SOLID, all 23 GoF patterns, a dozen real-world design problems, testing/
  TDD, and Python memory internals, then three machine-coding phases (Indian product firms; distributed/
  systems; thread-safe/concurrent). Every file is a runnable stdlib program; a pytest harness runs them
  all plus targeted unit tests.

## Top remaining gaps

1. **Behavioral / STAR bank** — still thin; the biggest remaining gap for full-loop readiness.
2. **OCaml** — uncovered (Jane Street's coding round).
3. **Hands-on Linux profiling & kernel bypass on real hardware** — the perf work (`perf c2c`, TSC timing,
   DPDK/AF_XDP) is scaffolded with C references but can't be *finished* inside a repo.
4. **A `tests/` harness for the Python `concurrency/` module** — the other systems/LLD/quant tracks have
   one; this track does not.
5. **Depth extras** — a standalone NUMA capstone, FPGA tick-to-trade, deeper linearizability-proof
   treatment.

**Caveat on the question banks:** firm attributions ("— HRT (Day 4)") read as fact but are largely
unverifiable. Treat them as "representative of the *style* firm X asks," not "asked verbatim."

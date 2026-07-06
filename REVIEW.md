# HFT Interview Prep — Curriculum Review

A detailed, per-track content review of the curriculum **as it currently stands**. This is the "how good
is the material?" view; [`COACH_REVIEW.md`](COACH_REVIEW.md) is the firm-readiness view and
[`PLAN.md`](PLAN.md) tracks remaining work.

## Overall Verdict

An exceptionally strong self-study curriculum — better than most university courses and commercial prep
material for HFT / quant / trading-systems interviews. The HFT contextualization throughout ("why does
this matter for trading?") is a genuine differentiator, and the honesty about where Python simulates
rather than demonstrates is rare. It now spans systems (concurrency / OS / networks), C++, quant
(probability / market making), and low-level design.

| Dimension | Networks | OS | Concurrency (Py) | C++ | Quant | LLD |
|-----------|:-------:|:--:|:----------------:|:---:|:-----:|:---:|
| Content accuracy | A- | A- | A- | A- | A- | A |
| Content depth | A- | A | A- | A | B+ | A |
| Exercise quality | B+ | B+ | B | A- | B+ | A- |
| Capstone realism | A- | A- | B+ | A- | B+ | A- |
| Runnable / test-covered | ✅ pytest | ✅ pytest | ✅ pytest | ✅ assert harness | ✅ pytest | ✅ pytest |

The tracks: `networks/` (10 phases), `os/` (9 phases), `concurrency/` (Python threading, 8 weeks),
`cpp/fundamentals` + `cpp/concurrency` (8 weeks each), `quant/` (10 phases), and `lld/` (11 phases), plus
`cross_curriculum/` (system design, debugging, estimation, mock interview, LeetCode-concurrency, C++
drills, Python↔C++ rosetta).

Every Python track now ships a `pytest` harness (the `concurrency/` module gained one, and `os/` and
`networks/` were broadened from a couple of days to phase-spanning coverage — 119 passing tests across the
three systems tracks); the `cpp/` tracks use a compiled assert/ThreadSanitizer harness.

## The Big Caveat: Python as a Teaching Language

Most systems tracks teach in Python, which is the right pedagogical choice for *concepts* but has a hard
ceiling for *demonstration*. This is called out honestly throughout, and it is the single most important
thing to understand about the curriculum.

**What Python handles well:** algorithms and data structures, protocol logic and byte-level parsing
(`struct`), the *shape* of concurrency (threads, locks, condition variables, queues), system-call
surfaces (`socket`, `select`/`epoll`, `mmap`, `SYS_futex` via ctypes), and teaching the mental model of
every topic.

**What Python fundamentally cannot demonstrate:** true parallelism and lock-free progress (the GIL
serializes bytecode), real `std::atomic` / `memory_order` semantics, cache/false-sharing effects and
NUMA (interpreter dispatch dominates and masks them), and single-digit-microsecond latency. Where a
lesson hits this ceiling it says so and points at the C/C++ file (or the `cpp/` track) that implements
the thing for real. Take those caveats seriously: for C++ low-latency shops, the Python systems tracks
build the model and the `cpp/` track builds the demonstrable skill.

## Content Strengths

- **Networks** — strongest on the layers that matter for trading: TCP internals and tuning, UDP
  multicast + market-data feeds (A/B, gap recovery), the application protocols (FIX with session
  recovery, ITCH/OUCH, MoldUDP64), sockets/epoll, and low-latency/kernel-bypass. Protocol byte formats
  are correct and self-verifying in the capstones.
- **OS** — the deepest track. Scheduling and low-latency tuning, the memory hierarchy and cache, the
  synchronization primitives (futexes from scratch), I/O and filesystems, the network stack from the
  kernel side, and a low-latency phase (CPU pinning/isolation, TSC/PTP, huge pages, NUMA) plus an FPGA
  supplement.
- **Concurrency (Python)** — broad and interview-accurate, with best-in-class honesty about Python's
  limits. Strong on the GIL, memory ordering, CAS/ABA, Treiber and Michael-Scott stacks, SPSC/Disruptor,
  and false sharing, each with a real C/C++ reference.
- **C++** — idiomatic C++20 built to a written content standard (compiles clean under `-Wall -Wextra`,
  no dead code, deterministic). Deep on the object model, ownership/RAII, move semantics, templates, the
  STL, UB & performance (including a latency-measurement lesson), and lock-free concurrency (hazard
  pointers, bounded MPMC, seqlock), verified ThreadSanitizer-clean.
- **Quant** — a genuine options-MM prep path: timed mental math (Optiver 80-in-8), probability/EV/Bayes,
  distributions, random processes, brainteasers + Kelly, market making (a scored game), and options
  (fair value + Greeks), ending in a scored mock with a readiness gate.
- **LLD** — Python object model → SOLID → all 23 GoF patterns → real-world design problems → testing →
  Python memory internals, then three machine-coding phases (Indian product firms; distributed/systems;
  thread-safe/concurrent). Every file runs; a pytest harness exercises all of them.

## Coverage Completeness

The must-have topics for HFT/quant systems interviews are covered: OSI/TCP-IP and encapsulation; TCP
handshake/state-machine/congestion control and `TCP_NODELAY`; UDP multicast and market-data feed
handling; epoll level-vs-edge; kernel bypass (DPDK/AF_XDP/Onload, as honest simulations + C refs);
scheduling and CPU isolation; the cache hierarchy, false sharing, and NUMA; virtual memory, huge pages,
and TLB; the memory model and atomics (real in C++); locks, condition variables, semaphores, and
deadlock; lock-free stacks/queues, hazard pointers, and MPMC (real in C++); the probability/EV/market-
making gate; and the object-modeling and machine-coding rounds. Externally, drill general DS&algo coding
(LeetCode/NeetCode) — that is intentionally out of scope here.

## Pacing & Ordering

Studied strictly end to end, the whole program is multi-year and not realistic to complete linearly.
Study it **in parallel by goal**, not sequentially:

- **Everyone:** the high-yield core first — TCP (networks), synchronization + low-latency (OS), the
  concurrency foundations, and the `cross_curriculum/` system-design + debugging + estimation tools.
- **C++ low-latency shops:** `cpp/fundamentals` + `cpp_drills/` + `cpp/concurrency` weeks 1–3/6; skim the
  lower-yield concurrency weeks (4/5/7/8). Do the perf work on real Linux hardware.
- **Options / market-making:** the `quant/` track end to end, drilled out loud under a clock.
- **Software / platform loops:** the `lld/` track — SOLID + patterns for the design round, then the
  machine-coding phases (8–10) under a 90-minute timer.

Each track's `SCHEDULE.md` has a fast-track ordering that front-loads the highest-interview-yield
material; each `PROGRESS.md` tracks per-day completion.

## Interview-Readiness Gaps

1. **Behavioral / STAR** — now scaffolded as the `behavioral/` track (11 drafted stories, probe banks,
   firm-specific fit), but not yet interview-ready: ~a dozen files still carry `[FILL]`/`[VERIFY]` markers
   needing real facts, and the stories need out-loud reps. Verification and rehearsal are the gap now, not
   the story bank itself.
2. **OCaml** — uncovered (Jane Street's coding round); use `cpp/` for the language-agnostic systems prep.
3. **Real-hardware practice** — the profiling and kernel-bypass work (`perf c2c`, TSC timing, DPDK/
   AF_XDP) is scaffolded with C references but must be *run* on real Linux to land.
4. **Verbal, timed practice** — the market-making game, mental-math, and probability rounds must be
   drilled out loud under a clock; `cross_curriculum/mock_interview.py` and the `quant/` timed generators
   scaffold this but can't replace it.

**Question-bank note:** the firm attributions ("— HRT (Day 4)") are largely unverifiable; read them as
representative of a firm's *style*, not verbatim questions.

## Recommended Reading (beyond the curriculum)

- **Books:** *Systems Performance* (Gregg); *What Every Programmer Should Know About Memory* (Drepper);
  *Is Parallel Programming Hard…* (McKenney); *C++ Concurrency in Action* (Williams); *Effective Modern
  C++* (Meyers).
- **Blogs & papers:** Preshing on Programming (lock-free); Martin Thompson's Mechanical Sympathy (LMAX
  Disruptor); HRT and Jane Street tech blogs; the LMAX Disruptor paper; Solarflare/Xilinx ef_vi app notes.
- **Specifications:** NASDAQ ITCH 5.0; CME MDP3; CBOE PITCH; the FIX spec (fixtrading.org).
- **Labs:** MIT 6.5840 distributed-systems labs (Raft); Stanford CS149 parallel computing.

## Summary

Completing the Python systems curricula plus the `cpp/`, `quant/`, and `lld/` tracks gets a candidate
most of the way to passing HFT/quant systems, C++ low-latency, options-MM, and trading-firm software
loops. The conceptual coverage is comprehensive, the question banks are extensive and firm-tagged, and
the HFT contextualization is rare. What the repo cannot supply is the last mile that has to happen off
the page: hands-on Linux profiling and kernel bypass on real hardware, verbal timed practice of the
quant/market-making rounds, a personal behavioral story bank, and (for Jane Street) OCaml.

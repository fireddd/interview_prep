# My Study Plan — Low Latency · OS · Networks · Python · LLD

> **⚠️ Retired — not one of the three current plans.** This is an older,
> narrow systems-HFT-only completionist roadmap (only `lld/`, `concurrency/`,
> `os/`, `networks/`), written before the `dbms/`, `system_design/`, `infra/`,
> `auth/`, `behavioral/`, and `ai_systems/` tracks existed. It is kept only for
> reference. **Choose one of the three current plans in
> [`PLANS.md`](PLANS.md):**
> - [`LEARN_EVERYTHING_PLAN.md`](LEARN_EVERYTHING_PLAN.md) — full-corpus mastery
>   (this file's completionist spirit, but across *all 14 tracks*).
> - [`SWE_AI_PLAN.md`](SWE_AI_PLAN.md) — data/AI SWE, no HFT hedge.
> - [`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md) — SWE primary + HFT stretch.

A personalized, weekend-paced roadmap through this repo for these five goals. It targets four of the
seven tracks — `lld/` (Python + LLD, phases 0–10), `concurrency/` (Python), `os/`, and `networks/` —
with **low latency** as the convergence theme woven through OS, networks, and concurrency, plus the
`cross_curriculum/` tooling. The `cpp/` and `quant/` tracks are intentionally out of scope (see the
optional add-on at the end).

## My profile & constraints

- **Time:** weekends only (~one productive session per weekend, ~2–2.5 lessons).
- **Background:** solid OOP, wrote Java, know design patterns — **learning the Python way of doing
  things** and systems/low-latency material from the ground up.
- **Goal:** learn low latency, OS, networks, Python, and LLD — including firm interview practice
  (`lld/` phases 8–10).

## Headline timeline

| Approach | Study weekends | Calendar* |
|----------|:---:|:---:|
| **High-yield (this plan)** — skip the low-ROI weeks each `SCHEDULE.md` flags | ~119 | **~2.3–2.5 years** |
| Push harder (~3 lessons/weekend, fewer buffer weekends) | ~90–100 | ~2 years |
| Fully thorough (every lesson + exercise + capstone, no skips) | ~180+ | ~3.5–4 years |

\* Calendar is longer than study-weekends ÷ 52 because you won't hit *every* weekend (travel, life). ~119
productive weekends realistically spreads over ~2.3–2.5 calendar years.

## Order at a glance

**1) LLD fundamentals → 2) LLD firm practice → 3) Concurrency + OS → 4) Networks + low latency.**

All of LLD comes first — you *learn* it (Block 1) then *practise the firm rounds* (Block 2) while it's
fresh, since phases 8–10 depend only on phases 0–7. The systems tracks follow and build toward low
latency, which only makes sense once the OS + networks + concurrency fundamentals are in place. You'll be
**LLD-interview-ready at ~9–10 months** by design. (See the dependency check at the bottom for why this
order is the correct one.)

---

## Block 1 — Python + LLD fundamentals (~26 weekends · ~6 months)

**Why first:** the systems tracks are all written in Python, so getting fluent and Pythonic up front pays
off everywhere. This is also where you learn "the Python way" you said you're missing. `lld/` phases 0–7.

| Phase | Weekends | Focus (given your Java/patterns background) |
|-------|:---:|-------|
| 0 · Python OOP model | 3 | **Full attention — new to you.** Dunders, `@property`, dataclasses, ABC/Protocol, first-class functions, idioms that *replace* patterns, `__new__`/MRO. |
| 1 · SOLID | 2 | You know it — skim theory, read the "Python twist" sections, do the exercises. |
| 2 · Creational | 2 | Learn the Pythonic form (Singleton→module, Factory via `__init_subclass__`). |
| 3 · Structural | 3 | `@decorator` vs the Decorator pattern; Composite; Proxy. |
| 4 · Behavioral | 4 | The big Pythonic collapses: Strategy→function, Iterator→generator, Command→callable. |
| 5 · Real-world LLD | 6 | **Practice slowly** — parking lot, elevator, splitwise, ATM, booking. Design out loud. |
| 6 · Testing / TDD | 1 | Short; `unittest`/`pytest`, mocks, red-green-refactor. |
| 7 · Python internals | 5 | **Full attention — new to you.** Refcounting, cyclic GC, `__slots__`, `weakref`, copy semantics, leaks, profiling. |

**Milestone:** you can model a system's classes in idiomatic Python and explain refcounting/GC/`__slots__`.
End each phase by drilling its `interview_questions.md` from cold memory.

---

## Block 2 — LLD firm machine-coding practice (~14 weekends · ~3 months)

**Why right here:** these are the *interview-application* phases (`lld/` 8–10) — timed, buildable problems
attributed to firms. They depend only on the LLD fundamentals you just finished, so do them now while
the material is fresh instead of letting it go cold. After this block you are genuinely
**LLD-interview-ready** (~9–10 months in).

| Phase | Weekends | Firms & focus |
|-------|:---:|-------|
| 8 · Indian-firm machine coding | 5 | Flipkart, Meesho, Swiggy, Zomato, PhonePe, Paytm, Razorpay, CRED, Groww, Zerodha, Ola, Zepto. Start with the Day-59 playbook; then do each problem **timed, 90 min**. |
| 9 · Distributed / systems LLD | 5 | Uber, Uber Freight, Databricks, LinkedIn, Stripe, Google, Amazon, Airbnb, Confluent. Distributed cache, message queue, idempotent APIs, feature flags — all in-memory OOP builds, no networking prerequisite. |
| 10 · Thread-safe / concurrent LLD | 4 | Optiver, IMC, Jane Street, HRT, Jump + Uber/Google/Databricks. Blocking queue, thread pool, deadlock-free transfer, RW lock. |

**Milestone:** you can produce a working, extensible, in-memory OOP solution to a named firm's problem in
90 minutes and defend the design.

**Note on phase 10:** it's **self-contained** — it teaches the blocking queue, thread pool, and locks it
needs from scratch, so it works fine here before the concurrency track. It's *slightly* richer after
Block 3's concurrency grounding, so if you prefer, hold just this one phase and slot it in right after the
concurrency block. Either order is fine.

---

## Block 3 — Concurrency (Python) + OS core (~47 weekends · ~11 months)

**Why here:** concurrency and OS synchronization reinforce each other, and both are prerequisites for the
low-latency material in Block 4. Do `concurrency/` and `os/` in parallel or back-to-back. Drill
`cross_curriculum/leetcode_concurrency.py` (6 timed problems) alongside the concurrency track.

### 3a · Concurrency (Python) — ~24 weekends

| Weeks | Weekends | Notes |
|-------|:---:|-------|
| w1 foundations, w2 classic problems, w3 real-world | 10 | The core: threads, locks, condition variables, semaphores, deadlock, producer/consumer, dining philosophers, thread pools. |
| w4 advanced (GIL, internals, low-latency patterns), w5 async | 7 | **GIL + asyncio are high-yield** for "Python" depth. |
| w7 lock-free | 3 | CAS/ABA, Treiber/Michael-Scott (with the honest Python-simulation caveat). |
| w6 multiprocessing, w8 distributed | 4 | **Skim** — lower yield; read content, skip most exercises. |

### 3b · OS core — ~23 weekends

| Phase | Weekends | Notes |
|-------|:---:|-------|
| p1 foundations, p2 scheduling | 6 | Processes/threads, context switches, schedulers. |
| p3 memory, p4 cache & CPU | 6 | **Cache hierarchy + false sharing = low-latency groundwork.** |
| p5 synchronization | 3 | Futexes from scratch, memory ordering. |
| p6 I/O & filesystems | 3 | `mmap`, page cache, io_uring. |
| p8 low-latency ⭐ | 3 | CPU pinning/isolation, TSC/PTP, huge pages, NUMA — **the payoff phase.** |
| p9 advanced | 2 | Pick what interests you. |

> **OS phase 7 (network stack) is deliberately NOT here** — it's the kernel-side view of the protocols,
> so it belongs *after* the networks track. It's scheduled in Block 4.

**Milestone:** you can explain what happens on a context switch, a cache miss, and a futex wait, and why
CPU pinning + huge pages + NUMA-awareness reduce jitter. (Optionally revisit `lld/` phase 10 here.)

---

## Block 4 — Networks + the low-latency convergence (~32 weekends · ~7 months)

**Why last:** low latency is the theme that ties OS + networks + concurrency together, so finish it here
where all three pieces are fresh. Follow the `networks/SCHEDULE.md` fast-track (highest-yield first).

| Block | Weekends | Notes |
|-------|:---:|-------|
| Prereqs — ph1 essentials + ph3 IPv4 header/ARP | 3 | Minimum to reason about TCP/UDP. |
| TCP core (ph4) ⭐ | 5 | Handshake, state machine, flow/congestion control, Nagle/`TCP_NODELAY`, tuning. |
| UDP & multicast / market data (ph5) ⭐ | 4 | Market data *is* UDP multicast; A/B feeds, gap recovery. |
| Sockets & epoll (ph7) ⭐ | 4 | The API everything runs on; level vs edge triggered. |
| **OS phase 7 — network stack** | 2 | Now that you know the protocols, study the kernel's implementation of them (the `os/` track's kernel-side companion to this track). |
| Low-latency & kernel bypass (ph9) ⭐ | 4 | DPDK/AF_XDP/Onload (honest sims + C refs), RDMA, PTP. |
| HFT network architecture (ph10) | 3 | Colocation, feed arch, order routing. |
| Backfill (ph2, ph3 rest, ph6 FIX/ITCH, ph8 TLS) | 5 | **Skim** — lower HFT yield; know at a definitions level. |
| **Low-latency capstone weekend** | 2 | Converge `os/phase8` + `networks/ph9–10` + the concurrency lock-free/low-latency lessons (week 7 + the low-latency-patterns lesson) + `cross_curriculum/system_design_methodology.py`. Write up an end-to-end tick-to-trade latency budget. |

**Milestone:** you can walk a packet from wire to application and back, name every latency source, and
explain kernel bypass and why market data uses multicast.

---

## Weekend rhythm & review cadence

```
Per weekend:
  Session 1  → read the content file, run every demo, take notes
  Session 2  → do the exercise (write it before reading the solution); or the next lesson
  Capstone   → its own weekend (1–2 for the bigger ones)

Every ~6th weekend = REVIEW (not new material):
  - Cold-recall the interview_questions.md from your two oldest phases + the most recent.
  - Re-run one prior capstone and explain its design.
  - This is why the block totals include buffer weekends.
```

Track completion in each module's `PROGRESS.md`. Each track's `SCHEDULE.md` has the within-phase
fast-track ordering and a spaced-repetition ledger.

## Firm interview practice (built in throughout)

- **Every phase** of every track ends with a firm-attributed `interview_questions.md` — drill it at the
  end of the phase.
- **`lld/` phases 8–10** (Block 2) are the dedicated firm machine-coding rounds, each with a
  firm × problem coverage matrix.
- **Honest caveat:** firm attributions ("— Flipkart (Day 39)") are *representative of the firm's style*,
  not verified verbatim questions.

## If you start interviewing sooner

You're already **LLD-interview-ready after Block 2** (~9–10 months). If a systems-role interview comes up
before you finish Blocks 3–4, prioritize the fast-track ⭐ items (TCP, UDP/multicast, sockets/epoll,
synchronization, low-latency) and skip the backfill for now.

## Optional add-on: C++ (for real low-latency roles)

Genuine microsecond low latency is *demonstrated* in C++, not Python — this plan teaches the concepts and
honestly labels where Python can only simulate them (the GIL, cache effects, kernel bypass). If you later
target HFT low-latency jobs, add `cpp/fundamentals` + `cpp/concurrency` + `cross_curriculum/cpp_drills/`
(~another 1.5 years of weekends). Not required to learn the material.

## The last mile (off the page)

Some things can't be finished inside the repo and need real practice:

- **Hands-on Linux profiling & kernel bypass on real hardware** — `perf c2c`/`perf stat`, TSC timing,
  DPDK/AF_XDP. The lessons scaffold this with C references; run it on real Linux.
- **General DS&algo coding** — drill LeetCode/NeetCode alongside (intentionally not duplicated here).
- **A behavioral / STAR story bank** — now scaffolded in the `behavioral/` track (drafted stories +
  probe banks); the fact-verification (`[FILL]`/`[VERIFY]` markers) and out-loud reps are still on you.

---

## Why this order (dependency check)

The blocks were checked so each only requires what came before it:

| Block | Hard prerequisites | Verified self-contained on |
|-------|--------------------|----------------------------|
| 1 · LLD fundamentals (0–7) | none (assumes general OOP, which you have) | — |
| 2 · LLD firm practice (8–10) | Block 1 only. Phases 8–9 are in-memory OOP builds needing no networking/OS. | Phase 10 teaches its own threading primitives, so it needs neither Block 3 nor 4. |
| 3 · Concurrency + OS | Python fluency (Block 1). | Concurrency week 1 teaches the memory-model/cache basics it uses, so it does **not** need OS first. |
| 4 · Networks + low latency | Block 3 (the low-latency payoff needs OS cache/sync + concurrency). | Networks fast-track teaches its own protocol prereqs (ph1/ph3). |

**Two ordering rules this enforces:**
1. **Firm practice follows the thing it practises** — LLD rounds (8–10) come right after LLD fundamentals
   (0–7), not after unrelated systems tracks.
2. **Implementation follows concept** — OS phase 7 (kernel network stack) comes *after* the networks
   protocol track, never before it.

**Bottom line:** ~119 study-weekends (~2.3–2.5 years). All of LLD (learn + firm machine-coding) comes
first and makes you LLD-interview-ready in ~9–10 months; concurrency, OS, and networks follow with low
latency as the through-line — ~2 years if you push, up to ~3.5–4 if you do every single lesson and
capstone.

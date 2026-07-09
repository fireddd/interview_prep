# Operating Systems — From Zero to HFT Interview Ready

A hands-on curriculum that takes a working engineer to **interview-ready on
operating systems** — processes and threads, the syscall boundary, scheduling,
virtual memory, the CPU cache hierarchy, kernel synchronization primitives, the
I/O and filesystem stack, the kernel network stack, and the low-latency
engineering that trading firms build on top of all of it. It is the
kernel-and-hardware view of the machine; the companion `networks/` track takes
the protocol-and-architecture view of the wire, and the two are designed to be
studied together.

Every content file is a **standalone program with its own `main()`** — read the
docstring, then run it and watch the mechanism. The teaching is in Python
(demos + exercises) with **C snippets where hardware-level visibility is needed**
(false sharing, memory ordering, atomics). Many demos read `/proc` and `/sys` or
shell out to `perf` and `strace`, so a **Linux machine or VM is recommended** —
on macOS the concepts still read, but the live instrumentation won't run.

## Every content file is built the same way

For each day (`content/day_NN_topic.py`):

1. **Theory** in the top docstring, with ASCII diagrams of the mechanism.
2. **4-5 runnable demos** that make the concept observable (a TLB miss, a
   context switch cost, a futex call, a false-sharing slowdown you can measure).
3. **Interview Q&A** woven through, attributed to the firm that asks it.
4. **Key takeaways** at the bottom.

Each `exercise_day_NN.py` adds 5 multiple-choice quiz questions and 4-5 hands-on
tasks (implement, debug, observe, compare) with full solutions below a "don't
peek" line. Each phase closes with a `capstone/` — a 200-400 line, fully runnable,
stdlib-only project (a syscall tracer, a scheduler simulator, a memory allocator,
a futex from scratch, a market-data feed handler, an eBPF-style latency tracer).

## Layout

Layout is phase-first; each `phaseN_*` folder has `content/`, `exercises/`,
`capstone/`, `interview_questions.md`, `pop_quiz.md`, and `recall.md`:

```
os/
  phase1_foundations/        # Days 1-8   — OS role, CPU arch, processes, threads, syscalls, interrupts, boot, /proc & abstractions
  phase2_scheduling/         # Days 9-16  — scheduling fundamentals, classical algos, Linux CFS, real-time, context switching, affinity, low latency
  phase3_memory/             # Days 17-26 — virtual memory, page tables, TLB, page faults, allocation, huge pages, mmap, NUMA, protection, swap/OOM
  phase4_cache_and_cpu/      # Days 27-34 — cache hierarchy/lines, false sharing, coherence, branch prediction, prefetch, memory ordering, perf
  phase5_synchronization/    # Days 35-42 — atomics, spinlocks, mutexes/futexes, rwlocks, RCU, memory barriers, lock-free, priority inversion
  phase6_io_and_filesystems/ # Days 43-50 — fds/VFS, block I/O, page cache, direct I/O, io_uring, filesystem internals, signals, IPC
  phase7_network_stack/      # Days 51-60 — sockets, TCP, UDP/multicast, epoll, zero-copy, DPDK, AF_XDP, RDMA, timestamps, tuning
  phase8_low_latency/        # Days 61-68 — latency anatomy, CPU pinning/isolation, NUMA/huge-page/kernel-bypass practice, lock-free, RT Linux, tuning
  phase9_advanced/           # Days 69-74 — virtualization, eBPF, security side channels, modern kernel features, HFT architecture, containers
  interview_prep/            # Day 75     — rapid-fire, deep dive, spot-the-bug, system design (content/ + exercises/)
  bonus/                     # B1-B10     — SIMD, "what happens when", TSC/hw timestamps, perf counters, dynamic instrumentation, TCP offloads, XDP, NVMe, crash analysis, colocation (content/ + exercises/ + pop_quiz.md)
  supplementary/             # FPGA↔CPU interface deep dive (content/ only)
  tests/                     # pytest harness (phase-grouped + an "exercises run" smoke test)
  SCHEDULE.md  PROGRESS.md
```

`bonus/` and `supplementary/` are extras, not full phases: `bonus/` has
`content/`, `exercises/`, and a `pop_quiz.md` but no capstone or recall deck, and
`supplementary/` is content only.

## How to use it

```
Weekend rhythm:
  Saturday  → Read content/day_NN_*.py, run all demos, take notes.
  Sunday    → Do exercises/exercise_day_NN.py, take the quiz, compare solutions.
  Capstone  → Build the phase project (1-2 weekends).
  Buffer    → Review weak spots, re-run demos, read man pages, poke /proc & /sys.
```

Run anything directly, and run the test harness:

```bash
cd os/phase4_cache_and_cpu/content && python3 day_29_false_sharing.py
cd os/tests && python3 -m pytest -q
```

## Reading order (high-yield first)

The phases are laid out pedagogically, not by interview ROI, and `SCHEDULE.md`
gives a reordering that front-loads what HFT actually asks. The ⭐ high-yield
blocks are **Cache & CPU** (Ph4 — false sharing, MESI, memory ordering — "~top
of the list"), **Memory essentials** (Ph3 — virtual memory, TLB, huge pages,
NUMA), **Synchronization** (Ph5 — atomics, spinlocks, futexes, CAS), the
**Network stack** (Ph7 — epoll, zero-copy, kernel bypass; pairs with the
`networks/` track), and **Low-latency engineering** (Ph8 — CPU pinning/isolation,
tuning), which consolidates the earlier blocks into a tuning playbook.

## Verbal rehearsal

Every `phaseN_*` folder ships a `pop_quiz.md` and a `recall.md`; `bonus/` has a
`pop_quiz.md` only. Drive them with the cross-curriculum runners:

```bash
python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --track os/phase4_cache_and_cpu
python cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase4_cache_and_cpu
```

## Why OS for trading-firm loops

This track targets the HFT loop head-on — HRT, Jane Street, Jump Trading,
Citadel, Tower Research, Two Sigma, Optiver, IMC, DRW, and the rest listed in
`SCHEDULE.md`. Those loops turn OS knowledge into concrete questions: "what's the
cost of a user→kernel transition?", "walk through `fork()` and how the page table
is set up," "you see 10,000 `futex()` calls/sec in `strace` — what's happening and
how do you cut them?", "what's false sharing and how do you detect it?", "what's
a TLB miss?". Each phase's `interview_questions.md` carries these attributed to
the firm that asks them.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day weekend plan and reordering,
and [`PROGRESS.md`](PROGRESS.md) to track completion.

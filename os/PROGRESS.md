# Progress Tracker — Operating Systems

> **End-of-phase quiz:** No per-day scores are tracked. At the end of each phase (or week for weekly-structured tracks), Claude quizzes me verbally on that phase's material to test retention; weak spots are noted for review.

## Status Legend

| Symbol | Meaning |
|--------|---------|
| ⬜ | Not started |
| 🟡 | In progress |
| ✅ | Completed |
| 🔁 | Needs review |

---

## Phase 1: Foundations & Architecture

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 1 | What Is an OS? | ⬜ | ⬜ | |
| 2 | CPU Architecture Primer | ⬜ | ⬜ | |
| 3 | Processes | ⬜ | ⬜ | |
| 4 | Threads | ⬜ | ⬜ | |
| 5 | System Calls Deep Dive | ⬜ | ⬜ | |
| 6 | Interrupts & Traps | ⬜ | ⬜ | |
| 7 | Boot Process & Init | ⬜ | ⬜ | |
| 8 | OS Abstractions | ⬜ | ⬜ | |
| — | **Capstone: System Call Tracer** | ⬜ | — | |

---

## Phase 2: Process Scheduling

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 9 | Scheduling Fundamentals | ⬜ | ⬜ | |
| 10 | Classical Algorithms | ⬜ | ⬜ | |
| 11 | Linux CFS | ⬜ | ⬜ | |
| 12 | Real-Time Scheduling | ⬜ | ⬜ | |
| 13 | Context Switching | ⬜ | ⬜ | |
| 14 | CPU Affinity & Isolation | ⬜ | ⬜ | |
| 15 | Multiprocessor Scheduling | ⬜ | ⬜ | |
| 16 | Scheduling for Low Latency | ⬜ | ⬜ | |
| — | **Capstone: Scheduler Simulator** | ⬜ | — | |

---

## Phase 3: Memory Management

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 17 | Virtual Memory | ⬜ | ⬜ | |
| 18 | Page Tables | ⬜ | ⬜ | |
| 19 | TLB | ⬜ | ⬜ | |
| 20 | Page Faults | ⬜ | ⬜ | |
| 21 | Memory Allocation | ⬜ | ⬜ | |
| 22 | Huge Pages | ⬜ | ⬜ | |
| 23 | Memory-Mapped Files | ⬜ | ⬜ | |
| 24 | NUMA Architecture | ⬜ | ⬜ | |
| 25 | Memory Protection | ⬜ | ⬜ | |
| 26 | Swapping & OOM | ⬜ | ⬜ | |
| — | **Capstone: Memory Allocator** | ⬜ | — | |

---

## Phase 4: CPU Cache & Performance

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 27 | Cache Hierarchy | ⬜ | ⬜ | |
| 28 | Cache Lines | ⬜ | ⬜ | |
| 29 | False Sharing | ⬜ | ⬜ | |
| 30 | Cache Coherence | ⬜ | ⬜ | |
| 31 | Branch Prediction | ⬜ | ⬜ | |
| 32 | Prefetching | ⬜ | ⬜ | |
| 33 | Memory Ordering & Barriers | ⬜ | ⬜ | |
| 34 | Profiling with perf | ⬜ | ⬜ | |
| — | **Capstone: Cache-Aware Data Structures** | ⬜ | — | |

---

## Phase 5: Synchronization & Kernel Primitives

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 35 | Atomic Operations | ⬜ | ⬜ | |
| 36 | Spinlocks | ⬜ | ⬜ | |
| 37 | Mutexes & Futexes | ⬜ | ⬜ | |
| 38 | Read-Write Locks | ⬜ | ⬜ | |
| 39 | RCU | ⬜ | ⬜ | |
| 40 | Memory Barriers in Practice | ⬜ | ⬜ | |
| 41 | Lock-Free Kernel Structures | ⬜ | ⬜ | |
| 42 | Priority Inversion | ⬜ | ⬜ | |
| — | **Capstone: Futex from Scratch** | ⬜ | — | |

---

## Phase 6: I/O & File Systems

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 43 | File Descriptors & VFS | ⬜ | ⬜ | |
| 44 | Block I/O Layer | ⬜ | ⬜ | |
| 45 | Page Cache | ⬜ | ⬜ | |
| 46 | Direct I/O | ⬜ | ⬜ | |
| 47 | io_uring | ⬜ | ⬜ | |
| 48 | File System Internals | ⬜ | ⬜ | |
| 49 | Signals | ⬜ | ⬜ | |
| 50 | IPC Mechanisms | ⬜ | ⬜ | |
| — | **Capstone: Async I/O Engine** | ⬜ | — | |

---

## Phase 7: Network Stack

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 51 | Socket Internals | ⬜ | ⬜ | |
| 52 | TCP Deep Dive | ⬜ | ⬜ | |
| 53 | UDP & Multicast | ⬜ | ⬜ | |
| 54 | epoll Deep Dive | ⬜ | ⬜ | |
| 55 | Zero-Copy Networking | ⬜ | ⬜ | |
| 56 | Kernel Bypass: DPDK | ⬜ | ⬜ | |
| 57 | Kernel Bypass: AF_XDP | ⬜ | ⬜ | |
| 58 | RDMA & InfiniBand | ⬜ | ⬜ | |
| 59 | Network Timestamps | ⬜ | ⬜ | |
| 60 | TCP/Network Tuning | ⬜ | ⬜ | |
| — | **Capstone: Market Data Feed Handler** | ⬜ | — | |

---

## Phase 8: Low-Latency Systems Engineering

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 61 | Latency Anatomy | ⬜ | ⬜ | |
| 62 | CPU Pinning & Isolation | ⬜ | ⬜ | |
| 63 | NUMA in Practice | ⬜ | ⬜ | |
| 64 | Huge Pages in Practice | ⬜ | ⬜ | |
| 65 | Kernel Bypass in Practice | ⬜ | ⬜ | |
| 66 | Lock-Free Patterns | ⬜ | ⬜ | |
| 67 | Real-Time Linux | ⬜ | ⬜ | |
| 68 | System Tuning Checklist | ⬜ | ⬜ | |
| — | **Capstone: Low-Latency Order Gateway** | ⬜ | — | |

---

## Phase 9: Advanced Topics

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 69 | Virtualization | ⬜ | ⬜ | |
| 70 | eBPF | ⬜ | ⬜ | |
| 71 | Security Side Channels | ⬜ | ⬜ | |
| 72 | Modern Kernel Features | ⬜ | ⬜ | |
| 73 | HFT System Architecture | ⬜ | ⬜ | |
| 74 | Containers & Isolation | ⬜ | ⬜ | |
| — | **Capstone: eBPF Latency Tracer** | ⬜ | — | |

---

## Interview Prep

| Section | Status | Score | Notes |
|---------|--------|-------|-------|
| Rapid Fire (20 Qs) | ⬜ | /20 | |
| Deep Dive (5 topics) | ⬜ | /5 | |
| Spot the Bug (5 snippets) | ⬜ | /5 | |
| System Design (3 prompts) | ⬜ | /3 | |
| Behavioral (5 probes) | ⬜ | /5 | |
| Mock Interview #1 | ⬜ | | |
| Mock Interview #2 | ⬜ | | |
| Mock Interview #3 | ⬜ | | |

---

## Bonus: Advanced HFT Interview Topics

| # | Topic | Content | Exercise | Notes |
|---|-------|---------|----------|-------|
| B1 | SIMD & Vectorization | ⬜ | ⬜ | |
| B2 | "What Happens When" Deep Dives | ⬜ | ⬜ | |
| B3 | TSC & Hardware Timestamps | ⬜ | ⬜ | |
| B4 | Hardware Perf Counters | ⬜ | ⬜ | |
| B5 | Dynamic Instrumentation | ⬜ | ⬜ | |
| B6 | TCP Offloads (TSO/GRO/GSO) | ⬜ | ⬜ | |
| B7 | XDP Deep Dive | ⬜ | ⬜ | |
| B8 | NVMe & Storage Performance | ⬜ | ⬜ | |
| B9 | Crash Analysis & Debugging | ⬜ | ⬜ | |
| B10 | Co-location & Exchange Architecture | ⬜ | ⬜ | |

---

## Weekly Check-In Template

Copy this for each week:

```
### Week of [DATE]

**Completed**: Days X-Y
**Weak spots**: [topics to revisit]
**Aha moments**: [things that clicked]
**Time spent**: Xh content, Yh exercises
**Next week**: Days Z-W
```

---

## Milestone Checkpoints

| Milestone | Target Date | Status | Confidence |
|-----------|-------------|--------|------------|
| Phase 1-2 complete | Month 2 | ⬜ | |
| Phase 3-4 complete | Month 4 | ⬜ | |
| Phase 5-6 complete | Month 6 | ⬜ | |
| Phase 7 complete | Month 8 | ⬜ | |
| Phase 8 complete | Month 10 | ⬜ | |
| Phase 9 + Interview Prep | Month 11 | ⬜ | |
| Mock interviews done | Month 12 | ⬜ | |
| **Interview ready** | Month 12 | ⬜ | |

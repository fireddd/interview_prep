# C++ Low-Latency Systems — Progress

> **Quiz convention:** no per-day quiz scores. Claude quizzes you verbally at the
> end of each week; log the outcome in the Notes column of that week's last row.

Tracks the SIMD / NUMA / kernel-bypass layer that the audit flagged as missing
vs the HFT C++ bar. Companion to `cpp/fundamentals` and `cpp/concurrency`;
Linux-only material is complete real-API code under `#ifdef __linux__` with an
honest macOS-runnable reduction alongside.

## Week 1: SIMD (Days 01-03)

Folder: `week1_simd/` — questions in `week1_simd/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 01 | Auto-vectorization -- blockers, K accumulators, -Rpass verification | [ ] | [ ] | Not started |  |
| 02 | NEON intrinsics -- dot product, min/max scan, byte parsing (+AVX2 twins) | [ ] | [ ] | Not started |  |
| 03 | When SIMD fails -- arithmetic intensity/roofline, early exits, gathers | [ ] | [ ] | Not started |  |

## Week 2: NUMA & Affinity (Days 04-05)

Folder: `week2_numa_and_affinity/` — questions in `week2_numa_and_affinity/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 04 | NUMA -- nodes, first-touch, libnuma harness, pointer-chase ladder | [ ] | [ ] | Not started |  |
| 05 | Thread affinity -- Linux pinning + proof, Darwin QoS honesty, line ping-pong | [ ] | [ ] | Not started |  |

## Week 3: Kernel Bypass (Days 06-08)

Folder: `week3_kernel_bypass/` — questions in `week3_kernel_bypass/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 06 | Kernel cost measured -- syscall, copies, wakeup vs busy-poll SPSC | [ ] | [ ] | Not started |  |
| 07 | io_uring -- SQ/CQ rings, SQPOLL, registered buffers; kqueue local rep | [ ] | [ ] | Not started |  |
| 08 | Userspace networking -- DPDK, AF_XDP UMEM + 4 rings, ef_vi, packet-life script | [ ] | [ ] | Not started |  |
| Cap | Simulated NIC -- four-ring zero-copy forwarder, ownership asserts, rx→tx histogram | [ ] | [ ] | Not started |  |

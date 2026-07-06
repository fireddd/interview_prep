# cpp/lowlatency_systems — SIMD, NUMA, and Kernel Bypass

The third C++ sub-track. `fundamentals/` taught the language, `concurrency/`
taught threads through architecture patterns; this track covers the remaining
pillars of the HFT C++ bar that neither could reach: **vectorization**,
**memory/CPU topology**, and the **networking hot path**. These are the
follow-up questions behind week 7's composition questions ("you said kernel
bypass — draw the rings"; "you said pin the thread — which node's memory?").

## Structure (8 days, 3 weeks)

| Week | Days | Topic |
|------|------|-------|
| `week1_simd/` | 01–03 | Auto-vectorization and how to verify it; NEON intrinsics hands-on (dot product, min/max scan, byte parsing) with guarded AVX2 equivalents; when SIMD does NOT help (arithmetic intensity, branches, gathers) |
| `week2_numa_and_affinity/` | 04–05 | NUMA nodes, first-touch, libnuma/numactl (complete Linux code, honest macOS demo); thread affinity APIs, cache-line ping-pong measurement, false sharing across sockets |
| `week3_kernel_bypass/` | 06–08 | Why syscalls are slow — measured here (read() vs userspace SPSC, context-switch cost); io_uring SQ/CQ/SQPOLL with a runnable kqueue equivalent; DPDK & AF_XDP walkthroughs + a runnable userspace UMEM/fill/completion-ring simulation |

Capstone (`week3_kernel_bypass/capstone/`): a simulated NIC driven through
AF_XDP-style UMEM + fill/RX/TX/completion rings with zero-copy forwarding,
frame-ownership asserts, and an RX→TX latency histogram.

## Honest-simulation policy (this repo runs on Apple Silicon macOS)

Every file **compiles and runs clean here** (`-std=c++20 -Wall -Wextra`, zero
warnings, asserts pass). Linux-only material is handled honestly, never
faked:

- Linux-only syscalls (`pthread_setaffinity_np`, `mbind`, io_uring) appear as
  **complete, correct code inside `#ifdef __linux__`**, and the file runs a
  reduced/simulated demo locally that teaches the same mechanism.
- SIMD is hands-on via **ARM NEON** (`<arm_neon.h>`) on this machine, with the
  **AVX2 equivalent in full inside `#ifdef __AVX2__`** so the same file is the
  x86 lesson too.
- DPDK/AF_XDP need Linux + NIC support; their APIs are taught as real-API
  walkthroughs (every struct and call is the actual API) plus a **runnable
  userspace simulation** of the descriptor-ring ownership protocol.

## Build

Standalone (any file):

    g++ -std=c++20 -Wall -Wextra -O2 -pthread <file>.cpp -o lesson && ./lesson

Or all at once via CMake:

    cmake -S cpp/lowlatency_systems -B cpp/lowlatency_systems/build
    cmake --build cpp/lowlatency_systems/build

Week 1 note: add `-Rpass=loop-vectorize -Rpass-missed=loop-vectorize` when you
want clang to tell you what it vectorized (day 01 explains the output).

## Conventions

Same as the other tracks (`cpp/CONTENT_STANDARD.md`): sectioned single-file
lessons with a `main()` that demonstrates and asserts every claim, exercises
as stub+failing-asserts with reference `solutions/`, per-week
`interview_questions.md`. Timing numbers are printed, never asserted.

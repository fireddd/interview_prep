#!/usr/bin/env python3
"""
Day 71: Security Side Channels - When Hardware Leaks Your Secrets

=============================================================================
THEORY: SIDE-CHANNEL ATTACKS ON MODERN HARDWARE
=============================================================================

A side-channel attack extracts information not from a system's intended
interface, but from its physical implementation -- timing, power consumption,
electromagnetic emissions, or microarchitectural state.

For HFT systems, side-channel mitigations carry a DIRECT PERFORMANCE COST.
Every nanosecond matters. The mitigations introduced after Meltdown/Spectre
can add 5-30% overhead to syscall-heavy workloads. You MUST understand
what you're paying for and when to accept or bypass it.

=============================================================================
SECTION 1: MELTDOWN (CVE-2017-5754)
=============================================================================

Meltdown breaks the fundamental isolation between user space and kernel
memory by exploiting OUT-OF-ORDER EXECUTION in Intel CPUs.

THE ATTACK MECHANISM:

  1. The CPU speculatively reads a kernel address (which user code cannot
     access). The permission check happens in parallel, but the read has
     ALREADY BEEN ISSUED to the cache hierarchy.

  2. Before the CPU raises the access violation fault, the speculative
     instructions use the leaked byte as a CACHE LINE INDEX into a probe
     array.

  3. The CPU eventually detects the fault and rolls back architectural
     state -- but the CACHE STATE IS NOT ROLLED BACK.

  4. The attacker then measures access times across the probe array.
     The cache line that was loaded speculatively will be fast; all
     others will be slow. This reveals the kernel byte value.

  Step-by-step:

  Attacker code (simplified):
  ┌─────────────────────────────────────────────────┐
  │  ; rdi = kernel address to read                 │
  │  ; rsi = probe_array (256 * 4096 bytes)         │
  │                                                 │
  │  1. xor rax, rax                                │
  │  2. mov al, [rdi]        ; FAULTS! but CPU      │
  │                          ; speculatively reads   │
  │                          ; the byte into al      │
  │  3. shl rax, 12          ; al * 4096             │
  │  4. mov rbx, [rsi+rax]   ; touch probe_array    │
  │                          ; at offset = al*4096   │
  │                          ; THIS LOADS A CACHE    │
  │                          ; LINE speculatively    │
  └─────────────────────────────────────────────────┘

  After catching the fault (via signal handler or TSX):
  ┌─────────────────────────────────────────────────┐
  │  for i in 0..255:                               │
  │      t = time_access(probe_array[i * 4096])     │
  │      if t < THRESHOLD:                          │
  │          leaked_byte = i    // CACHE HIT!       │
  └─────────────────────────────────────────────────┘

  Why 4096? Each probe entry is a full page apart to avoid hardware
  prefetcher interference.

  AFFECTED: Intel CPUs (most models before late 2018), some ARM Cortex-A75

  MITIGATION: KPTI (Kernel Page Table Isolation)
  ─────────────────────────────────────────────────
  Before KPTI:
  ┌─────────────────────────────────────┐
  │  Virtual Address Space              │
  │  ┌──────────────┬─────────────┐     │
  │  │  User pages  │ Kernel pages│     │  <- kernel pages mapped but
  │  │  (rwx)       │ (---/r-x)   │     │     marked supervisor-only
  │  └──────────────┴─────────────┘     │
  └─────────────────────────────────────┘

  After KPTI:
  ┌──────────────────────┐  ┌──────────────────────┐
  │  User page table     │  │ Kernel page table    │
  │  ┌──────────────┐    │  │ ┌──────────────────┐ │
  │  │  User pages  │    │  │ │  All pages       │ │
  │  │  (rwx)       │    │  │ │  (kernel+user)   │ │
  │  ├──────────────┤    │  │ └──────────────────┘ │
  │  │  Minimal     │    │  └──────────────────────┘
  │  │  trampoline  │    │
  │  └──────────────┘    │
  └──────────────────────┘
  Kernel pages are UNMAPPED in user mode. Syscalls must switch CR3
  (page table base register) on EVERY entry/exit.

  PERFORMANCE COST:
  - Syscall overhead: +0.5 to 5 microseconds (CR3 switch + TLB flush)
  - Syscall-heavy workloads: 5-30% throughput reduction
  - I/O-intensive workloads: ~15% regression
  - Compute-bound (no syscalls): ~0% impact


=============================================================================
SECTION 2: SPECTRE (CVE-2017-5753, CVE-2017-5715)
=============================================================================

Spectre attacks exploit BRANCH PREDICTION to trick the CPU into
speculatively executing code paths that leak data.

VARIANT 1: BOUNDS CHECK BYPASS (CVE-2017-5753)
───────────────────────────────────────────────

  Victim code:
  ┌───────────────────────────────────┐
  │  if (x < array1_size):            │ <- branch predictor trained
  │      y = array2[array1[x] * 256]  │    to predict "taken"
  └───────────────────────────────────┘

  Attack:
  1. Train the branch predictor by calling with valid x many times
  2. Flush array1_size from cache (slow to load = long speculation window)
  3. Call with x = (secret_address - array1_base)
  4. CPU speculates "taken" because predictor says so
  5. Speculatively reads array1[x] = secret byte
  6. Speculatively accesses array2[secret * 256] -> cache side effect
  7. Eventually resolves: x >= array1_size, rolls back -- but cache is tainted
  8. Probe array2 to find which line is cached = leaked secret byte

VARIANT 2: BRANCH TARGET INJECTION (CVE-2017-5715)
───────────────────────────────────────────────────

  Exploits the Branch Target Buffer (BTB). The attacker trains the BTB
  in their own address space to redirect indirect branches in the VICTIM
  to attacker-chosen gadgets.

  ┌────────────────────────────────────────────────────┐
  │  Attacker process              Victim process      │
  │                                                    │
  │  Train BTB with               Indirect branch:     │
  │  same-address gadget ──────>  jmp [rax]            │
  │                               BTB predicts         │
  │                               attacker's target    │
  │                               -> speculative       │
  │                                  gadget execution  │
  │                                  leaks data via    │
  │                                  cache             │
  └────────────────────────────────────────────────────┘

  AFFECTED: Nearly ALL modern CPUs (Intel, AMD, ARM)
  This is the big one -- it's a fundamental design issue in speculative
  execution, not a specific bug.

  MITIGATIONS:
  ─────────────────────────────────────────────────────
  1. RETPOLINE (return trampoline):
     Replaces indirect branches with a return-based sequence that
     the branch predictor cannot usefully predict.

       Normal:     jmp [rax]     ; BTB can be poisoned
       Retpoline:  call retpoline_target
                   retpoline_target:
                     lea rsp, [rsp+8]  ; overwrite return address
                     ret               ; uses RSB, not BTB

     Cost: ~5-10% on call-heavy workloads

  2. IBRS (Indirect Branch Restricted Speculation):
     Microcode update that restricts branch prediction across
     privilege boundaries. CPU flushes/partitions predictor state
     on ring transitions.

     Cost: ~2-8% (varies by CPU generation)

  3. IBPB (Indirect Branch Predictor Barrier):
     Full flush of branch predictor state on context switches.
     Prevents cross-process BTB poisoning.

     Cost: ~1-5% on context-switch-heavy workloads

  4. STIBP (Single Thread Indirect Branch Predictors):
     Prevents sibling hyperthread from poisoning branch predictor.

     Cost: ~5-10% when hyperthreading is active


=============================================================================
SECTION 3: ROWHAMMER
=============================================================================

DRAM physics attack. Modern DRAM is so dense that rapidly reading one
row can cause electrical interference in ADJACENT rows, flipping bits.

  DRAM Chip Layout:
  ┌─────────────────────────────────────────────┐
  │  Row N-1: ████████████████████████████████  │
  │  Row N  : ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓  │ <- aggressor row
  │  Row N+1: ░░░░░░░░░░FLIPPED░░░░░░░░░░░░░░  │ <- victim row (bit flips)
  │  Row N+2: ████████████████████████████████  │
  │  Row N+3: ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓  │ <- aggressor row
  │  Row N+4: ░░░░░░░░░░FLIPPED░░░░░░░░░░░░░░  │ <- victim row
  └─────────────────────────────────────────────┘

  Double-sided Rowhammer:
  1. Map large contiguous memory (e.g., via mmap or huge pages)
  2. Identify rows in same bank (use physical address bits)
  3. Repeatedly access Row N and Row N+2, bypassing cache (clflush)
  4. Row N+1's capacitors lose charge -> bit flips

  Exploit chain:
  - Flip a bit in a page table entry -> gain write access to kernel memory
  - Flip a bit in opcode -> change instruction behavior
  - Flip a bit in RSA public key -> factor it trivially

  MITIGATIONS:
  - ECC memory (detects and corrects single-bit errors, but NOT immune
    to multi-bit flips in same word)
  - TRR (Target Row Refresh): DRAM controller tracks frequently-accessed
    rows and refreshes neighbors. Broken by TRRespass (2020).
  - Increased DRAM refresh rate: costs ~1-2% bandwidth
  - pTRR (pseudo TRR): probabilistic refresh of neighbors


=============================================================================
SECTION 4: CACHE TIMING ATTACKS
=============================================================================

The foundation of most microarchitectural side channels. If you can
measure whether data is in cache (fast, ~4ns) or main memory (slow,
~60-100ns), you can infer what another process accessed.

  PRIME+PROBE:
  ┌─────────────────────────────────────────────────────┐
  │  1. PRIME: Fill entire cache set with attacker data │
  │                                                     │
  │  Cache Set 5:  [A][A][A][A][A][A][A][A]             │
  │                 attacker's lines fill all ways       │
  │                                                     │
  │  2. WAIT: Let victim execute                        │
  │                                                     │
  │  Cache Set 5:  [A][V][A][A][V][A][A][A]             │
  │                     ^           ^                   │
  │                     victim evicted 2 of our lines   │
  │                                                     │
  │  3. PROBE: Re-access our data, measure time         │
  │     - Fast access (hit)  -> victim did NOT use set  │
  │     - Slow access (miss) -> victim EVICTED our line │
  │                          -> victim accessed this set│
  └─────────────────────────────────────────────────────┘

  FLUSH+RELOAD (requires shared memory, e.g., shared libraries):
  ┌─────────────────────────────────────────────────────┐
  │  1. FLUSH: clflush(shared_address)                  │
  │     Evict the shared cache line                     │
  │                                                     │
  │  2. WAIT: Let victim execute                        │
  │                                                     │
  │  3. RELOAD: time = measure(access(shared_address))  │
  │     - Fast (<threshold) -> victim accessed it (HIT) │
  │     - Slow (>threshold) -> victim did NOT (MISS)    │
  │                                                     │
  │  Resolution: can observe individual cache line       │
  │  accesses with ~1 cache line (64 byte) granularity  │
  └─────────────────────────────────────────────────────┘

  REAL-WORLD APPLICATIONS:
  - Extracting AES keys by observing T-table accesses
  - Keystroke timing (which cache lines of keyboard handler are hot)
  - RSA key extraction by observing square-vs-multiply patterns
  - Detecting which websites a co-located VM visits


=============================================================================
SECTION 5: HFT PERFORMANCE IMPACT
=============================================================================

  Every mitigation has a cost. In HFT, these costs directly affect
  competitiveness:

  ┌─────────────────────┬───────────────┬──────────────────────────┐
  │ Mitigation          │ Overhead      │ What it costs you        │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ KPTI                │ 5-30%         │ Syscall latency (read/   │
  │                     │               │ write/poll/ioctl)        │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ Retpoline           │ 5-10%         │ Indirect call overhead   │
  │                     │               │ (vtable, function ptrs)  │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ IBRS/IBPB           │ 2-8%          │ Kernel entry/exit cost   │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ STIBP               │ 5-10%         │ SMT/HT throughput        │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ MDS mitigations     │ 3-8%          │ Buffer flush on ctx sw   │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ Disable SMT         │ ~30%          │ Half your cores gone     │
  ├─────────────────────┼───────────────┼──────────────────────────┤
  │ L1TF / L1D flush    │ 1-5%          │ VM entry cost            │
  └─────────────────────┴───────────────┴──────────────────────────┘

  HFT STRATEGY:
  - Bare metal only (no VMs) -> skip L1TF/MDS VM mitigations
  - Pin processes to dedicated cores, disable SMT on those cores only
  - Use newer CPUs with hardware mitigations (Ice Lake+) that are
    cheaper than software workarounds
  - Kernel boot params: mitigations=off is COMMON in HFT
    (you control the machine, no multi-tenant risk)
  - DPDK/kernel bypass -> fewer syscalls -> KPTI matters less
  - Avoid indirect calls on hot paths -> retpoline matters less

  QUANTIFIED EXAMPLE -- order-to-execution path:
  ┌──────────────────────────────────────────────┐
  │  NIC IRQ -> kernel -> user space -> strategy │
  │  -> order -> kernel -> NIC TX                │
  │                                              │
  │  Without mitigations:  ~2.5 us               │
  │  With KPTI + IBRS:     ~3.2 us (+28%)        │
  │  With all mitigations: ~3.8 us (+52%)        │
  │                                              │
  │  At 1M messages/sec, that's 1.3 EXTRA        │
  │  SECONDS of cumulative latency per second.   │
  └──────────────────────────────────────────────┘


=============================================================================
INTERVIEW Q&A
=============================================================================

INTERVIEW: Q: Explain how Meltdown works and why KPTI fixes it.
           A: Meltdown exploits speculative execution: the CPU reads kernel
              memory before the permission check completes, and the read
              leaves a trace in cache. The attacker probes cache timing to
              recover the data. KPTI unmaps kernel pages entirely from the
              user page table, so there's nothing to speculatively read.
              The cost is a CR3 switch (TLB flush) on every syscall.

INTERVIEW: Q: Why is Spectre harder to fix than Meltdown?
           A: Meltdown is a specific Intel bug -- the CPU doesn't check
              permissions early enough during speculation. Fixed by unmapping
              kernel pages (KPTI). Spectre exploits branch prediction, which
              is fundamental to all high-performance CPUs. You can't remove
              branch prediction without losing ~90% of performance. Every
              mitigation (retpoline, IBRS, IBPB) is a targeted patch for one
              attack vector, and new Spectre variants keep appearing.

INTERVIEW: Q: Your HFT system runs on dedicated bare-metal servers with
              no multi-tenant risk. What mitigations can you safely disable?
           A: On single-tenant bare metal: disable KPTI (no untrusted user
              code), disable STIBP (no hostile sibling thread), disable IBPB
              (no cross-process attacks to worry about). Keep retpoline if
              running third-party libraries with indirect calls. Use
              mitigations=off kernel boot param. This recovers 15-30% of
              syscall-path performance.

INTERVIEW: Q: How would a cache timing attack extract an AES key?
           A: AES T-table implementations access lookup tables at indices
              derived from the key. Using Flush+Reload on the shared
              OpenSSL library, an attacker flushes all T-table cache lines,
              waits for the victim to encrypt, then measures which lines
              were reloaded. After enough observations, the attacker can
              reconstruct which table indices (and thus key bytes) were used.
              Fix: use constant-time AES (AES-NI instructions).

INTERVIEW: Q: What is the Rowhammer attack and how does ECC memory help?
           A: Rowhammer rapidly activates DRAM rows to cause bit flips in
              adjacent rows via electrical coupling. ECC memory corrects
              single-bit errors per word, which blocks most basic attacks.
              However, multi-bit flips in the same ECC word can overwhelm
              correction, and ECCploit showed you can craft bit flip
              patterns that evade ECC. So ECC raises the bar significantly
              but is not a complete defense.

INTERVIEW: Q: What's the difference between Prime+Probe and Flush+Reload?
           A: Flush+Reload requires SHARED MEMORY between attacker and
              victim (e.g., shared libraries, deduplicated pages). It's
              simpler and more precise -- monitors individual cache lines.
              Prime+Probe works WITHOUT shared memory by filling cache sets
              with attacker data and checking what was evicted. It's noisier
              (cache set granularity vs cache line) but works across VMs
              and processes without shared pages.


=============================================================================
KEY TAKEAWAYS
=============================================================================

  1. SIDE CHANNELS EXPLOIT IMPLEMENTATION, NOT SPECIFICATION.
     The ISA says kernel memory is protected. The microarchitecture leaks
     it through cache timing. Formal correctness proofs don't help here.

  2. EVERY MITIGATION HAS A MEASURABLE PERFORMANCE COST.
     KPTI alone can cost 5-30% on syscall-heavy workloads. In HFT, this
     directly translates to slower order execution.

  3. SPECTRE IS A FUNDAMENTAL PROBLEM.
     Branch prediction is essential for performance. Every mitigation is
     a patch, not a cure. New variants will keep appearing.

  4. HFT FIRMS MAKE CONSCIOUS SECURITY/PERFORMANCE TRADEOFFS.
     Single-tenant bare metal with mitigations=off is common. The risk
     model is different from cloud providers.

  5. UNDERSTANDING THE HARDWARE IS NON-NEGOTIABLE.
     You cannot reason about these attacks or their costs without
     understanding caches, TLBs, branch prediction, and speculative
     execution at the microarchitectural level.
"""

import os
import sys
import time
import ctypes
import struct
import platform
import subprocess
import statistics
from typing import List, Tuple, Dict, Optional

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates timing attacks and cache side channels using Python
# timing measurements. In production C/C++, you would use rdtsc/rdtscp for
# cycle-accurate timing and clflush/clflushopt for cache manipulation.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_linux() -> bool:
    return platform.system() == "Linux"

def _is_macos() -> bool:
    return platform.system() == "Darwin"

def _read_file(path: str) -> Optional[str]:
    """Read a file, return None on failure."""
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except (OSError, PermissionError):
        return None

def _run_cmd(cmd: List[str], timeout: int = 5) -> Optional[str]:
    """Run a command, return stdout or None."""
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None


# ============================================================================
# DEMO 1: Cache Timing Measurement
# ============================================================================

def demo_cache_timing():
    """Demonstrate cache vs memory access time differences -- the
    fundamental primitive behind all cache side-channel attacks."""
    print("=" * 70)
    print("DEMO 1: Cache Timing Measurement")
    print("=" * 70)

    print("""
    Cache timing is the FOUNDATION of Meltdown, Spectre, and cache
    side-channel attacks. The attacker distinguishes cache hits (~4ns)
    from cache misses (~60-100ns) to infer what was accessed.

    We'll demonstrate this by:
    1. Allocating an array
    2. Accessing it to warm the cache
    3. Measuring access time (should be fast = cached)
    4. Performing work that evicts it from cache
    5. Measuring again (should be slow = uncached)
    """)

    # Allocate a large array and a probe array
    array_size = 256 * 4096  # 1 MB, page-aligned stride
    probe = bytearray(array_size)

    # Warm up: access every page-aligned element
    for i in range(256):
        probe[i * 4096] = 1

    # Measure access times when data is likely cached
    cached_times = []
    for i in range(256):
        start = time.perf_counter_ns()
        _ = probe[i * 4096]
        elapsed = time.perf_counter_ns() - start
        cached_times.append(elapsed)

    # Now do heavy work to evict cache (access a LOT of other data)
    eviction_buffer = bytearray(64 * 1024 * 1024)  # 64 MB
    total = 0
    for i in range(0, len(eviction_buffer), 64):
        total += eviction_buffer[i]

    # Measure access times when data is likely evicted
    uncached_times = []
    for i in range(256):
        start = time.perf_counter_ns()
        _ = probe[i * 4096]
        elapsed = time.perf_counter_ns() - start
        uncached_times.append(elapsed)

    cached_median = statistics.median(cached_times)
    uncached_median = statistics.median(uncached_times)

    print(f"  NOTE: Python adds overhead; raw C/asm would show ~4ns vs ~80ns.")
    print(f"  Even through Python, the RATIO reveals the cache effect.\n")
    print(f"  Cached access (median):   {cached_median:>8.0f} ns")
    print(f"  Uncached access (median): {uncached_median:>8.0f} ns")
    print(f"  Ratio (uncached/cached):  {uncached_median/max(cached_median,1):>8.1f}x")
    print()

    # Show distribution
    print("  Access time distribution (first 20 entries):")
    print(f"  {'Index':>6}  {'Cached (ns)':>12}  {'Uncached (ns)':>14}")
    print(f"  {'─'*6}  {'─'*12}  {'─'*14}")
    for i in range(20):
        print(f"  {i:>6}  {cached_times[i]:>12.0f}  {uncached_times[i]:>14.0f}")

    print(f"""
    INTERPRETATION:
    - In a real Flush+Reload attack, the attacker sets a THRESHOLD
      between cached and uncached times.
    - Any access below the threshold = cache hit = victim accessed it.
    - Python overhead makes both times larger, but the ratio persists.
    - In native code (C/asm), the gap is dramatic: ~4ns vs ~80ns.

    In HFT, this same cache behavior affects YOUR hot path:
    - Keep order book data in L1/L2 cache for fast access
    - Cache misses on critical path add 50-100ns per miss
    """)


# ============================================================================
# DEMO 2: Speculative Execution Concept
# ============================================================================

def demo_spectre_concept():
    """Illustrate the Spectre bounds-check bypass concept with a
    safe Python simulation showing how branch prediction enables
    out-of-bounds access."""
    print("=" * 70)
    print("DEMO 2: Spectre Bounds-Check Bypass Concept")
    print("=" * 70)

    print("""
    Spectre Variant 1 tricks the branch predictor into speculatively
    executing past a bounds check. We simulate the concept in Python.

    Victim function (C-like pseudocode):
        if (x < array1_size) {
            y = array2[array1[x] * 256];
        }

    Attack: train predictor with valid x, then pass out-of-bounds x.
    The CPU speculates past the bounds check and touches array2 at
    an index derived from secret memory.
    """)

    # Simulated victim
    array1 = bytearray([10, 20, 30, 40, 50, 60, 70, 80])
    array1_size = len(array1)
    # "Secret" data placed after array1 in our simulation
    secret = bytearray(b"SECRET_KEY_12345")

    # Probe array: 256 entries, simulating cache lines
    probe_array_hits = [0] * 256

    # Combined memory layout (simulating contiguous memory)
    # In real attack, array1 and secret are adjacent in memory
    combined = bytearray(array1) + bytearray(secret)

    def victim_function(x: int, do_speculative: bool = False):
        """Simulated victim with bounds check."""
        if do_speculative or x < array1_size:
            # In a real CPU, this executes speculatively even when
            # x >= array1_size (if branch predictor says "take branch")
            leaked_byte = combined[x]
            probe_index = leaked_byte & 0xFF
            probe_array_hits[probe_index] += 1
            return True
        return False

    # Phase 1: Train the branch predictor (use valid indices)
    print("  Phase 1: Training branch predictor with valid accesses...")
    training_rounds = 100
    for _ in range(training_rounds):
        for i in range(array1_size):
            victim_function(i)

    print(f"    Trained with {training_rounds * array1_size} valid calls")

    # Phase 2: Reset probe and attempt out-of-bounds access
    # (simulating what the CPU does speculatively)
    print("\n  Phase 2: Simulating speculative out-of-bounds access...")
    probe_array_hits = [0] * 256

    # Access indices into the "secret" region
    for i in range(len(secret)):
        target_index = array1_size + i  # out of bounds!
        # In real attack, CPU speculates past the bounds check
        victim_function(target_index, do_speculative=True)

    # Phase 3: Analyze probe array (Flush+Reload equivalent)
    print("\n  Phase 3: Analyzing probe array for leaked data...")
    print(f"\n  Probe array entries with hits (simulated cache hits):")
    leaked_bytes = []
    for i in range(256):
        if probe_array_hits[i] > 0:
            leaked_bytes.append((i, probe_array_hits[i]))
            ch = chr(i) if 32 <= i < 127 else '.'
            print(f"    Index {i:3d} (0x{i:02x}, '{ch}'): "
                  f"{probe_array_hits[i]} hits")

    recovered = bytes([b for b, _ in leaked_bytes])
    print(f"\n  Recovered secret bytes: {recovered}")
    print(f"  Original secret:       {bytes(secret)}")

    print(f"""
    KEY POINTS:
    - The bounds check (x < array1_size) SHOULD prevent access
    - But the CPU speculatively executes past it (wrong prediction)
    - The speculative load touches the probe array at secret-derived index
    - Cache side-channel reveals which probe entries were accessed
    - This works ACROSS PROCESS BOUNDARIES on real hardware

    HFT RELEVANCE:
    - Retpoline mitigation slows indirect calls by ~5-10%
    - Hot-path function pointers (strategy dispatch, order routing)
      pay this cost on every invocation
    - Consider: direct calls or devirtualization on hot paths
    """)


# ============================================================================
# DEMO 3: Mitigation Status Check
# ============================================================================

def demo_mitigation_status():
    """Check the current system's side-channel mitigation status and
    estimate the performance overhead."""
    print("=" * 70)
    print("DEMO 3: System Mitigation Status & Performance Overhead")
    print("=" * 70)

    print("""
    Every modern OS applies side-channel mitigations by default.
    Let's check what's active on THIS system and estimate the cost.
    """)

    if _is_linux():
        _check_linux_mitigations()
    elif _is_macos():
        _check_macos_mitigations()
    else:
        print("  Unsupported platform for detailed mitigation checks.")
        print(f"  Platform: {platform.system()}")

    # Measure syscall overhead (proxy for KPTI cost)
    print("\n  Measuring syscall overhead (indicator of KPTI cost)...")
    print("  (Rapid getpid() calls -- pure syscall, no I/O)\n")

    iterations = 100_000
    start = time.perf_counter_ns()
    for _ in range(iterations):
        os.getpid()
    elapsed_ns = time.perf_counter_ns() - start

    avg_ns = elapsed_ns / iterations
    print(f"    Iterations:        {iterations:>12,}")
    print(f"    Total time:        {elapsed_ns/1e6:>12.2f} ms")
    print(f"    Avg per syscall:   {avg_ns:>12.0f} ns")
    print(f"    Calls per second:  {1e9/avg_ns:>12,.0f}")

    print(f"""
    REFERENCE VALUES (native C, not Python):
    ┌───────────────────────┬────────────┐
    │ Configuration         │ getpid()   │
    ├───────────────────────┼────────────┤
    │ No mitigations        │   ~100 ns  │
    │ KPTI only             │   ~300 ns  │
    │ KPTI + IBRS           │   ~500 ns  │
    │ All mitigations       │   ~800 ns  │
    └───────────────────────┴────────────┘

    Our Python measurement ({avg_ns:.0f} ns) includes interpreter overhead.
    The RELATIVE cost of mitigations is what matters for HFT.
    """)

    # Measure context switch overhead (IBPB cost proxy)
    print("  Measuring context switch indicator (pipe round-trip)...")
    r_fd, w_fd = os.pipe()

    pid = os.fork() if _is_linux() or _is_macos() else None

    if pid is not None:
        if pid == 0:
            # Child: read then write
            os.close(w_fd)
            for _ in range(1000):
                data = os.read(r_fd, 1)
                # We can't write to r_fd, so just exit
            os._exit(0)
        else:
            # Parent: write then measure
            os.close(r_fd)
            start = time.perf_counter_ns()
            for _ in range(1000):
                os.write(w_fd, b"x")
            elapsed_pipe = time.perf_counter_ns() - start
            os.close(w_fd)
            os.waitpid(pid, 0)

            avg_pipe_ns = elapsed_pipe / 1000
            print(f"    Avg pipe write:    {avg_pipe_ns:>12.0f} ns")
            print(f"    (Includes context switch overhead from IBPB/STIBP)")
    else:
        print("    (fork() not available on this platform, skipping)")


def _check_linux_mitigations():
    """Check Linux-specific mitigation status."""
    print("  Linux Mitigation Status:")
    print("  " + "─" * 60)

    # Check /sys/devices/system/cpu/vulnerabilities/
    vuln_dir = "/sys/devices/system/cpu/vulnerabilities"
    vulns = [
        ("meltdown", "Meltdown"),
        ("spectre_v1", "Spectre v1 (bounds check bypass)"),
        ("spectre_v2", "Spectre v2 (branch target injection)"),
        ("spec_store_bypass", "Speculative Store Bypass"),
        ("l1tf", "L1 Terminal Fault"),
        ("mds", "Microarchitectural Data Sampling"),
        ("tsx_async_abort", "TSX Asynchronous Abort"),
        ("mmio_stale_data", "MMIO Stale Data"),
        ("retbleed", "Retbleed"),
        ("srso", "Speculative Return Stack Overflow"),
    ]

    for filename, label in vulns:
        status = _read_file(f"{vuln_dir}/{filename}")
        if status:
            # Color code: green for mitigated, red for vulnerable
            if "Not affected" in status or "Mitigation" in status:
                indicator = "[OK]"
            elif "Vulnerable" in status:
                indicator = "[!!]"
            else:
                indicator = "[??]"
            print(f"    {indicator} {label}:")
            print(f"         {status}")
        else:
            print(f"    [--] {label}: (not available)")

    # Check kernel boot params
    cmdline = _read_file("/proc/cmdline")
    if cmdline:
        print(f"\n  Kernel command line (mitigation-relevant):")
        for param in cmdline.split():
            if any(k in param.lower() for k in
                   ["mitigat", "spectre", "meltdown", "pti",
                    "ibrs", "ibpb", "stibp", "retpoline", "mds",
                    "l1tf", "nospec", "nosmt"]):
                print(f"    {param}")

    # Check if SMT is active
    smt_active = _read_file("/sys/devices/system/cpu/smt/active")
    smt_control = _read_file("/sys/devices/system/cpu/smt/control")
    if smt_active:
        print(f"\n  SMT (Hyperthreading): active={smt_active}, "
              f"control={smt_control}")
        if smt_active == "1":
            print("    WARNING: SMT is active. Cross-thread side channels "
                  "are possible.")
            print("    HFT recommendation: disable SMT on latency-critical "
                  "cores.")


def _check_macos_mitigations():
    """Check macOS-specific mitigation status."""
    print("  macOS Mitigation Status:")
    print("  " + "─" * 60)

    # Check CPU brand
    cpu_brand = _run_cmd(["sysctl", "-n", "machdep.cpu.brand_string"])
    if cpu_brand:
        print(f"    CPU: {cpu_brand}")

        if "Apple" in cpu_brand:
            print("""
    Apple Silicon (M1/M2/M3/M4) mitigations:
    - Meltdown:  NOT AFFECTED (ARM design not vulnerable)
    - Spectre v1: Mitigated in software (compiler barriers)
    - Spectre v2: Mitigated in hardware (different BTB design)
    - Rowhammer: LPDDR design is more resistant (not immune)
    - DMP (Data Memory-dependent Prefetcher): NEW side channel
      unique to Apple Silicon -- GoFetch attack (2024)

    Performance impact: MINIMAL on Apple Silicon.
    Most mitigations are in hardware, not software patches.
            """)
        else:
            print("""
    Intel Mac mitigations (applied via macOS updates):
    - KPTI: Enabled (since macOS 10.13.2 supplemental update)
    - Spectre: Mitigated via microcode + compiler changes
    - Performance impact: Similar to Linux (5-30% on syscalls)
            """)

    # Check if running in a VM
    hw_model = _run_cmd(["sysctl", "-n", "hw.model"])
    if hw_model:
        print(f"    Hardware model: {hw_model}")
        if "Virtual" in (hw_model or ""):
            print("    Running in VM: additional L1TF/MDS mitigations apply.")

    # Show relevant sysctl values
    print("\n  Relevant system parameters:")
    params = [
        "hw.physicalcpu",
        "hw.logicalcpu",
        "hw.l1dcachesize",
        "hw.l2cachesize",
        "hw.cachelinesize",
        "kern.tsc_rebase_abs_time",
    ]
    for param in params:
        value = _run_cmd(["sysctl", "-n", param])
        if value:
            if "cachesize" in param:
                try:
                    value = f"{int(value):,} bytes ({int(value)//1024} KB)"
                except ValueError:
                    pass
            print(f"    {param}: {value}")


# ============================================================================
# DEMO 4: Rowhammer Concept Simulation
# ============================================================================

def demo_rowhammer_simulation():
    """Simulate the Rowhammer concept: repeated memory access patterns
    and their potential for inducing bit flips."""
    print("=" * 70)
    print("DEMO 4: Rowhammer Concept Simulation")
    print("=" * 70)

    print("""
    Rowhammer exploits DRAM physics: rapidly accessing one row causes
    charge leakage in adjacent rows, potentially flipping bits.

    We CANNOT actually trigger Rowhammer from Python (need clflush
    and precise physical address control), but we can:
    1. Simulate the access pattern
    2. Show how bit flips affect security-critical structures
    3. Demonstrate the page table entry attack concept
    """)

    # Simulate DRAM row layout
    print("  Simulated DRAM Bank Layout:")
    print("  " + "─" * 50)

    row_size = 8192  # 8 KB per row (simplified)
    num_rows = 8
    dram_bank = []
    for i in range(num_rows):
        row = bytearray(row_size)
        if i % 2 == 0:
            # Even rows: "normal data"
            for j in range(row_size):
                row[j] = 0xAA
        else:
            # Odd rows: "security-critical data"
            for j in range(row_size):
                row[j] = 0x00
        dram_bank.append(row)

    # Show initial state
    for i in range(num_rows):
        content = dram_bank[i][0]
        label = "aggressor" if i in (2, 4) else ("victim" if i == 3 else "data")
        print(f"    Row {i}: [0x{content:02X}] * {row_size} bytes  ({label})")

    # Simulate hammering
    print(f"\n  Simulating double-sided Rowhammer...")
    print(f"  Hammering Row 2 and Row 4 (victim: Row 3)")

    hammer_count = 1_000_000
    accesses = 0
    for _ in range(hammer_count):
        _ = dram_bank[2][0]  # Access aggressor row
        _ = dram_bank[4][0]  # Access aggressor row
        accesses += 2

    # Simulate bit flips (can't actually cause them from Python)
    # Show what WOULD happen
    print(f"    Total accesses: {accesses:,}")
    print(f"    (Real Rowhammer needs ~millions of accesses with clflush)")

    print(f"""
  Simulated bit flip effects on a Page Table Entry (PTE):

  Original PTE (row 3, offset 0x100):
  ┌─────────────────────────────────────────────────────┐
  │ Bit 63 │ ... │ Bit 7 │ Bit 6 │ ... │ Bit 1 │ Bit 0 │
  │  NX=1  │     │ Dirty │ Access│     │  R/W  │Present│
  │        │     │   0   │   0   │     │   0   │   1   │
  └─────────────────────────────────────────────────────┘

  After bit flip at Bit 1 (R/W):
  ┌─────────────────────────────────────────────────────┐
  │  NX=1  │     │   0   │   0   │     │   1   │   1   │
  │        │     │       │       │     │ FLIP! │       │
  └─────────────────────────────────────────────────────┘
  Page changed from READ-ONLY to READ-WRITE!
  Attacker can now write to kernel memory via this page.
    """)

    # Demonstrate PTE bit flip attack
    print("  PTE Bit Flip Attack Simulation:")
    print("  " + "─" * 50)

    # Simulate a PTE
    pte_value = 0x800000012345_001  # NX=1, Present=1, R/W=0, PFN=0x12345
    print(f"    Original PTE: 0x{pte_value:016X}")
    print(f"      Present: {pte_value & 1}")
    print(f"      R/W:     {(pte_value >> 1) & 1} (read-only)")
    print(f"      User:    {(pte_value >> 2) & 1}")
    print(f"      NX:      {(pte_value >> 63) & 1} (no-execute)")

    # Flip bit 1 (R/W)
    flipped_pte = pte_value ^ (1 << 1)
    print(f"\n    Flipped PTE:  0x{flipped_pte:016X}")
    print(f"      Present: {flipped_pte & 1}")
    print(f"      R/W:     {(flipped_pte >> 1) & 1} (READ-WRITE -- ESCALATED!)")
    print(f"      User:    {(flipped_pte >> 2) & 1}")
    print(f"      NX:      {(flipped_pte >> 63) & 1}")

    # Flip bit 63 (NX)
    flipped_nx = pte_value ^ (1 << 63)
    print(f"\n    NX-flipped PTE: 0x{flipped_nx:016X}")
    print(f"      NX:      {(flipped_nx >> 63) & 1} (executable -- CODE INJECTION!)")

    print(f"""
    REAL-WORLD ROWHAMMER EXPLOITS:
    - Google Project Zero (2015): gained kernel privileges on Linux
    - Drammer (2016): Android root exploit via Rowhammer
    - Throwhammer (2018): remote Rowhammer via RDMA
    - TRRespass (2020): bypassed TRR mitigations
    - Half-Double (2021): Rowhammer at distance of 2 rows

    DEFENSE IN HFT:
    - Always use ECC memory (DDR4/DDR5 ECC)
    - Single-tenant = reduced attack surface
    - Monitor ECC error counters (edac-utils on Linux)
    """)


# ============================================================================
# DEMO 5: Mitigation Performance Overhead Benchmark
# ============================================================================

def demo_mitigation_overhead():
    """Benchmark operations affected by side-channel mitigations
    to quantify the performance cost."""
    print("=" * 70)
    print("DEMO 5: Mitigation Overhead Benchmark")
    print("=" * 70)

    print("""
    Side-channel mitigations add overhead to specific operations.
    We'll benchmark the operations most affected:

    1. Syscall overhead (KPTI cost)
    2. Process creation (IBPB cost -- full predictor flush)
    3. File I/O (combined KPTI + context switch cost)
    4. Memory mapping (TLB flush cost)

    These are EXACTLY the operations that matter in HFT hot paths.
    """)

    results: Dict[str, float] = {}

    # 1. Syscall microbenchmark
    print("  [1/4] Syscall overhead (getpid)...")
    times = []
    for _ in range(10):
        start = time.perf_counter_ns()
        for _ in range(10_000):
            os.getpid()
        elapsed = time.perf_counter_ns() - start
        times.append(elapsed / 10_000)
    results["syscall_ns"] = statistics.median(times)
    print(f"    Median: {results['syscall_ns']:.0f} ns/call")

    # 2. Process creation overhead
    print("  [2/4] Process creation overhead (fork+exit)...")
    times = []
    count = 50
    for _ in range(count):
        start = time.perf_counter_ns()
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        os.waitpid(pid, 0)
        elapsed = time.perf_counter_ns() - start
        times.append(elapsed)
    results["fork_us"] = statistics.median(times) / 1000
    print(f"    Median: {results['fork_us']:.0f} us/fork")

    # 3. File I/O overhead (open + read + close)
    print("  [3/4] File I/O overhead (open/read/close)...")
    # Create a temp file
    test_file = "/tmp/side_channel_bench.tmp"
    with open(test_file, "wb") as f:
        f.write(b"x" * 4096)

    times = []
    for _ in range(1000):
        start = time.perf_counter_ns()
        fd = os.open(test_file, os.O_RDONLY)
        os.read(fd, 4096)
        os.close(fd)
        elapsed = time.perf_counter_ns() - start
        times.append(elapsed)
    results["file_io_us"] = statistics.median(times) / 1000
    os.unlink(test_file)
    print(f"    Median: {results['file_io_us']:.1f} us/cycle")

    # 4. Memory mapping overhead
    print("  [4/4] Memory mapping overhead (mmap/munmap)...")
    import mmap

    times = []
    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    map_size = 64 * page_size  # 256 KB

    for _ in range(500):
        # Use anonymous mmap
        start = time.perf_counter_ns()
        fd = -1
        if _is_macos():
            mm = mmap.mmap(fd, map_size, mmap.MAP_PRIVATE | 0x1000)  # MAP_ANON
        else:
            mm = mmap.mmap(fd, map_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
        mm.close()
        elapsed = time.perf_counter_ns() - start
        times.append(elapsed)
    results["mmap_us"] = statistics.median(times) / 1000
    print(f"    Median: {results['mmap_us']:.1f} us/cycle")

    # Summary
    print(f"""
  ┌─────────────────────────────────────────────────────────────────┐
  │  BENCHMARK RESULTS (Python overhead included)                  │
  ├──────────────────────┬──────────────────────────────────────────┤
  │  Syscall (getpid)    │ {results['syscall_ns']:>8.0f} ns                            │
  │  Fork + exit         │ {results['fork_us']:>8.0f} us                            │
  │  File I/O cycle      │ {results['file_io_us']:>8.1f} us                            │
  │  mmap/munmap cycle   │ {results['mmap_us']:>8.1f} us                            │
  └──────────────────────┴──────────────────────────────────────────┘

  WHAT MITIGATIONS COST (estimated native overhead):
  ┌────────────────────┬──────────┬──────────┬────────────┐
  │ Operation          │ Clean    │ Mitigated│ Overhead   │
  ├────────────────────┼──────────┼──────────┼────────────┤
  │ syscall (getpid)   │  ~100 ns │  ~500 ns │  +400%     │
  │ fork + exit        │  ~100 us │  ~150 us │  +50%      │
  │ open/read/close    │   ~3 us  │   ~5 us  │  +66%      │
  │ mmap + munmap      │   ~5 us  │   ~8 us  │  +60%      │
  └────────────────────┴──────────┴──────────┴────────────┘

  HFT OPTIMIZATION STRATEGIES:
  ─────────────────────────────
  1. MINIMIZE SYSCALLS on the hot path
     - Use io_uring (batched async I/O, fewer user/kernel transitions)
     - Use DPDK/kernel bypass for network I/O (zero syscalls)
     - Use huge pages (fewer page faults = fewer syscalls)

  2. AVOID FORK on the hot path
     - Pre-fork worker processes at startup
     - Use threads (shared address space, no IBPB flush)

  3. PRE-MAP ALL MEMORY at startup
     - mmap + mlock everything before trading begins
     - Use huge pages to reduce TLB pressure

  4. CONSIDER mitigations=off on dedicated hardware
     - Single-tenant, bare metal, no untrusted code
     - Recovers 15-30% syscall-path performance
     - Common practice at HFT firms (calculated risk)
    """)


# ============================================================================
# Main
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 71: SECURITY SIDE CHANNELS")
    print("  When Hardware Leaks Your Secrets")
    print("=" * 70)
    print()
    print("  Topics: Meltdown, Spectre, Rowhammer, Cache Timing Attacks")
    print("  Focus:  Attack mechanisms + mitigation performance costs")
    print("  HFT:    Every mitigation costs latency -- know the tradeoffs")
    print()

    demos = [
        ("Cache Timing Measurement", demo_cache_timing),
        ("Spectre Concept", demo_spectre_concept),
        ("Mitigation Status", demo_mitigation_status),
        ("Rowhammer Simulation", demo_rowhammer_simulation),
        ("Mitigation Overhead", demo_mitigation_overhead),
    ]

    for i, (name, func) in enumerate(demos, 1):
        try:
            func()
        except Exception as e:
            print(f"\n  [!] Demo {i} ({name}) failed: {e}")
            print(f"      (May require specific OS features or permissions)")
        print()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Lipp et al., "Meltdown: Reading Kernel Memory from User Space" (2018,
#   USENIX Security). https://meltdownattack.com/
# - Kocher et al., "Spectre Attacks: Exploiting Speculative Execution"
#   (2019, IEEE S&P). https://spectreattack.com/
# - LWN.net, "The current state of kernel page-table isolation" — how KPTI
#   splits page tables to mitigate Meltdown, and its ~5% syscall cost.
#   https://lwn.net/Articles/741878/
# =============================================================================

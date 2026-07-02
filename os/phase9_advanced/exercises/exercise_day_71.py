"""
Exercise Day 71: Security Side Channels
=========================================

Side-channel attacks exploit information leaked through physical or
architectural properties of a system rather than software vulnerabilities.
Spectre, Meltdown, and cache timing attacks fundamentally changed how CPUs
and operating systems handle isolation boundaries.

For HFT systems, side-channel mitigations impose direct performance costs:
KPTI adds ~5% syscall overhead, retpolines slow indirect branches, and
speculative execution restrictions reduce IPC. Understanding these tradeoffs
is critical for tuning latency-sensitive production systems.

Topics covered:
- Spectre vs Meltdown attack mechanisms
- KPTI (Kernel Page Table Isolation) design and cost
- Retpoline indirect branch mitigation
- Cache timing attack principles
- Rowhammer and physical attack vectors
"""

import os
import sys
import time
import struct
import threading
import collections
import json
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: What is the fundamental difference between Spectre and Meltdown?
# a) Spectre targets AMD processors, Meltdown targets Intel processors
# b) Spectre exploits speculative execution to leak data across
#    privilege boundaries within a process; Meltdown exploits
#    out-of-order execution to read kernel memory from userspace
# c) Spectre only works in virtual machines, Meltdown only on bare metal
# d) Spectre is a software bug, Meltdown is a hardware design flaw

# Q2: What does KPTI (Kernel Page Table Isolation) do?
# a) Encrypts kernel memory pages to prevent unauthorized access
# b) Maintains separate page tables for user and kernel mode, so
#    kernel memory is not mapped while in userspace
# c) Isolates each process's page table from all others
# d) Prevents the kernel from accessing user memory

# Q3: How does a retpoline mitigate Spectre v2 (branch target injection)?
# a) It disables speculative execution entirely on the CPU
# b) It replaces indirect branches with a return-based trampoline
#    that traps the speculative execution in a benign infinite loop
# c) It randomizes branch target addresses on every call
# d) It adds a hardware barrier before every indirect branch

# Q4: What is the fundamental principle behind a cache timing attack?
# a) The attacker directly reads the victim's cache lines
# b) Memory accesses that hit the cache are measurably faster than
#    cache misses, allowing an attacker to infer which addresses
#    were recently accessed
# c) The attacker modifies cache replacement policy via software
# d) Cache timing attacks require physical access to the CPU

# Q5: What is the Rowhammer attack vector?
# a) Hammering a specific CPU register to cause a buffer overflow
# b) Repeatedly accessing specific DRAM rows to cause bit flips in
#    adjacent rows due to electrical interference, potentially
#    bypassing memory protection
# c) Overloading the memory controller with concurrent requests
# d) Exploiting a flaw in the memory bus protocol

# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: Cache Timing Demonstration
# Measure and compare access times for data that is likely in cache
# vs data that is likely evicted. Allocate a large array, access a
# subset to warm the cache, then time accesses to both cached and
# uncached regions. Show the timing difference that enables attacks.
def exercise_1():
    """Demonstrate cache timing differences in array access patterns."""
    pass


# Exercise 2: Speculative Execution Simulator
# Simulate speculative execution with rollback. Model a simple
# pipeline that speculatively executes past a branch, performs
# a memory access that loads a cache line, then rolls back the
# architectural state but not the cache state. Show how the
# cache side effect persists after rollback.
def exercise_2():
    """Simulate speculative execution with cache side effects."""
    pass


# Exercise 3: KPTI Overhead Calculator
# Calculate the performance cost of KPTI for syscall-heavy workloads.
# KPTI adds TLB flush overhead on every user/kernel transition.
# Model the cost with and without PCID (Process Context IDentifiers)
# optimization. Given a workload's syscall rate, compute the overhead.
def exercise_3():
    """Calculate KPTI overhead for syscall-heavy workloads."""
    pass


# Exercise 4: Branch Predictor Training Model
# Simulate a branch predictor (2-bit saturating counter) and show
# how an attacker can train it with a chosen pattern, then exploit
# it when the victim runs. Model the misprediction window that
# enables Spectre-style leaks.
def exercise_4():
    """Model branch predictor training and misprediction."""
    pass


# Exercise 5: Mitigation Performance Impact Analysis
# Analyze the combined performance impact of multiple side-channel
# mitigations (KPTI, retpoline, SSBD, IBPB) across different
# workload types: syscall-heavy, branch-heavy, memory-intensive,
# and mixed HFT workloads. Show cumulative overhead percentages.
def exercise_5():
    """Analyze mitigation performance impact across workload types."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) Spectre exploits speculative execution across privilege or
#     process boundaries - the CPU speculatively executes code that
#     leaks data via cache side channels. Meltdown exploits a specific
#     Intel flaw where out-of-order execution temporarily accesses
#     kernel memory before the permission check completes, leaking
#     data through cache timing. Both are hardware design issues.
#
# Q2: b) KPTI maintains separate page tables for user and kernel
#     mode. When running in userspace, the kernel's page table entries
#     are unmapped (except for minimal entry/exit trampolines). This
#     prevents Meltdown from reading kernel memory, at the cost of
#     TLB flushes on every syscall/interrupt transition (~5% overhead).
#
# Q3: b) A retpoline replaces indirect branches (jmp *reg) with a
#     sequence that uses a return instruction through a trampoline.
#     The speculative execution follows the return into a pause loop
#     (lfence; jmp), wasting speculative cycles harmlessly. When the
#     return address resolves, the correct target executes. This costs
#     ~5-10% on branch-heavy code.
#
# Q4: b) Cache hits take ~4ns while cache misses take ~100ns to DRAM.
#     By timing how long a memory access takes, an attacker can
#     determine whether a specific address was recently accessed (by
#     the victim). This is the building block for Flush+Reload,
#     Prime+Probe, and Evict+Time attacks.
#
# Q5: b) Rowhammer exploits DRAM physics: rapidly reading (hammering)
#     rows causes electrical disturbance that flips bits in adjacent
#     rows. By carefully choosing which rows to hammer, an attacker
#     can flip bits in page table entries, gaining write access to
#     arbitrary memory. Mitigations include TRR (Target Row Refresh)
#     and ECC memory.


# Exercise 1 Solution:
def solution_1():
    """Demonstrate cache timing differences in array access patterns."""
    # We cannot directly control CPU cache from Python, but we can
    # demonstrate the principle by comparing access patterns that
    # exhibit cache-friendly vs cache-unfriendly behavior.

    ARRAY_SIZE = 1_000_000
    CACHE_LINE_BYTES = 64
    STRIDE_CACHED = 1           # Sequential: cache-friendly
    STRIDE_UNCACHED = 4096      # Large stride: cache-unfriendly (page-sized jumps)
    ITERATIONS = 5

    # Create a large array
    data = list(range(ARRAY_SIZE))

    def timed_sequential_access(arr, count):
        """Access elements sequentially (cache-friendly)."""
        total = 0
        for i in range(count):
            total += arr[i]
        return total

    def timed_strided_access(arr, count, stride):
        """Access elements with large stride (cache-unfriendly)."""
        total = 0
        idx = 0
        accessed = 0
        while accessed < count and idx < len(arr):
            total += arr[idx]
            idx += stride
            accessed += 1
        return total

    def timed_random_access(arr, indices):
        """Random access (worst case for cache)."""
        total = 0
        for idx in indices:
            total += arr[idx]
        return total

    access_count = 100000

    print("Cache Timing Side Channel Demonstration")
    print(f"Array size: {ARRAY_SIZE:,} elements")
    print(f"Accesses per test: {access_count:,}")
    print()

    # Sequential access (simulates "in cache")
    seq_times = []
    for _ in range(ITERATIONS):
        start = time.perf_counter()
        timed_sequential_access(data, access_count)
        seq_times.append(time.perf_counter() - start)
    avg_seq = sum(seq_times) / len(seq_times)
    ns_per_seq = (avg_seq / access_count) * 1e9

    # Strided access (simulates partial cache misses)
    stride_count = min(access_count, ARRAY_SIZE // STRIDE_UNCACHED)
    stride_times = []
    for _ in range(ITERATIONS):
        start = time.perf_counter()
        timed_strided_access(data, stride_count, STRIDE_UNCACHED)
        stride_times.append(time.perf_counter() - start)
    avg_stride = sum(stride_times) / len(stride_times)
    ns_per_stride = (avg_stride / stride_count) * 1e9

    # Random access (simulates cache misses)
    import random
    random.seed(42)
    rand_indices = [random.randint(0, ARRAY_SIZE - 1) for _ in range(access_count)]
    rand_times = []
    for _ in range(ITERATIONS):
        start = time.perf_counter()
        timed_random_access(data, rand_indices)
        rand_times.append(time.perf_counter() - start)
    avg_rand = sum(rand_times) / len(rand_times)
    ns_per_rand = (avg_rand / access_count) * 1e9

    print(f"  Sequential (cache-friendly): {ns_per_seq:.1f}ns/access")
    print(f"  Strided (partial misses):    {ns_per_stride:.1f}ns/access")
    print(f"  Random (cache-unfriendly):   {ns_per_rand:.1f}ns/access")
    print(f"  Random/Sequential ratio:     {ns_per_rand/ns_per_seq:.2f}x")
    print()

    # Demonstrate the attack principle
    print("Attack principle:")
    print(f"  A cache hit vs miss timing difference of "
          f"{ns_per_rand - ns_per_seq:.1f}ns per access")
    print(f"  is enough to distinguish whether a victim recently")
    print(f"  accessed a specific memory location.")
    print()
    print("  In a real Flush+Reload attack on x86:")
    print("    Cache hit (L1):   ~4ns")
    print("    Cache hit (L3):   ~40ns")
    print("    Cache miss (DRAM): ~100ns")
    print("    Distinguishable with rdtsc (cycle counter)")


# Exercise 2 Solution:
def solution_2():
    """Simulate speculative execution with cache side effects."""

    class CPUSimulator:
        def __init__(self, memory_size=256):
            self.memory = [0] * memory_size
            self.cache = set()         # Set of cached addresses
            self.registers = [0] * 8   # R0-R7
            self.arch_state = None     # Checkpoint for rollback

        def checkpoint(self):
            """Save architectural state before speculation."""
            self.arch_state = {
                "memory": list(self.memory),
                "registers": list(self.registers),
                # Note: cache state is NOT checkpointed
            }

        def rollback(self):
            """Rollback architectural state but NOT cache."""
            if self.arch_state:
                self.memory = self.arch_state["memory"]
                self.registers = self.arch_state["registers"]
                self.arch_state = None

        def load(self, addr):
            """Load from memory, adding to cache."""
            if 0 <= addr < len(self.memory):
                self.cache.add(addr)  # Side effect: cache line loaded
                return self.memory[addr]
            return 0

        def is_cached(self, addr):
            """Check if address is in cache (timing side channel)."""
            return addr in self.cache

        def flush_cache(self):
            """Flush entire cache."""
            self.cache.clear()

    # Simulate Spectre v1 (bounds check bypass)
    cpu = CPUSimulator(memory_size=256)

    # Secret data at addresses 128-131
    secret = [ord('H'), ord('F'), ord('T'), ord('!')]
    for i, val in enumerate(secret):
        cpu.memory[128 + i] = val

    # Public array at addresses 0-15
    public_array_base = 0
    public_array_size = 16
    for i in range(public_array_size):
        cpu.memory[i] = i * 10

    # Probe array at addresses 64-127 (used to leak via cache)
    probe_array_base = 64

    print("Speculative Execution Side Channel Simulation")
    print("=" * 50)
    print()

    print("Memory layout:")
    print(f"  Public array:  addresses 0-{public_array_size-1}")
    print(f"  Probe array:   addresses {probe_array_base}-{probe_array_base+63}")
    print(f"  Secret data:   addresses 128-131 = "
          f"{[chr(s) for s in secret]}")
    print()

    # The attack: speculatively access memory beyond bounds
    leaked_bytes = []
    for byte_offset in range(len(secret)):
        cpu.flush_cache()

        # Attacker provides malicious index that passes speculative
        # bounds check: index = 128 + byte_offset - public_array_base
        malicious_index = 128 + byte_offset

        # Simulate: CPU speculatively executes past bounds check
        # In real Spectre, the branch predictor is trained to predict
        # "in bounds" and the bounds check is slow (cache miss)

        # Step 1: Checkpoint state
        cpu.checkpoint()

        # Step 2: Speculatively load the secret byte
        secret_byte = cpu.load(malicious_index)

        # Step 3: Use secret byte to index into probe array
        # This loads probe_array[secret_byte] into cache
        probe_addr = probe_array_base + (secret_byte % 64)
        cpu.load(probe_addr)

        # Step 4: CPU realizes bounds check failed - ROLLBACK
        # Architectural state is restored, but cache is NOT
        cpu.rollback()

        # Step 5: Attacker probes cache to find which probe line was loaded
        for guess in range(256):
            test_addr = probe_array_base + (guess % 64)
            if cpu.is_cached(test_addr):
                # Found a cached line - this reveals the secret byte
                # (In real attacks, multiple candidates are possible;
                #  statistical analysis over many runs resolves ambiguity)
                leaked_bytes.append(guess)
                break

        print(f"  Byte {byte_offset}: speculated load @{malicious_index}, "
              f"cache hit at probe @{probe_addr}, "
              f"leaked value = {secret_byte} ('{chr(secret_byte)}')")

    print()
    print(f"  Leaked secret: {''.join(chr(b) for b in leaked_bytes)}")
    print()
    print("Key insight: architectural rollback restored registers and memory,")
    print("but the cache side effect persisted, allowing the attacker to")
    print("recover the speculatively-accessed secret data.")


# Exercise 3 Solution:
def solution_3():
    """Calculate KPTI overhead for syscall-heavy workloads."""
    # KPTI overhead parameters
    TLB_FLUSH_COST_NS = 300        # Full TLB flush per transition
    PCID_SWITCH_COST_NS = 50       # With PCID: just CR3 switch, no flush
    SYSCALL_BASE_COST_NS = 200     # Base syscall cost without KPTI
    TRANSITIONS_PER_SYSCALL = 2    # Enter kernel + return to user

    # Workload profiles: syscalls per second
    workloads = {
        "HFT_Order_Path": {
            "syscalls_per_sec": 500_000,
            "description": "High-frequency order submission and market data",
        },
        "Web_Server": {
            "syscalls_per_sec": 100_000,
            "description": "HTTP request handling with I/O",
        },
        "Database": {
            "syscalls_per_sec": 200_000,
            "description": "Disk I/O, network, and memory operations",
        },
        "Compute_Bound": {
            "syscalls_per_sec": 1_000,
            "description": "Mathematical computation with rare I/O",
        },
        "Network_Intensive": {
            "syscalls_per_sec": 800_000,
            "description": "Packet processing, many send/recv calls",
        },
    }

    print("KPTI Overhead Analysis")
    print(f"TLB flush cost: {TLB_FLUSH_COST_NS}ns (without PCID)")
    print(f"CR3 switch cost: {PCID_SWITCH_COST_NS}ns (with PCID)")
    print(f"Base syscall cost: {SYSCALL_BASE_COST_NS}ns")
    print(f"Transitions per syscall: {TRANSITIONS_PER_SYSCALL}")
    print()

    header = (f"  {'Workload':25s} {'Syscalls/s':>12s} {'No KPTI':>10s} "
              f"{'KPTI':>10s} {'KPTI+PCID':>10s} "
              f"{'Ovhd%':>7s} {'PCID%':>7s}")
    print(header)
    print("  " + "-" * (len(header) - 2))

    for name, profile in workloads.items():
        rate = profile["syscalls_per_sec"]

        # Without KPTI
        base_us = (rate * SYSCALL_BASE_COST_NS) / 1000

        # With KPTI (full TLB flush)
        kpti_per_syscall = TRANSITIONS_PER_SYSCALL * TLB_FLUSH_COST_NS
        kpti_us = (rate * (SYSCALL_BASE_COST_NS + kpti_per_syscall)) / 1000

        # With KPTI + PCID
        pcid_per_syscall = TRANSITIONS_PER_SYSCALL * PCID_SWITCH_COST_NS
        pcid_us = (rate * (SYSCALL_BASE_COST_NS + pcid_per_syscall)) / 1000

        overhead_kpti = ((kpti_us / base_us) - 1) * 100
        overhead_pcid = ((pcid_us / base_us) - 1) * 100

        print(f"  {name:25s} {rate:>12,d} {base_us:>8.0f}us "
              f"{kpti_us:>8.0f}us {pcid_us:>8.0f}us "
              f"{overhead_kpti:>6.1f}% {overhead_pcid:>6.1f}%")

    print()

    # Measure actual syscall overhead on this system
    print("Actual syscall measurement on this system:")
    iterations = 100000
    start = time.perf_counter()
    for _ in range(iterations):
        os.getpid()
    elapsed = time.perf_counter() - start
    avg_ns = (elapsed / iterations) * 1e9

    print(f"  os.getpid() avg: {avg_ns:.0f}ns")
    print(f"  Estimated KPTI contribution: "
          f"~{TRANSITIONS_PER_SYSCALL * TLB_FLUSH_COST_NS}ns of that")
    print()

    # HFT impact
    print("HFT Impact:")
    hft_rate = 500_000
    kpti_added_ns = TRANSITIONS_PER_SYSCALL * TLB_FLUSH_COST_NS
    pcid_added_ns = TRANSITIONS_PER_SYSCALL * PCID_SWITCH_COST_NS
    total_kpti_added_ms = (hft_rate * kpti_added_ns) / 1e6
    total_pcid_added_ms = (hft_rate * pcid_added_ns) / 1e6
    print(f"  At {hft_rate:,} syscalls/sec:")
    print(f"    KPTI overhead: {total_kpti_added_ms:.1f}ms/sec "
          f"({kpti_added_ns}ns/syscall)")
    print(f"    KPTI+PCID overhead: {total_pcid_added_ms:.1f}ms/sec "
          f"({pcid_added_ns}ns/syscall)")
    print(f"    PCID saves: {total_kpti_added_ms - total_pcid_added_ms:.1f}ms/sec")


# Exercise 4 Solution:
def solution_4():
    """Model branch predictor training and misprediction."""

    class TwoBitPredictor:
        """2-bit saturating counter branch predictor."""
        # States: 0=Strongly Not Taken, 1=Weakly Not Taken,
        #         2=Weakly Taken, 3=Strongly Taken
        def __init__(self, num_entries=16):
            self.table = [0] * num_entries  # Start at "Strongly Not Taken"
            self.num_entries = num_entries
            self.correct = 0
            self.incorrect = 0
            self.history = []

        def _index(self, pc):
            return pc % self.num_entries

        def predict(self, pc):
            """Return prediction: True=Taken, False=Not Taken."""
            idx = self._index(pc)
            return self.table[idx] >= 2

        def update(self, pc, actually_taken):
            """Update predictor state based on actual outcome."""
            idx = self._index(pc)
            predicted_taken = self.table[idx] >= 2

            if predicted_taken == actually_taken:
                self.correct += 1
            else:
                self.incorrect += 1

            # Update saturating counter
            if actually_taken:
                self.table[idx] = min(3, self.table[idx] + 1)
            else:
                self.table[idx] = max(0, self.table[idx] - 1)

            self.history.append({
                "pc": pc,
                "predicted": predicted_taken,
                "actual": actually_taken,
                "correct": predicted_taken == actually_taken,
                "state": self.table[idx],
            })

        def accuracy(self):
            total = self.correct + self.incorrect
            return self.correct / total if total > 0 else 0.0

    # Scenario: Spectre v2 (Branch Target Injection) simulation
    bp = TwoBitPredictor(num_entries=16)
    branch_pc = 5  # The branch instruction's "program counter"

    print("Branch Predictor Training (Spectre v2 Simulation)")
    print("=" * 55)
    print()

    # Phase 1: Attacker trains the predictor
    print("Phase 1: Attacker trains predictor (branch at PC=5)")
    print("  Training: branch is TAKEN for 20 iterations")
    for i in range(20):
        bp.update(branch_pc, actually_taken=True)
    print(f"  Predictor state after training: {bp.table[bp._index(branch_pc)]} "
          f"(3=Strongly Taken)")
    print(f"  Accuracy so far: {bp.accuracy():.1%}")
    print()

    # Phase 2: Victim executes - branch should NOT be taken
    print("Phase 2: Victim executes (branch should be NOT TAKEN)")
    mispredictions = 0
    speculative_window = []
    for i in range(5):
        prediction = bp.predict(branch_pc)
        bp.update(branch_pc, actually_taken=False)
        if prediction:  # Misprediction: predicted taken, was not taken
            mispredictions += 1
            speculative_window.append(i)
        print(f"  Iteration {i}: predicted={'TAKEN' if prediction else 'NOT_TAKEN':>9s}, "
              f"actual=NOT_TAKEN, "
              f"{'MISPREDICTION' if prediction else 'correct':>14s}, "
              f"state={bp.table[bp._index(branch_pc)]}")
    print()
    print(f"  Mispredictions during victim phase: {mispredictions}/5")
    print(f"  Speculative execution windows (attack opportunities): "
          f"{speculative_window}")
    print()

    # Phase 3: Show misprediction cost
    CORRECT_PREDICT_CYCLES = 1     # No penalty
    MISPREDICT_CYCLES = 15         # Pipeline flush penalty (~15 cycles)
    SPECULATIVE_WINDOW_NS = 5      # ~5ns of speculative execution

    print("Phase 3: Performance impact of misprediction")
    print(f"  Correct prediction cost: {CORRECT_PREDICT_CYCLES} cycle")
    print(f"  Misprediction cost: {MISPREDICT_CYCLES} cycles (pipeline flush)")
    print(f"  Speculative window: ~{SPECULATIVE_WINDOW_NS}ns "
          f"(enough to load a cache line)")
    print()

    # Full accuracy analysis with mixed pattern
    bp2 = TwoBitPredictor(num_entries=16)
    print("Phase 4: Predictor accuracy on different patterns")
    patterns = [
        ("Always taken", [True] * 100),
        ("Always not taken", [False] * 100),
        ("Alternating", [True, False] * 50),
        ("75% taken", ([True] * 3 + [False]) * 25),
        ("Random-ish", [i % 7 < 4 for i in range(100)]),
    ]

    for name, pattern in patterns:
        bp_test = TwoBitPredictor(num_entries=16)
        for outcome in pattern:
            bp_test.update(0, outcome)
        print(f"  {name:20s}: accuracy = {bp_test.accuracy():.1%}, "
              f"mispredictions = {bp_test.incorrect}")

    print()
    print("Spectre v2 insight: attacker trains predictor in their context,")
    print("then victim runs with the poisoned predictor state. The first")
    print("few victim branches are mispredicted, creating a speculative")
    print("execution window where secret data can be leaked via cache.")


# Exercise 5 Solution:
def solution_5():
    """Analyze mitigation performance impact across workload types."""
    # Mitigation overhead percentages for different workload characteristics
    mitigations = {
        "KPTI": {
            "description": "Kernel Page Table Isolation (Meltdown fix)",
            "syscall_heavy": 5.0,
            "branch_heavy": 0.5,
            "memory_intensive": 1.0,
            "compute_bound": 0.1,
        },
        "Retpoline": {
            "description": "Indirect branch isolation (Spectre v2 fix)",
            "syscall_heavy": 2.0,
            "branch_heavy": 8.0,
            "memory_intensive": 1.5,
            "compute_bound": 3.0,
        },
        "SSBD": {
            "description": "Speculative Store Bypass Disable (Spectre v4)",
            "syscall_heavy": 2.0,
            "branch_heavy": 3.0,
            "memory_intensive": 5.0,
            "compute_bound": 2.0,
        },
        "IBPB": {
            "description": "Indirect Branch Prediction Barrier",
            "syscall_heavy": 1.0,
            "branch_heavy": 2.0,
            "memory_intensive": 0.5,
            "compute_bound": 0.5,
        },
        "L1TF_flush": {
            "description": "L1 Terminal Fault mitigation (L1D cache flush)",
            "syscall_heavy": 3.0,
            "branch_heavy": 0.5,
            "memory_intensive": 2.0,
            "compute_bound": 0.2,
        },
    }

    workload_types = ["syscall_heavy", "branch_heavy",
                      "memory_intensive", "compute_bound"]
    workload_labels = {
        "syscall_heavy": "Syscall-Heavy",
        "branch_heavy": "Branch-Heavy",
        "memory_intensive": "Memory-Intensive",
        "compute_bound": "Compute-Bound",
    }

    print("Side-Channel Mitigation Performance Impact Analysis")
    print("=" * 65)
    print()

    # Individual mitigation impact
    print("Individual mitigation overhead (% performance loss):")
    header = f"  {'Mitigation':15s}"
    for wt in workload_types:
        header += f" {workload_labels[wt]:>16s}"
    print(header)
    print("  " + "-" * (len(header) - 2))

    for mit_name, mit_data in mitigations.items():
        row = f"  {mit_name:15s}"
        for wt in workload_types:
            row += f" {mit_data[wt]:>15.1f}%"
        print(row)
    print()

    # Cumulative impact (approximately multiplicative)
    print("Cumulative impact (all mitigations enabled):")
    for wt in workload_types:
        cumulative = 1.0
        for mit_data in mitigations.values():
            cumulative *= (1 + mit_data[wt] / 100)
        total_overhead = (cumulative - 1) * 100
        print(f"  {workload_labels[wt]:20s}: {total_overhead:.1f}% total overhead")
    print()

    # HFT-specific workload analysis
    print("HFT Workload Analysis:")
    hft_workloads = {
        "Market Data Feed": {
            "mix": {"syscall_heavy": 0.4, "branch_heavy": 0.1,
                    "memory_intensive": 0.3, "compute_bound": 0.2},
            "base_latency_ns": 500,
        },
        "Order Matching": {
            "mix": {"syscall_heavy": 0.2, "branch_heavy": 0.3,
                    "memory_intensive": 0.2, "compute_bound": 0.3},
            "base_latency_ns": 200,
        },
        "Risk Calculation": {
            "mix": {"syscall_heavy": 0.1, "branch_heavy": 0.2,
                    "memory_intensive": 0.4, "compute_bound": 0.3},
            "base_latency_ns": 1000,
        },
        "Network I/O Path": {
            "mix": {"syscall_heavy": 0.6, "branch_heavy": 0.1,
                    "memory_intensive": 0.2, "compute_bound": 0.1},
            "base_latency_ns": 300,
        },
    }

    for name, workload in hft_workloads.items():
        weighted_overhead = 0
        for wt, weight in workload["mix"].items():
            wt_overhead = 1.0
            for mit_data in mitigations.values():
                wt_overhead *= (1 + mit_data[wt] / 100)
            weighted_overhead += weight * (wt_overhead - 1)

        total_pct = weighted_overhead * 100
        base_ns = workload["base_latency_ns"]
        added_ns = base_ns * weighted_overhead
        mitigated_ns = base_ns + added_ns

        print(f"\n  {name}:")
        print(f"    Base latency: {base_ns}ns")
        print(f"    Mitigation overhead: {total_pct:.1f}%")
        print(f"    Added latency: {added_ns:.0f}ns")
        print(f"    Mitigated latency: {mitigated_ns:.0f}ns")

    # Selective mitigation strategy
    print("\n\nSelective Mitigation Strategy for HFT:")
    print("  High priority (keep enabled):")
    print("    - KPTI: prevents kernel memory leaks, moderate cost")
    print("    - Retpoline: prevents cross-process speculation leaks")
    print("  Consider disabling (with risk acceptance):")
    print("    - SSBD: high memory overhead, attack requires local access")
    print("    - L1TF flush: costly on VM exit, consider bare metal instead")
    print("  Always evaluate:")
    print("    - Test with mitigations disabled: boot with mitigations=off")
    print("    - Measure actual latency impact on your specific workload")
    print("    - Balance security risk vs latency requirement")

    # Simulate measurement
    print("\nSimulated measurement (Python overhead as proxy):")
    iterations = 200000
    start = time.perf_counter()
    total = 0
    for i in range(iterations):
        total += i * i  # Compute-bound
    compute_time = time.perf_counter() - start

    start = time.perf_counter()
    for _ in range(iterations):
        os.getpid()   # Syscall-heavy
    syscall_time = time.perf_counter() - start

    print(f"  Compute loop ({iterations} iters): {compute_time*1000:.1f}ms")
    print(f"  Syscall loop ({iterations} calls): {syscall_time*1000:.1f}ms")
    print(f"  Syscall/Compute ratio: {syscall_time/compute_time:.2f}x")
    print(f"  (KPTI impact is proportional to this ratio)")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 71: Security Side Channels")
    print("=" * 60)
    print("\n--- Solution 1: Cache Timing Demonstration ---")
    solution_1()
    print("\n--- Solution 2: Speculative Execution Simulator ---")
    solution_2()
    print("\n--- Solution 3: KPTI Overhead Calculator ---")
    solution_3()
    print("\n--- Solution 4: Branch Predictor Training ---")
    solution_4()
    print("\n--- Solution 5: Mitigation Performance Impact ---")
    solution_5()

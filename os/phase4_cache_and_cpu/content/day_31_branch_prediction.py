"""
Day 31 -- Branch Prediction
============================

THEORY
------
Modern superscalar CPUs execute instructions in a deep pipeline (14-20 stages
on Intel Skylake/Ice Lake). When the CPU encounters a conditional branch, it
cannot know which path to fetch next until the branch condition is evaluated --
which may be several stages away. Stalling the pipeline would waste 14-20
cycles *per branch*. Branch prediction solves this by *guessing* the outcome
and speculatively fetching/executing the predicted path.

A misprediction triggers a PIPELINE FLUSH: all speculatively executed work is
discarded and the pipeline restarts from the correct target. On a modern
out-of-order core this costs ~15-20 cycles.

KEY STRUCTURES
--------------

Branch Target Buffer (BTB)
~~~~~~~~~~~~~~~~~~~~~~~~~~
    +------------------+-------------------+------------------+
    | Branch PC (tag)  | Predicted Target  | Branch Type      |
    +------------------+-------------------+------------------+
    | 0x4010a0         | 0x4010f0          | Conditional      |
    | 0x4010c8         | 0x401200          | Indirect Call    |
    | 0x401130         | 0x401080          | Loop Back-edge   |
    +------------------+-------------------+------------------+

    The BTB caches (branch_address -> predicted_target) so the fetch unit
    can redirect *without waiting* for decode. Indexed by lower bits of PC.

Pattern History Table (PHT) -- 2-bit Saturating Counter
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    Each entry is a 2-bit counter:

        State 0: Strongly Not-Taken  (predict NOT TAKEN)
        State 1: Weakly Not-Taken    (predict NOT TAKEN)
        State 2: Weakly Taken        (predict TAKEN)
        State 3: Strongly Taken      (predict TAKEN)

    Transitions:
        Branch Taken     -> counter = min(counter + 1, 3)
        Branch Not-Taken -> counter = max(counter - 1, 0)

    This means one anomaly does NOT flip the prediction -- the counter
    must cross the midpoint. This is why a sorted array branch predicts
    well: long runs of same outcome keep the counter saturated.

    Modern CPUs use *global history* (gshare/TAGE) combining the last N
    branch outcomes with the PC to index into the PHT. TAGE predictors
    achieve 95-99% accuracy on typical workloads.

Speculative Execution
~~~~~~~~~~~~~~~~~~~~~
    CPU Pipeline (simplified):

    Fetch -> Decode -> Rename -> Dispatch -> Execute -> Writeback -> Retire
    |                                                                |
    |  <-- speculative (can be flushed) -->  |  <-- committed -->    |
    |                                                                |
    +--- On mispredict: flush everything between Fetch and Retire ---+

    The CPU *commits* results only at Retire. If a mispredict is detected
    at Execute, all younger instructions are squashed. The frontend is
    redirected to the correct path and refills the pipeline from scratch.

    Security note: Spectre exploits speculative execution to leak data
    through microarchitectural side channels (cache timing).


PIPELINE FLUSH COST IN HFT CONTEXT
-----------------------------------
    Typical HFT tick-to-trade budget: 1-5 microseconds (1000-5000 ns)
    Pipeline flush penalty:           ~15-20 ns per mispredict
    Hot-path branches:                ~50-200 per order decision

    If 10% of 100 branches mispredict = 10 flushes * 17 ns = 170 ns
    That is 3-17% of the ENTIRE latency budget wasted on mispredicts.

    HFT firms combat this with:
    - Branchless programming (CMOV, arithmetic masks, lookup tables)
    - Data-dependent branch elimination via sorting/partitioning
    - Profile-guided optimization (PGO) with __builtin_expect / likely()
    - Keeping hot paths linear (no-branch fast path, branch on slow path)


BRANCHLESS PROGRAMMING TECHNIQUES
----------------------------------
    1. Conditional move (CMOV):
       result = a if cond else b  -->  compiled to CMOV, no branch

    2. Arithmetic mask:
       mask = -(cond)             # 0xFFFFFFFF if true, 0x00000000 if false
       result = (a & mask) | (b & ~mask)

    3. Lookup table:
       table[0] = handler_false
       table[1] = handler_true
       result = table[cond]       # Indirect load, no branch

    4. Math replacement:
       abs(x) = (x ^ (x >> 31)) - (x >> 31)    # No branch
       max(a,b) = a ^ ((a ^ b) & -(a < b))      # No branch


=============================================================================
INTERVIEW Q&A (HFT Focus)
=============================================================================

Q: What is branch prediction and why does it matter for performance?
A: Branch prediction is a CPU mechanism that guesses the outcome of
   conditional branches before the condition is evaluated, allowing the
   pipeline to continue fetching and executing instructions speculatively.
   It matters because a misprediction causes a pipeline flush, discarding
   ~15-20 cycles of work. On a 3 GHz core, that is ~5-7 ns per mispredict.
   In tight loops with millions of iterations, mispredictions can degrade
   throughput by 5-10x.

Q: Explain the sorted vs unsorted array branch prediction example.
A: Consider summing elements > 128 from an array of values 0-255.
   SORTED: The branch (value > 128) is first always-not-taken, then
   always-taken. The predictor learns the pattern quickly and achieves
   near-perfect accuracy. Only ~1 mispredict at the transition point.
   UNSORTED: The branch outcome is essentially random (50/50). The
   predictor cannot learn a pattern, so it mispredicts ~50% of the time.
   Result: sorted can be 3-6x faster than unsorted, purely due to
   branch prediction -- the actual computation is identical.

Q: What is speculative execution?
A: After a branch prediction, the CPU does not wait for confirmation --
   it immediately begins fetching, decoding, and executing instructions
   along the predicted path. These results are held in a reorder buffer
   and only "committed" (made architecturally visible) when the branch
   is resolved. If the prediction was wrong, all speculative work is
   discarded (pipeline flush). This is the basis of Spectre-class
   vulnerabilities, where speculative memory accesses leave observable
   traces in the cache hierarchy.

Q: What are branchless programming techniques?
A: Techniques to eliminate conditional branches from hot paths:
   - Conditional moves (CMOV): the compiler emits CMOV instead of a
     branch+jump, executing both paths and selecting the result.
   - Arithmetic masks: use -(condition) to create a bitmask (all 1s or
     all 0s) and blend results with bitwise AND/OR.
   - Lookup tables: replace if/else with table[condition].
   - Math tricks: abs, min, max via XOR and shifts without branching.
   Trade-off: branchless code always does more work per iteration, but
   avoids the catastrophic cost of mispredictions. It wins when branch
   predictability is low (<85% accuracy).

Q: How does branch prediction relate to HFT latency?
A: In HFT, the tick-to-trade path is typically 1-5 microseconds. Each
   branch mispredict costs ~15-20 ns, and a hot path may contain 50-200
   branches. If predictability drops from 99% to 90%, the added
   misprediction cost can consume 5-15% of the total latency budget.
   HFT firms mitigate this by: (1) profiling branch miss rates with
   perf stat, (2) rewriting hot-path conditionals as branchless code,
   (3) sorting or partitioning data to make branches predictable,
   (4) using PGO and __builtin_expect to hint the compiler, and
   (5) keeping the fast path linear with branches only on error/slow paths.
"""

import time
import random
import struct
import sys
import platform
import os


# =============================================================================
# Utility
# =============================================================================

def _header(title: str) -> None:
    """Print a formatted demo header."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width)


def _time_ns() -> int:
    """High-resolution monotonic time in nanoseconds."""
    return time.monotonic_ns()


def _median(values: list) -> float:
    """Return median of a list of numbers."""
    s = sorted(values)
    n = len(s)
    if n % 2 == 1:
        return float(s[n // 2])
    return (s[n // 2 - 1] + s[n // 2]) / 2.0


def _benchmark(func, *args, trials: int = 5, warmup: int = 2):
    """Run func(*args) with warmup, return median time in ns and the result."""
    result = None
    for _ in range(warmup):
        result = func(*args)
    times = []
    for _ in range(trials):
        t0 = _time_ns()
        result = func(*args)
        t1 = _time_ns()
        times.append(t1 - t0)
    return _median(times), result


# =============================================================================
# DEMO 1: Classic Sorted vs Unsorted Array -- Branch Prediction
# =============================================================================

def demo_sorted_vs_unsorted():
    """
    The canonical branch prediction demonstration.

    Sum all elements > THRESHOLD from an array.
    - Sorted array:   branch is predictable (long runs of same outcome)
    - Unsorted array:  branch is ~50% random -> massive misprediction rate

    Expected result: sorted version 2-6x faster.
    """
    _header("DEMO 1: Sorted vs Unsorted Array (Branch Prediction)")

    SIZE = 200_000
    THRESHOLD = 128
    random.seed(42)

    data = [random.randint(0, 255) for _ in range(SIZE)]
    sorted_data = sorted(data)

    def sum_above_threshold(arr):
        total = 0
        for val in arr:
            if val > THRESHOLD:   # <-- the critical branch
                total += val
        return total

    def sum_above_threshold_branchless(arr):
        """Branchless alternative: always add, multiply by condition."""
        total = 0
        for val in arr:
            # (val > THRESHOLD) evaluates to 0 or 1 in Python
            total += val * (val > THRESHOLD)
        return total

    # -- Unsorted, branchy --
    t_unsorted, result_unsorted = _benchmark(sum_above_threshold, data)

    # -- Sorted, branchy --
    t_sorted, result_sorted = _benchmark(sum_above_threshold, sorted_data)

    # -- Unsorted, branchless --
    t_branchless, result_branchless = _benchmark(
        sum_above_threshold_branchless, data
    )

    # Verify correctness
    assert result_unsorted == result_sorted == result_branchless, \
        "Results must match!"

    print(f"\n  Array size:    {SIZE:,} elements (values 0-255)")
    print(f"  Threshold:     > {THRESHOLD}")
    print(f"  Sum result:    {result_unsorted:,}\n")

    print(f"  Unsorted (branchy):    {t_unsorted / 1e6:8.2f} ms")
    print(f"  Sorted   (branchy):    {t_sorted / 1e6:8.2f} ms")
    print(f"  Unsorted (branchless): {t_branchless / 1e6:8.2f} ms")

    if t_sorted > 0:
        speedup = t_unsorted / t_sorted
        print(f"\n  Sorted speedup vs unsorted: {speedup:.2f}x")
    if t_branchless > 0:
        bl_speedup = t_unsorted / t_branchless
        print(f"  Branchless speedup vs unsorted branchy: {bl_speedup:.2f}x")

    print("\n  WHY: Sorted array creates long runs of same branch outcome.")
    print("  The 2-bit saturating counter stays saturated -> near-zero")
    print("  mispredictions. Unsorted array is ~50% random -> ~50% miss rate.")
    print("  Each mispredict flushes the pipeline (~15-20 cycles wasted).")


# =============================================================================
# DEMO 2: Branch Predictor Simulator (1-bit and 2-bit Saturating Counter)
# =============================================================================

class OneBitPredictor:
    """
    Simplest branch predictor: remembers last outcome.

        predict = last_outcome
        update(outcome): last_outcome = outcome

    Problem: alternating patterns (T, NT, T, NT) -> 100% mispredict.
    """

    def __init__(self):
        self.state = True  # Start predicting Taken

    def predict(self) -> bool:
        return self.state

    def update(self, taken: bool) -> None:
        self.state = taken

    @property
    def name(self) -> str:
        return "1-bit"


class TwoBitSaturatingPredictor:
    """
    2-bit saturating counter (used in real CPUs as building block).

    States:  0 = Strongly Not-Taken
             1 = Weakly Not-Taken
             2 = Weakly Taken
             3 = Strongly Taken

    Predict TAKEN if state >= 2, else NOT-TAKEN.

    Transitions:
        Taken     -> state = min(state + 1, 3)
        Not-Taken -> state = max(state - 1, 0)
    """

    STATE_NAMES = [
        "Strongly NT", "Weakly NT", "Weakly T", "Strongly T"
    ]

    def __init__(self):
        self.state = 2  # Start weakly taken

    def predict(self) -> bool:
        return self.state >= 2

    def update(self, taken: bool) -> None:
        if taken:
            self.state = min(self.state + 1, 3)
        else:
            self.state = max(self.state - 1, 0)

    @property
    def name(self) -> str:
        return "2-bit saturating"


def generate_pattern(name: str, length: int) -> list:
    """Generate a branch outcome pattern."""
    if name == "always_taken":
        return [True] * length
    elif name == "never_taken":
        return [False] * length
    elif name == "alternating":
        return [(i % 2 == 0) for i in range(length)]
    elif name == "random_50":
        random.seed(12345)
        return [random.random() < 0.5 for _ in range(length)]
    elif name == "random_90":
        random.seed(12345)
        return [random.random() < 0.9 for _ in range(length)]
    elif name == "sorted_transition":
        # First half not-taken, second half taken (like sorted array)
        mid = length // 2
        return [False] * mid + [True] * (length - mid)
    elif name == "repeating_3":
        # T, T, T, NT, T, T, T, NT, ...  (75% taken, periodic)
        pattern = [True, True, True, False]
        return (pattern * (length // 4 + 1))[:length]
    else:
        raise ValueError(f"Unknown pattern: {name}")


def demo_branch_predictor_simulator():
    """
    Simulate 1-bit and 2-bit saturating counter predictors on various
    branch patterns. Show prediction accuracy for each combination.

    This demonstrates WHY 2-bit counters are used: they tolerate
    one-off anomalies without flipping the prediction.
    """
    _header("DEMO 2: Branch Predictor Simulator")

    PATTERN_LENGTH = 10_000

    patterns = [
        ("always_taken",       "Always Taken (100% T)"),
        ("never_taken",        "Never Taken (100% NT)"),
        ("alternating",        "Alternating (T,NT,T,NT...)"),
        ("random_50",          "Random 50/50"),
        ("random_90",          "Random 90% Taken"),
        ("sorted_transition",  "Sorted Transition (NT..NT,T..T)"),
        ("repeating_3",        "Repeating (T,T,T,NT,T,T,T,NT...)"),
    ]

    predictors_factory = [OneBitPredictor, TwoBitSaturatingPredictor]

    print(f"\n  Simulating {PATTERN_LENGTH:,} branches per pattern\n")
    print(f"  {'Pattern':<38} {'1-bit Acc':>10} {'2-bit Acc':>10}")
    print(f"  {'-'*38} {'-'*10} {'-'*10}")

    for pat_name, pat_desc in patterns:
        outcomes = generate_pattern(pat_name, PATTERN_LENGTH)
        accuracies = []

        for factory in predictors_factory:
            predictor = factory()
            correct = 0
            for outcome in outcomes:
                prediction = predictor.predict()
                if prediction == outcome:
                    correct += 1
                predictor.update(outcome)
            accuracy = correct / len(outcomes) * 100
            accuracies.append(accuracy)

        print(f"  {pat_desc:<38} {accuracies[0]:>9.2f}% {accuracies[1]:>9.2f}%")

    # -- Detailed trace for alternating pattern (first 16 branches) --
    print("\n  --- Detailed Trace: Alternating Pattern (first 16 branches) ---")
    print(f"  {'Step':>4}  {'Actual':>6}  {'1b-Pred':>7} {'1b-Hit':>6}  "
          f"{'2b-State':>12} {'2b-Pred':>7} {'2b-Hit':>6}")
    print(f"  {'----':>4}  {'------':>6}  {'-------':>7} {'------':>6}  "
          f"{'--------':>12} {'-------':>7} {'------':>6}")

    alt_pattern = generate_pattern("alternating", 16)
    p1 = OneBitPredictor()
    p2 = TwoBitSaturatingPredictor()

    for i, outcome in enumerate(alt_pattern):
        pred1 = p1.predict()
        hit1 = pred1 == outcome

        pred2 = p2.predict()
        state_name = TwoBitSaturatingPredictor.STATE_NAMES[p2.state]
        hit2 = pred2 == outcome

        actual_str = "T" if outcome else "NT"
        pred1_str = "T" if pred1 else "NT"
        hit1_str = "HIT" if hit1 else "MISS"
        pred2_str = "T" if pred2 else "NT"
        hit2_str = "HIT" if hit2 else "MISS"

        print(f"  {i:>4}  {actual_str:>6}  {pred1_str:>7} {hit1_str:>6}  "
              f"{state_name:>12} {pred2_str:>7} {hit2_str:>6}")

        p1.update(outcome)
        p2.update(outcome)

    print("\n  KEY INSIGHT: 1-bit predictor gets 0% on alternating (always")
    print("  one step behind). 2-bit counter does better because it requires")
    print("  two consecutive misses to flip, providing hysteresis.")
    print("\n  Real CPUs use TAGE (Tagged Geometric History) with multiple")
    print("  history lengths, achieving 95-99% accuracy on typical code.")


# =============================================================================
# DEMO 3: Branchless Min/Max Using Bit Manipulation
# =============================================================================

def demo_branchless_minmax():
    """
    Demonstrate branchless min/max implementations and compare them
    against the standard branchy versions.

    In C/ASM, these compile to pure arithmetic (no branch).
    In Python, we show the technique -- real gains require C/Rust.

    Branchless max(a, b):
        diff = a - b
        mask = -(diff >> 63)       # All 1s if a < b, else all 0s (for 64-bit)
        result = a ^ ((a ^ b) & mask)

    This is equivalent to: if a < b then b else a  (no branch!)
    """
    _header("DEMO 3: Branchless Min/Max (Bit Manipulation)")

    def branchy_max(a: int, b: int) -> int:
        if a > b:
            return a
        return b

    def branchy_min(a: int, b: int) -> int:
        if a < b:
            return a
        return b

    def branchless_max(a: int, b: int) -> int:
        """Branchless max using XOR and arithmetic mask (assumes 64-bit)."""
        diff = a - b
        # Arithmetic right shift: fills with sign bit
        # In Python, we simulate 64-bit signed behavior
        # For negative diff (a < b): mask = 0xFFFFFFFFFFFFFFFF
        # For non-negative diff (a >= b): mask = 0
        sign = (diff >> 63) & 1  # 1 if a < b, 0 if a >= b
        mask = -sign  # -1 (all 1s) or 0
        # a ^ ((a ^ b) & mask): if mask=0 -> a, if mask=-1 -> a ^ (a^b) = b
        return a ^ ((a ^ b) & mask)

    def branchless_min(a: int, b: int) -> int:
        """Branchless min using XOR and arithmetic mask (assumes 64-bit)."""
        diff = a - b
        sign = (diff >> 63) & 1
        mask = -sign
        # Opposite of max: if mask=0 -> b, if mask=-1 -> b ^ (a^b) = a
        return b ^ ((a ^ b) & mask)

    def branchless_abs(x: int) -> int:
        """Branchless absolute value using arithmetic shift."""
        # mask = x >> 63  (all 1s if negative, all 0s if positive)
        mask = x >> 63
        return (x ^ mask) - mask

    def branchless_clamp(x: int, lo: int, hi: int) -> int:
        """Branchless clamp: max(lo, min(x, hi))."""
        return branchless_max(lo, branchless_min(x, hi))

    # -- Correctness verification --
    print("\n  Correctness verification:")

    test_pairs = [
        (5, 3), (3, 5), (7, 7), (0, -1), (-5, -3), (-100, 100),
        (2**30, 2**30 - 1), (0, 0), (1, -1),
    ]

    all_correct = True
    for a, b in test_pairs:
        bmax = branchless_max(a, b)
        bmin = branchless_min(a, b)
        expected_max = max(a, b)
        expected_min = min(a, b)
        if bmax != expected_max or bmin != expected_min:
            print(f"    FAIL: branchless({a},{b}) = max:{bmax},min:{bmin} "
                  f"expected max:{expected_max},min:{expected_min}")
            all_correct = False

    if all_correct:
        print("    All branchless min/max tests PASSED")

    # -- Branchless abs --
    abs_tests = [0, 1, -1, 42, -42, 2**30, -(2**30)]
    abs_correct = all(branchless_abs(x) == abs(x) for x in abs_tests)
    print(f"    Branchless abs tests: {'PASSED' if abs_correct else 'FAILED'}")

    # -- Branchless clamp --
    clamp_tests = [
        (5, 0, 10, 5), (-3, 0, 10, 0), (15, 0, 10, 10),
        (0, 0, 10, 0), (10, 0, 10, 10),
    ]
    clamp_correct = all(
        branchless_clamp(x, lo, hi) == max(lo, min(x, hi))
        for x, lo, hi, _ in clamp_tests
    )
    print(f"    Branchless clamp tests: {'PASSED' if clamp_correct else 'FAILED'}")

    # -- Performance comparison --
    SIZE = 100_000
    random.seed(99)
    pairs = [(random.randint(-1000, 1000), random.randint(-1000, 1000))
             for _ in range(SIZE)]

    def bench_branchy(pairs):
        total = 0
        for a, b in pairs:
            total += branchy_max(a, b) + branchy_min(a, b)
        return total

    def bench_branchless(pairs):
        total = 0
        for a, b in pairs:
            total += branchless_max(a, b) + branchless_min(a, b)
        return total

    t_branchy, r1 = _benchmark(bench_branchy, pairs)
    t_branchless, r2 = _benchmark(bench_branchless, pairs)

    assert r1 == r2, "Results must match!"

    print(f"\n  Performance ({SIZE:,} pairs):")
    print(f"    Branchy min/max:    {t_branchy / 1e6:8.2f} ms")
    print(f"    Branchless min/max: {t_branchless / 1e6:8.2f} ms")

    print("\n  NOTE: In Python, branchless is often SLOWER due to interpreter")
    print("  overhead (extra arithmetic). The real wins happen in C/Rust where")
    print("  branchless compiles to CMOV or pure ALU ops, eliminating pipeline")
    print("  flush risk entirely.")

    print("\n  TECHNIQUE REFERENCE (for C/Rust/ASM):")
    print("    max(a,b) = a ^ ((a ^ b) & -(a < b))")
    print("    min(a,b) = b ^ ((a ^ b) & -(a < b))")
    print("    abs(x)   = (x ^ (x >> 63)) - (x >> 63)")
    print("    clamp(x,lo,hi) = max(lo, min(x, hi))  [composed branchless]")


# =============================================================================
# DEMO 4: Predictable vs Unpredictable Branch Patterns with Timing
# =============================================================================

def demo_predictable_vs_unpredictable():
    """
    Time the exact same computation with varying branch predictability.

    We process an array and conditionally accumulate based on a comparison.
    By controlling the data pattern, we control the misprediction rate.

    Expected: highly predictable patterns run faster due to fewer flushes.
    """
    _header("DEMO 4: Predictable vs Unpredictable Branch Patterns")

    SIZE = 300_000

    def make_data(pattern_name: str) -> list:
        """Create data that induces a specific branch pattern."""
        if pattern_name == "all_above":
            # All values > 128 -> branch always taken
            return [200] * SIZE
        elif pattern_name == "all_below":
            # All values < 128 -> branch never taken
            return [50] * SIZE
        elif pattern_name == "sorted":
            # Sorted random -> long predictable runs
            random.seed(42)
            return sorted(random.randint(0, 255) for _ in range(SIZE))
        elif pattern_name == "random":
            # Random -> unpredictable ~50% branch rate
            random.seed(42)
            return [random.randint(0, 255) for _ in range(SIZE)]
        elif pattern_name == "alternating":
            # Strictly alternating above/below -> worst case
            return [200 if i % 2 == 0 else 50 for i in range(SIZE)]
        else:
            raise ValueError(f"Unknown: {pattern_name}")

    def process_with_branch(data):
        """Sum values above threshold -- has a data-dependent branch."""
        total = 0
        for val in data:
            if val > 128:
                total += val
        return total

    patterns = [
        ("all_above",   "Always Taken    (100% predictable)"),
        ("all_below",   "Never Taken     (100% predictable)"),
        ("sorted",      "Sorted Random   (long runs, ~99%)"),
        ("alternating", "Alternating     (worst case pattern)"),
        ("random",      "Random 50/50    (unpredictable)"),
    ]

    print(f"\n  Array size: {SIZE:,} elements")
    print(f"  Operation:  sum(val for val in arr if val > 128)\n")
    print(f"  {'Pattern':<42} {'Time (ms)':>10} {'Relative':>10}")
    print(f"  {'-'*42} {'-'*10} {'-'*10}")

    results = []
    for pat_name, pat_desc in patterns:
        data = make_data(pat_name)
        elapsed, total = _benchmark(process_with_branch, data)
        results.append((pat_desc, elapsed, total))

    base_time = results[0][1]  # Use "all_above" as baseline
    for desc, elapsed, total in results:
        relative = elapsed / base_time if base_time > 0 else 0
        print(f"  {desc:<42} {elapsed / 1e6:>9.2f}  {relative:>9.2f}x")

    print("\n  ANALYSIS:")
    print("  - 'Always Taken' and 'Never Taken' are equally fast: the")
    print("    predictor learns the fixed outcome and never mispredicts.")
    print("  - 'Sorted Random' is nearly as fast: long runs of identical")
    print("    outcomes keep the 2-bit counter saturated.")
    print("  - 'Random 50/50' is slowest: ~50% mispredict rate means")
    print("    half the branches cause pipeline flushes.")
    print("  - 'Alternating' is interesting: some predictors can learn")
    print("    periodic patterns, but simple 2-bit counters cannot.")


# =============================================================================
# DEMO 5: Branch Pattern Effects Visualized
# =============================================================================

def demo_branch_pattern_visualization():
    """
    Visualize how different branch patterns affect a 2-bit saturating
    counter predictor over time. Show the counter state evolution and
    cumulative accuracy.
    """
    _header("DEMO 5: Branch Pattern Effects (2-bit Counter Visualization)")

    TRACE_LEN = 40  # Short trace for visual output
    STAT_LEN = 100_000  # Long trace for accurate statistics

    patterns = [
        ("always_taken",      "Always Taken"),
        ("never_taken",       "Never Taken"),
        ("alternating",       "Alternating"),
        ("random_50",         "Random 50%"),
        ("random_90",         "Random 90%"),
        ("sorted_transition", "Sorted Transition"),
        ("repeating_3",       "Repeating (T,T,T,NT)"),
    ]

    state_chars = ["▁", "▂", "▆", "█"]  # Block elements for states

    for pat_name, pat_desc in patterns:
        # -- Visual trace --
        trace = generate_pattern(pat_name, TRACE_LEN)
        predictor = TwoBitSaturatingPredictor()

        states = []
        hits = []
        for outcome in trace:
            pred = predictor.predict()
            hits.append(pred == outcome)
            states.append(predictor.state)
            predictor.update(outcome)

        # Build visualization strings
        outcome_str = "".join("T" if t else "." for t in trace)
        state_str = "".join(state_chars[s] for s in states)
        hit_str = "".join("+" if h else "X" for h in hits)
        visual_accuracy = sum(hits) / len(hits) * 100

        # -- Accurate stats from long trace --
        long_trace = generate_pattern(pat_name, STAT_LEN)
        pred_long = TwoBitSaturatingPredictor()
        long_hits = 0
        for outcome in long_trace:
            if pred_long.predict() == outcome:
                long_hits += 1
            pred_long.update(outcome)
        long_accuracy = long_hits / STAT_LEN * 100

        print(f"\n  Pattern: {pat_desc}")
        print(f"  Outcome: {outcome_str}")
        print(f"  Counter: {state_str}")
        print(f"  Result:  {hit_str}")
        print(f"  Accuracy (first {TRACE_LEN}): {visual_accuracy:.0f}% | "
              f"Accuracy ({STAT_LEN:,}): {long_accuracy:.2f}%")

    print("\n  LEGEND:")
    print(f"    Outcome: T = Taken, . = Not-Taken")
    print(f"    Counter: {state_chars[0]}=SN {state_chars[1]}=WN "
          f"{state_chars[2]}=WT {state_chars[3]}=ST  (2-bit saturating)")
    print(f"    Result:  + = correct prediction, X = misprediction")

    # -- Summary table --
    print(f"\n  {'Pattern':<28} {'Accuracy':>10}  Notes")
    print(f"  {'-'*28} {'-'*10}  {'-'*30}")

    notes = {
        "always_taken":      "Perfect after warmup",
        "never_taken":       "Perfect after warmup",
        "alternating":       "2-bit counter oscillates",
        "random_50":         "Worst case for any predictor",
        "random_90":         "Counter stays saturated mostly",
        "sorted_transition": "Only 1-2 mispredicts at boundary",
        "repeating_3":       "Periodic; 2-bit handles well",
    }

    for pat_name, pat_desc in patterns:
        long_trace = generate_pattern(pat_name, STAT_LEN)
        p = TwoBitSaturatingPredictor()
        h = sum(1 for o in long_trace if (p.predict() == o, p.update(o))[0])
        acc = h / STAT_LEN * 100
        print(f"  {pat_desc:<28} {acc:>9.2f}%  {notes.get(pat_name, '')}")

    print("\n  HFT TAKEAWAY:")
    print("  Random branches are the enemy of performance. HFT hot paths")
    print("  should be designed so that the common case (no fill, no cancel,")
    print("  no risk limit breach) is a predictable taken/not-taken pattern,")
    print("  with rare exceptions handled on a separate slow path.")
    print("  Tools: `perf stat -e branches,branch-misses` on Linux to measure.")
    if platform.system() == "Darwin":
        print("  On macOS: Instruments > Counters > Branch Mispredictions")


# =============================================================================
# Main
# =============================================================================

def main():
    print("=" * 72)
    print("  Day 31: Branch Prediction")
    print("  Phase 4: Cache & CPU Microarchitecture")
    print("=" * 72)
    print(f"\n  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")

    demo_sorted_vs_unsorted()
    demo_branch_predictor_simulator()
    demo_branchless_minmax()
    demo_predictable_vs_unpredictable()
    demo_branch_pattern_visualization()

    # =========================================================================
    # KEY TAKEAWAYS
    # =========================================================================
    print("\n" + "=" * 72)
    print("  KEY TAKEAWAYS")
    print("=" * 72)
    print("""
  1. BRANCH PREDICTION is essential for pipelined CPUs. Mispredictions
     cause pipeline flushes costing ~15-20 cycles (~5-7 ns) each.

  2. SORTED DATA enables predictable branches. The classic sorted vs
     unsorted benchmark shows 2-6x speedup from branch prediction alone.

  3. 2-BIT SATURATING COUNTERS provide hysteresis -- one anomaly does
     not flip the prediction. Real CPUs use TAGE predictors (multiple
     history lengths) achieving 95-99% accuracy.

  4. BRANCHLESS TECHNIQUES (CMOV, arithmetic masks, lookup tables)
     eliminate misprediction risk entirely, at the cost of doing more
     work per iteration. They win when branch predictability < ~85%.

  5. HFT APPLICATIONS:
     - Profile with `perf stat -e branch-misses` (Linux) or Instruments
     - Keep hot paths linear: common case = straight-line code
     - Move error/edge-case handling to cold paths (separate functions)
     - Sort/partition data when branch predictability matters
     - Use PGO (__builtin_expect, likely/unlikely macros)
     - Branchless arithmetic for min/max/clamp/abs in signal processing

  6. SPECULATIVE EXECUTION enables the CPU to look ahead past branches
     but creates security risks (Spectre). Modern kernels apply
     mitigations (retpoline, IBRS) that can add ~2-5% overhead.

  7. RULE OF THUMB: If your hot-path branch miss rate > 5%, investigate
     branchless alternatives or data reorganization. Measure first.
""")


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Agner Fog, "The Microarchitecture of Intel, AMD and VIA CPUs" --
#   branch predictor designs and misprediction penalties per uarch.
#   https://www.agner.org/optimize/microarchitecture.pdf
# - Dan Luu, "Branch prediction" -- history from static prediction to
#   TAGE with the intuition behind each scheme.
#   https://danluu.com/branch-prediction/
# =============================================================================

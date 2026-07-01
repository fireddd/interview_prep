"""
Exercise -- Day 31: Branch Prediction
=======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_31.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary purpose of branch prediction in a pipelined CPU?
    A) To reduce the total number of branches in a program
    B) To keep the pipeline full by guessing the outcome of branches
       before they are resolved
    C) To convert conditional branches into unconditional jumps
    D) To eliminate the need for branch instructions entirely

Q2: In a 2-bit saturating counter branch predictor, what happens when the
    counter is in the "weakly taken" state (binary 10) and the branch is
    NOT taken?
    A) It transitions directly to "strongly not taken" (00)
    B) It transitions to "weakly not taken" (01)
    C) It stays at "weakly taken" (10)
    D) It transitions to "strongly taken" (11)

Q3: What does the Branch Target Buffer (BTB) store?
    A) The predicted direction (taken/not-taken) for each branch
    B) The target address of previously executed branch instructions
    C) A history of all mispredicted branches for debugging
    D) The opcodes of instructions following each branch

Q4: In the context of CPU security vulnerabilities, speculative execution
    is exploited by attacks such as Spectre because:
    A) Speculative execution writes incorrect results to main memory
    B) Even though speculative results are architecturally rolled back,
       they leave observable traces in microarchitectural state (caches)
    C) The CPU does not verify branch predictions before committing results
    D) Speculative execution disables memory protection during execution

Q5: Which of the following is the BEST example of branchless programming
    to eliminate branch misprediction overhead?
    A) Using if-else with __builtin_expect() hints
    B) Replacing a conditional with arithmetic using bit masks,
       e.g., x & -(x > 0)
    C) Using a switch-case with a default fallthrough
    D) Unrolling a loop that contains a branch

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Branch prediction guesses the outcome (taken or not-taken) so the
        CPU can speculatively fetch and execute instructions without stalling
        the pipeline while waiting for the branch condition to resolve.

Q2 = B  A 2-bit saturating counter requires two consecutive mispredictions
        to fully change its prediction. From "weakly taken" (10), a
        not-taken outcome moves it to "weakly not taken" (01), not all the
        way to "strongly not taken" (00).

Q3 = B  The BTB caches the target address (destination PC) of branch
        instructions so the CPU can begin fetching from the predicted
        target in the same cycle it identifies the branch, without waiting
        for decode.

Q4 = B  Spectre-class attacks exploit the fact that speculative execution,
        even when rolled back architecturally, modifies cache state that
        can be measured via timing side channels, leaking protected data.

Q5 = B  True branchless code replaces the conditional entirely with
        arithmetic or bitwise operations. The expression x & -(x > 0)
        evaluates to x when x > 0 and 0 otherwise, with no branch
        instruction generated. Compiler hints (__builtin_expect) still
        produce a branch -- they just bias the predictor.
"""

import os
import sys
import time
import random
import struct
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: 2-Bit Saturating Counter Branch Predictor
# =============================================================================
def exercise_1():
    """
    TODO: Implement a 2-bit saturating counter branch predictor.

    The counter has four states:
        0 = Strongly Not Taken
        1 = Weakly Not Taken
        2 = Weakly Taken
        3 = Strongly Taken

    Prediction rule:
        counter >= 2 -> predict TAKEN (True)
        counter <  2 -> predict NOT TAKEN (False)

    Update rule:
        If branch was actually TAKEN:  increment counter (saturate at 3)
        If branch was NOT TAKEN:       decrement counter (saturate at 0)

    Implement the class, then test it on these patterns:
        1. Always taken:     [True] * 20
        2. Alternating:      [True, False] * 10
        3. Random:           [random.choice([True, False]) for _ in range(20)]

    For each pattern, report:
        - Total predictions made
        - Correct predictions
        - Accuracy percentage

    Return a dict mapping pattern name to accuracy (float, 0.0 to 1.0).
    """
    pass


# =============================================================================
# EXERCISE 2: Sorted vs Unsorted Conditional Sum
# =============================================================================
def exercise_2(size=100_000, threshold=128, trials=5):
    """
    TODO: Demonstrate how branch prediction affects performance by summing
    values above a threshold in a sorted vs unsorted array.

    Steps:
        1. Create an array of `size` random integers in range [0, 255].
        2. Make a sorted copy of that array.
        3. Define a function that sums all elements > threshold using an
           if-statement (NOT a list comprehension -- we want the branch).
        4. Time `trials` runs on the UNSORTED array, take the median time.
        5. Time `trials` runs on the SORTED array, take the median time.
        6. Return a dict with:
           - "unsorted_ms": median time in milliseconds for unsorted
           - "sorted_ms":   median time in milliseconds for sorted
           - "speedup":     unsorted_ms / sorted_ms

    The sorted version should be faster because the branch predictor can
    "learn" the pattern: all False, then all True (or vice versa).
    """
    pass


# =============================================================================
# EXERCISE 3: Branchless Arithmetic
# =============================================================================
def exercise_3():
    """
    TODO: Implement branchless versions of common operations using only
    arithmetic and bitwise operators (no if/else, no ternary, no min/max
    builtins, no abs builtin).

    Assume all inputs are signed 32-bit integers (-2^31 to 2^31-1).

    Implement:
        1. branchless_abs(x)       -> absolute value of x
        2. branchless_min(a, b)    -> minimum of a and b
        3. branchless_max(a, b)    -> maximum of a and b
        4. branchless_clamp(x, lo, hi) -> x clamped to [lo, hi]

    Hint for abs: Use arithmetic right shift to create a sign mask.
           mask = x >> 31  (all 1s if negative, all 0s if positive)
           abs(x) = (x ^ mask) - mask

    Hint for min/max: Think about how to conditionally select between
           two values using the sign of their difference.

    Test each function against the builtin equivalents for a range of
    inputs including edge cases (0, -1, 1, INT_MIN+1, INT_MAX).

    Return True if all tests pass, False otherwise.
    """
    pass


# =============================================================================
# EXERCISE 4: Unpredictable Branch Cost
# =============================================================================
def exercise_4(size=500_000, trials=5):
    """
    TODO: Create a benchmark showing the cost of unpredictable branches
    in a tight loop.

    Compare three scenarios on the SAME data:
        1. "predictable":  Array of 0s and 1s in runs of 1000
                           (e.g., [0]*1000 + [1]*1000 + [0]*1000 + ...)
        2. "unpredictable": Array of 0s and 1s in fully random order
        3. "branchless":   Process the random array but use branchless
                           arithmetic instead of an if-statement

    The operation: for each element, if value == 1, add index to accumulator.
        - Branching version:   if arr[i]: acc += i
        - Branchless version:  acc += i * arr[i]

    For each scenario, time `trials` runs, take the median.

    Return a dict:
        - "predictable_ms":   median time for predictable branching
        - "unpredictable_ms": median time for unpredictable branching
        - "branchless_ms":    median time for branchless on random data
        - "branch_penalty":   unpredictable_ms / predictable_ms
    """
    pass


# =============================================================================
# EXERCISE 5: Branchless Binary Search
# =============================================================================
def exercise_5(size=1_000_000, queries=50_000, trials=5):
    """
    TODO: Implement a branchless binary search and compare it with the
    standard branching version.

    Standard binary search (branching):
        def binary_search(arr, target):
            lo, hi = 0, len(arr)
            while lo < hi:
                mid = (lo + hi) // 2
                if arr[mid] < target:
                    lo = mid + 1
                else:
                    hi = mid
            return lo

    Branchless binary search:
        Instead of if/else to update lo or hi, use conditional arithmetic:

        def branchless_binary_search(arr, target):
            lo = 0
            size = len(arr)
            while size > 1:
                half = size // 2
                # If arr[lo + half] < target, advance lo by half
                # Using branchless: lo += half * (arr[lo + half] < target)
                lo += half * (arr[lo + half] < target)
                size -= half
            # Final adjustment
            lo += (arr[lo] < target) if lo < len(arr) else 0
            return lo

    Steps:
        1. Create a sorted array of `size` unique random integers.
        2. Generate `queries` random target values (mix of present and absent).
        3. Verify both implementations return the same results.
        4. Benchmark each version over `trials` runs (median time).

    Return a dict:
        - "standard_ms":   median time for standard binary search
        - "branchless_ms": median time for branchless binary search
        - "correct":       True if both produce identical results
        - "speedup":       standard_ms / branchless_ms

    NOTE: In Python the branchless version may not be faster due to
    interpreter overhead. The real gains appear in compiled languages
    (C/C++/Rust) where the CPU pipeline is directly affected. The purpose
    here is to understand the technique.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """2-bit saturating counter branch predictor."""

    class TwoBitPredictor:
        def __init__(self):
            self.counter = 0  # Start at "Strongly Not Taken"

        def predict(self):
            """Return True if predicting TAKEN, False for NOT TAKEN."""
            return self.counter >= 2

        def update(self, actual_taken):
            """Update counter based on actual branch outcome."""
            if actual_taken:
                self.counter = min(self.counter + 1, 3)
            else:
                self.counter = max(self.counter - 1, 0)

    def test_pattern(name, pattern):
        predictor = TwoBitPredictor()
        correct = 0
        total = len(pattern)
        for actual in pattern:
            prediction = predictor.predict()
            if prediction == actual:
                correct += 1
            predictor.update(actual)
        accuracy = correct / total if total > 0 else 0.0
        return accuracy

    # Generate test patterns
    random.seed(42)
    patterns = {
        "always_taken":  [True] * 20,
        "alternating":   [True, False] * 10,
        "random":        [random.choice([True, False]) for _ in range(20)],
        "mostly_taken":  [True] * 8 + [False] + [True] * 11,
        "run_pattern":   [True] * 5 + [False] * 5 + [True] * 5 + [False] * 5,
    }

    results = {}
    print("  2-Bit Saturating Counter Branch Predictor:")
    print(f"  {'Pattern':<18} {'Correct':>8} {'Total':>6} {'Accuracy':>10}")
    print("  " + "-" * 46)

    for name, pattern in patterns.items():
        accuracy = test_pattern(name, pattern)
        results[name] = accuracy
        correct = int(accuracy * len(pattern))
        print(f"  {name:<18} {correct:>8} {len(pattern):>6} {accuracy:>9.1%}")

    # Demonstrate state transitions for alternating pattern
    print("\n  State trace for alternating [T, F, T, F, ...]:")
    state_names = ["SN (00)", "WN (01)", "WT (10)", "ST (11)"]
    pred = TwoBitPredictor()
    trace_pattern = [True, False] * 6
    for i, actual in enumerate(trace_pattern):
        prediction = pred.predict()
        hit = "HIT " if prediction == actual else "MISS"
        old_state = state_names[pred.counter]
        pred.update(actual)
        new_state = state_names[pred.counter]
        label = "T" if actual else "F"
        print(f"    Step {i+1:2d}: actual={label}  pred={'T' if prediction else 'F'}"
              f"  [{hit}]  {old_state} -> {new_state}")

    return results


def solution_2(size=100_000, threshold=128, trials=5):
    """Sorted vs unsorted conditional sum benchmark."""
    random.seed(42)
    data = [random.randint(0, 255) for _ in range(size)]
    sorted_data = sorted(data)

    def conditional_sum(arr):
        total = 0
        for val in arr:
            if val > threshold:
                total += val
        return total

    # Warmup
    conditional_sum(data[:1000])

    # Benchmark unsorted
    unsorted_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        conditional_sum(data)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        unsorted_times.append(elapsed)

    # Benchmark sorted
    sorted_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        conditional_sum(sorted_data)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        sorted_times.append(elapsed)

    unsorted_ms = sorted(unsorted_times)[trials // 2]
    sorted_ms = sorted(sorted_times)[trials // 2]
    speedup = unsorted_ms / sorted_ms if sorted_ms > 0 else float("inf")

    result = {
        "unsorted_ms": round(unsorted_ms, 2),
        "sorted_ms": round(sorted_ms, 2),
        "speedup": round(speedup, 2),
    }

    print("  Sorted vs Unsorted Conditional Sum:")
    print(f"    Array size:     {size:>12,}")
    print(f"    Threshold:      {threshold:>12}")
    print(f"    Trials:         {trials:>12}")
    print(f"    Unsorted time:  {result['unsorted_ms']:>10.2f} ms")
    print(f"    Sorted time:    {result['sorted_ms']:>10.2f} ms")
    print(f"    Speedup:        {result['speedup']:>10.2f}x")
    print()
    print("    NOTE: In CPython, interpreter overhead dominates, so the")
    print("    speedup may be small. In C/C++, sorted arrays can be 2-6x")
    print("    faster due to branch prediction hitting nearly 100%.")
    return result


def solution_3():
    """Branchless abs, min, max, clamp using bit manipulation."""
    BITS = 32
    MASK_32 = 0xFFFFFFFF

    def to_signed_32(x):
        """Interpret a 32-bit unsigned value as signed."""
        x = x & MASK_32
        if x >= (1 << (BITS - 1)):
            return x - (1 << BITS)
        return x

    def to_unsigned_32(x):
        """Convert a signed value to 32-bit unsigned representation."""
        return x & MASK_32

    def branchless_abs(x):
        """
        Absolute value using arithmetic right shift.
        mask = x >> 31  (all 1s if negative, all 0s if positive)
        abs(x) = (x ^ mask) - mask
        """
        xu = to_unsigned_32(x)
        # Arithmetic right shift: replicate sign bit
        mask = to_signed_32(xu) >> 31  # -1 if negative, 0 if positive
        mask_u = to_unsigned_32(mask)
        result = to_unsigned_32(xu ^ mask_u) - mask_u
        return to_signed_32(result & MASK_32)

    def branchless_min(a, b):
        """
        Branchless min using the sign of the difference.
        diff = a - b
        mask = diff >> 31  (all 1s if a < b, i.e., diff is negative)
        min = b + (diff & mask)  == b + (a-b if a<b else 0) == a if a<b else b
        """
        diff = to_signed_32(to_unsigned_32(a) - to_unsigned_32(b))
        mask = diff >> 31
        return b + (diff & mask)

    def branchless_max(a, b):
        """
        Branchless max: a - (diff & mask) where mask captures sign of a-b.
        diff = a - b
        mask = diff >> 31  (all 1s if a < b)
        max = a - (diff & mask) == a - (a-b if a<b else 0) == b if a<b else a
        """
        diff = to_signed_32(to_unsigned_32(a) - to_unsigned_32(b))
        mask = diff >> 31
        return a - (diff & mask)

    def branchless_clamp(x, lo, hi):
        """Clamp x to [lo, hi] using branchless min and max."""
        return branchless_min(branchless_max(x, lo), hi)

    # Test suite
    INT32_MIN = -(1 << 31)
    INT32_MAX = (1 << 31) - 1
    test_values = [0, 1, -1, 42, -42, 127, -128, 1000, -1000,
                   INT32_MIN + 1, INT32_MAX]
    # Note: branchless_abs(INT32_MIN) is undefined (overflow), so we skip it

    all_passed = True
    test_count = 0
    fail_count = 0

    # Test abs
    print("  Testing branchless_abs:")
    for x in test_values:
        expected = abs(x)
        got = branchless_abs(x)
        test_count += 1
        if got != expected:
            print(f"    FAIL: branchless_abs({x}) = {got}, expected {expected}")
            fail_count += 1
            all_passed = False
    if fail_count == 0:
        print(f"    PASS: all {test_count} abs tests passed")

    # Test min
    print("  Testing branchless_min:")
    fail_count = 0
    min_tests = 0
    for a in test_values:
        for b in test_values:
            expected = min(a, b)
            got = branchless_min(a, b)
            min_tests += 1
            if got != expected:
                print(f"    FAIL: branchless_min({a}, {b}) = {got}, expected {expected}")
                fail_count += 1
                all_passed = False
                if fail_count >= 5:
                    break
        if fail_count >= 5:
            break
    if fail_count == 0:
        print(f"    PASS: all {min_tests} min tests passed")
    test_count += min_tests

    # Test max
    print("  Testing branchless_max:")
    fail_count = 0
    max_tests = 0
    for a in test_values:
        for b in test_values:
            expected = max(a, b)
            got = branchless_max(a, b)
            max_tests += 1
            if got != expected:
                print(f"    FAIL: branchless_max({a}, {b}) = {got}, expected {expected}")
                fail_count += 1
                all_passed = False
                if fail_count >= 5:
                    break
        if fail_count >= 5:
            break
    if fail_count == 0:
        print(f"    PASS: all {max_tests} max tests passed")
    test_count += max_tests

    # Test clamp
    print("  Testing branchless_clamp:")
    fail_count = 0
    clamp_tests = 0
    clamp_cases = [
        (5, 0, 10, 5),     # within range
        (-3, 0, 10, 0),    # below lo
        (15, 0, 10, 10),   # above hi
        (0, 0, 10, 0),     # at lo
        (10, 0, 10, 10),   # at hi
        (-100, -50, 50, -50),
        (100, -50, 50, 50),
        (0, -50, 50, 0),
    ]
    for x, lo, hi, expected in clamp_cases:
        got = branchless_clamp(x, lo, hi)
        clamp_tests += 1
        if got != expected:
            print(f"    FAIL: branchless_clamp({x}, {lo}, {hi}) = {got}, "
                  f"expected {expected}")
            fail_count += 1
            all_passed = False
    if fail_count == 0:
        print(f"    PASS: all {clamp_tests} clamp tests passed")
    test_count += clamp_tests

    print(f"\n  Total tests: {test_count}, All passed: {all_passed}")
    return all_passed


def solution_4(size=500_000, trials=5):
    """Benchmark unpredictable branch cost in a tight loop."""
    random.seed(42)

    # Predictable: runs of 1000
    predictable = []
    val = 0
    for i in range(size):
        if i % 1000 == 0:
            val = 1 - val
        predictable.append(val)

    # Unpredictable: fully random
    unpredictable = [random.randint(0, 1) for _ in range(size)]

    def branching_sum(arr):
        acc = 0
        for i in range(len(arr)):
            if arr[i]:
                acc += i
        return acc

    def branchless_sum(arr):
        acc = 0
        for i in range(len(arr)):
            acc += i * arr[i]
        return acc

    # Verify identical results
    test_arr = unpredictable[:100]
    assert branching_sum(test_arr) == branchless_sum(test_arr), \
        "Branching and branchless should produce identical results"

    # Warmup
    branching_sum(predictable[:1000])
    branchless_sum(unpredictable[:1000])

    # Benchmark predictable branching
    pred_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        branching_sum(predictable)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        pred_times.append(elapsed)

    # Benchmark unpredictable branching
    unpred_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        branching_sum(unpredictable)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        unpred_times.append(elapsed)

    # Benchmark branchless on random data
    bl_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        branchless_sum(unpredictable)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        bl_times.append(elapsed)

    pred_ms = sorted(pred_times)[trials // 2]
    unpred_ms = sorted(unpred_times)[trials // 2]
    bl_ms = sorted(bl_times)[trials // 2]
    penalty = unpred_ms / pred_ms if pred_ms > 0 else float("inf")

    result = {
        "predictable_ms": round(pred_ms, 2),
        "unpredictable_ms": round(unpred_ms, 2),
        "branchless_ms": round(bl_ms, 2),
        "branch_penalty": round(penalty, 2),
    }

    print("  Unpredictable Branch Cost:")
    print(f"    Array size:            {size:>12,}")
    print(f"    Predictable (runs):    {result['predictable_ms']:>10.2f} ms")
    print(f"    Unpredictable (random):{result['unpredictable_ms']:>10.2f} ms")
    print(f"    Branchless (random):   {result['branchless_ms']:>10.2f} ms")
    print(f"    Branch penalty ratio:  {result['branch_penalty']:>10.2f}x")
    print()
    print("    NOTE: In CPython, the branch misprediction penalty is masked")
    print("    by interpreter overhead. In compiled C code with -O2, the")
    print("    unpredictable case is typically 3-6x slower than predictable.")
    return result


def solution_5(size=1_000_000, queries=50_000, trials=5):
    """Branchless binary search vs standard binary search."""
    random.seed(42)

    # Build a sorted array of unique integers
    arr = sorted(random.sample(range(size * 3), size))

    # Generate query targets: mix of values in and out of the array
    targets = []
    for _ in range(queries):
        if random.random() < 0.5:
            # Pick an element that exists
            targets.append(arr[random.randint(0, size - 1)])
        else:
            # Pick a random value that may or may not exist
            targets.append(random.randint(0, size * 3))

    def standard_binary_search(arr, target):
        """Classic branching binary search returning insertion point."""
        lo, hi = 0, len(arr)
        while lo < hi:
            mid = (lo + hi) // 2
            if arr[mid] < target:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def branchless_binary_search(arr, target):
        """
        Branchless binary search: replace if/else with conditional arithmetic.
        Instead of branching to update lo or hi, we compute:
            lo += half * (arr[lo + half] < target)
        This uses the boolean result (0 or 1) as a multiplier.
        """
        n = len(arr)
        if n == 0:
            return 0
        lo = 0
        size = n
        while size > 1:
            half = size // 2
            # Branchless: comparison result is 0 or 1
            lo += half * (arr[lo + half] < target)
            size -= half
        # Final check for the remaining element
        if lo < n:
            lo += (arr[lo] < target)
        return lo

    # Verify correctness
    correct = True
    for t in targets[:1000]:
        s = standard_binary_search(arr, t)
        b = branchless_binary_search(arr, t)
        if s != b:
            print(f"  MISMATCH: target={t}, standard={s}, branchless={b}")
            correct = False
            break

    if correct:
        print("  Correctness: PASS (both searches agree on all test queries)")

    # Benchmark standard
    std_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        for t in targets:
            standard_binary_search(arr, t)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        std_times.append(elapsed)

    # Benchmark branchless
    bl_times = []
    for _ in range(trials):
        start = time.perf_counter_ns()
        for t in targets:
            branchless_binary_search(arr, t)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
        bl_times.append(elapsed)

    std_ms = sorted(std_times)[trials // 2]
    bl_ms = sorted(bl_times)[trials // 2]
    speedup = std_ms / bl_ms if bl_ms > 0 else float("inf")

    result = {
        "standard_ms": round(std_ms, 2),
        "branchless_ms": round(bl_ms, 2),
        "correct": correct,
        "speedup": round(speedup, 2),
    }

    print(f"\n  Branchless Binary Search Benchmark:")
    print(f"    Array size:      {size:>12,}")
    print(f"    Queries:         {queries:>12,}")
    print(f"    Standard:        {result['standard_ms']:>10.2f} ms")
    print(f"    Branchless:      {result['branchless_ms']:>10.2f} ms")
    print(f"    Speedup:         {result['speedup']:>10.2f}x")
    print()
    print("    NOTE: In Python, both versions are similar speed due to")
    print("    interpreter overhead dominating. In C/C++ with random access")
    print("    patterns, the branchless version avoids ~log2(N) mispredictions")
    print("    per query, saving 12-20 cycles each on modern x86.")
    print()
    print("    The real HFT insight: branchless binary search has more")
    print("    PREDICTABLE latency (lower jitter), which matters more than")
    print("    average throughput in latency-critical paths.")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 31: BRANCH PREDICTION")
    print("=" * 60)

    print("\n--- Solution 1: 2-Bit Saturating Counter Predictor ---")
    solution_1()

    print("\n--- Solution 2: Sorted vs Unsorted Conditional Sum ---")
    solution_2()

    print("\n--- Solution 3: Branchless Arithmetic ---")
    solution_3()

    print("\n--- Solution 4: Unpredictable Branch Cost ---")
    solution_4()

    print("\n--- Solution 5: Branchless Binary Search ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")

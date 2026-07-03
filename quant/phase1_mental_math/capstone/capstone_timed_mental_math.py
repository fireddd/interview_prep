"""
Capstone: Timed Mental-Math Test (Optiver "80-in-8" style)
==========================================================

Optiver's first-round screen is 80 arithmetic questions in 8 minutes:
multiplication, division, addition/subtraction of decimals and negatives, and
percentages — no calculator. The pass bar is high (commonly cited ~60-70%+ under
brutal time pressure). This capstone generates that test, times you, and grades
you, so you can benchmark and track improvement in PROGRESS.md.

Two modes:
  - demo()          : non-interactive; prints a sample test + answer key + a
                      simulated score (so the file runs anywhere).
  - run_interactive(): a real timed drill reading answers from stdin.

Question types mirror the real screen:
  *  a x b        (2-digit x 2-digit)
  *  a / b        (clean or 1-decimal quotients)
  *  a +/- b      (decimals and negatives)
  *  p% of n      (percentages)
"""

import random
import time


def generate_question(rng):
    """Return (prompt_str, numeric_answer) for one random question."""
    kind = rng.choice(["mul", "div", "addsub", "pct"])
    if kind == "mul":
        a, b = rng.randint(11, 99), rng.randint(11, 99)
        return f"{a} x {b}", a * b
    if kind == "div":
        b = rng.randint(3, 25)
        q = rng.randint(2, 40)
        a = b * q                      # guarantees a clean integer quotient
        return f"{a} / {b}", q
    if kind == "addsub":
        a = round(rng.uniform(-50, 50), 1)
        b = round(rng.uniform(-50, 50), 1)
        if rng.random() < 0.5:
            return f"{a} + {b}", round(a + b, 1)
        return f"{a} - ({b})", round(a - b, 1)
    # pct
    p = rng.choice([5, 10, 12, 15, 20, 25, 40, 75])
    n = rng.choice([20, 40, 60, 80, 120, 200, 240, 300])
    return f"{p}% of {n}", round(p / 100 * n, 2)


def generate_test(n=80, seed=0):
    """Return a list of (prompt, answer) — deterministic for a given seed."""
    rng = random.Random(seed)
    return [generate_question(rng) for _ in range(n)]


def grade(answers, key, tol=1e-6):
    """
    Grade a test. answers: list (None = skipped). key: list of correct answers.
    Returns {correct, total, pct, passed} with an Optiver-style 80% pass bar.
    """
    if len(answers) != len(key):
        raise ValueError("answers and key must match in length")
    correct = sum(1 for a, k in zip(answers, key)
                  if a is not None and abs(a - k) <= tol)
    total = len(key)
    pct = 100.0 * correct / total if total else 0.0
    return {"correct": correct, "total": total, "pct": pct, "passed": pct >= 80.0}


def demo():
    print("Capstone: Timed Mental-Math Test (demo / non-interactive)")
    print("=" * 72)
    test = generate_test(n=10, seed=7)   # small sample for display
    print("Sample test (first 10 of an 80-question set):\n")
    for i, (prompt, _ans) in enumerate(test, 1):
        print(f"  {i:2d}. {prompt} = ______")

    print("\nAnswer key:")
    for i, (prompt, ans) in enumerate(test, 1):
        print(f"  {i:2d}. {prompt} = {ans}")

    # Simulate a candidate who gets 8/10 right (misses #3 and #7).
    key = [a for _p, a in test]
    submitted = list(key)
    submitted[2] = None            # skipped
    submitted[6] = key[6] + 1      # wrong
    result = grade(submitted, key)
    print(f"\nSimulated result: {result['correct']}/{result['total']} "
          f"= {result['pct']:.0f}%  -> {'PASS' if result['passed'] else 'BELOW BAR'}")
    print("\nRun `python capstone_timed_mental_math.py --live` for a real timed drill.")


def run_interactive(n=80, seconds=480, seed=None):
    """Real timed drill. n questions in `seconds` seconds (default 80 in 8 min)."""
    rng = random.Random(seed)
    test = [generate_question(rng) for _ in range(n)]
    key = [a for _p, a in test]
    answers = [None] * n
    print(f"{n} questions in {seconds//60} min {seconds%60} s. Blank to skip. Go!\n")
    start = time.monotonic()
    for i, (prompt, _ans) in enumerate(test):
        if time.monotonic() - start > seconds:
            print("\nTime!")
            break
        try:
            raw = input(f"{i+1:2d}. {prompt} = ").strip()
        except EOFError:
            break
        if raw:
            try:
                answers[i] = float(raw)
            except ValueError:
                answers[i] = None
    elapsed = time.monotonic() - start
    result = grade(answers, key)
    print(f"\nScore: {result['correct']}/{result['total']} = {result['pct']:.0f}% "
          f"in {elapsed:.0f}s  -> {'PASS' if result['passed'] else 'KEEP DRILLING'}")
    return result


if __name__ == "__main__":
    import sys
    if "--live" in sys.argv:
        run_interactive()
    else:
        demo()

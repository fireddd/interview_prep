"""
Day 1: The Mental-Arithmetic Toolkit
=====================================

The first gate at Optiver, IMC, and SIG is a *timed arithmetic test* — Optiver's
famous "80 questions in 8 minutes" gives you ~6 seconds per question of
multiplication, division, decimals, and negative numbers with no calculator.
You do not pass it by being clever on any single question; you pass it by having
a small set of tricks so automatic that you never actually "calculate." This
file is that toolkit. Every trick here is exact — the demos verify each one
against Python's arithmetic so you can trust them.

The mindset shift: stop computing left-to-right like a machine. Instead
*restructure* each problem into something you already know. `98 × 47` is not a
multiplication — it's `47 × 100 − 47 × 2`. `47²` is not a multiplication — it's
`2500 − 3 × 100 + 9`. Speed comes from pattern recognition, not raw calculation.

What you will be able to do after this lesson:
    - Multiply two numbers near a round anchor in one step.
    - Square any two-digit number instantly (especially near 50 and 100).
    - Multiply by 5, 9, 11, 25, 99 without "carrying".
    - Recall the reciprocals 1/2 .. 1/9 and powers of two cold.

Interview checkpoints:
    - "What's 47 × 53?"  (difference of squares: 50² − 3² = 2491)
    - "What's 88²?"       (near 100 or via 88² = 7744)
    - "What's 7 × 6 × 5 × 4 × 3 × 2?"  (factor-friendly regrouping)
    - "13 × 17?"          (a·b = avg² − half-diff²  ->  15² − 2² = 221)
"""


def trick_difference_of_squares(a, b):
    """
    a * b = ((a+b)/2)^2 - ((a-b)/2)^2.
    Best when a and b are symmetric about a round number: 47*53 -> 50^2 - 3^2.
    Requires a and b to have the same parity (so the halves are integers).
    """
    assert (a + b) % 2 == 0, "use only when a,b share parity"
    mid = (a + b) // 2
    half = (a - b) // 2
    return mid * mid - half * half


def trick_square_near_50(n):
    """
    (50 + d)^2 = 2500 + 100*d + d^2.
    So 57^2 = 2500 + 700 + 49 = 3249. Works for d negative too (43^2).
    """
    d = n - 50
    return 2500 + 100 * d + d * d


def trick_square_near_100(n):
    """
    (100 + d)^2 = 10000 + 200*d + d^2.
    97^2 = 10000 - 600 + 9 = 9409.
    """
    d = n - 100
    return 10000 + 200 * d + d * d


def trick_square_ending_in_5(n):
    """
    (10a + 5)^2 = 100 * a * (a+1) + 25.
    85^2 = 100 * 8 * 9 + 25 = 7225.  Instant for any *5.
    """
    assert n % 10 == 5
    a = n // 10
    return 100 * a * (a + 1) + 25


def trick_multiply_by_11(n):
    """
    n * 11 = n * 10 + n.  For 2-digit ab: middle digit is a+b (with carry).
    """
    return n * 10 + n


def trick_multiply_by_5(n):
    """n * 5 = n * 10 / 2.  Halve then shift (or shift then halve)."""
    return n * 10 // 2 if n % 2 == 0 else n * 10 // 2  # exact for int math below


def trick_multiply_by_9(n):
    """n * 9 = n * 10 - n."""
    return n * 10 - n


def trick_multiply_by_25(n):
    """n * 25 = n * 100 / 4.  Great for prices: 36 * 25 = 3600/4 = 900."""
    return n * 100 // 4 if (n * 100) % 4 == 0 else n * 25


def trick_near_anchor(a, b, anchor=100):
    """
    Multiply two numbers near a round anchor with the 'base method':
      a*b = anchor*(a + (b-anchor)) + (a-anchor)*(b-anchor)
    98*97 = 100*(98-3) + (-2)(-3) = 9500 + 6 = 9506.
    """
    da, db = a - anchor, b - anchor
    return anchor * (a + db) + da * db


# --- Demos: every trick is verified against exact arithmetic ------------------

def demo_difference_of_squares():
    print("Demo 1: a*b = avg^2 - halfdiff^2  (symmetric pairs)")
    for a, b in [(47, 53), (13, 17), (44, 56), (96, 104)]:
        got = trick_difference_of_squares(a, b)
        ok = got == a * b
        print(f"  {a} x {b}: avg={ (a+b)//2 }^2 - { abs(a-b)//2 }^2 = {got}"
              f"  [{'OK' if ok else 'WRONG'}]")


def demo_squares():
    print("Demo 2: fast squares")
    for n in [57, 43, 62, 38]:
        print(f"  {n}^2 near-50 = {trick_square_near_50(n)}  "
              f"[{'OK' if trick_square_near_50(n)==n*n else 'WRONG'}]")
    for n in [97, 103, 88, 112]:
        print(f"  {n}^2 near-100 = {trick_square_near_100(n)}  "
              f"[{'OK' if trick_square_near_100(n)==n*n else 'WRONG'}]")
    for n in [25, 35, 85, 115]:
        print(f"  {n}^2 ends-in-5 = {trick_square_ending_in_5(n)}  "
              f"[{'OK' if trick_square_ending_in_5(n)==n*n else 'WRONG'}]")


def demo_multipliers():
    print("Demo 3: multiply by 5, 9, 11, 25")
    checks = [
        ("x11", 63, trick_multiply_by_11(63), 63 * 11),
        ("x9", 47, trick_multiply_by_9(47), 47 * 9),
        ("x25", 36, trick_multiply_by_25(36), 36 * 25),
        ("x5", 246, trick_multiply_by_5(246), 246 * 5),
    ]
    for label, n, got, exact in checks:
        print(f"  {n} {label} = {got}  [{'OK' if got == exact else 'WRONG'}]")


def demo_anchor():
    print("Demo 4: base/anchor method for products near a round number")
    for a, b in [(98, 97), (103, 106), (94, 108)]:
        got = trick_near_anchor(a, b, 100)
        print(f"  {a} x {b} = {got}  [{'OK' if got == a*b else 'WRONG'}]")


def demo_reference_tables():
    print("Demo 5: memorize these cold")
    print("  Reciprocals: 1/2=.5  1/3=.333  1/4=.25  1/5=.2  1/6=.1667")
    print("               1/7=.142857  1/8=.125  1/9=.111  1/11=.0909  1/12=.0833")
    powers = {k: 2 ** k for k in range(1, 17)}
    print("  Powers of 2:", ", ".join(f"2^{k}={v}" for k, v in powers.items() if k <= 12))
    print("  Anchors: log10(2)=.301  log10(3)=.477  ln(2)=.693  e=2.718")
    print("  Squares 1..20 should be instant: 13^2=169 14^2=196 17^2=289 19^2=361")


if __name__ == "__main__":
    print("Day 1: The Mental-Arithmetic Toolkit")
    print("=" * 72)
    demo_difference_of_squares(); print()
    demo_squares(); print()
    demo_multipliers(); print()
    demo_anchor(); print()
    demo_reference_tables()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Restructure, don't compute. 98x47 = 47x100 - 47x2.
  2. Symmetric pairs -> difference of squares: 47x53 = 50^2 - 3^2 = 2491.
  3. Squares: near 50 use 2500+100d+d^2; near 100 use 10000+200d+d^2;
     any *5 ends in 25 with prefix a*(a+1).
  4. x5 = x10/2, x9 = x10-n, x11 = x10+n, x25 = x100/4.
  5. Reciprocals 1/2..1/12, powers of two to 2^12, and squares to 20^2 must be
     recall, not calculation. That is the difference between 40/80 and 75/80.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Difference of two squares" — the a*b = avg^2 - halfdiff^2
#   identity that turns 47x53 into 50^2 - 3^2 —
#   https://en.wikipedia.org/wiki/Difference_of_two_squares
# - Arthur Benjamin, "Mathemagic" (TED talk) — live rapid squaring of 2-4
#   digit numbers; the anchor-and-adjust method performed at speed —
#   https://www.ted.com/talks/arthur_benjamin_does_mathemagic
# - Benjamin & Shermer, "Secrets of Mental Math," ch. 2-3 (squaring and
#   multiplication shortcuts) — the definitive drill book; no stable URL.
# =============================================================================

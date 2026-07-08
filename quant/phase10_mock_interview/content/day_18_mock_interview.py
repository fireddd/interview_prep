"""
Day 18: The Market-Making Interview — Format, Strategy, and Readiness
====================================================================

This phase ties the previous nine together the way a real Optiver/IMC/SIG/Akuna
loop does. Those loops are not one big question; they are a *sequence of timed
rounds*, each testing a different reflex:

  1. **Arithmetic screen** (Phase 1). Online, ~8 minutes, ~80 questions. Pure
     speed. You either trained the recall or you didn't. Pass bar is high.
  2. **Probability / EV / brainteasers** (Phases 3-7). Verbal, on a whiteboard or
     over a call. They want to hear you *structure* the problem: define the
     sample space, use complements, compute EV via linearity, update with Bayes.
     Thinking out loud clearly matters as much as the final number.
  3. **The market-making game** (Phase 8). The signature round. They name a random
     quantity ("the number of gas stations in the US", "the sum of two dice", "my
     age") and ask you to make a two-sided market. Then they *trade against you*
     to see if you get adversely selected, whether you update on their trades, and
     how you manage inventory. This is the round that decides options-MM offers.
  4. **Options intuition** (Phase 9), for options MMs. Payoffs, parity, Greeks,
     "if vol goes up what happens to this call?"

How to win each round:
  - Arithmetic: recall over calculation. Reciprocals, powers of two, squares to
    20, difference-of-squares. Drill the Phase 1 capstone to >= 80%.
  - EV/probability: say the structure first ("let me define the sample space"),
    use linearity of expectation and complements, sanity-check the magnitude.
  - MM game: state a fair value with a reason, quote a spread WIDE enough to
    survive adverse selection but tight enough to seem confident, then TIGHTEN or
    SKEW as they trade (if they keep buying your ask, your fair value is too low —
    raise it). Never quote a market you can't defend.
  - Options: know payoffs and put-call parity cold; reason about Greeks by sign
    and magnitude, not formulas.

Readiness gate (what "ready" means here):
  - Arithmetic capstone >= 80% (80-in-8).
  - Can compute EV / conditional probability puzzles correctly and out loud.
  - Can run a market-making game keeping expected PnL positive against an
    adversarial counterparty.
  - Options MMs only: parity + Greek signs are automatic.

What you will be able to do after this lesson:
    - Sequence your preparation to the real loop structure.
    - Run a self-scored lightning round and read your weak spots.

Interview checkpoints:
    - "Make me a market on <random quantity>. ... I sell you 10 at your bid.
       Now make me a new market."  (update + skew)
    - "You have 30 seconds — what's 23 x 27, then 15% of 240, then P(sum of two
       dice is 7)?"
"""

import random


# A compact mixed "lightning round" bank: (prompt, answer, category).
def build_lightning_round(seed=0):
    rng = random.Random(seed)
    bank = []
    # arithmetic
    for _ in range(4):
        a, b = rng.randint(11, 99), rng.randint(11, 99)
        bank.append((f"{a} x {b}", a * b, "arithmetic"))
    # percentages
    for p, n in [(15, 240), (12, 350), (25, 88), (40, 65)]:
        bank.append((f"{p}% of {n}", round(p * n / 100, 2), "percent"))
    # probability / EV (fixed, well-known answers)
    bank += [
        ("P(sum of two dice = 7)", round(6 / 36, 4), "probability"),
        ("EV of one roll of a fair d6", 3.5, "ev"),
        ("EV: roll d6, may reroll once and keep 2nd", 4.25, "ev"),
        ("P(at least one 6 in two rolls)", round(11 / 36, 4), "probability"),
    ]
    return bank


def grade_lightning(answers, bank, tol=1e-2):
    """answers: list (None = skipped). Returns per-category and overall scores."""
    by_cat = {}
    correct = 0
    for (prompt, ans, cat), got in zip(bank, answers):
        ok = got is not None and abs(got - ans) <= tol
        correct += ok
        c = by_cat.setdefault(cat, [0, 0])
        c[1] += 1
        c[0] += ok
    total = len(bank)
    return {
        "correct": correct,
        "total": total,
        "pct": 100.0 * correct / total if total else 0.0,
        "by_category": {k: (v[0], v[1]) for k, v in by_cat.items()},
    }


def demo():
    print("Day 18: The Market-Making Interview — lightning-round demo")
    print("=" * 72)
    bank = build_lightning_round(seed=3)
    print("Sample mixed lightning round (say each answer out loud, fast):\n")
    for i, (prompt, _a, cat) in enumerate(bank, 1):
        print(f"  {i:2d}. [{cat:11s}] {prompt} = ______")

    print("\nAnswer key:")
    for i, (prompt, a, _c) in enumerate(bank, 1):
        print(f"  {i:2d}. {prompt} = {a}")

    # Simulate a candidate: perfect except missing the two EV questions.
    submitted = [a for _p, a, _c in bank]
    for i, (_p, _a, cat) in enumerate(bank):
        if cat == "ev":
            submitted[i] = None
    result = grade_lightning(submitted, bank)
    print(f"\nSimulated score: {result['correct']}/{result['total']} "
          f"= {result['pct']:.0f}%")
    print("By category:")
    for cat, (c, t) in result["by_category"].items():
        print(f"  {cat:11s}: {c}/{t}")
    print("\n-> Weak spot surfaced: EV. That's where to drill next.")
    print("Run the capstone (`capstone/capstone_full_mock.py`) for the full "
          "timed, scored mock with a readiness gate.")


if __name__ == "__main__":
    demo()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. The loop is a SEQUENCE of timed rounds: arithmetic screen ->
     probability/EV -> market-making game -> (options intuition).
  2. Arithmetic is recall; EV/probability is structure-out-loud; the MM game is
     fair-value + defensible spread + update/skew on their trades.
  3. In the MM game, if they keep hitting one side, your fair value is wrong —
     move it. Width is your protection against adverse selection.
  4. Readiness gate: arithmetic >=80%, EV/probability correct out loud, MM game
     PnL positive vs an adversary, and (options MMs) parity + Greek signs cold.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Crack, "Heard on the Street: Quantitative Questions from Wall Street
#   Job Interviews" — the mock-round question bank, with solutions (book).
# - Zhou, "A Practical Guide to Quantitative Finance Interviews" — full
#   coverage of the probability / EV / market-making rounds (book).
# - Mosteller, "Fifty Challenging Problems in Probability" — fast EV and
#   probability drills to close the weak spot the mock surfaces (book).
# =============================================================================

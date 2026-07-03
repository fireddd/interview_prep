"""
Capstone: Full Scored Mock Interview (quant / market-making)
===========================================================

A single, self-contained mock that mirrors the real loop: an arithmetic sprint,
a probability/EV round, and a market-making game — then a scored readiness
verdict. Self-contained (no cross-phase imports) so it runs anywhere.

Modes:
  - demo()           : non-interactive; plays all three rounds with a simulated
                       candidate and prints the scorecard + readiness gate.
  - run_interactive(): reads your answers from stdin under time pressure.

Readiness gate (all must hold):
  - Arithmetic  >= 80%
  - Probability/EV >= 70%
  - Market-making game: expected PnL > 0 vs the adversarial counterparty
"""

import random
import time


# --- Round 1: arithmetic sprint ----------------------------------------------

def make_arithmetic(rng, n=10):
    qs = []
    for _ in range(n):
        kind = rng.choice(["mul", "pct", "div"])
        if kind == "mul":
            a, b = rng.randint(11, 99), rng.randint(11, 99)
            qs.append((f"{a} x {b}", float(a * b)))
        elif kind == "pct":
            p = rng.choice([5, 10, 15, 20, 25, 40])
            m = rng.choice([40, 60, 120, 200, 240, 300])
            qs.append((f"{p}% of {m}", round(p * m / 100, 2)))
        else:
            b = rng.randint(3, 20); q = rng.randint(2, 30)
            qs.append((f"{b*q} / {b}", float(q)))
    return qs


# --- Round 2: probability / EV -----------------------------------------------

PROB_BANK = [
    ("P(sum of two dice = 7)  [4 dp]", round(6 / 36, 4)),
    ("EV of one roll of a fair d6", 3.5),
    ("EV: roll d6, may reroll once, keep 2nd (optimal)", 4.25),
    ("P(at least one 6 in two rolls)  [4 dp]", round(11 / 36, 4)),
    ("Given >=1 boy of two kids, P(both boys)  [4 dp]", round(1 / 3, 4)),
    ("Expected rolls of a d6 to first see a 6", 6.0),
]


# --- Round 3: market-making game ---------------------------------------------

def play_mm_round(rng, quote_fn, rounds=200, p_informed=0.3, fair=7.0):
    """
    True value each round = sum of two dice (true fair value = 7, range 2..12).
    The player supplies (bid, ask) via quote_fn(). The counterparty flow is a mix:
      - with prob p_informed it is INFORMED (knows the true value) and trades only
        when it profits at your expense: sells to your bid if bid > true (you
        overpay -> lose bid-true), buys your ask if ask < true (you underprice ->
        lose true-ask), otherwise does not trade. This is adverse selection.
      - otherwise it is UNINFORMED (noise): trades a random side regardless of
        value, so you EARN your edge to fair -- (fair-bid) on a sell-to-bid,
        (ask-fair) on a buy-your-ask.
    A quote centered at fair earns half-the-spread per uninformed trade; too tight
    and the informed picks swamp that edge; too wide and you earn less per lot but
    are rarely picked off. Returns total PnL.
    """
    pnl = 0.0
    for _ in range(rounds):
        true_val = rng.randint(1, 6) + rng.randint(1, 6)
        bid, ask = quote_fn()
        if rng.random() < p_informed:            # informed: adverse selection
            if bid > true_val:
                pnl += (true_val - bid)          # you bought too high
            elif ask < true_val:
                pnl += (ask - true_val)          # you sold too low
            # else: no edge for them -> no trade
        else:                                    # uninformed: you earn edge to fair
            if rng.random() < 0.5:
                pnl += (fair - bid)              # they sell to your bid
            else:
                pnl += (ask - fair)              # they buy your ask
    return pnl


def grade(correct, total, bar):
    pct = 100.0 * correct / total if total else 0.0
    return {"correct": correct, "total": total, "pct": pct, "pass": pct >= bar}


def readiness(arith, prob, mm_pnl):
    return arith["pass"] and prob["pass"] and mm_pnl > 0


def demo():
    print("Capstone: Full Scored Mock Interview (demo / simulated candidate)")
    print("=" * 72)
    rng = random.Random(42)

    # Round 1: arithmetic — simulate a candidate who gets 9/10.
    arith_qs = make_arithmetic(rng, 10)
    arith_answers = [a for _q, a in arith_qs]
    arith_answers[3] = None
    arith_correct = sum(1 for (q, a), g in zip(arith_qs, arith_answers)
                        if g is not None and abs(g - a) < 1e-6)
    arith = grade(arith_correct, len(arith_qs), bar=80)
    print(f"Round 1 Arithmetic: {arith['correct']}/{arith['total']} "
          f"= {arith['pct']:.0f}%  [{'PASS' if arith['pass'] else 'FAIL'}]")

    # Round 2: probability/EV — simulate 5/6.
    prob_answers = [a for _q, a in PROB_BANK]
    prob_answers[2] = 3.5   # got the reroll EV wrong
    prob_correct = sum(1 for (q, a), g in zip(PROB_BANK, prob_answers)
                       if g is not None and abs(g - a) < 1e-2)
    prob = grade(prob_correct, len(PROB_BANK), bar=70)
    print(f"Round 2 Probability/EV: {prob['correct']}/{prob['total']} "
          f"= {prob['pct']:.0f}%  [{'PASS' if prob['pass'] else 'FAIL'}]")

    # Round 3: MM game — a good strategy (quote 7 +/- 1.5) vs a bad one (7 +/- 0.5).
    good_pnl = play_mm_round(random.Random(1), lambda: (5.5, 8.5))
    bad_pnl = play_mm_round(random.Random(1), lambda: (6.5, 7.5))
    print(f"Round 3 Market-Making game (200 rounds):")
    print(f"   wide, centered quote [5.5, 8.5] -> PnL {good_pnl:+.1f}")
    print(f"   too-tight quote      [6.5, 7.5] -> PnL {bad_pnl:+.1f}  "
          f"(picked off by adverse selection)")

    ready = readiness(arith, prob, good_pnl)
    print("\n" + "-" * 72)
    print(f"READINESS: {'READY' if ready else 'NOT YET'} "
          f"(arith>=80% & prob>=70% & MM PnL>0)")
    if not ready:
        weak = []
        if not arith["pass"]: weak.append("arithmetic")
        if not prob["pass"]: weak.append("probability/EV")
        if good_pnl <= 0: weak.append("market-making")
        print("Focus next on:", ", ".join(weak) or "consistency under time")
    print("\nRun `python capstone_full_mock.py --live` for the real timed mock.")


def run_interactive(seed=None):
    rng = random.Random(seed)
    print("FULL MOCK — answer fast, blank to skip.\n")

    print("Round 1: Arithmetic (10 questions)")
    arith_qs = make_arithmetic(rng, 10)
    a_ans = []
    t0 = time.monotonic()
    for i, (q, _a) in enumerate(arith_qs, 1):
        raw = input(f"  {i:2d}. {q} = ").strip()
        a_ans.append(float(raw) if raw else None)
    a_correct = sum(1 for (q, a), g in zip(arith_qs, a_ans)
                    if g is not None and abs(g - a) < 1e-6)
    arith = grade(a_correct, len(arith_qs), 80)

    print("\nRound 2: Probability / EV")
    p_ans = []
    for i, (q, _a) in enumerate(PROB_BANK, 1):
        raw = input(f"  {i}. {q} = ").strip()
        p_ans.append(float(raw) if raw else None)
    p_correct = sum(1 for (q, a), g in zip(PROB_BANK, p_ans)
                    if g is not None and abs(g - a) < 1e-2)
    prob = grade(p_correct, len(PROB_BANK), 70)

    print("\nRound 3: Market-Making game — quote a market on the SUM OF TWO DICE "
          "(fair value 7). Enter your bid and ask each round.")

    def human_quote():
        raw = input("   your bid,ask = ").strip()
        b, a = raw.split(",")
        return float(b), float(a)

    try:
        mm_pnl = play_mm_round(rng, human_quote, rounds=10)
    except (ValueError, EOFError):
        mm_pnl = 0.0
    elapsed = time.monotonic() - t0

    print("\n" + "=" * 72)
    print(f"Arithmetic:     {arith['pct']:.0f}%  [{'PASS' if arith['pass'] else 'FAIL'}]")
    print(f"Probability/EV: {prob['pct']:.0f}%  [{'PASS' if prob['pass'] else 'FAIL'}]")
    print(f"MM game PnL:    {mm_pnl:+.1f}")
    print(f"Total time:     {elapsed:.0f}s")
    print(f"READINESS: {'READY' if readiness(arith, prob, mm_pnl) else 'KEEP DRILLING'}")


if __name__ == "__main__":
    import sys
    if "--live" in sys.argv:
        run_interactive()
    else:
        demo()

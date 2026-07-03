"""
Capstone: The Market-Making Game (Scored)
=========================================

This is the interview drill made into a game. Each round a HIDDEN true value is
drawn (the sum of N dice). YOU quote a two-sided market [bid, ask]. A
counterparty then trades against you like a real informed adversary:

  - if your BID > true value, it SELLS to you at your bid  -> you BUY too high
    (you overpaid; you are picked off, PnL = true_value − bid < 0)
  - if your ASK < true value, it BUYS from you at your ask  -> you SELL too cheap
    (you underpriced; you are picked off, PnL = ask − true_value < 0)
  - if your market straddles the true value (bid ≤ true ≤ ask), the counterparty
    has no free money. It trades only occasionally (uninformed liquidity flow),
    and when it does you CAPTURE part of your spread (PnL = half-spread edge).

So a wrong quote gets picked off for a loss; a tight, correct quote earns you a
little edge; a very wide quote is rarely wrong but also rarely earns anything.
That is the whole market-making tradeoff, scored.

Two modes:
  - demo()            : non-interactive; a simple bot quotes fair ± spread for
                        several rounds and prints round-by-round PnL + a summary.
  - run_interactive() : you type your own bid/ask each round (guarded by --live).

Scoring: total PnL across rounds, plus a "score" = PnL scaled so that beating a
naive always-wide quoter reads positive.
"""

import random


N_DICE = 2                 # true value = sum of N_DICE fair dice; fair value = 3.5*N
FAIR_VALUE = 3.5 * N_DICE  # EV of the sum of N fair dice


def draw_true_value(rng):
    """The hidden true value for a round: the sum of N_DICE fair dice."""
    return sum(rng.randint(1, 6) for _ in range(N_DICE))


def settle_round(bid, ask, true_value, rng, uninformed_trade_prob=0.5):
    """
    Resolve one round given the player's quote and the hidden true value.

    Returns (pnl, action) where action is a short string describing what happened.
    Adversary logic:
      * bid > true_value -> it SELLS to your bid; you overpay. pnl = true - bid.
      * ask < true_value -> it BUYS your ask;  you underprice. pnl = ask - true.
      * otherwise (quote straddles true) -> uninformed flow may trade with prob
        `uninformed_trade_prob`, and you capture the half-spread as edge.
    A crossed/invalid quote (bid >= ask) is penalized.
    """
    if bid >= ask:
        return (-abs(FAIR_VALUE), "INVALID quote (bid >= ask) — penalized")
    if bid > true_value:
        return (true_value - bid, f"picked off on BID: bought at {bid} worth {true_value}")
    if ask < true_value:
        return (ask - true_value, f"picked off on ASK: sold at {ask} worth {true_value}")
    # quote straddles the true value: only uninformed flow trades
    if rng.random() < uninformed_trade_prob:
        half_spread = (ask - bid) / 2.0
        # uninformed direction is random; symmetric quote => you earn the half-spread
        return (half_spread, f"captured half-spread edge = {half_spread:.2f}")
    return (0.0, "no trade (tight & correct; counterparty passed)")


def naive_wide_pnl(rounds, seed=99):
    """Benchmark: a quoter that always quotes an ultra-wide FV ± 5 market."""
    rng = random.Random(seed)
    total = 0.0
    for _ in range(rounds):
        tv = draw_true_value(rng)
        pnl, _ = settle_round(FAIR_VALUE - 5, FAIR_VALUE + 5, tv, rng)
        total += pnl
    return total


def score(total_pnl, rounds, seed=99):
    """Score = your PnL minus the naive-wide benchmark's PnL over the same rounds."""
    return total_pnl - naive_wide_pnl(rounds, seed=seed)


def bot_quote(half_width=1.5):
    """Simple programmatic strategy: quote fair value ± half_width."""
    return (FAIR_VALUE - half_width, FAIR_VALUE + half_width)


def demo(rounds=10, seed=7):
    print("Capstone: The Market-Making Game (demo / non-interactive)")
    print("=" * 72)
    print(f"True value each round = sum of {N_DICE} dice. Fair value = {FAIR_VALUE}.")
    print(f"Strategy under test: bot quotes fair ± 1.5  (a {FAIR_VALUE-1.5:.1f}/"
          f"{FAIR_VALUE+1.5:.1f} market).\n")

    rng = random.Random(seed)
    total = 0.0
    print(f"  {'rd':>2}  {'bid':>4} {'ask':>4}  {'true':>4}  {'pnl':>6}   what happened")
    print("  " + "-" * 68)
    for r in range(1, rounds + 1):
        bid, ask = bot_quote(half_width=1.5)
        tv = draw_true_value(rng)
        pnl, action = settle_round(bid, ask, tv, rng)
        total += pnl
        print(f"  {r:>2}  {bid:>4.1f} {ask:>4.1f}  {tv:>4}  {pnl:>6.2f}   {action}")

    print("  " + "-" * 68)
    sc = score(total, rounds, seed=99)
    print(f"  Total PnL over {rounds} rounds: {total:>7.2f}")
    print(f"  Naive-wide benchmark PnL:      {naive_wide_pnl(rounds, seed=99):>7.2f}")
    print(f"  Score (you − benchmark):       {sc:>7.2f}  "
          f"-> {'BEAT the benchmark' if sc > 0 else 'below benchmark'}")

    print("\nInterpretation:")
    print("  A ±1.5 market is often WRONG (dice sum ranges 2..12), so it gets picked")
    print("  off. Try widening toward the tails and skewing with a live inventory —")
    print("  that is exactly the width/edge tradeoff from Day 14. Run --live to play.")
    print("\nRun `python capstone_market_making_game.py --live` to quote it yourself.")


def run_interactive(rounds=10, seed=None):
    """Interactive game: you type bid and ask each round. Guarded by --live."""
    rng = random.Random(seed)
    print("The Market-Making Game — you quote, the market trades against you.")
    print(f"True value = sum of {N_DICE} dice (2..12). Fair value = {FAIR_VALUE}.")
    print("Enter your bid and ask each round. Blank line = quote fair ± 1.\n")
    total = 0.0
    for r in range(1, rounds + 1):
        try:
            raw = input(f"Round {r}: bid ask (e.g. '6 8') > ").strip()
        except EOFError:
            break
        if not raw:
            bid, ask = FAIR_VALUE - 1, FAIR_VALUE + 1
        else:
            try:
                parts = raw.replace(",", " ").split()
                bid, ask = float(parts[0]), float(parts[1])
            except (ValueError, IndexError):
                print("  couldn't parse — using fair ± 1")
                bid, ask = FAIR_VALUE - 1, FAIR_VALUE + 1
        tv = draw_true_value(rng)
        pnl, action = settle_round(bid, ask, tv, rng)
        total += pnl
        print(f"  true={tv}  pnl={pnl:+.2f}  ({action})  running PnL={total:+.2f}\n")
    sc = score(total, rounds, seed=99)
    print(f"Final PnL: {total:+.2f} over {rounds} rounds.  Score vs benchmark: {sc:+.2f}")
    print("BEAT the benchmark!" if sc > 0 else "Below benchmark — tune your widths.")
    return total


if __name__ == "__main__":
    import sys
    if "--live" in sys.argv:
        run_interactive()
    else:
        demo()

"""
Day 15: Edge, Variance & Sizing — Why MMs Want Many Small Bets
==============================================================

Day 14 built the market-making machine. This lesson is about *why it works over
time* and *how big to bet*. The whole business rests on one idea: a small,
repeatable edge, played enough times, becomes near-certain profit by the law of
large numbers — while the variance you warehouse on any single trade is the risk
you are paid to hold.

  - **Edge per trade:** the distance between your fill price and true fair value.
    If FV = 7 and you buy at 6.5, your edge is +0.5 (you bought 0.5 cheap). Edge
    is the *mean* of your PnL per trade. A market maker with positive expected
    edge has a business; one without is just gambling.

  - **Edge vs variance:** each trade's PnL is (edge + noise). The edge is small
    and positive; the noise (variance) is large and zero-mean — it comes from not
    knowing the true value when you quote. On ONE trade the noise swamps the edge
    and you might well lose. This is the beginner's trap: "I had an edge and still
    lost money." Of course you did — one sample tells you nothing.

  - **Law of large numbers → profit:** total PnL over N trades = N·edge + (sum of
    noise). The edge grows linearly in N; the noise grows only like √N (standard
    deviation of a sum of N independent terms). So signal/noise ~ N·edge / (√N·σ)
    = √N · (edge/σ) → ∞. Enough independent trades and the edge dominates. This
    is *the* reason a market maker quotes thousands of times a day.

  - **Expected profit = edge × volume.** Doubling your fills doubles expected
    profit (holding edge fixed). This is why MMs obsess over volume and fill
    rate — and why they will accept a thinner edge to trade far more often.

  - **Position sizing & diversification:** N *independent* markets are far better
    than one market traded N times as hard. Independent risks partially cancel:
    the variance of a sum of N independent bets grows like N, so the standard
    deviation grows like √N while the edge grows like N. Spreading the same
    capital across many uncorrelated markets keeps expected profit up while
    cutting the volatility of the whole book. Correlation is the enemy — it
    reduces the effective number of independent bets.

  - **Many small edges, not one big bet (Kelly, from Phase 7):** Kelly says bet a
    fraction of bankroll proportional to edge and inversely to variance/odds. A
    single huge bet — even a favorable one — risks ruin from variance and is badly
    over-Kelly. Many small, diversified, positive-edge bets let you run near the
    growth-optimal frontier without the drawdowns that blow up a book. "Edge,
    then size" — never size first.

What you will be able to do after this lesson:
    - Separate edge (mean) from variance (risk) in a single trade's PnL.
    - Explain via LLN why many small edges converge to profit and few do not.
    - Compute expected profit as edge × volume.
    - Argue why diversification across independent markets beats concentration.

Interview checkpoints:
    - "You have a 1-cent edge per lot. Is that a good business? What do you need?"
      (volume + independence; LLN turns pennies into millions)
    - "You have an edge but lost money today — what happened?" (variance; N too
      small; one draw is noise)
    - "Would you rather make one $1M bet at 55% or 10,000 $100 bets at 55%?"
      (the many-small-bets book; √N vs N scaling)
"""

import random
from math import sqrt


def expected_profit(edge, volume):
    """Expected total profit from `volume` fills each earning `edge` on average."""
    return edge * volume


def signal_to_noise(edge, sigma, n):
    """Signal/noise of total PnL over n iid trades: √n · (edge/σ)."""
    return sqrt(n) * (edge / sigma)


def simulate_book_pnl(edge, sigma, n, rng):
    """One realization of total PnL: sum of n trades, each edge + N(0, sigma)."""
    return sum(edge + rng.gauss(0.0, sigma) for _ in range(n))


def prob_profit_mc(edge, sigma, n, trials, seed):
    """Monte-Carlo P(total PnL > 0) over `trials` independent books of n trades."""
    rng = random.Random(seed)
    wins = sum(1 for _ in range(trials) if simulate_book_pnl(edge, sigma, n, rng) > 0)
    return wins / trials


def demo_edge_vs_variance():
    print("Demo 1: one trade's PnL = small edge + large zero-mean noise")
    edge, sigma = 0.05, 1.0     # 5-cent edge, dollar-scale noise
    rng = random.Random(0)
    sample = [edge + rng.gauss(0, sigma) for _ in range(10)]
    print(f"  edge/trade = {edge}, noise σ = {sigma}")
    print(f"  10 single trades: {[round(x, 2) for x in sample]}")
    losers = sum(1 for x in sample if x < 0)
    print(f"  {losers}/10 individual trades LOST money — yet the edge is positive.")
    print("  -> one trade tells you nothing; the noise dwarfs a small edge.")


def demo_lln_convergence(seed=1):
    print("Demo 2: LLN — few trades stay noisy, many trades converge to +PnL")
    edge, sigma = 0.05, 1.0
    trials = 4000
    print(f"  edge={edge}, σ={sigma}; P(book profitable) vs number of trades N:")
    prev = None
    for n in (1, 10, 100, 1000, 10000):
        p = prob_profit_mc(edge, sigma, n, trials, seed)
        snr = signal_to_noise(edge, sigma, n)
        print(f"    N={n:>5}: P(PnL>0) ≈ {p:.3f}   signal/noise = √N·edge/σ = {snr:.2f}")
        if prev is not None:
            assert p >= prev - 0.05, "profit probability should trend upward with N"
        prev = p
    assert prob_profit_mc(edge, sigma, 10000, trials, seed) > 0.95, \
        "10k small-edge trades should be profitable with high probability"
    print("  -> signal grows like N, noise like √N. Enough volume => near-certain edge.")


def demo_expected_profit():
    print("Demo 3: expected profit = edge × volume")
    edge = 0.01     # one cent per lot
    for volume in (1_000, 100_000, 10_000_000):
        print(f"  edge=$0.01 × volume={volume:>10,} lots -> "
              f"E[profit]=${expected_profit(edge, volume):,.0f}")
    print("  -> a 1-cent edge is a real business ONLY at scale. Volume is the lever.")


def demo_diversification(seed=4):
    print("Demo 4: diversification — many independent markets beat one, N times")
    rng = random.Random(seed)
    edge, sigma = 0.05, 1.0
    total_trades = 1000
    trials = 4000

    # A: all capital in ONE market, traded 1000 times (perfectly correlated size)
    # modeled as one bet with 1000× edge and 1000× variance-scaling on a single draw
    def one_concentrated():
        # a single macro-outcome: mean = N*edge, sd = sqrt(N)*sigma but fully
        # realized as ONE draw (no internal averaging beyond the shared shock)
        return total_trades * edge + sqrt(total_trades) * sigma * rng.gauss(0, 1)

    # B: 1000 independent markets, one trade each -> internal averaging
    def many_independent():
        return sum(edge + rng.gauss(0, sigma) for _ in range(total_trades))

    wins_a = sum(1 for _ in range(trials) if one_concentrated() > 0)
    wins_b = sum(1 for _ in range(trials) if many_independent() > 0)
    pa, pb = wins_a / trials, wins_b / trials
    print(f"  same total edge budget ({total_trades}×{edge} = {total_trades*edge:.0f}):")
    print(f"    one big correlated bet : P(profit) ≈ {pa:.3f}")
    print(f"    {total_trades} independent bets: P(profit) ≈ {pb:.3f}")
    assert pb > pa, "diversified independent book should be safer than the concentrated bet"
    print("  -> both have the SAME expected profit, but independence cuts the")
    print("     book's volatility (σ~√N vs edge~N). Diversify. Correlation is the enemy.")


def demo_kelly_link():
    print("Demo 5: Kelly link — size to edge/variance, prefer many small bets")
    # Kelly fraction for a simple even-money-ish edge: f* ≈ edge / variance (scaled).
    edge, variance = 0.05, 1.0
    kelly_fraction = edge / variance
    print(f"  edge={edge}, variance={variance} -> Kelly-ish fraction ≈ {kelly_fraction:.3f}")
    print("  A single huge bet (over-Kelly) risks ruin from variance even when +EV.")
    print("  Many small, diversified, positive-edge bets run near growth-optimal")
    print("  WITHOUT the drawdowns. Rule: find the edge first, THEN size it.")


if __name__ == "__main__":
    print("Day 15: Edge, Variance & Sizing — Why MMs Want Many Small Bets")
    print("=" * 72)
    demo_edge_vs_variance(); print()
    demo_lln_convergence(); print()
    demo_expected_profit(); print()
    demo_diversification(); print()
    demo_kelly_link()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Per-trade PnL = edge (small mean) + noise (large, zero-mean variance).
  2. One trade is noise; you can have an edge and still lose. Don't read one draw.
  3. LLN: over N iid trades signal grows like N, noise like √N, so √N·(edge/σ)→∞.
     Enough volume turns a tiny edge into near-certain profit.
  4. Expected profit = edge × volume. Volume is the lever; a 1-cent edge scales.
  5. Diversify across INDEPENDENT markets: same expected profit, far less book
     volatility (σ~√N vs edge~N). Correlation is the enemy.
  6. Kelly (Phase 7): size to edge/variance. Many small diversified bets beat one
     big bet — growth-optimal without ruin. Edge first, then size.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Thorp, "The Kelly Criterion in Blackjack, Sports Betting, and the Stock
#   Market" — edge/variance sizing and the growth-vs-volatility trade-off.
#   https://www.gwern.net/docs/statistics/decision/2006-thorp.pdf
# - MacLean, Thorp & Ziemba, "The Kelly Capital Growth Investment
#   Criterion: Theory and Practice" — the definitive edited volume (book).
# - Poundstone, "Fortune's Formula" — narrative history of edge, variance,
#   and bet sizing from Kelly and Shannon to Wall Street (book).
# =============================================================================

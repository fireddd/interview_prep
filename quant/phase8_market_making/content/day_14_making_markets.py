"""
Day 14: Making Markets — Fair Value, Spread, Adverse Selection, Inventory
=========================================================================

This is the game every options-MM interview reduces to. Someone asks you to
"make a market" on a random quantity — the sum of two dice, the number of
countries in Africa, their age. You must quote a **two-sided market**: a BID
(the price at which you will BUY) and an ASK (the price at which you will SELL),
with bid < ask. Then they get to trade against you. Your job is to survive and
profit. Here is the whole machine.

  - **Fair value (FV):** your best estimate of the expected payoff, EV = Σ v·p.
    For the sum of two fair dice, FV = 7. Fair value is the *center* of your
    market; everything else is built around it. Get FV wrong and no amount of
    clever quoting saves you.

  - **The spread:** you quote bid = FV − w and ask = FV + w for some half-width
    w > 0. The full spread is (ask − bid) = 2w. Why quote two-sided at all?
    Because you do not know which way the counterparty wants to trade, and you
    want to earn the spread *regardless* of direction. You buy at the bid (below
    FV) and sell at the ask (above FV) — either way you transact at a price
    favorable to you by w.

  - **How you profit — spread capture:** against *uninformed* flow (someone who
    trades for reasons unrelated to value — liquidity, noise, a coin flip), buys
    and sells arrive symmetrically. On average you buy at FV − w and sell at
    FV + w, capturing w per fill (the half-spread). This is the market maker's
    bread and butter: a small edge, collected over and over.

  - **Adverse selection:** the danger. An *informed* trader knows something you
    do not. They only lift your ask when the true value is *above* your ask, and
    only hit your bid when the true value is *below* your bid. They pick you off:
    you buy right before it drops, sell right before it rises. Against informed
    flow the spread is not enough — you lose. Every quote is a bet that the flow
    is more uninformed than informed. You *widen* to protect against toxic flow.

  - **Inventory risk & skewing:** every fill leaves you holding a position you
    must eventually offload. If you are already long 500 lots, you do NOT want to
    buy more — so you SKEW your quotes down: lower both bid and ask. That makes
    your bid less attractive (fewer buys) and your ask more attractive (more
    sells), pushing your inventory back toward flat. Skewing is how you manage
    risk without stepping out of the market entirely.

  - **The width/edge tradeoff:** wide quotes = more edge per fill and more
    protection from adverse selection, but fewer fills (you are uncompetitive).
    Tight quotes = more volume but thinner edge and more exposure to being picked
    off. The art of market making is choosing w to maximize edge × volume net of
    adverse selection.

Running example throughout: making a market on the SUM OF TWO DICE (FV = 7).

What you will be able to do after this lesson:
    - Compute a fair value as an expectation and center a market on it.
    - Explain why two-sided quoting captures the spread on uninformed flow.
    - Quantify adverse selection and why it forces you to widen.
    - Skew quotes to manage inventory when long or short.

Interview checkpoints:
    - "Make me a market on the sum of two dice." (7, quote e.g. 6/8)
    - "I'll trade against you — now what?" (assume some flow is informed; widen)
    - "You're long 500 lots. Adjust your quotes." (skew down)
    - "Tight vs wide — what's the tradeoff?" (volume vs edge & adverse selection)
"""

import random
from itertools import product


def fair_value(outcomes):
    """Expected value of a discrete payoff. outcomes: list of (value, prob)."""
    return sum(v * p for v, p in outcomes)


def dice_sum_distribution(sides=6, n=2):
    """Return the distribution of the sum of n fair dice as [(sum, prob), ...]."""
    space = list(product(range(1, sides + 1), repeat=n))
    counts = {}
    for o in space:
        counts[sum(o)] = counts.get(sum(o), 0) + 1
    total = len(space)
    return [(s, counts[s] / total) for s in sorted(counts)]


def quote(fv, half_width, skew=0.0):
    """
    Build a two-sided market centered on fv, half-spread half_width, shifted by
    `skew` (negative skew = shade DOWN to shed a long position). Returns (bid, ask).
    """
    center = fv + skew
    return (center - half_width, center + half_width)


def spread_capture_per_fill(bid, ask):
    """Half-spread earned per uninformed fill when centered on fair: (ask-bid)/2."""
    return (ask - bid) / 2.0


def adverse_selection_ev(edge, p_informed, informed_loss):
    """
    EV per trade when a fraction p_informed of counterparties are informed:
    earn `edge` on uninformed flow, lose `informed_loss` when picked off.
    """
    return (1 - p_informed) * edge - p_informed * informed_loss


def demo_fair_value():
    print("Demo 1: fair value of the sum of two dice = EV = Σ v·p")
    dist = dice_sum_distribution()
    fv = fair_value(dist)
    print(f"  distribution: {[(s, round(p, 4)) for s, p in dist]}")
    print(f"  fair value   = {fv}   (symmetric around 7, so FV = 7)")
    assert abs(fv - 7.0) < 1e-12, "dice FV must be 7"
    bid, ask = quote(fv, half_width=1.0)
    print(f"  a 6/8 market: bid={bid}, ask={ask}  (quote FV ± 1)")


def demo_spread_capture_uninformed(seed=1):
    """Simulate UNINFORMED flow: counterparty buys/sells at random, 50/50."""
    print("Demo 2: uninformed flow — you capture the half-spread every fill")
    rng = random.Random(seed)
    dist = dice_sum_distribution()
    fv = fair_value(dist)
    half_width = 1.0
    bid, ask = quote(fv, half_width)

    pnl = 0.0
    n = 200_000
    for _ in range(n):
        # realize the true value (sum of two dice) — mark-to-truth for PnL
        tv = rng.randint(1, 6) + rng.randint(1, 6)
        # uninformed: trades a random direction, ignoring true value
        if rng.random() < 0.5:
            # they SELL to us at our bid -> we BUY at bid, worth tv
            pnl += tv - bid
        else:
            # they BUY from us at our ask -> we SELL at ask, we owe tv
            pnl += ask - tv
    avg = pnl / n
    theory = spread_capture_per_fill(bid, ask)
    print(f"  quoting {bid}/{ask} on FV={fv}, half-spread w={half_width}")
    print(f"  simulated avg PnL/fill = {avg:.4f}   theory (ask-bid)/2 = {theory:.4f}")
    assert abs(avg - theory) < 0.02, "uninformed PnL should ≈ half-spread"
    print("  -> uninformed flow pays you the half-spread on average. This is edge.")


def demo_adverse_selection(seed=2):
    """Simulate INFORMED flow: counterparty only trades when your quote is wrong."""
    print("Demo 3: informed flow — adverse selection eats the spread")
    rng = random.Random(seed)
    dist = dice_sum_distribution()
    fv = fair_value(dist)
    half_width = 1.0
    bid, ask = quote(fv, half_width)

    pnl = 0.0
    fills = 0
    n = 200_000
    for _ in range(n):
        tv = rng.randint(1, 6) + rng.randint(1, 6)
        # informed: knows tv. Only trades when it profits at your expense.
        if tv < bid:
            # true value below your bid: they SELL to you at bid -> you overpay
            pnl += tv - bid
            fills += 1
        elif tv > ask:
            # true value above your ask: they BUY at ask -> you underpriced
            pnl += ask - tv
            fills += 1
        # if bid <= tv <= ask, informed trader declines (no edge for them)
    avg_per_fill = pnl / fills if fills else 0.0
    print(f"  quoting {bid}/{ask}; informed trades only when picked-off is +EV for THEM")
    print(f"  fills={fills}/{n}, total PnL={pnl:.0f}, avg PnL/fill={avg_per_fill:.4f}")
    assert avg_per_fill < 0, "against purely informed flow you must lose per fill"
    print("  -> every informed fill is a loss. Defense: WIDEN the spread.")


def demo_widening_helps(seed=3):
    """Show that a wider spread reduces adverse-selection losses on informed flow."""
    print("Demo 4: widening the spread shrinks adverse-selection losses")
    rng = random.Random(seed)
    fv = 7.0
    n = 200_000
    for half_width in (1.0, 2.0, 3.0):
        bid, ask = quote(fv, half_width)
        pnl, fills = 0.0, 0
        r = random.Random(seed)  # same draws across widths for a fair comparison
        for _ in range(n):
            tv = r.randint(1, 6) + r.randint(1, 6)
            if tv < bid:
                pnl += tv - bid; fills += 1
            elif tv > ask:
                pnl += ask - tv; fills += 1
        rate = fills / n
        print(f"  w={half_width}: quote {bid}/{ask}  fill-rate={rate:.3f}  "
              f"total informed PnL={pnl:.0f}")
    print("  -> wider = fewer toxic fills AND smaller loss each. But you also lose")
    print("     uninformed volume. The real optimum balances the two flows.")


def demo_inventory_skew():
    print("Demo 5: inventory risk — skew your quotes when you hold a position")
    fv = 7.0
    flat = quote(fv, half_width=1.0, skew=0.0)
    print(f"  flat inventory: quote {flat[0]}/{flat[1]}  (symmetric around FV=7)")
    long = quote(fv, half_width=1.0, skew=-0.5)
    print(f"  LONG 500 lots : skew DOWN, quote {long[0]}/{long[1]}")
    print("    -> lower bid (buy less) + lower ask (sell more) -> shed the long")
    short = quote(fv, half_width=1.0, skew=+0.5)
    print(f"  SHORT 500 lots: skew UP,   quote {short[0]}/{short[1]}")
    print("    -> higher bid (buy more) + higher ask (sell less) -> cover the short")
    assert long[1] < flat[1] < short[1], "skew must shift the whole market"


if __name__ == "__main__":
    print("Day 14: Making Markets — Fair Value, Spread, Adverse Selection, Inventory")
    print("=" * 72)
    demo_fair_value(); print()
    demo_spread_capture_uninformed(); print()
    demo_adverse_selection(); print()
    demo_widening_helps(); print()
    demo_inventory_skew()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Fair value = EV = Σ v·p. It is the CENTER of your two-sided market.
  2. Quote bid=FV−w, ask=FV+w. Two-sided so you earn the spread either way.
  3. Uninformed flow pays you the half-spread w per fill — this is your edge.
  4. Informed flow ADVERSELY SELECTS you: it only trades when your quote is
     wrong, so every such fill is a loss. Defense = widen the spread.
  5. Inventory is risk. Long -> skew DOWN; short -> skew UP, to revert to flat.
  6. Width/edge tradeoff: wide = more edge & protection, fewer fills; tight =
     more volume, thinner edge, more adverse selection. Pick w to balance them.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Harris, "Trading and Exchanges: Market Microstructure for
#   Practitioners" — dealers, spreads, and adverse selection in plain
#   language (book).
# - O'Hara, "Market Microstructure Theory" — Ch. 3 formalises the bid-ask
#   spread as an adverse-selection premium (book).
# - Glosten & Milgrom (1985), "Bid, Ask and Transaction Prices in a
#   Specialist Market with Heterogeneously Informed Traders," Journal of
#   Financial Economics 14 — why a spread exists even with zero costs
#   (paper).
# =============================================================================

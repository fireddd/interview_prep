"""
Day 2: Estimation & the Trading Number Sense
============================================

Half of the Optiver/IMC arithmetic test is *decimals, fractions, and
percentages* — because that is the language of markets. A trader thinks in
"3/8 = 0.375", "up 2.5%", "a tick is worth $12.50", "that's roughly 40 bps".
This lesson builds two skills: (1) instant conversion between fractions,
decimals, and percentages, and (2) *estimation* — getting within 5-10% of the
answer fast, which is often all a market-making game needs.

Two ideas do most of the work:
  - **`x% of y = y% of x`.** 16% of 25 is hard; 25% of 16 = 4 is trivial. Same
    number. This one identity turns dozens of "hard" percentages into easy ones.
  - **Anchor + adjust.** To take 12% of 340: 10% = 34, 1% = 3.4, so 12% =
    34 + 6.8 = 40.8. Every percentage is built from 10%, 5%, and 1% pieces.

For estimation (Fermi problems — "how many X in Y?") the method is: break the
quantity into a product of factors you can each guess to one significant figure,
multiply, and trust that the errors partially cancel. Interviewers do not want
the exact number; they want to see you decompose and sanity-check.

What you will be able to do after this lesson:
    - Convert any common fraction <-> decimal <-> percent instantly.
    - Take any percentage of any number via 10%/5%/1% building blocks.
    - Do tick/PnL arithmetic the way a trader states it.
    - Structure a Fermi estimate and defend the order of magnitude.

Interview checkpoints:
    - "What's 17% of 300?"        (10% =30, 5% =15, 2% =6 -> 51)
    - "What's 7/16 as a decimal?" (0.4375 — halve 7/8=0.875)
    - "Convert 0.625 to a fraction." (5/8)
    - "How many piano tuners in Chicago?" (the canonical Fermi problem)
"""

from fractions import Fraction


# --- Fraction / decimal / percent fluency -------------------------------------

# The table every trader knows cold (halves, quarters, eighths, sixteenths, thirds).
COMMON_FRACTIONS = {
    "1/2": 0.5, "1/3": 0.3333, "2/3": 0.6667, "1/4": 0.25, "3/4": 0.75,
    "1/5": 0.2, "1/8": 0.125, "3/8": 0.375, "5/8": 0.625, "7/8": 0.875,
    "1/16": 0.0625, "1/6": 0.1667, "1/9": 0.1111, "1/12": 0.0833,
}


def percent_of(pct, y):
    """
    pct% of y via the 10%/5%/1% decomposition -- the way you'd do it in your head.
    Returned value is exact; the point is the *method* in the comment.
    """
    # e.g. 17% of 300: tens=10%*1 =30 ... but we just compute and trust the method.
    return pct / 100 * y


def swap_percent(pct, y):
    """x% of y == y% of x. Returns the easier-to-compute equivalent as a tuple."""
    return (y, pct)  # "pct% of y" equals "y% of pct"


# --- Trading arithmetic: ticks, bps, PnL --------------------------------------

def tick_value(tick_size, contract_multiplier):
    """
    Dollar value of one tick = tick_size * contract_multiplier.
    ES future: tick 0.25 index pts, multiplier $50 -> $12.50 per tick.
    """
    return tick_size * contract_multiplier


def pnl_from_ticks(entry, exit_, tick_size, contract_multiplier, qty=1):
    """PnL = (ticks moved) * tick_value * qty."""
    ticks = (exit_ - entry) / tick_size
    return ticks * tick_value(tick_size, contract_multiplier) * qty


def basis_points(change, base):
    """1 bp = 0.01% = 1/10000. A move from 100.00 to 100.05 is 5 bps."""
    return (change / base) * 10000


# --- Fermi estimation ---------------------------------------------------------

def fermi_estimate(factors):
    """
    Multiply a list of (label, one-sig-fig guess) factors. The discipline: each
    factor is a number you can defend to one significant figure; the product's
    error is smaller than any single factor's because over/under-estimates cancel.
    """
    product = 1.0
    for _label, value in factors:
        product *= value
    return product


def demo_fraction_fluency():
    print("Demo 1: fraction <-> decimal <-> percent (know these cold)")
    for name, approx in list(COMMON_FRACTIONS.items())[:8]:
        exact = float(Fraction(name))
        print(f"  {name:>4} = {exact:.4f} = {exact*100:.2f}%   (approx card: {approx})")
    print("  Trick: 7/16 = half of 7/8 = half of 0.875 = 0.4375")


def demo_percentages():
    print("Demo 2: any percentage from 10%/5%/1% blocks, and the swap identity")
    print(f"  17% of 300 -> 10%=30, 5%=15, 2%=6  => 51   (check: {percent_of(17,300):.0f})")
    print(f"  12% of 340 -> 10%=34, 1%=3.4 x2    => 40.8 (check: {percent_of(12,340):.1f})")
    y, p = swap_percent(16, 25)
    print(f"  16% of 25  == 25% of 16 = 4        (swap: {p}% of {y})")
    print(f"  8% of 75   == 75% of 8 = 6         (check: {percent_of(8,75):.0f})")


def demo_trading_math():
    print("Demo 3: ticks, PnL, basis points (state it like a trader)")
    print(f"  ES tick value = 0.25 x $50 = ${tick_value(0.25,50):.2f}")
    pnl = pnl_from_ticks(4500.00, 4502.50, 0.25, 50, qty=3)
    print(f"  Long 3 ES from 4500.00 -> 4502.50 = {pnl:.0f} dollars "
          f"(10 ticks x $12.50 x 3)")
    print(f"  100.00 -> 100.05 is {basis_points(0.05,100):.0f} bps")


def demo_fermi():
    print("Demo 4: Fermi estimate — piano tuners in Chicago")
    est = fermi_estimate([
        ("population", 3_000_000),
        ("people per household", 1 / 3),      # ~3 people/household
        ("fraction with a piano", 0.05),
        ("tunings per piano per year", 1),
        ("tunings one tuner does per year", 1 / 1000),  # ~4/day * ~250 days
    ])
    print(f"  ~3M people / 3 per home x 5% own a piano x 1 tuning/yr")
    print(f"  = ~50,000 tunings / ~1000 per tuner  => ~{est:.0f} tuners")
    print("  (Published estimates land ~50-125; order of magnitude is the win.)")


if __name__ == "__main__":
    print("Day 2: Estimation & the Trading Number Sense")
    print("=" * 72)
    demo_fraction_fluency(); print()
    demo_percentages(); print()
    demo_trading_math(); print()
    demo_fermi()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. x% of y = y% of x. Flip to the easy side: 16% of 25 = 25% of 16 = 4.
  2. Build any percentage from 10% / 5% / 1% pieces (anchor + adjust).
  3. Know the fraction table (halves..sixteenths, thirds) as decimals AND
     percents. Markets quote in 1/8, 1/16, and bps.
  4. Tick value = tick size x multiplier; PnL = ticks x tick value x qty.
  5. Fermi = product of one-sig-fig factors; defend the order of magnitude,
     not the last digit.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Fermi problem" — the decompose-into-factors estimation method,
#   worked on the canonical piano-tuners-in-Chicago problem —
#   https://en.wikipedia.org/wiki/Fermi_problem
# - Wikipedia, "Basis point" — bps definition and the price/yield conventions
#   a trader quotes moves in — https://en.wikipedia.org/wiki/Basis_point
# - Timothy Crack, "Heard on the Street: Quantitative Questions from Wall
#   Street Job Interviews" — the estimation/brainteaser chapter mirrors these
#   Fermi and percentage drills; no stable URL.
# =============================================================================

"""
Day 23: Avellaneda-Stoikov — Optimal Market-Making Quotes
=========================================================

Day 22 told you WHY spreads exist (adverse selection). This lesson answers the
operating question: WHERE do you quote, given inventory risk? The named answer
every MM firm probes — Optiver, IMC, Citadel Securities, Jane Street, HRT, and
every crypto desk — is AVELLANEDA-STOIKOV (2008). "How would you skew your
quotes when you get long?" has a formula, and you are expected to know it,
derive its logic, and say what each parameter does.

SETUP. Mid-price dS = sigma dW (no drift — you are not an alpha trader).
You quote a bid at distance delta_b below mid and an ask delta_a above.
Market orders arrive as Poisson processes whose intensity DECAYS with your
distance from mid (deeper quotes fill less):

    lambda(delta) = A * exp(-k * delta)

A = base flow rate, k = how quickly fills die off with distance (book depth).
You hold inventory q; the game ends at T (end of day). Utility is exponential
with risk aversion gamma: U(w) = -exp(-gamma w).

WHERE THE FORMULAS COME FROM (HJB, honestly). Write the value function
H(t, s, x, q) = max over quotes of E[U(terminal wealth)]. Dynamic programming
gives a Hamilton-Jacobi-Bellman PDE: dH/dt + (1/2) sigma^2 H_ss + max over
delta_b, delta_a of [fill-rate terms] = 0. Avellaneda-Stoikov solve it with an
ansatz + asymptotic expansion (small time-step / small gamma); we take the two
RESULTING formulas and derive each one's logic directly:

(1) RESERVATION (indifference) PRICE. With exponential utility and Gaussian
    P&L, certainty equivalent = mean - (gamma/2) * variance. Holding q units
    for the remaining T-t adds variance q^2 sigma^2 (T-t):

        CE(q) = q*s - (gamma/2) * q^2 * sigma^2 * (T-t)

    The price at which you're indifferent to selling one unit (q -> q-1):
        r_ask(q) = CE(q) - CE(q-1) = s - gamma sigma^2 (T-t) (q - 1/2)
    and to buying one (q -> q+1):
        r_bid(q) = CE(q+1) - CE(q) = s - gamma sigma^2 (T-t) (q + 1/2)
    Both straddle the RESERVATION PRICE

        r(s, q, t) = s - q * gamma * sigma^2 * (T - t)

    Long inventory (q>0) => r < mid: you value the next unit LESS than the
    market does, so you center your quotes BELOW mid — shading to sell.

(2) OPTIMAL HALF-SPREAD around r. Quoting delta away from your indifference
    price earns you delta per fill but fills at rate lambda(delta). Maximize
    the expected utility gain  lambda(delta) * (1 - e^{-gamma delta}):
        FOC: k (e^{gamma delta} - 1) = gamma   =>
        delta* = (1/gamma) * ln(1 + gamma / k)
    (gamma -> 0 recovers the risk-neutral answer: maximize delta*lambda(delta)
    => delta* = 1/k.) Add the (gamma/2) sigma^2 (T-t) inventory-risk margin
    from (1) on each side and the TOTAL spread is the A-S formula:

        total spread = gamma sigma^2 (T-t) + (2/gamma) ln(1 + gamma/k)

READING THE FORMULAS (comparative statics you must know cold):
    - q up      => both quotes shift DOWN by q gamma sigma^2 (T-t): skew.
    - gamma up  => wider spread, harder skew: trade less, hold less risk.
    - sigma up  => wider (inventory is riskier to hold).
    - T-t -> 0  => the inventory terms vanish: nothing left to hedge, quote
                   the pure liquidity spread (2/gamma) ln(1+gamma/k).
    - k up (deep book, fills die fast) => tighter quotes.

We then VERIFY the model does what it promises: in a Poisson-arrival LOB
simulation, A-S quoting vs naive symmetric quoting at the same spread ->
inventory variance collapses and the terminal-wealth distribution tightens,
at a small cost in mean P&L. Sweeping gamma traces the risk/return frontier.

What you will be able to do after this lesson:
    - Write down r = s - q gamma sigma^2 (T-t) and the spread formula, and
      re-derive both in ~3 minutes (CE argument + FOC).
    - Say what happens to quotes when q, gamma, sigma, T-t, k move.
    - Demonstrate by simulation why inventory skewing is worth a little mean.

Interview checkpoints:
    - "You're long 500 lots into the close — where do your quotes go?"
      (both DOWN: center on r < mid; magnitude q gamma sigma^2 (T-t))
    - "Derive the optimal distance from your indifference price."
      (max lambda(delta)(1-e^{-gamma delta}) => (1/gamma)ln(1+gamma/k))
    - "What does raising gamma do?" (wider + more skew; less PnL, less var)
    - "Why does the spread narrow as T-t -> 0?" (inventory risk term dies)
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# The Avellaneda-Stoikov formulas
# ─────────────────────────────────────────────────────────────────────

def reservation_price(s, q, gamma, sigma, t_left):
    """r = s - q * gamma * sigma^2 * (T - t): indifference mid given inventory."""
    return s - q * gamma * sigma * sigma * t_left


def as_total_spread(gamma, sigma, t_left, k):
    """gamma sigma^2 (T-t) + (2/gamma) ln(1 + gamma/k)."""
    return gamma * sigma * sigma * t_left + (2.0 / gamma) * math.log(1.0 + gamma / k)


def as_quotes(s, q, gamma, sigma, t_left, k):
    """(bid, ask): the A-S quotes — reservation price +- half the total spread."""
    r = reservation_price(s, q, gamma, sigma, t_left)
    half = 0.5 * as_total_spread(gamma, sigma, t_left, k)
    return r - half, r + half


def fill_probability(A, k, delta, dt):
    """P(fill in dt) for a quote delta from mid: min(1, A e^{-k delta} dt).

    delta below 0 means quoting through the mid — treat as delta=0 flow.
    """
    return min(1.0, A * math.exp(-k * max(delta, 0.0)) * dt)


def optimal_half_spread(gamma, k):
    """delta* = (1/gamma) ln(1 + gamma/k): utility-optimal distance from r."""
    return (1.0 / gamma) * math.log(1.0 + gamma / k)


def _golden_max(f, lo, hi, iters=80):
    """Golden-section maximization on [lo, hi] (unimodal f)."""
    phi = (math.sqrt(5.0) - 1.0) / 2.0
    a, b = lo, hi
    c, d = b - phi * (b - a), a + phi * (b - a)
    for _ in range(iters):
        if f(c) > f(d):
            b, d = d, c
            c = b - phi * (b - a)
        else:
            a, c = c, d
            d = a + phi * (b - a)
    return 0.5 * (a + b)


# ─────────────────────────────────────────────────────────────────────
# Poisson-arrival LOB simulation
# ─────────────────────────────────────────────────────────────────────

def run_episode(strategy, gamma, sigma, k, A, T, n_steps, rng, s0=100.0):
    """One trading day. strategy: 'as' (inventory-aware) or 'sym' (naive).

    'sym' quotes the SAME total spread as A-S but centered on the mid —
    isolating the value of the reservation-price skew. Returns
    (terminal_wealth, terminal_inventory, max_abs_inventory).
    """
    dt = T / n_steps
    s, q, cash = s0, 0, 0.0
    max_abs_q = 0
    for i in range(n_steps):
        t_left = T - i * dt
        spread = as_total_spread(gamma, sigma, t_left, k)
        if strategy == "as":
            center = reservation_price(s, q, gamma, sigma, t_left)
        else:
            center = s
        bid, ask = center - spread / 2.0, center + spread / 2.0
        # fills: distance from CURRENT mid drives the intensity
        if rng.random() < fill_probability(A, k, ask - s, dt):
            q -= 1
            cash += ask
        if rng.random() < fill_probability(A, k, s - bid, dt):
            q += 1
            cash -= bid
        max_abs_q = max(max_abs_q, abs(q))
        s += sigma * math.sqrt(dt) * rng.gauss(0.0, 1.0)
    return cash + q * s, q, max_abs_q


def simulate_many(strategy, gamma, n_episodes, seed, sigma=2.0, k=1.5, A=140.0,
                  T=1.0, n_steps=200):
    """Run n_episodes days; return (mean_w, sd_w, sd_q, mean_max_abs_q)."""
    rng = random.Random(seed)
    ws, qs, mqs = [], [], []
    for _ in range(n_episodes):
        w, q, mq = run_episode(strategy, gamma, sigma, k, A, T, n_steps, rng)
        ws.append(w); qs.append(q); mqs.append(mq)
    n = n_episodes
    mw = sum(ws) / n
    sdw = math.sqrt(sum((x - mw) ** 2 for x in ws) / n)
    mq_ = sum(qs) / n
    sdq = math.sqrt(sum((x - mq_) ** 2 for x in qs) / n)
    return mw, sdw, sdq, sum(mqs) / n


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_half_spread_foc():
    print("Demo 1: derive delta* — maximize lambda(delta) * (1 - e^{-gamma delta})")
    A, k = 140.0, 1.5
    for gamma in (0.05, 0.1, 0.5, 1.0):
        closed = optimal_half_spread(gamma, k)
        numeric = _golden_max(
            lambda d: A * math.exp(-k * d) * (1.0 - math.exp(-gamma * d)), 0.0, 10.0)
        print(f"      gamma={gamma:4.2f}: FOC formula = {closed:.5f}   "
              f"numeric argmax = {numeric:.5f}")
        assert abs(closed - numeric) < 1e-4, "closed form must match the argmax"
    # Risk-neutral limit gamma -> 0: maximize delta * lambda(delta) => 1/k.
    rn = _golden_max(lambda d: d * A * math.exp(-k * d), 0.0, 10.0)
    tiny_gamma = optimal_half_spread(1e-6, k)
    print(f"      gamma->0: (1/gamma)ln(1+gamma/k) -> {tiny_gamma:.5f}; "
          f"argmax of delta*lambda = 1/k = {1.0 / k:.5f} (numeric {rn:.5f})")
    assert abs(tiny_gamma - 1.0 / k) < 1e-4 and abs(rn - 1.0 / k) < 1e-4
    print("  -> the half-spread is a fill-rate vs margin trade-off; risk aversion")
    print("     fattens it. This IS the HJB's inner maximization, solved directly.")


def demo_reservation_mechanics():
    print("Demo 2: reservation-price skew — inventory shifts BOTH quotes")
    s, gamma, sigma, k, t_left = 100.0, 0.1, 2.0, 1.5, 1.0
    rows = {}
    for q in (-5, 0, 5):
        bid, ask = as_quotes(s, q, gamma, sigma, t_left, k)
        rows[q] = (bid, ask)
        r = reservation_price(s, q, gamma, sigma, t_left)
        print(f"      q={q:+d}: r={r:8.3f}  bid={bid:8.3f}  ask={ask:8.3f}")
    skew = gamma * sigma * sigma * t_left           # per unit of inventory
    assert rows[5][0] < rows[0][0] < rows[-5][0], "long => shade both quotes down"
    assert rows[5][1] < rows[0][1] < rows[-5][1]
    assert abs((rows[0][0] - rows[5][0]) - 5 * skew) < 1e-12, "skew = q g s^2 (T-t)"
    # Time decay: as T-t -> 0 the inventory terms vanish.
    b_late, a_late = as_quotes(s, 5, gamma, sigma, 0.001, k)
    late_spread, late_mid = a_late - b_late, (a_late + b_late) / 2
    assert abs(late_mid - s) < 0.01, "near the close, skew dies (nothing to hedge)"
    assert abs(late_spread - (2 / gamma) * math.log(1 + gamma / k)) < 0.01
    print(f"      near close (T-t=0.001), q=+5: mid of quotes = {late_mid:.3f} ~ s")
    print("  -> long q>0: sell-eager (tight ask), buy-shy (deep bid). The shade is")
    print("     q*gamma*sigma^2*(T-t) — proportional to the risk you still carry.")


def demo_as_vs_symmetric(seed=60):
    print("Demo 3: A-S vs naive symmetric quoting (same spread, no skew)")
    gamma, M = 0.1, 300
    as_w, as_sdw, as_sdq, as_mq = simulate_many("as", gamma, M, seed)
    sy_w, sy_sdw, sy_sdq, sy_mq = simulate_many("sym", gamma, M, seed)
    print(f"      {'':10s}{'mean wealth':>12s}{'sd wealth':>11s}"
          f"{'sd inv':>8s}{'mean max|q|':>13s}")
    print(f"      A-S      {as_w:12.2f}{as_sdw:11.2f}{as_sdq:8.2f}{as_mq:13.2f}")
    print(f"      symmetric{sy_w:12.2f}{sy_sdw:11.2f}{sy_sdq:8.2f}{sy_mq:13.2f}")
    assert as_sdq < 0.7 * sy_sdq, "skew must collapse inventory variance"
    assert as_sdw < 0.8 * sy_sdw, "and with it, wealth variance"
    assert as_w > 0 and sy_w > 0
    assert as_w > 0.75 * sy_w, "the cost in mean P&L must be modest"
    sharpe_as, sharpe_sy = as_w / as_sdw, sy_w / sy_sdw
    print(f"      mean/sd: A-S {sharpe_as:.2f} vs symmetric {sharpe_sy:.2f}")
    assert sharpe_as > sharpe_sy, "risk-adjusted, the skew wins"
    print("  -> symmetric earns slightly more on average (it never shades away")
    print("     from flow) but rides big inventory swings; A-S gives up a little")
    print("     mean for a much tighter wealth distribution. That trade is the job.")


def demo_gamma_sweep(seed=61):
    print("Demo 4: sweep gamma — the inventory-vs-P&L frontier")
    M = 300
    results = []
    for gamma in (0.01, 0.1, 0.5):
        mw, sdw, sdq, _ = simulate_many("as", gamma, M, seed)
        results.append((gamma, mw, sdw, sdq))
        print(f"      gamma={gamma:5.2f}: mean wealth={mw:7.2f}  "
              f"sd wealth={sdw:6.2f}  sd inventory={sdq:5.2f}")
    gammas, mws, sdws, sdqs = zip(*results)
    assert sdqs[0] > sdqs[1] > sdqs[2], "higher gamma => tighter inventory"
    assert sdws[0] > sdws[2], "higher gamma => tighter wealth distribution"
    assert mws[0] > mws[2], "and lower expected P&L: no free lunch"
    print("  -> gamma is the knob a desk actually turns: crank it into events or")
    print("     near the close (hold less risk), relax it when flow is benign.")


if __name__ == "__main__":
    print("Day 23: Avellaneda-Stoikov — Optimal Market-Making Quotes")
    print("=" * 72)
    demo_half_spread_foc(); print()
    demo_reservation_mechanics(); print()
    demo_as_vs_symmetric(); print()
    demo_gamma_sweep()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Reservation price r = s - q gamma sigma^2 (T-t): the certainty-
     equivalent argument (CE = mean - gamma/2 * variance) in one line.
     Long inventory => quote center shifts DOWN. Skew is per-unit-of-risk.
  2. Optimal distance from r: max lambda(delta)(1 - e^{-gamma delta}) =>
     delta* = (1/gamma) ln(1 + gamma/k); gamma->0 gives the risk-neutral 1/k.
  3. Total spread = gamma sigma^2 (T-t) + (2/gamma) ln(1 + gamma/k):
     inventory-risk margin + liquidity margin. Narrows as T-t -> 0.
  4. Fills: lambda(delta) = A e^{-k delta} — margin vs fill-rate trade-off.
  5. Simulated: skewing sacrifices a little mean P&L for a large cut in
     inventory and wealth variance — better mean/sd than symmetric quoting.
  6. Comparative statics cold: q up => shade down; gamma/sigma up => wider
     and more skew; k up (deeper book) => tighter; T-t down => tighter.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Avellaneda & Stoikov (2008), "High-frequency trading in a limit order
#   book," Quantitative Finance 8 — the reservation price and optimal
#   bid/ask spread this lesson implements.
#   https://www.math.nyu.edu/~avellane/HighFrequencyTrading.pdf
# - Ho & Stoll (1981), "Optimal Dealer Pricing Under Transactions and
#   Return Uncertainty," Journal of Financial Economics 9 — the inventory-
#   risk model behind the reservation-price skew (paper).
# - Cartea, Jaimungal & Penalva, "Algorithmic and High-Frequency Trading"
#   — Ch. 10 works the Avellaneda-Stoikov market-making problem (book).
# =============================================================================

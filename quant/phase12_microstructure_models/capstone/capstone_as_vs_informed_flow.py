"""
Capstone: An Avellaneda-Stoikov Market Maker in a Glosten-Milgrom World
=======================================================================

Day 22 modeled the ENEMY (informed flow: adverse selection, price impact).
Day 23 modeled the WEAPON (optimal quotes: inventory skew + risk-priced
spread). This capstone composes them: a market maker quotes an asset whose
TRUE value it cannot see, against a flow that is part informed (Glosten-
Milgrom style: they know the value and only lift quotes that are wrong) and
part uninformed (Poisson flow that fills more when you quote tight).

The environment each step:
    - the hidden true value v diffuses, and occasionally JUMPS (news);
    - one trader may arrive:
        * informed (prob alpha): buys if your ask < v, sells if your bid > v
          — they ONLY trade when you are mispriced (pure adverse selection);
        * uninformed (prob 1-alpha): picks a side at random, fills with
          probability A*exp(-k*delta) in your quote's distance from your own
          mid (tight quotes attract flow) — the Day 23 intensity.
    - the MM marks to the true value at the end: wealth = cash + q * v_T.

Three market makers, cumulative upgrades:
    STATIC : symmetric fixed spread around a FROZEN estimate. After the first
             jump it is systematically wrong — informed flow eats it.
    AS     : same frozen estimate, but Avellaneda-Stoikov inventory skew.
             Watch the emergent behavior: being repeatedly picked off on one
             side BUILDS inventory, and the skew then walks the quotes toward
             the truth — inventory is information!
    AS+GM  : A-S skew + a Glosten-Milgrom-flavored update: every trade's
             direction nudges the value estimate (a buy is evidence the true
             value is higher — Day 22's posterior update, in linear/Kyle
             form m += eta * trade_sign). This is what real MMs do: quotes
             are a Bayesian machine driven by their own fills.

Scored over many seeded episodes: mean wealth, sd, mean |terminal inventory|,
and the pickoff bleed (losses to informed flow marked at trade time). The
asserts verify the intended ordering: each layer of theory pays.

Interview framing: "how do you make markets when some flow is toxic?" —
this file IS the answer: price the adverse selection into the spread (GM),
skew with inventory (A-S), and update your fair value from your own fills
(GM again). Optiver/IMC/SIG/Citadel Securities ask this exact composition.
"""

import math
import random


# ─────────────────────────────────────────────────────────────────────
# Environment parameters (one place, so the game is reproducible)
# ─────────────────────────────────────────────────────────────────────

V0 = 100.0            # starting true value (MM's initial estimate is correct)
SIGMA_STEP = 0.05     # per-step diffusion of the true value
JUMP_PROB = 0.015     # probability of a news jump each step
JUMP_SIZE = 1.5       # |jump| in value units
ALPHA = 0.20          # share of arrivals that are informed
A_FLOW = 1.0          # uninformed base fill probability at delta=0
K_DECAY = 1.0         # fill-probability decay per unit of quote distance
N_STEPS = 400         # steps per episode
BASE_HALF = 0.60      # baseline half-spread (covers adverse selection)
GAMMA = 0.01          # A-S risk aversion (skew must stay small vs the spread)
ETA = 0.50            # GM/Kyle-style estimate update per signed fill


def quote(center, q, t_left, strategy):
    """(bid, ask) for the given strategy around the MM's value estimate.

    A-S skew: shift the quote center by -q * GAMMA * sigma_eff^2 * t_left,
    where sigma_eff^2 is the per-step value variance (diffusion + jumps)
    times the remaining steps — Day 23's reservation price with the clock
    measured in steps.
    """
    if strategy == "static":
        r = center
    else:
        var_step = SIGMA_STEP ** 2 + JUMP_PROB * JUMP_SIZE ** 2
        r = center - q * GAMMA * var_step * t_left
    return r - BASE_HALF, r + BASE_HALF


def run_episode(strategy, rng):
    """One market-making day. Returns (wealth, |q_T|, pickoff_loss).

    pickoff_loss = sum over informed fills of the instant mark-to-true loss.
    """
    v = V0                       # hidden true value
    m = V0                       # MM's estimate (correct at the open)
    q, cash, pickoff = 0, 0.0, 0.0
    for i in range(N_STEPS):
        t_left = N_STEPS - i
        bid, ask = quote(m, q, t_left, strategy)
        # --- one trader may arrive ---
        if rng.random() < ALPHA:                         # informed
            if v > ask:
                q -= 1; cash += ask; pickoff += v - ask
                if strategy == "as_gm":
                    m += ETA                              # buy => value is higher
            elif v < bid:
                q += 1; cash -= bid; pickoff += bid - v
                if strategy == "as_gm":
                    m -= ETA
        else:                                            # uninformed
            side = +1 if rng.random() < 0.5 else -1
            if side == +1:
                delta = ask - m
                if rng.random() < A_FLOW * math.exp(-K_DECAY * max(delta, 0.0)):
                    q -= 1; cash += ask
                    if strategy == "as_gm":
                        m += ETA * ALPHA                  # weaker evidence: could
            else:                                         # be noise (GM posterior
                delta = m - bid                           # weights by informed
                if rng.random() < A_FLOW * math.exp(-K_DECAY * max(delta, 0.0)):
                    q += 1; cash -= bid                   # share alpha)
                    if strategy == "as_gm":
                        m -= ETA * ALPHA
        # --- the true value moves ---
        v += rng.gauss(0.0, SIGMA_STEP)
        if rng.random() < JUMP_PROB:
            v += JUMP_SIZE if rng.random() < 0.5 else -JUMP_SIZE
    return cash + q * v, abs(q), pickoff


def score(strategy, n_episodes=300, seed=7):
    """Aggregate stats over seeded episodes: (mean_w, sd_w, mean|q|, mean_pickoff)."""
    rng = random.Random(seed)
    ws, qs, ps = [], [], []
    for _ in range(n_episodes):
        w, aq, p = run_episode(strategy, rng)
        ws.append(w); qs.append(aq); ps.append(p)
    n = n_episodes
    mw = sum(ws) / n
    sdw = math.sqrt(sum((x - mw) ** 2 for x in ws) / n)
    return mw, sdw, sum(qs) / n, sum(ps) / n


def demo():
    print("Capstone: A-S market maker vs Glosten-Milgrom informed flow")
    print("=" * 72)
    print(f"  alpha={ALPHA} informed, jumps +-{JUMP_SIZE} w.p. {JUMP_PROB}/step, "
          f"{N_STEPS} steps, 300 episodes\n")
    results = {}
    for strategy, label in (("static", "STATIC (sym, frozen est)"),
                            ("as", "AS     (skew, frozen est)"),
                            ("as_gm", "AS+GM  (skew + fill-update)")):
        mw, sdw, mq, mp = score(strategy)
        results[strategy] = (mw, sdw, mq, mp)
        print(f"  {label:28s} wealth {mw:8.2f} +- {sdw:6.2f}   "
              f"|q_T| {mq:5.1f}   pickoff bleed {mp:7.2f}")

    st, a, ag = results["static"], results["as"], results["as_gm"]
    print("\n  CHECKS")
    # 1. Adverse selection destroys the static quoter.
    assert st[0] < ag[0] - 10, "static must badly underperform the full stack"
    # 2. A-S skew alone already rescues most of it: inventory is information.
    assert a[0] > st[0] + 5, "inventory skew must recover much of the bleed"
    assert a[2] < 0.5 * st[2], "skew must slash terminal inventory"
    # 3. The GM update layer adds real money on top and cuts the pickoff tax.
    assert ag[0] > a[0], "updating the estimate from fills must add PnL"
    assert ag[3] < 0.8 * a[3], "and it must reduce losses to informed flow"
    assert ag[0] > 0, "the full stack must actually be a business"
    # 4. Risk-adjusted ordering too.
    assert ag[0] / ag[1] > a[0] / a[1] > st[0] / max(st[1], 1e-9)
    print("  1. static quoter bleeds to informed flow after jumps ........ OK")
    print("  2. A-S skew alone recovers PnL and slashes inventory ........ OK")
    print("     (being picked off builds inventory; the skew then walks")
    print("      the quotes toward the truth — inventory IS information)")
    print("  3. GM fill-updates add PnL and cut the pickoff tax .......... OK")
    print("  4. mean/sd improves at every layer ........................... OK")

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. Toxic flow only trades when you're wrong (GM): a frozen fair value
     is a standing donation to informed traders after every news jump.
  2. Inventory skew (A-S) is defense even WITHOUT learning: pickoffs build
     inventory, inventory shades quotes toward the truth. Emergent Bayes.
  3. Explicit fill-driven updates (GM posterior / Kyle impact) are the real
     fix: your own trades are your best data feed. Weight buys by how
     informed the flow is (eta * alpha for uninformed-looking flow).
  4. The composed answer to 'how do you quote toxic markets?':
     price adverse selection into the spread + skew on inventory + update
     fair value from fills. Spread covers the average pickoff; skew caps
     the variance; learning caps the tail.""")


if __name__ == "__main__":
    demo()

"""
Day 16: Option Payoffs & Put-Call Parity — The Foundations
==========================================================

An option is a *right, not an obligation*. A European CALL gives you the right to
BUY the underlying at strike K at expiry T; a European PUT gives you the right to
SELL at K. At expiry the value is purely mechanical — you exercise only when it
pays:

    call payoff = max(S - K, 0)      (buy at K, worth S)
    put  payoff = max(K - S, 0)      (sell at K, worth S)

That `max(..., 0)` is the whole game: your downside is capped at the premium you
paid, your upside is open (call) or bounded by K (put). If you are SHORT (you
sold the option), your payoff is the negative — capped gain (the premium),
open-ended loss.

INTRINSIC vs TIME VALUE. Before expiry an option price splits into:
    intrinsic value = max(S - K, 0) for a call  (what you'd get exercising now)
    time value      = price - intrinsic         (optionality — always >= 0)
Time value is largest at-the-money and decays to zero at expiry (theta, Day 17).

PUT-CALL PARITY is the most-tested no-arbitrage relation in the whole subject. A
call minus a put (same K, T) has payoff (S-K)^+ - (K-S)^+ = S - K at expiry — the
exact payoff of holding the stock and owing K cash. Discounting the K back:

    C - P = S - K * e^(-rT)

This is a *law*, not a model: it needs no assumption about volatility or the
distribution of S — only that you can borrow/lend at r and short the stock. If it
is violated you have a RISK-FREE arbitrage. Suppose C - P > S - K*e^(-rT): the
call is rich relative to the put, so SELL the call, BUY the put, BUY the stock,
and borrow the strike PV. Every future state nets to zero and you bank the
mispricing today (demo_parity_arbitrage shows the cash flows).

NO-ARBITRAGE BOUNDS follow from parity and non-negativity:
    max(S - K*e^(-rT), 0) <= C <= S           (a call is worth <= the stock)
    max(K*e^(-rT) - S, 0) <= P <= K*e^(-rT)   (a put is worth <= PV of strike)

SPREADS combine options to shape a payoff:
    - Bull CALL SPREAD: long call at K1, short call at K2>K1. Caps cost AND upside;
      payoff rises from 0 to (K2-K1) between the strikes.
    - STRADDLE: long call + long put at the SAME strike K. Payoff = |S - K| — a bet
      on MOVEMENT (big move either way), agnostic to direction.

What you will be able to do after this lesson:
    - Write and diagram call/put payoffs, long and short.
    - State put-call parity and construct the arbitrage when it breaks.
    - Recall the no-arbitrage price bounds and read spread/straddle payoffs.

Interview checkpoints:
    - "State and prove put-call parity." (C - P = S - K*e^(-rT); replicate S-K)
    - "Parity is violated — how do you arbitrage it?" (sell rich, buy cheap, hedge)
    - "You're long a straddle — what's your view?" (big move, direction unknown)
"""

import math


# ─────────────────────────────────────────────────────────────────────
# Payoffs
# ─────────────────────────────────────────────────────────────────────

def call_payoff(S, K):
    """Long call at expiry: max(S - K, 0)."""
    return max(S - K, 0.0)


def put_payoff(S, K):
    """Long put at expiry: max(K - S, 0)."""
    return max(K - S, 0.0)


def short_call_payoff(S, K):
    """You SOLD the call: -(max(S - K, 0)). Capped gain, open-ended loss."""
    return -call_payoff(S, K)


def short_put_payoff(S, K):
    """You SOLD the put: -(max(K - S, 0))."""
    return -put_payoff(S, K)


def straddle_payoff(S, K):
    """Long call + long put at K. Equals |S - K|."""
    return call_payoff(S, K) + put_payoff(S, K)


def bull_call_spread_payoff(S, K1, K2):
    """Long call K1, short call K2 (K2 > K1). Rises 0 -> (K2-K1) between strikes."""
    return call_payoff(S, K1) - call_payoff(S, K2)


# ─────────────────────────────────────────────────────────────────────
# Put-call parity & bounds
# ─────────────────────────────────────────────────────────────────────

def parity_gap(call, put, S, K, r, T):
    """(C - P) - (S - K*e^(-rT)). Zero under no-arbitrage."""
    return (call - put) - (S - K * math.exp(-r * T))


def call_from_parity(put, S, K, r, T):
    """Fair call implied by a put via parity: C = P + S - K*e^(-rT)."""
    return put + S - K * math.exp(-r * T)


def put_from_parity(call, S, K, r, T):
    """Fair put implied by a call via parity: P = C - S + K*e^(-rT)."""
    return call - S + K * math.exp(-r * T)


def call_bounds(S, K, r, T):
    """No-arbitrage bounds on a European call: (lower, upper)."""
    lower = max(S - K * math.exp(-r * T), 0.0)
    upper = S
    return lower, upper


def put_bounds(S, K, r, T):
    """No-arbitrage bounds on a European put: (lower, upper)."""
    disc_K = K * math.exp(-r * T)
    lower = max(disc_K - S, 0.0)
    upper = disc_K
    return lower, upper


# ─────────────────────────────────────────────────────────────────────
# ASCII payoff table
# ─────────────────────────────────────────────────────────────────────

def payoff_table(K, s_lo, s_hi, step, kinds):
    """
    Return a list of rows [(S, {kind: payoff, ...}), ...] over a grid of S.
    kinds maps a label to a payoff function f(S).
    """
    rows = []
    S = s_lo
    while S <= s_hi + 1e-9:
        rows.append((S, {label: fn(S) for label, fn in kinds.items()}))
        S += step
    return rows


def print_payoff_table(title, K, rows, labels):
    print(f"  {title}  (strike K = {K})")
    header = "    S    " + "".join(f"{lab:>10}" for lab in labels)
    print(header)
    print("    " + "-" * (len(header) - 4))
    for S, vals in rows:
        line = f"  {S:6.1f} " + "".join(f"{vals[lab]:10.2f}" for lab in labels)
        print(line)


# ─────────────────────────────────────────────────────────────────────
# Demos (self-verifying)
# ─────────────────────────────────────────────────────────────────────

def demo_payoff_diagrams():
    print("Demo 1: call / put payoff diagrams (long and short)")
    K = 100.0
    rows = payoff_table(
        K, 80, 120, 10,
        {
            "call": lambda S: call_payoff(S, K),
            "put": lambda S: put_payoff(S, K),
            "shortC": lambda S: short_call_payoff(S, K),
            "shortP": lambda S: short_put_payoff(S, K),
        },
    )
    print_payoff_table("Payoffs at expiry", K, rows, ["call", "put", "shortC", "shortP"])
    # Self-verify: long + short of the same option nets to zero everywhere.
    ok = all(abs(v["call"] + v["shortC"]) < 1e-9 and abs(v["put"] + v["shortP"]) < 1e-9
             for _S, v in rows)
    print(f"  CHECK long+short == 0 for every S: {ok}  -> {'OK' if ok else 'FAIL'}")


def demo_intrinsic_time_value():
    print("Demo 2: intrinsic vs time value")
    S, K = 105.0, 100.0
    price = 8.0                      # a hypothetical market call price
    intrinsic = call_payoff(S, K)   # = 5
    time_value = price - intrinsic
    print(f"  S={S}, K={K}, call price={price}")
    print(f"  intrinsic = max(S-K,0) = {intrinsic:.2f}")
    print(f"  time value = price - intrinsic = {time_value:.2f}  (optionality, >=0)")
    ok = time_value >= 0 and abs(intrinsic + time_value - price) < 1e-9
    print(f"  CHECK intrinsic+time == price and time>=0: {'OK' if ok else 'FAIL'}")


def demo_parity_holds():
    print("Demo 3: put-call parity holds for a consistent (C,P,S,K,r,T)")
    S, K, r, T = 100.0, 100.0, 0.05, 1.0
    put = 5.57                       # pick a put, derive the fair call from parity
    call = call_from_parity(put, S, K, r, T)
    gap = parity_gap(call, put, S, K, r, T)
    print(f"  S={S}, K={K}, r={r}, T={T}")
    print(f"  put={put}, fair call from parity = {call:.4f}")
    print(f"  parity gap (C-P) - (S - K*e^-rT) = {gap:.2e}")
    ok = abs(gap) < 1e-9
    print(f"  CHECK gap ~ 0: {'OK' if ok else 'FAIL'}")
    # And confirm the payoff replication S - K holds across a grid at expiry.
    rep_ok = all(abs((call_payoff(s, K) - put_payoff(s, K)) - (s - K)) < 1e-9
                 for s in (80, 90, 100, 110, 120))
    print(f"  CHECK (call-put) payoff == S-K at expiry: {'OK' if rep_ok else 'FAIL'}")


def demo_parity_arbitrage():
    print("Demo 4: arbitraging a parity violation")
    S, K, r, T = 100.0, 100.0, 0.05, 1.0
    fair_call = call_from_parity(5.57, S, K, r, T)
    put = 5.57
    rich_call = fair_call + 3.0      # market call is 3 too expensive
    gap = parity_gap(rich_call, put, S, K, r, T)
    print(f"  fair call = {fair_call:.4f}, market call = {rich_call:.4f} (rich by 3)")
    print(f"  parity gap = {gap:.4f} > 0  => call rich vs put")
    print("  Arbitrage: SELL call (+{:.2f}), BUY put (-{:.2f}), BUY stock (-{:.2f}),"
          .format(rich_call, put, S))
    print("             BORROW K*e^-rT (+{:.2f}).".format(K * math.exp(-r * T)))
    cash_today = rich_call - put - S + K * math.exp(-r * T)
    print(f"  Net cash TODAY = +{cash_today:.4f} (= the mispricing).")
    # At expiry the position value is zero in every state; verify on a grid.
    def portfolio_at_expiry(s):
        # short call + long put + long stock - repay K (borrowed PV grows to K)
        return -call_payoff(s, K) + put_payoff(s, K) + s - K
    worst = max(abs(portfolio_at_expiry(s)) for s in (60, 80, 100, 120, 150))
    ok = abs(cash_today - gap) < 1e-9 and worst < 1e-9
    print(f"  CHECK locked-in cash == gap and expiry P&L == 0 in all states: "
          f"{'OK' if ok else 'FAIL'}")


def demo_bounds():
    print("Demo 5: no-arbitrage price bounds")
    S, K, r, T = 100.0, 100.0, 0.05, 1.0
    cl, cu = call_bounds(S, K, r, T)
    pl, pu = put_bounds(S, K, r, T)
    print(f"  call in [{cl:.4f}, {cu:.4f}]  (>= S - K*e^-rT, <= S)")
    print(f"  put  in [{pl:.4f}, {pu:.4f}]  (>= K*e^-rT - S, <= K*e^-rT)")
    # A consistent BS-ish pair should sit inside the bounds.
    call, put = 10.45, 5.57
    ok = cl - 1e-9 <= call <= cu + 1e-9 and pl - 1e-9 <= put <= pu + 1e-9
    print(f"  sample call={call}, put={put} inside bounds: {'OK' if ok else 'FAIL'}")


def demo_straddle_and_spread():
    print("Demo 6: straddle payoff == |S-K|; bull call spread caps upside")
    K = 100.0
    straddle_ok = all(abs(straddle_payoff(s, K) - abs(s - K)) < 1e-9
                      for s in (70, 85, 100, 115, 130))
    print(f"  CHECK straddle payoff == |S-K| across grid: {'OK' if straddle_ok else 'FAIL'}")
    rows = payoff_table(
        K, 90, 120, 10,
        {
            "straddle": lambda S: straddle_payoff(S, K),
            "bullSpr": lambda S: bull_call_spread_payoff(S, K, 110.0),
        },
    )
    print_payoff_table("straddle @100 & bull call spread 100/110", K, rows,
                       ["straddle", "bullSpr"])
    # Bull call spread is bounded between 0 and (K2-K1)=10.
    spread_ok = all(-1e-9 <= bull_call_spread_payoff(s, K, 110.0) <= 10 + 1e-9
                    for s in (80, 100, 105, 130))
    print(f"  CHECK 0 <= bull spread <= (K2-K1)=10: {'OK' if spread_ok else 'FAIL'}")


if __name__ == "__main__":
    print("Day 16: Option Payoffs & Put-Call Parity")
    print("=" * 72)
    demo_payoff_diagrams(); print()
    demo_intrinsic_time_value(); print()
    demo_parity_holds(); print()
    demo_parity_arbitrage(); print()
    demo_bounds(); print()
    demo_straddle_and_spread()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. call = max(S-K,0), put = max(K-S,0); short is the negative. Downside as a
     buyer is capped at the premium; upside is open (call).
  2. price = intrinsic (max(S-K,0)) + time value (optionality, >=0, decays to 0).
  3. Put-call parity C - P = S - K*e^(-rT) is a NO-ARBITRAGE law — no vol/dist
     assumptions. It follows because (call-put) replicates the payoff S-K.
  4. A parity violation is free money: sell the rich leg, buy the cheap leg, hedge
     with stock and a bond; bank the gap today, zero P&L at expiry.
  5. Bounds: max(S-K*e^-rT,0) <= C <= S; max(K*e^-rT-S,0) <= P <= K*e^-rT.
  6. Straddle payoff = |S-K| (a bet on MOVEMENT); a bull call spread caps both
     cost and upside at (K2-K1).""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Hull, "Options, Futures, and Other Derivatives" — Ch. 11 "Properties of
#   Stock Options" (put-call parity, arbitrage bounds) and Ch. 12 "Trading
#   Strategies Involving Options" (straddles, spreads) (book).
# - Stoll (1969), "The Relationship Between Put and Call Option Prices,"
#   Journal of Finance 24 — the original no-arbitrage parity result (paper).
# - Cox & Rubinstein, "Options Markets" — payoffs, parity, and arbitrage
#   bounds built from first principles (book).
# =============================================================================

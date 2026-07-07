# Recall — Phase 9: Options & Derivatives

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase9_options_derivatives`.

## Day 16 — Option Payoffs & Put-Call Parity
- Q: Write the expiry payoffs of a long call and long put, and describe the short side.
  A: call = max(S − K, 0); put = max(K − S, 0). Short is the negative:
     capped gain (the premium) and open-ended loss. As a buyer, downside is
     capped at the premium paid; call upside is open, put upside bounded by K.

- Q: How does an option price split before expiry, and where is time value largest?
  A: price = intrinsic + time value. Intrinsic = max(S − K, 0) for a call
     (value of exercising now); time value = price − intrinsic ≥ 0
     (optionality). Time value is largest at-the-money and decays to zero at
     expiry (theta).

- Q: State put-call parity and prove it. Why does it need no volatility assumption?
  A: C − P = S − K·e^(−rT). Proof: at expiry (S−K)^+ − (K−S)^+ = S − K, the
     payoff of holding the stock and owing K cash; discount K back. It's a
     no-arbitrage LAW — it only needs borrow/lend at r and the ability to
     short, no distribution/vol assumption.

- Q: Parity gives C − P > S − K·e^(−rT) (call rich). Construct the arbitrage.
  A: SELL the rich call, BUY the put, BUY the stock, BORROW K·e^(−rT). Net
     cash today = the gap (positive). At expiry the position nets to zero in
     every state (−call + put + stock − K = 0), so you banked the mispricing
     risk-free.

- Q: Give the no-arbitrage bounds on a European call and put.
  A: max(S − K·e^(−rT), 0) ≤ C ≤ S (a call is worth ≤ the stock);
     max(K·e^(−rT) − S, 0) ≤ P ≤ K·e^(−rT) (a put is worth ≤ PV of strike).
     Both follow from parity plus non-negativity.

- Q: What is a straddle's payoff and what view does it express? Contrast with a bull call spread.
  A: Straddle (long call + long put same K) payoff = |S − K| — a bet on a
     big MOVE, direction-agnostic. A bull call spread (long K1, short K2>K1)
     caps both cost and upside; payoff rises from 0 to (K2 − K1) between the
     strikes.

## Day 17 — The Greeks, Binomial Pricing & Black-Scholes
- Q: Define delta, gamma, vega, theta as derivatives, with the sign and where each peaks.
  A: delta = dV/dS (hedge ratio; call 0→1, put −1→0); gamma = d²V/dS²
     (curvature, peaks ATM & near expiry); vega = dV/dσ (>0 for long
     call/put, peaks ATM); theta = dV/dt (usually <0 for long options).

- Q: Give the two readings of a call's delta.
  A: (1) The HEDGE RATIO — hold `delta` shares to be locally neutral.
     (2) Roughly the risk-neutral P(finish ITM): call delta = N(d1) ≈ N(d2)
     = P(S_T > K). Deep ITM → delta ≈ 1 (moves like stock); deep OTM → ≈ 0.

- Q: How are long gamma and theta related for a delta hedger?
  A: Long options => long gamma: you get longer as it rallies and shorter as
     it falls (buy low / sell high when re-hedging). That gamma is financed
     by paying theta — you bleed time value to hold the convexity. Both peak
     ATM.

- Q: Derive the one-period binomial price via the risk-neutral probability q.
  A: Stock goes to S·u or S·d. Replicate with stock + bond matching both
     states; no-arbitrage collapses to q = (e^(r·dt) − d)/(u − d) and
     price = e^(−r·dt)·(q·V_up + (1−q)·V_down). q is NOT the real
     probability — it makes the discounted stock a martingale.

- Q: Write the Black-Scholes call formula and its d1/d2, and say what N(d1) and N(d2) mean.
  A: d1 = [ln(S/K) + (r + σ²/2)T]/(σ√T), d2 = d1 − σ√T.
     Call = S·N(d1) − K·e^(−rT)·N(d2). N(d1) = call delta; N(d2) =
     risk-neutral P(call finishes ITM). Price is strictly increasing in σ.

- Q: What is implied volatility and why is the inversion unique?
  A: The σ that makes Black-Scholes reproduce the market price. BS price is
     strictly increasing (monotone) in σ, so the inversion is unique — solve
     by bisection/Newton. It's the market's forward-looking vol forecast and
     the number traders actually quote.

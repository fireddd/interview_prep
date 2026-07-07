# Recall — Phase 12: Microstructure Models

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase12_microstructure_models`.

## Day 22 — Glosten-Milgrom & Kyle: Adverse Selection Formalized
- Q: In Glosten-Milgrom, what are the regret-free bid and ask, and what forces them?
  A: ask = E[V | next trade is a buy], bid = E[V | next trade is a sell] —
     conditional expectations given trade direction. Competition / risk-neutral
     zero-profit forces the MM to these; it's indifferent to being lifted at
     ask = E[V|buy].

- Q: Derive the Glosten-Milgrom spread at prior p = 1/2. What does each limit of alpha give?
  A: With informed fraction α (informed buy if V=V_H, sell if V=V_L;
     uninformed 50/50), the algebra at p = ½ collapses to
     spread = α·(V_H − V_L). α = 0 => spread 0; α = 1 => MM quotes V_H/V_L and
     no informed profit survives. The spread is PURELY adverse selection — no
     costs, no inventory, no risk aversion.

- Q: Why do GM quotes produce price discovery, and in what sense does the MM break even?
  A: Each trade is Bayesian evidence: a buy multiplies the posterior odds of
     V_H by the likelihood ratio, so the posterior (and mid) converge to the
     true value — informed trading leaks information into price. Zero-profit:
     expected losses to informed flow exactly equal expected gains from
     uninformed. The uninformed pay the information tax.

- Q: State Kyle's lambda and beta, and read what each expresses.
  A: λ = ½·√Σ₀/σ_u = price impact per unit order flow (p = p0 + λy); β =
     σ_u/√Σ₀ = informed trading intensity (x = β(v − p0)). Impact is LINEAR
     in flow, rises with private information √Σ₀, falls with noise σ_u to
     hide in. λ is the standard illiquidity/impact measure.

- Q: How would you MEASURE Kyle's lambda from data, and what is the informed trader's profit?
  A: The competitive rule p = p0 + λy IS the regression E[v|y] — recover λ by
     regressing price moves (or true value) on signed order flow; the slope
     is λ. Informed expected profit = ½·σ_v·σ_u, exactly what noise traders
     lose; the MM breaks even (GM logic again).

- Q: Comparative statics: 2× private info, and 2× noise volume — what happens to lambda, beta, informed profit?
  A: 2× σ_v (info): λ doubles (steeper impact). 2× σ_u (noise): λ halves
     (flatter impact), β doubles (informed trade harder in deep noise), and
     informed profit doubles. Noise traders fund the informed; MM breaks even.

## Day 23 — Avellaneda-Stoikov: Optimal Market-Making Quotes
- Q: Write the reservation (indifference) price and explain its inventory skew.
  A: r = s − q·γ·σ²·(T − t). It comes from certainty-equivalent =
     mean − (γ/2)·variance, where holding q units for T−t adds variance
     q²σ²(T−t). Long inventory (q>0) => r < mid: you value the next unit less
     than the market, so you center quotes BELOW mid — shading to sell. Skew
     is per unit of risk still carried.

- Q: Derive the optimal half-spread (distance from the reservation price).
  A: Quoting δ from r earns δ per fill at arrival rate λ(δ) = A·e^(−kδ).
     Maximize expected utility gain λ(δ)·(1 − e^(−γδ)); FOC gives
     δ* = (1/γ)·ln(1 + γ/k). As γ→0 this → 1/k (the risk-neutral
     max of δ·λ(δ)). This is the HJB's inner maximization solved directly.

- Q: Write the total A-S spread and name its two components.
  A: total spread = γσ²(T − t) + (2/γ)·ln(1 + γ/k). First term = the
     inventory-risk margin (from the CE variance charge); second = the
     liquidity margin (fill-rate vs margin tradeoff). It narrows as T − t → 0.

- Q: Comparative statics you must know cold: q, γ, σ, T−t, k up — what happens to quotes?
  A: q up => both quotes shift DOWN by q·γσ²(T−t) (skew). γ up => wider
     spread and harder skew (trade less, hold less risk). σ up => wider
     (inventory riskier). T−t → 0 => inventory terms vanish, leaving the pure
     liquidity spread (2/γ)ln(1+γ/k). k up (deep book, fills die fast) =>
     tighter quotes.

- Q: What does the A-S vs symmetric-quoting simulation demonstrate?
  A: At the SAME total spread, adding the reservation-price skew collapses
     inventory variance and tightens the terminal-wealth distribution, at a
     small cost in mean PnL. Symmetric earns slightly more on average but
     rides big inventory swings; A-S wins on risk-adjusted (mean/sd). γ is
     the knob a desk turns — crank it into events / near the close.

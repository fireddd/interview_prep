# Recall — Phase 8: Market Making

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase8_market_making`.

## Day 14 — Making Markets: Fair Value, Spread, Adverse Selection, Inventory
- Q: How do you build a two-sided market once you have a fair value FV, and why quote two-sided at all?
  A: Quote bid = FV − w, ask = FV + w for half-width w > 0 (full spread 2w).
     Two-sided because you don't know which way the counterparty wants to
     trade; you buy at the bid (below FV) or sell at the ask (above FV) and
     earn w either way.

- Q: Against uninformed flow, what is your expected PnL per fill and why?
  A: The half-spread w. Uninformed buys/sells arrive symmetrically (50/50,
     independent of value), so on average you buy at FV − w and sell at
     FV + w, capturing w per fill = (ask − bid)/2. This is the MM's edge.

- Q: What is adverse selection, and why does purely informed flow guarantee a per-fill loss?
  A: An informed trader knows the true value V. They only lift your ask when
     V > ask and only hit your bid when V < bid — they pick you off. Every
     such fill is negative EV for you (you bought right before a drop / sold
     before a rise). Defense: WIDEN the spread.

- Q: You're long 500 lots. Which way do you skew and what does it do to each quote?
  A: Skew DOWN — lower both bid and ask. A lower bid makes you buy less; a
     lower ask makes you sell more. Net effect pushes inventory back toward
     flat. (Short => skew UP.) In the code, skew is a shift of the whole
     market center.

- Q: State the width/edge tradeoff — what do wide vs tight quotes buy you?
  A: Wide = more edge per fill and more protection from adverse selection,
     but fewer fills (uncompetitive). Tight = more volume but thinner edge
     and more exposure to being picked off. Choose w to maximize
     edge × volume net of adverse selection.

- Q: Write the EV-per-trade formula when a fraction p of flow is informed.
  A: EV = (1 − p)·edge − p·informed_loss. You earn the edge on uninformed
     flow and lose on the informed fraction; widening reduces both the
     informed fill rate and the loss per fill.

## Day 15 — Edge, Variance & Sizing: Why MMs Want Many Small Bets
- Q: Decompose a single trade's PnL. Why can you have an edge and still lose on one trade?
  A: PnL = edge + noise. Edge is a small positive mean (fill price vs true
     value); noise is large and zero-mean (you don't know true value when
     you quote). On one trade the noise swamps the edge — one sample tells
     you nothing.

- Q: Via the law of large numbers, how do signal and noise scale with N trades, and what's the ratio?
  A: Total PnL = N·edge + (sum of noise). Edge grows like N; the noise
     std grows like √N (sum of N independent zero-mean terms). So
     signal/noise = N·edge / (√N·σ) = √N·(edge/σ) → ∞. Enough independent
     trades and edge dominates.

- Q: What is expected profit as a formula, and what does it imply MMs obsess over?
  A: Expected profit = edge × volume. Doubling fills doubles expected profit
     (edge fixed). So MMs chase volume and fill rate, and will accept a
     thinner edge to trade far more often. A 1-cent edge is a real business
     only at scale.

- Q: Why are N independent markets better than one market traded N times as hard?
  A: For a sum of N independent bets, variance grows like N so std grows like
     √N, while edge grows like N. Same expected profit, but independence cuts
     book volatility (σ~√N vs edge~N). Correlation is the enemy — it reduces
     the effective number of independent bets.

- Q: State the Kelly link — how does it justify "many small bets, not one big one"?
  A: Kelly sizes a bet proportional to edge and inversely to variance
     (f* ≈ edge/variance). One huge bet, even +EV, is over-Kelly and risks
     ruin from variance. Many small, diversified, positive-edge bets run
     near growth-optimal without the drawdowns. Rule: edge first, then size.

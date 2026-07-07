# Interview Questions — phase10_mock_interview

_The composite round. These blend everything — arithmetic speed, probability, EV, and the market-making game — the way a real Optiver/IMC/SIG/Akuna loop does. Day 18 + the capstone prepare these._

- "You have 8 minutes. Here are 80 arithmetic questions. Go." — Optiver (Phase 1 → capstone)
- "Make me a market on the number of countries in Africa. ... I sell you 10 at your bid. New market?" — Optiver / IMC (Day 18 + capstone)
- "Make a market on the sum of two dice. I'll trade against you 10 times." — SIG / Akuna (capstone)
- "Rapid fire: 23×27? 15% of 240? P(sum of two dice = 7)? EV of a die roll?" — Optiver (Day 18)
- "You're long 500 lots and the market's moved against you. Re-quote." — IMC (Day 18)
- "Make a market on my age. Now I tell you I have grandchildren — re-quote." — Jane Street / Five Rings (Day 18 + capstone)
- "You can pay $X to roll a die and win its face value in dollars, with one reroll allowed. What's the most you'd pay?" (EV = 4.25) — SIG (Day 18)
- "I flip a coin; heads I pay you \$2, tails you pay me \$1. How many times do you want to play, and what would you pay per play?" — DRW (Day 18)
- "Make a market on the number of heads in 10 flips of a fair coin." — Akuna (capstone)
- "Estimate the number of gas stations in the US, then make a market on it." — Jump (Day 18 + capstone)
- "Two-sided market on the product of two dice. Tighten it." — Wolverine (capstone)
- "What's your edge, and how many times do you need to trade it to be confident you'll profit?" — Optiver (Day 18, ties to Phase 8)
- "You quote 5.5 at 8.5 on the dice-sum. I keep lifting your offer. What do you do?" — IMC (capstone — update fair value up)
- "Rapid-fire: expected number of flips to get HH? Now make me a two-sided market on that number and I'll trade you 10 times." — HRT (Day 18 — EV = 6, then quote/skew)
- "Make me a market on max(sum of two dice − 7, 0) — a call on the dice struck at 7. I lift your offer twice; re-quote." — Akuna (Day 18 + capstone — EV = 35/36 ≈ 0.97, options payoff + update)
- "A biased coin lands heads 60%; you bet even money and compound your bankroll. What fraction do you stake each flip, and what edge are you pricing?" — DE Shaw (Day 18 — Kelly f* = 0.2, ties to Phase 8 sizing)
- "I flip a fair coin until the first head on flip k and pay you \$2^k, but winnings are capped at \$1000. Price this bet." — Two Sigma (Day 18 — capped St. Petersburg ≈ \$11)
- "I roll two dice and show you both faces; you may pay to re-roll exactly one. What's the fair price of that re-roll option, and which die do you re-roll?" — Jump Trading (Day 18 — re-roll the lower die when it sits below its 3.5 replacement value)
- "Make a two-sided market on the number of aces in a 5-card draw from a fresh deck; I buy 10 at your offer — update your fair value." — Citadel Securities (capstone — EV = 5/13 ≈ 0.38, MM + adverse selection)
- "Play 20 rounds of a market-making game with me; I'm keeping score." — Optiver / Akuna (capstone)

**Readiness gate (run the capstone):** arithmetic ≥ 80%, probability/EV ≥ 70%, and positive expected PnL in the market-making game against an adversarial counterparty. Log attempts in `PROGRESS.md`. The capstone's non-interactive `demo()` shows a worked example; run `--live` for the real timed drill.

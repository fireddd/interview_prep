# Interview Questions — phase6_random_processes

_Firm-attributed random-process questions. Almost every "bet until you go broke" or "long-run behavior" puzzle is a random walk, a Markov chain, or a martingale argument in disguise. Days 10–11 prepare these._

- "You start with $50 and bet $1 on a fair coin, targeting $100. What's the probability you double your money before going broke?" — Optiver (Day 10)
- "Same game, but the coin pays p = 0.49. Now what's your chance of reaching $100? Why does a tiny edge matter so much?" — Jane Street (Day 10)
- "Expected number of flips for a fair random walk starting at $50 to hit $0 or $100?" — SIG (Day 10)
- "A drunkard stands one step from the edge of a cliff and takes fair steps toward or away from it forever. What's the probability he eventually falls off?" — IMC (Day 10)
- "Random walk on the integers from 0. What's the probability you ever return to 0? What about in 2D vs 3D?" — DE Shaw (Day 10)
- "You have $1 and your opponent has $3; you play a fair $1 game to the death. Probability you end up with all $4?" — Five Rings (Day 10)
- "Bet on a p = 0.4 game repeatedly. Is there any starting bankroll and target from which you're a favorite to reach the target?" — Akuna (Day 10)
- "For a fair walk with two absorbing barriers, where do you start to maximize the expected game length?" — Jump (Day 10)
- "What's the stationary distribution of the two-state chain [[0.9, 0.1], [0.5, 0.5]]?" — Citadel Securities (Day 11)
- "Weather is Markov: sunny stays sunny 70% of days, rainy stays rainy 60%. In the long run, what fraction of days are sunny?" — DRW (Day 11)
- "Is a fair random walk a martingale? Is its square a martingale? What's E[X_n^2]?" — Jane Street (Day 11)
- "Explain the Markov property. Give a real process that violates it." — IMC (Day 11)
- "Use the optional stopping theorem to derive the gambler's ruin probability i/N for a fair game." — SIG (Day 11)
- "How do you compute the probability of moving from state i to state j in exactly n steps of a Markov chain?" — DE Shaw (Day 11)
- "A frog hops among 3 lily pads with a given transition matrix. Long-run fraction of time on each pad?" — Optiver (Day 11)
- "For a biased walk (p = 0.6 up, q = 0.4 down) starting at $50 with barriers 0 and 100, what's the expected number of steps to absorption?" — DRW (Day 10) (drift walk: E[T] = (i − N·P_success)/(p − q))
- "A gambler starts at i between barriers 0 and N in a fair game. Use the martingale Xₙ² − n and optional stopping to derive the expected duration." — Jane Street (Day 11) (E[T] = i(N − i))
- "Does the 'double your bet after every loss' martingale system beat a fair game? What actually breaks it?" — HRT (Day 11) (EV stays 0; a finite bankroll makes ruin certain before the win)
- "An ant sits on one vertex of a triangle and each step hops to a random adjacent vertex. Expected number of steps to reach a specific target vertex?" — Optiver (Day 11) (first-step analysis: 2 steps)
- "A token does a symmetric walk on the 4 vertices of a square (a 4-cycle). What's its stationary distribution, and its expected return time to the start?" — Jump (Day 11) (uniform ¼ each; mean recurrence time = 1/πᵢ = 4)
- "What does it mean for a Markov chain to be reversible, and how does detailed balance hand you the stationary distribution?" — Citadel Securities (Day 11) (πᵢ Pᵢⱼ = πⱼ Pⱼᵢ solves πP = π directly)
- "A 1-D symmetric walk returns to the origin with probability 1. What's the expected time until that return?" — Five Rings (Day 10) (infinite — the walk is null recurrent)
- "Expected number of fair coin flips to first see the pattern HTH?" — SIG (Day 11) (gambler/martingale on overlapping patterns: 10)
- "What's the long-run mean recurrence time to a state in an ergodic chain, in terms of its stationary probability?" — Two Sigma (Day 11) (1/πᵢ)

**Habit to build:** classify the process first — "does the next step depend only on where I am now?" (Markov) and "is this game fair?" (martingale). Then reach for the standard formula: i/N or (1−r^i)/(1−r^N) for ruin, πP=π for long-run behavior, and E[X_τ]=E[X_0] to shortcut a hitting probability.

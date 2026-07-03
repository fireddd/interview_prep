# Quant — Probability, EV, Market-Making & Mental Math (Interview-Ready)

**Target firms**: Optiver, IMC, SIG, Akuna Capital, Five Rings, DRW, Jane Street, Jump Trading, Citadel Securities, Flow Traders, Wolverine, Chicago Trading Company, Old Mission, Tower Research, Virtu

**Format**: 18 content days across 10 phases + 4 capstones + a timed mock-interview finale. Weekend pace, but the daily *drill* (mental math + one puzzle) should be every day.

**Language**: Python (stdlib only) — used to *check* answers and *simulate*, never as a crutch. The rounds are verbal/whiteboard.

**Complements**: `cpp/`, `concurrency/`, `os/`, `networks/` cover the systems/coding rounds. This track is the probability / EV / market-making / mental-math gate that the systems tracks do not touch.

---

## How to Use This Curriculum

```
Daily (10-15 min):   Mental-math drill (Phase 1 capstone) + one brainteaser
Weekend rhythm:
  Saturday  → Read content file, work every example ON PAPER first, then run it
  Sunday    → Do exercises under the time limit, check quiz, compare solutions
  Capstone  → Build/run the phase project until the numbers are automatic
```

**Golden rule:** do it on paper, out loud, under a clock. Market-making
interviewers are testing whether the arithmetic and the EV are *reflexes*. Code
is for verification only.

**Folder layout** — everything for a phase lives in that phase's folder:

```
quant/
  phase1_mental_math/
    content/               # day_NN_*.py teaching files
    exercises/             # exercise_day_NN.py practice files
    capstone/              # the phase project
    interview_questions.md # firm-attributed questions for this phase
  phase2_combinatorics/
    ...
  tests/                   # pytest harness over reference solutions
  SCHEDULE.md  PROGRESS.md
```

---

## Fast-Track Order (high-yield first)

The phases below are the linear *reference* path. If you have < 4 weeks before an
Optiver/IMC/SIG screen, do this instead:

1. **Phase 1 (mental math)** — every day, non-negotiable; it's the literal first test.
2. **Phase 4 (expected value)** — "fair value of this game?" is the core MM question.
3. **Phase 8 (market making)** — spreads, adverse selection, edge vs variance.
4. **Phase 3 (probability) + Phase 7 (brainteasers/Kelly)** — the puzzle rounds.
5. **Phase 9 (options)** — only if targeting options MMs (Optiver/IMC/Akuna/SIG).
6. **Phase 10 (mock)** — timed, mixed, scored; the readiness gate.

Phases 2, 5, 6 are the mathematical backbone — do them if you have the runway,
skim them if you don't.

---

## Phase 1 — Mental Math (Days 1-2)

Folder: `phase1_mental_math/` — see `phase1_mental_math/interview_questions.md`.

| Day | Topic | File |
|-----|-------|------|
| 1 | Arithmetic toolkit — multiplication tricks, squares near 50/100, `a·b = avg²−diff²`, division, powers of 2, log/exp anchors | `content/day_01_arithmetic_toolkit.py` |
| 2 | Estimation & the trading number sense — fractions↔decimals↔%, quick %s, PnL/tick math, Fermi estimation | `content/day_02_estimation_and_percentages.py` |
| — | **Capstone: Timed Mental-Math Test** (Optiver 80-in-8 style generator + grader) | `capstone/` |

## Phase 2 — Combinatorics & Counting (Day 3)

Folder: `phase2_combinatorics/`

| Day | Topic | File |
|-----|-------|------|
| 3 | Counting — permutations, combinations, `C(n,k)`, inclusion-exclusion, stars & bars, pigeonhole | `content/day_03_counting.py` |

## Phase 3 — Probability Foundations (Days 4-5)

Folder: `phase3_probability_foundations/`

| Day | Topic | File |
|-----|-------|------|
| 4 | Probability basics — sample spaces, complements, unions, independence, conditional probability | `content/day_04_probability_basics.py` |
| 5 | Bayes' theorem — the disease-test classic, base-rate fallacy, Monty Hall, updating | `content/day_05_bayes.py` |

## Phase 4 — Expected Value & Variance (Days 6-7)

Folder: `phase4_expected_value/`

| Day | Topic | File |
|-----|-------|------|
| 6 | Expected value & linearity — EV of games, indicator RVs, linearity even under dependence | `content/day_06_expected_value.py` |
| 7 | Variance & conditional expectation — Var, std, LOTUS, `E[X]=E[E[X|Y]]`, EV of a re-rollable die | `content/day_07_variance_conditional_ev.py` |

## Phase 5 — Distributions (Days 8-9)

Folder: `phase5_distributions/`

| Day | Topic | File |
|-----|-------|------|
| 8 | Discrete distributions — Bernoulli, binomial, geometric, Poisson; when each arises | `content/day_08_discrete_distributions.py` |
| 9 | Continuous + CLT — uniform, exponential (memorylessness), normal, the 68-95-99.7 rule, CLT | `content/day_09_continuous_and_clt.py` |

## Phase 6 — Random Processes (Days 10-11)

Folder: `phase6_random_processes/`

| Day | Topic | File |
|-----|-------|------|
| 10 | Random walks & gambler's ruin — symmetric/biased walk, ruin probability, expected duration | `content/day_10_random_walk_gamblers_ruin.py` |
| 11 | Markov chains & martingales — transition matrices, stationary distribution, optional stopping | `content/day_11_markov_martingales.py` |

## Phase 7 — Brainteasers & Betting/Game Theory (Days 12-13)

Folder: `phase7_brainteasers_games/`

| Day | Topic | File |
|-----|-------|------|
| 12 | Brainteasers — invariants, casework, symmetry, the canonical quant puzzles | `content/day_12_brainteasers.py` |
| 13 | Betting & Kelly — edge, odds, Kelly fraction, bet sizing, risk of ruin, game theory basics | `content/day_13_kelly_and_betting.py` |

## Phase 8 — Market Making (Days 14-15)

Folder: `phase8_market_making/`

| Day | Topic | File |
|-----|-------|------|
| 14 | Making markets — bid/ask, fair value, spread, adverse selection, inventory/skew | `content/day_14_making_markets.py` |
| 15 | Edge, variance & sizing — EV of a fill, edge vs variance, the market-making game strategy | `content/day_15_edge_variance_sizing.py` |
| — | **Capstone: Market-Making Game** (quote two-sided markets vs an adversarial counterparty; scored) | `capstone/` |

## Phase 9 — Options & Derivatives (Days 16-17)

Folder: `phase9_options_derivatives/`

| Day | Topic | File |
|-----|-------|------|
| 16 | Payoffs & no-arbitrage — calls/puts, payoff diagrams, put-call parity, no-arb bounds, spreads | `content/day_16_payoffs_and_parity.py` |
| 17 | Greeks & pricing intuition — delta/gamma/vega/theta, implied vol, binomial & Black-Scholes intuition | `content/day_17_greeks_and_pricing.py` |
| — | **Capstone: Options Fair-Value & Greeks Calculator** (binomial + Black-Scholes, parity checks) | `capstone/` |

## Phase 10 — Mock Interview (Day 18)

Folder: `phase10_mock_interview/`

| Day | Topic | File |
|-----|-------|------|
| 18 | Timed mixed mock — mental math + probability + EV + market-making game, scored, readiness gate | `content/day_18_mock_interview.py` |
| — | **Capstone: Full Scored Mock** (`capstone/`) |

---

## Interview-Format Coverage

| Format | Covered by |
|--------|-----------|
| Timed arithmetic screen (Optiver 80-in-8, SIG sequences) | Phase 1 + capstone |
| Probability / conditional / Bayes puzzles | Phases 3, 6, 7 |
| "Fair value of this game?" EV questions | Phases 4, 8 |
| Market-making game (quote two-sided, get adversely selected) | Phase 8 + capstone |
| Options / put-call parity / Greeks | Phase 9 + capstone |
| Kelly / bet-sizing | Phase 7 |
| Mixed timed mock + readiness | Phase 10 + capstone |

**Not covered (out of scope):** OCaml (Jane Street coding round — see `cpp/` for the
language-agnostic systems prep), and deep stochastic calculus (Itô, PDEs) — rarely
needed for the *trading* (as opposed to *quant research*) seat.

# Quant — Probability, EV, Market-Making & Mental Math

The trading-brain track. The other folders (`cpp/`, `concurrency/`, `os/`,
`networks/`) prepare you for the **systems / coding** rounds. This one prepares
you for the **quant / market-making** rounds that gate the options and
market-making firms — where the interview is probability, expected value, mental
arithmetic under a clock, market-making games, and options intuition, not C++.

**Target firms (where this track is the hard gate):** Optiver, IMC, SIG, Akuna
Capital, Five Rings, DRW, Jane Street, Jump, Citadel Securities, Flow Traders,
Wolverine, CTC, Old Mission. (Jane Street also codes in OCaml — not covered
here.)

**Language:** Python (stdlib only — `math`, `random`, `fractions`, `statistics`).
Python is used as a *check-your-answer* and *simulation* tool. The real skill is
doing these **on paper, out loud, under time pressure** — most of these questions
are asked verbally with no computer. Use the code to verify, not to solve.

## Why a separate track

An options market maker's first-round is often a **timed arithmetic test**
(Optiver's "80 questions in 8 minutes"), followed by **probability / EV puzzles**
and a **market-making game** where you quote two-sided markets on a random
variable and get adversely selected if your fair value or spread is wrong. None
of that is in the systems tracks. This folder closes that gap.

## Folder layout (same pattern as the other tracks)

```
quant/
  phase1_mental_math/
    content/               # day_NN_*.py teaching files (prose + runnable demos)
    exercises/             # exercise_day_NN.py (quiz + stubs + reference solutions)
    capstone/              # the phase project
    interview_questions.md # firm-attributed questions for this phase
  phase2_combinatorics/ ... phase10_mock_interview/
  tests/                   # pytest harness over the reference solutions
  SCHEDULE.md  PROGRESS.md
```

## The 10 phases

| Phase | Topic | Why it's tested |
|-------|-------|-----------------|
| 1 | Mental Math | Optiver/IMC timed arithmetic screen — the literal first gate |
| 2 | Combinatorics & Counting | the substrate of every probability question |
| 3 | Probability Foundations | conditional probability + Bayes are asked everywhere |
| 4 | Expected Value & Variance | "what's the fair value of this game?" is the core MM skill |
| 5 | Distributions | binomial/Poisson/normal + CLT show up in EV and options |
| 6 | Random Processes | random walk / gambler's ruin / martingales — classic quant puzzles |
| 7 | Brainteasers & Betting | logic puzzles + Kelly bet-sizing |
| 8 | Market Making | spreads, adverse selection, inventory, edge vs variance |
| 9 | Options & Derivatives | payoffs, put-call parity, Greeks, no-arb, pricing intuition |
| 10 | Mock Interview | timed mixed sets + a readiness gate |

## How to study

1. Read the `content/` day file, work every worked example on paper **first**,
   then run the file to check.
2. Do the `exercises/` under the stated time limit (they carry
   `Difficulty` + `Time limit` tags). No peeking at the reference solutions.
3. Say answers **out loud** — MM interviewers score speed and clarity, not just
   correctness.
4. Run the capstones (timed mental-math test, market-making game, options
   calculator) repeatedly until the numbers are automatic.

See `SCHEDULE.md` for the day-by-day plan and `PROGRESS.md` to track it.
```

Complements the sibling tools in `../cross_curriculum/` (`estimation_practice.py`,
`mock_interview.py`).

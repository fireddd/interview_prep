# Progress Tracker — Verbal Rehearsal (out-loud, timed, interrupted practice)

> **End-of-phase quiz:** No per-day scores are tracked in the study tracks. At each phase/week boundary, Claude quizzes me verbally on that phase's material (use `oral_quiz_runner.py --track <phase>` as the question source); weak spots are noted for review. This tracker logs *rehearsal sessions*, which are repeatable — a row per drill plus benchmark tables for the timed tools.

## Status Legend

| Symbol | Meaning |
|--------|---------|
| ⬜ | Not started |
| 🟡 | In progress |
| ✅ | Completed |
| 🔁 | Needs review |

## Design Drills (45-min HLD rounds, Claude as interviewer — rubric /20, pass ≥15 no axis <2)

| # | Drill | Target | First run | Best score | Status | Weakness to re-drill |
|---|-------|--------|-----------|-----------|--------|----------------------|
| 01 | Ride Dispatch & Geo-Matching | Uber | | | ⬜ | |
| 02 | Surge Pricing | Uber | | | ⬜ | |
| 03 | Metrics & Observability Pipeline | Databricks | | | ⬜ | |
| 04 | Lakehouse Ingestion + CDC | Databricks | | | ⬜ | |
| 05 | Rate Limiter at the Edge | General | | | ⬜ | |
| 06 | Market-Data Fan-Out | HFT (Optiver/IMC/HRT) | | | ⬜ | |
| 07 | Payments Idempotency & Ledger | Home turf (bar: ≥18/20, no axis <3) | | | ⬜ | |
| 08 | Multi-Region Failover | General/Uber/Databricks | | | ⬜ | |

## Math Sprint Benchmark (`math_sprint.py`, 80-in-8 — target ≥80%)

| Date | Questions | Minutes | Correct | Score % | Weak category | Notes |
|------|-----------|---------|---------|---------|---------------|-------|
|      |           |         |         |         |               |       |

## Oral Quiz Sessions (`oral_quiz_runner.py` — self-grade /3 per question, target ≥80%)

| Date | Track/Phase | N | Score % | Flagged for Claude | Weak spots |
|------|-------------|---|---------|--------------------|------------|
|      |             |   |         |                    |            |

## Market-Making Sessions (`market_making_game.md` protocol — dealer rubric /10, pass ≥7; .py grade A–F)

| Date | Dealer (Claude/partner/.py) | Quantity | P&L | Grade | Weakness to re-drill |
|------|-----------------------------|----------|-----|-------|----------------------|
|      |                             |          |     |       |                      |

## Machine-Coding Shot-Clock Rounds (`machine_coding_shot_clock.md` — rubric /16, pass ≥12 with running demo)

| Date | Problem | Ran at 0:90? | Score /16 | Silent >60s? | Weakness to re-drill |
|------|---------|--------------|-----------|--------------|----------------------|
|      |         |              |           |              |                      |

## Tooling status

| Item | Status | Notes |
|------|--------|-------|
| `README.md` (cadence read + adopted) | ⬜ | |
| `oral_quiz_runner.py` verified (`--self-test`) | ✅ | passes against live repo (90 files / 2674 questions at creation) |
| `math_sprint.py` verified (`--self-test`) | ✅ | |
| `market_making_game.py` verified (`--self-test`) | ✅ | |

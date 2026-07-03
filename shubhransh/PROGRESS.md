# Progress Log

Running log of what I've done. I append here and push. Newest at the top.

| Date | What I did | Next |
|------|-----------|------|
| 2026-07-04 | Set up workspace + branch `shubhransh/matching-engine`. Added matching-engine problem statement + staged build plan. Starting Stage 0 (LLD content). | Go through `lld/phase0_python_oop`; then post Stage-1 design sketch |

---

## Matching engine — stage tracker

- [ ] **Stage 0** — go through the content (`lld/phase0_python_oop`, `phase5` skim, `phase8` Day-59 playbook). Do NOT read `day_67` yet.
- [ ] **Stage 1** — design sketch (classes, interfaces, book data structures, complexity/op) → Claude reviews before coding
- [ ] **Stage 2** — implement add/cancel/match (LIMIT) + fills
- [ ] **Stage 3** — tests (partial fill, price-improvement, self-trade, empty book)
- [ ] **Stage 4** — extend: MARKET / IOC / FOK, modify, event bus
- [ ] **Stage 5** — diff against `day_67` reference
- [ ] **Stage 6** — port hot path to C++ + latency benchmark + writeup

## Notes to self
- Trades execute at the **resting (maker)** price.
- A pluggable match strategy is a **callable**, not a Strategy class (Pythonic collapse).
- Keep wall-clock out of matching logic → deterministic tests.

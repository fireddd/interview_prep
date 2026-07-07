# Recall — Phase 10: Mock Interview

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track quant/phase10_mock_interview`.

## Day 18 — The Market-Making Interview: Format, Strategy, Readiness
- Q: What are the four rounds of a real Optiver/IMC/SIG/Akuna loop, in order?
  A: (1) Arithmetic screen — online, ~8 min, ~80 questions, pure speed.
     (2) Probability / EV / brainteasers — verbal, structure out loud.
     (3) The market-making game — the signature round, they trade against you.
     (4) Options intuition (options MMs) — payoffs, parity, Greeks.

- Q: How do you win the arithmetic round vs the EV/probability round?
  A: Arithmetic is RECALL not calculation — drill reciprocals, powers of two,
     squares to 20, difference-of-squares to ≥80% (80-in-8). EV/probability
     is STRUCTURE out loud — define the sample space first, use linearity of
     expectation and complements, sanity-check the magnitude.

- Q: In the market-making game, what should you do if they keep hitting one side of your quote?
  A: Your fair value is wrong — MOVE it. If they keep lifting your ask, your
     FV is too low, so raise it. Width is your protection against adverse
     selection; update and skew as they trade. Never quote a market you
     can't defend.

- Q: What is the readiness gate — what does "ready" mean here?
  A: Arithmetic capstone ≥ 80% (80-in-8); EV/conditional-probability puzzles
     correct AND out loud; can run a market-making game keeping expected PnL
     positive against an adversarial counterparty; and (options MMs only)
     put-call parity + Greek signs automatic.

- Q: How should you sequence the MM-game answer from first quote onward?
  A: State a fair value WITH a reason; quote a spread wide enough to survive
     adverse selection but tight enough to seem confident; then TIGHTEN or
     SKEW as they trade. It's fair-value + defensible spread + update/skew on
     their trades.

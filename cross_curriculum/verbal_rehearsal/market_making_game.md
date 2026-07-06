# The Market-Making Game — Live Protocol

_Optiver, IMC, SIG, Jane Street and Akuna play this at the table. The interviewer says "make me a market on X", trades against your quote, and watches three behaviors: do you anchor on expected value, do you size your width to your uncertainty, and do you skew to manage inventory. Reading `quant/phase8_market_making` teaches the theory; this protocol makes you perform it out loud. The runnable dealer is `market_making_game.py` (same rules, solo drilling)._

## Two ways to run it

1. **With Claude or a partner as dealer** — the full experience: you must speak every quote, justify it when challenged, and think while talking. Use the script below.
2. **Solo with the dealer program** — `python market_making_game.py [--seed N]`. Still say every quote out loud before typing it; the point is the speaking, not the typing.

---

## Dealer script (for Claude or a human partner)

> **If you are Claude running this session:** you are the dealer. Follow the phases below verbatim. Privately choose the true value FIRST and never change it. Keep a written round log (round, quote, trade, running position, running cash). Be brisk and a little adversarial — real dealers at these firms trade fast and needle the candidate. Never reveal the true value until settlement.

### Phase 0 — Setup (dealer, silently)

- Pick a quantity and fix its **true value V** before the first quote. Good picks:
  - a hidden random draw you commit to ("sum of 6 dice I just rolled"),
  - a checkable fact (countries in Africa = 54, piano keys = 88, bones in the adult body = 206),
  - something personal-but-boundable ("my commute in minutes").
- Decide **toxicity**: in roughly 60% of rounds you trade *informed* (against a mispriced quote only); otherwise you trade *noise* (random side) or pass.
- Plan two **clues** (rounds ~3 and ~7) that halve the plausible range and never contradict V, and one **inventory shock** (round ~5): "a client just left you long 3 lots at mid."

### Phase 1 — Opening quote

Say: *"Make me a market on X. Two-sided, and tell me your size."*

Candidate must state: **bid, ask, size** — out loud, e.g. *"I'm 42 bid at 48, 1 up."*

Immediately push once:
- *"Where's your fair value, and why is your market that wide?"*
  (Strong: names an EV/prior anchor and explicitly links width to uncertainty. Weak: quotes numbers with no anchor, or a width pulled from nowhere.)

### Phase 2 — Trading rounds (8–12 rounds)

Each round: candidate re-quotes out loud, dealer responds with exactly one of:

| Dealer action | When | What it tests |
|---|---|---|
| **Lift the offer** ("I buy at your 48") | informed round and ask < V, or noise round | Does the candidate re-mark fair value UP after being lifted? |
| **Hit the bid** ("I sell at your 42") | informed round and bid > V, or noise round | Symmetric: re-mark DOWN? |
| **Pass** ("no trade") | quote straddles V on an informed round | Does the candidate read a pass as "I'm roughly right" and tighten? |
| **Clue** | rounds ~3 and ~7 | Quote should tighten and re-center immediately |
| **Inventory shock** | round ~5 | Quotes should skew (long → shade both prices down) |

Scripted needles — use at least three during the session:
1. After lifting twice in a row: *"I keep buying from you. What does that tell you?"* (one-sided flow = you're marked too low; re-center up, maybe widen)
2. After a very wide quote: *"That's a 20-wide market. Would you trade with someone quoting that? Tighten it or tell me why not."*
3. After a very tight quote early: *"You're 2-wide on something you know nothing about. What's your edge per trade versus your chance of being picked off?"*
4. When the candidate is long 4+: *"You're long. Your quotes haven't moved. Why not?"*
5. Mid-game: *"Are you making money right now? What's your P&L if the true value is at your fair?"* (they should be able to track cash + inventory × fair, roughly, out loud)
6. Before the last round: *"Last round. You're carrying inventory. What do you want to happen and how do you price for it?"* (aggressive skew to flatten into settlement)

### Phase 3 — Settlement and debrief

Reveal V. Settle: **P&L = cash ± (inventory × V)**. Walk through the log round by round: where fair value should have moved, which trades were pick-offs, whether skew showed up when inventory built.

---

## Scoring rubric (dealer grades 0–2 each, /10)

| Axis | 0 | 1 | 2 |
|---|---|---|---|
| **Fair-value anchoring** | quotes with no stated anchor | anchor stated once, then drifts | every quote traceable to a fair + reasoning |
| **Updating on trades** | ignores fills and passes | updates on fills only | treats fills, passes, AND one-sided flow as information |
| **Width discipline** | width constant regardless of information | tightens after clues only | width visibly tracks uncertainty and flow toxicity |
| **Inventory management** | position ignored, breaches ±5 | skews late or timidly | skews promptly, flattens into settlement |
| **P&L / talk-through** | can't state position or P&L when asked | knows position, fuzzy on P&L | tracks both out loud, explains edge-vs-variance |

**Pass bar: 7/10 with no zero.** The `.py` dealer compresses this to a 5-mark A–F grade (P&L, pick-off rate ≤ toxicity, tightening after clues, no inventory breach) — same behaviors, coarser instrument.

## Candidate habits to build (from `quant/phase8_market_making/interview_questions.md`)

- Center on EV, quote width proportional to uncertainty, **skew** to manage inventory.
- A fill is information; a lifted offer means your fair is probably too low.
- The business is a small repeated edge — never one hero trade. If you're asked "you had edge and lost money today", the answer is *variance and N*.

## Session logging

Log every session (date, quantity, P&L, grade, one written weakness) in `PROGRESS.md`. Rerun the same weakness next session — the drill only compounds if the debrief feeds the next round.

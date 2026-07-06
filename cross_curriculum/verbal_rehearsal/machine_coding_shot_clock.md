# Machine-Coding Shot Clock — the 90-Minute Live Protocol

_The machine-coding round (Flipkart, PhonePe, Razorpay, CRED, Uber India, Zomato...) is a 90–120 minute live build with an interviewer watching and interrupting. The full playbook — what the round is, the evaluation rubric, the recommended submission shape — lives in [`lld/phase8_machine_coding/content/day_59_machine_coding_playbook.py`](../../lld/phase8_machine_coding/content/day_59_machine_coding_playbook.py). This file adds the piece the playbook can't give you silently: the **shot clock** and the **narration discipline**. Solving day 60–67 problems untimed and unwatched is practice for a different sport._

## How to run a shot-clock round

1. Pick a problem you have NOT solved recently — `lld/phase8_machine_coding/content/` days 60–67 and 82–83 are the bank, or ask Claude to issue a fresh prompt in the same style.
2. Start a visible 90-minute timer. **Phase boundaries are hard** — when the clock says move, you move, mid-thought if necessary. Real rounds do not wait for you to finish being thorough.
3. Narrate out loud the whole time (rules below). If practicing with Claude, keep a session open and speak/type your narration; ask Claude to interrupt like an interviewer (see "Interviewer interrupts").
4. Stop at 90:00 exactly. Run the self-review rubric before reading any solution.

## The shot clock

| Clock | Phase | What must exist at the boundary |
|---|---|---|
| 0:00–0:10 | **PARSE + CLARIFY** | Requirements restated out loud; 3–5 clarifying questions asked; explicit IN/OUT scope list; the extension axis you *predict* the interviewer will pull ("they'll add a second coupon type / payment method") named out loud |
| 0:10–0:20 | **DESIGN** | Entities, services, and strategy seams sketched (paper or comments); state transitions named; NO implementation code yet |
| 0:20–0:60 | **CORE BUILD** | Happy path runs end-to-end. Working demo first — a `main()` that exercises the core flow beats untested completeness (rubric item #1 in the day 59 playbook) |
| 0:60–0:75 | **TESTS + EDGES** | Demo/asserts for 3–5 edge cases: duplicate request, insufficient balance/stock, invalid state transition, empty input. Name the un-handled ones out loud |
| 0:75–0:90 | **EXTENSION + POLISH** | Implement the predicted extension (or the one Claude issues at 0:75); final full run; 60-second spoken walkthrough of the design |

**Checkpoint rule:** the code must RUN cleanly at 0:60, 0:75 and 0:90. A run failure at a checkpoint costs a rubric point — compilation/runtime failure at the end is how strong candidates fail this round.

## Narration requirements (this is the drill)

You are being scored on communication as much as code. Out loud, always:

- **Announce phase transitions**: "Happy path is running; moving to edge cases."
- **Speak trade-offs at decision points**: "I'm using a dict keyed by order-id rather than a list — O(1) idempotency check, and the interviewer will probably ask about duplicates."
- **Name what you're skipping and why**: "I'm not handling concurrent access; single-threaded is in scope per my clarification, and I'd add a per-wallet lock if asked." Silent omissions read as ignorance; spoken omissions read as judgment.
- **Think aloud while debugging**: state the symptom, your hypothesis, and the one-line experiment — never go quiet for more than ~60 seconds. Silence under pressure is the most common feedback failure in this round.
- **Do the 60-second close**: entities → services → seams → what you'd do with one more hour.

## Interviewer interrupts (for Claude, when co-running)

If you are Claude running this round: issue the prompt, then interrupt at roughly these marks —
- **0:15** — challenge one design choice: "Why a Strategy here and not an if/else? What's the extension axis?"
- **0:40** — mid-build probe: "What happens if the same request arrives twice?" (idempotency)
- **0:60** — demand a run: "Run it. Show me the happy path."
- **0:75** — issue a live extension in the day-59 style: a new coupon/payment/vehicle type, "make it thread-safe", or a new pricing rule. It must be addable without editing existing classes if their design was right.
- **0:90** — stop them mid-keystroke if needed; ask for the 60-second close.

Grade against the day-59 rubric (working demo → SRP → OCP → edge cases → cleanliness → patterns-without-overengineering) plus the narration axes below.

## Post-round self-review rubric (score 0–2 each, /16)

| # | Axis | 2 looks like |
|---|---|---|
| 1 | Working demo at 0:90 | full happy path + extension runs, exit 0 |
| 2 | Phase discipline | no phase overran by more than ~5 min |
| 3 | Clarify quality | questions changed the design (not ritual questions) |
| 4 | SRP / class design | entities, services, strategies separated |
| 5 | OCP at the extension | extension added without editing existing classes |
| 6 | Edge cases | 3+ handled in code, rest named out loud |
| 7 | Narration | no silent stretch > 60s; trade-offs spoken at decisions |
| 8 | The close | crisp 60-second walkthrough without rambling |

**Pass bar: 12/16 with a 2 on axis 1** (a non-running demo caps the round regardless of everything else). Log the score and one written weakness in `PROGRESS.md`; the next round starts by re-drilling that weakness.

## Cadence

One shot-clock round per weekend once phase 8 content is done is enough — the value is in full-fidelity reps, not volume. Alternate problem archetypes (stateful wallet/ledger → matching/allocation → rule engine) so the design-phase muscle generalizes.

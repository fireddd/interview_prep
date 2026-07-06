# Firm Notes — Uber (Senior/Staff SWE Loop)

_Loop-shape notes are representative of publicly known patterns as of drafting;
`[VERIFY: re-check loop format against recent candidate reports ~1 month before
any actual Uber process — formats drift.]`_

## Loop shape (senior 5A / staff 6+)

Typical onsite: 1× DSA/coding, 1–2× system design (staff: architecture at
org-scope), 1× **dedicated behavioral round** (often called the "leadership /
collaboration" or hiring-manager round), plus behavioral threads woven into
every technical round's opening and closing. Uber is known for scoring
behavioral evidence against its cultural values and for **level calibration
happening substantially in the behavioral round** — identical technical
performance lands senior or staff depending on the scope evidence given there.

## Their axes (and the mapped stories)

Uber's stated values cluster into behavioral axes interviewers actually probe:

| Uber axis | What they probe | Primary story | Backup |
|-----------|-----------------|---------------|--------|
| **Go get it** (ownership, bias to action) | Did you own outcomes beyond your lane? | 01 SDK | 04 RBAC (self-defined task) |
| **Trip-obsessed / customer** | Did the user/merchant shape your decisions? | 01 SDK (merchant-developer ergonomics) | 06 browser agent (eval = user success) |
| **Build with heart / One Uber** (collaboration) | Cross-team behavior under friction | 02 DR drill | 10 mentorship |
| **See the forest and the trees** (judgment, altitude) | Trade-offs priced, blast radius named | 05 Actions Hub | 03 Epoch ordering-by-risk |
| **Bet big / innovate** | 0→1 under ambiguity | 06 browser agent | — |
| **Do the right thing** (integrity, safety) | Risk you refused, correctness under pressure | 07 MS (controls) | 03 (double-run analysis) |
| Conflict/feedback (always probed) | Real disagreement + commit | 08 `[FILL]` | 07 desk-vs-VC |
| Failure (always probed) | Accurate self-model + mechanism | 09 `[FILL]` | — |

## Why your profile lands here

- Uber runs one of the world's largest **payments/money movement platforms**
  — the PhonePe stories are near-domain: merchant integrations, reconciliation,
  kill switches, DR for money-touching services. Say "merchant" and "money
  correctness" and you're speaking their fintech org's language.
- Marketplace + dynamic pricing gives the **quant thread** unusual relevance
  for a big-tech loop (matching, incentives, economics degree).
- Their AI-agent/platform investments make the Zamp stories current.

**The turn sentence** (for tell-me-about-yourself beat 4): `[FILL: write 1–2
true sentences — e.g., targeting Uber's payments/fintech or marketplace
platform org, naming a system of theirs you've actually studied. Do the
research near application time; a stale reference is worse than none.]`

## Round-by-round story allocation (avoid double-spending)

A loop hears you as one conversation. Default allocation:

- **Hiring-manager/behavioral round**: 01 (scope) + 08 (conflict) + 09
  (failure) — the three they must hear.
- **System-design round openers/closers**: 02 (DR/reliability) and 03
  (migration) — these double as design-credibility evidence; letting the
  design interviewer pull them beats spending them in the behavioral round.
- **Coding round chatter**: career pitch + 11 (gap) only.
- 05/06 float: deploy where the interviewer's own team suggests (agents/
  platform → 05, 06; infra → 03).

## Uber-specific prep notes

- Expect **"tell me about a time you used data to make a decision"** — Uber
  asks it constantly. Map: 05 (the pre-committed migration metric) or 03
  (inventory/blast-radius analysis). Have a real number in the answer.
- Expect **"biggest technical challenge"** as an opener in technical rounds —
  it's a behavioral question wearing a technical coat; answer with 03 or 06
  told at decision altitude.
- Staff-leaning probes: "how did you change how other teams worked?" (03
  standards, 10 contract) and "what did you deliberately NOT escalate/own?"
  (know your line).
- They probe **velocity** ("move fast" evidence). The gap year needs its
  aimed-and-productive framing tight (story 11) — Uber culture is allergic to
  drift; the matching-engine artifact is your proof of pace.

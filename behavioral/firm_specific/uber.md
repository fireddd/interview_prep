# Firm Notes — Uber (Senior/Staff SWE Loop)

_Loop-shape notes are representative of publicly known patterns as of drafting;
`[VERIFY: re-check loop format ~1 month before your process — formats drift.]`_

## Loop shape (senior 5A / staff 6+)

Typical onsite: 1× DSA/coding, 1–2× system design (staff: architecture at
org-scope), 1× **dedicated behavioral round** (often called the "leadership /
collaboration" or hiring-manager round), plus behavioral threads woven into
every technical round's opening and closing. Uber is known for scoring
behavioral evidence against its cultural values and for **level calibration
happening substantially in the behavioral round** — identical technical
performance lands senior or staff depending on the scope evidence given there.

## Their axes (and how to answer each)

Uber's stated values cluster into behavioral axes interviewers actually probe.
For each, bring one story of the described shape; the aligned Amazon Leadership
Principle (see `../amazon_leadership_principles.md`) tells you what "good" looks
like since Uber's rubric is Amazon-derived.

| Uber axis | What they probe | Kind of story that answers it | Closest LP |
|-----------|-----------------|-------------------------------|------------|
| **Go get it** (ownership, bias to action) | Did you own outcomes beyond your lane? | You took on a problem no one assigned you, or drove an ambiguous outcome without waiting for permission | Ownership; Bias for Action |
| **Trip-obsessed / customer** | Did the user/merchant shape your decisions? | A decision that cost you time/effort/a metric *for* a real user, backed by feedback or data | Customer Obsession |
| **Build with heart / One Uber** (collaboration) | Cross-team behavior under friction | You resolved friction across teams, or subordinated local wins to a company outcome | Earn Trust; Ownership |
| **See the forest and the trees** (judgment, altitude) | Trade-offs priced, blast radius named | A decision where you named the trade-offs and the blast radius, then chose deliberately | Are Right, A Lot; Dive Deep |
| **Bet big / innovate** | 0→1 under ambiguity | You built something new or set a vision beyond the immediate ask and got buy-in | Think Big; Invent and Simplify |
| **Do the right thing** (integrity, safety) | Risk you refused, correctness under pressure | You refused a shortcut, caught a correctness/safety risk, or held the standard under deadline pressure | Insist on Highest Standards; Broad Responsibility |
| Conflict/feedback (always probed) | Real disagreement + commit | You disagreed (ideally with someone senior), argued with data, then committed fully | Have Backbone; Earn Trust |
| Failure (always probed) | Accurate self-model + mechanism | A genuine failure you owned, with the specific mechanism you changed afterward | Earn Trust; Learn and Be Curious |

## How to position for Uber

- Uber runs one of the world's largest **payments/money-movement platforms**
  and a **real-time marketplace** with dynamic pricing. Stories that touch money
  correctness, reconciliation, kill switches, DR for money-touching services, or
  matching/incentive/economics reasoning are near-domain — lead with them if you
  have them, and speak in their vocabulary ("merchant," "money correctness,"
  "matching").
- Their AI-agent and platform investments make agent/platform-building stories
  current.
- **The turn sentence** (for tell-me-about-yourself, closing beat): write 1–2
  true sentences naming the Uber org you're targeting (payments/fintech,
  marketplace platform, AI platform) and a system of theirs you've actually
  studied. Do the research near application time — a stale reference is worse
  than none.

## Round-by-round allocation (avoid double-spending)

A loop hears you as one conversation. Don't tell the same story twice; spread
your strongest stories so each round gets fresh evidence.

- **Hiring-manager/behavioral round**: your scope story + your conflict story +
  your failure story — the three they must hear.
- **System-design round openers/closers**: reliability/DR and migration stories
  double as design-credibility evidence; let the design interviewer pull them
  rather than spending them in the behavioral round.
- **Coding round chatter**: career pitch and any gap/transition framing only.
- Float your remaining stories (agents/platform, infra) to wherever the
  interviewer's own team makes them most relevant.

## Uber-specific prep notes

- Expect **"tell me about a time you used data to make a decision"** — Uber asks
  it constantly. Have a story with a real number and a decision the number
  drove.
- Expect **"biggest technical challenge"** as an opener in technical rounds —
  it's a behavioral question wearing a technical coat; answer at decision
  altitude, not implementation detail.
- Staff-leaning probes: "how did you change how other teams worked?" (standards,
  contracts, mentorship) and "what did you deliberately NOT escalate/own?" (know
  your line — owning everything reads as poor judgment at staff).
- They probe **velocity** ("move fast" evidence). Uber culture is allergic to
  drift; if you have a gap or slow stretch, frame it as aimed and productive
  with a concrete artifact as proof of pace.

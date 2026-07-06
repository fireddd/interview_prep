# Firm Notes — Stripe (Senior SWE Loop)

_Loop-shape notes representative as of drafting; `[VERIFY: re-check loop format
~1 month before your process — formats drift.]`_

## Loop shape

Recruiter → technical phone screen (own IDE / CoderPad) → onsite of roughly five
rounds `[VERIFY: exact round count and mix]`. Stripe's loop is deliberately
**un-LeetCode**: a **Bug Bash** (debug an unfamiliar real codebase, fix failing
tests — narrate what you ruled out, show systematic method over cleverness), an
**Integration round** (integrate a real Stripe-shaped API — handle errors and
edge cases *before* the happy path), a **practical coding** round on your own
machine with tests (parse payment events, idempotent retries, pagination, a rate
limiter), a dedicated **API design round** (idempotency keys, resource modeling,
versioning, pagination, error semantics), a **System design** round centered on
payments *correctness*, a **Behavioral** round, and — Stripe being writing-heavy
— often a **writing exercise** `[VERIFY: whether writing is in your loop]`. The
throughline everywhere: correctness before performance, failure modes before the
happy path.

## Their axes (and how to answer each)

For each axis, bring one story of the described shape; the aligned Amazon
Leadership Principle (see `../amazon_leadership_principles.md`) tells you what
"good" looks like, since most tech behavioral rubrics are Amazon-derived.

| Stripe axis | What they probe | Kind of story that answers it | Closest LP |
|-------------|-----------------|-------------------------------|------------|
| **Developer experience** | You build for the engineer on the other side of the API | An SDK/API surface where you optimized the caller's experience, not your own | Customer Obsession |
| **Correctness / rigor** | Failure modes before happy paths | A system where you designed for exactly-once, dedup, or reconciliation before shipping | Insist on Highest Standards |
| **Users** | Real user/merchant impact drove the call | A decision anchored in user success or an incident's blast radius, not the tech you liked | Customer Obsession |
| **Dive deep** | Systematic debugging, evidence over guessing | A gnarly bug you isolated by ruling things out methodically | Dive Deep |
| **Low-ego / trust** | Collaboration, credit, admitting limits | A call you couldn't fully validate — what you shipped anyway and how you de-risked it | Earn Trust |
| Ownership (always) | Outcomes over lanes | You drove a payments/reliability problem end-to-end past your title | Ownership |
| Failure / conflict (always) | Same as everywhere | A genuine owned failure + a disagreement you argued then committed to | Earn Trust; Have Backbone |

## How to position for Stripe

- **Payments is your home turf** — this is the rare loop where your background *is*
  the job. Lead with the **payments-SDK ownership** story and the **DR-drill**
  story; both speak idempotency, correctness, and failure modes in Stripe's own
  vocabulary.
- **"Why Stripe" writes itself** — payments infrastructure is what you already do.
  Say it plainly; don't dress it up.
- The **template-management** and **SDK contributor mentorship** stories map to
  developer-experience and API-craft axes — use them in the API design round as
  proof you think about the caller.
- **The turn sentence**: near application time, write 1–2 true sentences on a
  Stripe correctness primitive you can discuss for five minutes (idempotency
  keys, exactly-once semantics, ledger/reconciliation). Pick ONE you can go deep
  on.

## Round-by-round allocation

- **Behavioral round**: DR-drill (correctness + a call you couldn't fully
  validate) + a genuine failure + a disagreement.
- **API design round**: SDK-ownership and template-management stories as
  credibility anchors — talk idempotency keys, versioning, pagination unprompted.
- **System design**: payments-correctness framing — idempotency, dedup, ledgers,
  reconciliation, PCI. Lead with failure modes.
- **Bug Bash / practical coding**: no story needed — show method: state what you
  ruled out and why, out loud.

## Stripe-specific prep notes

- **Narrate your reasoning** everywhere — Stripe grades visible thinking, not just
  the landed answer. In Bug Bash especially, the ruled-out hypotheses *are* the
  signal.
- Expect **"tell me about a decision you couldn't fully validate"** — have a real
  one where you de-risked instead of pretending certainty; the DR drill fits.
- **Idempotency will come up in more than one round** — the API round for sure,
  likely coding and system design too. Have a crisp mental model of keys,
  retries, and dedup you can redraw on a whiteboard.
- If a **writing exercise** appears, treat it as a real signal, not a formality —
  clear, structured prose is a Stripe engineering value `[VERIFY: writing round
  format at process time]`.

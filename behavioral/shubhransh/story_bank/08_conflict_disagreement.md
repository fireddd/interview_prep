# Story 08 — Conflict / Disagreement (Earn Trust, Have Backbone, Disagree and Commit, Ownership, Think Big, Deliver Results)

> **Two incidents in this file.** (1) **Primary — peer + tech-lead** disagreement
> on the accounting DB schema / Flox (below). (2) **Manager disagreement** — the
> SDK open-sourcing push (jump to *SECOND INCIDENT*), use this one whenever the
> prompt specifically asks for a disagreement with your *manager*.

---

## PRIMARY INCIDENT — accounting DB-schema / Flox (peer + tech lead)

> **Hook (one line):** "I disagreed with a teammate on the DB schema for
> accounting events at PhonePe's Partner service — he wanted the schema designed
> around Flox, our central accounting-event orchestrator; mine deliberately
> didn't. It mattered because a committed business timeline — turning on payouts
> to 200+ partner-referred merchants — rode on which way we went. We shipped
> without Flox and revisited later; the merchants are transacting today, and the
> thing I'd do differently is pull the Flox owners into the design phase, not the
> decision phase."

**Status**: DRAFTED from real facts (source_facts STORY 08 + Extra reusable
material). The distinct *manager* disagreement is now captured as the SECOND
INCIDENT below (SDK open-sourcing) — use it for the "disagreement with your
manager" prompt.

---

## Why this incident works

It clears every trap the category is built to catch:

1. **Not a fake conflict** — the other side had a genuinely good argument and it
   cost real time to resolve; nobody just "saw my data and agreed."
2. **Not a proxy villain** — the teammate was right in the long run (Flox *is*
   where accounting events should live), and I say so out loud.
3. **Real stakes** — a committed business timeline and live merchant payouts, not
   a style preference.
4. **A resolution with a cost** — we deferred the "correct" architecture on
   purpose, and I own that the timeline still slipped partly because I ran the
   alignment too late.

---

## STAR

### Situation

At PhonePe I designed and implemented the accounting integration at the Partner
service — this is what lets us pay out to merchants that partners referred to us.
Part of that was the DB schema for accounting events. Flox is our central system
that orchestrates accounting events across PhonePe; the direction of travel is
that every accounting-event producer eventually integrates with Flox.

The stakes: we had a committed business timeline to start payouts to
partner-referred merchants. Get the schema wrong and either we miss the timeline,
or we ship something we have to rip out under live money movement later. Today
that construct has 200+ partners transacting through it, so the schema I chose is
the one that's been carrying real settlement volume.

### Task — both positions, fairly

**My teammate's position (the steelman):** design the accounting-event schema
*around Flox* from day one. Flox is the strategic home for accounting events —
building the Partner schema to Flox's model means we never do a migration, we get
Flox's orchestration, consistency and replay guarantees for free, and we don't
create yet another bespoke accounting path that someone has to reconcile later.
On a pure architecture axis, he was right, and I'd summarize his case exactly that
way to his face.

**My position:** don't incorporate Flox in the accounting schema *now*. Flox was
nascent — at that point only one service was a client of it. To integrate, Flox
would have to learn our whole world: the partner construct, Athena, and EDC. That
was real net-new understanding on their side, and they had no bandwidth that
quarter. My read was that designing around a system that couldn't actually
integrate on our timeline was buying an architectural ideal at the price of the
business commitment.

### Action — the beats

1. **Steelman on record.** I didn't argue this one-on-one to a stalemate. I
   convened the people who actually owned the constraint: the Flox owners, our
   tech lead, and my manager. I put the teammate's Flox-first design on the table
   as a real option, not a strawman — the whole point of getting Flox in the room
   was to test whether his version was feasible, honestly.

2. **Move from opinions to evidence.** In that room the decision made itself on
   facts, not seniority: Flox integration would take too long *this quarter*
   because Flox had to first absorb the partner construct + Athena + EDC, and the
   Flox team confirmed they had no bandwidth to do that learning inside our
   window. That converted "which design is prettier" into "which design ships the
   payouts on time" — and only one did.

3. **The resolution mechanism.** We aligned on a phased call: ship the accounting
   schema **without Flox now**, and **revisit it later** once those accounting
   categories are ready to integrate with Flox. That let us hit the committed
   business timeline and start partner payouts.

4. **Disagree-and-commit.** This cuts both directions and that's what makes it a
   real conflict story. My teammate committed to shipping the non-Flox schema even
   though it wasn't the architecture he wanted. And I committed to the principle
   *behind* his objection — the schema was left with a clean seam so the later
   Flox migration is a revisit, not a rewrite. I didn't "win" and forget his
   point; I built for it.

**The tech-lead variant (same incident, folded in):** the accounting timeline
also slipped partly because Flox was coming in as a *separate* task and our tech
lead was adamant about incorporating it, while the TL's own manager and the
business were pushing to ship ASAP. So the disagreement wasn't only peer-to-peer —
it was a genuine split between "do it right with Flox" and "hit the date." I
resolved it the same way: got all the stakeholders — Flox owners, TL, TL's
manager, business — in one room and aligned everyone on the concrete steps and
the expectations, rather than letting it ping-pong across threads.

### Result

- We shipped the accounting schema without Flox on the committed timeline and
  turned on payouts; **200+ partners are transacting** through that construct now.
- The relationship held — we made the call *with* the Flox owners and the
  teammate, not around them, so nobody was overruled by fiat.
- What the teammate was right about: Flox *is* the correct long-term home, and the
  plan explicitly preserves the revisit path to get there.

### Honest retro

I ran the alignment at *decision* time. I should have pulled the Flox folks into
the **solutioning/discussion phase itself** — if they'd been in the design from
the start, I'd have had more confidence in the schema earlier and the accounting
timeline probably wouldn't have slipped the way it did. My reflex now is to bring
dependency owners into solutioning up front as a norm, not to loop them in once
two engineers are already dug in on opposite designs.

---

# SECOND INCIDENT — Disagreeing with my manager: open-sourcing the PG SDK (Have Backbone; Disagree and Commit, Ownership, Think Big)

> **Use this one when the prompt specifically says "a disagreement with your
> *manager*."** Different axis from the Flox story: there it was a peer/tech-lead
> architecture split; here I took a stand *against my own manager's* preferred
> path and did the legwork to prove the harder one out.

> **Hook (one line):** "When we were releasing PhonePe's PG Java SDK, my manager
> wanted it shipped ASAP through our existing internal cloud repo and wasn't keen
> on open-sourcing it. I disagreed — I believed a public SDK was worth far more to
> the developer community and as a channel to promote PhonePe PG — so I didn't
> just argue it; I did the legwork: got AppSec approval, worked with architecture
> to stand up the public GitHub repo, cleared every approval, and published it.
> It's live at github.com/PhonePe/phonepe-pg-sdk-java."

## STAR (short)

**Situation.** I owned PhonePe's PG SDK offerings and had designed and built the
Java SDK. As we moved to release it, my manager's call was to ship it fast through
the existing *internal* cloud repo and not spend cycles open-sourcing it — the
internal path was quicker and lower-friction, and there was delivery pressure.

**Task.** I disagreed with that trade. My read: a payment-gateway SDK that lives
only in an internal repo reaches almost no one, whereas a public, open-sourced SDK
gets wider developer-community awareness and becomes an actual channel to promote
PhonePe PG to developers integrating payments. The point of an SDK is adoption, and
adoption lives where developers already are — public GitHub.

**Action.** Rather than relitigate it in the abstract, I made the harder path
cheap for my manager to say yes to by doing the work myself. I took the open-source
route end to end: secured **AppSec approval**, worked with **architecture to stand
up the public GitHub repo**, and chased down every remaining approval so there was
no open risk or loose end for anyone to object to. Then I **published it**.

**Result.** The Java SDK went out publicly as **github.com/PhonePe/phonepe-pg-sdk-java**
— disagreed with my manager on the channel, committed to delivering it without
letting it slip the release, and shipped it the way that maximizes developer reach.
It's now the public front door for integrating PhonePe PG.

## Follow-up probes (with answers)

1. *"How did you push back without it becoming a standoff?"* — I didn't make it a
   debate about who was right; I made it about de-risking the option my manager was
   worried about. His concerns were speed and exposure, so I removed both: I owned
   the AppSec and architecture legwork personally so open-sourcing didn't cost the
   team time, and I got a formal security sign-off so "public" wasn't a risk. Once
   the objection had no teeth, the better channel was an easy yes.

2. *"What if AppSec had said no, or your manager had held firm?"* — Then I'd have
   committed to the internal-repo release without dragging my feet — the SDK
   shipping mattered more than my preferred channel. My stand was strong but not
   stubborn: I was willing to be overruled by a real constraint like a security
   veto. It just turned out the constraint didn't exist once I actually chased it.

3. *"Why did this matter enough to disagree with your manager over it?"* — Because
   an SDK's whole value is adoption, and I was thinking bigger than this one
   release: a public SDK compounds — every developer who finds it is a potential
   PhonePe PG integration, and it signals we build in the open. That long-term
   developer-reach upside was worth spending my own effort and a bit of
   disagreement capital on.

## 2-minute compression (one line)
Manager wanted the PG SDK shipped fast via the internal cloud repo and wasn't keen
to open-source it; I disagreed on developer-reach grounds, did the legwork myself —
AppSec approval, architecture stood up the public repo, all approvals cleared — and
published it at github.com/PhonePe/phonepe-pg-sdk-java. (Have Backbone; Disagree and
Commit + Ownership + Think Big.)

---

## Metrics to verify
- [x] Facts of the incident: Partner-service accounting-event schema; teammate
      wanted Flox-first, I didn't; convened Flox owners + TL + manager.
- [x] The other party's argument: Flox is the strategic home for accounting
      events — checkable, it's why we kept the revisit path.
- [x] What shipped: non-Flox schema, on timeline; **200+ partners transacting**.
- [x] A *distinct manager-specific* disagreement — RESOLVED: the SDK
      open-sourcing push (SECOND INCIDENT above). Manager wanted internal-repo
      ASAP; I pushed to open-source, did the AppSec + architecture legwork, and
      published github.com/PhonePe/phonepe-pg-sdk-java.

## Follow-up probes (3 levels deep — with answers)

**Thread A — fairness:**
1. *"What was their strongest argument?"* — That Flox is where accounting events
   are *supposed* to live, so building to it now means never doing a migration and
   getting orchestration/replay for free. On architecture alone he was correct.
2. *"Knowing the outcome, what were they right about?"* — All of it, long-term.
   That's why the schema was deliberately left with a clean seam for the Flox
   revisit. He was right about the destination; I was right about the timing.
3. *"What does that person say about you if I ask them?"* — That I took his design
   seriously enough to put it in front of the Flox owners to test it for real, and
   that when we deferred it I built the schema so his version stays reachable.

**Thread B — behavior under tension:**
1. *"Did it get uncomfortable?"* — Yes — the tech lead was adamant on Flox while
   the business was pushing to ship, so it wasn't a tidy peer chat; it was a real
   split with a date on it.
2. *"What did YOU do that made it worse before it got better?"* — I let it run as
   a design debate too long before convening the people who owned the actual
   constraint. Getting Flox's bandwidth reality into the room earlier would have
   short-circuited a lot of the back-and-forth.
3. *"Why didn't you just escalate on day one?"* — Because I wanted the Flox owners
   to genuinely assess the teammate's design first; escalating before I could put
   a fair, tested picture in front of my manager would've been asking someone to
   referee an argument instead of decide on facts.

**Thread C — the pattern:**
1. *"Tell me about another disagreement."* — The Universal accounting-events API
   at Hermes: mid-build I found expressbuy and subscription flows have multiple
   settlements per single transaction, which the current system didn't support, so
   I had to push back on the "one simple contract" framing and expose it at the
   DAO layer — looping in the PG/container/subscription product owners on
   correctness. Same lesson: involve the owners in solutioning up front.
2. *"When do you disagree-and-commit vs keep pushing?"* — I keep pushing while the
   disagreement is about facts we can still get (here: can Flox actually integrate
   this quarter?). Once the facts are in and a decision-owner has weighed the
   trade, I commit — and I commit *for real*, meaning I build to preserve the
   other person's concern, like leaving the Flox seam.
3. *"A time you committed to a decision you disagreed with and it FAILED?"* —
   `[FILL — no clean instance on record where the committed-against decision then
   failed; the honest answer is the Flox deferral succeeded on the business axis
   and the retro is that I ran alignment too late, not that the call was wrong.]`

## Question categories this story answers
- Disagreement with peer / manager / another team
- Disagree-and-commit
- Influencing when you're not the decision-owner
- Receiving pushback / being overruled
- (HFT variant) "how do you handle being wrong" — here: right on timing, my
  teammate right on destination, and I built for his destination anyway.

## Amazon LP mapping
- **Earn Trust** — resolved it *with* the Flox owners and the teammate in the
  room, not around them; preserved the relationship and the revisit path.
- **Have Backbone; Disagree and Commit** — held a stand against a more senior
  tech lead's Flox-first push on timeline grounds, then committed fully to shipping
  and to preserving his architectural concern.
- **Deliver Results** — hit the committed business timeline; 200+ partners
  transacting through the schema I chose.
- **Bias for Action** (secondary) — chose the shippable path over the ideal one
  under a real deadline, with a deliberate plan to revisit.

## 2-minute spoken compression (outline)
1. Stakes + the two positions, both fairly — Flox-first vs ship-now (30s)
2. The steelman + the evidence move: convened Flox owners/TL/manager, Flox had no
   bandwidth to learn partner construct + Athena + EDC that quarter (40s)
3. Resolution + commit: ship without Flox, revisit later, seam left clean (30s)
4. Outcome + what he was right about: on timeline, 200+ partners; he was right
   about the destination, retro = involve owners in solutioning up front (20s)

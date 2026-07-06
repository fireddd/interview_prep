# Story 11 — The Career Gap (Mar 2026 → Interview Day)

**Amazon LPs:** Learn & Be Curious (primary), Ownership. Also serves the
why-leave / why-now question (see `probes/why_leave_why_us.md`).

> **Hook (one line):** "My role at Zamp was cut in the March 2026 layoffs — the
> company hit financial trouble — and instead of taking the next role immediately
> I made a deliberate call to spend the time deep-skilling on systems — building
> the fundamentals at implementation depth and a C++ matching engine from scratch
> — so I'm in this chair with more capability than I've ever had, not less."

**This is not optional.** By a ~mid-2027 loop the gap is over a year and every
interviewer and recruiter screen will ask. The question is a gift IF the answer
is reflexive, specific, and unembarrassed — and a slow bleed if you compose it
live. Rehearse it to reflex.

---

## The frame (get this right and the rest follows)

**Honest core.** Zamp hit financial trouble in early 2026 — leadership including
my EM and the GTM lead had already left — and my role was cut in the March
layoffs. Rather than jumping straight into the next role, I made a deliberate call. I'd
spent years shipping across quant, payments, and AI, and there was a specific
set of deep systems skills — the kind you can't build in evening hours around a
delivery schedule — that I wanted before my next role, because I wanted the next
role to be a different *class* of role.

**The two planks (specific, checkable, in priority order):**

1. **Systems depth, done properly.** A structured curriculum I built and worked
   through — operating systems, networking, concurrency, database internals,
   distributed systems design, low-latency C++ — at implementation depth, not
   article depth. `[VERIFY at interview time: honest summary of tracks actually
   completed — the PROGRESS.md files in this repo are the ground truth; claim
   only what's done.]`
2. **The C++ matching engine.** A limit-order-book matching engine built from
   scratch in modern C++. Chosen deliberately: it sits at the intersection of my
   quant history and the systems depth I was building — a wrong fill or a slow
   path is a real bug, so it forces the correctness-and-latency posture I wanted
   to own. `[FILL/VERIFY at interview time: actual public state — is the repo
   public? feature set (order types, cancel/amend, price-time priority)?
   benchmark numbers if measured? README quality? Assume the interviewer opens
   GitHub during the call.]`

**The closing turn (always land here):** this wasn't time off from engineering —
it was the most engineering-dense stretch I've had, and it was *aimed*. The
skills line up with exactly this role, which is part of why I'm in this chair and
not another one.

## What NOT to do

- **Don't apologize.** No "I know the gap looks bad, but…". Present it as a
  decision because it was one. Apologetic framing invites the doubt it fears.
- **Don't overstuff.** Two planks, not eight. Rattling off every track in this
  repo sounds like cramming, not depth.
- **Don't claim unfinished things.** Every artifact named must survive "show me."
- **Don't badmouth Zamp** or dramatize the ending. One neutral sentence, move to
  the planks.
- **Don't let it become the interview.** Target 60–90 seconds unprompted; depth
  on demand.

## Narrative draft (~90 seconds spoken — this is a story, not a STAR)

> "My role at Zamp was cut in the March 2026 layoffs — the company had hit
> financial trouble and leadership including my EM and the GTM lead had already
> moved on. I was at a
> point where I'd shipped across three domains — quant at Morgan Stanley,
> payments infrastructure at PhonePe, AI agents at Zamp — and I decided to
> invest in myself before the next role, deliberately. Two reasons. First, I
> wanted systems depth at a level you can't build around a delivery schedule, so
> I built a full curriculum and worked through OS, networking, concurrency,
> database internals, and distributed design at implementation depth, and picked
> up modern C++ from scratch. Second, I wanted proof, not claims — the
> centerpiece is a matching engine I built in C++, which sits exactly at the
> intersection of my quant background and the systems work.
> `[FILL: one sentence on the matching engine's public state / artifacts as of
> interview day.]` So the honest summary: it was the most engineering-dense
> stretch of my career, and it was aimed at exactly this kind of role."

## Metrics to verify (mostly: verify FUTURE facts near interview time)

- [x] The one-sentence Zamp-ending framing — RESOLVED: "My role at Zamp was cut
      in the March 2026 layoffs — the company hit financial trouble and leadership
      including my EM and the GTM lead had already left." Neutral, no bitterness,
      pivot straight to the planks. Keep verbatim.
- [ ] `[VERIFY]` Track-completion reality check against the PROGRESS.md files in
      this repo (do this ~2 weeks pre-loop; claim only what's done).
- [ ] `[FILL/VERIFY]` Matching-engine state: repo public? benchmarks? README solid?
- [x] "Was this forced?" — honest answer: the *exit* wasn't my choice — my role
      was cut in the layoff — but what I did *with* the time was. I could have
      scrambled into the first available role; instead I made a deliberate,
      affordable call to invest in depth first. The trigger was involuntary; the
      year was chosen. (Keep the financial-runway detail light unless pushed.)

## Follow-up probes (3 levels deep, with answers)

**Thread A — the decision:**
1. *"Why not just get another job and learn on the side?"*
   → "Because the whole point was depth I *can't* reach around a delivery
   schedule. Evening hours give you article-depth familiarity; implementing an OS
   concept, a database's storage layer, or a matching engine's hot path takes
   uninterrupted focus. I wanted to change the class of role I could hold, and
   that needed dedicated time, not spare time."
2. *"Weren't you worried about the market moving on you, especially in AI?"*
   → "I'd just spent my most recent stretch at Zamp doing production LLM systems
   — browser agents, observability, multi-tenancy — so I wasn't stepping away
   from AI cold. And the systems fundamentals I chose don't age: concurrency,
   database internals, and low-latency C++ are exactly what makes AI systems fast
   and correct. If anything the gap made me *more* current on the parts that last."
3. *"If a great offer had arrived in month two, would you have taken it?"*
   → `[FILL — decide the true answer and hold it.]` A defensible honest version:
   "I'd have considered a genuinely great fit seriously — but the plan had a
   payoff I could see, and nothing arrived that beat finishing it. I'd rather
   walk into a senior systems role having actually built the muscle than take the
   first thing to close the gap."

**Thread B — the substance (this converts the behavioral round into a technical
spot-check — make sure the goods are behind it):**
1. *"What did you actually build? Show me."*
   → Walk the matching engine + name the tracks you genuinely finished. `[VERIFY
   the list is live and truthful before you say it.]`
2. *"What's the hardest thing in the matching engine, technically?"*
   → `[FILL with the real answer once built — e.g., correctness of price-time
   priority under cancels/amends, the data structures for the book, or the
   latency of the hot path. Answer from the code, not from theory.]`
3. *"You studied database internals for a while — [any Day-N internals question]."*
   → Answer it cold. The deal you're offering the interviewer is that the gap is
   verifiable on the spot; take the question and go deep.

**Thread C — the risk read:**
1. *"How do we know you won't take another year off when this role gets boring?"*
   → "This wasn't time *away* from work — it was aimed *at* this class of role.
   I invested to get *into* deep systems work, not to escape it. The direction of
   the year is the opposite of a flight risk: I built the skills specifically so I
   could do exactly this job well and for the long term."
2. *"What did you miss about working on a team?"*
   → `[FILL — genuine answer; the missing part is real, name it honestly. Likely
   true for you: the tight feedback loop of shipping with others, stakeholder
   solutioning, and mentoring — which you'd already flagged as your growth edge.]`
3. *"What did the time alone teach you about how you work?"*
   → `[FILL — a real, specific reflection; e.g., how you plan/pace a long
   self-directed effort, where your discipline holds and where it needs
   structure.]`

## Question categories this story answers

- "What have you been doing since Zamp?" / any gap probe
- "Why are you interviewing now?"
- Self-directed learning / growth mindset (Learn & Be Curious)
- Ownership — you owned a year of your own development end-to-end
- (Support) feeds "why us" — the year's direction should point at the firm you're
  in front of (see `probes/why_leave_why_us.md`)

## Amazon-LP mapping

- **Learn & Be Curious (primary):** a self-directed, self-funded curriculum taken
  to implementation depth across OS, networking, concurrency, DB internals,
  distributed systems, and low-latency C++ — learning as a deliberate investment,
  not a reaction.
- **Ownership:** owned my own development like a project — set the goal, built the
  plan, produced public artifacts (the matching engine), and can show the work.

## 2-minute spoken compression

The ~90-second narrative above IS the delivery unit — it's already compressed by
design. Rehearse it to reflex; it is the single most predictable question of the
entire loop. Land on the closing turn every time: aimed, dense, pointed at this
role.

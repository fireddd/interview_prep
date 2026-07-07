# Story 10 — Growing Others: the SDK Family + Anchoring a Struggling Engineer's DR Drill (Hire & Develop, Earn Trust)

> **Hook (one line):** "Two ways I've grown other engineers. As owner of the PG
> SDK offerings, I wrote the Java SDK myself, then deliberately did *not* write
> the Python, .NET, and JS ones — I mentored the juniors and interns who built
> them and gated at the design level so every SDK behaved like the Java
> reference. And when a newly-promoted engineer was drowning trying to run the OMX
> disaster-recovery drill, I stepped back in as his anchor, built him a checklist
> with timelines, and got him through it."

**Company**: PhonePe (Walmart) · **Role**: SWE, SDK program owner
**Depends on**: [story 01](01_sdk_ownership.md) — same SDK program, mentorship axis.
**Cross-reference, do NOT re-tell**: [story 02](02_dr_drill.md) tells the OMX
DR drill as *my* operational leadership. Here the OMX-DR beat is told from a
different angle — *developing the engineer who owned it*. Don't narrate the drill
mechanics again; if story 02 was already used in the loop, open the DR beat with
"the same OMX drill I mentioned, but from the side of the engineer who owned it."

---

## Why this story matters

Senior→staff loops explicitly probe **multiplication**: did you make other
engineers better, or just produce output? I have two shapes of that, which is
why this story pairs them. The SDK half is *scaling through standards* —
designing the conditions under which less-context engineers produce
your-quality output. The DR half is *scaling through rescue* — stepping into a
project a struggling teammate owned, without taking it from him, and leaving him
able to finish it. Together they answer "have you led people?" for someone
without formal reports: led through design gating, teaching, and hands-on
un-blocking, with shipped SDKs and a completed DR drill as evidence.

---

## STAR draft (first person — full version)

### Situation

**SDK half.** I wrote the **Java SDK** myself (story 01), and it proved the model —
but merchants integrate in whatever language their stack uses, so we needed a
family of SDKs in **Python, .NET, and JS** (and a couple of other languages). Those
were built by the **3–4 juniors and interns** I mentored — engineers who hadn't been
through the design journey the Java SDK went through: the auth/signing model, the
error taxonomy, retry/timeout semantics, the versioning-and-release policy.

**DR half.** Separately, the **OMX disaster-recovery drill** had been handed to a
**developer who had just been promoted into the engineering track**. DR is a
first-class program at PhonePe (RBI/BCP context), and this drill meant
coordinating SREs and chasing several dependency teams. He struggled with that
coordination load — the drill **slipped twice, about two weeks each time**,
against a committed December date. I'd already run the online-merchants DR
myself, so I had the context.

### Task

**SDK half.** Get the SDK family shipped in parallel **without becoming the
bottleneck and without the family fragmenting into dialects** — each SDK
idiomatic on the surface, identical in behavior underneath.

**DR half.** Get the OMX drill across the line **without taking it away from
the engineer who owned it** — the goal was to leave him able to run the next one,
not to do it for him.

### Action (what I decided vs what I executed)

**SDK — gate at the design level, not the code level:**

- I **mentored the junior and intern SDK authors at the design level**, not by
  reviewing finished code. Because I'd built the Java SDK myself, I knew exactly
  which decisions were load-bearing, and I held those invariant across the Python,
  .NET, and JS SDKs: the **auth model**, the **error taxonomy**, **retry/timeout
  semantics**, and the **versioning/release policy** — so a merchant gets identical
  *behavior* regardless of language.
- **Separated the invariant from the idiomatic.** Behavior is fixed (same
  request on the wire, same error semantics, same retry policy); *expression* is
  idiomatic — a Python SDK should feel like Python, not transliterated Java. That
  gave each author a real lane for their own judgment, which is what keeps
  mentoring from turning into dictation.
- **Reviewed designs before implementation via the team's design-gating process:**
  the author **proposes an architecture, gets it reviewed by peers, the team lead,
  and the manager**, and then it goes through **design-review hours** — an open
  forum where the wider team can raise questions on the design and the author has
  to address them before building. Catching a wrong API surface at that gate is a
  conversation; a wrong *public* API surface shipped is forever.

**DR — anchor without taking over:**

- I **stepped back in as mentor/anchor** on the OMX drill. The failure mode
  wasn't technical, it was coordination overload on someone new to the track, so
  the fix was structure, not takeover.
- I **built him a checklist with estimated timelines** — every dependency team
  that had to move, every SRE touchpoint, sequenced with dates — so the
  coordination became a list he could drive instead of an amorphous chase.
- I **actively unblocked him** where his newness left him stuck (the dependency
  teams that hadn't migrated, the SRE coordination), and **he completed the
  drill** with me anchoring rather than owning.

### Result

- The SDK family shipped in **Python, .NET, and JS** (plus a couple of others)
  **over roughly a quarter** — I was originally given a month for the SDK, but the
  design churned (the **events capability was scoped in, pulled out, then added
  back with a custom BigQueue implementation**), so the real release landed a
  quarter out — **behaviorally consistent** with the Java reference I wrote, and I
  stayed out of the critical path: I authored Java and gated design on the rest, I
  didn't write each one.
- The family carries the **~$12M (₹100 crore) TPV** attribution (see story 01;
  it's TPV, not "revenue").
- The **OMX DR drill got completed**, and the engineer who owned it came out of
  it able to coordinate a cross-team drill — the checklist-with-timelines became
  a reusable way for him to run the next one.
- **Growth evidence:** the engineer who wrote the **Python SDK later became the
  owner of the entire SDK offering.** I engineered that deliberately — I kept him
  in **every design meeting** so he built the full context across the whole family,
  not just his own language, which is exactly what let him take the whole thing
  over. Mentorship that ends in the mentee owning the thing is the outcome I want.

---

## Metrics to verify

- [x] I wrote the **Java** SDK; mentored the **juniors/interns** who built the
      **Python, .NET, JS** (and other) SDKs. ✓ RESOLVED.
- [x] Number of engineers mentored: **3–4** (juniors + interns). ✓ RESOLVED.
- [x] The design-gating mechanism: **propose arch → review by peers + team lead +
      manager → design-review hours (open forum) where the team raises questions and
      the author addresses them before building.** ✓ RESOLVED.
- [x] Growth evidence: **Python-SDK author → owner of the entire SDK offering** (I
      kept him in every design meeting so he had full cross-family context). ✓ RESOLVED.
- [x] DR beat: engineer newly promoted into eng track; drill slipped 2× ~2wks vs Dec; I anchored with a checklist+timelines; drill completed. ✓ verified.
- [x] SDK invariants held: auth model, error taxonomy, retry/timeout, versioning/release. ✓.
- [x] Family attribution: **~$12M (₹100 cr) TPV** (not "revenue"). ✓ corrected.

## Follow-up probes (3 levels deep — with my answers)

**Thread A — the mentorship substance (SDK):**
1. *"Give me an example of something an SDK author did differently than you
   would have."*
   → "The Python SDK is the clearest one. Python doesn't have **generics or
   interfaces** the way Java does, so the author couldn't mirror my Java structure —
   he wrote his **own deserialization classes** and a **custom exception-mapper
   dict** to hit the same behavioral contract in an idiomatic-Python way. In Java
   I'd have leaned on generics and interface types; his design looked nothing like
   mine, but it was the *right* Python design and it preserved the invariants that
   actually matter — auth, error taxonomy, retry semantics — so I let it stand.
   That's the line: I hold behavioral consistency, I don't impose Java's shape on a
   language that doesn't have Java's tools."
2. *"How did you decide when to overrule vs let them ship and learn?"*
   → The line was the invariant/idiomatic split. If a choice broke behavioral
   consistency — auth, error taxonomy, retry semantics, versioning — I held the
   line, because that's a merchant-visible contract. If it was expression —
   naming, structure, language idiom — it was theirs, even when I'd have done it
   differently.
3. *"Someone shipped something wrong under your mentorship. Whose failure is
   that?"*
   → If it was inside the contract I set — the invariants — and they broke it,
   it's theirs to own and fix, with my support. If my design gate was *silent*
   on it, that's mine: the contract was my artifact, and a gap in it is a gap I
   left.

**Thread B — the anchor without takeover (DR):**
1. *"Why not just run the OMX drill yourself? You'd already done one."*
   → Because doing it for him would have solved December and left him exactly as
   stuck for the next drill. The point of a mentor stepping in is to leave the
   person able to do it next time — so I gave him structure (the checklist and
   timelines) and unblocked the specific things his newness made hard, rather
   than taking the wheel.
2. *"How did you keep it his project while you were that involved?"*
   → He drove the checklist; I owned the un-blocking of the cross-team and SRE
   coordination he didn't yet have the relationships for. The artifacts were his
   to run, and the completion was on his record, not mine.
3. *"The drill still slipped twice before you stepped in. Should you have been
   in sooner?"*
   → Fair — that's the honest lesson. I was watching it (I'd done the OM DR), and
   I should have offered the checklist structure at the first slip, not the
   second. Recognizing "this is coordination overload on someone new," not "he'll
   figure it out," is the judgment I'd apply earlier next time.

**Thread C — the person / your own growth:**
1. *"Tell me about the mentee who struggled most."*
   → The newly-promoted DR owner — it wasn't a skills gap, it was the jump from
   writing code to orchestrating five teams and SREs. What he needed wasn't
   answers, it was a structure to make the chaos tractable.
2. *"What did mentoring cost your own output, and how did you handle that?"*
   → It's real cost, and it maps to my known growth edge — I've been told my work
   needs more *visibility*, and part of fixing that is doing exactly this kind of
   broadcasting and enabling instead of heads-down output. I account for it with
   my manager explicitly as part of my scope, not as a side-of-desk favor.
3. *"What did a mentee teach you?"*
   → "One of the juniors had this relentless enthusiasm — he just kept delivering
   and stayed visibly committed, and people noticed him for it. It stuck with me
   because **visibility is my own growth edge**: I tend to go heads-down and let the
   work speak. Watching him reminded me that consistent delivery *plus* visible
   enthusiasm is what actually gets noticed — keep delivering results and make the
   work visible, and the recognition follows."

## Amazon LP mapping

- **Hire & Develop the Best** — grew SDK authors through design gating so they
  produced my-quality output; developed a newly-promoted engineer through a real
  DR drill instead of doing it for him.
- **Earn Trust** — held behavioral invariants across the SDK family so merchants
  trust every language equally; anchored a struggling teammate without taking his
  project, leaving the completion on his record.
- **Ownership** — stepped into a transitioned project (OMX DR) that was slipping,
  because the outcome mattered more than whose name was on it.

## Question categories this story answers

- Mentorship / growing engineers (two distinct shapes)
- Leading without formal authority / "have you managed anyone?"
- Scaling yourself out of the critical path (staff signal)
- Setting technical standards across a group
- Helping a struggling teammate / stepping into a transitioned project
- Delegation and letting go

## 2-minute spoken compression (outline)

1. **Setup (15s):** two ways I grow people — through standards on the SDK
   family, and through hands-on rescue on the OMX DR drill.
2. **SDK mechanism (35s):** I owned the SDK offerings, wrote the Java SDK myself,
   then mentored the juniors and interns who built the Python, .NET, and JS ones —
   gating at the *design* level: auth model, error taxonomy, retry/timeout,
   versioning — so every language behaved like the Java reference. Behavior
   invariant, expression idiomatic, which gave each author a real lane. I stayed
   out of the critical path.
3. **DR anchor (35s):** the OMX drill went to a just-promoted engineer who was
   drowning in cross-team coordination — it slipped twice vs December. I stepped
   back in as anchor, built him a checklist with timelines, unblocked the teams
   and SREs he couldn't yet reach, and he finished it — without me taking it over.
4. **Result (20s):** SDK family shipped consistent, ~$12M (₹100 cr) TPV attributed
   to it; DR drill completed and the engineer able to run the next one.
5. *(Reserve: the invariant-vs-idiomatic overrule heuristic; the "should have
   stepped in at the first slip" lesson.)*

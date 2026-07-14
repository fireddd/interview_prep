# Story 03 — Owning Epoch and the Mesos→Epoch Migration (Platform Ownership + Raising the Bar)

> **Hook (one line):** "I owned the Epoch scheduling framework for online
> merchants at PhonePe. I migrated every scheduled script off Apache Mesos onto
> Epoch, rewrote the scripting framework so non-specialist operators could run
> it safely, cut operational overhead by about 80%, and — because there was no
> programmatic way to drive Epoch, which was a DR risk — proposed and built
> epoch-cli, which we open-sourced and other teams now depend on for
> cross-datacenter cutovers."

**Company**: PhonePe (Walmart), online-merchants POD · **Role**: SWE, framework owner
**Public artifact**: [github.com/PhonePe/epoch-cli](https://github.com/PhonePe/epoch-cli) — "Command line client for Epoch, the cron for the Drove container orchestrator." I'm the author.

---

## Why this story matters

Every senior loop asks for a **platform-ownership** story and a **raise-the-bar**
story. This is both. Epoch is PhonePe's job scheduler — cron for the Drove
container orchestrator — and I owned it for the online-merchants org: the infra,
the migration off the legacy Mesos setup, the scripting framework other people's
jobs ran on, and the standards for how those jobs got written from then on. The
spine is *ownership past my lane*: I didn't just move jobs, I rewrote the
framework so it was safe in non-expert hands, fought for a quality gate that was
initially unpopular, found and fixed an org-wide logging bug I wasn't asked to
touch, and built a public tool to close a DR gap nobody had scoped.

---

## STAR draft (first person — full version)

### Situation

The online-merchants org ran a large body of scheduled scripts on **Apache
Mesos** (our older Olympus-era orchestration) — reconciliation, reporting,
cluster-health and operational scripts for Hermes, our accounting/settlement
service. Two structural problems. First, those scripts were written mostly by
**PSE (production support) folks who aren't deeply technical**, so the framework
was fragile: hard-coded arguments, no clean way to test a change before it hit
production. Second, there was **no quality control** — anyone could merge into
the scripts repo, so bad changes landed unreviewed. And there was a latent bug I
found along the way: **job logs weren't being backed up**, which meant failures
were effectively invisible after the fact.

### Task

I became the **owner of Epoch for online merchants**: stand up the infra, migrate
**all** the scripts off Mesos onto Epoch, and — the part I chose to make my job —
leave the framework and the process in a better state than I found them, because
the people operating it every day aren't specialists.

### Action (what I decided vs what I executed)

**Infra and migration (owned end-to-end):**

- **Stood up my team's Epoch instance from nothing.** Onboarded onto the Olympus
  system and **built the Epoch infra components** for OM. This included getting
  the **Drove and auth permissions provisioned — and chasing every approval those
  required** — before a single job could run; that access/approval path was a real
  part of the work, not a footnote. Then a **dedicated staging environment** so
  scripts could be tested end-to-end *before* prod, plus the **production Epoch
  instance**. The staging env was a deliberate call — you don't validate
  money-adjacent scheduled jobs by running them in prod.
- **Migrated all the scripts from Apache Mesos to Epoch** — **over 20 scheduled
  jobs, each owned by a different owner.** Standing up the Epoch instance and infra
  took about **a week**; the job migration itself took **3–4 weeks**, and most of
  that elapsed time was the coordination — reaching out to each job's individual
  owner to move it over safely, not the technical port.

**Invent & Simplify — rewrote the framework instead of lifting-and-shifting:**

- Because the operators aren't deeply technical, a straight port would have
  carried the fragility forward. So I **rewrote the entire Hermes scripting
  framework** with **dynamic refresh** and **parameterized arguments**, so an
  operator changes behavior by passing an argument, not by editing and
  redeploying code.
- Wired it so a **job failure now auto-raises a support ticket** — failures
  became actionable instead of silent.
- Wrote a **user guide and documentation** covering setup, cluster health and repo
  hygiene. Written for my team; it **outgrew them entirely**. The docs were
  **circulated widely across the org** and became the standard reference for
  onboarding onto Epoch and debugging it, and **other teams stood up their own
  Epoch instances off them** — I helped several do it. The setup path I had to
  fight through once (infra components, Drove + auth permissions, approvals) was
  documented well enough that nobody else had to rediscover it.
- Net effect: **operational overhead of the scripts dropped by ~80%**, mostly
  because people could now test end-to-end before shipping.

**Dive Deep — the logs-not-backed-up bug:**

- Mid-migration I found that **job logs weren't being backed up**. That's not an
  OM problem, it's an infra problem, but invisible failures were exactly what I
  was trying to kill. I **pulled in the architects and SRE**, we pinpointed the
  cause together, and fixed it.

**Insist on Highest Standards — the quality-gate fight:**

- The bigger structural issue was that **anyone could merge** into the scripts
  repo. I made the **`develop` branch protected** and **restricted merge access
  to a few owners** accountable for code quality.
- There was **real backlash** — "this slows us down." I didn't back off, but I
  also didn't just impose it and walk away: I **ran multiple sessions** walking
  the team through *why* an unreviewed money-adjacent scripts repo is a
  liability. The team came around and agreed, and the scripts now clear PhonePe's
  quality bar.

**epoch-cli — ownership past my lane:**

- There was **no programmatic way to interact with Epoch** — everything was
  manual. That's a **BCP/DR risk**: a manual cutover means human error and long
  cutover times, exactly when you can least afford either.
- I didn't just build a tool. I **took a one-page problem statement plus sample
  approaches to the chief architect**, ran a **design review** on the pros and
  cons of each, and *then* built **epoch-cli**. I chose to **open-source it on
  PhonePe's GitHub** (PhonePe has a real OSS culture) — I'm the **author**, it's
  public at github.com/PhonePe/epoch-cli. The chief architect was **highly
  appreciative** of it.

### Result

- The online-merchants org's scheduled workloads run on Epoch, off Mesos, with a
  staging env to validate changes and **~80% less operational overhead**.
- **Failures went from invisible to actionable** — logs backed up (the bug I
  found and fixed), and failures auto-raise a ticket.
- A **quality gate** on the scripts repo that the team now stands behind.
- **epoch-cli shipped and is public**, and it took on org-level life:
  **Tushar Naik announced it to `#dev`** (with a bulk-topology-ops example), and
  I **broadcast to the wider org** that a **primary→secondary DC migration
  requires migrating the Epoch topologies** — those live in **ZooKeeper (ZK) and
  differ per DC** — via epoch-cli. Teams now use it for that. When a dev asked
  whether epoch-cli could support **primary→secondary DC backup of recons**, I
  had them write a **one-page requirement doc**, we worked through feasibility,
  and now there's a supported way to back up recons.
- **The CLI paid off for real.** An **external factor** meant the **entire PhonePe
  ecosystem had to move from the primary to the secondary datacenter** — and we did
  it. epoch-cli **already had import/export of topologies**, so moving every
  service's schedules across was a solved problem, not a manual scramble under real
  time pressure.
  Nobody had to write anything; the capability existed because I'd closed the gap
  months earlier, while it was still theoretical. **This is the single strongest
  proof point in the story**: I argued epoch-cli was a BCP/DR risk mitigation
  *before* there was an incident, and then the incident came and it held.
  *(Same event as the DR story's secondary-DC cutover, told from the tooling side.
  Don't tell both cold in one loop. Refer to the cause as "an external factor" —
  don't name it.)*
- Incident record during the migration: **honest answer — I can't give a clean
  number, and that's the point.** We had no visibility into how many jobs failed
  or when; we only knew when someone raised an incident and folks verified it
  after the fact — **reactive, not proactive.** Do NOT claim "zero incidents" —
  the truthful framing is "we lacked the observability to even know," which is
  exactly the invisible-failures problem the migration was meant to fix. ✓ RESOLVED.

---

## Metrics to verify

- [x] Number of jobs/scripts migrated: **20+ scheduled jobs, each with a different
      owner**; also helped other teams stand up their own Epoch instances. ✓ RESOLVED.
- [x] Setup scope (don't undersell this in the room): stood up the team's Epoch
      instance end-to-end — infra components, **Drove + auth permissions and the
      approvals for them**, staging env, prod instance. The access/approval chase
      is real scope; say it. ✓ RESOLVED.
- [x] Docs reach: **circulated org-wide**, became the standard onboarding/debugging
      reference, and **other teams set up their own instances off them**. ✓ RESOLVED.
- [x] **Real-world payoff**: an external factor forced the entire PhonePe ecosystem
      from the primary to the secondary DC, and epoch-cli's **import/export topologies**
      made the schedule cutover a solved problem. Lead with this when asked "did it
      actually matter?" ✓ RESOLVED. *(Say "an external factor" — don't name it.)*
- [x] Duration: Epoch instance/infra stood up in **~1 week**; job migration took
      **3–4 weeks** (mostly per-owner coordination, not the port). ✓ RESOLVED.
- [x] Incident count during migration: **no reliable number — we had no proactive
      visibility, only incident-driven detection.** Answer with the honesty, not a
      figure; ties back to the invisible-failures theme. ✓ RESOLVED.
- [x] Old system = **Apache Mesos** (Olympus-era orchestration). ✓ verified.
- [x] **~80%** operational-overhead reduction. ✓ owner's figure.
- [x] epoch-cli public, my authorship: github.com/PhonePe/epoch-cli. ✓ verified.
- [x] Logs-not-backed-up bug: found by me, fixed with architects + SRE. ✓.
- [x] Quality gate: protected `develop`, merge access to few owners. ✓.

## Follow-up probes (3 levels deep — with my answers)

**Thread A — the raise-the-bar / quality-gate fight:**
1. *"You locked down merge access and people pushed back. Weren't you just
   slowing the team down?"*
   → That was exactly the objection. My answer was that an unreviewed repo of
   money-adjacent scheduled jobs isn't "fast," it's "fast until the first silent
   bad merge." I didn't mandate it top-down — I ran multiple sessions explaining
   the risk, and the team agreed to it.
2. *"How did you pick who got merge rights?"*
   → A small set of owners genuinely accountable for code quality, not seniority
   for its own sake. The point was accountability, not gatekeeping — anyone could
   still open a PR, review just had to be real.
3. *"Someone senior refuses to accept the gate. Then what?"*
   → I'd separate the principle from the friction: the principle (reviewed
   changes to money-adjacent jobs) is non-negotiable; the friction (turnaround
   time, reviewer availability) is negotiable, and I'd fix that so "it slows me
   down" stops being true. If it's still a no, it goes to the manager with the
   risk framed in incident terms, not preference terms.

**Thread B — platform ownership / driving adoption:**
1. *"Other teams reference your docs and use your cli. Did you have a mandate,
   or did you build the pull?"*
   → I built the pull. epoch-cli started as a one-pager I took to the chief
   architect, and adoption came because it solved a real DR problem — the org
   broadcast (and Tushar Naik's `#dev` announcement) followed the tool being
   useful, not the other way around.
2. *"A team won't migrate off Mesos — their scripts work and they're busy.
   What do you actually do?"*
   → I make compliance cheap: the staging env, the rewritten parameterized
   framework, and the docs exist so migrating is low-effort. Then I lead with
   what they get — testability, visible failures, auto-ticketing — not with
   "you must." `[If there was a hard holdout, name it and how it resolved —
   STILL NEEDED.]`
3. *"Did the CLI ever actually matter, or was it a nice-to-have?"*
   → "It mattered on the worst possible day. An external factor meant the entire
   PhonePe ecosystem had to move from the primary to the secondary datacenter — and
   we did it. Every service with scheduled work needed its topologies to come across
   with it, and epoch-cli already had **import/export of topologies**, so that part
   was a solved problem instead of a hand-cranked scramble under real time pressure.
   I'd argued the manual-only path was a BCP/DR risk months before, when it was
   still hypothetical. Then it stopped being hypothetical."
4. *"Why open-source epoch-cli at all?"*
   → PhonePe has a real OSS culture, and a CLI for a scheduler has no proprietary
   secret in it. Open-sourcing it made it a first-class, documented artifact the
   whole org (and outside) could trust and extend — which is exactly why it
   became the standard way to do DC topology cutovers.

**Thread C — Dive Deep / the judgment:**
1. *"Walk me through the logs-not-backed-up bug — how did you even notice?"*
   → I was chasing why a failed job left nothing to diagnose. The logs weren't
   persisting, so post-failure there was nothing to look at — which is the whole
   reason invisible failures are dangerous. I traced it with the architects and
   SRE and we fixed the backup path.
2. *"That was infra, not your OM lane. Why was it your problem?"*
   → Because I was the one telling the org "failures are now visible," and that
   promise is empty if the logs evaporate. Owning the outcome meant owning the
   dependency.
3. *"Knowing everything now, what would you change about the migration?"*
   → "Three things, in order of how much they'd have mattered:
   **One — put the quality gate in from the start.** The painful one-time
   migration only existed because the bar (protected branch, restricted merge,
   visible failures) was added late. If that gate had been there from day one,
   there's no big-bang cleanup to do.
   **Two — make it self-service instead of absorbing it myself.** I migrated the
   20+ jobs largely by hand because that was *faster in the moment*, but the
   scalable move is the paved road: ship epoch-cli + a migration template + a hard
   per-owner deadline and have each owner migrate their own job. That's exactly
   what epoch-cli became afterward — I'd have led with it, not arrived at it.
   **Three — I mis-categorized the work up front.** The technical port was ~1
   week; the real cost was **3–4 weeks of per-owner coordination.** I scoped it as
   an engineering task when it was mostly a socialization/coordination task —
   naming that early would have set the right expectations and the right plan."

## Amazon LP mapping

- **Ownership** — owned Epoch for OM end-to-end (infra, staging, prod,
  migration, standards); stepped past my lane on the logging bug and DR gap.
- **Invent & Simplify** — rewrote the framework with dynamic refresh +
  parameterized args so non-specialists operate it safely; ~80% overhead cut;
  built epoch-cli to replace manual cutovers.
- **Insist on Highest Standards** — protected `develop`, restricted merge
  access, and won the team over to a real quality gate despite backlash.
- **Dive Deep** — found and root-caused the logs-not-backed-up bug with
  architects + SRE; wrote design-review-grade problem statements before building.

## Question categories this story answers

- Platform / framework ownership (staff-scope signal)
- Risky migration / dealing with legacy systems (Mesos→Epoch)
- Raising the bar / setting standards despite pushback
- Driving adoption across teams (docs used org-wide, cli adopted for DR)
- Improving operational visibility (logging fix, auto-ticketing)
- Building a public / open-source artifact

## 2-minute spoken compression (outline)

1. **Ownership (15s):** I owned Epoch — PhonePe's job scheduler — for online
   merchants. Stood the instance up from nothing: infra components, Drove + auth
   permissions and their approvals, staging + prod. Then migrated 20+ scheduled
   jobs off Apache Mesos (instance up in ~a week; 3–4 weeks to migrate, mostly
   per-owner coordination). My docs went org-wide and other teams set up their own
   instances off them.
2. **Invent & Simplify (35s):** the scripts were run by non-specialist operators,
   so I rewrote the whole framework — dynamic refresh, parameterized args, a
   staging env to test before prod, docs that ended up used org-wide — and cut
   operational overhead ~80%.
3. **Raise the bar (20s):** anyone could merge, so I protected the branch and
   restricted merge access; there was backlash, I ran sessions to explain the
   risk, the team agreed.
4. **Dive Deep (15s):** found logs weren't being backed up — invisible failures —
   and fixed it with architects and SRE.
5. **epoch-cli (25s):** no programmatic way to drive Epoch was a DR risk, so I
   took a one-pager to the chief architect, ran a design review, built it, and
   open-sourced it; teams now use it for cross-DC topology cutovers.
6. **The payoff (20s) — land this:** an external factor meant the whole PhonePe
   ecosystem had to move from the primary to the secondary DC, and we did it.
   epoch-cli already had import/export of topologies, so the schedule cutover was
   solved rather than manual. I closed that gap while it was still theoretical;
   then it wasn't.
6. *(Reserve: ZK-per-DC topology detail, the recon-backup req-doc follow-on, the
   Tushar Naik `#dev` announcement.)*

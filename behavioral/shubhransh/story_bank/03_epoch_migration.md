# Story 03 — Owning Epoch and the Epoch Migration (Risky Migration Under Load)

> **Hook (one line):** "I owned the Epoch scheduling framework for online
> merchants at PhonePe and drove its migration — moving live, money-touching
> scheduled jobs onto it without breaking the business processes that depended
> on them — and shipped epoch-cli, a public tool, along the way."

**Company**: PhonePe (Walmart), online-merchants POD · **Role**: SWE, framework owner
**Public artifact**: [github.com/PhonePe/epoch-cli](https://github.com/PhonePe/epoch-cli) `[VERIFY: link/repo name]`

---

## Why this story matters

Every senior loop asks for a **risky migration** story ("tell me about a time
you changed something live without breaking it"). This is yours: scheduled jobs
in a payments org do reconciliation, reporting, settlement-adjacent work —
things that move or account for money. The story's spine is *risk management*:
how you migrate the plane's engines mid-flight, and how you know each step
worked. It also carries a platform-ownership signal (you owned a framework
other teams' code ran on, not just a service) and has a public artifact.

---

## STAR draft (first person — full version)

### Situation

The online-merchants org ran a large body of scheduled scripts and jobs —
reconciliation, reporting, transaction-closing, operational scripts — on
[FILL: what the old scheduling setup was: crontabs on boxes? an older internal
scheduler? ad-hoc per-team scripts?]. The problems: [FILL: the honest pain —
likely some mix of: no central visibility, jobs failing silently, no ownership
model, missing logs]. I know "missing logs" was real — fixing the missing-logs
issue for the org was part of this work, which tells you the starting state:
jobs were running whose failures nobody could even see.

### Task

I became the owner of the **Epoch framework** for online merchants — the
scheduling platform these jobs would run on — and I owned the **migration**:
getting the org's existing scripts and jobs onto Epoch. Owner meant owner: the
framework's health, the migration plan, the structural standards for how OM
teams wrote scheduled jobs from then on.

### Action (what I decided vs what I executed)

**Migration strategy (my calls):**

- **Inventory before movement.** You cannot migrate what you can't enumerate.
  First step was building the actual list of jobs, owners, schedules, and blast
  radius — [FILL: how many jobs/scripts, roughly]. For each: what happens if
  this job silently doesn't run? What happens if it runs *twice*? That second
  question is the one that matters in payments — a reconciliation job that
  double-runs can be worse than one that doesn't run.
- **Ordering by risk.** Migrate low-blast-radius jobs first to shake out the
  platform, money-touching jobs last with the most scaffolding. [VERIFY: the
  actual ordering used.]
- **Parallel-run verification for the jobs that mattered.** [VERIFY: whether we
  ran old and new side-by-side and diffed outputs, or used another verification
  scheme — reconstruct the real mechanism. If there wasn't one, the honest
  version is what checks WERE done, and what you'd do differently — which
  feeds story 09 material.]
- **Structural reforms as the price of admission.** I used the migration as
  the moment to fix how scripts were written across OM: [FILL: the actual
  reforms — standard structure? logging requirements? idempotency conventions?
  ownership tagging?]. Reasoning: a migration is the one time you have leverage
  to impose standards, because everyone has to touch their jobs anyway. Fixing
  the org's missing-logs problem was part of this — after the migration,
  a job failure was visible and attributable.
- **Building epoch-cli.** Developer adoption is what makes a platform migration
  stick. I wrote epoch-cli so that interacting with Epoch — [FILL: creating/
  deploying/inspecting jobs] — was a command, not a process. It was released
  publicly [VERIFY: confirm public release + my authorship framing].

**What I executed:** the migration of [FILL: my portion — all of it? the shared
framework pieces plus the riskiest jobs?], the cli, the logging fix.

### Result

- The org's scheduled workloads ran on Epoch with [FILL: the end-state wins:
  central visibility, alerting on failures, ownership model].
- The missing-logs problem was fixed org-wide — job failures went from
  invisible to actionable.
- epoch-cli shipped and is public [VERIFY].
- Zero [VERIFY: or honestly, N] business-impacting incidents during the
  migration itself — and if there WAS an incident, that's not a weakness, it's
  the probe-thread you prepare for (and possibly your failure story).
- Reconciliation/reporting scripts I wrote on top of this closed [FILL: scale
  of pending transactions analyzed/closed].

---

## Metrics to verify

- [ ] `[FILL]` Number of jobs/scripts migrated; how many teams owned them.
- [ ] `[FILL]` The old system and its concrete failure modes.
- [ ] `[FILL]` The verification mechanism per migrated job (parallel-run? diff?).
- [ ] `[FILL]` The structural reforms — the actual list.
- [ ] `[VERIFY]` epoch-cli public repo, my authorship, its function.
- [ ] `[VERIFY]` Incident count during migration (zero is a claim; know it).
- [ ] `[FILL]` Duration of the migration.

## Follow-up probes (3 levels deep)

**Thread A — risk engineering:**
1. "How did you make sure a migrated job didn't silently stop running?"
2. "And the reverse — how did you ensure a job never ran on both the old and
   new system at once?"
3. "Suppose a reconciliation job double-ran during the cutover window and
   posted duplicate adjustments. Walk me through detection and cleanup."
   *(Idempotency, run-locks/leases, cutover choreography. If the real answer
   was 'we scheduled cutovers so overlap was impossible,' say exactly how.)*

**Thread B — the platform-owner angle:**
1. "Other teams' jobs ran on your framework. What did you owe them, and what
   did they owe you?"
2. "A team refuses to migrate — their scripts work fine and they're busy.
   What did you actually do?"
3. "Did you have a mandate from management, or did you build the pull
   yourself? Be specific about one team you converted."
   *(If there was a mandate, the honest staff answer is how you made compliance
   cheap — epoch-cli, standards, migration help — rather than pretending it was
   pure influence.)*

**Thread C — the judgment:**
1. "What was the single riskiest job you migrated, and why?"
2. "What almost went wrong?"
3. "Knowing everything now, what would you change about the migration plan?"

## Question categories this story answers

- Risky change / migration story ("changed the engine mid-flight")
- Platform/framework ownership (staff-scope signal)
- Driving adoption / setting standards across teams
- Improving operational visibility (the missing-logs fix)
- Dealing with legacy systems
- (Feeder) potential source for the failure story if an incident occurred

## 2-minute spoken compression (outline)

1. **The starting state (25s)**: an org's worth of scheduled, money-adjacent
   jobs with no central visibility — failures were literally invisible
   (missing logs).
2. **My ownership (10s)**: the Epoch framework for OM, and the migration to it.
3. **Risk method (40s)**: inventory → blast-radius classification ("what if it
   doesn't run / runs twice") → risk-ordered migration → verification per job.
4. **The leverage move (20s)**: used the migration to impose structural
   standards + shipped epoch-cli to make adoption cheap.
5. **Result (25s)**: org on Epoch, failures visible and owned, public cli,
   [incident record].
6. *(Reserve: double-run prevention detail, the riskiest-job anecdote, the
   resistant-team anecdote.)*

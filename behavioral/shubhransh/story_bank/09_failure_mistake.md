# Story 09 — Failure: the Macha S3-path bug (Earn Trust, Learn & Be Curious, Ownership)

> **Hook (one line):** "I shipped a coding bug on our browser agent at Zamp — I
> passed the wrong identifier into the session name, so every session recording
> got backed up to the wrong S3 path and the customer-facing dashboard broke.
> Mine, plainly. I caught it fast, moved the code, deployed a fix so new
> transactions point to the right path, and backfilled the old ones. The lasting
> change wasn't 'be more careful' — it was to stop treating the recording path as
> a free-form string."

**Status**: DRAFTED — **primary** is the Macha S3-path bug (blast radius left
**soft** on purpose — caught fast, limited blast radius; owner gave no exact
number, so don't invent one). Three documented **backups** below: the Flox
accounting timeline miss, the IRCTC ₹15 cr discrepancy (a *Deliver Results / Dive
Deep* win — explicitly **not** my personal failure), and the "your work needs more
visibility" feedback/weakness answer.

---

## Why this incident works

It's the cleanest "I shipped a bug with real cost" arc I have:

1. **Not a humble-brag** — it's a genuine code mistake, not "I cared too much."
2. **Not a no-fault failure** — I wrote the line that was wrong.
3. **Not trivial** — it broke a customer-facing dashboard on a live, revenue-
   generating process (the browser agent runs a chargeback workflow doing
   ~$8k/month).
4. **The lesson is a mechanism, not a vibe** — it changed how the recording path
   is constructed, not just my level of caution.

---

## STAR

### Situation

At Zamp I built a natural-language browser agent — it drives web UIs that have no
API, using an SOP, on a Selenium grid. Every session gets a per-session video
recording so the customer can *see* what the agent did; after the session the
video is uploaded to S3, and a customer-facing dashboard reads those videos back
by their S3 path. The internal name for this piece is Macha.

I owned this end to end. The failure is unambiguously mine.

### Task

When we request a session on the Selenium grid, we set a `session_name`. The
recording gets persisted under a path derived from that name — the grid saves it
as `session_name_session_id`. The dashboard reconstructs the S3 path from those
same components to fetch the video. So the session name isn't cosmetic — it's
load-bearing for where the artifact lands and whether anyone can find it again.

### Action — the mistake, plainly

1. **The decision.** I passed the `run_id` into `session_name`. At the time that
   looked reasonable — the run id is a perfectly good unique handle for a session,
   and it reads like exactly the kind of thing a "session name" should be. It was
   a defensible-looking choice that was still wrong.

2. **What I missed.** The recording gets stored as `session_name_session_id`, and
   the *dashboard* rebuilds the path expecting a specific naming convention.
   Because I fed `run_id` into the name field, the composed path — the
   `session_name_session_id` string — didn't match what the dashboard rebuilt to
   fetch the video. So the videos were backed up to the wrong S3 path, and the
   dashboard broke: it was pointing at paths that had nothing there. The precise
   miss was treating `session_name` as a free identifier instead of a value the
   downstream path-reconstruction depends on.

3. **How it surfaced + immediate response.** We caught it fast — the dashboard
   breaking was a loud, visible symptom, not a silent data-quality rot. Once I saw
   it, I moved the code so the session name is constructed correctly, and deployed
   the fix so that **new** transactions point to the right path immediately.

### Result

1. **The cost.** I'm deliberately not putting a fabricated number on this — I
   caught it fast, so the blast radius was limited. What I can state honestly: it
   was a customer-facing dashboard on a live chargeback process, so the impact was
   *visibility* of agent runs, not lost money movement; the dashboard break was a
   loud, immediate symptom, so detection was fast and the window was small.

2. **Recovery — new + old.** Two halves. New transactions: the deploy fixed the
   path going forward. Old transactions already sitting at the wrong path: I
   **backfilled** them — **manually re-uploaded the existing recordings under the
   correct names on the write path** so the dashboard could find the historical
   videos too. Two things kept this contained: the agent runs on **Temporal**, so
   with **workflow patching** only the impacted workflows — the ones that had
   actually executed the faulty code — needed reprocessing, and that count was very
   manageable (**~50 videos**). I used **Metabase to query exactly which workflows
   were impacted**, re-uploaded those, then used the **dashboard itself to verify
   the fix** — the videos became visible again. So the fix wasn't just "stop the
   bleeding," it restored the broken history *and I could prove the reconciliation
   was complete*.

3. **The mechanism change.** The durable lesson isn't "double-check the session
   name." It's that the recording path is a *contract* between the grid write and
   the dashboard read — the two sides must agree on how the path is composed. I
   stopped treating `session_name` as a free-form string an engineer can drop any
   convenient id into, and made the naming an explicit, shared convention rather
   than something each side reconstructs by assumption.

4. **Evidence it stuck.** The backfill pattern — fix-forward for new writes, then
   reconcile the existing corpus, and *prove* the reconciliation with data (Metabase
   to find every impacted record, the dashboard to confirm each fix) — is now my
   default whenever a path/naming bug ships: you don't just correct the code, you
   reconcile the artifacts already written under the bad scheme and verify you got
   all of them. I won't claim a second identical path-bug incident — honestly I
   don't have one — but this is a **standing playbook** I reach for on the whole
   naming/path class of bug, not a one-off reaction to Macha.

---

## Metrics to verify
- [x] Blast radius: **~50 recordings** not visible (owner-confirmed). **Temporal
      workflow patching** scoped reprocessing to only the workflows that ran the
      faulty code, which is why the number stayed small. Safe to state: "caught
      fast, ~50 videos, limited blast radius." Metabase identified the impacted
      set; the dashboard verified the fix.
- [x] The bug: `run_id` passed into `session_name`; stored as
      `session_name_session_id`; dashboard rebuilt a different path → broke.
- [x] The recovery: moved code, deployed fix for new txns, backfilled old txns by
      copying files under the correct names.

## Follow-up probes (3 levels deep — with answers)

**Thread A — ownership:**
1. *"What share of this was you vs the team/circumstances?"* — All me. I wrote the
   line that put `run_id` into `session_name`. No shared blame here.
2. *"What information WAS available at decision time that you didn't use?"* — The
   storage convention itself: the recording persists as `session_name_session_id`
   and the dashboard reconstructs the path from that. That contract was knowable;
   I just treated the name field as free rather than checking what read it back.
3. *"Who paid for this besides you?"* — The customer, in visibility: for a window
   they couldn't see their agent runs on the dashboard. That's why I backfilled
   the old recordings rather than only fixing forward.

**Thread B — the recovery:**
1. *"Walk me through the first hour after you realized."* — Confirmed the videos
   were physically landing at the wrong path (not missing), moved the code to
   compose the name correctly, deployed so new sessions were correct immediately,
   then used **Metabase to scope exactly which workflows were impacted** and, via
   **Temporal patching**, reprocessed only those — about **50 recordings** — rather
   than blindly re-touching the whole corpus.
2. *"What did you tell stakeholders, and when?"* — Flagged it as soon as the
   dashboard break was understood; the fix and the backfill plan went out
   together, so the message was "new runs are fixed now, historical ones are being
   restored," not just "found a bug."
3. *"What if you'd stayed silent a week longer?"* — More recordings pile up at the
   wrong path, the backfill grows, and the customer's trust in the dashboard
   erodes exactly when the product's whole pitch is "you can watch what the agent
   did." Fast surfacing kept the backfill small.

**Thread C — the learning:**
1. *"How do you know the lesson stuck?"* — The path is now a shared convention
   between the write and read sides rather than a free string, and my default for
   any naming/path bug is fix-forward plus reconcile-the-corpus, *verified with
   data*. I won't pretend I've had a second identical incident since — I haven't —
   but that two-move reflex (contain forward, then reconcile what's already written
   wrong, then prove it's complete) is now how I approach the whole class. It's the
   same shape as how I handled the **IRCTC refund discrepancy** (backup B): an
   idempotency hotfix to stop new damage, then a month-by-month reconciliation of
   the already-affected records — different domain, identical playbook.
2. *"What's a failure since then — same class or new?"* — A different class: the
   **Flox accounting timeline miss** (see backup below) — a missed *commitment*,
   not a code bug — where the lesson was to pull dependency owners into solutioning
   up front.
3. *"Biggest current weakness that hasn't produced its failure yet?"* — Visibility
   / broadcasting my work (see the feedback backup below). It's a real growth edge
   I'm actively mitigating — crisper standups, proactive 1:1s, docs and
   open-sourcing — not a costume weakness.

## Backup A — the Flox accounting timeline miss (missed-commitment variant)

If they want a *missed deadline* rather than a shipped bug: designing the
accounting-event schema at Partner, we deferred integrating Flox to hit the
business timeline, but the accounting timeline still slipped — partly because Flox
was a separate task and the tech lead was adamant about incorporating it while the
business pushed to ship. My share of the miss: I ran the stakeholder alignment at
decision time instead of pulling the Flox owners into the *solutioning* phase up
front, which would have surfaced the "Flox needs to learn the partner construct +
Athena + EDC, no bandwidth this quarter" reality earlier. Lesson = involve
dependency owners in solutioning, not just in the decision. (Full version lives in
Story 08.)

## Backup B — IRCTC ₹15 cr refund discrepancy (Deliver Results / Dive Deep — NOT my failure)

**Use this for Deliver Results or Dive Deep, not as "my mistake."** I want to be
explicit about that framing up front: I didn't cause this one — I *found and fixed*
it. If an interviewer tries to fold it into a failure answer, I'll correct the
frame: the root cause was upstream, my contribution was the diagnosis and the fix.

**What happened.** IRCTC refunds originate from **SCP** and flow to riders via the
**SCP dashboard**. SCP migrated data centres **MH1 → MHX**, which raised latency on
the call into Hermes. SCP retries on failure, so under that added latency
concurrent duplicate refund requests started arriving; if a second request landed
while the first was still processing, Hermes **marked it failed** (payments hadn't
acked), producing a **~₹15 crore** mismatch. IRCTC is a **government entity and one
of our largest sources of business** (~10% of traffic), so this was
business-critical, not a corner case.

**What I did (the Dive Deep / Deliver Results beat).** I collected the data and
**presented it to my TL + manager**, then split the fix into two parts: **(1)** an
**idempotency window of 10 minutes on the refund API**, shipped as a **hotfix** so
the duplicate-under-latency path stopped creating new discrepancies; and **(2)** a
**month-by-month reconciliation** of the already-affected transactions, worked
through over multiple months as the data allowed and **finance-verified**. I scoped
the framework down to deliver in about a week (from a ~1-month full fix) so
settlements to merchants weren't blocked.

**Why it's a strong backup.** It shows I can own a business-critical incident I
didn't create — triage under a real money number, get leadership aligned on the
data, ship a fast containment (the hotfix) and a correct long-tail remediation (the
reconciliation) in the right order. (Full color also in the "Deliver Results —
IRCTC" reusable material in `source_facts.md`.)

## Backup C — "your work needs more visibility" (feedback / weakness answer)

The most consistent piece of feedback across my reviews: **my work needs more
visibility.** Earlier I was fairly shy/introverted and didn't broadcast to the
wider team — good work that only my immediate circle knew about. What I changed,
concretely: crisper standup updates, proactive 1:1s with my TL and manager,
extensive documentation, open-sourcing (epoch-cli on PhonePe's GitHub), and
running KT sessions. Evidence it took: my Epoch docs are now used org-wide for
onboarding and debugging, and referenced by other teams standing up their own
Epoch instances. It's the honest answer to "biggest current weakness" — a real
edge with a mitigation already running.

## Question categories this story answers
- Biggest mistake / failure (primary: Macha S3 bug)
- A time you shipped a bug with impact
- A time you missed a deadline (backup A: Flox timeline)
- A decision you'd take back
- (Deliver Results / Dive Deep) diagnosing + fixing a business-critical incident you
  didn't cause (backup B: IRCTC ₹15 cr — explicitly NOT framed as my failure)
- "Tell me about receiving hard feedback" (backup C: visibility feedback)
- (HFT variant) "a time you were wrong and how fast you flipped" — fast detection
  via the dashboard break, immediate fix-forward + backfill.

## Amazon LP mapping
- **Earn Trust** — owned the bug in the first sentence, no passive voice; surfaced
  it fast and restored the customer's historical data via backfill.
- **Learn & Be Curious** — the lesson was a real model update: a storage path is a
  contract between writer and reader, not a free-form string.
- **Ownership** — I built it, I broke it, I fixed forward *and* reconciled the
  already-written artifacts rather than declaring the fix done at the deploy.
- **Dive Deep** (secondary) — traced the break from "dashboard is blank" down to
  the exact `session_name` composition and the `session_name_session_id` path.

## 2-minute spoken compression (outline)
1. Stakes + my responsibility: I own the browser agent; recordings back to S3, a
   customer dashboard reads them by path (20s)
2. The decision + reasonable-at-the-time logic: passed `run_id` into
   `session_name` — a fine-looking unique handle (25s)
3. What I missed + how it surfaced + cost: stored as `session_name_session_id`,
   dashboard rebuilt a different path → broke; caught fast (35s)
4. Recovery + mechanism change: moved code, fixed new txns forward, backfilled old
   by copying under correct names; path is now a shared convention (25s)
5. The pattern that proves it: fix-forward + backfill-the-corpus is now my default
   for any naming/path bug (15s)

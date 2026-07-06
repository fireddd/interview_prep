# TODO — Behavioral prep open items

Tracks the unfinished facts and missing incidents in the `behavioral/` track.
Everything here needs **real input from the owner** — nothing should be invented.
Line refs (`file:NN`) point at the exact spot. When you supply a fact, hand it to
Claude to wire into the narrative + checklist + 2-min compression, then check it off.

Status: **13 checklist markers + ~20 inline body `[FILL]`s open · 5 probe incidents needed.**
(Was 28 checklist markers before the last fact pass; see `behavioral/shubhransh/PROGRESS.md`.)

---

## 1. Probe banks — need a real incident (highest priority)

These are answer-structure guides, not fill-in-the-blank stories. Each prompt below
has **no backing incident** in the 10-story bank yet. Supply a real one (60–90s) and
Claude will shape it to the file's answer structure.

### `behavioral/probes/cross_team_influence.md` — 2 prompts

| Prompt | What it needs | Closest existing material |
|---|---|---|
| **"Convince a more senior person they were wrong"** | An instance where you changed a **staff/architect/manager's** mind on a real call. | Adjacent but *not* it: story 01 (architect aligned on v2) and story 02 (manager aligned on router-registry) are "I persuaded," not "they were **wrong** and I corrected them." Cleaner if it's a genuine "senior held position X, I showed X was wrong." |
| **"A time your influence attempt failed"** | A genuine **miss** — you tried to drive adoption / a decision cross-team and it **didn't land** — plus what you changed after. | Story 02's Dec dependency slip is a *coordination* miss, not quite an *influence* failure. Better to have a distinct one. |

### `behavioral/probes/prioritization_tradeoffs.md` — 3 prompts

| Prompt | What it needs |
|---|---|
| **"Kill/descope something you'd invested in"** | A real **abandoned** feature/approach after you'd sunk effort — "a corpse." What you built, why you killed it, what it cost. |
| **"A deadline that forced a design you didn't like"** | A **compromise design** you shipped under time pressure and can still defend. |
| **"An estimate you didn't believe / were pressured on"** | An **integrity** moment: pushed for a number you didn't trust → honest range + stated assumptions + escalation. |

---

## 2. Story-bank open facts (by story)

### 07 · Template management — biggest gap; whole story still needs facts
- [ ] Exact **title/level and dates** at the time — `07_template_management.md:16,106`
- [ ] **Scope of pricing v2** (the component the capability was built on) — `:57`
- [ ] **Who** the stakeholders were (dashboard team, referral, …) in the LLD — `:64`
- [ ] **Snapshot-versioning mechanism** — how consumers pinned / rolled versions — `:71,113,134`
- [ ] **Which events + what the alerts fire on** — `:80,114,140`
- [ ] **Longevity** — is it still the pricing backbone? scope numbers (# template types / consuming systems; beyond "100+ merchants") — `:101,108,112`
- [ ] **Any incident avoided/caught** because the contracts + alerts existed — `:115`
- [ ] A concrete **modelling trade-off** you made (real instance) — `:150`
- [ ] Honest **scope/sequence/hold-the-bar** answer — `:160`
- [ ] **What you cut vs refused to cut** — `:163`
- [ ] A genuine **retro** — what you'd change if you rebuilt it — `:164`

### 06 · Browser agent
- [ ] The exact **motivating portal(s)/customer** for the chargeback flow + how often ops did it manually — `06_browser_agent.md:35,120`
- [ ] **Success-rate / task-volume** numbers beyond the $8k/month figure — `:113,121`
- [ ] The **autonomy-vs-touchpoints pushback** — who pushed, how resolved — `:142`
- [ ] How long the **Stagehand evaluation** cost before you dropped it — `:149`
- [ ] Whether irreversible submits had an explicit **confirmation gate** — `:173`

### 04 · Langfuse RBAC
- [ ] How many **FDEs/ASMs** were enabled — `04_langfuse_rbac.md:110`
- [ ] Before/after: time to **stand up a new segregated process** (manual vs script) — `:111`
- [ ] Confirm whether **prompt/dataset migration ran while traffic was live** — `:173`

### 02 · DR drill
- [ ] **Headcount** / how many people-teams were on the drill call — `02_dr_drill.md:119`
- [ ] **RPO / replication-lag bound** (or answer from the system_design RTO/RPO vocab) — `:145`

### 03 · Epoch migration
- [ ] **Incident count** during migration (don't claim "zero" until confirmed) — `03_epoch_migration.md:128,139`
- [ ] Honest **retro** once the incident facts are confirmed — `:197`

### 10 · Mentorship
- [ ] **Rough timeline** the SDK family shipped over — `10_mentorship_sdks.md:101`
- [ ] **Growth evidence** — did any SDK mentee become long-term owner / get promoted? did the DR engineer take on more scope after? — `:109,122`
- [ ] One concrete **"let go" example** — an idiomatic call you accepted despite doing it differently in Java — `:132`
- [ ] What a **mentee taught you** — `:177`

### 01 · SDK ownership
- [ ] The SDK's exact **idempotency mechanism** (for the retry/double-charge probe) — `01_sdk_ownership.md:171`

### 08 · Conflict
- [ ] A clean **disagree-and-commit** instance where the committed-against decision then proved wrong (backup incident) — `08_conflict_disagreement.md:254`

### 09 · Failure
- [ ] A specific **later save** — recovering from artifacts written under the bad scheme — `09_failure_mistake.md:99,144`

### 11 · Career gap
- [ ] **Track-completion reality check** against the `PROGRESS.md` files (make sure claims are live/truthful) — `11_career_gap.md:93,131`
- [ ] Decide the **true honest answer** on the gap and hold it — `:121`
- [ ] Name the **genuinely missing part** honestly — `:155`
- [ ] A real, specific **reflection** on how you plan/pace long self-study — `:159`

---

## 3. Verify near interview time (not blockers now)

Loop-format reminders — re-check ~1 month before each process; formats drift.
- [ ] Uber loop format — `behavioral/firm_specific/uber.md:4`
- [ ] Amazon loop format — `behavioral/firm_specific/amazon.md:4`
- [ ] HFT per-firm process + dedicated fit round — `behavioral/firm_specific/hft.md:5,102`
- [ ] Databricks loop format + comp/growth-equity framing — `behavioral/firm_specific/databricks.md:3,70`
- [ ] Career-gap honest summary — re-check at interview time — `11_career_gap.md:43`

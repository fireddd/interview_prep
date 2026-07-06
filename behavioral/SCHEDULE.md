# Behavioral & Fit — Study Schedule

**Target loops**: Uber / Databricks senior+staff behavioral rounds; DE Shaw fit
conversations; Optiver / IMC / HRT / Jump "why trading" and culture screens.

**Format**: 4 phases. Unlike the technical tracks, this one is **draft early,
polish forever** — stories are written once but rehearsed on a spaced cadence
until the loop. Budget: ~2 focused sessions per phase for drafting/verification,
then ~20 minutes of out-loud reps per week from Phase 3 onward.

**Timing note**: interviews target ~May 2027. Fact verification (Phase 2) has a
hard dependency on access to old PhonePe/Zamp artifacts (Slack, PRs, dashboards,
ex-colleagues) — the longer you wait, the colder those trails get. **Do Phase 2
early even if you defer everything else.**

---

## How to Use This Track

```
Rhythm:
  Session 1 → read a story file end-to-end; rewrite the STAR draft in your own
              spoken voice; flag every fact you can't personally stand behind.
  Session 2 → chase the [FILL]/[VERIFY] items; update the file with real numbers.
  Phase end → Claude quizzes you verbally: cold prompts, timed 2-minute answers,
              then the 3-level probe drill from the story files.
Ongoing   → out-loud reps per rehearsal_protocol.md; never let a story go
            4+ weeks without being spoken aloud.
```

---

## Fast-Track Order (highest interview-yield first)

1. **Tell me about yourself** (`probes/tell_me_about_yourself.md`) — asked in
   literally every round of every loop; the quant+payments+AI trio version
   already exists and needs compression + reps, not drafting.
2. **Career-gap narrative** (`story_bank/11_career_gap.md`) — guaranteed
   question in May 2027; the answer must be reflexive, not composed on the spot.
3. **SDK ownership** (`story_bank/01_sdk_ownership.md`) — the biggest-scope
   story; answers ownership, impact, mentorship, and cross-team prompts.
4. **Conflict + failure scaffolds** (`08`, `09`) — the two categories you cannot
   currently answer at all; both need a real incident chosen and drafted.
5. **hft.md why-trading** — for the stretch loops, this one answer is the round.

---

## Phase 1 — Foundation Stories (draft + own-voice rewrite)

The five stories with the strongest existing evidence. Goal: STAR drafts that
sound spoken, with every decision-point ("my call was…") made explicit.

| # | Story | File |
|---|-------|------|
| 1 | B2B PG SDK ownership → ~$1M revenue | `story_bank/01_sdk_ownership.md` |
| 2 | OMX DR drill — operational leadership | `story_bank/02_dr_drill.md` |
| 3 | Epoch migration — risky migration under load | `story_bank/03_epoch_migration.md` |
| 4 | Career-gap narrative | `story_bank/11_career_gap.md` |
| 5 | Tell-me-about-yourself compression | `probes/tell_me_about_yourself.md` |

## Phase 2 — Fact Verification + Remaining Stories

Chase every `[FILL]`/`[VERIFY]` marker across Phase 1 files; draft the rest.

| # | Story | File |
|---|-------|------|
| 6 | RBAC at Langfuse — influence without authority / open source | `story_bank/04_langfuse_rbac.md` |
| 7 | Actions Hub modular migration — architecture leadership | `story_bank/05_actions_hub.md` |
| 8 | Browser agent — 0→1 under ambiguity | `story_bank/06_browser_agent.md` |
| 9 | MS valuation-adjustment automation | `story_bank/07_ms_va_automation.md` |
| 10 | Mentorship — SDKs across languages | `story_bank/10_mentorship_sdks.md` |
| — | Verification sweep: all metrics checklists closed or consciously dropped | all files |

## Phase 3 — The Hard Two + Probe Banks

The categories with no ready-made story. These take the longest because the
first job is *choosing* the incident honestly.

| # | Item | File |
|---|------|------|
| 11 | Conflict/disagreement story — choose + draft | `story_bank/08_conflict_disagreement.md` |
| 12 | Failure/mistake story — choose + draft | `story_bank/09_failure_mistake.md` |
| 13 | Work all 7 probe banks: answer each prompt out loud mapping to a story | `probes/*.md` |

## Phase 4 — Firm Targeting + Compression + Reps

| # | Item | File |
|---|------|------|
| 14 | Uber loop mapping — which story answers which axis | `firm_specific/uber.md` |
| 15 | Databricks loop mapping | `firm_specific/databricks.md` |
| 16 | HFT fit: why-trading, pressure, compensation honesty | `firm_specific/hft.md` |
| 17 | All 11 stories compressed to 2-minute spoken outlines, timed | all story files |
| 18 | Full mock loop: Claude runs a simulated 45-min behavioral round | `rehearsal_protocol.md` |

---

## Maintenance cadence (Phase 4 → loop day)

- **Weekly**: 3 stories out loud, timed, rotating so all 11 cycle every ~4 weeks.
- **Monthly**: one simulated behavioral round (mixed prompts, live follow-ups).
- **2 weeks pre-loop**: re-verify any number older than 6 months; re-time every
  compression; run firm-specific mapping for the actual company.

# Weekly Review

Each week: a rating out of 10 up top, then the evidence it was derived from.
Newest week at the top.

**Written automatically** every Friday at 22:00 IST by
`.github/workflows/weekly-review.yml` → `scripts/weekly_review.sh`, on GitHub's
servers, so it lands whether or not there's a session that week. That is the
point: the review used to be hand-written and quietly stopped happening.

## The bar is backtracked from the targets

The rubric is not calibrated against how a week *felt*, or against a
weekend pace. It is calibrated backwards from two dates:

| Target | Interview-ready by | Weeks from 2026-08-01 |
|--------|--------------------|------------------------|
| **DE Shaw / Uber** | 2027-02-01 | ~26 |
| **Jane Street** | 2028-02-01 | ~78 |

The nearer date binds. In 26 weeks Stage 0 has to be finished, the matching
engine has to be *built* (Stages 1–5), and the design/DSA surface has to be at
senior bar. A week that does not move that cannot score respectably, however
busy it was. Every section carries a **Runway** line so the remaining count is
never abstract, and a **Track record** line so a run of bad weeks is visible in
one place.

## Rating rubric (out of 10)

| Band | Meaning |
|------|---------|
| 9–10 | Jane Street pace — real engine code shipped, across multiple days, with depth written down |
| 7–8  | DE Shaw / Uber pace. Fine for Feb 2027; **not** enough for 2028 |
| 5–6  | Below the pace the 6-month date requires. On this trajectory you interview under-prepared |
| 3–4  | Off-pace — nothing you could put in front of an interviewer |
| 1–2  | A wasted week. This is where LeetCode-only weeks live |
| 0    | Nothing recorded at all |

### Sub-scores and their weights

Five sub-scores feed the overall number. They are **weighted, not averaged** —
the old flat mean let curriculum volume drown out the fact that the portfolio
piece hadn't moved.

| Attribute | Weight | Measured on | Why this proxy |
|-----------|--------|-------------|----------------|
| **Flagship** | ×4 | Lines into `shubhransh/matching_engine/`; `lld/` gives partial credit **capped at 5** | The engine is what gets the interview. Studying is not building — 8000 lines of lessons read is still not a matching engine |
| **Speed** | ×1 | New lesson files landed | Pace against the curriculum. Weight 1 because it's the least load-bearing signal against the targets — and LeetCode no longer counts here |
| **Consistency** | ×2 | Days **work landed**, out of 7 | One big Saturday is not a week. A LeetCode solve no longer makes a day "active" |
| **Depth** | ×2 | Lines added to `content/` `exercises/` `capstone/` | Reading leaves no trace; writing the lesson proves it landed |
| **Ship** | ×2 | Commits, and how many days they span | Output that actually landed in git |

### Hard caps

Caps are statements about the targets, not penalty knobs. The lowest applicable
one wins.

| Condition | Ceiling |
|-----------|---------|
| Engine untouched 6+ weeks | **4** |
| No matching-engine code shipped this week | **6** |
| Worked on fewer than 2 distinct days | **5** |
| Zero commits | **1** |
| Nothing recorded at all | **0** |

### LeetCode is not scored

At 794 solved / 1734 rating, volume is not the gap — so it contributes **zero
points** and cannot make a day count as active. It stays in the evidence block
as context only. A week of nothing but LeetCode scores **1/10**, deliberately.

Each section also lists **What was missing** — the specific thresholds that
weren't cleared, worst first — so the number is actionable rather than just
discouraging.

The scores are deliberately mechanical. A number derived from evidence and
published on time beats a better number that never gets written, and an
automatic score has the one property a self-assessment never does: it does not
negotiate.

<!-- WEEKLY-REVIEW:INSERT-BELOW — the weekly job inserts new sections immediately under this line -->

## Week 26 · 2026-12-26 → 2027-01-01

**Overall: 1/10**

> A wasted week. 4 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 4 weeks to DE Shaw / Uber (2027-02-01) · 56 weeks to Jane Street (2028-02-01)
**Track record:** 24 weeks scored · mean 0.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 6 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (25w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 4 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 6 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (25w ago)
- LeetCode: 6 solved across 4 day(s) — _not scored, not the gap_

---

## Week 25 · 2026-12-19 → 2026-12-25

**Overall: 1/10**

> A wasted week. 5 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 5 weeks to DE Shaw / Uber (2027-02-01) · 57 weeks to Jane Street (2028-02-01)
**Track record:** 23 weeks scored · mean 0.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 10 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (24w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 5 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 10 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (24w ago)
- LeetCode: 10 solved across 4 day(s) — _not scored, not the gap_

---

## Week 24 · 2026-12-12 → 2026-12-18

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 6 weeks to DE Shaw / Uber (2027-02-01) · 58 weeks to Jane Street (2028-02-01)
**Track record:** 22 weeks scored · mean 0.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (23w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 6 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (23w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 23 · 2026-12-05 → 2026-12-11

**Overall: 1/10**

> A wasted week. 7 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 7 weeks to DE Shaw / Uber (2027-02-01) · 59 weeks to Jane Street (2028-02-01)
**Track record:** 21 weeks scored · mean 0.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 5 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (22w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 7 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 5 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (22w ago)
- LeetCode: 5 solved across 2 day(s) — _not scored, not the gap_

---

## Week 22 · 2026-11-28 → 2026-12-04

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 8 weeks to DE Shaw / Uber (2027-02-01) · 60 weeks to Jane Street (2028-02-01)
**Track record:** 20 weeks scored · mean 0.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (21w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 8 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (21w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 21 · 2026-11-21 → 2026-11-27

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 9 weeks to DE Shaw / Uber (2027-02-01) · 61 weeks to Jane Street (2028-02-01)
**Track record:** 19 weeks scored · mean 0.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (20w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 9 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (20w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 20 · 2026-11-14 → 2026-11-20

**Overall: 1/10**

> A wasted week. 10 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 10 weeks to DE Shaw / Uber (2027-02-01) · 62 weeks to Jane Street (2028-02-01)
**Track record:** 18 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 2 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (19w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 10 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 2 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (19w ago)
- LeetCode: 2 solved across 1 day(s) — _not scored, not the gap_

---

## Week 19 · 2026-11-07 → 2026-11-13

**Overall: 1/10**

> A wasted week. 11 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 11 weeks to DE Shaw / Uber (2027-02-01) · 63 weeks to Jane Street (2028-02-01)
**Track record:** 17 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 3 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (18w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 11 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 3 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (18w ago)
- LeetCode: 3 solved across 2 day(s) — _not scored, not the gap_

---

## Week 18 · 2026-10-31 → 2026-11-06

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 12 weeks to DE Shaw / Uber (2027-02-01) · 64 weeks to Jane Street (2028-02-01)
**Track record:** 16 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (17w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 12 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (17w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 17 · 2026-10-24 → 2026-10-30

**Overall: 1/10**

> A wasted week. 13 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 13 weeks to DE Shaw / Uber (2027-02-01) · 65 weeks to Jane Street (2028-02-01)
**Track record:** 15 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 8 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (16w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 13 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 8 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (16w ago)
- LeetCode: 8 solved across 2 day(s) — _not scored, not the gap_

---

## Week 16 · 2026-10-17 → 2026-10-23

**Overall: 1/10**

> A wasted week. 14 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 14 weeks to DE Shaw / Uber (2027-02-01) · 66 weeks to Jane Street (2028-02-01)
**Track record:** 14 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 1 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (15w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 14 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 1 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (15w ago)
- LeetCode: 1 solved across 1 day(s) — _not scored, not the gap_

---

## Week 15 · 2026-10-10 → 2026-10-16

**Overall: 1/10**

> A wasted week. 15 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 15 weeks to DE Shaw / Uber (2027-02-01) · 67 weeks to Jane Street (2028-02-01)
**Track record:** 13 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 1 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (14w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 15 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 1 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (14w ago)
- LeetCode: 1 solved across 1 day(s) — _not scored, not the gap_

---

## Week 14 · 2026-10-03 → 2026-10-09

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 16 weeks to DE Shaw / Uber (2027-02-01) · 68 weeks to Jane Street (2028-02-01)
**Track record:** 12 weeks scored · mean 0.9/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (13w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 16 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (13w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 13 · 2026-09-26 → 2026-10-02

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 17 weeks to DE Shaw / Uber (2027-02-01) · 69 weeks to Jane Street (2028-02-01)
**Track record:** 11 weeks scored · mean 1.0/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (12w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 17 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (12w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 12 · 2026-09-19 → 2026-09-25

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 18 weeks to DE Shaw / Uber (2027-02-01) · 70 weeks to Jane Street (2028-02-01)
**Track record:** 10 weeks scored · mean 1.1/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (11w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 18 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (11w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 11 · 2026-09-12 → 2026-09-18

**Overall: 1/10**

> A wasted week. 19 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 19 weeks to DE Shaw / Uber (2027-02-01) · 71 weeks to Jane Street (2028-02-01)
**Track record:** 9 weeks scored · mean 1.2/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 2 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (10w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 19 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 2 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (10w ago)
- LeetCode: 2 solved across 1 day(s) — _not scored, not the gap_

---

## Week 10 · 2026-09-05 → 2026-09-11

**Overall: 1/10**

> A wasted week. 20 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 20 weeks to DE Shaw / Uber (2027-02-01) · 72 weeks to Jane Street (2028-02-01)
**Track record:** 8 weeks scored · mean 1.2/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 7 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (9w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 20 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 7 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (9w ago)
- LeetCode: 7 solved across 1 day(s) — _not scored, not the gap_

---

## Week 9 · 2026-08-29 → 2026-09-04

**Overall: 0/10**

> Zero. This week did not happen.

**Runway:** 21 weeks to DE Shaw / Uber (2027-02-01) · 73 weeks to Jane Street (2028-02-01)
**Track record:** 7 weeks scored · mean 1.3/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 0 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (8w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 21 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (8w ago)
- LeetCode: 0 solved across 0 day(s) — _not scored, not the gap_

---

## Week 8 · 2026-08-22 → 2026-08-28

**Overall: 1/10**

> A wasted week. 22 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 22 weeks to DE Shaw / Uber (2027-02-01) · 74 weeks to Jane Street (2028-02-01)
**Track record:** 6 weeks scored · mean 1.5/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 8 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (7w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 22 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 8 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (7w ago)
- LeetCode: 8 solved across 2 day(s) — _not scored, not the gap_

---

## Week 7 · 2026-08-15 → 2026-08-21

**Overall: 1/10**

> A wasted week. 23 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 23 weeks to DE Shaw / Uber (2027-02-01) · 75 weeks to Jane Street (2028-02-01)
**Track record:** 5 weeks scored · mean 1.6/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 6 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (6w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 23 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 6 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (6w ago)
- LeetCode: 6 solved across 2 day(s) — _not scored, not the gap_

---

## Week 6 · 2026-08-08 → 2026-08-14

**Overall: 4/10**

> Off-pace. Nothing here is something you could put in front of an interviewer.

**Runway:** 24 weeks to DE Shaw / Uber (2027-02-01) · 76 weeks to Jane Street (2028-02-01)
**Track record:** 4 weeks scored · mean 1.8/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 5/10 | 0 lines into `shubhransh/matching_engine/` · 206234 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 3 LeetCode _(not scored)_ |
| Consistency | 4/10 | 2 of 7 days active |
| Depth | 3/10 | 1957 lines added to content/exercises |
| Ship | 5/10 | 14 commit(s) across 2 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (5w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Write ≥3000 lines of content/exercises** (this week: 1957). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **14** across 2 day(s)
  - README: perf and bcc do not work in the suggested container
  - Add firm questions, tool routing, more scenarios; fix 21 review defects
  - Extend linux_practical with senior/staff internals and incident scenarios
  - Add linux_practical track: shell, filesystem, and live-debugging questions
  - Add firm questions, tool routing, more scenarios; fix 21 review defects
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (5w ago)
- LeetCode: 3 solved across 2 day(s) — _not scored, not the gap_

---

## Week 5 · 2026-08-01 → 2026-08-07

**Overall: 1/10**

> A wasted week. 25 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 25 weeks to DE Shaw / Uber (2027-02-01) · 77 weeks to Jane Street (2028-02-01)
**Track record:** 3 weeks scored · mean 1.0/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 10 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (4w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 25 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 10 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (4w ago)
- LeetCode: 10 solved across 4 day(s) — _not scored, not the gap_

---

## Week 4 · 2026-07-25 → 2026-07-31

**Overall: 1/10**

> A wasted week. 26 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 26 weeks to DE Shaw / Uber (2027-02-01) · 78 weeks to Jane Street (2028-02-01)
**Track record:** 2 weeks scored · mean 1.0/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 3 LeetCode _(not scored)_ |
| Consistency | 2/10 | 1 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 2/10 | 1 commit(s) across 1 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (3w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 1 this week. One session a week does not reach 2027-02-01 in 26 weeks.
- **Land ≥10 commits** (this week: 1) — that is the Ship 5/10 line.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.

**Evidence**
- Commits: **1** across 1 day(s)
  - dsa: add advanced-topics question bank (14 topics, 348 problems)
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (3w ago)
- LeetCode: 3 solved across 1 day(s) — _not scored, not the gap_

---

## Week 3 · 2026-07-18 → 2026-07-24

**Overall: 1/10**

> A wasted week. 27 weeks left to DE Shaw / Uber and one of them is gone.

**Runway:** 27 weeks to DE Shaw / Uber (2027-02-01) · 79 weeks to Jane Street (2028-02-01)
**Track record:** 1 week scored · mean 1.0/10 · 0 at target pace (≥7) · 0 at top pace (≥9)

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | 0/10 | 0 lines into `shubhransh/matching_engine/` · 0 into `lld/` |
| Speed | 0/10 | 0 new lesson file(s) · 5 LeetCode _(not scored)_ |
| Consistency | 0/10 | 0 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
- **Ship matching-engine code.** Untouched since 2026-07-04 (2w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not.
- **Work on ≥2 distinct days.** 0 this week. One session a week does not reach 2027-02-01 in 27 weeks.
- **Write ≥3000 lines of content/exercises** (this week: 0). Reading leaves no trace; only writing proves the theory landed.
- **LeetCode is not the gap.** 5 solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what Jane Street is testing.

**Evidence**
- Commits: **0** across 0 day(s)
  - none
- New lessons: 0
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly — last touched 2026-07-04 (2w ago)
- LeetCode: 5 solved across 3 day(s) — _not scored, not the gap_

---

## Week 2 · 2026-07-11 → 2026-07-17

**Rating (mid-week — finalize at week's end):** _ /10 — Scope _/Depth _/Ship _

**Planned**
- Continue `lld/phase0_python_oop`: Days 3–6 (OOP features, first-class functions, idioms, imports). Run every file; do the exercises.

**Done** _(as of 2026-07-14)_
- **Day 3** (Python-Specific OOP: property/dataclass/ABC/`Protocol`/multiple inheritance & MRO) — content + exercises ✅ _(exercises may have mistakes / be incomplete — not blocking)._
- Deepened + condensed the `day_03` docs: property-object mechanics (setter/deleter, cache-invalidation deleter), **@dataclass vs Pydantic** (+ `pydantic.dataclasses`), **cooperative MI** (super()/MRO, `**kwargs` pack/unpack peel-and-forward, consumed-arg vs shared-`self`); added a pop-quiz Q on MRO-resolution failure.
- **Day 4** (First-Class Functions & Closures) — content + exercises ✅. Deepened `day_04` well past the bar: closures (`nonlocal` vs `global`), the late-binding loop gotcha (*why* + default-arg and factory fixes), the decorator-factory 3-layer desugaring, and the class-decorator-on-a-method **descriptor gotcha** (why `__get__` is needed to bind `self`) + decorator chaining order. Added a `Validator` callable-class solution alongside the closure; +4 pop-quiz Qs (nonlocal/global, late-binding, decorator desugaring, pipeline/`*args`).
- **Depth audit of the whole `lld/` track** — graded all 88 content files against the `day_04` bar (why + mechanism + named gotcha + mental model), then deepened ~25 thin/OK files (fanned across 4 agents) and fixed **4 latent bugs**: elevator `_update_direction` straddle-stall, booking-hold `HOLD_TTL` never swept, parking "nearest"=first-fit + unbuilt thread-safety honesty, idempotency check-then-act double-charge. 198 lld tests green. Stripped answer-leak `x` markers from phase-0 exercise quizzes.
- Also this week: authored a **CPython + "why NumPy beats loops"** lesson (phase7 `day_52b`); ran a 6-agent ambiguity sweep and fixed 11 flagged references across tracks.

**Notes / blockers**
- Next: Day 5 (Python idioms that replace patterns).

---

## Week 1 · 2026-07-04 → 2026-07-10

**Rating (provisional — finalize at week's end):** ~7/10 — Scope 2/Depth 9/Ship 6
- **Scope:** 2 of the planned 6 phase-0 lessons — behind the "all 6" plan, but on the ~2-lessons/weekend pace.
- **Depth:** strong — went well past the surface on dunders/decorator internals.
- **Ship:** committed real work (exercise attempt + doc improvements), but the matching-engine build hasn't started (still Stage 0 content).

**Planned** — learn it properly, no rushing.
- Work through **`lld/phase0_python_oop`** (all 6): classes, dunders, OOP features,
  first-class functions, idioms, imports/packages. Run every file; do the exercises.
- Goal: fluency in the object model, not coverage speed. Design sketch comes later,
  after phases 0–5.

**Done** _(as of 2026-07-09, week ends 07-10)_
- **Day 1** (Classes vs Java) — content + exercise ✅
- **Day 2** (Dunder methods) — all 7 sections + exercises (Money/Playlist/Timer/Counter) ✅
- Deep-dived beyond the lesson: `__call__`-as-decorator flow (class→instance→wrapper, 3 layers), class-decorator metadata loss + `functools.update_wrapper`, parameterized-decorator layering.
- Content contributed to the docs: moved `__exit__` param explanation before the code; added `__call__` "why we need it" + full RateLimiter decorator-flow walkthrough.
- Repo hygiene: stripped answer-leak `X` markers from LLD quiz options (7 exercise files); removed retired Actions Hub story; synced branch with main.

**Notes / blockers**
- My Exercise-1 Money attempt has 3 bugs to fix: `raise NotImplemented` → `return`, inverted `isinstance` guard, stray `from operator import and_`.
- Next: Day 3 (property/dataclass/ABC/Protocol/MRO).

---

<!-- Template for a new week — copy above this line:

## Week N · YYYY-MM-DD → YYYY-MM-DD

**Rating:** _ /10 — Scope _/Depth _/Ship _

**Planned**
-

**Done**
-

**Notes / blockers**
-

-->

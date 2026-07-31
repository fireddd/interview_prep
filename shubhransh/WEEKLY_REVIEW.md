# Weekly Review

Each week: a rating out of 10 up top, then the evidence it was derived from.
Weekend-paced (~1–2 productive sessions/week), so the bar is **consistency +
real building**, not volume. Newest week at the top.

**Written automatically** every Friday at 22:00 IST by
`.github/workflows/weekly-review.yml` → `scripts/weekly_review.sh`, on GitHub's
servers, so it lands whether or not there's a session that week. That is the
point: the review used to be hand-written and quietly stopped happening.

## Rating rubric (out of 10)

| Band | Meaning |
|------|---------|
| 9–10 | Hit the plan **and** shipped/built something real (code committed, not just read) |
| 7–8  | Solid week — most of the plan done, some hands-on work |
| 5–6  | Showed up, but mostly passive (read content, little/no building) |
| 3–4  | Token effort — a little, easily distracted |
| 0–2  | Nothing / skipped |

Four sub-scores feed the overall number, each out of 10 and each measured on
something git or the LeetCode capture can see:

| Attribute | Measured on | Why this proxy |
|-----------|-------------|----------------|
| **Speed** | New lesson files landed · LeetCode solved | Pace against the curriculum, not effort spent |
| **Consistency** | Distinct days touched, out of 7 | Catches the one-big-Saturday pattern; 2 days already scores 6 at this pace |
| **Depth** | Lines added to `content/` `exercises/` `capstone/` | Reading leaves no trace in git; writing a lesson does |
| **Ship** | Commits, and how many days they span | Building beats consuming |

Overall is their mean, and **a week of reading with zero commits caps at 6** —
the rule the hand-written reviews already used.

The scores are deliberately mechanical. A number derived from evidence and
published on time beats a better number that never gets written.

<!-- WEEKLY-REVIEW:INSERT-BELOW — the weekly job inserts new sections immediately under this line -->

## Week 4 · 2026-07-25 → 2026-07-31

**Overall: 3/10** — auto-scored from the week's evidence.

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Speed | 3/10 | 0 new lesson file(s) · 3 LeetCode solved |
| Consistency | 4/10 | 1 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 3/10 | 1 commit(s) across 1 day(s) |

**Evidence**
- LeetCode: **3** solved across 1 day(s)
- Commits: **1** across 1 day(s)
  - dsa: add advanced-topics question bank (14 topics, 348 problems)
- New lessons:
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly

---

## Week 3 · 2026-07-18 → 2026-07-24

**Overall: 3/10** — auto-scored from the week's evidence.

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Speed | 3/10 | 0 new lesson file(s) · 5 LeetCode solved |
| Consistency | 7/10 | 3 of 7 days active |
| Depth | 0/10 | 0 lines added to content/exercises |
| Ship | 0/10 | 0 commit(s) across 0 day(s) |

**Evidence**
- LeetCode: **5** solved across 3 day(s)
- Commits: **0** across 0 day(s)
  - none
- New lessons:
  - none
- Matching engine: Stage 0 — learn the LLD fundamentals properly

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

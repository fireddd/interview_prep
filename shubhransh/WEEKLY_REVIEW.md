# Weekly Review

Each week: what was planned, what actually got done, and an honest rating.
Weekend-paced (~1–2 productive sessions/week), so the bar is **consistency +
real building**, not volume. Newest week at the top.

## Rating rubric (out of 10)

| Band | Meaning |
|------|---------|
| 9–10 | Hit the plan **and** shipped/built something real (code committed, not just read) |
| 7–8  | Solid week — most of the plan done, some hands-on work |
| 5–6  | Showed up, but mostly passive (read content, little/no building) |
| 3–4  | Token effort — a little, easily distracted |
| 0–2  | Nothing / skipped |

Three sub-scores feed the number: **Scope** (did you do the planned work),
**Depth** (quality, not skim), **Ship** (did you build/commit vs only consume).
Building beats reading. A week of reading with zero commits caps at ~6.

---

## Week 2 · 2026-07-11 → 2026-07-17

**Planned** (carried from Week 1)
- Phase 0 **Day 3** (`property`/`dataclass`/ABC/`Protocol`/MRO), keep moving through
  phases 0–5, then **start the matching engine** (Stage 0 → Stage 1 design sketch).

**Done** — pivoted entirely into a **curriculum-completeness sweep** instead:
- Ran a full repo completeness review (content / quiz / recall / exercises across every track).
- **ai_systems**: closed the exercises + pop-quiz gap (16 exercises, 5 quizzes) and added a
  new "how an LLM works under the hood" lesson (day_02b).
- Added the missing structures & lessons across ai_systems + dbms: **HNSW, HyperLogLog,
  skip list, count-min sketch; vector databases; model adaptation / LoRA; feature stores;
  LLM security / prompt injection; semantic caching; LLM observability**.
- **devtools** brought to full parity (capstone + pop_quiz + recall on all 4 phases).
- **system_design/phase6** exercises + a capstone.
- cpp graded warning-clean (then reverted by choice).
- ~7 PRs, ~40 new runnable files, every track's test harness green.

**Rating: 6/10 — Scope 4 / Depth 7 / Ship 8**
- **Scope (4):** none of the *planned* work happened. Day 3 OOP didn't advance, and the
  matching engine (Stage 0, flagged "next" since 07-04) still hasn't started. The whole
  week was unplanned.
- **Depth (7):** the curriculum authored is genuinely deep and verified — every file runs,
  harnesses green — and the gaps you spotted (vector DBs, probabilistic structures, prompt
  injection) show real command of the AI-systems landscape. But your own *hands-on*
  skill-building was ~zero.
- **Ship (8):** a large amount shipped and merged — real, tested, committed. That's the
  rubric's top signal. Docked because it's content authored *at your direction*, not you
  building your own project/reps.

**Honest note / blocker**
- The risk this week: **polishing the gym instead of lifting.** The repo is materially
  stronger and much better to study from — real, compounding value — but it was Claude
  writing content while you steered, not you building or practicing. The point of the repo
  is *your* readiness, and the flagship personal build keeps getting deferred.
- Next week, protect the study plan **first**: do Day 3 OOP and actually start
  matching-engine Stage 1 (the design sketch) *before* any more curriculum work. Cap
  further completeness polishing at one session — the remaining gaps (cpp warnings,
  cuckoo/t-digest/roaring) are low-priority and can wait.

---

## Week 1 · 2026-07-04 → 2026-07-10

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

**Rating (provisional — finalize at week's end):** ~7/10
- **Scope:** 2 of the planned 6 phase-0 lessons — behind the "all 6" plan, but on the ~2-lessons/weekend pace.
- **Depth:** strong — went well past the surface on dunders/decorator internals.
- **Ship:** committed real work (exercise attempt + doc improvements), but the matching-engine build hasn't started (still Stage 0 content).

**Notes / blockers**
- My Exercise-1 Money attempt has 3 bugs to fix: `raise NotImplemented` → `return`, inverted `isinstance` guard, stray `from operator import and_`.
- Next: Day 3 (property/dataclass/ABC/Protocol/MRO).

---

<!-- Template for a new week — copy above this line:

## Week N · YYYY-MM-DD → YYYY-MM-DD

**Planned**
-

**Done**
-

**Rating:** _ /10 — Scope _/Depth _/Ship _

**Notes / blockers**
-

-->

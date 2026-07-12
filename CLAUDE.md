# CLAUDE.md — working rules for this repo

This is Shubhransh's interview-prep repo. Read these rules before making changes.
They encode mistakes already made — don't repeat them.

## 1. Curriculum vs. personal work — the core separation

- **Learning-track folders** (`lld/`, `concurrency/`, `os/`, `networks/`,
  `system_design/`, `dbms/`, `quant/`, `cpp/`, `ai_systems/`, `infra/`, `auth/`,
  `devtools/`, `behavioral/`, …) are the **study curriculum**. Their
  `PROGRESS.md` files are **curriculum checklists only** — a blank day-by-day
  grid. Keep them impersonal.
- **`shubhransh/`** is **Shubhransh's personal workspace**. All of *his* progress,
  reflections, ratings, and projects live here.

## 2. GOLDEN RULE: personal progress goes in `shubhransh/`, never in a learning folder

Anything about *what Shubhransh did / completed / is working on / how a week went*
belongs in the `shubhransh/` folder — **never** in a learning-track `PROGRESS.md`.

Homes for personal progress:
- `shubhransh/PROGRESS.md` — running dated log ("what I did / next"), **newest on top**.
- `shubhransh/WEEKLY_REVIEW.md` — weekly planned-vs-done + honest **/10** rating
  (sub-scores: Scope / Depth / Ship).
- `shubhransh/README.md` — workspace overview.
- `shubhransh/matching_engine/` — active build #1.

Do **NOT**:
- Mark day completions, dates, or personal notes in learning-folder `PROGRESS.md`.
- Add weekly check-in logs to learning-folder files.

When he says "update the tracker" / "mark my progress" / "log the week," edit
files under `shubhransh/`.

## 3. Update the progress log on EVERY push

**Whenever you push commits to git, update `shubhransh/PROGRESS.md` in the same
push** — add a newest-on-top entry describing what was done and the next step.
If the work completes a day/phase, also update `shubhransh/WEEKLY_REVIEW.md` and
any relevant stage tracker (e.g. the matching-engine stage list). Never push
substantive work without recording it in the personal log.

**Automated daily capture + reminder:** `.github/workflows/daily-capture.yml` runs on
GitHub's servers at **21:00 IST** (laptop-independent) and appends a row to the *Daily
auto-capture* table in `PROGRESS.md` — that day's LeetCode solves (public API) + repo
commits — then sends the single daily prep-nudge Telegram (it replaced the old
quote-based reminder in `fireddd/interview-reminder`). Bot commits are subject-prefixed
`daily-capture:`; leave the `<!-- AUTO-CAPTURE:INSERT-BELOW -->` marker in place (the job
inserts under it). This is the machine log; your hand-written running-log table above it
stays curated by you.

## 4. Git hygiene (this repo is edited from multiple sessions simultaneously)

- **Always confirm the current branch before editing/committing** — the working
  branch drifts between sessions. Default working branch: `shubhransh/matching-engine`.
- **Never bundle another session's uncommitted WIP into your commit.** `git status`
  first; stage only the files you changed (`git add <paths>`, not `git add -A`).
- Files here can change under you mid-edit — re-read before editing if a write fails.
- Sync with `main` when asked; resolve behavioral-story conflicts by taking the
  newer (main) versions unless told otherwise.

## 5. How Shubhransh works (respect this)

- **Depth over speed. No shortcuts.** Every lesson + every exercise; never suggest
  skimming/skipping to save time. Interviewing in 2027 — time is not the constraint,
  real learning is.
- **He builds it himself.** Claude is interviewer / design reviewer / idiom-explainer.
  Do not write his core logic for him. If he commits a buggy practice attempt and
  says keep it as-is, keep it verbatim — flag the bugs, don't silently fix them.
- **End-of-phase quiz convention:** no per-day quiz scores. At each phase/week
  boundary, quiz him verbally on that material.
- When adding teaching content, explain **why we need a concept and how it's used
  BEFORE introducing it** in code (his preferred doc style).

## 6. Study plan context

Lane: data/AI SWE (`STUDY_PLAN.md`). Prep window Jul 2026 → Mar 2027 (~26
weekends, compression-first). Primary targets Uber / DE Shaw; stretch Optiver /
IMC / HRT. `quant/` and `cpp/` are out of scope in the current lane unless the
HFT stretch is revived.

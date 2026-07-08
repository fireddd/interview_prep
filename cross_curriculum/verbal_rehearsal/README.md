# Verbal Rehearsal — closing the modality gap

_Every track in this repo teaches through silent reading and Python simulations. Real rounds are none of that: they are **spoken, timed, and interrupted**. System design happens at a whiteboard under live questioning; Optiver and IMC run arithmetic and market-making games out loud against a clock; machine coding is 90 minutes with an interviewer watching you narrate. This layer converts knowledge the repo already built into performance under those conditions._

## The modality-gap argument

Reading and speaking-under-a-clock are different skills with different failure modes:

1. **Recognition ≠ recall.** Reading an answer produces "yes, I know this." Producing it from a blank stare, in sentences, is a separate retrieval path — and it is the only path interviews test.
2. **The clock changes the algorithm.** With unlimited time you derive; with 6 seconds per arithmetic question or 45 minutes per design you must *restructure* (anchor-and-adjust, headline-first answers, timeboxed phases). That restructuring must itself be trained.
3. **Interruptions are the round.** Silent practice never trains recovering from "why not the other option?" mid-sentence, defending a trade-off you just committed to, or updating your design when a reveal invalidates it. Real interviewers do all three deliberately.
4. **Narration is scored.** In machine coding and design rounds, silent competence reads as absence. Speaking while thinking is a trained motor skill, not a personality trait.

Everything here assumes the underlying tracks are (being) studied properly — this is a rehearsal layer, not a shortcut past the content. Do the depth first; rehearse it out loud second.

## What's here → which real round it maps to

| Tool | Real round it rehearses | How to run |
|---|---|---|
| `design_drills/` (8 scripts) | 45-min HLD round with a live interviewer (Uber, Databricks, HFT, payments) | Open a Claude session, paste one drill file, say "run this drill as the interviewer" — answer OUT LOUD |
| `oral_quiz_runner.py` | Rapid-fire verbal screens and phase-end verbal quizzes | `python oral_quiz_runner.py --list`, then `--track quant -n 10`; speak each answer before grading |
| `math_sprint.py` | Optiver 80-in-8 / IMC timed arithmetic screens | `python math_sprint.py` (full sprint) or `-n 20 --minutes 3` warm-ups; say the answer before typing |
| `market_making_game.md` + `.py` | The at-the-table market-making game (Optiver/IMC/SIG/Jane Street) | Best: Claude-as-dealer per the .md; solo: `python market_making_game.py` |
| `machine_coding_shot_clock.md` | 90-min machine-coding round (PhonePe, Flipkart, Razorpay, Uber India...) | Follow the shot clock on an lld phase-8 problem, narrating throughout |
| `recall_runner.py` | Spaced-repetition retrieval of the *lessons themselves* (not interview Qs) — Leitner-scheduled so weak cards resurface fast | `python recall_runner.py --list`, then `--track <topic>`; retrieve OUT LOUD, then grade |

Companion pieces elsewhere in the repo: `cross_curriculum/mock_interview.py` (the full timed multi-section mock — this layer's tools slot into its cadence), `cross_curriculum/system_design_methodology.py` (the 45-min framework every design drill grades against), `quant/phase1_mental_math/capstone/` (the canonical 80-in-8 benchmark; `math_sprint.py` is its rehearsal twin with category analytics), and `lld/phase8_machine_coding/content/day_59_machine_coding_playbook.py` (the machine-coding rubric the shot clock enforces).

## Recall drill — by topic and subtopic

`recall_runner.py` drills the **lessons themselves** (the core concept/mechanism each day
taught) as spaced-repetition cards. `--track` takes a **repo-root path prefix**: pass a
bare track name to drill a whole **topic**, or `track/phase` to narrow to one **subtopic**.
Run everything from this directory:

```bash
cd cross_curriculum/verbal_rehearsal
```

**See what exists and what's due:**

```bash
python recall_runner.py --list          # every deck + due counts
python recall_runner.py --stats         # Leitner box distribution + due-now total
```

**Drill a whole topic** (all phases of one track — swap `lld` for `quant`, `ai_systems`, `os`, `networks`, `concurrency`, `system_design`, `infra`, `dbms`, `cpp`, …):

```bash
python recall_runner.py --track lld               # all due cards in lld
python recall_runner.py --track lld -n 15         # cap at 15 cards this session
```

**Drill one subtopic** (a single phase/week — the second path segment):

```bash
python recall_runner.py --track lld/phase1_solid
python recall_runner.py --track ai_systems/phase2_retrieval_rag -n 10
python recall_runner.py --track cpp/concurrency/week3_atomics_memory_model
```

**Ignore the schedule and drill every card** (cram before a round — doesn't touch spacing):

```bash
python recall_runner.py --cram --track lld/phase1_solid
```

**Everything due across all topics, then the whole-session view:**

```bash
python recall_runner.py --due           # all due cards, any track
```

Grading in-session: `[g]ood` promotes the card (longer interval), `[h]ard` holds it,
`[a]gain` sends it back to box 1 (see it next session). State lives in
`recall_state.json`, so the schedule survives across sessions.

## Weekly rehearsal cadence (weekend-paced)

The study plan carries the content load; rehearsal rides on top in small, regular doses. Rule of thumb: **rehearse material at least one phase behind where you're studying** — rehearsal is retrieval practice, not first contact.

**Weekdays (pick 2 evenings, ~15 min each)**
- One `math_sprint.py` warm-up (`-n 20 --minutes 3`), then one targeted rerun of the weak category it reports.
- One `oral_quiz_runner.py` session (`-n 8`) on a track you studied ≥1 week ago. Flag anything shaky with `c` for the next Claude session.

**Saturday (~60–75 min)**
- One full design drill from `design_drills/`, Claude as interviewer, strictly on the 45-min clock — then the self-review checklist and rubric debrief (~20 min).
- Rotate the drills; hit drill 07 (payments) early and re-run it until it grades ≥18/20 — home turf must be a weapon.

**Sunday (~30–45 min, alternate weeks)**
- Odd weeks: one market-making session (Claude-as-dealer if possible, else the `.py` dealer) + the 60-second spoken debrief.
- Even weeks: one full `math_sprint.py` 80-in-8 under exam conditions; log the score in `PROGRESS.md`.

**Once per phase boundary**
- The phase-end verbal quiz with Claude (repo convention) — use `oral_quiz_runner.py --track <that phase>` as the question source.
- Once lld phase 8 is done: one machine-coding shot-clock round per weekend replaces one of the above slots.

**After every session:** log it in `PROGRESS.md` here (score + one written weakness), and start the next session by re-drilling that weakness. Rehearsal without a logged debrief is just anxiety with extra steps.

## Session logs

All three tools write JSON logs to `session_logs/` (gitignored). To get Claude feedback on a session: paste the log into a Claude conversation and ask it to re-ask the flagged/failed questions and grade the spoken answers.

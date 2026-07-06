# Behavioral & Fit

The story track — the material that shows up in **senior/staff behavioral loops**
(Uber, Databricks) and **fit/motivation rounds** at trading firms (Optiver, IMC,
HRT, Jump). Every other track in this repo sharpens what you know; this one
sharpens the evidence that you've **operated at the level you're interviewing
for**. At senior+ the behavioral round is not a formality — it is where scope,
influence, and judgment are measured, and it is routinely the round that
separates "strong hire, senior" from "hire, mid-level" on otherwise identical
technical performance.

## Why behavioral is weighted differently at senior/staff

Junior behavioral rounds check for red flags. Senior/staff rounds score you on
explicit axes, and the interviewer is trained to drill three questions deep on
each:

| Axis | What they're really asking | The tell in a strong answer |
|------|---------------------------|------------------------------|
| **Scope** | Did you own an outcome bigger than your keyboard? | You name the blast radius: revenue, merchants, teams, services affected |
| **Influence** | Did you move people you didn't manage? | You changed a decision owned by another team/org, and can say *how* |
| **Ambiguity** | Were you handed a problem, or a solution? | The story starts before the requirements existed |
| **Conflict** | Can you disagree productively and commit? | A real disagreement with a named trade-off, not "we aligned quickly" |
| **Operational leadership** | What happens when it's on fire and you're in the room? | You ran the incident/drill/migration, made the go/no-go calls, and owned the follow-ups |

The single most common senior-loop failure mode: technically strong stories told
at the **wrong altitude** — all "what I coded", no "what I decided, who I moved,
what it changed". Every story in this track is drafted with the decision layer
made explicit: *what was YOUR call vs what you executed vs what you delegated.*

## Layout

```
behavioral/
  story_bank/           # 11 stories — one file each: hook, first-person STAR draft,
                        #   metrics-to-verify checklist, 3-level follow-up probes,
                        #   category mapping, 2-minute spoken-compression outline
  probes/               # question banks with answer STRUCTURES (not scripts):
                        #   staff scope, cross-team influence, conflict, failure,
                        #   prioritization, tell-me-about-yourself, why-leave/why-us
  firm_specific/        # uber.md, databricks.md, hft.md — loop shape, axes, story mapping
  rehearsal_protocol.md # out-loud timed reps; verbal quizzes at phase boundaries
  interview_questions.md# master probe list (firm-attributed, style-representative)
  SCHEDULE.md  PROGRESS.md
```

## How to use it (the pipeline)

Each story moves through four states, tracked in `PROGRESS.md`:

```
1. DRAFT      — read the story file; the STAR draft is written from real resume
                facts. Edit it until it sounds like you, not a document.
2. VERIFY     — every file has a "metrics to verify" checklist with [FILL]/[VERIFY]
                markers. Chase down each number (old Slack, PRs, dashboards, teammates).
                NEVER walk into a loop with an unverified number — interviewers at
                Uber/DE Shaw pull threads, and one soft number poisons the whole story.
3. COMPRESS   — collapse the full STAR into the 2-minute spoken outline at the
                bottom of each file. The written draft is 5+ minutes of material;
                the interview answer is 90–120 seconds with depth held in reserve
                for follow-ups.
4. REHEARSE   — out loud, timed, under simulated follow-up probes (see
                rehearsal_protocol.md). A story isn't done until you've survived
                the 3-level probe drill in each file without notes.
```

## Rules of the track

- **No invented facts.** Placeholders are marked `[FILL: …]` (you must supply)
  or `[VERIFY: …]` (plausible but must be confirmed before use). A story with
  unresolved markers is not interview-ready.
- **First person, spoken register.** Drafts are written the way you'd say them,
  not the way a resume reads. If a sentence can't be said out loud in one
  breath, split it.
- **Depth held in reserve.** The 2-minute version deliberately omits detail that
  the follow-up probes will surface. That's the design: interviewers reward
  answers that get deeper under pressure, not answers that front-load everything.
- **One story, many questions.** Each file lists which question categories it
  answers. Eleven stories cover ~40 distinct behavioral prompts; the mapping is
  the master index in `interview_questions.md`.

## Why this track for the loop

Uber's senior/staff loop has a dedicated behavioral round scored on their
values-plus-scope rubric; Databricks runs hiring-manager + cross-functional fit
rounds that probe ownership and customer impact; every HFT firm runs a
"why trading / why us / how do you handle pressure" screen where a wrong-footed
answer ends the process regardless of technical scores. The raw material here is
strong — SDK with ~$1M attributed revenue, a DR drill run across teams, a live
framework migration, an open-source RBAC contribution, quant lineage across
three firms — but raw material doesn't survive a probing interviewer.
Rehearsed, verified, compressed stories do.

See [`SCHEDULE.md`](SCHEDULE.md) and [`PROGRESS.md`](PROGRESS.md).

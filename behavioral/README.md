# Behavioral & Fit — Interview Prep

A complete, reusable prep track for **behavioral and hiring-manager rounds** — the "tell me about a
time…" loop that every company runs and that, at senior+ level, is routinely the round that decides
your level (or the offer) after otherwise-identical technical performance. The material here is
**firm-agnostic**: the frameworks, question banks, and answer structures work for Amazon, Google,
Meta, Uber, startups, and trading-firm fit rounds alike, with firm-specific overlays where the loop
shape differs.

> **Who this is for:** anyone preparing for a behavioral round. Everything in the top level is
> generic — bring your own stories. A fully worked personal example (one candidate's complete,
> filled-in bank) lives in [`shubhransh/`](shubhransh/) as a model; ignore it if you're using this
> for your own prep.

## Why behavioral is weighted heavily (and how it's scored)
Junior rounds check for red flags. **Senior/staff rounds score you on explicit axes**, and the
interviewer is trained to drill three follow-ups deep on each:

| Axis | What they're really asking | The tell in a strong answer |
|------|---------------------------|------------------------------|
| **Scope** | Did you own an outcome bigger than your keyboard? | You name the blast radius: revenue, users, teams, services affected |
| **Influence** | Did you move people you didn't manage? | You changed a decision owned by another team, and can say *how* |
| **Ambiguity** | Were you handed a problem, or a solution? | The story starts before the requirements existed |
| **Conflict** | Can you disagree productively and commit? | A real disagreement with a named trade-off, not "we aligned quickly" |
| **Judgment** | Do you make good calls under uncertainty? | You priced the options and knew which door was one-way |
| **Self-awareness** | Is your self-model accurate? | You own failure in the first sentence and extract a mechanism |

The most common senior-loop failure: technically strong stories told at the **wrong altitude** —
all "what I coded," no "what I decided, who I moved, what it changed." Fixing that is what
[`method.md`](method.md) is for.

## What's here

```
behavioral/
  README.md                        ← you are here
  method.md                        ← HOW to answer any behavioral question (STAR, altitude,
                                     one-way/two-way doors, delivery, failure modes) — read first
  amazon_leadership_principles.md  ← the 16 LPs, each with signal / red flags / a question bank.
                                     Amazon's rubric is the most-copied in tech; master it and you
                                     cover almost every behavioral loop
  interview_questions.md           ← master question bank by category, firm-attributed, LP-tagged
  probes/                          ← per-category answer STRUCTURES + question banks:
                                     staff-scope, cross-team influence, conflict, failure,
                                     prioritization, tell-me-about-yourself, why-leave/why-us
  firm_specific/                   ← loop shape + axes per firm: amazon, uber, databricks, hft
  story_bank/                      ← build YOUR bank: README (coverage matrix) + TEMPLATE
  rehearsal_protocol.md            ← out-loud, timed, probed practice — the "run the code" of this track
  SCHEDULE.md   PROGRESS.md        ← phased plan + tracker
  shubhransh/                      ← a fully worked personal example (one candidate's bank + facts)
```

## How to use it
1. **Read [`method.md`](method.md)** — the craft that makes everything else usable.
2. **Internalize [`amazon_leadership_principles.md`](amazon_leadership_principles.md)** — the 16
   principles, what each probes, and the previously-asked questions per principle.
3. **Build your bank** — [`story_bank/README.md`](story_bank/README.md) + `TEMPLATE.md`: draft 6–8
   flexible stories and map them to the coverage matrix.
4. **Work the [probe banks](probes/)** — for each category, learn the answer structure and map your
   own stories to the questions.
5. **Target the firm** — [`firm_specific/`](firm_specific/) for the loop shape and axes of your
   actual company.
6. **Rehearse** — [`rehearsal_protocol.md`](rehearsal_protocol.md): out loud, timed, under
   follow-up probes. A story you haven't spoken aloud against a clock doesn't count as prepared.

Track progress in [`PROGRESS.md`](PROGRESS.md); follow the phase order in [`SCHEDULE.md`](SCHEDULE.md).

## The rules of the track
- **No invented facts.** Interviewers pull threads; one soft number poisons a whole story.
- **First person, spoken register.** Outlines, not scripts — scripts die on the first follow-up.
- **Depth held in reserve.** The 2-minute answer omits detail the follow-ups will surface.
- **One story, many questions.** Reuse by re-framing which beat you emphasize.
- **Consistency across the loop.** Interviewers compare notes; your pitch, weakness, and why-leave
  answers must be stable.

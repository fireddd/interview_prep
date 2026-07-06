# Probe Bank — "Tell Me About Yourself"

Asked in every round of every loop — often five times in one onsite, by five
people who compare notes. It is not an icebreaker: it sets the frame every
subsequent question gets asked inside, and it's your one guaranteed chance to
choose your own narrative. The strong version already exists — the
**quant + payments infra + AI trio** — this file's job is structure,
compression, and per-audience tuning.

## The existing pitch (raw material — verified)

> Dual degree from BITS Pilani in Economics and Computer Science. Research at
> MIT Media Lab and UNSW Sydney. Runner-up at Citadel's Harvard-vs-MIT
> hackathon representing MIT; 2nd in India at WorldQuant's Spring Alphathon.
> Worked at AlphaGrep, WorldQuant, Morgan Stanley, PhonePe, and IBM. At
> PhonePe (online-merchants POD): authored the B2B payment-gateway Java SDK,
> ran the DR drill coordinating SREs to shorten RTO, owned the epoch migration,
> wrote epoch-cli. At Zamp: introduced RBAC at Langfuse, built the browser
> agent.

Good bones — it's a fact inventory. The interview version needs an *argument*:
why these three threads make one engineer, and why that engineer is in this
chair.

## The structure (90 seconds, four beats)

1. **The thesis (10s).** One sentence that makes the career make sense.
   Candidate: "I'm a systems engineer whose career has run through three
   worlds — quantitative finance, payments infrastructure at scale, and AI
   agents — and the throughline is building software where a wrong answer
   costs money."
2. **The proof, one beat per world (45s).** Not a chronology — a claim + its
   strongest evidence each:
   - *Quant*: Morgan Stanley FID strat (10+ valuation adjustments across
     desks), with AlphaGrep/WorldQuant lineage — signals traded live.
   - *Payments*: PhonePe online merchants — authored the public B2B PG Java
     SDK (~$1M attributed), ran the OMX DR drill, owned the Epoch migration.
   - *AI*: Zamp — RBAC contributed at Langfuse, led the Actions Hub re-
     architecture, designed the NL browser agent.
3. **The now (20s).** The gap-year planks — deliberate systems deep-skilling +
   the C++ matching engine (see story 11; keep consistent with it verbatim-
   level).
4. **The turn to them (15s).** Why THIS room: one sentence connecting the trio
   to the firm — different per company, prepared per company (see
   `../firm_specific/`).

## Per-audience tuning (same skeleton, different emphasis)

| Audience | Lead thread | Trim | The turn |
|----------|-------------|------|----------|
| **Uber** (senior/staff SWE) | Payments infra — scale, reliability, the DR drill | Quant to one clause | marketplace/payments systems where correctness is money |
| **Databricks** | AI-agents thread + open-source (Langfuse RBAC) | AlphaGrep detail | data+AI platform, OSS culture |
| **DE Shaw** | Quant + systems dual fluency | AI-agent detail slightly | technology-driven finance — both languages natively |
| **Optiver/IMC/HRT** | Quant lineage FIRST (WorldQuant → AlphaGrep → MS), then systems | Zamp to one sentence | the matching engine + why-trading (see hft.md) |
| **Recruiter screen** | Balanced trio, most compressed (45–60s) | everything secondary | enthusiasm + logistics-clean |

## Rules

- **Never exceed ~90 seconds** (45–60 for recruiter screens). The interviewer's
  next question comes from what you emphasized — long versions surrender that
  control.
- **Chronology is the enemy.** Thesis → proof → now → them. Anyone can recite
  their resume forward; the ordering IS the seniority signal.
- **Same skeleton every round of a loop.** Interviewers compare notes;
  emphasis may shift per interviewer, facts and thesis may not.
- **Every claim must have a story behind it** — the pitch is a table of
  contents for the story bank. Don't name-drop anything you can't take three
  levels deep (that's why hackathon/Alphathon credentials stay in the pitch
  only for quant audiences, where you can back them).

## Follow-up probes it must survive

1. "Three very different worlds — are you a generalist who'll leave in two
   years?" *(Answer: the throughline thesis, restated with the gap-year's
   aim at THIS role as evidence of direction, not drift.)*
2. "Which of the three are you best at?" *(Pick honestly per audience; have
   the same answer all loop.)*
3. "Sounds impressive — what's the failure in this story?" *(Bridge to story
   09 without flinching; a pitch that can't absorb this question was
   over-polished.)*

## Drill notes

- Record the 90-second version once per month from Phase 3; check timing and
  hedge-words.
- Write the four "turn" sentences (Uber, Databricks, DE Shaw, HFT) as actual
  sentences and keep them in `../firm_specific/` — the turn is the only part
  that changes, so it's the part that goes stale.

# Study Plan — SWE + HFT (DE Shaw / data-AI SWE primary, HFT stretch)

The **hedged** plan: **interview early–mid 2027**, primary target the strong-tech
/ quant-adjacent / data-AI SWE loops (**DE Shaw, Databricks, Glean, Stripe,
Uber**), best-case stretch the HFT firms (**Optiver, IMC, HRT, Jump**).

> One of three plans — see [`PLANS.md`](PLANS.md) to compare. Pick this one if
> **trading firms are a real goal** you'd reorganize around. If you're committing
> fully to the AI-SWE path with no HFT hedge, use [`SWE_AI_PLAN.md`](SWE_AI_PLAN.md)
> instead (same primary core, but the freed weekends go to *more depth + mocks*
> rather than the HFT stretch). For no-deadline full mastery, see
> [`LEARN_EVERYTHING_PLAN.md`](LEARN_EVERYTHING_PLAN.md).

## The rebalance (read this first)

The repo's original center of gravity was HFT low-latency systems (C++, kernel
bypass, NUMA, lock-free). That material serves only the **stretch** tier — the
lowest-probability, highest-effort outcome on a weekends-only base in ~10 months.
The tracks that actually win the **primary** tier — **staff-level system design,
behavioral/leadership, and AI/ML systems** — were the least developed. This plan
**inverts that allocation**:

- **AI/ML systems (`ai_systems/`)** — NEW track; the DE Shaw / Databricks / Glean
  differentiator and the highest-ROI addition for your AI background. RAG,
  retrieval, ranking, LLM serving, and evaluation.
- **Staff-level system design (`system_design/` phase 6)** — NEW layer; reframes
  design around *driving the conversation*, curveballs, and tradeoffs-unprompted,
  rehearsed out loud against the 8 design drills.
- **Behavioral/leadership (`behavioral/`)** — the highest-weighted senior/staff
  round; verify the `[FILL]`/`[VERIFY]` facts and drill out loud.

HFT low-latency (C++, `os/`/`networks/` low-latency phases, `cpp/concurrency`
4–8) is now **capped upside**, kept alive only via the two long-lead bets below.

## The one thing to internalize

**Uber/DE Shaw and Optiver/IMC/HRT are two different loops, not one with a bonus.**
They share a *core* (algorithms, CS fundamentals, some system design, behavioral)
and then diverge into two largely disjoint specializations. Treat HFT as a
*second* prep track you keep alive from day one via its long-lead items — not
something you bolt on at the end.

| | **DE Shaw / Databricks / Glean / Stripe / Uber** (primary) | **Optiver / IMC / HRT / Jump** (stretch) |
|---|---|---|
| Gate #1 | DSA (LeetCode med/hard) | DSA (**harder**, esp. HRT) |
| Core rounds | **staff system design** (driving), LLD/machine-coding, **DBMS**, CS fundamentals | **C++ low-latency**, systems depth (cache/NUMA/kernel bypass), concurrency/lock-free |
| Domain | **AI/ML systems** (RAG, retrieval, ranking, serving, eval), data-intensive apps, **infra**, **auth** | **mental math + probability + market-making** (Optiver/IMC), microstructure |
| Behavioral | **staff-level leadership/scope (high weight)** | "why trading", high-pressure fit |

## Timeline

~10 months (now → May 2027) ≈ **43 weekends, ~35 productive**. Comfortable for the
Uber/DE Shaw primary; tight-but-possible for the stretch **only if** its two
long-lead items start now (see below).

## The spine — every week, both tiers: DSA

External (NeetCode 150 → company-tagged sets). ~4–6 hrs/week, continuous, starts
this weekend. It is the #1 gate for both tiers and is intentionally not in this
repo. Nothing else matters if this round isn't solid; for HFT the bar is higher,
so tag harder sets in the later months.

## Two long-lead HFT items — start NOW or drop the stretch honestly

Neither can be crammed in the final month, so committing to the HFT stretch is a
decision you make **today**:

1. **Mental math** (Optiver/IMC): daily 15-min reps for months. `quant/phase1` +
   the Optiver-80-in-8 generator. This is your **most realistic HFT door** — the
   `quant/` track (probability, EV, market-making game) is self-contained and
   drillable, unlike C++ fluency.
2. **C++** (any HFT *dev* seat): the `cpp/` track is a multi-month lift from a
   Java/Python base. Start now in parallel, or drop the C++-dev path honestly.

## Block plan (~35 productive weekends)

| Window | Primary (DE Shaw / data-AI SWE) | HFT stretch, in parallel |
|--------|--------------------------------|--------------------------|
| **Jul–Sep** | `system_design/` phases 1–5 (the framework early) + `lld/` 0–3 (skim, senior), 5, 8 + **`dbms/`** 1–4 · **`behavioral/` drafting + fact-verification starts now** | Mental-math daily reps begin · `cpp/fundamentals` wk1–3 *(if dev path)* |
| **Oct–Dec** | **`ai_systems/` (the DE Shaw/Databricks/Glean differentiator)** + **`system_design/` phase 6 (staff driving)** + **`infra/`** + `dbms/` 5–6 + **`auth/`** | `quant/` probability + EV + the market-making game |
| **Jan–Feb** | CS fundamentals (`os/` 1–5, `concurrency/` wk1–3) + **`ai_systems/` eval + Glean capstone** + **behavioral out-loud reps** | `quant/` options/Greeks · `cpp/concurrency` wk1–3 *(if dev)* |
| **Mar–Apr** | Mocks + **6–8 design drills to STAFF grade (verbal_rehearsal)** + company-specific + weak-area patching | Timed math + market-making **out loud** · `os/`+`networks/` low-latency ⭐ phases *(if dev)* |

**Weight note:** `ai_systems/`, `system_design/` (incl. phase 6), and
`behavioral/` are the three highest-leverage primary tracks — front-load them and
protect them from slippage. If weekends are lost, cut HFT-stretch items first,
then `infra/auth` depth, never these three.

## The decision point (~February)

By ~February, honestly assess the stretch:
- **Math landing + (if dev) C++ landing** → push hard on HFT-specific depth
  (low-latency systems, quant out-loud) in Mar–Apr.
- **Not landing** → drop the stretch, pour the freed time into the primary
  (more mocks, deeper HLD/behavioral). You still get a strong Uber/DE Shaw
  outcome and haven't overreached.

## Firm calibration (be honest with yourself)

- **Uber / DE Shaw** — high-probability on this timeline. DE Shaw also probes
  probability + CS fundamentals; some roles are quant-flavored.
- **Optiver / IMC** — two doors: **trading/quant** (leans on `quant/`, the
  accessible HFT path here) and **dev** (needs strong C++). Aim at the quant door.
- **HRT** — hardest bar: C++ + systems + hard algo. From a Java/Python base on
  weekends in ~10 months this is the high-variance bet; treat it as upside, not
  the plan.

## Track map (what serves which target)

| Repo track | Primary | Stretch |
|-----------|:------:|:------:|
| `ai_systems/` (RAG, retrieval, ranking, LLM serving, eval — the DE Shaw/Databricks/Glean lane) | ✅✅ **the AI differentiator** | ○ |
| `dbms/` (SQL + NoSQL + OLAP + Spark/lakehouse ph. 8 — the Databricks lane) | ✅ core | ○ |
| `system_design/` (HLD ph. 1–5 **+ ph. 6 staff-driving layer**) | ✅✅ core | ✅ (low-latency design) |
| `infra/` (Kafka/Flink/etc.) | ✅ core | ○ |
| `auth/` | ✅ core | ○ |
| `lld/` | ✅ core | ✅ (dev design round) |
| `cross_curriculum/` (mock, estimation, debugging, **verbal rehearsal**) | ✅ | ✅ |
| `behavioral/` (STAR bank, probes, firm fit) | ✅✅ core | ✅ ("why trading") |
| `quant/` (math, EV, market-making; phases 11–13 = QR layer) | ○ | ✅✅ **the HFT door** |
| `cpp/` (fundamentals + concurrency + **lowlatency_systems**: SIMD/NUMA/kernel bypass) | ○ | ✅✅ (dev seats) |
| `os/`, `networks/`, `concurrency/` low-latency phases | ○ (fundamentals only) | ✅ |
| DSA / LeetCode (external) | ✅✅ | ✅✅ |

`✅✅` = highest leverage · `✅` = core · `○` = optional/skip for that target.

## Off the page (the repo now scaffolds these — the *doing* is still on you)

- **Behavioral / STAR story bank** — now a track: `behavioral/` (11 drafted stories
  from the real record incl. the career-gap narrative, probe banks, firm-specific
  fit for Uber/Databricks/HFT, rehearsal protocol). The drafts need fact
  verification (`[FILL]`/`[VERIFY]` markers) and out-loud reps — draft-polish
  early, rehearse continuously, final pass Mar–Apr.
- **Out-loud, timed practice** — now tooled: `cross_curriculum/verbal_rehearsal/`
  (8 Claude-as-interviewer design drills, oral quiz runner over every track's
  question bank, 80-in-8 math sprint, market-making game dealer, machine-coding
  shot clock). The tools only count when run under a real clock, speaking aloud.
- **DBMS/SQL on a real engine** and **C++ on real Linux** — the tracks build the
  model; run the real thing to make it muscle memory.

## What to skip for this goal

If you are *not* going the HFT-dev route, you can ignore most of the deep
low-latency material (kernel bypass, NUMA, FPGA, lock-free in `cpp/concurrency`
wk4–8) — it's HFT-specific and not tested at Uber/DE Shaw. Keep only the
`os/`/`concurrency/` *fundamentals* for the CS-fundamentals round.

---

**Bottom line:** get **DE Shaw / data-AI-SWE-ready first** — the higher-probability
offer and ~80% a prerequisite subset — by pouring the scarce weekends into the
three highest-leverage tracks (**`ai_systems/`, staff `system_design/`,
`behavioral/`**), while keeping the HFT stretch alive *only* through the two
long-lead bets (daily mental math + C++), started now. Re-decide in February with
real evidence; if the stretch isn't landing, the freed time goes to more mocks
and deeper AI-systems + design + behavioral, not to kernel bypass.

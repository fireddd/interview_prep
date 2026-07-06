# Study Plan — Uber / DE Shaw primary, Optiver / IMC / HRT stretch

The current, goal-driven plan: **interview around May 2027**, primary target the
strong-tech / quant-adjacent SWE loops (**Uber, DE Shaw**), best-case stretch the
HFT firms (**Optiver, IMC, HRT**). This supersedes [`STUDY_PLAN.md`](STUDY_PLAN.md)
(which was an HFT-completionist, multi-year systems plan written before this goal
and before the `dbms/`, `system_design/`, `infra/`, and `auth/` tracks existed).

## The one thing to internalize

**Uber/DE Shaw and Optiver/IMC/HRT are two different loops, not one with a bonus.**
They share a *core* (algorithms, CS fundamentals, some system design, behavioral)
and then diverge into two largely disjoint specializations. Treat HFT as a
*second* prep track you keep alive from day one via its long-lead items — not
something you bolt on at the end.

| | **Uber / DE Shaw** (primary) | **Optiver / IMC / HRT** (stretch) |
|---|---|---|
| Gate #1 | DSA (LeetCode med/hard) | DSA (**harder**, esp. HRT) |
| Core rounds | LLD/machine-coding, **HLD system design**, **DBMS**, CS fundamentals | **C++ low-latency**, systems depth (cache/NUMA/kernel bypass), concurrency/lock-free |
| Domain | data-intensive apps, **infra**, **auth** | **mental math + probability + market-making** (Optiver/IMC), microstructure |
| Behavioral | standard senior | "why trading", high-pressure fit |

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

| Window | Primary (Uber / DE Shaw) | HFT stretch, in parallel |
|--------|--------------------------|--------------------------|
| **Jul–Sep** | `lld/` phases 0–3 (skim, senior), 5, 8 + **`dbms/`** phases 1–4 | Mental-math daily reps begin · `cpp/fundamentals` wk1–3 *(if dev path)* |
| **Oct–Dec** | **`system_design/`** + **`infra/`** + `dbms/` 5–6 + **`auth/`** | `quant/` probability + EV + the market-making game |
| **Jan–Feb** | CS fundamentals (`os/` 1–5, `concurrency/` wk1–3) + **behavioral STAR bank** | `quant/` options/Greeks · `cpp/concurrency` wk1–3 *(if dev)* |
| **Mar–Apr** | Mocks (`cross_curriculum/mock_interview.py`), company-specific, weak-area patching | Timed math + market-making **out loud** · `os/`+`networks/` low-latency ⭐ phases *(if dev)* |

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
| `dbms/` (SQL + NoSQL + OLAP + Spark/lakehouse ph. 8 — the Databricks lane) | ✅ core | ○ |
| `system_design/` (HLD) | ✅ core | ✅ (low-latency design) |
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

**Bottom line:** get **Uber/DE Shaw-ready first** — the higher-probability offer
and ~80% a prerequisite subset — while keeping the HFT stretch alive *only*
through the two long-lead bets (daily mental math + C++), started now. Re-decide
in February with real evidence.

# Study Plan — SWE + AI (DE Shaw · Databricks · Glean · Stripe · Uber)

The all-in, no-hedge plan for the **data / AI software-engineering loop**:
**interview early–mid 2027**, targeting DE Shaw (SWE), Databricks, Glean, Stripe,
and Uber. This plan **drops the HFT stretch entirely** and pours every weekend
into the tracks that actually win these loops — so you get more depth per track
and more mock reps than the hedged [`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md).

> One of three plans — see [`PLANS.md`](PLANS.md) to compare. Pick this one if
> you're **committing to the AI-SWE path** and trading firms are not the dream.

## Why this plan (and why it fits your background)

Your edge is **AI + payments + quant-adjacency**. The AI/data-SWE firms reward
exactly that — if you can operate at *systems altitude* on AI products
(retrieval, ranking, serving, and above all **evaluation**) and drive a
staff-level design conversation. The HFT low-latency material (C++, kernel
bypass, NUMA, lock-free) is high-effort, high-variance, and serves *none* of
these firms. Cutting it isn't a loss here — it's what buys the depth that wins.

**The three highest-leverage tracks, in order:**
1. **`ai_systems/`** — the differentiator. RAG, retrieval, ranking, LLM serving,
   evaluation, and the Design-Glean capstone. Few candidates can do this well; you can.
2. **`system_design/` incl. phase 6 (staff driving)** — the round that separates
   senior from staff. Not just components — *driving* the design.
3. **`behavioral/`** — the highest-weighted senior/staff round. Verify the facts,
   drill out loud.

## The one thing to internalize

**At senior/staff, the loop is won on system design + behavioral + one domain you
own — not on raw coding.** DSA is a gate you're already near clearing; treat it
as maintenance, and spend the real effort on design, AI-systems depth, and
leadership narrative.

## Timeline

~10 months (now → early–mid 2027) ≈ **43 weekends, ~35 productive**. Comfortable
for this scope precisely *because* there's no second loop diluting it. The freed
HFT weekends convert into: the full `ai_systems/` track with its exercises + extra
case studies, more system-design mocks, and a real vector-DB / inference hands-on
pass.

## The spine — every week: DSA

External (NeetCode 150 → company-tagged sets for DE Shaw/Databricks/Stripe/Uber).
~3–4 hrs/week, continuous, starts this weekend. You're near the bar already, so
this is maintenance, not grind — don't let it crowd out design/behavioral, which
is where your marginal return is.

## Block plan (~35 productive weekends)

| Window | Focus | Depth track (the freed HFT budget) |
|--------|-------|------------------------------------|
| **Jul–Sep** | `system_design/` phases 1–5 (framework early) · `lld/` 0–3 (skim, senior), 5, 8 · **`dbms/`** 1–4 | **`behavioral/` drafting + fact-verification** (clear `[FILL]`/`[VERIFY]`) |
| **Oct–Dec** | **`ai_systems/` phases 1–3** (frame, embeddings/ANN, RAG, hybrid, permissions; ranking + serving) · **`system_design/` phase 6 (staff driving)** · **`infra/`** · **`auth/`** | `dbms/` 5–6 + **phase 8 Spark/lakehouse** (the Databricks lane) |
| **Jan–Feb** | **`ai_systems/` phase 4** (evaluation + **Design-Glean capstone**) · CS fundamentals (`os/` 1–5, `concurrency/` wk1–3) | **`behavioral/` out-loud reps** · build the `ai_systems/` exercises + a recsys/feature-store case for extra reps |
| **Mar–Apr** | **Mocks** (`cross_curriculum/mock_interview.py`) · **6–8 design drills to STAFF grade** (`verbal_rehearsal/`) · company-specific · weak-area patching | Hands-on: RAG on a real vector DB + a real inference server, so the models become muscle memory |

**Weight rule:** `ai_systems/`, `system_design/` (incl. phase 6), and
`behavioral/` are non-negotiable. If weekends slip, cut `infra`/`auth` depth and
the extra AI case studies first — never those three or the mocks.

## Firm calibration

- **DE Shaw (SWE)** — high-probability. Probes CS fundamentals + probability +
  strong system design; your quant-adjacency is a genuine asset here. (Note: DE
  Shaw SWE ≠ the quant-research seat — this plan aims at the SWE loop.)
- **Databricks** — data-intensive design + the lakehouse/Spark lane (`dbms/`
  phase 8) + increasingly AI/ML-platform design (`ai_systems/`). Strong fit.
- **Glean** — the enterprise-RAG company; `ai_systems/` phase 2 (retrieval,
  hybrid, permissions) + the Design-Glean capstone are aimed squarely at it.
- **Stripe** — API/infra design, correctness under scale, idempotency; your
  payments background is home turf (`auth/`, `lld/`, `system_design/`).
- **Uber** — real-time/geospatial + data-intensive design; `system_design/`
  case studies (ride-hailing) + staff driving.

## Track map (what serves this goal)

| Repo track | Weight |
|-----------|:------:|
| `ai_systems/` (RAG, retrieval, ranking, LLM serving, eval — the AI differentiator) | ✅✅ |
| `system_design/` (HLD ph. 1–5 **+ ph. 6 staff-driving layer**) | ✅✅ |
| `behavioral/` (STAR bank, probes, staff-scope, firm fit) | ✅✅ |
| `dbms/` (SQL + NoSQL + OLAP + **Spark/lakehouse ph. 8** — the Databricks lane) | ✅✅ |
| `lld/` (object modeling + machine coding) | ✅ core |
| `infra/` (Kafka/Flink/streaming) | ✅ core |
| `auth/` (the payments/Stripe lane) | ✅ core |
| `cross_curriculum/` (mock, estimation, debugging, **verbal rehearsal**) | ✅ |
| `os/`, `concurrency/` (**fundamentals only** — the CS-fundamentals round) | ✅ (fundamentals) |
| `networks/` (fundamentals only — skim; skip the HFT-tuned phases) | ○ |
| `quant/` (mental math, EV, market-making, QR) | ✗ skip (no HFT here) |
| `cpp/` (fundamentals, concurrency, low-latency) | ✗ skip (no HFT here) |
| `os/`/`networks/`/`concurrency/` low-latency phases | ✗ skip |
| DSA / LeetCode (external) | ✅✅ |

`✅✅` = highest leverage · `✅` = core · `○` = skim · `✗` = skip for this goal.

## Off the page (the doing is still on you)

- **Behavioral / STAR** — `behavioral/` has 11 drafted stories + probe banks +
  staff-scope; verify the `[FILL]`/`[VERIFY]` facts and rehearse out loud. This
  is the biggest single lever and it's near-zero effort-in so far.
- **Out-loud, timed design** — `cross_curriculum/verbal_rehearsal/design_drills/`
  (8 drills) + `system_design/phase6_staff_design/rehearsal_map.md`. Run 6–8 to a
  consistent STAFF grade, never freezing on a curveball.
- **AI systems on real infra** — the `ai_systems/` models are stdlib stand-ins;
  do one hands-on pass on a real vector DB (pgvector/FAISS) + a real inference
  server so retrieval/serving is muscle memory, not just a diagram.
- **DBMS/SQL on a real engine** — run the queries; make EXPLAIN plans muscle memory.

---

**Bottom line:** commit to the AI-SWE path and stop hedging. Spend the scarce
weekends going *deep* on `ai_systems/`, staff `system_design/`, and `behavioral/`
— plus enough `dbms/`/`infra/`/`auth/` to cover the domain rounds and enough DSA
to clear the gate. No quant, no C++ low-latency, no kernel bypass. This is the
highest-probability route to a DE Shaw / Databricks / Glean / Stripe / Uber offer
for someone with your background. If you later decide you want a trading shot,
switch to [`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md) — but that's a different bet.

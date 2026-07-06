# Interview Coverage Matrix — target firms × study-plan sections

Does the [`STUDY_PLAN.md`](STUDY_PLAN.md) (Stages 1–8) actually cover what these
firms test in senior/staff SWE loops? This maps each firm's **verified 2024–2026
round structure** (researched from interviewing.io, LeetCode/Blind write-ups,
Glassdoor, prep guides — see per-firm behavioral notes in
`behavioral/firm_specific/` for sources) against the repo tracks the plan
includes, and flags every gap. **Caveat:** loop formats drift — re-verify ~1
month before any process. Question specifics are representative of a firm's
*style*, not verbatim.

## The grid

Legend: **H** = heavily tested / signature · ✓ = tested · · = light/role-gated · — = not tested.
Plan stage: S1 Python · S2 LLD · S3 Concurrency · S4 Infra · S5 Auth · S6 DBMS ·
S7 SysDesign+Behavioral · S8 AI systems · *rider* = DSA/behavioral riders · **OUT** = de-scoped (Stage 9–11).

| Area → | DSA | Concur­rency | LLD / machine-coding | System design | Streaming / infra | DBMS / SQL | AI/ML systems | Auth / perms / multi-tenant | API design | Practical / work-sample | Behavioral | OS internals | Prob. |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| **Covered by →** | *rider* | **S3** | **S2** | **S7** | **S4** | **S6** | **S8** | **S5**+S8 | S7 | S2+guide | *rider*+firmfit | **OUT** | OUT |
| **Databricks** | H | H | ✓ | H | H | ✓ | · | · | — | ✓ | ✓ | · | — |
| **Confluent** | H | H | H | H | H | — | — | — | — | ✓ | ✓ | · | — |
| **Google** | H | · | — | H | · | · | · | — | · | — | H | · | — |
| **Stripe** | · | · | ✓ | H | — | · | — | ✓ | **H** | **H** | H | — | — |
| **Glean** | H | — | ✓ | H | ✓ | — | **H** | **H** | — | ✓ | ✓ | — | — |
| **Rippling** | ✓ | ✓ | **H** | H | — | **H** | — | **H** | ✓ | **H** | ✓ | — | — |
| **DE Shaw** (SWE) | **H** | ✓ | · | ✓ | · | **H** | — | — | — | — | · | **H** | · |
| **Uber** | ✓ | ✓ | **H** | H | ✓ | ✓ | — | — | — | ✓ | H | — | — |

## Verdict: covered, with two real gaps (now closed) + one scope decision

**Already covered well by the plan (verified this pass):**
- **DSA** (rider) — every firm. *Style notes:* DE Shaw goes up to **LeetCode Hard** (hardest bar); Google is **ambiguous-by-design**; Stripe is **not LeetCode** (practical); Uber is medium/med-hard clean-and-optimized. Tag your practice sets accordingly.
- **Concurrency / thread-safe builds** (S3 + `lld` phase 10) — Databricks' signature "build a thread-safe ConcurrentHashMap / logger" and Confluent's "now make it thread-safe" follow-ups are covered by `concurrency` days 20–25 + `lld` days 76–88 (blocking queue, thread-safe LRU/logger, RW lock, connection pool, deadlock-free transfer).
- **LLD / machine-coding** (S2) — Uber's India machine-coding round, Confluent's LLD pillar, Rippling's build round: `lld` phases 8–10 (wallet, order/inventory, KV store, rate limiter, spreadsheet, geospatial, rules-engine-like coupon engine).
- **System design** (S7 incl. staff phase 6) — all firms. Uber ride-matching/geospatial (`day_22`), Databricks data-platform (`dbms` ph. 8 Spark/Delta), Stripe payments/idempotency (`lld` day 70 + `system_design` day 10), Google feed/scale case studies.
- **Streaming/infra** (S4) — Confluent + Databricks exactly-once/watermarking/offsets: `infra` phases 1–2 (Kafka, Flink, Kafka Streams).
- **DBMS/SQL** (S6) — Rippling payroll data modeling, DE Shaw DB internals, Databricks Delta.
- **AI/ML systems** (S8) — Glean's search/RAG design + RAG-eval round: the entire `ai_systems/` track (retrieval, hybrid, permission-aware, ranking, serving, eval, Design-Glean capstone).
- **Auth / permissions / multi-tenant** (S5 + `ai_systems` day 5) — Glean permission-aware search, Rippling RBAC/compliance, Stripe IAM/PCI.
- **Behavioral** (rider + firm-fit) — all firms; now with per-firm fit notes (below).

**Gaps found — and closed in this pass:**
1. **Multi-tenant SaaS design** (Rippling signature; Databricks per-tenant; Glean per-tenant index) — *was absent.* → **Added** `system_design/phase5_case_studies/content/day_25b_multi_tenant_saas.py` (isolation models, cross-tenant-leak prevention, noisy-neighbor per-tenant limiting, whale detection).
2. **Behavioral firm-fit** for Stripe, Google, DE Shaw, Glean, Confluent, Rippling — *were missing.* → **Added** to `behavioral/firm_specific/`.
3. **Stripe/Rippling/Glean/Databricks practical & API-design rounds** (Bug Bash, Integration, API-design round, "build-and-defend") — *were only implicit.* → **Added** `cross_curriculum/practical_coding_rounds.md` tying them to `debugging_playbook.py` + idempotency (`lld` day 70) + API design (`system_design` day 10).

**One scope decision to make (not auto-closed):**
- **OS internals for DE Shaw.** DE Shaw's SWE loop **genuinely drills OS internals** (virtual memory, paging, segmentation, semaphores) — but the plan de-scopes `os/` to "great to have" (Stage 9, budget 0). If DE Shaw is a serious target, pull a **thin OS-internals slice** (`os/` phases on VM/paging + synchronization) back into scope as a rider. If not, accept the gap. *Note:* DE Shaw's probability for the **SWE** track is a light closing-brainteaser, **not** a gate (that's the quant track) — so dropping `quant/` is fine for the SWE loop.

## Firm-specific signature rounds — where each is prepped

| Firm | Signature / easy-to-miss round | Where in the repo |
|------|-------------------------------|-------------------|
| Databricks | Thread-safe **build** round (ConcurrentHashMap/logger) + data-platform design (Delta, Spark shuffle, exactly-once) | `concurrency/` wk3 + `lld` ph.10 · `dbms` ph.8 · `infra` ph.1–2 |
| Confluent | LLD/machine-coding + "make it thread-safe" everywhere + streaming design (out-of-order, offsets) | `lld` ph.8–10 · `concurrency/` · `infra` ph.1–2 |
| Google | **Two** system-design rounds at L6 + Googleyness/leadership (influence w/o authority) | `system_design/` incl. ph.6 · `behavioral/firm_specific/google.md` |
| Stripe | **Bug Bash + Integration + API-design** rounds (no LeetCode) | `cross_curriculum/practical_coding_rounds.md` · `debugging_playbook.py` · `lld` day 70 |
| Glean | **Search/RAG/IR** system design + permission-aware/multi-tenant + take-home build | `ai_systems/` (esp. ph.2 + Design-Glean capstone) · multi-tenant case |
| Rippling | **90-min build-and-defend** + domain multi-tenant SaaS design (payroll ledgers, RBAC, compliance) | `lld` ph.8 · multi-tenant case · `auth/` ph.5 · `practical_coding_rounds.md` |
| DE Shaw | Hard DSA + **OS/DBMS internals** round (+ light prob. brainteaser) | DSA rider · `dbms/` · **`os/` (see scope decision)** |
| Uber | India **machine-coding/LLD** round + Uber-domain design (matching/geospatial/surge) | `lld` ph.8–10 · `system_design` day 22 + `lld` day 84 geospatial |

## Bottom line

The current study plan (Stages 1–8) **covers the named firms end-to-end** for the
in-scope rounds, after this pass closed the multi-tenant, firm-fit, and
practical-round gaps. The **only remaining decision** is whether to pull a thin
**OS-internals** slice back in for **DE Shaw** — the one place a primary-target
firm tests something the plan currently de-scopes.

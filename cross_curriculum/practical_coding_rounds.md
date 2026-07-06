# Practical / Work-Sample Coding Rounds — the non-LeetCode family

Several target firms deliberately **replace LeetCode with the job itself**: debug
a real codebase, integrate a real API, design an API, or build-and-defend a
running module. Standard algorithm prep does nothing for these — they reward
*production judgment* (validation, error handling, idempotency, testing, clean
interfaces), not clever algorithms. This guide names each round, who runs it, the
rubric, and the repo assets that prep it.

Who runs practical rounds (from `INTERVIEW_COVERAGE.md`):

| Firm | Practical round(s) |
|------|--------------------|
| **Stripe** | **Bug Bash** (debug unfamiliar repo) · **Integration** (use a real API) · **API design** · work-sample coding on your own machine (no LeetCode) |
| **Rippling** | **90-min build-and-defend** (HTTP server + REST, or a rules engine) · AI tools allowed |
| **Glean** | **Take-home build** (a module + unit tests, e.g. conflict-resolution merge) |
| **Databricks** | **Thread-safe build** round (ConcurrentHashMap / logger) — practical concurrency |
| **Uber** | **Machine-coding / LLD** (running OOP in 45–75 min) |

---

## 1. Bug Bash / debugging round (Stripe)

Dropped into an **unfamiliar, real-feeling codebase** with failing tests / subtle
bugs (sometimes a non-primary language). Find and fix them.

**What's graded:** *systematic methodology*, narrated out loud — what you checked,
verified, ruled out. Silence reads as guessing; this round fails otherwise-strong
engineers. It is not about knowing the codebase; it's about how you *hunt*.

**Drill it with:** [`debugging_playbook.py`](debugging_playbook.py) — the repo's
structured debugging methodology (reproduce → isolate → hypothesize → bisect →
verify). Run it, then practice on any open-source repo: `git clone` something,
break a test deliberately, and narrate the hunt against a clock.

**Rubric (score yourself 1–4):** reproduce first · form a hypothesis before
touching code · bisect/narrow methodically · state what you ruled out · fix the
root cause not the symptom · leave a test that pins it.

---

## 2. Integration round (Stripe)

Given a real/realistic **Stripe-shaped API** + starter code + a small product
task; build a working integration by reading the docs carefully.

**What's graded:** **handle errors before the happy path**; anticipate how a
*developer* would misuse your work; read docs precisely; pagination, retries,
auth, rate-limit handling. Heavily weighted.

**Drill it with:** `ai_systems`/`system_design` API-consumption patterns +
[`../lld/phase9_distributed_lld/content/day_70_payment_api_idempotency.py`](../lld/phase9_distributed_lld/content/day_70_payment_api_idempotency.py)
(idempotent retries). Practice against a real sandbox API (Stripe test mode is
free) once before the loop.

**Rubric:** errors-before-happy-path · idempotent + paginated consumption ·
precise doc-reading · defensive against misuse · working end-to-end.

---

## 3. API design round (Stripe — dedicated; also part of every senior design loop)

Given a product scenario, **design the API**. Idempotency comes up constantly
("the exact problem Stripe solves for real money" — duplicate request → double
charge).

**What's graded:** resource modeling, **idempotency keys**, versioning, error
semantics, pagination, rate-limit behavior, backward compatibility.

**Drill it with:**
[`../system_design/phase3_communication/content/day_10_api_design.py`](../system_design/phase3_communication/content/day_10_api_design.py)
(REST resources, pagination, idempotency, versioning; REST vs gRPC vs GraphQL) +
`lld` day 70 (idempotency keys) + the payments/ledger LLD (`lld` day 60 digital
wallet). Read `stripe.com/docs/api` before a Stripe loop.

**Rubric:** clean resource model · idempotency-key semantics stated · versioning +
deprecation story · error/pagination/rate-limit contract · "how a caller misuses
this" addressed.

---

## 4. Build-and-defend (Rippling — 90 min) & take-home (Glean)

Build **something that runs**, then discuss tradeoffs/scaling/extensions. Rippling
examples: an HTTP server + REST APIs, or a **rules engine**; Glean: a module with
**unit tests** (e.g. merge two divergent records — prefer remote on conflict,
combine non-conflicting fields). Judged on **clean OOP, modularity, extensibility,
runnable + tested code** — "clean code and patterns over DS/algo." *(Rippling
allows AI tools but may nitpick LLM output — own every line.)*

**Drill it with:**
[`../lld/phase8_machine_coding/content/day_59_machine_coding_playbook.py`](../lld/phase8_machine_coding/content/day_59_machine_coding_playbook.py)
(the 90-min shot-clock rubric) + the machine-coding phases generally (a rules
engine ≈ the coupon/offer engine, `lld` day 62). For Rippling's domain, pair with
the multi-tenant SaaS design case
(`../system_design/phase5_case_studies/content/day_25b_multi_tenant_saas.py`).

**Rubric (Rippling/machine-coding):** running in <15 min then iterate · SOLID +
clean interfaces · error handling + validation · a few unit tests · extensibility
argued out loud · no premature over-engineering.

---

## 5. Thread-safe build round (Databricks)

Practical **concurrency**: implement a thread-safe structure (ConcurrentHashMap,
a multithreaded event logger flushing a queue to disk) and defend the locking
choice (coarse lock vs striping vs lock-free), throughput, back-pressure.

**Drill it with:** `../concurrency/week3_real_world/` (thread-safe logger, LRU,
blocking queue, rate limiter) + `../lld/phase10_concurrent_lld/` (blocking queue,
RW lock, connection pool, deadlock-free transfer). Practice *building* one cold in
45 min and comparing `synchronized` vs `Atomic`/lock-free.

**Rubric:** correct under contention (no races) · justified locking granularity ·
back-pressure/blocking behavior · complexity + throughput tradeoff stated.

---

## The meta-skill these all share

Standard LeetCode trains "find the optimal algorithm." These rounds train
**production judgment**: validate input, handle errors first, make it idempotent,
write a test, keep interfaces clean, and *narrate your reasoning*. Budget real
prep for them — for Stripe and Rippling they are the **decisive** rounds, and
they're invisible to algorithm grinding. Rehearse at least one Bug Bash, one API
design, and one build-and-defend out loud before those loops.

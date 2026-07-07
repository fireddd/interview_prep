# Dream Plan — HRT Core / Infrastructure / Performance Engineering

> One of two door-specific Dream plans. Read the shared thesis, trunk, and
> apply-trigger in the hub first: **[`DREAM_PLAN.md`](DREAM_PLAN.md)**. This file
> is the execution plan for HRT's **Core / Platform / Infrastructure /
> Performance** engineering seats — **your most reachable door**, because it
> *deepens a real strength* rather than building from zero.
>
> Sibling: [`DREAM_PLAN_QR.md`](DREAM_PLAN_QR.md) (the research door).

## Why this door fits you

HRT's platform teams build the compute/networking/build/data infrastructure and
the performance layer that the trading systems run on. They want **strong C++ +
systems depth + distributed-systems judgment + performance engineering** — but
**not** the nanosecond hot-path lock-free mastery the Algo-Developer seat demands.

Your production record already lives here:
- **PhonePe:** authored the B2B PG Java SDK (~$1M revenue), ran the **OMX DR drill**
  with SREs (shortened RTO), migrated services to the Mahape data center, **owned
  the Epoch framework** + wrote `epoch-cli`, built accounting/reconciliation,
  mid-based kill switches, backend error codes.
- **Zamp:** Actions-Hub migration to modular architecture (decoupled registration
  from execution), Langfuse observability + **RBAC**.
- **Stack already in hand:** Kafka, RabbitMQ, Aerospike, MariaDB/MySQL, Temporal,
  AWS, CI/CD.

This is *deepening a real strength*, not a pivot. Your job here is to raise it from
"strong product-infra engineer" to "HRT-bar platform engineer": add **C++**,
**performance/latency engineering**, and **staff-grade distributed-systems depth**.

## What HRT's infra loop tests (and where the repo covers it)

| Round | What it probes | Repo coverage |
|---|---|---|
| Coding (hard) | Strong algo + clean systems code, often C++ | external DSA (HRT tags) · `cpp/` · `lld/` |
| CS fundamentals | OS internals, networking, concurrency — verbally fluent | `os/` `networks/` `concurrency/` internals |
| Systems / infra design | Distributed systems, low-latency-*aware* design, data pipelines, reliability | `system_design/` (incl. staff ph. 6) · `infra/` · `dbms/` |
| Performance engineering | Profiling, latency budgets, cache/NUMA awareness, measurement | `cpp/week7_ub_performance` · `cpp/lowlatency_systems/` · `os/` perf phases |
| Reliability / ops war-stories | Incident, failover, correctness-under-pressure | `behavioral/` (DR drill story) · `firm_specific/hft.md` |

**The good news:** you're closer on this door than any other. **The gap:** C++
(from a Java/Python base) and *measured* performance engineering — plus taking
distributed-systems design from senior to staff bar.

## The gates (milestone, not date — this door's cut)

| Gate | "Green" means | Tracks |
|---|---|---|
| **A — Accelerant offer** | A systems/infra/platform role at a quant-adjacent OR strong-distributed-systems shop, relocation-viable. | the SWE sprint — [`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md) |
| **B — C++ + perf craft** | Write solid, sanitizer-clean C++ under a clock; can profile and reason about latency budgets; the artifact shipped w/ a latency writeup. *(Hot-path lock-free = nice-to-have here, not a gate.)* | `cpp/` (fundamentals + concurrency wk1–3,6 + `lowlatency_systems`) · `os/` perf |
| **C — HRT-bar algo + CS fundamentals** | Hard LeetCode consistent under time; OS/networks/concurrency internals verbally fluent. | external DSA · `os/` `networks/` `concurrency/` |
| **D — Staff-grade systems design** | Drive a distributed-systems design end-to-end at staff bar; latency-aware; multi-region/CDC/streaming fluency. | `system_design/` ph. 6 · `infra/` · `dbms/` |

**Apply trigger:** B + C + D green → apply to HRT infra directly, regardless of A.

## The highest-leverage artifact for THIS door

> **A C++ lock-free limit-order-book matching engine + latency writeup
> (p50/p99/p99.9, TSC-timed), built in public.**

Even for the infra door (where hot-path lock-free isn't the bar), this artifact is
the best single proof you have: it *demonstrates* C++ + performance measurement +
systems thinking (your three growth areas) in one repo, and it's the universal
"why trading" tell. Grows from `cpp/concurrency/week6` → `cpp/lowlatency_systems/`.
It's also the one **public, LinkedIn-shippable** asset that closes the repo's
"no public artifact" gap. Treat it as standing work (~30% of build time), never
"done" — it gets faster and better-measured.

*(If you want a second, more infra-flavored artifact later: a distributed Raft KV
store grown from `infra/day_09_etcd` — closes infra/dbms/lld "toy" gaps at once.)*

## Repo priority for this door

| Weight | Tracks |
|---|---|
| ✅✅✅ | `cpp/` (fundamentals + concurrency + `lowlatency_systems`) · external DSA (HRT tags) · `system_design/` incl. staff ph. 6 |
| ✅✅ | `os/` `networks/` `concurrency/` (internals **and** low-latency ⭐ phases) · `infra/` · `dbms/` |
| ✅ | `lld/` · `behavioral/` (DR/incident stories + `firm_specific/hft.md`) · `quant/` ph. 1–8 (trunk — keep warm) · `cross_curriculum/verbal_rehearsal/` |
| ○ | `auth/` `ai_systems/` — Gate A (accelerant loop) only |

## Accelerant firms for this door (ranked)

1. **DE Shaw** — core/infra/systematic-execution teams; markets-adjacent + relocation path. Best.
2. **Two Sigma / Squarepoint / Citadel / Jane Street** — platform/infra orgs; quant-adjacent.
3. **Google / Uber — but only a systems/perf/infra/kernel org** (now genuinely relevant for *this* door), for relocation + algo-sharpening + brand.
4. **Databricks / Confluent / Stripe** — elite distributed-systems shops; strong infra craft, weaker markets adjacency.
5. **Jump / Optiver platform teams** — HFT-infra directly.

## Start-now long-lead items

1. **C++ every week, forever** — `cpp/fundamentals` now, in parallel with the
   current pointer. The long pole for this door; protect its hours.
2. **The matching-engine artifact**, incrementally, in public — even 90 min/week
   compounds. Start the build-in-public log.
3. **Performance-engineering reps** — as `cpp/week7` + `os/` perf land, actually
   *measure* things (TSC timing, percentiles, `perf`), on real Linux where you can.
4. **Trunk items** (shared): daily mental-math, weekly EV, DSA warm at HRT tags.

## Honest probability & risk

- **Most reachable of your doors** — but still a low-single-digit-acceptance firm;
  "realistic" = maximizing odds over years, not a scheduled outcome.
- **Risk: C++ stalls.** Dominant failure mode. Mitigation: most-protected weekly
  hours + the artifact forces real reps. Infra's *lighter* hot-path bar means "good
  production C++" can be enough — you don't need to become a lock-free wizard.
- **Risk: the accelerant becomes a comfortable trap.** Re-interview at HRT the
  moment B+C+D are green; don't wait for "ready enough."
- **Risk: design stays at senior, not staff.** Mitigation: `system_design/` ph. 6
  + out-loud drills under a clock (`cross_curriculum/verbal_rehearsal/`).

## Gate checklist (tick as you clear)

- [ ] **A** — systems/infra accelerant offer (relocation-viable) in hand
- [ ] **B** — solid sanitizer-clean C++ under a clock + latency writeup shipped; artifact public
- [ ] **C** — HRT-bar hard algo consistent; OS/networks/concurrency internals fluent
- [ ] **D** — staff-grade distributed-systems design, latency-aware
- [ ] **→ APPLY TO HRT INFRA** when B + C + D are green (don't wait on A)

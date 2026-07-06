# Curriculum Content Review — July 2026

> **Status:** ✅ All bugs in the "Actionable bug list" below have been **fixed and verified**
> (Python files run clean; the 8 edited C++ files compile clean under `g++ -std=c++20 -Wall
> -Wextra`). The list is retained as a record of what was found and changed.

A fresh, full-repo content-accuracy review of every study track **except** `shubhransh/` (personal)
and the matching-engine work. Complements the older [`REVIEW.md`](REVIEW.md) (per-track narrative)
and [`COACH_REVIEW.md`](COACH_REVIEW.md) (firm-readiness) by covering the newer tracks they predate
(`dbms/`, `system_design/`, `infra/`, `auth/`, `devtools/`) and by producing a **concrete,
file:line bug list** to fix. Each track was reviewed by a dedicated agent that read actual content,
spot-checked high-risk technical claims, and ran the test suites where present.

## Verdict at a glance

| Track | Accuracy | Depth | Exercises | Tests | Real errors |
|-------|:--------:|:-----:|:---------:|:-----:|:-----------:|
| networks | A− | A | B | 16 tests (thin) | 3 runtime bugs + 2 EOF crashes |
| os | A | A | A− | 8/8 (2 of 74 days) | 1 numeric mislabel |
| concurrency (Py) | A | A | A− | **none** | 0 factual; 1 weak benchmark |
| cpp (fund + conc) | A− | A | A− | invariant harness | ~2 misleading + 5 minor |
| quant | **A+** | **A+** | A | 62/62 | **none** |
| lld | A− | A | A− | pytest harness | 3 real + minor |
| dbms | A− | A | A | runnable + real SQL | 1 factual |
| system_design | A | A | A− | 57/57 | 0 substantive (2 wording) |
| infra | A | A | A | 36/36 | **none material** |
| auth | A | A | A− | deterministic | **none** |
| devtools | A | A | A− | demos pass | 0 (1 cosmetic) |
| cross_curriculum | A (drills) | A | B (estimation) | validators | 1 factual |

**Overall:** an exceptionally strong, unusually honest self-study curriculum. `quant`, `auth`, and
`infra` came back essentially error-free; `dbms`, `system_design`, and `os` have a single slip each.
The recurring structural weakness is **thin automated test coverage** (concurrency has none), which
is why a handful of runtime bugs in `networks` and `lld` slipped through despite correct prose.

---

## Actionable bug list (fix these)

### Correctness / factual errors
- **os** — `os/phase2_scheduling/content/day_11_linux_cfs.py:190`: "nice −20 weight 88761 = **87×** more than nice 19" — wrong reference point. 88761/15 ≈ **5917×**; 87× is nice−20 vs nice **0**. (Line 727 already says ~5900× correctly.) Fix the wording.
- **dbms** — `dbms/phase6_nosql/content/day_25_aerospike_cassandra.py:94` & `:361`: Cassandra's default Murmur3 token called **"127-bit"**. It's a **64-bit** signed token; the ~128-bit space belongs to the deprecated MD5 `RandomPartitioner`. Fix to "64-bit Murmur3."
- **cpp** — `cpp/fundamentals/week3_move_semantics/content/day_12_move_constructor_assignment.cpp:141`: `LegacyOwner` copy ctor never initializes `int* p_`, then `~LegacyOwner` does `delete[] p_` on garbage → **real UB** (reproduced under ASan). Fix: `int* p_ = nullptr;` (line 142 shares the flaw).
- **cpp** — `cpp/fundamentals/week8_error_handling/content/day_37_exceptions_safety_guarantees.cpp:118`: `add()` is labeled *basic guarantee* but actually provides the **strong** guarantee (the only throwing op runs first). Reverse the two lines or relabel. `interview_questions.md:5,11` inherit this.
- **lld** — `lld/phase2_creational/content/day_15_prototype.py:114`: `memo[id(self)] = clone` is set **after** the recursive deepcopy calls; for cyclic refs it must be registered **before** recursing. Move it up to right after `__new__`.
- **lld** — `lld/phase2_creational/content/day_16_singleton.py:~53-62` & `162-165`: a dead/broken second `Singleton` (`__new__` returns `None`, `def __init` typo) and an empty `ThreadSafeSingletonNew` stub. Delete or complete. (The main DCL singleton at 150-155 is correct.)
- **lld** — `lld/phase7_python_memory/content/day_49_memory_model.py:476`: int byte-breakdown "16-byte header + 4 size + 8 digit" self-contradicts lines 470-473. Correct is **24-byte header (refcnt+type+ob_size) + 4-byte digit = 28**.
- **cross_curriculum** — `cross_curriculum/estimation_practice.py:126-135` & table `:68`: Chicago→NJ **fiber latency ~4.0 ms one-way is physically impossible** (below the doc's own 6.0 ms straight-line min). Real ≈ 6.5 ms (Spread Networks ≈ 6.55 ms); microwave ≈ 4 ms. The "microwave wins by ~100 µs" claim is wrong — the real edge is ~2–3 ms.

### Runtime bugs (files crash when run)
- **networks** — `networks/phase5_udp_multicast/content/day_38_market_data_feeds.py:620`: `HEADER_FMT="!BHIIb"` packs a nanosecond `ts_ns` as 32-bit `I`; demo values exceed 2³²−1 → `struct.error`. Fix: `Q`.
- **networks** — `networks/phase4_tcp/exercises/exercise_day_29.py:305`: `enumerate(QUIZ, 1)` references undefined `QUIZ` → `NameError`.
- **networks** — `networks/phase10_hft_network_architecture/exercises/exercise_day_73.py:209`: `b'AAPL    '.encode()` → `AttributeError` (already bytes). Drop `.encode()`.
- **networks** — `day_79_interview_prep.py:1375` and `phase3_ip_routing/exercises/exercise_day_16.py`: module-level `input()` → `EOFError` non-interactively. Guard for stdin.

### Minor / cosmetic (lower priority)
- **cpp** — `day_32_undefined_behavior_sanitizers.cpp:155` lists uninit-reads under UBSan (that's **MSan**); `day_20_variadic_crtp.cpp:77` comment says "right fold," code is a **left** fold; `day_46_distributed_concepts.cpp:49` (+capstone:41) overclaims quorum `R+W>N` "buys linearizability" (only in a single-coordinator sim); `day_07_deadlocks.cpp:131` `ordered_transfer` self-deadlocks when `from==to`; `day_37_measuring_latency.cpp:260` p99.9 wording imprecise (only `max` reveals 0.01% spikes).
- **concurrency** — `week1/content/day_04_cache_and_false_sharing.py:305,431`: `multiprocessing.Array/Value` default `lock=True`, whose per-access lock **masks** the false-sharing effect being timed. Pass `lock=False`. Plus a muddled fence diagram (`day_58:70-78`) and a mislabeled exercise banner (`exercise_day_05.py:345`).
- **lld** — `day_40_rate_limiter.py:229` banner says "10 tokens, 2/sec" but builds `capacity=5`.
- **dbms** — `day_17_mvcc.py:89` `snapshot()` docstring says "highest committed" but returns highest *started* id (naming only).
- **system_design** — `day_02_estimation.py:65` calls a ~150 ms cross-continent RTT a "cross-datacenter round trip" (should be cross-region/intercontinental).
- **devtools** — `day_06_cicd_pipelines.py:134` annotated `-> dict` but returns a tuple (cosmetic).

---

## Structural recommendations
1. **Add test coverage where it's thinnest.** `concurrency/` has **no `tests/` dir** at all; `os/`
   (2 of 74 days) and `networks/` (16 tests) barely cover their exercises — which is exactly why the
   runtime bugs above survived. A CI pass that at least *imports/runs* every content + exercise file
   would have caught all five networks crashes and the cpp UB.
2. **Guard interactive `input()`** in content/exercise files so they're CI-scriptable.
3. **A few high-value coverage gaps** (consistent across reviewers): distributed consensus (Raft/
   Paxos) and 2PC/sagas are thin in both `dbms/` and `system_design/`; `system_design/` lacks an
   ultra-low-latency/trading-design case (the DE Shaw angle); `quant/` could add timed speed-math +
   combinatorics for the Optiver/IMC screens; `os/` should note **EEVDF replaced CFS in kernel 6.6**
   (a likely 2026-interview follow-up).

## Per-track strengths (why the curriculum is still excellent)
- **quant** — every analytic claim numerically cross-checked against seeded Monte-Carlo; QR-loop-grade derivations (BS PDE, Kyle equilibrium, Avellaneda-Stoikov); 62/62 tests.
- **auth** — real stdlib crypto validated against RFC test vectors (PKCE 7636, TOTP 6238) + a from-scratch RSA key-confusion forgery demo; every defense mapped to a named attack.
- **infra** — correct on the exact things interviewers probe (per-partition ordering, EOS is Kafka→Kafka only, watermarks, Temporal determinism, HPA formula); all 72 files/tests pass.
- **dbms / system_design / os / concurrency / cpp / networks** — consistently HFT/senior-framed, byte-level and runnable, and unusually **honest about simulation limits** (every non-native lesson labels itself a model with a "how the real system differs" section). That honesty is the curriculum's signature strength.

---

*Reviewers found no fabricated content and no dangerous security advice. The firm-attributed
question tags remain style-representative, not verbatim (per `REVIEW.md`).*

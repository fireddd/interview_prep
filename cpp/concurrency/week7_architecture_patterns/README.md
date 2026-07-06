# week7_architecture_patterns

Concurrency **architecture patterns**: how the primitives from weeks 1–6
(threads, atomics, lock-free queues) compose into the process-level designs
that low-latency systems actually ship. Week 6 taught you to build an SPSC/MPMC
ring; this week teaches you where those rings *go* — between pinned cores, in
actor mailboxes, behind a reactor, inside a work-stealing pool — and what
policy governs them when the consumer falls behind.

Historically this folder held only `interview_questions.md` (the patterns were
"applied across weeks 4–8"). That left a gap: the interview questions here
probe designs that were never *built* anywhere in the curriculum. This week
closes that gap with standalone lessons. Day numbering continues week 6's
lettered-insertion convention (`45b`, `45c` → `45d`…`45h`) because week 8
already owns days 46–50.

## Lessons (content/)

| Day | File | What you build |
|-----|------|----------------|
| 45d | `day_45d_thread_per_core_pipeline.cpp` | Thread-per-core / shared-nothing: a feed → book → strategy pipeline over SPSC rings, core-pinning (Linux affinity code + honest macOS behavior), symbol-sharded lanes, measured throughput |
| 45e | `day_45e_actor_model.cpp` | An actor with a bounded mailbox + serial worker; move-only message ownership; head-to-head vs a mutex-guarded shared-state design |
| 45f | `day_45f_event_loop_reactor.cpp` | A `poll(2)`-based reactor: fd registry, run-to-completion handlers, the drain-until-EAGAIN loop, why one slow handler stalls the world |
| 45g | `day_45g_work_stealing_pool.cpp` | A Chase–Lev work-stealing deque (the real memory orders) inside a minimal pool; LIFO-local / FIFO-steal; correctness asserted under load |
| 45h | `day_45h_backpressure_conflation.cpp` | Bounded-queue overflow policies — block, drop-newest, drop-oldest — and a conflating (coalescing) quote queue, THE market-data pattern |

## Capstone

`capstone/capstone_market_data_pipeline.cpp` — the whole week assembled:
a pinned 3-stage market-data pipeline (feed → book builder → strategy) over
SPSC rings with a conflated slow-consumer tap, end-to-end latency histogram
(`steady_clock`, p50/p90/p99/max), and correctness asserts against a
single-threaded reference run.

## Exercises

One `exercises/exercise_day_45X.cpp` per lesson (stub + failing asserts) with
the reference in `solutions/solution_day_45X.cpp`, per `cpp/CONTENT_STANDARD.md`.

## Interview questions

`interview_questions.md` — firm-attributed questions across reactor/proactor,
actors, thread-per-core, SPSC/MPMC, Disruptor, pipelines, work stealing, and
HFT composition. The kernel-bypass/NUMA/SIMD follow-ups it name-drops are
taught hands-on in `cpp/lowlatency_systems/`.

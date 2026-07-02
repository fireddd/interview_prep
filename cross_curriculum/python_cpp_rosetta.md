# Python ↔ C++ Rosetta Stone (concurrency & low-latency)

This curriculum teaches the *concepts* in Python (runnable, readable) and the
*real implementation* in C++ (what the coding round actually expects). The two
are one story: **Python lets you reason about the mechanism; C++ is where the
mechanism is real.** Several lock-free / memory-model topics can only be
*simulated* in Python — under the GIL a "CAS" is a lock and reorderings never
show — so the C++ track exists to make them concrete.

Use this map to (a) see, for any concept, "the Python file that explains it" and
"the C++ file that implements it for real," and (b) know which language the
interview coding round will use.

Legend for **Python fidelity**:
- **Full** — Python demonstrates the real behavior; C++ is just the production spelling.
- **Logic-only** — Python shows correct *coordination logic*, but not the hardware/perf reality (GIL serializes; interpreter overhead masks ns-scale effects).
- **Simulated** — Python fakes the primitive (e.g. CAS ≈ a tiny lock); trust the C++ for the truth.

| Concept | Python (concept) | Python fidelity | C++ (the real thing) | Coding round |
|---|---|---|---|---|
| Atomics & CAS | `day_59` lock-free theory, `day_60` stack | **Simulated** (CAS = a lock under the GIL) | `cpp concurrency/week6 day_41` (real `compare_exchange_weak`, progress guarantees) | C++ |
| Memory ordering | `day_58` memory ordering | **Simulated** (GIL = total order; no reordering to see) | `cpp/week3 day_22` (happens-before, `memory_order` menu), `week6 day_44` seqlock | C++ |
| Treiber stack | `day_60` lock-free stack | **Simulated** | `cpp/week6 day_42` (release/acquire CAS, ABA), `day_45b` hazard pointers | C++ |
| Michael-Scott queue (MPMC) | `day_61` lock-free queue | **Simulated** (one lock behind all "CAS") | `cpp/week6 day_43` (dummy node, tail-help, deferred reclaim) | C++ |
| SPSC ring buffer | `day_64` spsc ring | **Logic-only** | `cpp/week6 day_44` (`atomic` head/tail, acquire/release), `cpp_drills/spsc_ring` | C++ |
| Seqlock / atomic patterns | `day_62` atomic patterns | **Simulated** | `cpp/week6 day_44` (seqlock, `fetch_add` vs CAS) | C++ |
| Concurrent map / RCU | `day_63` concurrent structures | **Logic-only** | `cpp/week6 day_45` (striped map, RCU/COW via `atomic<T*>`) | C++ |
| Safe reclamation (hazard ptr / epoch) | mentioned only | **Simulated** (GC hides the problem) | `cpp/week6 day_45b` (hazard pointers, real concurrent free) | C++ |
| False sharing | `day_04` cache & false sharing | **Logic-only** (interpreter overhead masks the ns effect) | `cpp/week5 day_39` (padding, `alignas(64)`, timed) | C++ |
| Spinlocks (TAS/TTAS/MCS) | `day_05` locks | **Simulated** ("spin" wraps `threading.Lock`) | `cpp/week6 day_41` (real TAS spinlock), `cpp_drills/ttas_spinlock` | C++ |
| Mutex / condition var / semaphore | `day_05`–`day_08` | **Logic-only** | `cpp/week1` (RAII `scoped_lock`, `condition_variable`, `counting_semaphore`) | either |
| Producer/consumer, readers/writers | `day_11`–`day_12` | **Logic-only** | `cpp/week2 day_08–10` | either |
| Thread pool + futures | `day_19` pool, `day_34` futures | **Logic-only** | `cpp/week2 day_15` pool, `cpp/week4 day_27/31/32` (`std::async`, `packaged_task`, gather) | either |
| Coroutines / async | `day_31` asyncio, `day_43` coroutine internals | **Logic-only** (asyncio is real, but single-threaded) | `cpp/week4 day_24` (C++20 coroutines, `co_await`/`co_yield`) | either |
| Deadlock (Coffman, prevention) | `day_09` deadlocks | **Full** | `cpp/week1 day_07` (`scoped_lock` lock-ordering) | either |
| LeetCode concurrency (1114/1116/1195…) | `cross_curriculum/leetcode_concurrency.py` | **Logic-only** | `cpp/week2 day_12–14` + `cpp_drills` | language-dependent |
| Order matching / book | `day_73` matching engine | **Full** (logic) | `cpp_drills/order_book`, `cpp/fundamentals` order-book capstone | C++ |
| Ownership / RAII | Python: `with`, GC, refcounts | n/a (Python hides it) | `cpp/fundamentals/week2` (RAII, `unique_ptr`/`shared_ptr`) | C++ |
| Move semantics / value types | no Python analog | n/a | `cpp/fundamentals/week3` (move ctor, RVO, perfect forwarding) | C++ |
| Templates / STL / UB | no Python analog | n/a | `cpp/fundamentals/week4–7` | C++ |
| **GIL** | `day_27` GIL deep dive | **Full** (it's a Python concept) | *no C++ analog — C++ has real parallelism* | — |
| **Multiprocessing / true parallelism** | `day_28` multiprocessing | **Full** (bypasses the GIL) | native in C++ (`std::thread`) | — |

## The four things Python literally cannot show you (know these cold)

An interviewer at a C++ shop will poke exactly here. For each, the honest answer
is "Python simulates it; here's what's really happening," then the C++.

1. **A real CAS retry loop.** In Python a "CAS" is a `Lock` under the GIL, so it
   never actually spins or loses a race the way hardware does. Real:
   `head.compare_exchange_weak(expected, desired, release, relaxed)` — see
   `cpp/week6 day_41/42`.
2. **Memory reordering.** The GIL imposes a global total order, so Python can't
   show a store being observed out of order. Real: the store-buffer / message-
   passing pattern and why `relaxed` breaks it — `cpp/week3 day_22`.
3. **Cache-line / ns-scale performance.** CPython bytecode dispatch (~50–500 ns)
   drowns out the ~1–100 ns effects (false sharing, cache misses) you're trying
   to measure. Real, timed, with `alignas`: `cpp/week5 day_39`; measure a C port
   with `perf c2c` / `perf stat`.
4. **Safe memory reclamation.** Python's GC frees the node for you, so the
   use-after-free / ABA problem is invisible. Real: hazard pointers make
   concurrent `pop()` free memory safely — `cpp/week6 day_45b`.

## How to use the two tracks together

- **Learning a concept:** read the Python file first (fast, readable), then open
  the paired C++ file and implement it — the mechanism you just reasoned about is
  now real bytes and orderings.
- **Interview prep:** for any C++ shop (see the coding-round column), drill the
  C++ version under a clock with `cpp_interview_coding.py` and the
  `hft_cpp_coding` mock profile (`mock_interview.py`). For Python-heavy quant/
  research shops, the Python track + `leetcode_concurrency.py` is the coding
  round.
- **When an interviewer says "in Python that's simulated — show me the C++":**
  that sentence *is* this document. Point at the C++ file, name the memory
  orders, and explain the reclamation story.

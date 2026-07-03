# C++ Language Fundamentals -- Weekend Learning Schedule

**Pace:** ~2 content days per weekend, with a capstone/buffer weekend at the end of each week.
**Total:** 40 content days + 8 capstones + review/buffer weekends = ~33 weekends (~8 months at one weekend each; ~5 months if you double up).
**Start:** whenever you're ready. Fill in dates as you go.

This is the C++20 language-fundamentals track and an HFT-interview-oriented tour of the
language itself: the object model, RAII and ownership, move semantics, templates and
concepts, the STL, modern idioms, UB/performance, and error handling. It is a sibling of
the `cpp/concurrency/` module — do this one first if the core language feels shaky, then
move on to concurrency.

---

## Folder layout

Everything for a week lives in that week's folder:

```
cpp/fundamentals/
  week1_object_model/
    content/               # day_NN_*.cpp teaching files
    exercises/             # exercise_day_NN.cpp practice files
    capstone/              # the week's project
    interview_questions.md # firm-attributed questions for this week
  week2_raii_smart_pointers/
    ...
  SCHEDULE.md  PROGRESS.md
```

Each week's `interview_questions.md` is that week's firm-attributed interview-question
deck, pulled out into its own file.

---

## Build and run

Configure once; every day/exercise/capstone becomes its own target:

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build
cmake --build cpp/fundamentals/build
```

Target names are the file path with separators replaced by `_`, e.g.
`week1_object_model_content_day_01_value_reference_semantics`. Run a single day with:

```sh
./cpp/fundamentals/build/week1_object_model_content_day_01_value_reference_semantics
```

Build with sanitizers when studying UB, lifetimes, and aliasing (Weeks 1-3, 7):

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build-asan \
  -DCMAKE_CXX_FLAGS="-fsanitize=address,undefined -g -O1"
```

---

## Ordering note (this curriculum is already high-yield-first)

The highest-ROI interview material is front-loaded: the object model and const-correctness
(Week 1), RAII and smart pointers (Week 2), and move semantics (Week 3) are the topics that
dominate C++ interviews. Templates/concepts and the STL (Weeks 4-5) are the next tier;
modern idioms, UB/performance, and error handling (Weeks 6-8) round out the depth that HFT
and low-latency interviews probe. Follow the weeks in order.

**If you must compress for a near-term interview,** prioritize: Week 1 D5 const-correctness +
D2 lifetimes → Week 2 (rule of 0/3/5, `unique_ptr`, `shared_ptr`/`weak_ptr`) → Week 3 D11
value categories + D13 copy elision/RVO → Week 5 D21 sequence containers + D22 unordered
containers → Week 7 D35 cache-friendly layout → Week 8 D39 error codes/`expected`. Backfill
the rest.

---

## Spaced-Repetition Review Loop

One pass per week means early material (the object model, RAII, studied months 1-2) goes
cold by the performance and error-handling weeks. Fix it with a cumulative review cadence
that reuses each week's `interview_questions.md` as a recall deck.

**Every buffer weekend is also a Review Weekend:**

1. **Cold recall** — answer the `interview_questions.md` from your **two oldest completed
   weeks** + the **most recent** week. No notes first; grade yourself, then re-read only
   what you missed.
2. **Re-build and re-run one prior capstone** end-to-end from memory of its design.
3. **Log misses** in the Retention Ledger below and pull their revisit dates in.

**Retention Ledger** — revisit each high-yield topic at expanding intervals (active
recall, ~15 min each).

| Topic | File | +2 wk | +6 wk | +14 wk |
|-------|------|:-----:|:-----:|:------:|
| Rule of 0/3/5 + special member functions | Wk2 D7 | ☐ | ☐ | ☐ |
| `unique_ptr` vs `shared_ptr`/`weak_ptr` + cycles | Wk2 D8-9 | ☐ | ☐ | ☐ |
| Value categories + `std::move` as a cast | Wk3 D11 | ☐ | ☐ | ☐ |
| Copy elision / RVO / NRVO | Wk3 D13 | ☐ | ☐ | ☐ |
| Perfect forwarding + reference collapsing | Wk3 D14 | ☐ | ☐ | ☐ |
| SFINAE vs C++20 concepts | Wk4 D18-19 | ☐ | ☐ | ☐ |
| Container invalidation rules | Wk5 D21-23 | ☐ | ☐ | ☐ |
| `string_view`/`span` lifetime hazards | Wk6 D31 | ☐ | ☐ | ☐ |
| UB + strict aliasing + `bit_cast` | Wk7 D32-33 | ☐ | ☐ | ☐ |
| Exception safety guarantees + `noexcept` moves | Wk8 D37-38 | ☐ | ☐ | ☐ |

Rule of thumb: if you can't cold-recall a ledger row, it resets to +2 wk.

---

## Week 1: Object Model (Days 1-5)

Folder: `week1_object_model/` — see `week1_object_model/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 1 | Day 1 | Value vs reference semantics -- copies vs aliases, pass/return by value/ref, dangling references | `week1_object_model/content/day_01_*` |
| 1 | Day 2 | Object lifetime & storage duration -- automatic/static/thread/dynamic, construction/destruction order | `week1_object_model/content/day_02_*` |
| 2 | Day 3 | Stack, heap & alignment -- memory layout, `alignof`/`alignas`, padding, `new`/`delete` vs stack | `week1_object_model/content/day_03_*` |
| 2 | Day 4 | Trivial, standard-layout & POD -- type traits, memcpy-able types, ABI relevance | `week1_object_model/content/day_04_*` |
| 3 | Day 5 | Const-correctness -- `const`/`constexpr`/`mutable`, const member functions, top- vs low-level const | `week1_object_model/content/day_05_*` |
| 3 | -- | **Capstone: Small-Buffer-Optimized Value Type** | `week1_object_model/capstone/` |
| **4** | **--** | **Buffer / Review: redo Week 1 exercises, cold-recall `interview_questions.md`** | |

## Week 2: RAII and Smart Pointers (Days 6-10)

Folder: `week2_raii_smart_pointers/` — see `week2_raii_smart_pointers/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 5 | Day 6 | RAII & destructors -- scope-bound resource management, destruction order, exception-safe cleanup | `week2_raii_smart_pointers/content/day_06_*` |
| 5 | Day 7 | Rule of 0/3/5 -- special member functions, when to define/delete/default them | `week2_raii_smart_pointers/content/day_07_*` |
| 6 | Day 8 | `std::unique_ptr` -- exclusive ownership, custom deleters, moving ownership, `release`/`reset` | `week2_raii_smart_pointers/content/day_08_*` |
| 6 | Day 9 | `std::shared_ptr` & `std::weak_ptr` -- reference counting, control blocks, breaking cycles | `week2_raii_smart_pointers/content/day_09_*` |
| 7 | Day 10 | `make_unique`/`make_shared` & pitfalls -- single allocation, exception safety, `enable_shared_from_this` | `week2_raii_smart_pointers/content/day_10_*` |
| 7 | -- | **Capstone: Intrusive Reference-Counted Handle** | `week2_raii_smart_pointers/capstone/` |
| **8** | **--** | **Buffer / Review: redo Week 2 exercises, cold-recall** | |

## Week 3: Move Semantics (Days 11-15)

Folder: `week3_move_semantics/` — see `week3_move_semantics/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 9 | Day 11 | Value categories -- lvalue/xvalue/prvalue, `std::move` as a cast, when moves happen | `week3_move_semantics/content/day_11_*` |
| 9 | Day 12 | Move constructor & move assignment -- stealing resources, self-assignment, valid moved-from state | `week3_move_semantics/content/day_12_*` |
| 10 | Day 13 | Copy elision & RVO -- guaranteed elision, NRVO, when returns don't move or copy | `week3_move_semantics/content/day_13_*` |
| 10 | Day 14 | Perfect forwarding -- forwarding references, `std::forward`, reference collapsing | `week3_move_semantics/content/day_14_*` |
| 11 | Day 15 | Move-only types & `noexcept` -- move-only design, why `noexcept` moves matter for containers | `week3_move_semantics/content/day_15_*` |
| 11 | -- | **Capstone: Zero-Copy Move-Only Message Buffer** | `week3_move_semantics/capstone/` |
| **12** | **--** | **Buffer / Review: redo Week 3 exercises, cold-recall** | |

## Week 4: Templates and Generics (Days 16-20)

Folder: `week4_templates_generics/` — see `week4_templates_generics/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 13 | Day 16 | Function & class templates -- instantiation, specialization, template parameters | `week4_templates_generics/content/day_16_*` |
| 13 | Day 17 | Deduction & `decltype` -- template argument deduction, `auto`, `decltype(auto)`, trailing returns | `week4_templates_generics/content/day_17_*` |
| 14 | Day 18 | SFINAE & `enable_if` -- substitution failure, tag dispatch, the detection idiom | `week4_templates_generics/content/day_18_*` |
| 14 | Day 19 | C++20 concepts -- `requires` clauses, constraining templates, better error messages | `week4_templates_generics/content/day_19_*` |
| 15 | Day 20 | Variadic templates & CRTP -- parameter packs, fold expressions, static polymorphism | `week4_templates_generics/content/day_20_*` |
| 15 | -- | **Capstone: Templated Fixed-Size Ring Buffer** | `week4_templates_generics/capstone/` |
| **16** | **--** | **Buffer / Review: redo Week 4 exercises, cold-recall** | |

## Week 5: The STL (Days 21-26)

Folder: `week5_stl/` — see `week5_stl/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 17 | Day 21 | Sequence containers -- `vector`/`deque`/`array`/`list`, growth, iterator/reference invalidation | `week5_stl/content/day_21_*` |
| 17 | Day 22 | Associative & unordered containers -- `map`/`set` vs `unordered_*`, hashing, load factor | `week5_stl/content/day_22_*` |
| 18 | Day 23 | Iterators -- iterator categories, invalidation rules, writing a custom iterator | `week5_stl/content/day_23_*` |
| 18 | Day 24 | Algorithms & `<numeric>` -- `sort`/`find`/`transform`/`accumulate`, complexity, custom comparators | `week5_stl/content/day_24_*` |
| 19 | Day 25 | Ranges & views -- C++20 ranges, lazy views, pipelines, composition | `week5_stl/content/day_25_*` |
| 19 | Day 26 | Allocators -- `std::allocator`, custom/arena allocators, `pmr` polymorphic allocators | `week5_stl/content/day_26_*` |
| 20 | -- | **Capstone: STL-Backed Order Book** | `week5_stl/capstone/` |
| **21** | **--** | **Buffer / Review: redo Week 5 exercises, cold-recall** | |

## Week 6: Modern Idioms (Days 27-31)

Folder: `week6_modern_idioms/` — see `week6_modern_idioms/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 22 | Day 27 | `auto` & structured bindings -- deduction rules, decomposing tuples/structs, when `auto` hurts | `week6_modern_idioms/content/day_27_*` |
| 22 | Day 28 | Lambdas -- captures, mutable/generic lambdas, closures, `std::function` cost | `week6_modern_idioms/content/day_28_*` |
| 23 | Day 29 | `constexpr` & `consteval` -- compile-time computation, `constexpr` functions, immediate functions | `week6_modern_idioms/content/day_29_*` |
| 23 | Day 30 | `optional`, `variant` & `any` -- sum types, `std::visit`, avoiding `bad_variant_access` | `week6_modern_idioms/content/day_30_*` |
| 24 | Day 31 | `string_view` & `span` -- non-owning views, lifetime hazards, zero-copy interfaces | `week6_modern_idioms/content/day_31_*` |
| 24 | -- | **Capstone: Variant-Based Market-Data Message Router** | `week6_modern_idioms/capstone/` |
| **25** | **--** | **Buffer / Review: redo Week 6 exercises, cold-recall** | |

## Week 7: UB and Performance (Days 32-37)

Folder: `week7_ub_performance/` — see `week7_ub_performance/interview_questions.md`.
Build these days under sanitizers (`-fsanitize=address,undefined`) — UB is where the
subtle low-latency bugs live.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 26 | Day 32 | Undefined behavior & sanitizers -- common UB, ASan/UBSan, why UB enables optimizations | `week7_ub_performance/content/day_32_*` |
| 26 | Day 33 | Strict aliasing & `bit_cast` -- type-based alias rules, `std::bit_cast`, `memcpy` type punning | `week7_ub_performance/content/day_33_*` |
| 27 | Day 34 | Inlining, ABI & linkage -- internal/external linkage, `inline`, ODR, ABI stability | `week7_ub_performance/content/day_34_*` |
| 27 | Day 35 | Cache-friendly layout -- AoS vs SoA, false sharing, data-oriented design, `alignas` for hot data | `week7_ub_performance/content/day_35_*` |
| 28 | Day 36 | Branch prediction -- branchless code, `[[likely]]`/`[[unlikely]]`, predictable data layout | `week7_ub_performance/content/day_36_*` |
| 28 | Day 37 | Measuring latency -- TSC/`rdtscp`/`cntvct_el0`, DCE barriers, warmup, p50/p99/p99.9, `perf stat`/`c2c`, Google Benchmark | `week7_ub_performance/content/day_37_*` |
| 28 | -- | **Capstone: Cache-Optimized Tick Aggregator** | `week7_ub_performance/capstone/` |
| **29** | **--** | **Buffer / Review: re-run Week 7 demos under sanitizers, cold-recall** | |

## Week 8: Error Handling (Days 37-40)

Folder: `week8_error_handling/` — see `week8_error_handling/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 30 | Day 37 | Exceptions & safety guarantees -- throw/catch, stack unwinding, basic/strong/nothrow guarantees | `week8_error_handling/content/day_37_*` |
| 30 | Day 38 | `noexcept` & moves -- `noexcept` specification, the move/`noexcept` container contract, destructors | `week8_error_handling/content/day_38_*` |
| 31 | Day 39 | Error codes & `std::expected` -- error codes vs exceptions, `std::expected`, `std::error_code` | `week8_error_handling/content/day_39_*` |
| 31 | Day 40 | RTTI & `dynamic_cast` -- runtime type info, `typeid`, `dynamic_cast` cost, avoiding it in hot paths | `week8_error_handling/content/day_40_*` |
| 32 | -- | **Capstone: `expected`-Based Order-Entry Pipeline** | `week8_error_handling/capstone/` |
| **33** | **--** | **Buffer / Final review: cold-recall all weeks, pick a capstone to extend** | |

---

## Progress Tracker

```
Week 1:  [1] [2] [3] [4] [5] [cap] [buf]
Week 2:  [6] [7] [8] [9] [10] [cap] [buf]
Week 3:  [11] [12] [13] [14] [15] [cap] [buf]
Week 4:  [16] [17] [18] [19] [20] [cap] [buf]
Week 5:  [21] [22] [23] [24] [25] [26] [cap] [buf]
Week 6:  [27] [28] [29] [30] [31] [cap] [buf]
Week 7:  [32] [33] [34] [35] [36] [37] [cap] [buf]
Week 8:  [37] [38] [39] [40] [cap] [buf]
```

## Tips for Weekend Learning

- **Saturday = learn, Sunday = practice.** Build and read the day's `.cpp` file on
  Saturday, do the matching `exercise_day_NN.cpp` on Sunday. If both feel light, do two
  content days on Saturday and both exercises on Sunday.
- **Buffer weekends are not optional.** Use them to redo exercises you struggled with,
  extend a capstone, or rest. They double as the spaced-repetition review weekend.
- **Build and run every demo.** Don't just read the code — compile the target and watch
  the output. Modify parameters and re-run.
- **Run the lifetime, UB, and aliasing days under sanitizers.** AddressSanitizer and
  UndefinedBehaviorSanitizer (`-fsanitize=address,undefined`) catch the dangling-reference
  and UB bugs that dominate C++ interviews and low-latency debugging.
- **Do exercises before checking solutions.** The struggle is where learning happens.
- **Keep a notes file.** Write down things that surprised you — those insights stick.
- **Cold-recall each week's `interview_questions.md`.** These are firm-attributed and
  grounded in that week's files — the fastest way to convert study into interview reps.

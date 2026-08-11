# C++ Language Fundamentals Progress Tracker

> **End-of-phase quiz:** No per-day scores are tracked. At the end of each phase (or week for weekly-structured tracks), Claude quizzes me verbally on that phase's material to test retention; weak spots are noted for review.

Goal: finish before 2027.

Weekly time budget: 5-6 hours/week.

Check-in cadence: Sunday evening.

Recommended pace from 2026-07-02 to 2026-12-31: about 26 weeks. The curriculum
has 40 lesson-days plus 8 capstones and review/buffer weekends, so aim for 2-3
study units most weeks.

This module is the C++20 language-fundamentals track: an HFT-interview-oriented
tour of the object model, RAII/ownership, move semantics, templates/concepts, the
STL, modern idioms, UB/performance, and error handling. It is a sibling of the
`cpp/concurrency/` module; do this one first if the language itself is shaky.

Build once before you start (all days compile from a single tree):

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build
cmake --build cpp/fundamentals/build
```

Each `content/day_NN_*.cpp` and `exercise_day_NN.cpp` becomes its own runnable
target (e.g. `week1_object_model_content_day_01_value_reference_semantics`).

Status legend:
- Not started
- In progress
- Done
- Needs review

## Weekly Rhythm

| Day | Target |
|---|---|
| Weekdays | Optional 10-20 minute review or reading |
| Saturday | Main study block: read/build/run the day's `.cpp` file, take notes |
| Sunday | Exercise + interview-question recall from this week's `interview_questions.md` |
| Sunday evening | Accountability check-in |

## Week 1: Object Model (Days 1-5)

Folder: `week1_object_model/` — questions in `week1_object_model/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 1 | Value vs reference semantics -- copies vs aliases, pass/return by value/ref, dangling references | [ ] | [ ] | Not started |  |
| 2 | Object lifetime & storage duration -- automatic/static/thread/dynamic, construction/destruction order | [ ] | [ ] | Not started |  |
| 3 | Stack, heap & alignment -- memory layout, `alignof`/`alignas`, padding, `new`/`delete` vs stack | [ ] | [ ] | Not started |  |
| 4 | Trivial, standard-layout & POD -- type traits, when types are memcpy-able, ABI relevance | [ ] | [ ] | Not started |  |
| 5 | Const-correctness -- `const`/`constexpr`/`mutable`, const member functions, top-level vs low-level const | [ ] | [ ] | Not started |  |
| Cap | Small-Buffer-Optimized Value Type | [ ] | [ ] | Not started |  |

## Week 2: RAII and Smart Pointers (Days 6-10)

Folder: `week2_raii_smart_pointers/` — questions in `week2_raii_smart_pointers/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 6 | RAII & destructors -- scope-bound resource management, destruction order, exception-safe cleanup | [ ] | [ ] | Not started |  |
| 7 | Rule of 0/3/5 -- special member functions, when to define/delete/default them | [ ] | [ ] | Not started |  |
| 8 | `std::unique_ptr` -- exclusive ownership, custom deleters, moving ownership, `release`/`reset` | [ ] | [ ] | Not started |  |
| 9 | `std::shared_ptr` & `std::weak_ptr` -- reference counting, control blocks, breaking cycles | [ ] | [ ] | Not started |  |
| 10 | `make_unique`/`make_shared` & pitfalls -- single allocation, exception safety, `enable_shared_from_this` | [ ] | [ ] | Not started |  |
| Cap | Intrusive Reference-Counted Handle | [ ] | [ ] | Not started |  |

## Week 3: Move Semantics (Days 11-15)

Folder: `week3_move_semantics/` — questions in `week3_move_semantics/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 11 | Value categories -- lvalue/xvalue/prvalue, `std::move` as a cast, when moves happen | [ ] | [ ] | Not started |  |
| 12 | Move constructor & move assignment -- stealing resources, self-assignment, leaving valid moved-from state | [ ] | [ ] | Not started |  |
| 13 | Copy elision & RVO -- guaranteed elision, NRVO, when returns don't move or copy | [ ] | [ ] | Not started |  |
| 14 | Perfect forwarding -- forwarding references, `std::forward`, reference collapsing | [ ] | [ ] | Not started |  |
| 15 | Move-only types & `noexcept` -- move-only design, why `noexcept` moves matter for containers | [ ] | [ ] | Not started |  |
| Cap | Zero-Copy Move-Only Message Buffer | [ ] | [ ] | Not started |  |

## Week 4: Templates and Generics (Days 16-20)

Folder: `week4_templates_generics/` — questions in `week4_templates_generics/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 16 | Function & class templates -- instantiation, specialization, template parameters | [ ] | [ ] | Not started |  |
| 17 | Deduction & `decltype` -- template argument deduction, `auto`, `decltype(auto)`, trailing return types | [ ] | [ ] | Not started |  |
| 18 | SFINAE & `enable_if` -- substitution failure, tag dispatch, detection idiom | [ ] | [ ] | Not started |  |
| 19 | C++20 concepts -- `requires` clauses, constraining templates, better error messages | [ ] | [ ] | Not started |  |
| 20 | Variadic templates & CRTP -- parameter packs, fold expressions, static polymorphism | [ ] | [ ] | Not started |  |
| Cap | Templated Fixed-Size Ring Buffer | [ ] | [ ] | Not started |  |

## Week 5: The STL (Days 21-26)

Folder: `week5_stl/` — questions in `week5_stl/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 21 | Sequence containers -- `vector`/`deque`/`array`/`list`, growth, iterator/reference invalidation, per-impl `deque` block sizes | [ ] | [ ] | Not started |  |
| 21b | Intrusive containers -- hooks in your type, O(1) unlink from the object, tagged multi-list membership, the ownership cost | [ ] | [ ] | Not started |  |
| 22 | Associative & unordered containers -- `map`/`set` vs `unordered_*`, hashing, load factor | [ ] | [ ] | Not started |  |
| 22b | Flat hash maps -- why the standard mandates node storage, SwissTable H1/H2 control bytes, `absl`/`F14`/`unordered_flat_map` | [ ] | [ ] | Not started |  |
| 23 | Iterators -- iterator categories, invalidation rules, writing a custom iterator | [ ] | [ ] | Not started |  |
| 24 | Algorithms & `<numeric>` -- `sort`/`find`/`transform`/`accumulate`, complexity, custom comparators | [ ] | [ ] | Not started |  |
| 25 | Ranges & views -- C++20 ranges, lazy views, pipelines, composition | [ ] | [ ] | Not started |  |
| 26 | Allocators -- `std::allocator`, custom/arena allocators, `pmr` polymorphic allocators | [ ] | [ ] | Not started |  |
| Cap | STL-Backed Order Book | [ ] | [ ] | Not started |  |

## Week 6: Modern Idioms (Days 27-31)

Folder: `week6_modern_idioms/` — questions in `week6_modern_idioms/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 27 | `auto` & structured bindings -- deduction rules, decomposing tuples/structs, when `auto` hurts | [ ] | [ ] | Not started |  |
| 28 | Lambdas -- captures, mutable/generic lambdas, closures, `std::function` cost | [ ] | [ ] | Not started |  |
| 28b | Callable wrappers -- `std::function`'s const & copyability defects (ABI-locked), `move_only_function`/`copyable_function`/`function_ref`, SBO is unspecified | [ ] | [ ] | Not started |  |
| 29 | `constexpr` & `consteval` -- compile-time computation, `constexpr` functions, immediate functions | [ ] | [ ] | Not started |  |
| 30 | `optional`, `variant` & `any` -- sum types, `std::visit`, avoiding `bad_variant_access` | [ ] | [ ] | Not started |  |
| 31 | `string_view` & `span` -- non-owning views, lifetime hazards, zero-copy interfaces | [ ] | [ ] | Not started |  |
| Cap | Variant-Based Market-Data Message Router | [ ] | [ ] | Not started |  |

## Week 7: UB and Performance (Days 32-37)

Folder: `week7_ub_performance/` — questions in `week7_ub_performance/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 32 | Undefined behavior & sanitizers -- common UB, ASan/UBSan, why UB enables optimizations | [ ] | [ ] | Not started |  |
| 33 | Strict aliasing & `bit_cast` -- type-based alias rules, `std::bit_cast`, `memcpy` type punning | [ ] | [ ] | Not started |  |
| 34 | Inlining, ABI & linkage -- internal/external linkage, `inline`, ODR, ABI stability | [ ] | [ ] | Not started |  |
| 35 | Cache-friendly layout -- AoS vs SoA, false sharing, data-oriented design, `alignas` for hot data | [ ] | [ ] | Not started |  |
| 36 | Branch prediction -- branchless code, `[[likely]]`/`[[unlikely]]`, predictable data layout | [ ] | [ ] | Not started |  |
| 37 | Measuring latency -- TSC/`rdtscp`/`cntvct_el0`, DCE barriers, warmup, p50/p99/p99.9, `perf stat`/`c2c`, Google Benchmark | [ ] | [ ] | Not started |  |
| Cap | Cache-Optimized Tick Aggregator | [ ] | [ ] | Not started |  |

## Week 8: Error Handling (Days 37-40)

Folder: `week8_error_handling/` — questions in `week8_error_handling/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 37 | Exceptions & safety guarantees -- throw/catch, stack unwinding, basic/strong/nothrow guarantees | [ ] | [ ] | Not started |  |
| 38 | `noexcept` & moves -- `noexcept` specification, the move/`noexcept` container contract, destructors | [ ] | [ ] | Not started |  |
| 39 | Error codes & `std::expected` -- error codes vs exceptions, `std::expected`, `std::error_code` | [ ] | [ ] | Not started |  |
| 40 | RTTI & `dynamic_cast` -- runtime type info, `typeid`, `dynamic_cast` cost, avoiding it in hot paths | [ ] | [ ] | Not started |  |
| Cap | `expected`-Based Order-Entry Pipeline | [ ] | [ ] | Not started |  |

## Weekly Check-in Template

Use this every Sunday evening:

1. What did I complete this week?
2. How many hours did I spend?
3. What concept felt hardest?
4. What exercise or capstone should I redo?
5. Next week target:

## First Week Target

- Complete Day 1: Value vs reference semantics.
- Complete Day 2: Object lifetime & storage duration.
- Get the CMake build working and run at least one day's target end-to-end.
- If time remains, start Day 3: Stack, heap & alignment.

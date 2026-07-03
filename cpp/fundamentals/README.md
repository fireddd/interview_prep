# C++ Language Fundamentals

An HFT-interview-oriented C++20 curriculum for the language itself — the object
model, ownership, and the systems idioms that C++ interviews actually test.
Where `cpp/concurrency/` teaches concurrency, this module teaches the core
language: how objects live and die, how ownership and moves work, how templates
and the STL fit together, and where undefined behavior and performance bite.

It takes you from **working C++ programmer to expert** over **8 weeks / 40
lesson-days**, plus 8 capstones. It is *not* an introduction to programming: it
assumes you can already read and write basic C++ (the LeetCode level — loops,
`vector`/`unordered_map`, functions, classes) and teaches the language and
runtime *underneath* that. If the build system, headers, references-vs-pointers,
or "what is undefined behavior" feel shaky, start with
[`week0_onramp/`](week0_onramp/) first.

Layout is week-first; each week folder has `content/`, `exercises/`, `capstone/`,
and `interview_questions.md`. Every `.cpp` file is a standalone program with its
own `main()`.

The **exercises are do-it-yourself**: each `exercises/exercise_day_NN.cpp` gives
you a problem, a quiz, and stubbed functions with `// TODO(you)` markers plus an
`assert`-based test harness that fails until your implementation is correct. The
worked reference lives separately in `solutions/solution_day_NN.cpp` — open it
only after you've tried. See [`../CONTENT_STANDARD.md`](../CONTENT_STANDARD.md)
for the authoring bar every lesson meets.

## Weeks

- `week0_onramp` (4 lessons) — **start here if you only know LeetCode C++**: how a C++ program builds, values/references/pointers, stack/heap/ownership, and undefined behavior + sanitizers
- `week1_object_model` (Days 1-5) — value/reference semantics, object lifetime & storage duration, stack/heap/alignment, trivial/standard-layout/POD, const-correctness
- `week2_raii_smart_pointers` (Days 6-10) — RAII/destructors, rule of 0/3/5, `unique_ptr`, `shared_ptr`/`weak_ptr`, `make_*` & pitfalls
- `week3_move_semantics` (Days 11-15) — value categories, move ctor/assignment, copy elision/RVO, perfect forwarding, move-only & `noexcept`
- `week4_templates_generics` (Days 16-20) — function/class templates, deduction/`decltype`, SFINAE/`enable_if`, C++20 concepts, variadic/CRTP
- `week5_stl` (Days 21-26) — sequence containers, associative/unordered, iterators, algorithms/`<numeric>`, ranges/views, allocators
- `week6_modern_idioms` (Days 27-31) — `auto`/structured bindings, lambdas, `constexpr`/`consteval`, `optional`/`variant`/`any`, `string_view`/`span`
- `week7_ub_performance` (Days 32-37) — UB/sanitizers, strict aliasing/`bit_cast`, inlining/ABI/linkage, cache-friendly layout, branch prediction, latency measurement (TSC, benchmark pitfalls, percentiles)
- `week8_error_handling` (Days 37-40) — exceptions/safety guarantees, `noexcept` & moves, error codes/`std::expected`, RTTI/`dynamic_cast`

Each week ends in an HFT-flavored capstone (SBO value type, intrusive
ref-counted handle, zero-copy message buffer, templated ring buffer, STL-backed
order book, variant message router, cache-optimized tick aggregator, and an
`expected`-based order-entry pipeline).

## Build

Every day, exercise, and capstone becomes its own runnable target:

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build
cmake --build cpp/fundamentals/build
```

Target names are the source path with `/` and `-` replaced by `_` and `.cpp`
stripped, e.g. `week1_object_model_content_day_01_value_reference_semantics`.
Run one target directly:

```sh
./cpp/fundamentals/build/week1_object_model_content_day_01_value_reference_semantics
```

Build the UB, lifetime, and aliasing days under sanitizers:

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build-asan \
  -DCMAKE_CXX_FLAGS="-fsanitize=address,undefined -g -O1"
```

## Start here

- [`SCHEDULE.md`](SCHEDULE.md) — weekend-by-weekend study plan (~33 weekends), with the ordering note and the spaced-repetition review loop
- [`PROGRESS.md`](PROGRESS.md) — per-week / per-day progress tracker with status and quiz-score columns

Do this module before `cpp/concurrency/` if the core language feels shaky.

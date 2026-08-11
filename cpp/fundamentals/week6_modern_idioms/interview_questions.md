# Interview Questions — week6_modern_idioms

_C++ fundamentals curriculum. Firm-attributed questions for this week, grounded in this week's content/exercise/capstone files. Day numbers point to the file that prepares you for each question. Emphasis is on modern C++17/20 vocabulary — `auto` deduction and structured bindings, lambdas/closures, `constexpr`/`consteval`/`constinit`, the `optional`/`variant`/`any` vocabulary types, and the non-owning `string_view`/`span` views — with the HFT lens of zero hidden copies, zero-allocation parsing, and non-virtual dispatch._

- "What deduction rules does `auto` follow? Given `const int& r`, what type is `auto x = r;` and why?" — Jane Street (Day 27)
- "Why does `for (auto [k, v] : big_map)` silently copy every element, and what's the fix?" — Optiver/IMC (Day 27)
- "`auto v = some_vector_of_bool[i];` — what's the actual type of `v`, and why does mutating it write back into the container?" — HRT (Day 27)
- "Explain `decltype(auto)` versus `auto` for a forwarding wrapper's return type. When does the difference cause a dangling reference or an unwanted copy?" — Citadel (Day 27)
- "What is a structured binding, really? Is `auto& [a, b] = pair;` introducing two references, and can you capture those names in a lambda?" — Two Sigma (Day 27)
- "How do init-statements in `if`/`switch` (C++17) and range-for (C++20) improve lifetime hygiene? Give a bug they prevent." — DE Shaw (Day 27)
- "Desugar a lambda into the equivalent hand-written class. Where do the captures live, and why is `operator()` const by default?" — Jane Street (Day 28)
- "Contrast capture by value and by reference. Show a use-after-free where a `[&]` capture outlives its frame, and fix it." — Jump Trading (Day 28)
- "What does `mutable` do to a lambda, and when do you actually need it? Walk through a per-closure counter." — SIG (Day 28)
- "How do you move a `unique_ptr` into a closure? Explain init-capture `[p = std::move(x)]` and why plain capture can't do it." — Citadel (Day 28)
- "Generic lambda `[](auto x)` vs C++20 template lambda `[]<class T>(T)` — what does each generate, and when do you need to name `T`?" — Hudson River Trading (Day 28)
- "When does a lambda convert to a plain function pointer, and why does that matter for passing callbacks to a C API?" — Flow Traders (Day 28)
- "You pass a lambda comparator to `std::sort` on the hot path. Why is that typically faster than a `std::function` or a function pointer?" — Tower Research (Day 28)
- "`constexpr` vs `consteval` vs `constinit` — define each precisely and give one use where only that one is correct." — Jane Street (Day 29)
- "What guarantees does `consteval` add over `constexpr`, and why can't you pass a run-time argument to an immediate function?" — Five Rings Capital (Day 29)
- "How does `constinit` fix the static-initialization-order fiasco, and how does it differ from `const`?" — DRW (Day 29)
- "Explain `if constexpr`. Why can the discarded branch contain code that wouldn't compile for the current type?" — Akuna Capital (Day 29)
- "Build a compile-time lookup table with a `constexpr` function returning `std::array`. Where does the table live, and what's the run-time cost of indexing it?" — Headlands Technologies (Day 29)
- "Walk through how `constexpr` relaxed from C++11 to C++14 to C++20 (loops, mutation, allocation). What can you do at compile time now that you couldn't before?" — Quadeye (Day 29)
- "When do you return `std::optional<T>` instead of a sentinel or an out-parameter? What does `value_or` cost you that people forget?" — Optiver/IMC (Day 30)
- "Explain `std::variant` as a tagged union. How can it become `valueless_by_exception`, and how do you query the active alternative safely?" — Two Sigma (Day 30)
- "Model a closed set of decoded wire messages as a `std::variant` and dispatch with `std::visit`. Why is this preferable to a virtual class hierarchy on the hot path?" — Jump Trading (Day 30)
- "Explain the `overloaded{...}` visitor idiom. What does the deduction guide do, and why must the visitor handle every alternative?" — HRT (Day 30)
- "When is `std::any` the right tool versus `std::variant`? What does `any_cast` do on a type mismatch, and what's the storage cost?" — Squarepoint Capital (Day 30)
- "Sketch the C++23 monadic `optional` interface (`and_then`/`transform`/`or_else`). How would you chain three fallible parse steps without unpacking?" — QRT (Day 30)
- "What exactly does a `std::string_view` store, and why is it not guaranteed to be null-terminated? What breaks if you hand `data()` to a C API?" — Jane Street (Day 31)
- "`std::string_view sv = function_returning_string();` — is this safe? Explain the dangling temporary and when lifetime extension does or doesn't apply." — Citadel (Day 31)
- "How does `std::span` decouple an algorithm from `vector`/`array`/C-array storage? Contrast static extent `span<T,N>` with dynamic extent." — Flow Traders (Day 31)
- "A `std::span` into a `std::vector` starts returning garbage after some `push_back`s. What happened, and how do you design around it?" — DE Shaw (Day 31)
- "Design a zero-copy parser for a fixed-layout FIX/ITCH message using `string_view`/`span`. What lifetime invariant must every extracted view satisfy?" — Tower Research (Day 31)
- "You're building a typed config/value store from `variant` + `optional` + `string_view`. How do you make 'missing key' and 'wrong type' both return `nullopt` cleanly, and why avoid exceptions here?" — WorldQuant (Capstone)
- "Why use `std::from_chars` over `std::stoi`/`stod` in a low-latency parser? Discuss allocation, locale, and error reporting." — Jane Street (Capstone)

## Callable wrappers beyond `std::function` (Day 28b)

- "Explain `std::function`." — asked everywhere (Day 28b) — *type erasure + SBO + allocation fallback is the opening, not the answer; follow with the const defect, the copyability requirement, and the C++23/26 successors*
- "A `const std::function<void()>&` can mutate captured state. Show me why, and explain why the committee can't fix it." — HRT (Day 28b) — *`operator()` is const but forwards to a non-const call operator; the qualifier is part of the mangled name, so a fix is an ABI break*
- "Your thread pool stores `std::function<void()>` and won't compile with a task that captures a `unique_ptr`. Diagnose it." — Jane Street (Day 28b) — *`std::function` requires a CopyConstructible target; use C++23 `std::move_only_function`*
- "`std::is_constructible_v<std::function<int()>, MoveOnlyLambda>` reports `true` but the construction doesn't compile. Explain." — Jump Trading (Day 28b) — *the CopyConstructible requirement is a Mandates, not a constraint, so it doesn't remove the overload and you can't SFINAE on it*
- "Does a small lambda stored in a `std::function` allocate?" — Citadel (Day 28b) — *unspecified; the SBO is implementation-defined, and libstdc++ additionally requires the target to be nothrow-move-constructible to qualify*
- "What is `std::function_ref` and when is it the right parameter type? What's the hazard?" — Optiver/IMC (Day 28b) — *non-owning two pointers, never allocates; dangles if stored, exactly like `string_view`*
- "You need a callable on the order path with no possibility of a malloc. What do you reach for?" — DRW (Day 28b) — *a template parameter so the call inlines, or a fixed-capacity wrapper (SG14 `inplace_function`) that `static_assert`s instead of allocating*

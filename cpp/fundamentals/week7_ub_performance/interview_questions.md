# Interview Questions — week7_ub_performance

_C++ language-fundamentals curriculum, performance week. Firm-attributed questions grounded in this week's content/exercise files. Day numbers point to the content/exercise file that prepares you for each question. This is the week where microarchitecture meets the language: undefined behavior and the optimizer, legal type punning, linkage and inlining, cache-conscious data layout, and branch prediction. Emphasis is on the HFT hot path — where a single UB, a stray cache miss, or an unpredictable branch is measurable latency or a mispriced order._

## Day 32 — Undefined Behavior and Sanitizers

- "Define undefined, unspecified, and implementation-defined behavior — three distinct categories. Give a C++ example of each." — Jane Street (Day 32)
- "A signed `int` overflows in a hot loop. Explain concretely how the optimizer can use that UB to delete a bounds check *elsewhere* in the function." — Jump Trading (Day 32)
- "Why is signed overflow UB while unsigned overflow is defined? Show the standard idiom to get 2's-complement wraparound without UB." — HRT (Day 32)
- "You have `for (int i = 0; i <= n; ++i)` where `n` can be `INT_MAX`. What's the bug, and why can `-O2` turn it into an infinite loop that `-O0` doesn't?" — Citadel (Day 32)
- "Walk me through what AddressSanitizer instruments — redzones, shadow memory, quarantine — and its rough runtime/memory overhead. Why can't you ship it?" — Two Sigma (Day 32)
- "Which sanitizer catches which bug class: ASan, UBSan, TSan, MSan? What's the overhead of each and which do you run in CI vs in a fuzzing harness?" — Optiver/IMC (Day 32)
- "A use-after-free 'works' in your debug build and corrupts data in production. Explain why, and why that's the most dangerous kind of bug in a trading system." — DRW (Day 32)
- "Is forming a one-past-the-end pointer legal? Is dereferencing it? Is comparing it? Draw the exact line the standard draws." — Five Rings Capital (Day 32)
- "Your pricing kernel passes all tests but you suspect latent UB. Design a testing strategy — sanitizers, fuzzing, `-fsanitize=undefined -fno-sanitize-recover`, differential testing — to gain confidence before it touches the market." — Point72 (Day 32)
- "Reading an uninitialized `int` — is it UB, or just an unspecified value? Does the answer change for `unsigned char`? Why does this distinction matter for `std::vector` reserve patterns?" — SIG (Day 32)

## Day 33 — Strict Aliasing, Type Punning, and std::bit_cast

- "State the strict aliasing rule precisely. What optimization does it enable, and why does `*(int*)&myFloat` invoke UB?" — Jane Street (Day 33)
- "You're decoding a packed binary market-data message. A colleague `reinterpret_cast`s the buffer to a `struct*`. Name both bugs — aliasing and alignment — and rewrite it correctly." — Jump Trading (Day 33)
- "Compare `std::bit_cast` and `std::memcpy` for type punning. State `bit_cast`'s exact preconditions and when you're forced to fall back to `memcpy`." — HRT (Day 33)
- "Why is a fixed-size `std::memcpy` 'free' in an optimized build if it's a function call?" — Optiver/IMC (Day 33)
- "`char*`, `unsigned char*`, and `std::byte*` may alias any object. Does that symmetry work in reverse — can an `int*` legally alias a `float`? Explain." — Citadel (Day 33)
- "Show how to build a monotonic integer sort key from a non-negative IEEE-754 `double` using `bit_cast`, and explain why the bit pattern is order-preserving." — DRW (Day 33)
- "When would you reach for `-fno-strict-aliasing`? What performance does it cost, and why is fixing the code almost always better?" — Two Sigma (Day 33)
- "Is a union-based type pun legal in C++ (as opposed to C)? What does the standard actually say about reading the inactive member?" — Five Rings Capital (Day 33)
- "`std::bit_cast` is `constexpr`. What can it do at compile time that `memcpy` historically could not, and why does that matter for a `constexpr` price-table build?" — Akuna Capital (Day 33)

## Day 34 — Inlining, ODR, ABI, Name Mangling, and LTO

- "What does `inline` actually mean on a free function? Distinguish its linkage semantics from the 'splice the body' hint." — Jane Street (Day 34)
- "State the One Definition Rule. Two translation units define the same `inline` function with slightly different bodies — what happens, and why is there no compiler diagnostic?" — HRT (Day 34)
- "Walk me from `.cpp` to running binary: preprocessing, translation units, object files, the linker, symbols. Where does inlining happen and where does it stop?" — Two Sigma (Day 34)
- "Why does a virtual call usually block inlining? Name every mechanism that can recover it: `final`, known concrete type, LTO, speculative devirtualization." — Jump Trading (Day 34)
- "What does name mangling encode, and why is it necessary? Decode roughly what `_Z3fooid` means." — Citadel (Day 34)
- "When and why do you use `extern \"C\"`? What C++ features do you give up at that boundary, and why is that the price of a stable ABI?" — Optiver/IMC (Day 34)
- "Contrast internal and external linkage. Give three ways to give a helper internal linkage and explain why that helps the optimizer." — SIG (Day 34)
- "Your hot function lives in another translation unit and won't inline, costing you on the order-entry path. Give three fixes and their tradeoffs — header-only, LTO, `__attribute__((always_inline))`." — DRW (Day 34)
- "What is an ABI break? Why can adding a private data member or reordering members of a class in a shared library crash callers that weren't recompiled?" — Point72 (Day 34)
- "How does Link-Time Optimization change inlining, and what are its costs — build time, debuggability, binary size?" — QRT (Day 34)

## Day 35 — Cache-Friendly Data Layout

- "Give the rough latency of L1, L2, L3, and a main-memory miss in nanoseconds and cycles. Why does this make layout, not instruction count, the thing to optimize on the hot path?" — Headlands Technologies (Day 35)
- "What is false sharing? Two threads increment adjacent counters and throughput collapses. Explain it at the cache-coherence level and fix it with `alignas` — without changing the algorithm." — Jump Trading (Day 35)
- "Why `alignas(std::hardware_destructive_interference_size)` rather than hardcoding 64? When would 64 be wrong?" — Citadel (Day 35)
- "AoS vs SoA: for a strategy that scans one field across a million quotes, which layout, and quantify the difference in bytes-touched-per-cache-line." — Jane Street (Day 35)
- "Reorder these struct fields to minimize padding and tell me the new `sizeof`. Now explain from alignment rules why the padding appeared." — Optiver/IMC (Day 35)
- "Explain the hardware prefetcher. What access patterns does it reward, and why does a linked list defeat it while a flat array feeds it?" — HRT (Day 35)
- "When is `__builtin_prefetch` worth it, and when does it hurt? What must be true about your available work to hide the latency?" — Two Sigma (Day 35)
- "Design the in-memory representation of an order book optimized for a hot 'best bid/ask' read path. Justify every layout choice by cache behavior." — Flow Traders (Day 35)
- "Explain the MESI protocol and how a shared, frequently-written cache line becomes a scalability bottleneck across cores/sockets." — Jump Trading (Day 35)
- "What is 'mechanical sympathy'? Give three concrete layout decisions where ignoring the cache wrecks a C++ kernel's latency." — Headlands Technologies (Day 35)
- "Your matrix multiply is memory-bound. Explain loop reordering (i,j,k → i,k,j) and cache blocking, and why both preserve the result while cutting misses." — QRT (Day 35, capstone)

## Day 36 — Branch Prediction, [[likely]], and Branchless Code

- "Explain the pipeline cost of a branch misprediction in cycles. Why are loop conditions nearly free while a data-dependent branch on random data is expensive?" — Jane Street (Day 36)
- "The classic sorted-array benchmark: the *same* branchy loop runs several times faster on sorted data. Explain why from the branch predictor's point of view." — Jump Trading (Day 36)
- "What do `[[likely]]` and `[[unlikely]]` actually do? Be precise: do they touch the hardware branch predictor?" — HRT (Day 36)
- "Rewrite `if (x >= threshold) ++count;` branchlessly. When is the branchless version *slower* than the branch?" — Optiver/IMC (Day 36)
- "How does the compiler turn a `?:` or `std::clamp` into a `cmov`? What's the tradeoff versus a conditional jump?" — Citadel (Day 36)
- "Walk through Profile-Guided Optimization: the instrument/collect/rebuild cycle, what it learns, and how it relates to hand-placed `[[likely]]` hints." — Two Sigma (Day 36)
- "Your order-entry hot path has an error check that fires once in a million messages. How do you structure it so the common case is the fall-through and the branch never pollutes the predictor or I-cache?" — DRW (Day 36)
- "Compare eliminating a branch three ways: `[[likely]]` hint, branchless arithmetic, and lookup table. When is each the right call on the hot path?" — Point72 (Day 36)
- "Why can adding `[[unlikely]]` to a cold path speed up the hot path even though the hot path's instructions didn't change?" — SIG (Day 36)
- "You measure a strategy's tail latency and see spikes correlated with unpredictable market conditions. How would branch behavior explain the tail, and how would you make the kernel data-independent?" — Five Rings Capital (Day 36)

## Interference size, spread, and optimization level (Days 35, 37)

- "You said `alignas(std::hardware_destructive_interference_size)`. Why does production code hardcode 64 with a `static_assert` instead?" — HRT (Day 35) — *the constant is implementation-defined and leaks into struct layout, so two TUs built with different toolchains disagree about `sizeof`/`alignof` of the same type — an ODR violation with no diagnostic. GCC warns by default: `-Winterference-size`.*
- "Is 64 always the right padding?" — Citadel (Day 35) — *no; Apple Silicon P-cores use 128-byte lines while E-cores use 64, and x86 adjacent-line prefetch sometimes makes 128 the value that actually stops the ping-pong*
- "You've reported a mean latency. How do you report the spread?" — Jane Street (Day 37) — *IQR (p75−p25) for the body plus absolute tail percentiles; NOT stddev, which assumes a normal distribution latency data does not have — `mean ± 2σ` can yield a negative lower bound*
- "Why is standard deviation the wrong spread statistic for latency?" — Jump Trading (Day 37) — *it squares deviations, so a single 10-µs outlier dominates it; IQR is a rank statistic and is unmoved by the tail*
- "Your benchmark is 30% faster at `-O3` than `-O2`. What happened, and is `-O3` the right default?" — Optiver/IMC (Day 37) — *usually the vectorizer's cost model; `-O3` is not reliably faster and often loses on branch-heavy parsing because extra inlining blows the i-cache. Quote the `-O` level with every number.*
- "A microbenchmark result surprises you. What's your next step?" — Two Sigma (Day 37) — *read the generated assembly — Compiler Explorer, `-S -masm=intel`, or `perf annotate` — not another timing run*

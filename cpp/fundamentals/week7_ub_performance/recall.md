# Recall — Week 7: Undefined Behavior & Performance

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week7_ub_performance`.

## Day 32 — Undefined Behavior & Sanitizers
- Q: Why is a single instance of UB more dangerous than "just a wrong value," and how can it propagate "backwards in time"?
  A: UB licenses the optimizer to assume it never happens and optimize on that
     assumption. That can poison the whole translation: it may delete your bounds
     checks, reorder I/O, or "prove" a branch unreachable. Because the compiler
     reasons that the UB-triggering path can't be taken, effects appear even on
     code that executes BEFORE the UB point — the assumption propagates backwards.
     UB bites hardest at -O2/-O3 where these assumptions are exploited most.

- Q: Signed overflow vs unsigned overflow — which is UB, which is defined, and what's the portable idiom for a defined 2's-complement wrap?
  A: Signed integer overflow is UB (the optimizer may assume `x + 1 > x` always).
     Unsigned arithmetic wraps modulo 2^N by definition — defined, not "safe."
     Portable idiom: cast operands to unsigned, add, cast the result back:
     `static_cast<int>(static_cast<unsigned>(a) + static_cast<unsigned>(b))`.
     Detect signed overflow with `__builtin_add_overflow` before it happens.

- Q: Map each bug class to the sanitizer that catches it, and give rough overheads: OOB/use-after-free, language-level UB, data races, uninitialized reads.
  A: ASan (AddressSanitizer, ~2x) catches memory errors: out-of-bounds and
     use-after-free — it poisons freed memory and reports the read, the free, and
     the original allocation stacks. UBSan (UndefinedBehaviorSanitizer) catches
     language-level UB: signed overflow, shift >= width, div-by-zero, missing
     return, invalid enum. TSan (~5-15x) catches data races. MSan catches
     uninitialized reads. Sanitize/fuzz in CI; ship UB-free optimized binaries.

- Q: A one-past-the-end pointer — what may you legally do with it, and what is UB? Why does out-of-bounds or use-after-free often "work" in testing?
  A: A one-past-the-end pointer is legal to FORM and to COMPARE, but dereferencing
     it is UB. `v[v.size()]` is UB; operator[] doesn't bounds-check, .at() throws.
     OOB and use-after-free often "work" because the freed/adjacent bytes still
     hold the old value at -O0 — so it silently corrupts in production. ASan
     reports them instantly by poisoning freed and redzone memory.

## Day 33 — Strict Aliasing, Type Punning & std::bit_cast
- Q: State the strict aliasing rule and the optimization it enables. Why does `*(int*)&my_float` punning "work" at -O0 but miscompile at -O2?
  A: The rule: the compiler may assume two pointers of INCOMPATIBLE types never
     refer to the same object. That lets it keep a value in a register across a
     store through an unrelated-typed pointer — a big optimization. Reading a
     float's bits through an `int*` breaks that assumption → UB. At -O0 the naive
     load happens to read the right bytes; at -O2 the optimizer, assuming the
     int* and float* can't alias, may reorder or use a cached/stale value.

- Q: What are the exact preconditions of `std::bit_cast<To>(from)`, and when must you fall back to `std::memcpy`?
  A: bit_cast requires `sizeof(To) == sizeof(From)` and BOTH types trivially
     copyable; it is constexpr (usable at compile time). Fall back to memcpy when
     sizes differ, for partial/offset reads out of a byte buffer, or in non-
     constexpr contexts with arbitrary trivially-copyable bytes. Both compile to
     a single register move on any real compiler.

- Q: Why is `std::memcpy` "always legal" for type punning, and why isn't it a real copy in the optimized binary?
  A: The standard says char / unsigned char / std::byte may alias ANY object — so
     inspecting/copying an object's byte representation is well-defined. memcpy is
     defined as a byte copy, so it never violates strict aliasing. A small fixed-
     size memcpy is recognized by the optimizer and folded into a register move,
     so no bytes are actually shuffled — you pay nothing for the legality.

- Q: The "bytes may alias anything" rule is one-directional. What does that permit, and what does it NOT make legal?
  A: It permits reading ANY object through a char/unsigned char/std::byte pointer
     (the basis of memcpy, hashing, serialization). It does NOT make the reverse
     legal: an `int*` aliasing a `float` object is still UB. HFT practice: decode
     feeds and pack wire formats with memcpy/bit_cast per field — never a
     `struct*` reinterpret over a raw buffer (that's aliasing UB AND may fault on
     unaligned access).

## Day 34 — Inlining, ODR, ABI & Linkage
- Q: `inline` has a primary and a secondary meaning. What are they, and which one makes header-only code legal?
  A: PRIMARY meaning is a linkage relaxation: "this definition may appear in every
     TU that uses it; merge the identical copies, don't complain about the ODR."
     That's what makes header-only functions legal. SECONDARY meaning — "splice
     the body into the caller" — is only an advisory hint; the compiler decides by
     cost/visibility. Templates and constexpr functions get the same ODR
     exception.

- Q: State the ODR. Why are two DIFFERING inline definitions of the same function IFNDR, and why does that matter?
  A: ODR: every entity has exactly one definition across the whole program, with a
     carved exception for inline functions/templates that lets identical copies
     appear in many TUs. If two TUs give different inline bodies for the "same"
     function, it's IFNDR — ill-formed, no diagnostic required. The linker merges
     by symbol name and may pick either body arbitrarily, so you get silent UB
     with no error.

- Q: Internal vs external linkage — how do you get each, and why does internal linkage help the optimizer inline more aggressively?
  A: `static` at namespace scope or an anonymous namespace gives INTERNAL linkage:
     the symbol is private to that TU, not exported, can't clash with another TU's
     same-named helper. Because the optimizer sees EVERY caller within the TU, it
     can inline aggressively. Plain namespace-scope functions have EXTERNAL
     linkage: an exported, mangled symbol other TUs can call.

- Q: What does name mangling encode and why? What does `extern "C"` change, and what does it cost? Why do virtual calls resist inlining, and what recovers it?
  A: Mangling encodes name + namespace + parameter types into the symbol so
     overloads and namespaces survive to the linker. `extern "C"` suppresses
     mangling for a stable, unmangled C ABI symbol (dlsym/plugins) — cost: no
     overloading and no C++ type info at the boundary. Virtual calls dispatch
     through the vtable at runtime, so the target is unknown at compile time → not
     inlinable. Marking a class `final` (or LTO) lets the optimizer devirtualize,
     then inline. LTO restores cross-TU inlining across object files.

## Day 35 — Cache-Friendly Data Layout
- Q: Give the latency hierarchy (L1 / L3 / main memory) and explain why layout, not arithmetic, sets hot-path latency. What is the unit of transfer?
  A: An ALU add is well under 1 ns; L1 hit ~1 ns; L3 hit tens of ns; main-memory
     miss ~100 ns — about a hundred instructions of stall. Hardware moves data in
     fixed 64-byte cache lines, so how you lay out bytes determines how many
     misses you pay. At HFT latencies the memory system, not the ALU, is the
     bottleneck, so layout dominates.

- Q: What is false sharing, why does it cause a coherence ping-pong, and how do you fix it WITHOUT changing the algorithm?
  A: Two cores each write their OWN variable, but the variables sit in the same
     64-byte line. Every write invalidates the other core's cached copy of the
     line, so the line ping-pongs ownership between cores — huge coherence traffic
     (can be a ~10x throughput drop). Fix: pad each independently-written datum onto
     its own line with `alignas(std::hardware_destructive_interference_size)`
     (typically 64 on x86-64). Same math, radically lower latency.

- Q: AoS vs SoA — when does SoA win, and justify it in terms of bytes-touched-per-line and the prefetcher.
  A: Array-of-Structs interleaves fields, so a scan touching only `price` still
     drags `qty`+`flags` into cache — wasted line bytes and more misses. Struct-of-
     Arrays stores each field contiguously, so a single-field scan uses 100% of
     every fetched line and the hardware prefetcher streams lines ahead, turning
     misses into hits. Choose SoA when you scan one field over many records; match
     layout to the access pattern.

- Q: Why does struct field ordering change `sizeof`, and what's the rule? When is `__builtin_prefetch` worth using?
  A: The compiler inserts padding so each member meets its alignment. A char,
     double, char layout sandwiches padding around the double; ordering members
     large-to-small (double, char, char) lets the small members pack, cutting
     padding → smaller object → more objects per line. Software prefetch is a LAST
     resort: only for a data-dependent stride the hardware prefetcher can't
     predict, and only when there's enough independent work to hide the latency —
     always measure before trusting it.

## Day 36 — Branch Prediction, [[likely]] & Branchless Code
- Q: What does a branch mispredict cost and why? Why can identical code run several times slower purely from its data?
  A: A modern superscalar CPU runs a deep pipeline and speculates past each
     conditional. A correct prediction is nearly free; a MISPREDICT flushes the
     pipeline, costing ~15-20 cycles. Predictors excel on regular patterns (a loop
     true 999,999 times) and fail on data-dependent, near-random branches. So the
     SAME loop with identical instruction count runs several times slower when its
     branch is unpredictable — the cost is mispredictions, not the comparison.

- Q: What exactly do `[[likely]]`/`[[unlikely]]` do — and what do they NOT do?
  A: They tell the OPTIMIZER which path is hot so it biases block layout: likely
     code inline on the fall-through path, unlikely code hoisted out-of-line
     (ideal for error/slow paths). They do NOT program the hardware branch
     predictor — they only shape the emitted instruction stream / code motion.

- Q: How does going branchless remove the mispredict cost, and when is it actually SLOWER?
  A: Replace the data-dependent branch with arithmetic / a conditional move (cmov)
     / a bitmask — e.g. `count += (x >= threshold)` uses a 0/1 add, so there's no
     branch to mispredict and cost is independent of data order. But branchless
     ALWAYS evaluates both arms, so it's slower when the branch is predictable or
     the arms are expensive; it wins only on unpredictable branches with cheap
     bodies. std::clamp/min/max typically compile to cmov.

- Q: Explain the "sorted array" effect and the PGO build cycle.
  A: Sorting the DATA makes the branch predictable (a long run of false, then a
     long run of true), so the IDENTICAL branchy loop speeds up dramatically —
     proving the cost was mispredictions, not the comparison. PGO: (1) build with
     `-fprofile-generate` to instrument, (2) run on a representative workload to
     collect real branch frequencies, (3) rebuild with `-fprofile-use` — the
     compiler applies real branch weights, automating [[likely]] hints.

## Day 37 — Measuring Latency: TSC, Benchmark Pitfalls & Percentiles
- Q: When and why do you reach for the hardware cycle counter over `steady_clock`, and what's different about what it measures?
  A: `steady_clock`/`high_resolution_clock` are the correct portable default
     (monotonic, ns-scaled) but each call costs ~15-30 ns and may be a function
     call — so it can't directly time a few-ns op (clock overhead dominates). The
     hardware counter (`rdtscp` on x86, `cntvct_el0` on ARM) is a single
     instruction reading a monotonic TICK count, not nanoseconds — you divide
     ticks by the counter frequency to get seconds. For a sub-tick op, amortize
     over a batch and divide.

- Q: Is `rdtsc` a valid wall clock under CPU frequency scaling? What's the catch, and why `rdtscp`?
  A: Yes — modern chips have an INVARIANT TSC that ticks at a constant rate
     regardless of frequency scaling, so it's a valid time source. Catch: a bare
     `rdtsc` can be reordered by the out-of-order CPU. `rdtscp` (and/or an
     `lfence`) serializes the read so it isn't hoisted/sunk past the code you're
     timing; rdtscp also returns the core id. Pin the thread and beware cross-core
     TSC skew. On x86 there's no architectural user-space way to read the TSC rate,
     so you CALIBRATE against a known steady_clock interval.

- Q: Your microbenchmark reports ~0 ns/iter. What happened, and how do you fix it?
  A: Dead-code elimination: at -O2 the optimizer deletes any computation whose
     result you never observe, so a "loop a million times and time it" benchmark
     measures an empty loop. Fix: force the compiler to keep the work with an
     optimization barrier — `do_not_optimize(x)` (marks x as observed) and
     `clobber_memory()` (stores aren't elided across it). These are the portable
     gcc/clang asm idioms behind Google Benchmark's DoNotOptimize / ClobberMemory.
     Also warm up first, since early samples pay cold-cache/cold-predictor costs.

- Q: Why is the mean the wrong summary for latency, and which numbers do you report instead?
  A: Latency distributions are heavy-tailed: a handler averaging 500 ns but
     spiking to 50 us on the 1-in-10000 packet loses money on exactly the packets
     that matter — the mean hides that tail. Report PERCENTILES: p50 (typical),
     p99, p99.9, and max. p99.9 is the single most-used number in HFT. Note a
     0.01% spike rate sits past p99.9 (you'd need p99.99), and only `max` reveals
     the worst packet. Production tools: perf stat (IPC, cache/branch misses),
     perf c2c (pinpoints false sharing), Google Benchmark.

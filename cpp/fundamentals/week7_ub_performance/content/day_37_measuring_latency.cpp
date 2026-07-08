#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

/*
Day 37: Measuring Latency -- TSC, Benchmark Pitfalls, and Percentiles
=====================================================================

Every performance claim in an HFT interview is really a measurement claim, and
most naive measurements are wrong. "It's 3x faster" means nothing without: what
clock, what got optimized away, warm or cold, and -- above all -- which
percentile. This lesson is the measurement toolbox the earlier performance days
(cache layout, branch prediction) assume you already have.

FOUR TRAPS, and the fixes.

1) THE CLOCK. `std::chrono::steady_clock` / `high_resolution_clock` are the
   correct *portable* default: monotonic, nanosecond-scaled, but each call costs
   ~15-30 ns and may be a function call, not an instruction. To time something
   that itself takes a few nanoseconds, the clock overhead dominates. The
   hardware answer is the CPU cycle counter -- `rdtscp` on x86, the `cntvct_el0`
   virtual counter on ARM -- a single instruction reading a monotonically
   increasing tick count. It measures CYCLES/TICKS, not nanoseconds: you divide
   by the counter frequency to get time. Modern chips have an INVARIANT TSC that
   ticks at a constant rate regardless of CPU frequency scaling, so it is a valid
   wall-clock source -- but a bare `rdtsc` can be reordered by the CPU, which is
   why `rdtscp` (and/or an `lfence`) exists to serialize the read.

2) DEAD-CODE ELIMINATION. At -O2 the optimizer will delete any computation whose
   result you never observe -- so the classic "loop a million times, time it"
   benchmark measures an empty loop and reports ~0 ns. You must FORCE the compiler
   to keep the work with an optimization barrier (Google Benchmark spells these
   `DoNotOptimize` / `ClobberMemory`). Without the barrier your benchmark is a lie.

3) WARMUP. The first iterations pay cold-cache, cold-branch-predictor, and (in
   managed runtimes) JIT costs. Run untimed warmup iterations first, then measure.

4) THE MEAN LIES. Latency distributions are heavy-tailed: a feed handler that
   averages 500 ns but spikes to 50 us on the 1-in-10000 packet will lose money
   on exactly the packets that matter. Never report a mean. Report PERCENTILES --
   p50 (median/typical), p99, p99.9, and the max -- because HFT lives and dies in
   the tail. "p99.9 latency" is the single most-used number in the industry.

Topics Covered:
    1. steady_clock vs the hardware cycle counter (rdtscp / cntvct_el0)
    2. measuring clock-call overhead and resolution
    3. do_not_optimize / clobber_memory: defeating dead-code elimination
    4. warmup and why the first samples are outliers
    5. percentiles (p50/p99/p99.9/max) and why the mean is the wrong summary
    6. external tools: perf stat, perf c2c, Google Benchmark (what they add)

Expert checkpoints:
    - "How would you time an operation that takes 5 ns?" (cycle counter + barrier,
      amortize over a batch, subtract clock overhead).
    - "Your microbenchmark reports 0 ns. Why?" (DCE; add an optimization barrier).
    - "Report the latency of this path." (percentiles, not the mean; p99.9 + max).
    - "Is rdtsc a valid clock under frequency scaling?" (yes on invariant TSC;
      serialize with rdtscp/lfence; pin the thread; beware cross-core skew).
*/


namespace curriculum {

// --- Optimization barriers (the heart of an honest microbenchmark) ----------
// do_not_optimize(x): tell the compiler x's value is observed, so the code that
// produced it cannot be deleted. clobber_memory(): a barrier so stores are not
// elided across it. These are the portable gcc/clang idioms behind
// Google Benchmark's benchmark::DoNotOptimize / ClobberMemory.
template <class T>
inline void do_not_optimize(const T& value) {
    asm volatile("" : : "r,m"(value) : "memory");
}
inline void clobber_memory() {
    asm volatile("" : : : "memory");
}

// --- Hardware cycle/tick counter, portable across x86 and ARM ----------------
// Returns a monotonically increasing tick count and its frequency in Hz, so
// ticks / freq = seconds. One instruction on the hot path; no function-call or
// syscall overhead like a clock read.
struct TickCounter {
    static std::uint64_t now() {
#if defined(__x86_64__) || defined(_M_X64)
        std::uint32_t lo, hi, aux;
        // rdtscp serializes against earlier instructions and yields the core id
        // in aux; it is the "read the timestamp counter, in order" instruction.
        asm volatile("rdtscp" : "=a"(lo), "=d"(hi), "=c"(aux));
        return (static_cast<std::uint64_t>(hi) << 32) | lo;
#elif defined(__aarch64__)
        std::uint64_t v;
        asm volatile("mrs %0, cntvct_el0" : "=r"(v));  // ARM virtual count
        return v;
#else
        return static_cast<std::uint64_t>(
            std::chrono::steady_clock::now().time_since_epoch().count());
#endif
    }

    // Ticks per second, for converting a tick delta to nanoseconds.
    static double frequency_hz() {
#if defined(__aarch64__)
        std::uint64_t f;
        asm volatile("mrs %0, cntfrq_el0" : "=r"(f));  // ARM counter frequency
        return static_cast<double>(f);
#else
        // x86 has no architectural way to read the TSC rate from user space, so
        // we CALIBRATE: count ticks across a known steady_clock interval.
        using clock = std::chrono::steady_clock;
        const auto t0 = clock::now();
        const std::uint64_t c0 = now();
        while (clock::now() - t0 < std::chrono::milliseconds(50)) { }
        const std::uint64_t c1 = now();
        const auto t1 = clock::now();
        const double secs =
            std::chrono::duration<double>(t1 - t0).count();
        return static_cast<double>(c1 - c0) / secs;
#endif
    }
};

// --- Percentiles: the only honest summary of a latency distribution ----------
struct LatencyStats {
    double p50, p99, p999, max, mean;
};

// Takes a COPY on purpose: computing percentiles sorts the samples.
LatencyStats summarize(std::vector<double> samples) {
    LatencyStats s{};
    if (samples.empty()) return s;
    std::sort(samples.begin(), samples.end());
    auto pct = [&](double p) {
        // nearest-rank: the smallest sample >= p% of the data
        std::size_t idx = static_cast<std::size_t>(
            std::ceil(p / 100.0 * static_cast<double>(samples.size()))) - 1;
        if (idx >= samples.size()) idx = samples.size() - 1;
        return samples[idx];
    };
    double sum = 0.0;
    for (double v : samples) sum += v;
    s.mean = sum / static_cast<double>(samples.size());
    s.p50 = pct(50.0);
    s.p99 = pct(99.0);
    s.p999 = pct(99.9);
    s.max = samples.back();
    return s;
}


void demo_clock_overhead() {
    std::cout << "Demo 1: what does a clock read itself cost?\n";
    constexpr int kN = 200000;
    // Time the cost of calling steady_clock::now() back-to-back.
    using clock = std::chrono::steady_clock;
    const auto t0 = clock::now();
    for (int i = 0; i < kN; ++i) {
        auto t = clock::now();
        do_not_optimize(t);   // keep the reads from being elided
    }
    const auto t1 = clock::now();
    const double ns_per_call =
        std::chrono::duration<double, std::nano>(t1 - t0).count() / kN;
    std::cout << "  steady_clock::now() ~= " << ns_per_call
              << " ns/call -- too coarse to time a few-ns op directly.\n";
    std::cout << "  => amortize over a batch, or use the cycle counter below.\n";
}

// A trivial "work" function we will benchmark honestly vs dishonestly.
static std::uint64_t mix(std::uint64_t x) {
    x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33;
    return x;
}

void demo_cycle_counter() {
    std::cout << "Demo 2: the hardware cycle/tick counter\n";
    const double hz = TickCounter::frequency_hz();
    const double ns_per_tick = 1e9 / hz;
    std::cout << "  counter frequency ~= " << (hz / 1e6) << " MHz  (~"
              << ns_per_tick << " ns per tick)\n";

    // Resolution: spin until the counter actually advances, to see one tick.
    const std::uint64_t start = TickCounter::now();
    std::uint64_t next = start;
    while (next == start) next = TickCounter::now();
    std::cout << "  smallest observable step = " << (next - start)
              << " tick(s) (~" << (static_cast<double>(next - start) * ns_per_tick)
              << " ns). x86 invariant-TSC ticks near GHz (sub-ns); ARM's virtual\n"
                 "  counter is coarser, so on ARM you AMORTIZE over a batch:\n";

    // Use the counter to time a batch and divide -- the correct way to measure a
    // sub-tick operation on any counter.
    constexpr int kBatch = 1000000;
    std::uint64_t acc = 0;
    const std::uint64_t c0 = TickCounter::now();
    for (int i = 0; i < kBatch; ++i) {
        acc = mix(acc + static_cast<std::uint64_t>(i));
        do_not_optimize(acc);
    }
    const std::uint64_t c1 = TickCounter::now();
    const double ns_per_op =
        static_cast<double>(c1 - c0) * ns_per_tick / kBatch;
    std::cout << "  mix(): " << ns_per_op << " ns/op measured via the counter"
              << " over " << kBatch << " iters.\n";
}

void demo_dead_code_elimination() {
    std::cout << "Demo 3: the optimizer deletes unobserved work\n";
    constexpr int kN = 2000000;
    using clock = std::chrono::steady_clock;

    // WRONG: result never observed -> at -O2 the whole loop can vanish.
    volatile bool sink_used = false;
    auto t0 = clock::now();
    std::uint64_t acc = 0;
    for (int i = 0; i < kN; ++i) acc = mix(acc + static_cast<std::uint64_t>(i));
    auto t1 = clock::now();
    if (acc == 0xdeadbeef) sink_used = true;  // almost-never; still "unobserved"
    (void)sink_used;
    const double wrong_ns =
        std::chrono::duration<double, std::nano>(t1 - t0).count() / kN;

    // RIGHT: force every result to be observed with a barrier.
    auto t2 = clock::now();
    std::uint64_t acc2 = 0;
    for (int i = 0; i < kN; ++i) {
        acc2 = mix(acc2 + static_cast<std::uint64_t>(i));
        do_not_optimize(acc2);
    }
    auto t3 = clock::now();
    const double right_ns =
        std::chrono::duration<double, std::nano>(t3 - t2).count() / kN;

    std::cout << "  without barrier: " << wrong_ns << " ns/iter\n";
    std::cout << "  with    barrier: " << right_ns << " ns/iter\n";
    std::cout << "  the barriered number is the real one; a suspiciously tiny\n"
                 "  time usually means dead-code elimination, not fast code.\n";
}

void demo_percentiles() {
    std::cout << "Demo 4: report percentiles, never the mean\n";
    // Synthesize a heavy-tailed latency sample: mostly ~100 ns, rare 10-us spikes.
    // (Deterministic construction -- no RNG -- so the lesson reproduces exactly.)
    constexpr int kN = 100000;
    std::vector<double> lat;
    lat.reserve(kN);
    for (int i = 0; i < kN; ++i) {
        double base = 100.0 + static_cast<double>(i % 20);   // 100-119 ns typical
        if (i % 10000 == 0) base = 10000.0;                  // 1-in-10000 spike
        lat.push_back(base);
    }
    const LatencyStats s = summarize(lat);
    std::cout << "  mean  = " << s.mean  << " ns   <- hides the tail\n";
    std::cout << "  p50   = " << s.p50   << " ns\n";
    std::cout << "  p99   = " << s.p99   << " ns\n";
    std::cout << "  p99.9 = " << s.p999  << " ns   <- the number HFT reports\n";
    std::cout << "  max   = " << s.max   << " ns   <- the packet that hurt\n";
    std::cout << "  the mean looks fine; only max reveals the 10-us spikes "
                 "(10 in 100k = 0.01%, past p99.9 -- you'd need p99.99).\n";
}

void demo_external_tools() {
    std::cout << "Demo 5: what the real tools add (commentary)\n";
    std::cout <<
        "  perf stat ./app      -- cycles, instructions, IPC, cache-misses,\n"
        "                          branch-mispredicts for a whole run (hardware\n"
        "                          counters; near-zero overhead).\n"
        "  perf c2c ./app       -- pinpoints FALSE SHARING: which cache line is\n"
        "                          bouncing between cores and which lines/PCs.\n"
        "  perf record/report   -- sampling profiler -> flamegraph of where time\n"
        "                          goes, without instrumenting the code.\n"
        "  Google Benchmark     -- a microbenchmark harness: auto-picks iteration\n"
        "                          counts, warms up, and provides DoNotOptimize/\n"
        "                          ClobberMemory (the barriers reimplemented above).\n"
        "  These need real Linux hardware; the C++ here is the honest-measurement\n"
        "  discipline you bring TO them.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 37: Measuring Latency -- TSC, Benchmark Pitfalls, Percentiles\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_clock_overhead();
    std::cout << '\n';
    curriculum::demo_cycle_counter();
    std::cout << '\n';
    curriculum::demo_dead_code_elimination();
    std::cout << '\n';
    curriculum::demo_percentiles();
    std::cout << '\n';
    curriculum::demo_external_tools();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. steady_clock is the portable default but costs ~tens of ns/call;\n"
        "     use the CPU cycle counter (rdtscp / cntvct_el0) for few-ns ops and\n"
        "     divide ticks by the counter frequency to get time.\n"
        "  2. At -O2 the optimizer deletes unobserved work; wrap results in an\n"
        "     optimization barrier (do_not_optimize / clobber_memory) or your\n"
        "     microbenchmark measures nothing.\n"
        "  3. Warm up before you measure -- the first samples pay cold-cache and\n"
        "     cold-predictor costs.\n"
        "  4. Latency is heavy-tailed: report p50/p99/p99.9/max, NOT the mean.\n"
        "     p99.9 is the industry's default headline number.\n"
        "  5. perf stat / perf c2c / Google Benchmark are the production tools;\n"
        "     they still require you to measure honestly.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::chrono::steady_clock: the correct monotonic portable
//   default, and why its per-call overhead limits tiny measurements.
//   https://en.cppreference.com/w/cpp/chrono/steady_clock
// - Google Benchmark — Preventing Optimization: DoNotOptimize / ClobberMemory,
//   the barriers that stop the compiler deleting the work you time.
//   https://github.com/google/benchmark/blob/main/docs/user_guide.md#preventing-optimization
// - Chandler Carruth, CppCon 2015 — "Tuning C++: Benchmarks, and CPUs, and
//   Compilers! Oh My!": dead-code elimination, warmup, and honest measurement.
//   https://www.youtube.com/watch?v=nXaxk27zwlk
// =============================================================================

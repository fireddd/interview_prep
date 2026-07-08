#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

/*
Day 40: Parallel Map-Reduce
===========================

Map-reduce is the workhorse pattern for "aggregate a huge dataset." It has three
phases, and only two matter today:

  - Map: transform each input record independently. Independent means
    embarrassingly parallel -- split the records across threads, no coordination.
  - Reduce (a.k.a. fold/combine): collapse the mapped results into an aggregate
    (a sum, a max, a per-key total). This is where parallelism gets subtle.

The classic example is per-symbol VWAP-style aggregation over trade records: map
each trade to (symbol, notional), then reduce by summing notional per symbol. We
compute a simpler cousin -- sum of a value per symbol -- so the arithmetic is
exact and checkable.

The key to parallelizing the reduce is that the combine operation must be
*associative*: (a op b) op c == a op (b op c). If it is, you can reduce disjoint
chunks independently and merge the partial results in any grouping. Integer
addition is associative, so each worker builds a LOCAL partial aggregate (its own
unordered_map<symbol,total>) over its slice with zero synchronization, and a
final single-threaded step merges the partials. No shared map, no locks on the
hot path -- the same "local partial, merge once" idea from Day 38, now over a map
instead of a scalar.

Two honest caveats an interviewer will push on:

  1. Associativity is required, and it is easy to get wrong. Floating-point
     addition is NOT associative: rounding makes (a+b)+c differ from a+(b+c) in
     the last bits, so a parallel float reduction can give a slightly different
     sum on each run depending on how chunks split. Fixes: reduce in a fixed
     order, use a wider accumulator / Kahan summation, or aggregate in integer
     "cents" (what real exchanges do). We use integers here to stay exact.

  2. std::execution parallel algorithms. C++17 added
     std::reduce(std::execution::par, ...) and friends, which would parallelize
     this for you -- but libc++ (the toolchain here) ships them as SEQUENTIAL or
     not at all, so relying on `par` may silently give you no parallelism. We
     therefore implement the parallel reduce by hand and just note the standard
     facility exists.

What you will be able to do after this lesson:
    - Structure a computation as map (parallel) + reduce (merge partials).
    - Explain why the reduce operation must be associative, with a concrete
      counterexample (floating-point addition).
    - Build per-worker partial aggregates and merge them, and say why that beats
      a shared locked map.
    - State why std::execution::par is not a safe default on this toolchain.

Interview checkpoints:
    - "Design a map-reduce for per-symbol VWAP over billions of trades. Where do
      you parallelize map, shuffle, and reduce?"
    - "Your parallel reduction differs each run. Why does FP associativity break
      determinism, and how do you get reproducible results without losing speed?"
    - "Prove a reduction must be associative to parallelize; give a trap."
*/

namespace curriculum {

using Clock = std::chrono::steady_clock;
static double ms_since(Clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

struct Trade { int symbol; long value; };   // value in integer "cents"
using Aggregate = std::unordered_map<int, long>;   // symbol -> summed value

// Build a deterministic dataset so results are reproducible across runs.
std::vector<Trade> make_dataset(std::size_t n, int num_symbols) {
    std::vector<Trade> data;
    data.reserve(n);
    std::uint64_t x = 88172645463325252ull;   // xorshift, seeded constant
    for (std::size_t i = 0; i < n; ++i) {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;   // deterministic PRNG
        int sym = static_cast<int>(x % static_cast<std::uint64_t>(num_symbols));
        long val = static_cast<long>(x % 1000);
        data.push_back({sym, val});
    }
    return data;
}

// Reduce one slice [lo, hi) into a local aggregate. This is map (pick the key)
// + partial reduce (sum per key), with NO shared state.
Aggregate reduce_slice(const std::vector<Trade>& data, std::size_t lo, std::size_t hi) {
    Aggregate local;
    for (std::size_t i = lo; i < hi; ++i)
        local[data[i].symbol] += data[i].value;
    return local;
}

// Sequential baseline: one aggregate, one pass.
Aggregate sequential_mapreduce(const std::vector<Trade>& data) {
    return reduce_slice(data, 0, data.size());
}

// Parallel: each worker reduces its slice into a private aggregate; the main
// thread merges the partials. Merge is associative, so any split gives the same
// totals.
Aggregate parallel_mapreduce(const std::vector<Trade>& data, unsigned workers) {
    const std::size_t n = data.size();
    std::vector<Aggregate> partials(workers);
    std::vector<std::thread> threads;
    const std::size_t span = (n + workers - 1) / workers;   // ceil
    for (unsigned t = 0; t < workers; ++t) {
        std::size_t lo = std::min<std::size_t>(t * span, n);
        std::size_t hi = std::min<std::size_t>(lo + span, n);
        threads.emplace_back([&data, &partials, t, lo, hi] {
            partials[t] = reduce_slice(data, lo, hi);   // private map, no locks
        });
    }
    for (auto& th : threads) th.join();

    // Merge phase: fold all partials into one. Addition is associative, so the
    // order of merging does not change the result.
    Aggregate merged;
    for (const auto& part : partials)
        for (const auto& [sym, val] : part)
            merged[sym] += val;
    return merged;
}

static bool same_aggregate(const Aggregate& a, const Aggregate& b) {
    if (a.size() != b.size()) return false;
    for (const auto& [k, v] : a) {
        auto it = b.find(k);
        if (it == b.end() || it->second != v) return false;
    }
    return true;
}

void demo_mapreduce() {
    const unsigned hw = std::max(2u, std::thread::hardware_concurrency());
    constexpr std::size_t kN = 8'000'000;
    constexpr int kSymbols = 500;
    std::cout << "Demo: per-symbol sum over " << kN << " trades, " << kSymbols
              << " symbols, on " << hw << " threads\n";

    std::vector<Trade> data = make_dataset(kN, kSymbols);

    auto t0 = Clock::now();
    Aggregate seq = sequential_mapreduce(data);
    double t_seq = ms_since(t0);

    t0 = Clock::now();
    Aggregate par = parallel_mapreduce(data, hw);
    double t_par = ms_since(t0);

    long grand = 0;
    for (const auto& [sym, val] : seq) grand += val;

    std::cout << "  symbols aggregated: " << seq.size()
              << "  grand total: " << grand << '\n';
    std::cout << "  results match: "
              << (same_aggregate(seq, par) ? "YES (identical totals)\n"
                                           : "NO -- BUG\n");
    std::printf("  sequential : %8.1f ms\n", t_seq);
    std::printf("  parallel   : %8.1f ms  -> %.2fx speedup\n", t_par, t_seq / t_par);
}

// Concrete proof that the reduce op must be associative: floating-point + is not.
void demo_fp_nonassociative() {
    std::cout << "Demo: why the reduce op must be associative (FP + is not)\n";
    // Three values where rounding makes grouping matter.
    double a = 1e16, b = -1e16, c = 1.0;
    double left  = (a + b) + c;   // (1e16 + -1e16) + 1 = 0 + 1 = 1
    double right = a + (b + c);   // 1e16 + (-1e16 + 1) = 1e16 + -1e16 = 0
    std::printf("  (a+b)+c = %.1f   a+(b+c) = %.1f\n", left, right);
    std::cout << "  Same numbers, different grouping, different answer. A parallel\n"
              << "  FP reduction splits data differently each run, so totals can\n"
              << "  wobble. Fixes: fixed reduction order, Kahan summation, a wider\n"
              << "  accumulator, or aggregate in integer cents (what we do above).\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 40: Parallel Map-Reduce\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_mapreduce();
    std::cout << '\n';
    curriculum::demo_fp_nonassociative();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Map-reduce = map (transform each record, embarrassingly parallel)\n"
        "     + reduce (combine into an aggregate). Parallelize by slicing.\n"
        "  2. The reduce operation MUST be associative so disjoint chunks can be\n"
        "     reduced independently and merged in any order.\n"
        "  3. Each worker builds a LOCAL partial aggregate (its own map) with no\n"
        "     synchronization; a single merge folds the partials -- beats a\n"
        "     shared locked map on the hot path.\n"
        "  4. Floating-point addition is NOT associative; a parallel FP sum can\n"
        "     differ per run. Use fixed order, Kahan, or integer cents.\n"
        "  5. std::reduce(std::execution::par, ...) exists but libc++ may run it\n"
        "     sequentially -- don't rely on it; hand-roll the parallel reduce.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference std::reduce — the parallel, order-independent fold; why the
//   combiner must be associative and commutative —
//   https://en.cppreference.com/w/cpp/algorithm/reduce
// - cppreference std::transform_reduce — fused map-then-reduce in one pass,
//   the direct STL expression of map-reduce —
//   https://en.cppreference.com/w/cpp/algorithm/transform_reduce
// - cppreference execution_policy_tag_t — the seq/par/par_unseq tags that opt
//   an algorithm into parallel or vectorized execution —
//   https://en.cppreference.com/w/cpp/algorithm/execution_policy_tag_t
// =============================================================================

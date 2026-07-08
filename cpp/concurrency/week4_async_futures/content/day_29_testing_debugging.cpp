#include <atomic>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>

/*
Day 29: Testing and Debugging Concurrent Code
=============================================

A sequential function is easy to test: same input, same output, every time. A
concurrent program is not, because its behavior also depends on the INTERLEAVING
-- the exact order in which the operating-system scheduler runs the threads'
individual steps. That order changes run to run, so a bug can hide for a thousand
runs and then corrupt data on the thousand-and-first. Testing concurrent code is
the discipline of flushing those bugs out on purpose.

Start with the enemy: a DATA RACE. The C++ definition is precise -- two accesses
to the same memory location, from different threads, that are not ordered by any
synchronization, where at least one is a write. A data race is undefined behavior:
the standard promises nothing, and in practice you get lost updates, torn values,
or a compiler optimization that assumed no other thread was looking. You cannot
test a data race away by inspection because the failing interleaving may be rare.

Why not just enumerate every interleaving? Because there are astronomically many.
If n threads each perform k atomic steps, the number of distinct interleavings is
the multinomial (n*k)! / (k!)^n. For a trivial n=4, k=5 that is already ~1e10;
real programs are far beyond any machine's reach. So we do NOT enumerate. We use
three tools instead:

  1. A SANITIZER. ThreadSanitizer (TSan) is a runtime tool (compile with
     -fsanitize=thread) that instruments every memory access and builds the
     happens-before graph as the program runs. When it sees two conflicting
     accesses with no happens-before edge between them and at least one a write,
     it prints the race -- both stacks and the memory location -- even if that
     interleaving did not actually corrupt anything this run. It turns "rare,
     silent, nondeterministic" into "reported, loud, on this run".

  2. STRESS LOOPS. Run the concurrent scenario thousands of times in a tight
     loop. Each iteration draws a fresh, different interleaving from the
     scheduler, so rare orderings that a single run misses tend to show up.

  3. FIXED RNG SEEDS. When a test uses randomness (random work sizes, random
     keys), seed the generator with a constant (std::mt19937 rng(12345)). Now the
     *workload* is identical every run, so a failure is reproducible and the
     expected result is a known constant you can assert against. You are removing
     one source of nondeterminism (the data) so the only variable left is the
     interleaving (what you are actually testing).

The HFT/systems angle: these are not academic. Shipping a lock-free structure to
production without a TSan run in CI, plus a multi-thousand-iteration stress test
with a pinned seed, is how a "works on my machine" matching engine loses an order
under load at 3am. TSan-in-CI and seeded stress harnesses are table stakes.

One honesty note baked into this file: it deliberately contains ONE racy demo so
you can see lost updates with your own eyes (expected=40000 actual=<smaller>).
That demo is a real data race. The file is meant to be compiled NORMALLY (no
sanitizer) and run as the artifact; the racy int does not crash, it just loses
updates -- that is the lesson. You must NOT ship the racy program compiled under
TSan as a "passing" build. The thing that must run race-free under TSan is the
SYNCHRONIZED code (the atomic counter and the stress harness), which it does.

What you will be able to do after this lesson:
    - State the exact C++ definition of a data race and why it is undefined.
    - Explain what TSan measures (happens-before edges) and what it reports.
    - Write a stress loop with a pinned RNG seed that asserts an invariant.
    - Show lost updates on an unsynchronized counter and fix them with an atomic.

Interview checkpoints:
    - "What is a data race, precisely?" (two unsynchronized accesses, one a write)
    - "How does ThreadSanitizer find races it did not actually trigger?"
    - "Why can't you just test every interleaving?" (multinomial blow-up)
    - "Why pin the RNG seed in a concurrency test?" (reproducibility of workload)
*/

namespace curriculum {

// Mutex-guarded printing so threads' output does not interleave into garbage.
std::mutex g_cout_mu;
void say(const std::string& line) {
    std::lock_guard<std::mutex> lk(g_cout_mu);
    std::cout << line;
}

// --- Demo 1: the interleaving explosion ---------------------------------------
// Compute (n*k)! / (k!)^n using log-gamma so the huge numbers do not overflow,
// and print an order-of-magnitude. The point: enumeration is hopeless.
void demo_interleaving_explosion() {
    say("Demo 1: why you cannot enumerate interleavings\n");
    auto log10_interleavings = [](int n, int k) {
        // log10( (n*k)! ) - n*log10( k! ), via lgamma (natural log of factorial).
        long double ln = std::lgammal(static_cast<long double>(n) * k + 1.0L) -
                         n * std::lgammal(static_cast<long double>(k) + 1.0L);
        return ln / std::log(10.0L);
    };
    for (auto [n, k] : {std::pair{2, 3}, std::pair{3, 3}, std::pair{4, 5},
                        std::pair{8, 10}}) {
        long double e = log10_interleavings(n, k);
        say("  n=" + std::to_string(n) + " threads x k=" + std::to_string(k) +
            " steps  ->  ~1e" + std::to_string(static_cast<long long>(e)) +
            " interleavings\n");
    }
    say("  Conclusion: you cannot list them. You stress-test and you sanitize.\n");
}

// --- Demo 2: the centerpiece -- lost updates, then the fix ---------------------
//
// RACY version: a plain int shared by threads with NO synchronization. Each
// increment is read-modify-write; we place a std::this_thread::yield() between
// the read and the write. The yield is an opaque call the optimizer cannot see
// through, so it forces a real store-then-reload (no coalescing into one add)
// and widens the window in which another thread can clobber the update. The
// result: updates are lost and the final value is reliably LESS than expected.
// This is a genuine data race (undefined behavior); it does not crash for a
// plain int, and observing the lost updates is precisely the teaching point.
long long racy_counter_final(int threads, int per_thread) {
    int counter = 0;                       // plain int, deliberately unprotected
    std::vector<std::thread> ts;
    for (int t = 0; t < threads; ++t) {
        ts.emplace_back([&] {
            for (int i = 0; i < per_thread; ++i) {
                int local = counter;       // READ  (unsynchronized)
                std::this_thread::yield();  // widen window; block coalescing
                counter = local + 1;       // WRITE (clobbers concurrent updates)
            }
        });
    }
    for (auto& t : ts) t.join();
    return counter;
}

// FIXED version: the same workload, but the counter is std::atomic<int> and each
// increment is a single atomic read-modify-write (fetch_add). Now every update
// is indivisible; none are lost. (A std::mutex around counter++ would be equally
// correct, just heavier for a single integer.) fetch_add defaults to seq_cst;
// for a pure counter memory_order_relaxed would also give the correct total
// because we only need atomicity of the increment, not ordering against other
// data -- we keep the default here for clarity.
long long fixed_counter_final(int threads, int per_thread) {
    std::atomic<int> counter{0};
    std::vector<std::thread> ts;
    for (int t = 0; t < threads; ++t) {
        ts.emplace_back([&] {
            for (int i = 0; i < per_thread; ++i) counter.fetch_add(1);
        });
    }
    for (auto& t : ts) t.join();
    return counter.load();
}

void demo_race_then_fix() {
    say("Demo 2: lost updates on a plain int, then the atomic fix\n");
    constexpr int kThreads = 4;
    constexpr int kPer = 10000;
    const long long expected = static_cast<long long>(kThreads) * kPer;  // 40000

    long long racy = racy_counter_final(kThreads, kPer);
    say("  RACY  : expected=" + std::to_string(expected) + " actual=" +
        std::to_string(racy) +
        (racy < expected ? "  <- updates were lost to the data race\n"
                         : "  (no loss observed this run; still UB -- rerun)\n"));

    long long fixed = fixed_counter_final(kThreads, kPer);
    say("  FIXED : expected=" + std::to_string(expected) + " actual=" +
        std::to_string(fixed) +
        (fixed == expected ? "  <- atomic RMW loses nothing\n" : "  MISMATCH\n"));
}

// --- Demo 3: a stress loop with a fixed RNG seed ------------------------------
//
// We stress a CORRECT structure (an atomic accumulator) thousands of times. A
// std::mt19937 seeded with a constant produces the SAME per-thread workload on
// every run, so the expected total is a known constant and any failure is
// reproducible. Each iteration is a fresh scheduling of the threads, so we sample
// many interleavings while asserting the invariant every single time.
void demo_stress_with_fixed_seed() {
    say("Demo 3: stress loop (fixed seed) asserting an invariant many times\n");
    constexpr int kIterations = 3000;
    constexpr int kThreads = 4;
    constexpr uint32_t kSeed = 123456789u;  // pinned for reproducibility

    // Build the per-thread workloads once from the fixed seed: reproducible data.
    std::mt19937 rng(kSeed);
    std::uniform_int_distribution<int> dist(1, 20);
    std::vector<std::vector<int>> work(kThreads, std::vector<int>(50));
    long long expected_total = 0;
    for (auto& row : work)
        for (int& v : row) { v = dist(rng); expected_total += v; }

    int failures = 0;
    for (int iter = 0; iter < kIterations; ++iter) {
        std::atomic<long long> total{0};
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t) {
            ts.emplace_back([&, t] {
                long long local = 0;
                for (int v : work[t]) local += v;   // sum this thread's chunk
                total.fetch_add(local);             // atomic merge -- no race
            });
        }
        for (auto& th : ts) th.join();
        if (total.load() != expected_total) ++failures;  // invariant check
    }

    say("  ran " + std::to_string(kIterations) + " iterations x " +
        std::to_string(kThreads) + " threads; invariant failures=" +
        std::to_string(failures) + " -> " +
        (failures == 0 ? "OK, structure held under stress\n" : "BUG FOUND\n"));
}

/*
What ThreadSanitizer WOULD report on Demo 2's racy version
----------------------------------------------------------
Compile this file with -fsanitize=thread and run it, and TSan prints something
like:

    WARNING: ThreadSanitizer: data race (pid=...)
      Write of size 4 at 0x... by thread T2:
        #0 racy_counter_final(...)::$_0::operator()() ... counter = local + 1;
      Previous read of size 4 at 0x... by thread T1:
        #0 racy_counter_final(...)::$_0::operator()() ... int local = counter;
      Location is stack of ... 'counter'

That is the two conflicting unsynchronized accesses (a read and a write of the
same int with no happens-before edge). The FIXED atomic version and the stress
harness produce NO such report, because fetch_add establishes the ordering.

IMPORTANT: do not ship the racy build as a "passing" artifact. This file is meant
to be compiled normally and run to *show* the lost updates. Under TSan the racy
demo is expected to warn; the synchronized code is what must be race-free.
*/

}  // namespace curriculum

int main() {
    std::cout << "Day 29: Testing and Debugging Concurrent Code\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_interleaving_explosion();
    std::cout << '\n';
    curriculum::demo_race_then_fix();
    std::cout << '\n';
    curriculum::demo_stress_with_fixed_seed();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Data race = two unsynchronized accesses to one location, at least\n"
        "     one a write. It is undefined behavior; you saw it lose updates.\n"
        "  2. You cannot enumerate interleavings (multinomial blow-up). Instead\n"
        "     you SANITIZE and you STRESS.\n"
        "  3. ThreadSanitizer builds the happens-before graph at runtime and\n"
        "     reports conflicting accesses even on interleavings that did not\n"
        "     corrupt anything this run.\n"
        "  4. Stress loops sample thousands of interleavings; a fixed RNG seed\n"
        "     makes the workload reproducible so failures are debuggable.\n"
        "  5. The fix for the lost-update race is an atomic RMW (fetch_add) or a\n"
        "     mutex; both make the increment indivisible.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Clang/LLVM: ThreadSanitizer -- the dynamic data-race detector (-fsanitize=
//   thread); build with it and let the interleaving bugs report themselves
//   https://clang.llvm.org/docs/ThreadSanitizer.html
// - Valgrind: Helgrind -- detects data races and lock-ordering (potential
//   deadlock) errors without recompiling, complementary to TSan
//   https://valgrind.org/docs/manual/hg-manual.html
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.10 -- testing
//   and debugging multithreaded applications; structuring code to be testable.
// =============================================================================

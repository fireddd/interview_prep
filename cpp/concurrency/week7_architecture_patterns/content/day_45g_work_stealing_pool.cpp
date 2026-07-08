#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <memory>
#include <string>
#include <thread>
#include <vector>

/*
Day 45g: Work Stealing -- the Chase-Lev Deque and a Minimal Pool
================================================================

A thread pool with ONE shared queue has a built-in bottleneck: every worker
fights over the same head, so for many short tasks the pool spends its time on
queue contention, not work. WORK STEALING inverts the design: every worker owns
a private DEQUE (double-ended queue). The owner pushes and pops at the BOTTOM
-- LIFO, so the task it just spawned (whose data is still hot in its L1) runs
next, and in the common case it touches memory no other thread is looking at.
Only when a worker's own deque runs dry does it become a THIEF and steal from
the TOP of a random victim's deque -- FIFO, taking the OLDEST task, which for
divide-and-conquer workloads is the LARGEST remaining subtree (one steal buys a
lot of work) and the coldest in the victim's cache (cheapest to give away).
Contention exists only at the moment of theft, and theft only happens when the
load is already imbalanced. This is the scheduler inside TBB, Go's runtime,
Java ForkJoinPool, and Tokio.

The classic lock-free implementation is the CHASE-LEV deque. Two indices:
`bottom` (touched only by the owner) and `top` (shared with thieves). Owner
push: write the slot, then publish by bumping bottom. Thief steal: read top,
read the slot, then CAS top -> top+1; losing the CAS means another thief (or
the owner) got that task, so retry. The one genuinely hard moment is when ONE
task remains: the owner's pop and a thief's steal are racing for the same
slot. Chase-Lev resolves it by making the owner, too, CAS on top in exactly
that case -- whoever wins the CAS owns the task, the loser walks away
empty-handed, and no task is ever executed twice or dropped. The memory
ordering below follows the C11 formalization (Le, Pop, Cohen, Zappa Nardelli,
PPoPP'13): the seq_cst fences in pop/steal are load-buffering protection --
with plain acquire/release, the owner's `bottom` decrement could reorder after
its read of `top`, letting owner AND thief both take the last task.

The demos build a 4-worker pool over Chase-Lev deques running a
divide-and-conquer range-sum: tasks split until small, then compute leaves.
Correctness is asserted the strong way -- every element contributes exactly
once (an atomic per-element claim would be too slow, so we assert the exact
closed-form sum AND the exact processed-element count). Demo 2 seeds ALL work
into one worker's deque and shows the thieves redistributing it.

What you will be able to do after this lesson:
    - Implement a bounded Chase-Lev deque with correct memory ordering, and
      say what each fence prevents.
    - Explain LIFO-local/FIFO-steal: cache locality for the owner, big+cold
      grabs for thieves.
    - Walk through the one-task-left race and how the CAS on `top` arbitrates.
    - Say when work stealing beats a shared queue (many short/uneven tasks)
      and what grain size keeps steal overhead negligible.

Interview checkpoints:
    - "Why does the owner take LIFO but thieves take FIFO?" (owner: just-
      spawned task's data is L1-hot; thief: oldest = biggest subtree and
      coldest lines -- steal a lot, hurt the victim least)
    - "In Chase-Lev, owner pop and a thief race for the last task. Who
      wins?" (both CAS top; exactly one succeeds; the owner otherwise never
      CASes at all)
    - "Why is there a seq_cst fence in pop?" (bottom's decrement must be
      globally visible BEFORE reading top, or both sides can take the same
      last task)
    - "Static chunking leaves cores idle on skewed work -- what do you do?"
      (steal-based rebalancing; pick grain so per-task overhead << task cost)
*/


namespace curriculum {

// ---------------------------------------------------------------------------
// A bounded Chase-Lev work-stealing deque.
//   - push/pop: called ONLY by the owner thread, at bottom (LIFO).
//   - steal:    called by any other thread, at top (FIFO).
// The SLOTS are atomic<Task> with relaxed access -- not for ordering (the
// fences and index atomics do that) but because a thief SPECULATIVELY reads
// a slot before its CAS and discards the value if the CAS fails; that read
// can race with the owner recycling the same slot for a new push. With plain
// slots that is formal UB; relaxed atomic slots make the discarded racy read
// defined. This is exactly how the C11 formalization (Le et al.) writes it,
// and it is why Task must be a small trivially-copyable value (we pack tasks
// into a uint64 below).
// ---------------------------------------------------------------------------
template <class Task, std::size_t N>
class ChaseLevDeque {
    static_assert(std::is_trivially_copyable_v<Task>);
    static_assert((N & (N - 1)) == 0, "N must be a power of two");

public:
    // Owner only. Returns false if full (bounded variant; the paper grows).
    bool push(Task t) {
        const std::int64_t b = bottom_.load(std::memory_order_relaxed);
        const std::int64_t top = top_.load(std::memory_order_acquire);
        if (b - top >= static_cast<std::int64_t>(N)) return false;   // full
        buf_[static_cast<std::size_t>(b) & (N - 1)].store(
            t, std::memory_order_relaxed);
        // Fence + relaxed store = release: the slot write above must be
        // visible before the new bottom that makes it stealable.
        std::atomic_thread_fence(std::memory_order_release);
        bottom_.store(b + 1, std::memory_order_relaxed);
        return true;
    }

    // Owner only. LIFO end.
    bool pop(Task& out) {
        const std::int64_t b = bottom_.load(std::memory_order_relaxed) - 1;
        bottom_.store(b, std::memory_order_relaxed);   // tentatively claim slot b
        // seq_cst fence: the bottom_ store above must be globally visible
        // BEFORE we read top_. Without it (plain acquire/release), this load
        // could effectively hoist above the store, we'd see a stale small
        // top, conclude "more than one task left, slot b is safely mine" --
        // while a thief concurrently steals that same slot. Classic
        // load-buffering; both sides run the last task.
        std::atomic_thread_fence(std::memory_order_seq_cst);
        std::int64_t t = top_.load(std::memory_order_relaxed);

        if (t < b) {                       // >1 task: bottom end is only ours
            out = buf_[static_cast<std::size_t>(b) & (N - 1)].load(
                std::memory_order_relaxed);
            return true;
        }
        if (t == b) {                      // exactly one task: race the thieves
            bool won = top_.compare_exchange_strong(
                t, t + 1, std::memory_order_seq_cst,
                std::memory_order_relaxed);
            if (won)
                out = buf_[static_cast<std::size_t>(b) & (N - 1)].load(
                    std::memory_order_relaxed);
            // Win or lose, the deque is now empty: restore bottom.
            bottom_.store(b + 1, std::memory_order_relaxed);
            return won;
        }
        bottom_.store(b + 1, std::memory_order_relaxed);   // was already empty
        return false;
    }

    // Any thief thread. FIFO end.
    bool steal(Task& out) {
        std::int64_t t = top_.load(std::memory_order_acquire);
        // seq_cst fence: our read of top_ must be ordered before our read of
        // bottom_ across ALL threads' fences (pairs with the fence in pop);
        // otherwise we can see a stale bottom and steal a slot the owner has
        // already popped.
        std::atomic_thread_fence(std::memory_order_seq_cst);
        const std::int64_t b = bottom_.load(std::memory_order_acquire);
        if (t >= b) return false;          // observed empty
        // SPECULATIVE read BEFORE the CAS: after a successful CAS the owner
        // may instantly reuse the slot; after a failed CAS we discard this
        // value. The relaxed atomic load is what keeps the discardable racy
        // read well-defined (see the class comment).
        Task task = buf_[static_cast<std::size_t>(t) & (N - 1)].load(
            std::memory_order_relaxed);
        if (!top_.compare_exchange_strong(t, t + 1,
                                          std::memory_order_seq_cst,
                                          std::memory_order_relaxed))
            return false;                  // lost to another thief / the owner
        out = task;
        return true;
    }

private:
    std::array<std::atomic<Task>, N> buf_{};
    // Owner-written index and thief-CASed index on separate cache lines.
    alignas(64) std::atomic<std::int64_t> bottom_{0};
    alignas(64) std::atomic<std::int64_t> top_{0};
};

// ---------------------------------------------------------------------------
// The pool: K workers, each with a private deque; empty workers steal from a
// pseudo-random victim. Tasks are [lo, hi) ranges of a divide-and-conquer
// sum over i in [0, total): split while big, compute when <= grain. A range
// packs into one uint64 (32 bits per bound) so the deque slots are plain
// lock-free atomics.
// ---------------------------------------------------------------------------
struct RangeTask {
    std::uint64_t lo, hi;                  // [lo, hi)
};

using PackedTask = std::uint64_t;
PackedTask pack(const RangeTask& t) {
    return (t.lo << 32) | t.hi;            // bounds < 2^32 by construction
}
RangeTask unpack(PackedTask p) {
    return RangeTask{p >> 32, p & 0xFFFFFFFFull};
}

struct PoolResult {
    std::uint64_t sum = 0;
    std::uint64_t elements = 0;
    std::vector<std::uint64_t> steals;     // per-worker steal count
    std::vector<std::uint64_t> executed;   // per-worker leaf count
};

PoolResult run_stealing_pool(std::uint64_t total, std::uint64_t grain,
                             unsigned workers, bool seed_all_into_one) {
    constexpr std::size_t kCap = 8192;
    std::vector<std::unique_ptr<ChaseLevDeque<PackedTask, kCap>>> deques;
    for (unsigned w = 0; w < workers; ++w)
        deques.push_back(std::make_unique<ChaseLevDeque<PackedTask, kCap>>());

    // Seed BEFORE workers start: thread creation gives the happens-before
    // edge, so pre-seeding "as the owner" is legal even from this thread.
    if (seed_all_into_one) {
        bool ok = deques[0]->push(pack(RangeTask{0, total}));
        assert(ok);
    } else {
        const std::uint64_t chunk = total / workers;
        for (unsigned w = 0; w < workers; ++w) {
            const std::uint64_t lo = w * chunk;
            const std::uint64_t hi = (w + 1 == workers) ? total : lo + chunk;
            bool ok = deques[w]->push(pack(RangeTask{lo, hi}));
            assert(ok);
        }
    }

    // Termination: count of elements not yet computed. Tasks are ranges, so
    // a leaf of width W decrements by W; done when it hits zero. (A "tasks
    // outstanding" counter would race with splitting; elements are conserved.)
    std::atomic<std::uint64_t> remaining{total};
    std::atomic<std::uint64_t> total_sum{0};

    PoolResult res;
    res.steals.assign(workers, 0);
    res.executed.assign(workers, 0);

    std::vector<std::thread> ts;
    for (unsigned w = 0; w < workers; ++w) {
        ts.emplace_back([&, w] {
            auto& mine = *deques[w];
            std::uint64_t local_sum = 0, rng = 88172645463325252ull + w;
            PackedTask packed;
            while (remaining.load(std::memory_order_acquire) != 0) {
                bool have = mine.pop(packed);
                if (!have) {                       // own deque dry -> thieve
                    rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
                    const unsigned victim = rng % workers;
                    if (victim != w && deques[victim]->steal(packed)) {
                        have = true;
                        ++res.steals[w];
                    }
                }
                if (!have) continue;               // spin: check termination
                RangeTask task = unpack(packed);

                // Divide: publish right halves for thieves, keep descending
                // into the left half ourselves -- owner-LIFO in action, the
                // range we just touched stays in our cache. If our deque is
                // ever full (it can't be here: depth is O(log n)), we simply
                // stop splitting and compute a bigger leaf -- still correct.
                while (task.hi - task.lo > grain) {
                    const std::uint64_t mid = task.lo + (task.hi - task.lo) / 2;
                    if (!mine.push(pack(RangeTask{mid, task.hi}))) break;
                    task.hi = mid;
                }
                for (std::uint64_t i = task.lo; i < task.hi; ++i)
                    local_sum += i;                // compute the leaf
                remaining.fetch_sub(task.hi - task.lo,
                                    std::memory_order_acq_rel);
                ++res.executed[w];
            }
            total_sum.fetch_add(local_sum, std::memory_order_relaxed);
        });
    }
    for (auto& t : ts) t.join();

    res.sum = total_sum.load();
    res.elements = total - remaining.load();
    return res;
}

// ---------------------------------------------------------------------------
// Demo 1: balanced seed, correctness under load. The sum of [0, n) has a
// closed form; any lost, duplicated, or double-executed task breaks it.
// ---------------------------------------------------------------------------
void demo_correctness_under_load() {
    std::cout << "Demo 1: 4 workers, divide-and-conquer sum, exact result\n";
    constexpr std::uint64_t kTotal = 1u << 24;         // 16.7M elements
    constexpr std::uint64_t kGrain = 2048;

    const auto t0 = std::chrono::steady_clock::now();
    PoolResult r = run_stealing_pool(kTotal, kGrain, 4, false);
    const auto t1 = std::chrono::steady_clock::now();

    const std::uint64_t expect = kTotal * (kTotal - 1) / 2;
    assert(r.sum == expect);           // exactly-once execution, or this breaks
    assert(r.elements == kTotal);      // every element accounted for

    std::uint64_t leaves = 0, steals = 0;
    for (auto e : r.executed) leaves += e;
    for (auto s : r.steals) steals += s;
    std::cout << "  sum(" << kTotal << ") == " << r.sum
              << " (closed form, asserted)\n"
              << "  leaves executed: " << leaves << ", steals: " << steals
              << ", time: "
              << std::chrono::duration_cast<std::chrono::milliseconds>(t1 - t0)
                     .count()
              << " ms\n";
}

// ---------------------------------------------------------------------------
// Demo 2: pathological skew -- ALL work seeded into worker 0's deque. Static
// partitioning would leave workers 1..3 idle for the whole run; stealing
// redistributes dynamically. Correctness asserted; the steal distribution is
// printed (scheduling-dependent), not asserted.
// ---------------------------------------------------------------------------
void demo_skewed_seed_rebalances() {
    std::cout << "Demo 2: all work seeded on worker 0 -- thieves rebalance\n";
    constexpr std::uint64_t kTotal = 1u << 24;
    constexpr std::uint64_t kGrain = 2048;

    PoolResult r = run_stealing_pool(kTotal, kGrain, 4, true);

    assert(r.sum == kTotal * (kTotal - 1) / 2);
    assert(r.elements == kTotal);

    std::cout << "  exact sum asserted again; per-worker (leaves | steals):\n";
    for (std::size_t w = 0; w < r.executed.size(); ++w)
        std::cout << "    worker " << w << ": " << r.executed[w] << " | "
                  << r.steals[w] << "\n";
    std::cout << "  workers 1..3 only ever get work by STEALING from the top\n"
                 "  (oldest = biggest subtree), then subdivide locally -- one\n"
                 "  steal imports millions of elements of work\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45g: Work Stealing -- the Chase-Lev Deque\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_correctness_under_load();
    std::cout << '\n';
    curriculum::demo_skewed_seed_rebalances();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Work stealing: private deque per worker; owner pushes/pops at the\n"
        "     bottom (LIFO, cache-hot), thieves steal at the top (FIFO, oldest\n"
        "     = biggest + coldest). Contention only exists during theft.\n"
        "  2. Chase-Lev: the owner never synchronizes EXCEPT when one task\n"
        "     remains -- then owner and thieves all CAS `top`, and the single\n"
        "     CAS winner runs the task. Asserted here via a closed-form sum\n"
        "     that any double-execution or loss would break.\n"
        "  3. The seq_cst fences in pop/steal stop load-buffering: bottom's\n"
        "     decrement must be visible before reading top, or the last task\n"
        "     runs twice. This is THE canonical 'acquire/release is not\n"
        "     enough' example.\n"
        "  4. Skewed load rebalances automatically (demo 2): a thief steals a\n"
        "     huge oldest range and subdivides it locally. Pick grain so leaf\n"
        "     cost >> per-task overhead; too fine and stealing/queueing wins.\n"
        "  5. vs a shared queue: no single hot head, no lock convoy; the price\n"
        "     is a subtle lock-free deque and termination-detection logic.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Chase & Lev (PDF) — "Dynamic Circular Work-Stealing Deque" — the exact
//   deque this lesson implements (owner LIFO, thief FIFO) —
//   https://www.dre.vanderbilt.edu/~schmidt/PDF/work-stealing-dequeue.pdf
// - Wikipedia: Work stealing — the scheduling idea behind TBB, Go, Tokio, and
//   Java's ForkJoinPool —
//   https://en.wikipedia.org/wiki/Work_stealing
// =============================================================================

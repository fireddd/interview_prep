#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <vector>

/*
Exercise -- Day 45g: the Chase-Lev work-stealing deque
======================================================

Fill in pop() and steal() (push() is given) so the asserts pass. Study
content/day_45g_work_stealing_pool.cpp first -- especially WHY each fence is
there; the recipe below tells you WHERE.

pop()  [owner only, bottom end, LIFO]:
  b = bottom (relaxed) - 1; store bottom = b (relaxed);
  FENCE(seq_cst);                       // decrement visible BEFORE reading top
  t = top (relaxed);
  if (t < b)  -> out = buf[b & mask].load(relaxed); return true;   (ours)
  if (t == b) -> won = CAS top: t -> t+1 (seq_cst / relaxed);
                 if won: out = buf[b & mask].load(relaxed);
                 store bottom = b + 1 (relaxed); return won; (last-task race)
  else        -> store bottom = b + 1 (relaxed); return false; (was empty)

steal() [any thief, top end, FIFO]:
  t = top (ACQUIRE); FENCE(seq_cst); b = bottom (ACQUIRE);
  if (t >= b) return false;                                  (empty)
  task = buf[t & mask].load(relaxed);   // read BEFORE the CAS -- see quiz Q3
  if CAS top: t -> t+1 (seq_cst / relaxed) fails -> return false; (lost race)
  out = task; return true;

Quiz:
Q1: In pop(), what goes wrong without the seq_cst fence?
A1: the relaxed store of bottom can become visible AFTER the load of top
    (load-buffering): owner sees a stale small top, thinks slot b is safely
    its own, while a thief steals the same slot -- the last task runs twice.
Q2: Why does the owner CAS top only when t == b?
A2: with more than one task, owner and thieves work on DIFFERENT slots, so the
    owner needs no synchronization at all -- that's the whole performance win.
    Only the single-remaining-task case is a genuine race, and the CAS on top
    arbitrates it: exactly one of {owner, thief} increments top.
Q3: Why must the thief read the task BEFORE its CAS?
A3: the moment the CAS succeeds, the owner may treat the slot as free and
    overwrite it with a new push; reading after winning would race with that
    write. Read first, discard on a failed CAS. (And note the slots are
    atomic<Task> accessed relaxed for exactly this reason: the discarded
    speculative read would otherwise be a formal data race.)
*/

namespace curriculum {

template <class Task, std::size_t N>
class ChaseLevDeque {
    static_assert(std::is_trivially_copyable_v<Task>);
    static_assert((N & (N - 1)) == 0, "N must be a power of two");

public:
    // Owner only (given). Publishes the slot, then bumps bottom.
    bool push(Task t) {
        const std::int64_t b = bottom_.load(std::memory_order_relaxed);
        const std::int64_t top = top_.load(std::memory_order_acquire);
        if (b - top >= static_cast<std::int64_t>(N)) return false;   // full
        // Slots are atomic<Task> accessed relaxed: a thief's speculative
        // pre-CAS read may race with the owner recycling this slot; the
        // atomic makes that discarded read well-defined (Le et al., C11).
        buf_[static_cast<std::size_t>(b) & (N - 1)].store(
            t, std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_release);
        bottom_.store(b + 1, std::memory_order_relaxed);
        return true;
    }

    bool pop(Task& out) {
        // TODO(you): implement per the recipe above.
        (void)out;
        return false;
    }

    bool steal(Task& out) {
        // TODO(you): implement per the recipe above.
        (void)out;
        return false;
    }

private:
    std::array<std::atomic<Task>, N> buf_{};   // relaxed slots: see push()
    alignas(64) std::atomic<std::int64_t> bottom_{0};
    alignas(64) std::atomic<std::int64_t> top_{0};
};

}  // namespace curriculum

static void tests() {
    using curriculum::ChaseLevDeque;

    // 1) single-threaded: owner sees LIFO, thief-side order is FIFO.
    {
        ChaseLevDeque<int, 8> d;
        int v;
        assert(!d.pop(v));                       // empty
        assert(d.push(1) && d.push(2) && d.push(3));
        assert(d.pop(v) && v == 3);              // LIFO for the owner
        assert(d.steal(v) && v == 1);            // FIFO for a thief
        assert(d.pop(v) && v == 2);              // last task: owner wins CAS
        assert(!d.steal(v));
        assert(!d.pop(v));
    }

    // 2) owner + 3 thieves under load: every pushed value taken exactly once.
    {
        ChaseLevDeque<std::int64_t, 4096> d;
        constexpr std::int64_t kTasks = 300'000;
        std::atomic<std::int64_t> taken_sum{0}, taken_count{0};
        std::atomic<bool> done{false};

        std::vector<std::thread> thieves;
        for (int i = 0; i < 3; ++i)
            thieves.emplace_back([&] {
                std::int64_t v, local_sum = 0, local_cnt = 0;
                while (!done.load(std::memory_order_acquire)) {
                    if (d.steal(v)) { local_sum += v; ++local_cnt; }
                }
                while (d.steal(v)) { local_sum += v; ++local_cnt; }  // drain
                taken_sum.fetch_add(local_sum);
                taken_count.fetch_add(local_cnt);
            });

        // Owner: push everything, popping now and then (LIFO interleave).
        std::int64_t v, own_sum = 0, own_cnt = 0;
        for (std::int64_t x = 1; x <= kTasks; ++x) {
            while (!d.push(x))
                if (d.pop(v)) { own_sum += v; ++own_cnt; }   // full: make room
            if ((x & 7) == 0 && d.pop(v)) { own_sum += v; ++own_cnt; }
        }
        while (d.pop(v)) { own_sum += v; ++own_cnt; }        // owner drain
        done.store(true, std::memory_order_release);
        for (auto& t : thieves) t.join();

        // Conservation: every task taken exactly once, by someone.
        assert(own_cnt + taken_count.load() == kTasks);
        assert(own_sum + taken_sum.load() == kTasks * (kTasks + 1) / 2);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

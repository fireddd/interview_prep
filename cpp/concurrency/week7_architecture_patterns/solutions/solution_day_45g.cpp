#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <vector>

/*
Reference solution -- Day 45g: Chase-Lev deque (Le et al., PPoPP'13 orders).
Owner pop tentatively claims the bottom slot, makes that claim globally
visible with a seq_cst fence, THEN reads top; only in the one-task case does
it CAS top against the thieves. Thieves read the task before CASing top,
because a successful CAS lets the owner immediately reuse the slot.
*/

namespace curriculum {

template <class Task, std::size_t N>
class ChaseLevDeque {
    static_assert(std::is_trivially_copyable_v<Task>);
    static_assert((N & (N - 1)) == 0, "N must be a power of two");

public:
    bool push(Task t) {
        const std::int64_t b = bottom_.load(std::memory_order_relaxed);
        const std::int64_t top = top_.load(std::memory_order_acquire);
        if (b - top >= static_cast<std::int64_t>(N)) return false;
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
        const std::int64_t b = bottom_.load(std::memory_order_relaxed) - 1;
        bottom_.store(b, std::memory_order_relaxed);       // tentative claim
        std::atomic_thread_fence(std::memory_order_seq_cst);
        std::int64_t t = top_.load(std::memory_order_relaxed);

        if (t < b) {                        // >1 task: bottom slot is ours
            out = buf_[static_cast<std::size_t>(b) & (N - 1)].load(
                std::memory_order_relaxed);
            return true;
        }
        if (t == b) {                       // last task: race the thieves
            const bool won = top_.compare_exchange_strong(
                t, t + 1, std::memory_order_seq_cst,
                std::memory_order_relaxed);
            if (won)
                out = buf_[static_cast<std::size_t>(b) & (N - 1)].load(
                    std::memory_order_relaxed);
            bottom_.store(b + 1, std::memory_order_relaxed);
            return won;
        }
        bottom_.store(b + 1, std::memory_order_relaxed);   // was empty
        return false;
    }

    bool steal(Task& out) {
        std::int64_t t = top_.load(std::memory_order_acquire);
        std::atomic_thread_fence(std::memory_order_seq_cst);
        const std::int64_t b = bottom_.load(std::memory_order_acquire);
        if (t >= b) return false;
        Task task = buf_[static_cast<std::size_t>(t) & (N - 1)].load(
            std::memory_order_relaxed);                            // read first
        if (!top_.compare_exchange_strong(t, t + 1,
                                          std::memory_order_seq_cst,
                                          std::memory_order_relaxed))
            return false;                    // lost to owner or another thief
        out = task;
        return true;
    }

private:
    std::array<std::atomic<Task>, N> buf_{};   // relaxed slots: see push()
    alignas(64) std::atomic<std::int64_t> bottom_{0};
    alignas(64) std::atomic<std::int64_t> top_{0};
};

}  // namespace curriculum

static void tests() {
    using curriculum::ChaseLevDeque;

    {
        ChaseLevDeque<int, 8> d;
        int v;
        assert(!d.pop(v));
        assert(d.push(1) && d.push(2) && d.push(3));
        assert(d.pop(v) && v == 3);
        assert(d.steal(v) && v == 1);
        assert(d.pop(v) && v == 2);
        assert(!d.steal(v));
        assert(!d.pop(v));
    }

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
                while (d.steal(v)) { local_sum += v; ++local_cnt; }
                taken_sum.fetch_add(local_sum);
                taken_count.fetch_add(local_cnt);
            });

        std::int64_t v, own_sum = 0, own_cnt = 0;
        for (std::int64_t x = 1; x <= kTasks; ++x) {
            while (!d.push(x))
                if (d.pop(v)) { own_sum += v; ++own_cnt; }
            if ((x & 7) == 0 && d.pop(v)) { own_sum += v; ++own_cnt; }
        }
        while (d.pop(v)) { own_sum += v; ++own_cnt; }
        done.store(true, std::memory_order_release);
        for (auto& t : thieves) t.join();

        assert(own_cnt + taken_count.load() == kTasks);
        assert(own_sum + taken_sum.load() == kTasks * (kTasks + 1) / 2);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <vector>

/*
Reference solution -- Day 45c: bounded MPMC queue (Vyukov array algorithm).
Each cell carries an atomic seq turn-token. A producer claims ticket `pos` by
CAS-ing enqueue_ only when the target cell's seq == pos (empty & mine); it writes
data and release-stores seq = pos+1 to publish. A consumer claims ticket `pos` by
CAS-ing dequeue_ only when seq == pos+1 (full & mine); it reads and release-stores
seq = pos+N to free the slot one lap later. Lock-free, allocation-free, no
reclamation; alignas(64) keeps the two counters off one another's cache line.
ThreadSanitizer-clean.
*/

namespace curriculum {

template <class T, std::size_t N>
class MpmcQueue {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");
    static_assert(N >= 2, "capacity must be at least 2");

    struct Cell {
        std::atomic<std::size_t> seq;
        T data;
    };

public:
    MpmcQueue() {
        for (std::size_t i = 0; i < N; ++i)
            buf_[i].seq.store(i, std::memory_order_relaxed);
    }
    MpmcQueue(const MpmcQueue&) = delete;
    MpmcQueue& operator=(const MpmcQueue&) = delete;

    bool push(const T& v) {
        Cell* cell;
        std::size_t pos = enqueue_.load(std::memory_order_relaxed);
        for (;;) {
            cell = &buf_[pos & mask_];
            std::size_t seq = cell->seq.load(std::memory_order_acquire);
            auto diff = static_cast<std::intptr_t>(seq)
                      - static_cast<std::intptr_t>(pos);
            if (diff == 0) {
                if (enqueue_.compare_exchange_weak(pos, pos + 1,
                                                   std::memory_order_relaxed))
                    break;
            } else if (diff < 0) {
                return false;                       // full
            } else {
                pos = enqueue_.load(std::memory_order_relaxed);
            }
        }
        cell->data = v;
        cell->seq.store(pos + 1, std::memory_order_release);
        return true;
    }

    bool pop(T& out) {
        Cell* cell;
        std::size_t pos = dequeue_.load(std::memory_order_relaxed);
        for (;;) {
            cell = &buf_[pos & mask_];
            std::size_t seq = cell->seq.load(std::memory_order_acquire);
            auto diff = static_cast<std::intptr_t>(seq)
                      - static_cast<std::intptr_t>(pos + 1);
            if (diff == 0) {
                if (dequeue_.compare_exchange_weak(pos, pos + 1,
                                                   std::memory_order_relaxed))
                    break;
            } else if (diff < 0) {
                return false;                       // empty
            } else {
                pos = dequeue_.load(std::memory_order_relaxed);
            }
        }
        out = cell->data;
        cell->seq.store(pos + mask_ + 1, std::memory_order_release);
        return true;
    }

private:
    static constexpr std::size_t mask_ = N - 1;
    std::array<Cell, N> buf_{};
    alignas(64) std::atomic<std::size_t> enqueue_{0};
    alignas(64) std::atomic<std::size_t> dequeue_{0};
};

}  // namespace curriculum

static void tests() {
    using curriculum::MpmcQueue;

    {
        MpmcQueue<int, 4> q;   // all 4 slots usable (per-cell seq, no wasted slot)
        int v;
        assert(!q.pop(v));
        assert(q.push(10) && q.push(20) && q.push(30) && q.push(40));
        assert(!q.push(50));
        assert(q.pop(v) && v == 10);
        assert(q.push(50));
        assert(q.pop(v) && v == 20);
        assert(q.pop(v) && v == 30);
        assert(q.pop(v) && v == 40);
        assert(q.pop(v) && v == 50);
        assert(!q.pop(v));
    }

    {
        MpmcQueue<int, 1024> q;
        constexpr int kProducers = 4, kConsumers = 4, kPer = 50000;
        constexpr long long kTotal =
            static_cast<long long>(kProducers) * kPer;
        std::atomic<long long> produced{0}, consumed{0}, delivered{0};
        std::atomic<int> done{0};

        std::vector<std::thread> prod;
        for (int p = 0; p < kProducers; ++p)
            prod.emplace_back([&, p] {
                long long local = 0;
                for (int i = 0; i < kPer; ++i) {
                    int val = p * kPer + i;
                    while (!q.push(val)) { }
                    local += val;
                }
                produced.fetch_add(local, std::memory_order_relaxed);
                done.fetch_add(1, std::memory_order_release);
            });

        std::vector<std::thread> cons;
        for (int c = 0; c < kConsumers; ++c)
            cons.emplace_back([&] {
                long long s = 0;
                int v;
                for (;;) {
                    if (q.pop(v)) {
                        s += v;
                        delivered.fetch_add(1, std::memory_order_relaxed);
                    } else if (done.load(std::memory_order_acquire) == kProducers
                               && delivered.load(std::memory_order_relaxed)
                                      >= kTotal) {
                        break;
                    }
                }
                consumed.fetch_add(s, std::memory_order_relaxed);
            });

        for (auto& t : prod) t.join();
        for (auto& t : cons) t.join();
        assert(delivered.load() == kTotal);
        assert(consumed.load() == produced.load());
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

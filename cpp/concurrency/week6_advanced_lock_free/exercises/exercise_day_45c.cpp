#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <vector>

/*
Exercise -- Day 45c: bounded MPMC queue (Vyukov array algorithm)
================================================================

Fill in push() and pop() so the asserts pass. Study
content/day_45c_bounded_mpmc_queue.cpp first.

The state machine (per cell, N a power of two):
  - init: cell i has seq == i.
  - push may claim cell when  seq == pos       -> after write, seq = pos + 1.
  - pop  may claim cell when  seq == pos + 1   -> after read,  seq = pos + N.
  - producers CAS enqueue_ to grab ticket pos; consumers CAS dequeue_.

push(v):
  pos = enqueue_ (relaxed); loop:
    cell = buf_[pos & mask]; seq = cell.seq (acquire); diff = seq - pos.
    diff == 0 -> CAS enqueue_ pos->pos+1 (relaxed); success: break.
    diff <  0 -> full, return false.
    diff >  0 -> pos = enqueue_ (relaxed); retry.
  cell.data = v; cell.seq = pos + 1 (release); return true.

pop(out): symmetric, comparing seq against pos + 1, final store seq = pos + mask + 1.

Quiz:
Q1: Why must each CELL carry its own seq, rather than just a shared head/tail?
A1: with many producers, a bare tail lets two producers read the same index and
    both write it. The per-cell seq is a turn-token: only the producer holding the
    matching ticket may write the slot, so writers to one slot are serialized
    without a lock while writers to other slots proceed in parallel.
Q2: Why is this preferred over the Michael-Scott queue on a hot path?
A2: no per-op allocation and no memory reclamation problem (slots are reused, not
    freed, so no hazard pointers), and the storage is one contiguous cache-friendly
    array. Cost: fixed capacity -- which is the backpressure you actually want.
Q3: Why alignas(64) on enqueue_ and dequeue_?
A3: to stop the producer counter and consumer counter from sharing a cache line;
    otherwise each producer CAS invalidates the consumers' line (false sharing).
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
        // TODO(you): claim a ticket on enqueue_ when the target cell's seq equals
        // the ticket, write data, then release-store seq = ticket + 1.
        (void)v;
        return false;
    }

    bool pop(T& out) {
        // TODO(you): claim a ticket on dequeue_ when the target cell's seq equals
        // ticket + 1, read data, then release-store seq = ticket + mask_ + 1.
        (void)out;
        return false;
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

    // 1) single-threaded FIFO + full/empty behaviour
    {
        MpmcQueue<int, 4> q;   // all 4 slots usable (per-cell seq, no wasted slot)
        int v;
        assert(!q.pop(v));                 // empty
        assert(q.push(10) && q.push(20) && q.push(30) && q.push(40));
        assert(!q.push(50));               // full
        assert(q.pop(v) && v == 10);
        assert(q.push(50));                // slot freed
        assert(q.pop(v) && v == 20);
        assert(q.pop(v) && v == 30);
        assert(q.pop(v) && v == 40);
        assert(q.pop(v) && v == 50);
        assert(!q.pop(v));                 // empty again
    }

    // 2) MPMC stress: every item delivered exactly once, sums match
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

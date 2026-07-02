// spsc_ring_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread spsc_ring_solution.cpp
//
// Drill: implement a lock-free single-producer / single-consumer ring buffer.
// This is THE queue that carries market data from a feed-handler thread to a
// strategy thread on the hot path. Because exactly one thread owns each index,
// no CAS is needed -- one release-store publishes a slot, one acquire-load
// observes it. Asked at HRT, Jump, Optiver/IMC, Citadel Securities, Tower,
// Headlands, Flow Traders.
//
// Reference logic mirrors cpp/concurrency/.../day_44_atomic_patterns.cpp (SpscRing).

#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <thread>

namespace drill {

// Wait-free SPSC ring. Capacity is N-1 usable slots (one slot kept empty to
// disambiguate full from empty). N must be a power of two so (i+1)&(N-1) wraps.
template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");
public:
    // Producer thread only. Returns false if the ring is full.
    bool push(const T& v) {
        const std::size_t t = tail_.load(std::memory_order_relaxed);   // we own tail
        const std::size_t next = (t + 1) & (N - 1);
        if (next == head_.load(std::memory_order_acquire)) return false;  // full
        buf_[t] = v;                                     // write slot we own
        tail_.store(next, std::memory_order_release);    // publish to consumer
        return true;
    }
    // Consumer thread only. Returns false if the ring is empty.
    bool pop(T& out) {
        const std::size_t h = head_.load(std::memory_order_relaxed);   // we own head
        if (h == tail_.load(std::memory_order_acquire)) return false;    // empty
        out = buf_[h];                                   // read published slot
        head_.store((h + 1) & (N - 1), std::memory_order_release);
        return true;
    }
private:
    std::array<T, N> buf_{};
    std::atomic<std::size_t> head_{0};   // consumer index
    std::atomic<std::size_t> tail_{0};   // producer index
};

}  // namespace drill

static void tests() {
    using drill::SpscRing;

    // 1) Single-threaded full/empty semantics (N=4 -> 3 usable slots).
    {
        SpscRing<int, 4> r;
        int out = -1;
        assert(!r.pop(out));                 // empty
        assert(r.push(1));
        assert(r.push(2));
        assert(r.push(3));
        assert(!r.push(4));                  // full at N-1 items
        assert(r.pop(out) && out == 1);      // FIFO
        assert(r.pop(out) && out == 2);
        assert(r.push(4));                   // room again after draining
        assert(r.pop(out) && out == 3);
        assert(r.pop(out) && out == 4);
        assert(!r.pop(out));                 // empty again
    }

    // 2) 1P/1C stress: FIFO preserved and nothing lost. Spin loops are bounded
    //    by a wall-clock deadline so a broken implementation fails fast (no hang).
    {
        SpscRing<int, 1024> ring;
        constexpr int kItems = 200000;
        std::atomic<bool> failed{false};
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);

        std::thread producer([&] {
            for (int i = 0; i < kItems; ++i) {
                while (!ring.push(i)) {
                    if (std::chrono::steady_clock::now() > deadline) { failed.store(true); return; }
                }
            }
        });

        long long sum = 0;
        int count = 0, expect_next = 0;
        bool order_ok = true;
        std::thread consumer([&] {
            int v;
            while (count < kItems) {
                if (ring.pop(v)) {
                    if (v != expect_next) order_ok = false;   // FIFO check
                    ++expect_next; sum += v; ++count;
                } else if (std::chrono::steady_clock::now() > deadline) {
                    failed.store(true); return;
                }
            }
        });

        producer.join();
        consumer.join();
        assert(!failed.load() && "ring made no progress before the deadline");
        assert(count == kItems && "lost or duplicated items");
        assert(order_ok && "FIFO ordering violated");
        const long long expected = static_cast<long long>(kItems) * (kItems - 1) / 2;
        assert(sum == expected && "checksum mismatch: an item was dropped");
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

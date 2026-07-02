// spsc_ring_stub.cpp -- YOUR DRILL (implement, then compile & run)
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread spsc_ring_stub.cpp
//
// Implement a lock-free single-producer / single-consumer ring buffer. This is
// THE queue that carries market data from a feed-handler thread to a strategy
// thread on the hot path. Because exactly one thread owns each index, no CAS is
// needed -- one release-store publishes a slot, one acquire-load observes it.
//
// Fill in push() and pop(). The asserts in tests() fail until you do.
// Target: ~10 minutes. Firms: HRT, Jump, Optiver/IMC, Citadel Securities.
//
// Hints:
//   - Capacity is N-1 usable slots (keep one empty to tell full from empty).
//   - Producer owns tail_, consumer owns head_. Advance with (i+1)&(N-1).
//   - push: full when (tail+1)&(N-1) == head. Write the slot, THEN
//     release-store tail_ so the consumer's acquire-load sees the payload.
//   - pop: empty when head == tail. Read the slot, THEN release-store head_.

#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <thread>

namespace drill {

template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");
public:
    // Producer thread only. Returns false if the ring is full.
    bool push(const T& v) {
        // TODO(you): claim the tail slot, write v, publish with a release-store.
        (void)v;
        return false;
    }
    // Consumer thread only. Returns false if the ring is empty.
    bool pop(T& out) {
        // TODO(you): if non-empty, read the head slot into out and advance head_.
        (void)out;
        return false;
    }
private:
    [[maybe_unused]] std::array<T, N> buf_{};
    [[maybe_unused]] std::atomic<std::size_t> head_{0};   // consumer index
    [[maybe_unused]] std::atomic<std::size_t> tail_{0};   // producer index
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

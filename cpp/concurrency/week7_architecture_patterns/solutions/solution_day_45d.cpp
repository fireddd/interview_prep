#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>

/*
Reference solution -- Day 45d: SPSC ring + two-stage pipeline.
Producer owns tail, consumer owns head; the release-store of an index pairs
with the other side's acquire-load, publishing the slot contents. The pipeline
uses one ring, two threads, and an in-band sentinel -- no locks, no shared
mutable state beyond the ring.
*/

namespace curriculum {

template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");

public:
    bool push(const T& v) {
        const std::size_t t = tail_.load(std::memory_order_relaxed);
        if (t - head_.load(std::memory_order_acquire) == N) return false;
        buf_[t & (N - 1)] = v;
        tail_.store(t + 1, std::memory_order_release);   // publish the slot
        return true;
    }

    bool pop(T& out) {
        const std::size_t h = head_.load(std::memory_order_relaxed);
        if (h == tail_.load(std::memory_order_acquire)) return false;
        out = buf_[h & (N - 1)];
        head_.store(h + 1, std::memory_order_release);   // free the slot
        return true;
    }

private:
    std::array<T, N> buf_{};
    alignas(64) std::atomic<std::size_t> head_{0};
    alignas(64) std::atomic<std::size_t> tail_{0};
};

std::uint64_t run_pipeline(std::uint64_t n) {
    SpscRing<std::uint64_t, 1024> ring;
    constexpr std::uint64_t kSentinel = UINT64_MAX;
    std::uint64_t sum = 0;

    std::thread producer([&] {
        for (std::uint64_t x = 0; x < n; ++x)
            while (!ring.push(x)) { /* full: spin */ }
        while (!ring.push(kSentinel)) {}
    });
    std::thread consumer([&] {
        std::uint64_t x;
        for (;;) {
            while (!ring.pop(x)) { /* empty: spin */ }
            if (x == kSentinel) break;
            sum += x * 2 + 1;
        }
    });
    producer.join();
    consumer.join();          // join publishes `sum` back to this thread
    return sum;
}

}  // namespace curriculum

static void tests() {
    using curriculum::SpscRing;

    {
        SpscRing<int, 4> r;
        int v;
        assert(!r.pop(v));
        assert(r.push(1) && r.push(2) && r.push(3) && r.push(4));
        assert(!r.push(5));
        assert(r.pop(v) && v == 1);
        assert(r.push(5));
        assert(r.pop(v) && v == 2);
        assert(r.pop(v) && v == 3);
        assert(r.pop(v) && v == 4);
        assert(r.pop(v) && v == 5);
        assert(!r.pop(v));
    }

    {
        constexpr std::uint64_t n = 200'000;
        assert(curriculum::run_pipeline(n) == n * n);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

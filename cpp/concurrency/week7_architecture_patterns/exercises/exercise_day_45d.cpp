#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>

/*
Exercise -- Day 45d: SPSC ring + a two-stage shared-nothing pipeline
====================================================================

Fill in SpscRing::push / SpscRing::pop, then run_pipeline(), so the asserts
pass. Study content/day_45d_thread_per_core_pipeline.cpp first.

push(v):
  t = tail (relaxed). If t - head (ACQUIRE) == N -> full, return false.
  buf[t & (N-1)] = v; tail.store(t + 1, RELEASE); return true.
pop(out): mirror image -- h = head (relaxed); empty if h == tail (ACQUIRE);
  read slot; head.store(h + 1, RELEASE).

run_pipeline(n):
  Stage A (a thread): pushes values 0..n-1 into the ring, spinning while full,
  then pushes the sentinel UINT64_MAX.
  Stage B (a thread): pops (spinning while empty) until the sentinel, applying
  f(x) = x * 2 + 1 to each value and accumulating the SUM of f(x).
  Return that sum. No locks, no other shared state.

Quiz:
Q1: Why does SPSC need no CAS while MPMC (day 45c) does?
A1: each index has exactly ONE writer (tail: producer, head: consumer), so a
    plain store is race-free; CAS is only needed when several threads race to
    claim the same index.
Q2: Which acquire/release pair publishes the payload to the consumer?
A2: producer's release-store of tail pairs with the consumer's acquire-load of
    tail: everything written before the store (the slot) is visible after the
    load observes it.
Q3: Why are head and tail on separate cache lines?
A3: they are written by different cores; sharing a line would false-share and
    every advance would invalidate the other core's line.
*/

namespace curriculum {

template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");

public:
    bool push(const T& v) {
        // TODO(you): implement per the recipe above.
        (void)v;
        return false;
    }

    bool pop(T& out) {
        // TODO(you): implement per the recipe above.
        (void)out;
        return false;
    }

private:
    std::array<T, N> buf_{};
    alignas(64) std::atomic<std::size_t> head_{0};
    alignas(64) std::atomic<std::size_t> tail_{0};
};

std::uint64_t run_pipeline(std::uint64_t n) {
    // TODO(you): stage-A thread produces 0..n-1 then UINT64_MAX; stage-B
    // thread consumes, sums f(x) = x*2+1, stops at the sentinel. Join both,
    // return the sum.
    (void)n;
    return 0;
}

}  // namespace curriculum

static void tests() {
    using curriculum::SpscRing;

    // 1) FIFO + full/empty behaviour, single thread.
    {
        SpscRing<int, 4> r;
        int v;
        assert(!r.pop(v));                              // empty
        assert(r.push(1) && r.push(2) && r.push(3) && r.push(4));
        assert(!r.push(5));                             // full
        assert(r.pop(v) && v == 1);
        assert(r.push(5));                              // slot freed
        assert(r.pop(v) && v == 2);
        assert(r.pop(v) && v == 3);
        assert(r.pop(v) && v == 4);
        assert(r.pop(v) && v == 5);
        assert(!r.pop(v));
    }

    // 2) Two-stage pipeline moves every message exactly once.
    {
        constexpr std::uint64_t n = 200'000;
        // sum of (2x+1) for x in [0, n) = n^2
        assert(curriculum::run_pipeline(n) == n * n);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <numeric>
#include <vector>

/*
Exercise -- Day 04: build the NUMA measurement toolkit
======================================================

Fill in the two functions so the asserts pass. Study
content/day_04_numa_first_touch.cpp first. These are the exact pieces the
local-vs-remote harness is made of; on a 2-socket box you would wrap them in
numa_run_on_node / numa_alloc_onnode calls (see the content file's Linux
block).

sattolo_cycle(next):
  Turn next (initialized to 0..n-1 by the caller) into a SINGLE CYCLE random
  permutation using Sattolo's algorithm:
    for i from n-1 down to 1:  j = rng() % i   (note: % i, NOT % (i+1));
    swap(next[i], next[j]).
  Use the xorshift64 provided. The "% i" is what guarantees one cycle
  covering every element -- with "% (i+1)" (Fisher-Yates) you'd get multiple
  small cycles and your pointer chase could spin in a 5-element loop that
  lives entirely in L1, measuring nothing.

chase(next, hops):
  Starting from cur = 0, follow cur = next[cur] `hops` times; return the sum
  of all visited indices (so the loads can't be optimized away, and so the
  test can check you actually followed the chain).

Quiz:
Q1: Why must the chase's loads be DEPENDENT (each address comes from the
    previous load) to measure latency?
A1: independent loads overlap in the out-of-order window and get prefetched;
    you'd measure bandwidth/parallelism, not latency. A dependent chain
    serializes: one full memory round-trip per hop.
Q2: Why does first-touch make "main thread memsets, workers process" an
    anti-pattern on NUMA?
A2: the memset faults every page onto the MAIN thread's node; workers on the
    other socket then pay remote latency forever. Each worker must touch its
    own partition first (after pinning).
Q3: What's the difference between numactl --membind=0 and --interleave=all?
A3: membind places ALL pages on node 0 (fails/reverts if full); interleave
    round-robins pages across nodes -- worse best-case latency, but higher
    aggregate bandwidth and no single-node hotspot for big shared tables.
*/

namespace curriculum {

struct XorShift64 {
    std::uint64_t s = 0x9E3779B97F4A7C15ull;
    std::uint64_t operator()() {
        s ^= s << 13;
        s ^= s >> 7;
        s ^= s << 17;
        return s;
    }
};

void sattolo_cycle(std::vector<std::uint32_t>& next) {
    // TODO(you): Sattolo's algorithm per the recipe (use XorShift64).
    (void)next;
}

std::uint64_t chase(const std::vector<std::uint32_t>& next, std::size_t hops) {
    // TODO(you): follow the chain from 0, summing visited indices.
    (void)next;
    (void)hops;
    return 0;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) single-cycle property: from 0, we must visit ALL n elements before
    //    returning to 0 -- for several sizes.
    for (std::size_t n : {8u, 64u, 4096u}) {
        std::vector<std::uint32_t> next(n);
        std::iota(next.begin(), next.end(), 0u);
        sattolo_cycle(next);

        std::vector<bool> seen(n, false);
        std::size_t cur = 0, count = 0;
        do {
            assert(cur < n);
            assert(!seen[cur]);              // no element visited twice
            seen[cur] = true;
            cur = next[cur];
            ++count;
        } while (cur != 0 && count <= n);
        assert(count == n);                  // ONE cycle covering everything
        // And it must actually be shuffled (not the identity):
        assert(next[0] != 0 || n == 1);
    }

    // 2) chase follows the real chain: on a known 4-cycle, the sum of hops
    //    is checkable by hand. next: 0->2->1->3->0
    {
        std::vector<std::uint32_t> next{2, 3, 1, 0};
        // visits from 0: 2, 1, 3, 0, 2, 1, ...
        assert(chase(next, 1) == 2);
        assert(chase(next, 2) == 2 + 1);
        assert(chase(next, 4) == 2 + 1 + 3 + 0);
        assert(chase(next, 8) == 2 * (2 + 1 + 3 + 0));
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <numeric>
#include <utility>
#include <vector>

/*
Reference solution -- Day 04: Sattolo single-cycle permutation + dependent
pointer chase. The "% i" bound (never allowing an element to map to itself
within the remaining prefix) is what makes the permutation one giant cycle;
the chase's dependent loads are what turn it into a latency probe.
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
    XorShift64 rng;
    for (std::size_t i = next.size() - 1; i > 0; --i) {
        const std::size_t j = rng() % i;        // j in [0, i) -- never i itself
        std::swap(next[i], next[j]);
    }
}

std::uint64_t chase(const std::vector<std::uint32_t>& next, std::size_t hops) {
    std::uint64_t sum = 0;
    std::uint32_t cur = 0;
    for (std::size_t h = 0; h < hops; ++h) {
        cur = next[cur];                        // dependent load: THE probe
        sum += cur;
    }
    return sum;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    for (std::size_t n : {8u, 64u, 4096u}) {
        std::vector<std::uint32_t> next(n);
        std::iota(next.begin(), next.end(), 0u);
        sattolo_cycle(next);

        std::vector<bool> seen(n, false);
        std::size_t cur = 0, count = 0;
        do {
            assert(cur < n);
            assert(!seen[cur]);
            seen[cur] = true;
            cur = next[cur];
            ++count;
        } while (cur != 0 && count <= n);
        assert(count == n);
        assert(next[0] != 0 || n == 1);
    }

    {
        std::vector<std::uint32_t> next{2, 3, 1, 0};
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

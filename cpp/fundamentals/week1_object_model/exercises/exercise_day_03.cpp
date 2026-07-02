#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <new>

/*
Exercise - Day 3: Stack, Heap, Alignment, Padding, Cache Lines
==============================================================

Problem:
    You are handed a market-data record whose fields were declared in a
    convenient but wasteful order. Shrink it WITHOUT removing any field, then
    prove your layout is smaller. Separately, build a cache-line-isolated pair
    of counters and confirm each sits on its own line.

    1. Given RawRecord (below), produce PackedRecord with the SAME fields
       reordered largest-alignment-first to minimize padding.
    2. Define a Stats type whose two counters are each alignas(kLine) so two
       threads writing them will not false-share.
    3. Over-align Tile so a heap allocation is 64-byte aligned.

    Fill in every TODO(you) below until tests() passes.

Quiz:
Q1: What rule of thumb minimizes padding in a struct?
A1: order members from largest alignment to smallest

Q2: What is false sharing?
A2: two threads writing distinct variables that happen to share one cache line,
    causing coherence (MESI) invalidations that serialize independent work

Q3: Since C++17, what happens when you `new` an over-aligned type?
A3: the aligned operator new is selected automatically, returning suitably
    aligned storage
*/


namespace curriculum {

struct RawRecord {      // wasteful order -> extra padding
    char         side;      // 1
    double       price;     // 8  (needs 7 bytes of padding before it)
    char         venue;     // 1
    std::int64_t qty;       // 8  (needs padding before it)
    char         flag;      // 1  (tail padding after it)
};

// TODO(you): reorder these fields largest-alignment-first so the struct
// shrinks to 24 bytes. Keep every field; do not remove or add any.
struct PackedRecord {
    char         side;
    double       price;
    char         venue;
    std::int64_t qty;
    char         flag;
};

#ifdef __cpp_lib_hardware_interference_size
constexpr std::size_t kLine = std::hardware_destructive_interference_size;
#else
constexpr std::size_t kLine = 64;
#endif

// TODO(you): give each counter its own cache line with alignas(kLine) so
// two threads writing them cannot false-share.
struct Stats {
    std::uint64_t hits{0};
    std::uint64_t misses{0};
};

// TODO(you): over-align Tile to 64 bytes so heap allocations are 64-aligned.
struct Tile { std::uint64_t data[8]; };

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // RawRecord is the wasteful baseline.
    assert(sizeof(RawRecord) == 40);

    // PackedRecord holds the SAME fields, reordered to minimize padding.
    assert(sizeof(PackedRecord) == 24);
    assert(sizeof(PackedRecord) < sizeof(RawRecord));
    assert(alignof(PackedRecord) == 8);
    // largest-alignment members first -> zero leading padding.
    assert(offsetof(PackedRecord, price) == 0);
    assert(offsetof(PackedRecord, qty) == 8);

    // Stats: each counter isolated on its own cache line (no false sharing).
    assert(alignof(Stats) >= kLine);
    assert(offsetof(Stats, misses) - offsetof(Stats, hits) >= kLine);

    // Over-aligned heap allocation is 64-byte aligned.
    assert(alignof(Tile) >= 64);
    auto* tile = new Tile{};
    auto addr = reinterpret_cast<std::uintptr_t>(tile);
    assert(addr % 64 == 0);
    delete tile;
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <cstddef>
#include <cstdint>
#include <iostream>
#include <new>
#include <string>

/*
Exercise - Day 3: Stack, Heap, Alignment, Padding, Cache Lines
==============================================================

Problem:
    You are handed a market-data record whose fields were declared in a
    convenient but wasteful order. Shrink it WITHOUT removing any field, then
    prove your layout is smaller. Separately, build a cache-line-isolated pair
    of counters and confirm each sits on its own line.

    1. Given RawRecord (below), produce PackedRecord with the same fields
       reordered largest-alignment-first to minimize padding. Print both sizes
       and the byte offset of each field.
    2. Define a Stats type whose two counters are each alignas(64) so two
       threads writing them will not false-share. Confirm the gap is a full
       cache line.
    3. Over-align a heap allocation and verify the address is 64-byte aligned.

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

struct PackedRecord {   // same fields, reordered largest-first
    double       price;     // 8
    std::int64_t qty;       // 8
    char         side;      // 1
    char         venue;     // 1
    char         flag;      // 1  (only tail padding remains)
};

#ifdef __cpp_lib_hardware_interference_size
constexpr std::size_t kLine = std::hardware_destructive_interference_size;
#else
constexpr std::size_t kLine = 64;
#endif

struct Stats {          // each counter isolated on its own cache line
    alignas(kLine) std::uint64_t hits{0};
    alignas(kLine) std::uint64_t misses{0};
};

struct alignas(64) Tile { std::uint64_t data[8]; };

void solution() {
    std::cout << "Solution: shrink via field reordering + cache-line isolation\n";
    std::cout << "  sizeof(RawRecord)   =" << sizeof(RawRecord)
              << " alignof=" << alignof(RawRecord) << '\n';
    std::cout << "  sizeof(PackedRecord)=" << sizeof(PackedRecord)
              << " alignof=" << alignof(PackedRecord)
              << "  <- smaller, same fields\n";
    std::cout << "  PackedRecord offsets: price@" << offsetof(PackedRecord, price)
              << " qty@" << offsetof(PackedRecord, qty)
              << " side@" << offsetof(PackedRecord, side)
              << " venue@" << offsetof(PackedRecord, venue)
              << " flag@" << offsetof(PackedRecord, flag) << '\n';

    std::cout << "  cache line=" << kLine << " bytes\n";
    std::cout << "  Stats: hits@" << offsetof(Stats, hits)
              << " misses@" << offsetof(Stats, misses)
              << " gap=" << (offsetof(Stats, misses) - offsetof(Stats, hits))
              << " (>= one line -> no false sharing)\n";

    auto* tile = new Tile{};
    auto addr = reinterpret_cast<std::uintptr_t>(tile);
    std::cout << "  over-aligned Tile address % 64 = " << (addr % 64) << '\n';
    delete tile;
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 3: Stack, Heap, Alignment, Padding\n";
    std::cout << "  - Add a bool + two int16 and re-minimize the layout.\n";
    std::cout << "  - Benchmark shared vs padded counters under two threads.\n";
    std::cout << "  - Use alignas on a stack array and verify its address.\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution();
    return 0;
}

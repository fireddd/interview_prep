#include <cstddef>
#include <cstdint>
#include <iostream>
#include <new>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>

/*
Day 3: Stack, Heap, Alignment, Padding, and Cache Lines
=======================================================

Where an object lives (stack vs heap) and how its bytes are laid out (alignment,
padding, cache-line placement) determine both correctness (misaligned access is
UB on some ISAs and slow on others) and speed (cache misses and false sharing
dominate HFT latency). This lesson makes the invisible layout visible: alignof,
sizeof, offsetof, deliberate field ordering to shrink padding, over-alignment
with alignas, and cache-line isolation to defeat false sharing.

Topics Covered:
    1. stack vs heap: cost, lifetime, locality, and failure modes
    2. alignment: alignof, natural alignment, why misalignment matters
    3. padding: how the compiler inserts gaps to satisfy member alignment
    4. field reordering to minimize sizeof (largest-to-smallest)
    5. alignas: over-aligning objects to a cache line
    6. false sharing and std::hardware_destructive_interference_size
    7. aligned dynamic allocation (operator new(size, align_val_t))
    8. HFT angle: hot structs sized to fit cache lines; pad shared counters

Expert checkpoints:
    - Predict sizeof/alignof of a struct and explain each padding byte.
    - Reorder fields to shrink a struct without changing its members.
    - Explain false sharing at the MESI level and fix it with alignas.
    - Know when heap allocation returns over-aligned memory and how to force it.
    - Distinguish alignment (address constraint) from padding (size consequence).
*/


namespace curriculum {

// --- Padding: layout depends on member order -------------------------------
struct Poorly {         // 8-byte alignment (double); lots of padding
    char  a;            // 1 byte  + 7 pad (to align the double)
    double b;           // 8 bytes
    char  c;            // 1 byte  + 7 tail pad (to make sizeof multiple of 8)
};                      // => sizeof 24 typically

struct Packed {         // same members, reordered largest-to-smallest
    double b;           // 8 bytes
    char  a;            // 1 byte
    char  c;            // 1 byte  + 6 tail pad
};                      // => sizeof 16 typically

void demo_padding() {
    std::cout << "Demo: field order changes sizeof via padding\n";
    std::cout << "  sizeof(Poorly)=" << sizeof(Poorly)
              << " alignof=" << alignof(Poorly) << '\n';
    std::cout << "  sizeof(Packed)=" << sizeof(Packed)
              << " alignof=" << alignof(Packed)
              << "  (same fields, less padding)\n";
    std::cout << "  offsetof-style: &Poorly::b is at byte "
              << offsetof(Poorly, b) << ", &Packed::b at byte "
              << offsetof(Packed, b) << '\n';
}

// --- alignof / alignment of fundamental types ------------------------------
void demo_alignment_basics() {
    std::cout << "Demo: natural alignment of fundamental types\n";
    std::cout << "  alignof(char)=" << alignof(char)
              << " alignof(int)=" << alignof(int)
              << " alignof(double)=" << alignof(double)
              << " alignof(void*)=" << alignof(void*) << '\n';
    // An object's address must be a multiple of its alignment.
    alignas(64) int cache_aligned = 5;
    auto addr = reinterpret_cast<std::uintptr_t>(&cache_aligned);
    std::cout << "  alignas(64) int address % 64 = " << (addr % 64)
              << " (0 => correctly aligned)\n";
}

// --- False sharing: two hot counters on the same cache line ----------------
// Two threads hammering adjacent counters share a cache line; every write
// invalidates the other core's copy (MESI), serializing "independent" work.
#ifdef __cpp_lib_hardware_interference_size
constexpr std::size_t kLine = std::hardware_destructive_interference_size;
#else
constexpr std::size_t kLine = 64;  // typical x86-64 cache line
#endif

struct SharedCounters {            // BAD: both counters on one line
    std::uint64_t a{0};
    std::uint64_t b{0};
};

struct PaddedCounters {            // GOOD: each counter owns a cache line
    alignas(kLine) std::uint64_t a{0};
    alignas(kLine) std::uint64_t b{0};
};

void demo_false_sharing() {
    std::cout << "Demo: false sharing vs cache-line padding (line=" << kLine << ")\n";
    std::cout << "  sizeof(SharedCounters)=" << sizeof(SharedCounters)
              << " (both counters likely share one cache line)\n";
    std::cout << "  sizeof(PaddedCounters)=" << sizeof(PaddedCounters)
              << " (each counter isolated on its own line)\n";
    auto off_a = offsetof(PaddedCounters, a);
    auto off_b = offsetof(PaddedCounters, b);
    std::cout << "  padded offsets: a@" << off_a << " b@" << off_b
              << " -> gap=" << (off_b - off_a) << " bytes\n";
}

// --- Over-aligned dynamic allocation ---------------------------------------
struct alignas(64) CacheLineTile {
    std::uint64_t data[8];  // exactly one 64-byte line
};

void demo_aligned_new() {
    std::cout << "Demo: over-aligned heap allocation honors alignas\n";
    // Since C++17 the aligned operator new is called automatically for
    // over-aligned types; new returns memory aligned to alignof(CacheLineTile).
    auto* tile = new CacheLineTile{};
    auto addr = reinterpret_cast<std::uintptr_t>(tile);
    std::cout << "  heap CacheLineTile address % 64 = " << (addr % 64) << '\n';
    delete tile;
}

// --- Stack vs heap intuition -----------------------------------------------
void demo_stack_vs_heap() {
    std::cout << "Demo: stack vs heap tradeoffs\n";
    int on_stack[4] = {1, 2, 3, 4};                 // bump-pointer, freed at scope end
    std::vector<int> on_heap{1, 2, 3, 4};           // malloc/free, survives moves
    std::cout << "  stack array is contiguous & near other locals (hot cache),\n";
    std::cout << "     zero alloc cost, bounded by stack size.\n";
    std::cout << "  heap vector can grow/outlive scope, costs an allocation,\n";
    std::cout << "     data lives away from the stack. front stack="
              << on_stack[0] << " heap=" << on_heap.front() << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 3: Stack, Heap, Alignment, Padding, Cache Lines\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_alignment_basics();
    curriculum::demo_padding();
    curriculum::demo_false_sharing();
    curriculum::demo_aligned_new();
    curriculum::demo_stack_vs_heap();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Alignment is an address constraint (alignof); padding is its\n";
    std::cout << "     size consequence. Reorder fields largest-to-smallest to shrink.\n";
    std::cout << "  2. Misaligned access is UB or slow; the compiler pads to prevent it.\n";
    std::cout << "  3. False sharing: independent counters on one cache line serialize\n";
    std::cout << "     via MESI invalidation. Fix with alignas(cache line) padding.\n";
    std::cout << "  4. Over-aligned types get aligned operator new automatically (C++17).\n";
    std::cout << "  5. Stack = cheap, local, scope-bound; heap = flexible, costs an\n";
    std::cout << "     allocation and lives away from the stack.\n";
    std::cout << "  6. HFT: size hot structs to cache lines; pad cross-thread counters.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Object — object representation, size, and alignment
//   requirements
//   https://en.cppreference.com/w/cpp/language/object
// - cppreference: alignas specifier — how to over-align objects and query
//   their alignment
//   https://en.cppreference.com/w/cpp/language/alignas
// =============================================================================

#include <algorithm>
#include <array>
#include <cstddef>
#include <deque>
#include <iostream>
#include <iterator>
#include <list>
#include <numeric>
#include <string>
#include <vector>

/*
Day 21: Sequence Containers
===========================

STL sequence containers store elements in a linear order that you control. The
four workhorses each make a different memory/latency tradeoff, and picking the
wrong one is one of the most common (and most measurable) HFT performance bugs.

Topics Covered:
    1. std::vector          - contiguous, cache-friendly, amortized O(1) push_back
    2. std::deque           - segmented, O(1) push_front/back, NOT contiguous
    3. std::array           - fixed-size, stack-allocated, zero overhead
    4. std::list            - node-based doubly linked list, stable addresses
    5. capacity vs size; reserve() to avoid reallocation churn
    6. iterator/reference/pointer invalidation rules per container

Expert checkpoints:
    - State the growth policy of vector and why amortized push_back is O(1).
    - Explain exactly which operations invalidate iterators for each container.
    - Know why deque is NOT guaranteed contiguous (so no &d[0] to a C API), and
      name the per-implementation block sizes: libc++ max(16 elems, 4096 bytes),
      libstdc++ 512 bytes, MSVC ONE element for any T over 8 bytes
      (microsoft/STL#147) -- which makes deque pathological there.
    - HFT angle: prefer vector for hot paths; reserve() up front; linked lists
      pointer-chase and are almost always the wrong default on modern CPUs.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// vector is a dynamic array: one contiguous heap block that grows geometrically.
void demo_vector_growth() {
    std::cout << "Demo: vector geometric growth (size vs capacity)\n";
    std::vector<int> v;
    std::size_t last_cap = v.capacity();
    std::cout << "  start size=" << v.size() << " cap=" << v.capacity() << '\n';
    for (int i = 0; i < 20; ++i) {
        v.push_back(i);
        if (v.capacity() != last_cap) {
            std::cout << "  reallocated at size=" << v.size()
                      << " new cap=" << v.capacity() << '\n';
            last_cap = v.capacity();
        }
    }
    // Amortized O(1): geometric growth means the total copy work across N
    // push_backs is O(N), so each push_back averages O(1).
}

// reserve() pre-sizes the buffer so the hot loop never reallocates or copies.
void demo_reserve() {
    std::cout << "Demo: reserve() eliminates reallocation in the hot loop\n";
    std::vector<int> v;
    v.reserve(1000);                       // one allocation, then no growth
    const int* base = v.data();            // pointer stays valid for 1000 pushes
    for (int i = 0; i < 1000; ++i) v.push_back(i);
    std::cout << "  reserved cap=" << v.capacity()
              << " data pointer stable=" << std::boolalpha
              << (base == v.data()) << '\n';
    // shrink_to_fit is a non-binding request to release spare capacity.
}

// Iterator invalidation is the #1 STL foot-gun: a reallocation moves the buffer.
void demo_vector_invalidation() {
    std::cout << "Demo: vector iterator invalidation on reallocation\n";
    std::vector<int> v{1, 2, 3};
    v.reserve(3);                          // capacity == size, next push grows
    auto it = v.begin();                   // valid now
    v.push_back(4);                        // reallocates -> 'it' is DANGLING
    // Reading *it here would be undefined behavior. Re-fetch after growth:
    it = v.begin();
    std::cout << "  after growth front=" << *it
              << " (old iterator was invalidated)\n";
    // Rule: any insertion that grows capacity invalidates ALL iterators,
    // references, and pointers. erase() invalidates from the erase point on.
}

// deque gives O(1) at both ends but stores elements in chunks, not one block.
void demo_deque() {
    std::cout << "Demo: deque O(1) push_front and push_back\n";
    std::deque<int> d{2, 3};
    d.push_front(1);                       // cheap; vector would shift everything
    d.push_back(4);
    for (int x : d) std::cout << "  " << x << '\n';
    // Key contrast: &d[0] is NOT a pointer into a single array. You cannot hand
    // a deque's storage to a C API expecting contiguous memory. push_front/back
    // do NOT invalidate references to existing elements (unlike vector), though
    // they DO invalidate iterators.
}

// "What's wrong with std::deque?" is a sharper question than it looks, and the
// answer is per-implementation. The standard says only "segmented"; it never
// fixes the BLOCK SIZE, and the three major libraries chose very differently:
//
//   libc++   (this toolchain): block = max(16 elements, 4096 bytes). Materially
//            the only one that gets this right for large T.
//   libstdc++: block = 512 BYTES, always. For a deque<std::string> (32 bytes)
//            that is 16 strings per allocation -- workable but chatty.
//   MSVC     : block = 1 ELEMENT for any T larger than 8 bytes(!). A
//            deque<std::string> becomes, in effect, a vector of pointers to
//            individual heap allocations: one malloc per push_back and a
//            guaranteed cache miss per element. This is acknowledged upstream
//            as microsoft/STL issue #147 and is an ABI-locked bug.
//
// So "deque is a bit slower than vector" is a libc++/libstdc++ statement that is
// wildly false on MSVC. Naming the differences is the signal that you read the
// standard library's source rather than the cppreference summary.
//
// You do not have to take any of that on faith -- read it straight out of the
// allocator. A deque asks its allocator for exactly one block at a time, so the
// element count passed to allocate() IS the block size. (Comparing element
// addresses does not work: the heap often hands back adjacent blocks, so
// consecutive blocks look like one long contiguous run.)
// Record (element size, count) per request. The filter matters: a deque ALSO
// allocates an internal index array of block pointers, and that request arrives
// through a rebound allocator (value_type = Tick*), so an unfiltered probe mixes
// index-array growth in with the element blocks and reports nonsense.
struct BlockProbe {
    static std::vector<std::pair<std::size_t, std::size_t>>& requests() {
        static std::vector<std::pair<std::size_t, std::size_t>> v;
        return v;
    }
};

template <class T>
struct ProbeAllocator {
    using value_type = T;
    ProbeAllocator() noexcept = default;
    // Implicit: deque rebinds this allocator for its internal index array.
    template <class U>
    ProbeAllocator(const ProbeAllocator<U>&) noexcept {}  // NOLINT

    T* allocate(std::size_t n) {
        BlockProbe::requests().emplace_back(sizeof(T), n);
        return static_cast<T*>(::operator new(n * sizeof(T)));
    }
    void deallocate(T* p, std::size_t) noexcept { ::operator delete(p); }

    template <class U>
    bool operator==(const ProbeAllocator<U>&) const noexcept { return true; }
};

void demo_deque_block_size() {
    std::cout << "Demo: reading THIS implementation's deque block size\n";
    struct Tick { double px; long long qty; };   // 16 bytes: T > 8, the MSVC case
    constexpr int kN = 2048;

    BlockProbe::requests().clear();
    {
        std::deque<Tick, ProbeAllocator<Tick>> d;
        for (int i = 0; i < kN; ++i) d.push_back(Tick{static_cast<double>(i), i});
    }

    // Keep only requests for the ELEMENT type; every one of those is the same
    // size, and that size is the answer.
    std::size_t block = 0, element_blocks = 0;
    for (const auto& [elem_size, count] : BlockProbe::requests()) {
        if (elem_size == sizeof(Tick)) {
            block = count;
            ++element_blocks;
        }
    }
    std::cout << "  sizeof(Tick)=" << sizeof(Tick) << " bytes, " << kN
              << " elements pushed\n";
    std::cout << "  element-block allocations = " << element_blocks
              << "  (one per " << block << " elements, plus the initial block)\n";
    std::cout << "  block size = " << block << " elements = "
              << (block * sizeof(Tick)) << " bytes\n";
    std::cout << "  libc++ gives 4096 bytes (max(16 elems, 4096 B)); libstdc++\n"
                 "  would give 512 bytes; MSVC would give 16 -- ONE element per\n"
                 "  allocation, i.e. one malloc and one cache miss per element.\n";
}

// array is a fixed-size aggregate: size is a compile-time constant, no heap.
void demo_array() {
    std::cout << "Demo: std::array fixed-size, stack-allocated, zero overhead\n";
    std::array<int, 5> a{10, 20, 30, 40, 50};
    std::cout << "  size=" << a.size() << " (compile-time constant)\n";
    std::cout << "  sum=" << std::accumulate(a.begin(), a.end(), 0) << '\n';
    // Same layout as int[5] but with a real container interface (begin/end,
    // .at(), .size()). Ideal for a bounded ring buffer or fixed price ladder.
}

// list is a doubly linked list: splicing is O(1) but every node is a cache miss.
void demo_list() {
    std::cout << "Demo: list stable addresses and O(1) splice\n";
    std::list<int> a{1, 2, 3};
    std::list<int> b{10, 20};
    int& ref = *std::next(a.begin());      // reference to the '2' node
    a.splice(a.end(), b);                  // moves b's nodes into a, O(1)
    std::cout << "  spliced size=" << a.size()
              << " stable ref still=" << ref << '\n';
    std::cout << "  b now empty size=" << b.size() << '\n';
    // list never invalidates references/iterators except to erased elements.
    // But it pointer-chases: almost always slower than vector on modern CPUs.
}

}  // namespace curriculum


int main() {
    std::cout << "Day 21: Sequence Containers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "std::vector contiguous storage and geometric growth",
        "std::deque O(1) at both ends, segmented (not contiguous)",
        "deque block size is per-implementation (libc++ vs libstdc++ vs MSVC)",
        "std::array fixed-size stack storage",
        "std::list node-based, stable addresses, O(1) splice",
        "capacity vs size and reserve()",
        "iterator/reference invalidation rules per container"
    });
    curriculum::demo_vector_growth();
    curriculum::demo_reserve();
    curriculum::demo_vector_invalidation();
    curriculum::demo_deque();
    curriculum::demo_deque_block_size();
    curriculum::demo_array();
    curriculum::demo_list();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::vector: growth policy, capacity vs size, reserve(),
//   and the exact iterator/reference invalidation rules per operation.
//   https://en.cppreference.com/w/cpp/container/vector
// - C++ Core Guidelines SL.con.2 — prefer std::vector by default unless you
//   have a measured reason to pick another sequence container.
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rsl-vector
// - Scott Meyers, "Effective STL" — Item 14: use reserve() to avoid needless
//   reallocations (and Item 1 on choosing among the sequence containers).
// =============================================================================

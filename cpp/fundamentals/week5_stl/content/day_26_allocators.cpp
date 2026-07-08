#include <array>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <memory>
#include <memory_resource>
#include <new>
#include <string>
#include <vector>

/*
Day 26: Allocators (and why HFT cares)
======================================

Every STL container takes an Allocator template parameter that controls where
and how its memory comes from. Default is std::allocator (global new/delete).
Custom allocators let you pool, arena-allocate, or pin memory -- eliminating the
unpredictable latency of malloc on the hot path.

Topics Covered:
    1. the allocator model: allocate/deallocate, construct/destroy, rebind
    2. std::allocator and how containers use it
    3. C++17 polymorphic memory resources (std::pmr) and memory_resource
    4. monotonic_buffer_resource: bump-pointer arena, no per-object free
    5. a hand-written arena allocator satisfying the Allocator requirements
    6. why deterministic, allocation-free hot paths matter in HFT

Expert checkpoints:
    - Describe what allocate(n) must return and the alignment guarantee.
    - Explain how pmr swaps the allocation strategy at runtime (not compile time).
    - Contrast a monotonic arena (free is a no-op) with a general free-list.
    - HFT angle: malloc can take microseconds and is non-deterministic (locks,
      page faults, TLB misses). Arena/pool allocators give bounded, predictable
      latency and keep hot data contiguous for cache locality.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// A minimal C++11-style allocator: stateless wrapper that also counts calls so
// we can SEE the container hitting the allocator. Real allocators customize the
// allocate/deallocate bodies; the rest is boilerplate the container relies on.
template <typename T>
struct CountingAllocator {
    using value_type = T;

    static inline std::size_t allocations = 0;
    static inline std::size_t bytes = 0;

    CountingAllocator() noexcept = default;
    template <typename U>
    CountingAllocator(const CountingAllocator<U>&) noexcept {}   // rebind copy

    T* allocate(std::size_t n) {
        ++allocations;
        bytes += n * sizeof(T);
        // Must return storage aligned for T; ::operator new does that.
        return static_cast<T*>(::operator new(n * sizeof(T)));
    }
    void deallocate(T* p, std::size_t) noexcept {
        ::operator delete(p);
    }
    // Allocators of different T must compare equal to be interchangeable here.
    template <typename U>
    bool operator==(const CountingAllocator<U>&) const noexcept { return true; }
};

void demo_custom_allocator() {
    std::cout << "Demo: a container driving a custom (counting) allocator\n";
    CountingAllocator<int>::allocations = 0;
    CountingAllocator<int>::bytes = 0;
    std::vector<int, CountingAllocator<int>> v;
    v.reserve(100);                              // one allocate() call
    for (int i = 0; i < 100; ++i) v.push_back(i);
    std::cout << "  allocate() calls=" << CountingAllocator<int>::allocations
              << " bytes=" << CountingAllocator<int>::bytes << '\n';
    // With reserve(), the whole loop causes exactly one allocation.
}

// pmr chooses the allocation STRATEGY at runtime via a memory_resource pointer,
// so the container type stays std::pmr::vector<T> regardless of the backend.
void demo_pmr_monotonic() {
    std::cout << "Demo: std::pmr monotonic_buffer_resource (bump-pointer arena)\n";
    std::array<std::byte, 1024> buffer;          // stack-backed arena
    std::pmr::monotonic_buffer_resource arena{buffer.data(), buffer.size()};
    // All allocations come from 'buffer'; deallocate is a no-op until the whole
    // resource is destroyed. Zero malloc, zero per-object free -> deterministic.
    std::pmr::vector<int> v{&arena};
    for (int i = 0; i < 50; ++i) v.push_back(i);
    std::pmr::string s{"lives in the same arena", &arena};
    std::cout << "  vector size=" << v.size() << " back=" << v.back() << '\n';
    std::cout << "  string=" << s << '\n';
    // Reclaim everything at once by destroying/releasing the arena -- O(1) reset.
}

// A hand-written arena allocator: bump a pointer on allocate, free is a no-op.
// This satisfies the Allocator requirements so STL containers accept it.
class Arena {
public:
    Arena(std::byte* buf, std::size_t cap) : buf_(buf), cap_(cap) {}

    void* bump(std::size_t bytes, std::size_t align) {
        std::size_t current = reinterpret_cast<std::uintptr_t>(buf_ + used_);
        std::size_t aligned = (current + align - 1) & ~(align - 1);
        std::size_t pad = aligned - current;
        if (used_ + pad + bytes > cap_) throw std::bad_alloc{};
        used_ += pad;
        void* p = buf_ + used_;
        used_ += bytes;
        return p;
    }
    void reset() { used_ = 0; }                  // O(1) reclaim of everything

private:
    std::byte* buf_;
    std::size_t cap_;
    std::size_t used_ = 0;
};

template <typename T>
class ArenaAllocator {
public:
    using value_type = T;

    explicit ArenaAllocator(Arena* a) noexcept : arena_(a) {}
    template <typename U>
    ArenaAllocator(const ArenaAllocator<U>& o) noexcept : arena_(o.arena_) {}

    T* allocate(std::size_t n) {
        return static_cast<T*>(arena_->bump(n * sizeof(T), alignof(T)));
    }
    void deallocate(T*, std::size_t) noexcept { /* arena frees in bulk */ }

    template <typename U>
    bool operator==(const ArenaAllocator<U>& o) const noexcept { return arena_ == o.arena_; }

    Arena* arena_;                               // exposed for rebind copy
};

void demo_arena_allocator() {
    std::cout << "Demo: hand-written arena allocator backing a vector\n";
    std::array<std::byte, 4096> storage;
    Arena arena{storage.data(), storage.size()};
    std::vector<int, ArenaAllocator<int>> v{ArenaAllocator<int>{&arena}};
    v.reserve(200);
    for (int i = 0; i < 200; ++i) v.push_back(i * i);
    std::cout << "  vector size=" << v.size() << " back=" << v.back() << '\n';
    arena.reset();                               // frees all 200 ints at once
    std::cout << "  arena reset (O(1) bulk free)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 26: Allocators\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "allocator model: allocate/deallocate, construct/destroy, rebind",
        "std::allocator and how containers use it",
        "std::pmr polymorphic memory resources",
        "monotonic_buffer_resource bump-pointer arena",
        "hand-written arena allocator meeting Allocator requirements",
        "why deterministic allocation-free hot paths matter in HFT"
    });
    curriculum::demo_custom_allocator();
    curriculum::demo_pmr_monotonic();
    curriculum::demo_arena_allocator();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — Allocator named requirement: exactly what allocate(n) /
//   deallocate must do, including the alignment guarantee.
//   https://en.cppreference.com/w/cpp/named_req/Allocator
// - cppreference — std::allocator: the default global new/delete allocator
//   every container uses unless you supply another.
//   https://en.cppreference.com/w/cpp/memory/allocator
// - cppreference — std::pmr::polymorphic_allocator: swap the allocation
//   strategy at run time via a memory_resource pointer.
//   https://en.cppreference.com/w/cpp/memory/polymorphic_allocator
// - cppreference — std::pmr::monotonic_buffer_resource: a bump-pointer arena
//   where deallocate is a no-op — bounded, predictable hot-path latency.
//   https://en.cppreference.com/w/cpp/memory/monotonic_buffer_resource
// =============================================================================

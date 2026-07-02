#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <memory_resource>
#include <new>
#include <stdexcept>
#include <vector>

/*
Exercise - Day 26: Allocators
=============================

Problem:
    Implement a fixed-size, single-type pool allocator suitable for an STL
    container, backed by a caller-provided byte buffer. It must:
      - satisfy the minimal Allocator requirements (value_type, allocate,
        deallocate, rebind copy ctor, operator==),
      - hand out chunks from the buffer (bump-pointer, honoring alignof(T)),
        throwing std::bad_alloc when exhausted,
      - be usable as std::vector<int, PoolAllocator<int>>.
    The pmr counterpart (std::pmr::monotonic_buffer_resource) is shown in tests()
    as the standard-library equivalent of the same arena idea.

Quiz:
Q1: Why can malloc be unacceptable on an HFT hot path?
A1: it is non-deterministic -- it may lock, fault a page, miss the TLB, or walk
    free lists -- producing microsecond, unpredictable latency spikes.

Q2: What does a monotonic (arena) allocator's deallocate do, and why is that fine?
A2: nothing; memory is reclaimed in bulk when the arena is reset/destroyed, which
    is O(1) and ideal for per-tick or per-request scratch that dies together.

Q3: Why must an allocator provide a templated (rebind) converting constructor?
A3: node-based containers allocate internal node types, not T, so they rebind the
    allocator to Allocator<Node>; the converting ctor lets them share state.

Fill in the TODO blocks so tests() passes, then compare with the solution file.
*/


namespace curriculum {

// Shared bump state; the allocator itself stays a lightweight handle.
struct PoolState {
    std::byte* buf;
    std::size_t cap;
    std::size_t used = 0;
};

// A bump-pointer pool allocator meeting the minimal Allocator requirements.
template <typename T>
class PoolAllocator {
public:
    using value_type = T;

    explicit PoolAllocator(PoolState* s) noexcept : state_(s) {}
    template <typename U>
    PoolAllocator(const PoolAllocator<U>& o) noexcept : state_(o.state_) {}  // rebind

    T* allocate(std::size_t n) {
        // TODO(you): align state_->used up to alignof(T), check that
        // pad + n*sizeof(T) fits in the remaining pool (throw std::bad_alloc if
        // not), advance state_->used, and return the freshly-bumped pointer.
        (void)n;
        throw std::logic_error("not implemented");
    }

    void deallocate(T*, std::size_t) noexcept { /* bulk-freed via the pool */ }

    template <typename U>
    bool operator==(const PoolAllocator<U>& o) const noexcept { return state_ == o.state_; }

    PoolState* state_;   // public so the rebind ctor can copy it
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Fill a vector entirely out of a stack buffer (no heap allocation).
    std::array<std::byte, 4096> buffer{};
    PoolState state{buffer.data(), buffer.size()};
    std::vector<int, PoolAllocator<int>> v{PoolAllocator<int>{&state}};
    v.reserve(300);
    for (int i = 0; i < 300; ++i) v.push_back(i);
    assert(v.size() == 300);
    assert(v.back() == 299);
    assert(v.front() == 0);
    assert(state.used >= 300 * sizeof(int));   // storage came from the pool

    // Exhausting the pool must throw std::bad_alloc.
    std::array<std::byte, 16> tiny{};
    PoolState small{tiny.data(), tiny.size()};
    PoolAllocator<int> a{&small};
    bool threw = false;
    try {
        a.allocate(1000);                      // far more than 16 bytes
    } catch (const std::bad_alloc&) {
        threw = true;
    }
    assert(threw);

    // Standard-library equivalent: a monotonic arena over a stack buffer.
    std::array<std::byte, 4096> pmr_buf{};
    std::pmr::monotonic_buffer_resource arena{pmr_buf.data(), pmr_buf.size()};
    std::pmr::vector<int> pv{&arena};
    for (int i = 0; i < 300; ++i) pv.push_back(i * 2);
    assert(pv.size() == 300);
    assert(pv.back() == 598);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

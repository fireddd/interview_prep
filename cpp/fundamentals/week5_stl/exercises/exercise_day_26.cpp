#include <array>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <memory_resource>
#include <string>
#include <vector>

/*
Exercise - Day 26: Allocators
=============================

Problem:
    Implement a fixed-size, single-type pool allocator suitable for an STL
    container, backed by a caller-provided byte buffer. It must:
      - satisfy the minimal Allocator requirements (value_type, allocate,
        deallocate, rebind copy, operator==),
      - hand out chunks from the buffer (bump-pointer), throwing bad_alloc when
        exhausted,
      - be usable as std::vector<int, PoolAllocator<int>>.
    Then reproduce the same effect with std::pmr::monotonic_buffer_resource.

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

Fill in the TODO blocks, then compare with solution_demo().
*/


namespace curriculum {

// Shared bump state; the allocator itself stays a lightweight handle.
struct PoolState {
    std::byte* buf;
    std::size_t cap;
    std::size_t used = 0;
};

// Reference solution: a bump-pointer pool allocator meeting Allocator reqs.
template <typename T>
class PoolAllocator {
public:
    using value_type = T;

    explicit PoolAllocator(PoolState* s) noexcept : state_(s) {}
    template <typename U>
    PoolAllocator(const PoolAllocator<U>& o) noexcept : state_(o.state_) {}  // rebind

    T* allocate(std::size_t n) {
        std::size_t bytes = n * sizeof(T);
        std::size_t base = reinterpret_cast<std::uintptr_t>(state_->buf + state_->used);
        std::size_t aligned = (base + alignof(T) - 1) & ~(alignof(T) - 1);
        std::size_t pad = aligned - base;
        if (state_->used + pad + bytes > state_->cap) throw std::bad_alloc{};
        state_->used += pad;
        T* p = reinterpret_cast<T*>(state_->buf + state_->used);
        state_->used += bytes;
        return p;
    }
    void deallocate(T*, std::size_t) noexcept { /* bulk-freed via the pool */ }

    template <typename U>
    bool operator==(const PoolAllocator<U>& o) const noexcept { return state_ == o.state_; }

    PoolState* state_;   // public so the rebind ctor can copy it
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 26: Allocators\n";
    std::cout << "  - Implement PoolAllocator (bump-pointer, throws on exhaustion).\n";
    std::cout << "  - Back a std::vector<int> with it and fill without malloc.\n";
    std::cout << "  - Reproduce with std::pmr::monotonic_buffer_resource.\n";
}

void solution_demo() {
    std::cout << "Reference solution demo:\n";
    std::array<std::byte, 4096> buffer;
    curriculum::PoolState state{buffer.data(), buffer.size()};
    std::vector<int, curriculum::PoolAllocator<int>> v{
        curriculum::PoolAllocator<int>{&state}};
    v.reserve(300);
    for (int i = 0; i < 300; ++i) v.push_back(i);
    std::cout << "  custom pool: size=" << v.size()
              << " back=" << v.back()
              << " pool bytes used=" << state.used << '\n';

    // Same idea with the standard pmr arena.
    std::array<std::byte, 4096> pmr_buf;
    std::pmr::monotonic_buffer_resource arena{pmr_buf.data(), pmr_buf.size()};
    std::pmr::vector<int> pv{&arena};
    for (int i = 0; i < 300; ++i) pv.push_back(i * 2);
    std::cout << "  pmr arena: size=" << pv.size()
              << " back=" << pv.back() << '\n';
}

int main() {
    todo_practice();
    std::cout << '\n';
    solution_demo();
    return 0;
}

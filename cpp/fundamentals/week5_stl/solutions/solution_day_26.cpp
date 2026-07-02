#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <memory_resource>
#include <new>
#include <vector>

/*
Solution - Day 26: Allocators
=============================
Complete, working bump-pointer pool allocator.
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

// object_pool_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread object_pool_solution.cpp
//
// Drill: a fixed-size, free-list object pool. On the hot path you cannot call
// malloc/new (unbounded latency, lock contention, page faults) -- you pre-
// allocate a slab once and hand out slots from a free list. allocate() and
// free() are O(1) pointer/index shuffles with zero allocation. This is the
// "write an allocator with no malloc on the hot path" question at HRT, Jump,
// Optiver/IMC, Citadel Securities, Tower, Headlands, Flow Traders.
//
// Design: a slab std::array<T,N> plus an index free-list stack. allocate() pops
// a free index (nullptr when exhausted); free() pushes it back (LIFO, so a
// just-freed slot is reused next -- cache-warm).

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>

namespace drill {

template <class T, std::size_t N>
class ObjectPool {
public:
    ObjectPool() {
        // Seed the free list with every slot index. top_ counts free slots.
        for (std::size_t i = 0; i < N; ++i) free_[i] = N - 1 - i;
        top_ = N;
    }

    // O(1). Returns a pointer to a free slot, or nullptr when the pool is empty.
    T* allocate() {
        if (top_ == 0) return nullptr;            // exhausted: no malloc fallback
        return &slots_[free_[--top_]];
    }

    // O(1). Returns a slot to the pool. `p` must have come from allocate().
    void deallocate(T* p) {
        const std::size_t idx = static_cast<std::size_t>(p - slots_.data());
        free_[top_++] = idx;
    }

    std::size_t available() const { return top_; }
    static constexpr std::size_t capacity() { return N; }

private:
    std::array<T, N> slots_{};
    std::array<std::size_t, N> free_{};
    std::size_t top_{0};
};

}  // namespace drill

static void tests() {
    using drill::ObjectPool;
    ObjectPool<int, 4> pool;
    assert(pool.available() == 4);

    // Allocate every slot; pointers are distinct and within the slab.
    int* a = pool.allocate();
    int* b = pool.allocate();
    int* c = pool.allocate();
    int* d = pool.allocate();
    assert(a && b && c && d);
    assert(a != b && b != c && c != d);
    assert(pool.available() == 0);

    // Exhaustion: no slots left -> nullptr, and no allocation happens.
    assert(pool.allocate() == nullptr);

    // Reuse: freeing a slot makes exactly that slot available again (LIFO).
    pool.deallocate(b);
    assert(pool.available() == 1);
    int* e = pool.allocate();
    assert(e == b && "a just-freed slot should be handed back next");
    assert(pool.available() == 0);
    assert(pool.allocate() == nullptr);

    // Free everything, pool is whole again.
    pool.deallocate(a);
    pool.deallocate(c);
    pool.deallocate(d);
    pool.deallocate(e);
    assert(pool.available() == 4);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

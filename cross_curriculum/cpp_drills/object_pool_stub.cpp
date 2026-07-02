// object_pool_stub.cpp -- YOUR DRILL (implement, then compile & run)
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread object_pool_stub.cpp
//
// Implement a fixed-size, free-list object pool. On the hot path you cannot call
// malloc/new -- pre-allocate a slab once and hand out slots from a free list.
// allocate() and free() must be O(1) with zero allocation.
// Target: ~12 minutes. Firms: HRT, Jump, Optiver/IMC, Citadel Securities.
//
// Design: a slab std::array<T,N> plus an index free-list stack (free_/top_).
// The constructor (given) seeds the free list. Implement allocate()/deallocate().
//
// Hints:
//   allocate():   if (top_ == 0) return nullptr; return &slots_[free_[--top_]];
//   deallocate(): free_[top_++] = (p - slots_.data());

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>

namespace drill {

template <class T, std::size_t N>
class ObjectPool {
public:
    ObjectPool() {
        for (std::size_t i = 0; i < N; ++i) free_[i] = N - 1 - i;
        top_ = N;
    }

    // O(1). Returns a pointer to a free slot, or nullptr when the pool is empty.
    T* allocate() {
        // TODO(you): pop a free index off the stack; nullptr if none left.
        return nullptr;
    }

    // O(1). Returns a slot to the pool. `p` must have come from allocate().
    void deallocate(T* p) {
        // TODO(you): push p's slab index back onto the free stack.
        (void)p;
    }

    std::size_t available() const { return top_; }
    static constexpr std::size_t capacity() { return N; }

private:
    [[maybe_unused]] std::array<T, N> slots_{};
    std::array<std::size_t, N> free_{};
    std::size_t top_{0};
};

}  // namespace drill

static void tests() {
    using drill::ObjectPool;
    ObjectPool<int, 4> pool;
    assert(pool.available() == 4);

    int* a = pool.allocate();
    int* b = pool.allocate();
    int* c = pool.allocate();
    int* d = pool.allocate();
    assert(a && b && c && d);
    assert(a != b && b != c && c != d);
    assert(pool.available() == 0);

    assert(pool.allocate() == nullptr);

    pool.deallocate(b);
    assert(pool.available() == 1);
    int* e = pool.allocate();
    assert(e == b && "a just-freed slot should be handed back next");
    assert(pool.available() == 0);
    assert(pool.allocate() == nullptr);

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

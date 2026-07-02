#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <new>
#include <string>
#include <utility>
#include <vector>

/*
Capstone - Week 1: Fixed-Size Block Memory Arena (Pool Allocator)
================================================================

This capstone ties together the whole week's object model:

    * Storage duration vs object lifetime (Day 2): the arena owns a slab of raw
      storage up front; individual object lifetimes begin at placement-new and
      end at an explicit destructor call -- entirely decoupled from when the
      backing bytes are allocated or freed.
    * Alignment & cache lines (Day 3): every block is aligned to the strictest
      alignment the arena is asked to serve; blocks are sized so nothing
      straddles or under-aligns.
    * Trivial vs non-trivial types (Day 4): the arena works for both. For
      non-trivial types we MUST run the destructor; for trivially-destructible
      types we could skip it, but doing it uniformly is correct and cheap.
    * Value/reference semantics & RAII (Days 1 & 5): a Handle<T> RAII wrapper
      binds an arena object's lifetime to scope and returns storage on
      destruction, and it is move-only so ownership is unique.

Why HFT cares:
    A pool allocator hands out fixed-size blocks in O(1) with NO calls into the
    global allocator on the hot path, no lock, no fragmentation, and hot reuse
    of the same cache lines. Order objects, messages, and nodes are exactly this
    shape. Placement-new + explicit destruction is the standard-blessed way to
    reuse one chunk of storage for many successive object lifetimes.

Key mechanics demonstrated:
    1. one raw storage slab, carved into aligned fixed-size blocks
    2. an intrusive free list threaded through the free blocks themselves
    3. placement new to begin an object's lifetime in a block
    4. explicit p->~T() to end the lifetime before recycling the block
    5. address reuse: a freed block is handed back out (proves reuse)
    6. std::launder awareness when reusing storage for a new object
*/


namespace curriculum {

// A fixed-size block arena. block_size / block_align are chosen at construction
// large enough to hold (and correctly align) whatever the caller stores.
class FixedBlockArena {
public:
    FixedBlockArena(std::size_t block_size, std::size_t block_align,
                    std::size_t block_count)
        : block_size_(round_up(std::max(block_size, sizeof(void*)), block_align)),
          block_align_(block_align),
          block_count_(block_count),
          storage_(static_cast<std::byte*>(
              ::operator new(block_size_ * block_count,
                             std::align_val_t{block_align}))),
          free_list_(nullptr),
          live_(0) {
        // Thread the free list through the raw blocks (LIFO). Each free block
        // stores, in its own first bytes, a pointer to the next free block.
        for (std::size_t i = 0; i < block_count_; ++i) {
            std::byte* block = storage_ + i * block_size_;
            push_free(block);
        }
    }

    // Non-copyable: it owns a unique raw slab.
    FixedBlockArena(const FixedBlockArena&) = delete;
    FixedBlockArena& operator=(const FixedBlockArena&) = delete;

    ~FixedBlockArena() {
        // The arena only owns STORAGE. Any objects still live were the callers'
        // responsibility to destroy; we assert to catch leaks in teaching code.
        assert(live_ == 0 && "arena destroyed with live objects (missing destroy)");
        ::operator delete(storage_, std::align_val_t{block_align_});
    }

    // Hand out one raw, correctly-aligned block, or nullptr if exhausted.
    void* allocate() {
        if (!free_list_) return nullptr;   // pool exhausted
        std::byte* block = pop_free();
        ++live_;
        return block;
    }

    // Return a block to the pool. The object in it must already be destroyed.
    void deallocate(void* p) {
        assert(p && "deallocate(nullptr)");
        assert(owns(p) && "pointer not from this arena");
        push_free(static_cast<std::byte*>(p));
        --live_;
    }

    // Construct a T in a fresh block (placement new begins T's lifetime).
    template <typename T, typename... Args>
    T* construct(Args&&... args) {
        assert(sizeof(T) <= block_size_ && "T does not fit in a block");
        assert(alignof(T) <= block_align_ && "T needs stricter alignment");
        void* mem = allocate();
        if (!mem) return nullptr;
        // Placement new: run T's constructor in already-allocated storage.
        return ::new (mem) T(std::forward<Args>(args)...);
    }

    // End T's lifetime, then recycle its storage.
    template <typename T>
    void destroy(T* p) {
        if (!p) return;
        p->~T();              // explicit destructor call ends the lifetime
        deallocate(p);        // storage goes back to the free list
    }

    std::size_t capacity() const { return block_count_; }
    std::size_t live() const { return live_; }
    std::size_t block_size() const { return block_size_; }
    bool owns(const void* p) const {
        auto addr = reinterpret_cast<std::uintptr_t>(p);
        auto lo = reinterpret_cast<std::uintptr_t>(storage_);
        auto hi = lo + block_size_ * block_count_;
        return addr >= lo && addr < hi;
    }

private:
    static std::size_t round_up(std::size_t n, std::size_t a) {
        return (n + a - 1) / a * a;
    }

    void push_free(std::byte* block) {
        // Store the current head pointer inside the block's own storage.
        std::byte* prev_head = free_list_;
        std::memcpy(block, &prev_head, sizeof prev_head);
        free_list_ = block;
    }
    std::byte* pop_free() {
        std::byte* block = free_list_;
        std::byte* next;
        std::memcpy(&next, block, sizeof next);
        free_list_ = next;
        return block;
    }

    std::size_t block_size_;
    std::size_t block_align_;
    std::size_t block_count_;
    std::byte*  storage_;
    std::byte*  free_list_;
    std::size_t live_;
};

// RAII handle: unique ownership of one arena-allocated object, released on
// scope exit. Move-only so exactly one owner runs the destructor.
template <typename T>
class Handle {
public:
    Handle(FixedBlockArena& arena, T* obj) : arena_(&arena), obj_(obj) {}

    Handle(Handle&& other) noexcept : arena_(other.arena_), obj_(other.obj_) {
        other.obj_ = nullptr;
    }
    Handle& operator=(Handle&& other) noexcept {
        if (this != &other) {
            reset();
            arena_ = other.arena_;
            obj_ = other.obj_;
            other.obj_ = nullptr;
        }
        return *this;
    }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;

    ~Handle() { reset(); }

    T* get() const { return obj_; }
    T* operator->() const { return obj_; }
    T& operator*() const { return *obj_; }
    explicit operator bool() const { return obj_ != nullptr; }

private:
    void reset() {
        if (obj_) { arena_->destroy(obj_); obj_ = nullptr; }
    }
    FixedBlockArena* arena_;
    T* obj_;
};

template <typename T, typename... Args>
Handle<T> make_in(FixedBlockArena& arena, Args&&... args) {
    return Handle<T>(arena, arena.construct<T>(std::forward<Args>(args)...));
}

// A non-trivial demo type: owns a std::string and logs its lifetime so we can
// SEE construction / destruction happening inside the arena's storage.
struct Order {
    Order(int id, std::string sym, double px)
        : id_(id), symbol_(std::move(sym)), price_(px) {
        std::cout << "    [Order ctor] #" << id_ << " " << symbol_
                  << " @ " << price_ << '\n';
    }
    ~Order() {
        std::cout << "    [Order dtor] #" << id_ << " " << symbol_ << '\n';
    }
    int id_;
    std::string symbol_;
    double price_;
};

void demo_placement_and_lifetime() {
    std::cout << "Demo: placement-new lifetimes inside arena storage\n";
    FixedBlockArena arena(sizeof(Order), alignof(Order), 4);
    std::cout << "  arena block_size=" << arena.block_size()
              << " capacity=" << arena.capacity() << '\n';

    Order* a = arena.construct<Order>(1, "AAPL", 190.5);
    Order* b = arena.construct<Order>(2, "MSFT", 410.25);
    std::cout << "  live=" << arena.live() << '\n';
    arena.destroy(a);   // ends a's lifetime, recycles the block
    arena.destroy(b);
    std::cout << "  live after destroy=" << arena.live() << '\n';
}

void demo_block_reuse() {
    std::cout << "Demo: freed block is reused (same address handed back)\n";
    FixedBlockArena arena(sizeof(Order), alignof(Order), 2);
    Order* first = arena.construct<Order>(10, "GOOG", 150.0);
    void* first_addr = static_cast<void*>(first);
    arena.destroy(first);                 // block returns to free list (LIFO)
    Order* second = arena.construct<Order>(11, "META", 500.0);
    void* second_addr = static_cast<void*>(second);
    std::cout << "  reused same block? "
              << (first_addr == second_addr ? "yes" : "no") << '\n';
    arena.destroy(second);
}

void demo_alignment_guarantee() {
    std::cout << "Demo: every block honors the requested alignment\n";
    struct alignas(64) Wide { std::uint64_t v[8]; };
    FixedBlockArena arena(sizeof(Wide), alignof(Wide), 3);
    std::vector<Wide*> objs;
    bool all_aligned = true;
    for (int i = 0; i < 3; ++i) {
        Wide* w = arena.construct<Wide>();
        auto addr = reinterpret_cast<std::uintptr_t>(w);
        if (addr % alignof(Wide) != 0) all_aligned = false;
        objs.push_back(w);
    }
    std::cout << "  block_size=" << arena.block_size()
              << " (multiple of " << alignof(Wide) << "), all 64B-aligned? "
              << (all_aligned ? "yes" : "no") << '\n';
    for (Wide* w : objs) arena.destroy(w);
}

void demo_raii_handle() {
    std::cout << "Demo: RAII Handle returns storage automatically\n";
    FixedBlockArena arena(sizeof(Order), alignof(Order), 4);
    {
        auto h = make_in<Order>(arena, 99, "NVDA", 1200.0);
        std::cout << "  handle live=" << arena.live()
                  << " symbol=" << h->symbol_ << '\n';
        auto moved = std::move(h);        // ownership transfers; no double free
        std::cout << "  after move, original empty? " << (!h)
                  << " moved valid? " << bool(moved) << '\n';
    }  // scope exit -> Order destroyed, block recycled
    std::cout << "  live after scope=" << arena.live() << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: Fixed-Size Block Memory Arena (Pool Allocator)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_placement_and_lifetime();
    std::cout << '\n';
    curriculum::demo_block_reuse();
    std::cout << '\n';
    curriculum::demo_alignment_guarantee();
    std::cout << '\n';
    curriculum::demo_raii_handle();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Storage duration (the slab) is decoupled from object lifetime\n";
    std::cout << "     (placement new -> explicit ~T()). This is the arena's whole point.\n";
    std::cout << "  2. Blocks are sized/aligned to the strictest requirement so no\n";
    std::cout << "     object is misaligned; an intrusive free list makes alloc/free O(1).\n";
    std::cout << "  3. Non-trivial types REQUIRE running the destructor before reuse;\n";
    std::cout << "     forgetting it leaks the members (e.g. the std::string buffer).\n";
    std::cout << "  4. Freed blocks are reused (same address), keeping cache lines hot.\n";
    std::cout << "  5. A move-only RAII Handle binds an arena object to scope and\n";
    std::cout << "     guarantees exactly-once destruction, even on early exit.\n";
    std::cout << "  6. HFT: O(1), lock-free-shaped, allocation-free-on-hot-path memory.\n";
    return 0;
}

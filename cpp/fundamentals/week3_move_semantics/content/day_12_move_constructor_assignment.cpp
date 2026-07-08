#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Day 12: Move Constructor and Move Assignment
============================================

A move transfers ownership of an object's resources instead of duplicating
them. For a type that owns a heap buffer, a move is O(1) pointer-stealing where
a copy is O(n) allocate-and-memcpy. On an HFT order-management path that
reshuffles millions of messages, correct move members turn a copy-heavy hot
loop into pointer swaps and eliminate allocator pressure.

This file builds a resource-owning type by hand so the special members are
visible, then contrasts it with the compiler-generated members and the moved-
from state contract.

Topics Covered:
    1. anatomy of a move constructor: steal + null-out the source
    2. anatomy of move assignment: release self, steal, leave source empty
    3. std::move is just a cast to rvalue reference (it moves nothing itself)
    4. the moved-from state: valid but unspecified
    5. the Rule of Five and when the compiler suppresses moves
    6. self-move safety and the swap idiom
    7. why declaring a destructor or copy op disables implicit moves

Expert checkpoints:
    - Explain why the source must be left in a destructible, assignable state.
    - State what std::move actually generates (a static_cast, zero instructions).
    - Identify when the compiler will NOT synthesize a move and force a copy.
    - Justify the noexcept on the move members (previewed; detailed on Day 15).
*/


namespace curriculum {

// A minimal owning buffer that instruments every special member so we can
// watch copies vs moves at runtime.
class Buffer {
public:
    Buffer() : size_(0), data_(nullptr) {
        std::cout << "    [default ctor]\n";
    }

    explicit Buffer(std::size_t n, char fill = 'x')
        : size_(n), data_(new char[n]) {
        for (std::size_t i = 0; i < n; ++i) data_[i] = fill;
        std::cout << "    [sized ctor n=" << n << "]\n";
    }

    // Copy constructor: deep copy -> allocates and duplicates every byte.
    Buffer(const Buffer& other)
        : size_(other.size_), data_(other.size_ ? new char[other.size_] : nullptr) {
        for (std::size_t i = 0; i < size_; ++i) data_[i] = other.data_[i];
        std::cout << "    [COPY ctor  n=" << size_ << " -> allocation]\n";
    }

    // Move constructor: steal the pointer, then null the source so its
    // destructor does not free the buffer we just took. noexcept is essential
    // (Day 15) so containers use it during reallocation.
    Buffer(Buffer&& other) noexcept
        : size_(other.size_), data_(other.data_) {
        other.size_ = 0;
        other.data_ = nullptr;              // source is now valid-but-empty
        std::cout << "    [MOVE ctor  n=" << size_ << " -> pointer steal]\n";
    }

    // Copy assignment via copy-and-swap: strong exception safety, self-safe.
    Buffer& operator=(const Buffer& other) {
        std::cout << "    [COPY assign]\n";
        Buffer tmp(other);                  // do the throwing work on a temp
        swap(*this, tmp);                   // no-throw commit
        return *this;
    }

    // Move assignment: release what we own, take the source's resources,
    // leave the source empty. Self-move must not corrupt (swap handles it).
    Buffer& operator=(Buffer&& other) noexcept {
        std::cout << "    [MOVE assign -> pointer steal]\n";
        if (this != &other) {
            delete[] data_;                 // release our current buffer
            size_ = other.size_;
            data_ = other.data_;
            other.size_ = 0;
            other.data_ = nullptr;
        }
        return *this;
    }

    ~Buffer() { delete[] data_; }

    std::size_t size() const { return size_; }

    friend void swap(Buffer& a, Buffer& b) noexcept {
        using std::swap;
        swap(a.size_, b.size_);
        swap(a.data_, b.data_);
    }

private:
    std::size_t size_;
    char* data_;
};

void demo_move_vs_copy() {
    std::cout << "Demo: copy allocates, move steals\n";
    Buffer a(8);
    std::cout << "  copy-construct b from a:\n";
    Buffer b(a);                        // COPY ctor
    std::cout << "  move-construct c from a:\n";
    Buffer c(std::move(a));             // MOVE ctor; a is now empty
    std::cout << "  a.size()=" << a.size() << " (moved-from, valid+empty)"
              << " b.size()=" << b.size() << " c.size()=" << c.size() << '\n';
}

void demo_move_is_a_cast() {
    std::cout << "Demo: std::move only casts; it performs no work by itself\n";
    Buffer a(4);
    Buffer&& r = std::move(a);          // no move happens here: just a cast/binding
    std::cout << "  after std::move+bind, a.size()=" << a.size()
              << " (still owns its buffer; nothing moved yet)\n";
    Buffer b(std::move(r));             // the MOVE ctor is what actually steals
    std::cout << "  after real move, a.size()=" << a.size()
              << " b.size()=" << b.size() << '\n';
}

void demo_move_assignment() {
    std::cout << "Demo: move assignment releases target then steals source\n";
    Buffer a(6), b(3);
    b = std::move(a);                   // b frees its 3, takes a's 6
    std::cout << "  a.size()=" << a.size() << " b.size()=" << b.size() << '\n';
}

// Rule of Five demonstration: a type that declares a destructor gets NO
// implicit move members, so every "move" silently degrades to a copy.
class LegacyOwner {
public:
    explicit LegacyOwner(std::size_t n) : p_(new int[n]) {}
    LegacyOwner(const LegacyOwner&) { std::cout << "    [Legacy COPY]\n"; }
    LegacyOwner& operator=(const LegacyOwner&) { std::cout << "    [Legacy COPY assign]\n"; return *this; }
    ~LegacyOwner() { delete[] p_; }     // user destructor => implicit moves suppressed
private:
    int* p_ = nullptr;   // safe default: the copy ctor below doesn't set it,
                         // and ~LegacyOwner does delete[] p_ (delete[] nullptr is a no-op)
};

void demo_suppressed_moves() {
    std::cout << "Demo: a user destructor suppresses implicit move members\n";
    LegacyOwner a(4);
    std::cout << "  'moving' a legacy type actually copies:\n";
    LegacyOwner b(std::move(a));        // no move ctor exists -> COPY ctor runs
    (void)b;
    std::cout << "  fix: declare move members (=default or by hand) explicitly\n";
}

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) std::cout << "  - " << topic << '\n';
    std::cout << '\n';
}

void print_takeaways() {
    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  - A move steals the source's resources and leaves it"
                 " valid-but-unspecified (here: empty), so its destructor is safe.\n";
    std::cout << "  - std::move is a static_cast to T&&; it emits no instructions."
                 " The move ctor/assign is what actually transfers ownership.\n";
    std::cout << "  - Declaring a destructor or any copy op suppresses the implicit"
                 " move members; then 'moves' silently become copies.\n";
    std::cout << "  - Prefer copy-and-swap for the copy assignment and mark the move"
                 " members noexcept so containers can use them.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 12: Move Constructor and Move Assignment\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "move constructor: steal + null-out source",
        "move assignment: release, steal, empty source",
        "std::move is a cast, not an operation",
        "moved-from state: valid but unspecified",
        "Rule of Five and suppressed implicit moves",
        "copy-and-swap and self-move safety"
    });
    curriculum::demo_move_vs_copy();
    curriculum::demo_move_is_a_cast();
    curriculum::demo_move_assignment();
    curriculum::demo_suppressed_moves();
    curriculum::print_takeaways();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Move constructor — when it is generated and how to leave
//   the source valid-but-unspecified
//   https://en.cppreference.com/w/cpp/language/move_constructor
// - cppreference: Move assignment operator — releasing the existing resource
//   and self-assignment safety
//   https://en.cppreference.com/w/cpp/language/move_assignment
// - cppreference: std::move — an unconditional cast to an rvalue that enables
//   a move
//   https://en.cppreference.com/w/cpp/utility/move
// - Scott Meyers, Effective Modern C++, Item 23 — understand std::move and
//   std::forward (std::move is a cast, it moves nothing by itself)
// =============================================================================

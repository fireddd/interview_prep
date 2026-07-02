#include <cassert>
#include <cstdio>
#include <cstddef>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 38: noexcept and Move Operations
===============================================

Problem:
    Implement a `Buffer` that owns a heap array (a std::vector<int> member for
    simplicity) and give it a MOVE constructor and MOVE assignment that are
    correctly marked `noexcept`. The move must steal the vector (nothrow) and
    increment the static `moves_` counter; the copy operations increment
    `copies_`.

    Requirements:
      - Buffer(Buffer&&) noexcept          : steal data_, ++moves_
      - Buffer& operator=(Buffer&&) noexcept: steal data_, ++moves_
      - is_nothrow_move_constructible_v<Buffer> must be true
    Because the move is noexcept, std::vector<Buffer> will MOVE (not COPY) its
    elements when it reallocates during growth -- the tests verify moves>0 and
    copies==0 after forcing reallocations.

    Fill in the TODO(you) bodies so the tests below pass.

Quiz:
Q1: Why should a move constructor be noexcept?
A1: so std::vector (and other containers) MOVE elements on reallocation instead
    of COPYING them, keeping the strong guarantee.

Q2: What does the noexcept operator do?
A2: it is a compile-time query -- noexcept(expr) is true iff expr is proven
    non-throwing; it does not evaluate expr.

Q3: What happens if an exception escapes a noexcept function?
A3: std::terminate is called immediately -- no further unwinding, no catch.

Q4: How does `= default` decide whether a move is noexcept?
A4: the defaulted move is noexcept iff every member's corresponding move is
    noexcept.
*/


namespace curriculum {

class Buffer {
    std::vector<int> data_;
    static inline int moves_ = 0;
    static inline int copies_ = 0;
public:
    explicit Buffer(std::size_t n) : data_(n, 0) {}

    Buffer(const Buffer& o) : data_(o.data_) { ++copies_; }

    // TODO(you): make this a noexcept move ctor that steals o.data_ and ++moves_.
    Buffer(Buffer&& o) : data_() { (void)o; }

    Buffer& operator=(const Buffer& o) { data_ = o.data_; ++copies_; return *this; }

    // TODO(you): make this a noexcept move assignment that steals o.data_ and ++moves_.
    Buffer& operator=(Buffer&& o) { (void)o; return *this; }

    std::size_t size() const noexcept { return data_.size(); }
    static int moves() { return moves_; }
    static int copies() { return copies_; }
    static void reset() { moves_ = copies_ = 0; }
};

}  // namespace curriculum


static void tests() {
    using curriculum::Buffer;

    // The move must be provably noexcept (runtime-checked so this file still
    // COMPILES with the shipped stub; it FAILS here until the stub is fixed).
    assert(std::is_nothrow_move_constructible_v<Buffer>);
    assert(std::is_nothrow_move_assignable_v<Buffer>);

    // Force reallocations: with a noexcept move, vector MOVES existing elements.
    Buffer::reset();
    std::vector<Buffer> book;
    book.reserve(1);
    book.emplace_back(4);
    book.emplace_back(4);   // reallocation -> should MOVE the first element
    book.emplace_back(4);   // reallocation -> should MOVE existing elements
    assert(Buffer::moves() > 0);
    assert(Buffer::copies() == 0);

    // Direct move assignment increments the move counter.
    Buffer::reset();
    Buffer x(2), y(3);
    x = std::move(y);
    assert(Buffer::moves() == 1);
    assert(Buffer::copies() == 0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <cassert>
#include <cstdio>
#include <cstddef>
#include <type_traits>
#include <utility>
#include <vector>

/*
Solution - Day 38: noexcept and Move Operations
===============================================
The move ctor / move assignment steal the vector (whose own move is noexcept)
and are marked noexcept, so std::vector<Buffer> moves rather than copies on
reallocation.
*/


namespace curriculum {

class Buffer {
    std::vector<int> data_;
    static inline int moves_ = 0;
    static inline int copies_ = 0;
public:
    explicit Buffer(std::size_t n) : data_(n, 0) {}

    Buffer(const Buffer& o) : data_(o.data_) { ++copies_; }

    Buffer(Buffer&& o) noexcept : data_(std::move(o.data_)) { ++moves_; }

    Buffer& operator=(const Buffer& o) { data_ = o.data_; ++copies_; return *this; }

    Buffer& operator=(Buffer&& o) noexcept { data_ = std::move(o.data_); ++moves_; return *this; }

    std::size_t size() const noexcept { return data_.size(); }
    static int moves() { return moves_; }
    static int copies() { return copies_; }
    static void reset() { moves_ = copies_ = 0; }
};

}  // namespace curriculum


static void tests() {
    using curriculum::Buffer;

    // The move must be provably noexcept.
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

#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 38: noexcept and Move Operations
===============================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Problem:
    Implement a `Buffer` that owns a heap array (via a vector member for
    simplicity) and give it a MOVE constructor and MOVE assignment that are
    correctly marked `noexcept`. Prove with type traits that the move is
    noexcept, and observe that std::vector<Buffer> uses the move (not a copy)
    when it reallocates during growth.

Quiz:
Q1: Why should a move constructor be noexcept?
A1: so std::vector (and other containers) will MOVE elements on reallocation
    instead of COPYING them to preserve the strong guarantee

Q2: What does the noexcept operator do?
A2: a compile-time query -- noexcept(expr) is true if expr is proven non-throwing;
    it does not evaluate expr

Q3: What happens if an exception escapes a noexcept function?
A3: std::terminate is called immediately; no further unwinding, no catch

Q4: How does `= default` decide whether a move is noexcept?
A4: it is noexcept iff every member's corresponding move is noexcept
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

class Buffer {
    std::vector<int> data_;
    static inline int moves_ = 0;
    static inline int copies_ = 0;
public:
    explicit Buffer(std::size_t n) : data_(n, 0) {}

    Buffer(const Buffer& o) : data_(o.data_) { ++copies_; }

    // noexcept move: steals the vector (which itself moves in noexcept).
    Buffer(Buffer&& o) noexcept : data_(std::move(o.data_)) { ++moves_; }

    Buffer& operator=(const Buffer& o) { data_ = o.data_; ++copies_; return *this; }
    Buffer& operator=(Buffer&& o) noexcept { data_ = std::move(o.data_); ++moves_; return *this; }

    std::size_t size() const noexcept { return data_.size(); }
    static int moves() { return moves_; }
    static int copies() { return copies_; }
    static void reset() { moves_ = copies_ = 0; }
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 38: noexcept and Moves\n";
    std::cout << "  - Give Buffer a noexcept move ctor and move assignment.\n";
    std::cout << "  - Use is_nothrow_move_constructible to prove it.\n";
    std::cout << "  - Remove the noexcept and watch vector growth switch to COPY.\n";
}

void solution_demo() {
    using curriculum::Buffer;

    // Prove the move is noexcept at compile time.
    std::cout << "  is_nothrow_move_constructible<Buffer>="
              << std::is_nothrow_move_constructible_v<Buffer> << '\n';

    // Growth path: reserve 1, then push past it to force a reallocation. With a
    // noexcept move, vector MOVES the existing element instead of copying it.
    Buffer::reset();
    std::vector<Buffer> book;
    book.reserve(1);
    book.emplace_back(4);
    book.emplace_back(4);   // reallocation -> should MOVE the first element
    book.emplace_back(4);   // reallocation -> should MOVE existing elements
    std::cout << "  after growth: moves=" << Buffer::moves()
              << " copies=" << Buffer::copies()
              << " (moves>0, copies==0 confirms noexcept move was used)\n";
}

int main() {
    curriculum::print_topics({
        "noexcept as a typed promise",
        "noexcept operator for compile-time queries",
        "vector reallocation moves only if move is noexcept",
        "std::terminate on a broken noexcept promise"
    });
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}

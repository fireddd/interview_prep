#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 15: Move-Only Types and noexcept Moves
=====================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: How do you make a type move-only?
A1: delete the copy constructor and copy assignment; define (or default) the
    move constructor and move assignment

Q2: What rule does std::vector use to choose move vs copy on reallocation?
A2: std::move_if_noexcept -- it moves elements if the move ctor is noexcept (or
    if no copy ctor exists), otherwise it copies to keep the strong guarantee

Q3: What is the performance cost of forgetting noexcept on a move ctor?
A3: vector growth silently copies every element instead of moving, turning O(1)
    relocations into O(n) allocations+copies on the hot path
*/


namespace curriculum {

// Move-only unique-ownership type.
class Token {
public:
    explicit Token(int id) : id_(id) {}
    Token(const Token&) = delete;
    Token& operator=(const Token&) = delete;
    Token(Token&& o) noexcept : id_(o.id_) { o.id_ = -1; }
    Token& operator=(Token&& o) noexcept { if (this != &o) { id_ = o.id_; o.id_ = -1; } return *this; }
    int id() const { return id_; }
private:
    int id_;
};

void solution_demo() {
    std::cout << "Reference solution: move-only type in a vector\n";
    std::vector<Token> v;
    v.reserve(2);
    v.emplace_back(1);
    v.push_back(Token(2));               // moved in
    std::cout << "  v[0].id()=" << v[0].id() << " v[1].id()=" << v[1].id() << '\n';
    static_assert(!std::is_copy_constructible_v<Token>);
    static_assert(std::is_nothrow_move_constructible_v<Token>);
    std::cout << "  Token is move-only and nothrow-movable (static_asserts passed)\n";
}

}  // namespace curriculum


// TODO: make Session move-only AND nothrow-movable so it can live in a vector
// and be relocated by moves. Delete copies; define noexcept moves. The two
// static_asserts in todo_practice() must pass.
namespace practice {

class Session {
public:
    explicit Session(int fd) : fd_(fd) {}

    // TODO: delete copy operations.
    Session(const Session&) = delete;
    Session& operator=(const Session&) = delete;

    // TODO: define noexcept move operations that transfer fd_ and invalidate src.
    Session(Session&& o) noexcept : fd_(o.fd_) { o.fd_ = -1; }
    Session& operator=(Session&& o) noexcept {
        if (this != &o) { fd_ = o.fd_; o.fd_ = -1; }
        return *this;
    }

    int fd() const { return fd_; }

private:
    int fd_;
};

}  // namespace practice


void todo_practice() {
    std::cout << "TODO practice for Day 15: Move-Only Types and noexcept Moves\n";
    static_assert(!std::is_copy_constructible_v<practice::Session>,
                  "Session must be move-only (copy deleted)");
    static_assert(std::is_nothrow_move_constructible_v<practice::Session>,
                  "Session move ctor must be noexcept for cheap vector growth");

    std::vector<practice::Session> v;
    v.reserve(1);
    for (int i = 0; i < 4; ++i) v.emplace_back(i);   // relocations via moves
    std::cout << "  stored " << v.size() << " sessions; last fd=" << v.back().fd() << '\n';
    std::cout << "  - Remove noexcept from the move ctor and note the assert fail\n";
    std::cout << "    (and that vector would then copy on growth).\n";
}


int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_demo();
    return 0;
}

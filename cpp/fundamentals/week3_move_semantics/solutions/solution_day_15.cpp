#include <cassert>
#include <cstdio>
#include <type_traits>
#include <utility>
#include <vector>

/*
Solution - Day 15: Move-Only Types and noexcept Moves
=====================================================

Quiz:
Q1: How do you make a type move-only?
A1: delete the copy constructor and copy assignment; define (or default) the
    move constructor and move assignment.

Q2: What rule does std::vector use to choose move vs copy on reallocation?
A2: std::move_if_noexcept -- it moves elements if the move ctor is noexcept (or
    if no copy ctor exists), otherwise it copies to keep the strong guarantee.

Q3: What is the performance cost of forgetting noexcept on a move ctor?
A3: vector growth silently copies every element instead of moving, turning O(1)
    relocations into O(n) allocations+copies on the hot path.
*/


namespace practice {

class Session {
public:
    explicit Session(int fd) : fd_(fd) {}

    Session(const Session&) = delete;
    Session& operator=(const Session&) = delete;

    Session(Session&& o) noexcept : fd_(o.fd_) { o.fd_ = -1; }
    Session& operator=(Session&& o) noexcept {
        if (this != &o) { fd_ = o.fd_; o.fd_ = -1; }
        return *this;
    }

    int fd() const { return fd_; }

private:
    int fd_ = -1;
};

}  // namespace practice


static void tests() {
    using practice::Session;

    assert(!std::is_copy_constructible_v<Session>);
    assert(!std::is_copy_assignable_v<Session>);
    assert(std::is_move_constructible_v<Session>);
    assert(std::is_nothrow_move_constructible_v<Session>);
    assert(std::is_nothrow_move_assignable_v<Session>);

    Session s(7);
    Session t(std::move(s));
    assert(t.fd() == 7);
    assert(s.fd() == -1);

    Session u(1);
    u = std::move(t);
    assert(u.fd() == 7);
    assert(t.fd() == -1);

    std::vector<Session> v;
    v.reserve(1);
    for (int i = 0; i < 4; ++i) v.emplace_back(i);
    assert(v.size() == 4);
    assert(v.back().fd() == 3);
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

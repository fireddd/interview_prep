#include <cassert>
#include <cstdio>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 15: Move-Only Types and noexcept Moves
=====================================================

Task:
    Turn Session into a move-only, nothrow-movable handle so it can live in a
    std::vector and be relocated by moves:
      * delete the copy constructor and copy assignment,
      * define noexcept move constructor and move assignment that transfer fd_
        and set the moved-from fd_ to -1.
    The compiler-supplied members left by the stub keep Session copyable and do
    not invalidate the source, so tests() aborts until you fix it.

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

    // TODO(you): make Session move-only -- delete the copy operations:
    //     Session(const Session&) = delete;
    //     Session& operator=(const Session&) = delete;

    // TODO(you): define noexcept move operations that transfer fd_ and set the
    // moved-from fd_ to -1. Until then, the implicit copy/move members leave
    // Session copyable and do NOT invalidate the source -- tests() will abort.

    int fd() const { return fd_; }

private:
    int fd_ = -1;
};

}  // namespace practice


static void tests() {
    using practice::Session;

    // Move-only and nothrow-movable so vector relocates via moves.
    assert(!std::is_copy_constructible_v<Session>);   // fails: stub is copyable
    assert(!std::is_copy_assignable_v<Session>);
    assert(std::is_move_constructible_v<Session>);
    assert(std::is_nothrow_move_constructible_v<Session>);
    assert(std::is_nothrow_move_assignable_v<Session>);

    // Move construction transfers the handle and invalidates the source.
    Session s(7);
    Session t(std::move(s));
    assert(t.fd() == 7);
    assert(s.fd() == -1);      // fails: stub leaves the source unchanged

    // Move assignment likewise.
    Session u(1);
    u = std::move(t);
    assert(u.fd() == 7);
    assert(t.fd() == -1);

    // Lives in a vector; relocations on growth must preserve values.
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

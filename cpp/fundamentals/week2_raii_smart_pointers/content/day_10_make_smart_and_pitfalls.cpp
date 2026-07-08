#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
Day 10: make_unique / make_shared, enable_shared_from_this, Aliasing, Pitfalls
==============================================================================

The factory functions std::make_unique and std::make_shared are the preferred
way to create smart pointers: exception-safe, DRY (no repeated type), and for
make_shared a single allocation for object + control block. This day also covers
enable_shared_from_this (safely handing out shared_ptrs to *this), the aliasing
constructor (share ownership of one object while pointing at a subobject), and
the classic pitfalls that fail interviews.

Topics Covered:
    1. make_unique / make_shared: why prefer them over new
    2. make_shared's single allocation (and the weak_ptr memory-retention caveat)
    3. Exception safety: why f(shared_ptr(new T), g()) can leak
    4. enable_shared_from_this and the double-ownership trap
    5. The aliasing constructor: shared owner + pointer to a member
    6. Pitfalls: two control blocks from one raw pointer, arrays, self-owning cycles

Expert checkpoints:
    - Identify the invariant broken when a raw pointer is wrapped by two separate
      shared_ptrs (two control blocks => double free).
    - Explain why make_shared co-locates object + control block and how that keeps
      the object's memory alive as long as any weak_ptr survives.
    - State the failure mode of calling shared_from_this() before any shared_ptr
      owns the object (throws std::bad_weak_ptr / UB pre-C++17).
    - HFT angle: make_shared's single allocation halves allocator traffic on the
      cold path; on the hot path prefer make_unique or arena/pool allocation.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

struct Trade {
    int id;
    double qty;
    explicit Trade(int i, double q) : id(i), qty(q) {}
};

void demo_make_functions() {
    std::cout << "Demo: make_unique / make_shared over raw new\n";
    auto u = std::make_unique<Trade>(1, 100.0);        // no explicit new, exception-safe
    auto s = std::make_shared<Trade>(2, 200.0);        // one allocation: object+ctrl block
    std::cout << "  unique Trade#" << u->id << ", shared Trade#" << s->id
              << " use_count=" << s.use_count() << '\n';
    std::cout << "  make_shared co-locates object + control block => 1 alloc, better locality\n";
    std::cout << "  caveat: that memory is freed only when BOTH strong AND weak counts hit 0\n";
}

// Exception-safety pitfall (pre-C++17 evaluation-order hazard). With make_*, the
// object is fully owned before any other argument evaluates, so nothing leaks.
void sink(std::shared_ptr<Trade> a, int b) {
    std::cout << "  sink got Trade#" << a->id << " and b=" << b << '\n';
}
int may_throw() { return 7; }

void demo_exception_safety() {
    std::cout << "Demo: make_shared avoids the argument-evaluation leak\n";
    // BAD (historically): sink(std::shared_ptr<Trade>(new Trade(3,3)), may_throw());
    //   new Trade may run, then may_throw() throws before the shared_ptr adopts it => leak.
    sink(std::make_shared<Trade>(3, 3.0), may_throw());  // GOOD: no raw owning temporary
    std::cout << "  using make_shared, the object is owned before other args evaluate\n";
}

// enable_shared_from_this: safely obtain a shared_ptr to *this from a member.
struct Session : std::enable_shared_from_this<Session> {
    std::string name;
    explicit Session(std::string n) : name(std::move(n)) {}
    std::shared_ptr<Session> self() { return shared_from_this(); }
};

void demo_shared_from_this() {
    std::cout << "Demo: enable_shared_from_this hands out shared_ptr to *this\n";
    auto s = std::make_shared<Session>("md-session");
    std::shared_ptr<Session> also = s->self();  // shares the SAME control block
    std::cout << "  use_count via shared_from_this = " << s.use_count()
              << " (both point at one control block)\n";

    // Trap: calling shared_from_this() on a stack/never-shared object throws.
    try {
        Session stack_session("oops");
        (void)stack_session.self();  // no shared_ptr owns it -> bad_weak_ptr
    } catch (const std::bad_weak_ptr&) {
        std::cout << "  caught std::bad_weak_ptr: shared_from_this needs an owning shared_ptr\n";
    }
}

// Aliasing constructor: keep a Composite alive while handing out a pointer to
// one of its members. The returned shared_ptr shares the parent's ownership but
// points at the subobject.
struct Composite {
    Trade a{10, 1.0};
    Trade b{11, 2.0};
};

void demo_aliasing_ctor() {
    std::cout << "Demo: aliasing constructor shares owner, points at a subobject\n";
    auto whole = std::make_shared<Composite>();
    std::shared_ptr<Trade> member(whole, &whole->b);  // aliasing ctor
    std::cout << "  member->id=" << member->id
              << " use_count=" << whole.use_count()
              << " (member shares Composite's lifetime)\n";
    whole.reset();  // Composite stays alive: 'member' still shares ownership
    std::cout << "  after whole.reset(): member still valid, id=" << member->id << '\n';
}

// Pitfall: wrapping ONE raw pointer in TWO independent shared_ptrs creates two
// control blocks and a double free. Never do this; use make_shared or move.
void demo_two_control_blocks() {
    std::cout << "Demo: the double-control-block pitfall (explained, not executed)\n";
    std::cout << "  Trade* raw = new Trade(9, 9.0);\n";
    std::cout << "  shared_ptr<Trade> p1(raw);  // control block #1, count 1\n";
    std::cout << "  shared_ptr<Trade> p2(raw);  // control block #2, count 1  <-- BUG\n";
    std::cout << "  => each thinks it is sole owner => DOUBLE FREE on scope exit.\n";
    std::cout << "  Fix: create once via make_shared and COPY the shared_ptr, never the raw ptr.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 10: make_unique/make_shared, enable_shared_from_this, aliasing\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "make_unique / make_shared over new",
        "make_shared single allocation + weak-retention caveat",
        "exception safety of factory functions",
        "enable_shared_from_this and bad_weak_ptr",
        "the aliasing constructor",
        "double-control-block and other pitfalls"
    });
    curriculum::demo_make_functions();
    curriculum::demo_exception_safety();
    curriculum::demo_shared_from_this();
    curriculum::demo_aliasing_ctor();
    curriculum::demo_two_control_blocks();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Prefer make_unique/make_shared: they are exception-safe, avoid naked\n"
                 "     new, and make_shared uses a single allocation for object + control block.\n";
    std::cout << "  2. That co-location means a lingering weak_ptr keeps the object's STORAGE\n"
                 "     alive (not the object) until the weak count also drops to zero.\n";
    std::cout << "  3. shared_from_this() requires the object to already be owned by a\n"
                 "     shared_ptr, else it throws std::bad_weak_ptr.\n";
    std::cout << "  4. The aliasing constructor shares one object's lifetime while pointing\n"
                 "     at a subobject -- handy for exposing members without extra allocations.\n";
    std::cout << "  5. Never wrap one raw pointer in two shared_ptrs: two control blocks mean\n"
                 "     a double free. Own once, then copy the shared_ptr.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::make_unique — exception-safe unique_ptr construction
//   https://en.cppreference.com/w/cpp/memory/unique_ptr/make_unique
// - cppreference: std::make_shared — single-allocation shared_ptr creation
//   and its control-block trade-offs
//   https://en.cppreference.com/w/cpp/memory/shared_ptr/make_shared
// - Scott Meyers, Effective Modern C++, Item 21 — prefer make_unique and
//   make_shared to direct use of new
// =============================================================================

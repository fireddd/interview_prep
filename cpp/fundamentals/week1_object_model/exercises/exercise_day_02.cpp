#include <cassert>
#include <cstdio>
#include <stdexcept>
#include <utility>
#include <vector>

/*
Exercise - Day 2: Object Lifetime and Storage Duration
======================================================

Problem:
    Build a ScopeGuard (a.k.a. "finally") using RAII so a cleanup action runs
    exactly once when its scope exits -- on the normal path OR via an exception.
    Then prove destruction order is LIFO.

    1. Implement ScopeGuard that stores a callable and invokes it in its
       destructor, unless dismiss() was called. Make it move-only so ownership
       of the action is unique (no double-run): the move constructor must DISARM
       the source so the action runs exactly once.
    2. It must guarantee the action still runs even when protected code throws.
    3. Constructing three tracers in one scope must destruct them 3, 2, 1.

    Fill in every TODO(you) below until tests() passes.

Quiz:
Q1: Why does RAII give you exception safety "for free"?
A1: stack unwinding runs destructors of fully-constructed automatic objects,
    so the guard's cleanup executes on the exceptional path too

Q2: In what order are automatic objects in a scope destroyed?
A2: reverse order of construction (last constructed is destroyed first)

Q3: Why make ScopeGuard move-only (delete copy)?
A3: copying would let two guards own the same action and run it twice
*/


namespace curriculum {

template <typename Fn>
class ScopeGuard {
public:
    explicit ScopeGuard(Fn fn) : fn_(std::move(fn)), active_(true) {}

    // Move-only: transfer the responsibility, disarm the source.
    ScopeGuard(ScopeGuard&& other) noexcept
        : fn_(std::move(other.fn_)), active_(other.active_) {
        (void)other;
        // TODO(you): disarm `other` so only one guard owns the action.
    }
    ScopeGuard(const ScopeGuard&) = delete;
    ScopeGuard& operator=(const ScopeGuard&) = delete;

    void dismiss() {
        // TODO(you): cancel the pending cleanup.
    }

    ~ScopeGuard() {
        // TODO(you): if still armed, run the action exactly once.
    }

private:
    Fn fn_;
    bool active_;
};

template <typename Fn>
ScopeGuard<Fn> make_guard(Fn fn) { return ScopeGuard<Fn>(std::move(fn)); }

struct Tracer {
    Tracer(int id, std::vector<int>& log) : id_(id), log_(log) {}
    ~Tracer() { log_.push_back(id_); }
    int id_;
    std::vector<int>& log_;
};

}  // namespace curriculum


static void tests() {
    using curriculum::make_guard;
    using curriculum::Tracer;

    // 1. cleanup runs on normal scope exit
    int runs = 0;
    { auto g = make_guard([&] { ++runs; }); }
    assert(runs == 1);

    // 2. dismiss() cancels the cleanup
    runs = 0;
    {
        auto g = make_guard([&] { ++runs; });
        g.dismiss();
    }
    assert(runs == 0);

    // 3. cleanup runs on the exceptional path too
    runs = 0;
    try {
        auto g = make_guard([&] { ++runs; });
        throw std::runtime_error("boom");
    } catch (const std::exception&) {
    }
    assert(runs == 1);

    // 4. move-only: moving transfers ownership -> action runs EXACTLY once
    runs = 0;
    {
        auto g1 = make_guard([&] { ++runs; });
        auto g2 = std::move(g1);  // g1 must be disarmed, g2 armed
        (void)g2;
    }
    assert(runs == 1);  // not 0 (lost) and not 2 (double-run)

    // 5. LIFO destruction order: last constructed is destroyed first
    std::vector<int> order;
    {
        Tracer a(1, order);
        Tracer b(2, order);
        Tracer c(3, order);
        (void)a; (void)b; (void)c;
    }
    assert((order == std::vector<int>{3, 2, 1}));
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

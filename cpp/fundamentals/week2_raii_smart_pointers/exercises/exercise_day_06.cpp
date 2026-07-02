#include <cassert>
#include <cstdio>
#include <stdexcept>
#include <utility>

/*
Exercise - Day 6: The RAII Principle and Destructors
====================================================

Instructions:
    1. Read the quiz answers.
    2. Implement the ScopeGuard destructor so it runs the cleanup action exactly
       once, on every scope-exit path, unless it was dismissed or moved-from.
    3. Do NOT peek at solutions/solution_day_06.cpp until tests() passes.
    4. Compile: clang++ -std=c++20 -Wall -Wextra exercise_day_06.cpp && ./a.out

Problem:
    Implement a general-purpose ScopeGuard: a move-only RAII type that runs a
    user-supplied cleanup callable in its destructor unless it has been
    dismiss()-ed. This is the building block behind "do X, and undo it on any
    exit path unless we committed". Prove it runs on normal exit AND on an
    exception unwind, and that dismiss() cancels the action.

Quiz:
Q1: On what paths does a stack object's destructor run?
A1: Every path that leaves the scope: normal fall-through, return, break, and
    exception unwinding (as long as construction completed).

Q2: Why must a destructor not throw?
A2: If it throws during stack unwinding caused by another exception, the runtime
    calls std::terminate. Destructors should be noexcept and swallow/log errors.

Q3: Why is a ScopeGuard move-only, not copyable?
A3: The cleanup action must run exactly once; copying would run it twice (double
    release). Move transfers the responsibility and disarms the source.
*/


namespace curriculum {

// A move-only RAII guard that runs 'action_' on destruction unless dismissed.
template <typename F>
class ScopeGuard {
public:
    explicit ScopeGuard(F action) : action_(std::move(action)), active_(true) {}

    ~ScopeGuard() {
        // TODO(you): if the guard is still active_, run action_() exactly once.
        // Must never let an exception escape the destructor.
    }

    // Move transfers ownership of the action and disarms the source.
    ScopeGuard(ScopeGuard&& other) noexcept
        : action_(std::move(other.action_)), active_(other.active_) {
        other.active_ = false;
    }
    ScopeGuard(const ScopeGuard&) = delete;
    ScopeGuard& operator=(const ScopeGuard&) = delete;
    ScopeGuard& operator=(ScopeGuard&&) = delete;

    void dismiss() noexcept { active_ = false; }

private:
    F action_;
    bool active_;
};

template <typename F>
ScopeGuard<F> make_guard(F f) {
    return ScopeGuard<F>(std::move(f));
}

}  // namespace curriculum


// Observable state: how many times a cleanup action has fired.
static int g_cleanups = 0;

static void tests() {
    using curriculum::make_guard;

    // Case 1: guard fires exactly once on normal scope exit.
    g_cleanups = 0;
    {
        auto g = make_guard([] { ++g_cleanups; });
        (void)g;
    }
    assert(g_cleanups == 1);

    // Case 2: guard fires during exception unwinding.
    g_cleanups = 0;
    try {
        auto g = make_guard([] { ++g_cleanups; });
        (void)g;
        throw std::runtime_error("boom");
    } catch (const std::exception&) {
        // swallowed
    }
    assert(g_cleanups == 1);

    // Case 3: dismiss() cancels the action (the commit path).
    g_cleanups = 0;
    {
        auto g = make_guard([] { ++g_cleanups; });
        g.dismiss();
    }
    assert(g_cleanups == 0);

    // Case 4: moving disarms the source so the action runs exactly once.
    g_cleanups = 0;
    {
        auto g = make_guard([] { ++g_cleanups; });
        auto g2 = std::move(g);  // g is disarmed, g2 owns the action
        (void)g2;
    }
    assert(g_cleanups == 1);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 6: The RAII Principle and Destructors
====================================================

Instructions:
    1. Read the quiz answers, then implement the TODO in a ScopeGuard.
    2. Fill in the TODO block before looking at solution_demo().
    3. Compile: g++ -std=c++20 -pthread exercise_day_06.cpp && ./a.out

Problem:
    Implement a general-purpose ScopeGuard: a move-only RAII type that runs a
    user-supplied cleanup callable in its destructor unless it has been
    dismiss()-ed. This is the building block behind "do X, and undo it on any
    exit path unless we committed". Prove it runs on normal exit AND on an
    exception unwind, and that dismiss() cancels the action.

Quiz:
Q1: On what paths does a stack object's destructor run?
A1: every path that leaves the scope: normal fall-through, return, break, and
    exception unwinding (as long as construction completed).

Q2: Why must a destructor not throw?
A2: if it throws during stack unwinding caused by another exception, the runtime
    calls std::terminate. Destructors should be noexcept and swallow/log errors.

Q3: Why is a ScopeGuard move-only, not copyable?
A3: the cleanup action must run exactly once; copying would run it twice (double
    release). Move transfers the responsibility and disarms the source.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// A move-only RAII guard that runs 'action_' on destruction unless dismissed.
template <typename F>
class ScopeGuard {
public:
    explicit ScopeGuard(F action) : action_(std::move(action)), active_(true) {}

    ~ScopeGuard() {
        // TODO: if still active_, run action_(). Never let it throw out of here.
        if (active_) action_();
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


void todo_practice() {
    std::cout << "TODO practice for Day 6: RAII and Destructors\n";
    std::cout << "  - Implement ScopeGuard's destructor to run the action once.\n";
    std::cout << "  - Show it fires on normal exit and on exception unwind.\n";
    std::cout << "  - Show dismiss() cancels the action (the commit case).\n";
}

void solution_demo() {
    using curriculum::make_guard;

    std::cout << "Case 1: guard fires on normal scope exit\n";
    {
        auto g = make_guard([] { std::cout << "  cleanup ran (normal exit)\n"; });
    }

    std::cout << "Case 2: guard fires during exception unwinding\n";
    try {
        auto g = make_guard([] { std::cout << "  cleanup ran (exception unwind)\n"; });
        throw std::runtime_error("boom");
    } catch (const std::exception& e) {
        std::cout << "  caught: " << e.what() << '\n';
    }

    std::cout << "Case 3: dismiss() cancels the action (commit path)\n";
    {
        auto g = make_guard([] { std::cout << "  THIS SHOULD NOT PRINT\n"; });
        g.dismiss();
        std::cout << "  work committed; guard dismissed\n";
    }
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}

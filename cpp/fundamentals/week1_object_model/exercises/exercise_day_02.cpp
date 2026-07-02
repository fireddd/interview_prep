#include <iostream>
#include <stdexcept>
#include <string>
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
       of the action is unique (no double-run).
    2. Use it to guarantee a "release" happens even when the protected code
       throws.
    3. Construct three tracers in one scope and confirm they destruct 3, 2, 1.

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
        other.active_ = false;
    }
    ScopeGuard(const ScopeGuard&) = delete;
    ScopeGuard& operator=(const ScopeGuard&) = delete;

    void dismiss() { active_ = false; }   // cancel the cleanup

    ~ScopeGuard() { if (active_) fn_(); } // run exactly once at scope exit

private:
    Fn fn_;
    bool active_;
};

template <typename Fn>
ScopeGuard<Fn> make_guard(Fn fn) { return ScopeGuard<Fn>(std::move(fn)); }

struct Tracer {
    explicit Tracer(int id) : id_(id) { std::cout << "    construct #" << id_ << '\n'; }
    ~Tracer() { std::cout << "    destroy   #" << id_ << '\n'; }
    int id_;
};

void protected_operation(bool should_throw) {
    bool released = false;
    auto guard = make_guard([&] {
        released = true;
        std::cout << "    [guard] release ran (exception-safe)\n";
    });
    std::cout << "  doing work (should_throw=" << should_throw << ")\n";
    if (should_throw) throw std::runtime_error("boom");
    (void)released;
}

void solution() {
    std::cout << "Solution: RAII ScopeGuard + LIFO destruction\n";

    std::cout << "  case 1: normal exit\n";
    protected_operation(false);

    std::cout << "  case 2: exceptional exit (guard still runs)\n";
    try {
        protected_operation(true);
    } catch (const std::exception& e) {
        std::cout << "    caught: " << e.what() << '\n';
    }

    std::cout << "  destruction order check:\n";
    {
        Tracer a(1);
        Tracer b(2);
        Tracer c(3);
        std::cout << "    leaving scope -> expect destroy 3, 2, 1\n";
    }
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 2: Object Lifetime and Storage Duration\n";
    std::cout << "  - Add a thread_local counter and confirm each thread is isolated.\n";
    std::cout << "  - Convert a raw new/delete pair into a unique_ptr and remove leaks.\n";
    std::cout << "  - Turn Config into a Meyers singleton and prove single init.\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution();
    return 0;
}

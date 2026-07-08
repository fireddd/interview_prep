#include <cstdio>
#include <exception>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
Day 6: The RAII Principle and Destructors
=========================================

RAII (Resource Acquisition Is Initialization) is the single most important
idiom in C++ resource management: bind the lifetime of a resource (heap memory,
a file handle, a socket, a lock, a GPU buffer) to the lifetime of a stack object
whose destructor releases it. Acquisition happens in the constructor; release
happens deterministically in the destructor, on every exit path including
exceptions.

Topics Covered:
    1. What RAII is and why deterministic destruction beats GC/finalizers
    2. Constructor acquires, destructor releases; the object *is* the handle
    3. Stack unwinding runs destructors in reverse construction order
    4. Exception safety: the strong/basic guarantees fall out of RAII for free
    5. Why destructors must not throw (std::terminate on double-exception)
    6. The order of member/base destruction and partial-construction cleanup

Expert checkpoints:
    - State the invariant each RAII wrapper protects and where it is released.
    - Explain the happens-before edge: a destructor runs before the storage is
      reused, so no leaked or dangling resource escapes the scope.
    - State the failure mode if release were moved out of the destructor into a
      manual close() call that a caller might skip on an early return or throw.
    - HFT angle: deterministic teardown means no GC pauses on the hot path; a
      LatencyScope RAII timer measures a critical section with zero branches.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// A minimal RAII wrapper over a C FILE*. The resource is acquired in the ctor
// and released exactly once in the dtor, no matter how the scope is left.
class FileHandle {
public:
    explicit FileHandle(const char* path, const char* mode)
        : file_(std::fopen(path, mode)) {
        if (!file_) throw std::runtime_error("could not open file");
    }
    ~FileHandle() {
        // Destructors must not throw: swallow/log errors, never propagate.
        if (file_) std::fclose(file_);
    }
    FileHandle(const FileHandle&) = delete;             // owning handle, non-copyable
    FileHandle& operator=(const FileHandle&) = delete;
    std::FILE* get() const noexcept { return file_; }
private:
    std::FILE* file_;
};

void demo_deterministic_release() {
    std::cout << "Demo: constructor acquires, destructor releases\n";
    const char* path = "/tmp/curriculum_raii_demo.txt";
    {
        FileHandle fh(path, "w");
        std::fputs("hft\n", fh.get());
        std::cout << "  file open inside scope; will close at end of block\n";
    }  // <-- fh's destructor runs here, fclose called exactly once
    std::cout << "  file closed automatically on scope exit\n";
    std::remove(path);
}

// A "tracer" whose ctor/dtor print, so we can watch unwinding order.
struct Tracer {
    std::string name;
    explicit Tracer(std::string n) : name(std::move(n)) {
        std::cout << "  construct " << name << '\n';
    }
    ~Tracer() { std::cout << "  destruct  " << name << '\n'; }
};

void demo_unwinding_order() {
    std::cout << "Demo: destructors run in reverse construction order\n";
    Tracer a("A");
    Tracer b("B");
    Tracer c("C");
    // Expect: destruct C, then B, then A when this function returns.
}

void demo_exception_safety() {
    std::cout << "Demo: RAII releases the lock even when the body throws\n";
    std::mutex mu;
    int protected_value = 0;
    try {
        std::lock_guard<std::mutex> lock(mu);  // acquire
        protected_value = 42;
        throw std::runtime_error("boom");      // unwind: lock_guard dtor unlocks
    } catch (const std::exception& e) {
        // If we can lock again without deadlock, the guard released on unwind.
        std::lock_guard<std::mutex> lock(mu);
        std::cout << "  caught '" << e.what()
                  << "'; mutex was released by RAII, value=" << protected_value << '\n';
    }
}

// Partial construction: if a later member throws, already-built members are
// destroyed, but *this* object's destructor does NOT run (it never finished).
struct Widget {
    Tracer part1{"part1"};
    Tracer part2{"part2"};
    bool fail;
    explicit Widget(bool should_fail) : fail(should_fail) {
        if (fail) throw std::runtime_error("ctor failed after members built");
        std::cout << "  Widget fully constructed\n";
    }
    ~Widget() { std::cout << "  ~Widget (only runs if fully constructed)\n"; }
};

void demo_partial_construction() {
    std::cout << "Demo: partial construction cleans up built members only\n";
    try {
        Widget w(true);
    } catch (const std::exception& e) {
        std::cout << "  caught: " << e.what()
                  << " (note: ~Widget did NOT run, but members were destroyed)\n";
    }
}

// LatencyScope: an HFT-style RAII timer. Start on construction, report on
// destruction. Zero branches on the measured path; the scope boundary is free.
class LatencyScope {
public:
    explicit LatencyScope(std::string label) : label_(std::move(label)) {}
    ~LatencyScope() {
        std::cout << "  [latency] " << label_ << " scope closed\n";
    }
private:
    std::string label_;
};

void demo_latency_scope() {
    std::cout << "Demo: RAII latency scope brackets a critical section\n";
    LatencyScope scope("match_order");
    // ... pretend hot-path work here ...
    std::cout << "  doing hot-path work under measurement\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 6: The RAII Principle and Destructors\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "RAII: acquire in ctor, release in dtor",
        "deterministic destruction vs GC",
        "stack unwinding runs dtors in reverse order",
        "exception safety for free",
        "destructors must not throw",
        "partial construction and cleanup"
    });
    curriculum::demo_deterministic_release();
    curriculum::demo_unwinding_order();
    curriculum::demo_exception_safety();
    curriculum::demo_partial_construction();
    curriculum::demo_latency_scope();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. RAII ties a resource's lifetime to a stack object; the dtor\n"
                 "     releases it on every exit path, including exceptions.\n";
    std::cout << "  2. Destruction is deterministic and ordered (reverse of construction),\n"
                 "     unlike GC finalizers which run at an unspecified later time.\n";
    std::cout << "  3. Never let a destructor throw; a throw during unwinding calls\n"
                 "     std::terminate.\n";
    std::cout << "  4. Exception safety is a by-product of RAII: no manual cleanup on\n"
                 "     each early return means no leak paths to forget.\n";
    std::cout << "  5. HFT: deterministic teardown => no GC pauses; RAII scopes are the\n"
                 "     natural home for latency timers and lock guards.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: RAII — tie a resource's lifetime to a scope-bound object so
//   cleanup runs on every exit path, including exceptions
//   https://en.cppreference.com/w/cpp/language/raii
// - C++ Core Guidelines R.1 — manage resources automatically using resource
//   handles and RAII
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rr-raii
// - CppCon Back to Basics: RAII in C++ (Andre Kostur, 2022) — building RAII
//   wrappers and why a destructor must not throw
//   https://www.youtube.com/watch?v=Rfu06XAhx90
// =============================================================================

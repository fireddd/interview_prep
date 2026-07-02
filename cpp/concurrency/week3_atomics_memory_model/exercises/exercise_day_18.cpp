#include <atomic>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>

/*
Exercise - Day 18: Thread-Safe Singleton
========================================

Problem:
    Implement a CORRECT thread-safe lazy singleton. `Registry::instance()` must
    return a reference to a single shared Registry. When many threads race to
    call it for the first time, the constructor must run EXACTLY ONCE and every
    caller must receive the SAME address.

    Registry's constructor increments a static atomic `ctor_calls`. The test
    below spawns many threads, collects the pointer each one sees, and asserts:
        - all pointers are identical (one instance), AND
        - ctor_calls == 1 (constructed exactly once).

    Fill in the TODO(you) blocks. Use EITHER approach:
        (a) std::call_once + std::once_flag, or
        (b) std::atomic<Registry*> with an acquire load on the fast path and a
            mutex + release store on the slow path (double-checked locking).

    Do NOT use a plain (non-atomic) pointer for double-checked locking -- that
    is a data race and undefined behavior (see Quiz Q2/Q3).

Quiz:
Q1: Why is a function-local `static` (the Meyers singleton) the idiomatic
    thread-safe singleton in modern C++?
A1: Since C++11 the standard guarantees that initialization of a function-local
    static is thread-safe and runs exactly once: the first thread runs the
    constructor while any concurrent caller blocks, and construction
    happens-before every thread's use. The compiler emits the guard variable and
    the memory ordering for you, so `static T x; return x;` is complete.

Q2: Why is the classic plain-pointer double-checked locking idiom a data race?
A2: The fast-path read `if (!p)` runs with no lock and `p` is not atomic, while
    another thread writes `p = new T()`. Two conflicting accesses (one a write)
    with no synchronization between them is a data race, which is undefined
    behavior in C++. The mutex does not help the fast-path reader because it
    never acquires the lock.

Q3: Even ignoring the race, what second bug does plain-pointer DCLP have?
A3: `p = new T()` is allocate -> construct -> store-address. Nothing orders the
    constructor's writes before the store to `p`, so `p` can become non-null
    while `*p` is still being built. A peer sees non-null `p`, skips the lock,
    and dereferences a not-yet-constructed object. Fix: std::atomic<T*> with a
    release store (publish) paired with an acquire load (observe).

Q4: In std::atomic<T*> DCLP, what is the happens-before edge that makes it safe?
A4: The release store of the pointer synchronizes-with the acquire load that
    reads it. Everything the constructor wrote (sequenced before the release
    store) therefore happens-before any reader's use of the pointer, so a reader
    that sees non-null also sees the fully-constructed object.

Build:
    clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_18.cpp -o /tmp/ex18 -pthread
This file FAILS its asserts until you implement the stubs correctly.
*/


namespace curriculum {

class Registry {
public:
    static std::atomic<int> ctor_calls;  // must end at 1 after the test

    // Constructor deliberately does a little work so a second thread can arrive
    // mid-construction; correctness must come from YOUR synchronization.
    Registry() {
        for (volatile int spin = 0; spin < 1'000'000; ) { spin = spin + 1; }
        value_ = 7;
        ctor_calls.fetch_add(1, std::memory_order_relaxed);
    }

    int value() const { return value_; }

    // TODO(you): return a reference to the single shared Registry, constructed
    // lazily and exactly once even under concurrent first-time callers.
    //
    // Implement with std::call_once OR std::atomic<Registry*> + mutex (release
    // store / acquire load). Remove the throw once implemented.
    static Registry& instance() {
        // TODO(you): replace this stub with a correct thread-safe lazy init.
        throw std::logic_error("Registry::instance() not implemented");
    }

private:
    int value_ = 0;

    // TODO(you): declare whatever static state your chosen approach needs
    // (e.g. std::once_flag + Registry*, or std::atomic<Registry*> + std::mutex).
    // Define them out-of-line below the class, next to ctor_calls.
};

std::atomic<int> Registry::ctor_calls{0};
// TODO(you): define your out-of-line static members here.

}  // namespace curriculum


static void tests() {
    using curriculum::Registry;
    Registry::ctor_calls.store(0, std::memory_order_relaxed);

    constexpr int kThreads = 32;
    std::vector<Registry*> seen(kThreads, nullptr);
    std::vector<std::thread> ts;
    ts.reserve(kThreads);
    for (int i = 0; i < kThreads; ++i) {
        ts.emplace_back([i, &seen] {
            Registry& r = Registry::instance();
            seen[static_cast<std::size_t>(i)] = &r;
        });
    }
    for (auto& t : ts) t.join();

    // 1) Every thread saw the SAME instance.
    for (int i = 0; i < kThreads; ++i) {
        assert(seen[static_cast<std::size_t>(i)] != nullptr);
        assert(seen[static_cast<std::size_t>(i)] == seen[0]);
    }
    // 2) The constructor ran EXACTLY ONCE.
    assert(Registry::ctor_calls.load() == 1);
    // 3) The instance is fully constructed (value published, not garbage/zero).
    assert(seen[0]->value() == 7);

    // 4) A later call still returns the same instance, no new construction.
    Registry& again = Registry::instance();
    assert(&again == seen[0]);
    assert(Registry::ctor_calls.load() == 1);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

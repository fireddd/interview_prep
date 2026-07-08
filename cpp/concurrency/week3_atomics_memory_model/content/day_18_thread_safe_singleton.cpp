#include <atomic>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Day 18: The Thread-Safe Singleton
=================================

A *singleton* is a class with exactly one instance in the whole process, reached
through a global accessor (usually a static member function `instance()`). Think
of the one connection pool, the one metrics registry, the one config object that
everything shares. The interesting part is not the pattern -- it is initializing
that single instance safely when many threads may call `instance()` at the same
time for the very first time.

The naive lazy version is a data race waiting to happen:

    static T* p = nullptr;
    T& instance() { if (!p) p = new T(); return *p; }   // BROKEN

If two threads run `if (!p)` at once, both see null, both `new T()`, and you get
two instances and a leak. Wrapping the whole thing in a mutex fixes correctness
but pays a lock on *every* call forever, even after initialization is long done.
That cost is what tempted people into "double-checked locking" -- check without
the lock, and only lock if it looks uninitialized -- which, done with a plain
pointer, is itself undefined behavior (we dissect exactly why below).

Two terms you need before we start. A *data race* is two conflicting accesses to
the same memory from different threads with no synchronization between them and
at least one being a write; in C++ a data race is undefined behavior -- the
program is allowed to do anything. A *happens-before* edge is the ordering
guarantee the memory model gives you: if a write happens-before a read, the read
is guaranteed to see that write (and everything sequenced before it). All correct
lazy initialization comes down to establishing a happens-before edge from "the
instance is fully constructed" to "another thread observes the instance."

Modern C++ gives you three correct answers, in order of preference:

  1. The Meyers singleton -- a function-local `static`. Since C++11 the standard
     *guarantees* that the initialization of a function-local static runs exactly
     once and is thread-safe: the first thread to arrive runs the constructor,
     any other thread that arrives concurrently BLOCKS until construction
     finishes, and all of them then see the finished object. The compiler emits a
     hidden guard variable and the happens-before edge for you. This is the
     idiomatic answer and you should reach for it first.

  2. Correct double-checked locking with `std::atomic<T*>` -- an acquire load on
     the fast path, a mutex plus a release store on the slow path. Useful when
     you cannot use a function-local static (e.g. you need to control storage or
     reset it in tests).

  3. `std::call_once` + `std::once_flag` -- a library primitive that runs a
     callable exactly once across threads and publishes its effects. It reads
     like intent ("initialize once") and hides the ordering.

What you will be able to do after this lesson:
    - Write a Meyers singleton and explain the C++11 thread-safety guarantee.
    - Write correct DCLP two ways: std::atomic<T*> and std::call_once.
    - Name the exact happens-before edge (release-store synchronizes-with
      acquire-load) that makes a lazily-published object safe to read.
    - Explain precisely why plain-pointer DCLP is a data race and how the store
      can be reordered so a peer dereferences a not-yet-constructed object.

Interview checkpoints:
    - "How do you write a thread-safe singleton in modern C++?" (Meyers first.)
    - "Why is the classic double-checked locking idiom broken in C++?"
    - "In atomic DCLP, which memory orders on which operations, and why?"
    - "What does 'synchronizes-with' mean and where is that edge here?"
*/


namespace curriculum {

// A payload type whose constructor is (a) observable via an atomic counter and
// (b) deliberately slow, so a second thread really can arrive mid-construction.
// The counter lets every demo PROVE the constructor ran exactly once.
struct HeavyConfig {
    static std::atomic<int> ctor_calls;  // how many times we constructed
    int magic;

    HeavyConfig() : magic(0) {
        // Simulate real init work (open a file, parse config, ...). We keep the
        // thread busy without sleeping-for-correctness: correctness comes from
        // the synchronization, not from timing.
        for (volatile int spin = 0; spin < 2'000'000; ) { spin = spin + 1; }
        magic = 42;
        ctor_calls.fetch_add(1, std::memory_order_relaxed);
    }
};
std::atomic<int> HeavyConfig::ctor_calls{0};

// A mutex just for interleaving std::cout from many threads (cout is not
// guaranteed atomic across threads; this keeps lines from being shredded).
std::mutex g_cout_mu;

// Launch `n` threads that all call `get_instance`, collect the pointer each one
// received, join, and return the pointers. Shared helper for every demo.
template <class F>
std::vector<const void*> hammer(int n, F get_instance) {
    std::vector<const void*> seen(static_cast<std::size_t>(n), nullptr);
    std::vector<std::thread> ts;
    ts.reserve(static_cast<std::size_t>(n));
    for (int i = 0; i < n; ++i) {
        ts.emplace_back([i, &seen, &get_instance] {
            const HeavyConfig& ref = get_instance();
            seen[static_cast<std::size_t>(i)] = static_cast<const void*>(&ref);
        });
    }
    for (auto& t : ts) t.join();
    return seen;
}

bool all_same(const std::vector<const void*>& v) {
    for (const void* p : v)
        if (p != v.front()) return false;
    return true;
}

// --- Demo 1: the Meyers singleton (function-local static) ---------------------
// The whole singleton is these three lines. `static` inside a function means the
// object lives for the program's lifetime but is initialized on first entry. The
// C++11 standard promises that first-entry initialization is thread-safe: one
// thread constructs, the rest block, everyone then observes the finished object.
const HeavyConfig& meyers_instance() {
    static HeavyConfig instance;  // constructed on first call, exactly once
    return instance;
}

void demo_meyers_singleton() {
    std::cout << "Demo 1: Meyers singleton -- function-local static (idiomatic)\n";
    HeavyConfig::ctor_calls.store(0, std::memory_order_relaxed);

    auto seen = hammer(16, meyers_instance);

    std::cout << "  16 threads called instance(); distinct addresses = "
              << (all_same(seen) ? "1 (all identical)" : ">1 (BUG!)") << '\n';
    std::cout << "  constructor ran " << HeavyConfig::ctor_calls.load()
              << " time(s) (expected 1)\n";
    std::cout << "  Why safe: C++11 guarantees function-local static init runs\n"
                 "  once; concurrent callers block until the first finishes, and\n"
                 "  that completion happens-before every other thread's return.\n";
}

// --- Demo 2: correct double-checked locking with std::atomic<T*> --------------
// Fast path: one acquire load, no lock. Slow path (only until initialized): take
// the mutex, re-check under the lock (that's the "double" check -- the pointer
// could have been set between our load and acquiring the lock), construct, then
// RELEASE-store the pointer.
//
// The edge: the release store on ptr_ synchronizes-with any acquire load that
// reads that stored value. Everything the constructing thread did before the
// release store (i.e. building *cfg) therefore happens-before a peer's use of
// the pointer -- so a peer that sees a non-null ptr_ also sees a fully built
// object, never a half-constructed one.
class AtomicDclpSingleton {
public:
    static const HeavyConfig& instance() {
        // Fast path: acquire pairs with the release store below.
        HeavyConfig* p = ptr_.load(std::memory_order_acquire);
        if (p == nullptr) {                         // maybe first time
            std::scoped_lock lock(mu_);             // serialize initializers
            p = ptr_.load(std::memory_order_relaxed);  // re-check under lock
            if (p == nullptr) {                     // still first time
                p = new HeavyConfig();              // construct fully...
                ptr_.store(p, std::memory_order_release);  // ...then publish
            }
        }
        return *p;
    }
private:
    static std::atomic<HeavyConfig*> ptr_;
    static std::mutex mu_;
};
std::atomic<HeavyConfig*> AtomicDclpSingleton::ptr_{nullptr};
std::mutex AtomicDclpSingleton::mu_;

void demo_atomic_dclp() {
    std::cout << "Demo 2: correct DCLP with std::atomic<T*> (acquire/release)\n";
    HeavyConfig::ctor_calls.store(0, std::memory_order_relaxed);

    auto seen = hammer(16, AtomicDclpSingleton::instance);

    std::cout << "  16 threads; distinct addresses = "
              << (all_same(seen) ? "1 (all identical)" : ">1 (BUG!)") << '\n';
    std::cout << "  constructor ran " << HeavyConfig::ctor_calls.load()
              << " time(s) (expected 1)\n";
    std::cout << "  Edge: release store on ptr_ synchronizes-with the acquire\n"
                 "  load -> whoever sees non-null also sees the built object.\n";
}

// --- Demo 3: correct once-only init with std::call_once + std::once_flag -------
// call_once(flag, f) runs f exactly once across all threads that reach it; other
// callers block until the winning call returns, and its writes are published to
// them (call_once establishes the happens-before edge for you). If f throws, the
// flag stays unset and the next caller retries -- a nice property for init that
// can fail. Here init is infallible, so it runs exactly once.
class CallOnceSingleton {
public:
    static const HeavyConfig& instance() {
        std::call_once(flag_, [] { ptr_ = new HeavyConfig(); });
        return *ptr_;
    }
private:
    static std::once_flag flag_;
    static HeavyConfig* ptr_;
};
std::once_flag CallOnceSingleton::flag_;
HeavyConfig* CallOnceSingleton::ptr_ = nullptr;

void demo_call_once() {
    std::cout << "Demo 3: correct once-only init with std::call_once\n";
    HeavyConfig::ctor_calls.store(0, std::memory_order_relaxed);

    auto seen = hammer(16, CallOnceSingleton::instance);

    std::cout << "  16 threads; distinct addresses = "
              << (all_same(seen) ? "1 (all identical)" : ">1 (BUG!)") << '\n';
    std::cout << "  constructor ran " << HeavyConfig::ctor_calls.load()
              << " time(s) (expected 1)\n";
    std::cout << "  call_once picks one winner, blocks the rest, and publishes\n"
                 "  the winner's writes -- same happens-before edge, less code.\n";
}

// --- Demo 4: why the CLASSIC plain-pointer DCLP is undefined behavior ----------
// The seductive-but-broken idiom, with a PLAIN pointer (NOT std::atomic):
//
//     static HeavyConfig* p = nullptr;          // plain pointer
//     const HeavyConfig& instance() {
//         if (!p) {                             // (1) fast-path read, NO lock
//             std::scoped_lock lock(mu);
//             if (!p)                           // (2) re-check under lock
//                 p = new HeavyConfig();        // (3) construct + assign
//         }
//         return *p;                            // (4) deref
//     }
//
// We deliberately do NOT run this as if it worked (it is UB; it might merely
// *appear* to work on x86 and then corrupt on ARM). We narrate why it is wrong.
void demo_broken_dclp_explained() {
    std::cout << "Demo 4: why classic plain-pointer DCLP is UB (narrated)\n";
    std::cout <<
        "  Two independent defects:\n"
        "\n"
        "  (A) DATA RACE on p. The fast-path read at (1) is NOT synchronized\n"
        "      with the write at (3): thread X can be executing `p = new...`\n"
        "      while thread Y evaluates `if (!p)` with no lock and no atomic.\n"
        "      That is two conflicting accesses, one a write, unordered -> a\n"
        "      data race -> undefined behavior. The mutex does not help Y,\n"
        "      because Y never takes it on the fast path.\n"
        "\n"
        "  (B) REORDERING / publication hazard. Even ignoring (A), the line\n"
        "      `p = new HeavyConfig()` is really three steps:\n"
        "         allocate raw memory  ->  run the constructor  ->  store the\n"
        "         address into p.\n"
        "      Nothing in the plain-pointer code forces the constructor's writes\n"
        "      to be visible BEFORE the store to p. A compiler or CPU may make p\n"
        "      non-null while *p is still being built. Thread Y sees non-null p\n"
        "      on the fast path, skips the lock, and dereferences a half-\n"
        "      constructed object (reads garbage / zeros for magic).\n"
        "\n"
        "  Broken interleaving:\n"
        "      X: allocate node; store &node into p   <-- reordered BEFORE ctor\n"
        "      Y: if (!p) -> false; return *p         <-- reads uninitialized *p\n"
        "      X: run HeavyConfig::ctor on node       <-- too late for Y\n"
        "\n"
        "  The fix is exactly Demo 2: make p a std::atomic<HeavyConfig*>, store\n"
        "  with memory_order_release and load with memory_order_acquire. The\n"
        "  release store forces the ctor's writes to be visible before p turns\n"
        "  non-null, and the acquire load on the fast path makes them visible to\n"
        "  the reader -- a real synchronizes-with edge. Or just use Demo 1/3.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 18: The Thread-Safe Singleton\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_meyers_singleton();
    std::cout << '\n';
    curriculum::demo_atomic_dclp();
    std::cout << '\n';
    curriculum::demo_call_once();
    std::cout << '\n';
    curriculum::demo_broken_dclp_explained();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Prefer the Meyers singleton: a function-local `static`. Since\n"
        "     C++11 its initialization is guaranteed thread-safe and once-only\n"
        "     -- the compiler emits the guard and the happens-before edge.\n"
        "  2. Correct DCLP with std::atomic<T*>: acquire load on the fast path,\n"
        "     mutex + re-check + RELEASE store on the slow path. The release\n"
        "     store synchronizes-with the acquire load.\n"
        "  3. std::call_once + std::once_flag runs an initializer exactly once\n"
        "     and publishes its writes -- the same edge, expressed as intent.\n"
        "  4. Classic plain-pointer DCLP is undefined behavior: (A) the unlocked\n"
        "     fast-path read races the write to p, and (B) the store to p can be\n"
        "     reordered before the constructor, so a peer dereferences a not-\n"
        "     yet-constructed object. Atomicity + acquire/release is mandatory.\n"
        "  5. In all correct versions the ctor runs exactly once (we counted it\n"
        "     with an atomic) and every thread gets the identical address.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::call_once / std::once_flag -- the standard primitive for
//   running an initializer EXACTLY once across all threads, race-free
//   https://en.cppreference.com/w/cpp/thread/call_once
// - cppreference: static block-scope variables -- the "Meyers singleton": the
//   standard guarantees thread-safe first-use initialization of a local static
//   https://en.cppreference.com/w/cpp/language/storage_duration#Static_block_variables
// - Preshing on Programming, "Double-Checked Locking is Fixed In C++11" -- why
//   the classic DCLP was broken pre-C++11 and how acquire/release repairs it
//   https://preshing.com/20130930/double-checked-locking-is-fixed-in-cpp11/
// =============================================================================

#include <cstdio>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
Day 37: Exceptions and Exception-Safety Guarantees
==================================================

C++ language-fundamentals module (HFT-interview oriented). This day covers the
throw/catch model, stack unwinding, the three exception-safety guarantees
(basic / strong / nothrow), and how RAII is the mechanism that makes any of
those guarantees achievable.

Topics Covered:
    1. throw / catch / rethrow and the type-matched handler search
    2. stack unwinding: destructors run for every fully-constructed local
    3. the basic guarantee (no leaks, invariants intact)
    4. the strong guarantee (commit-or-rollback, state unchanged on throw)
    5. the nothrow guarantee (operation cannot fail)
    6. RAII as the enabling mechanism; copy-and-swap for the strong guarantee
    7. HFT angle: exceptions are for the cold path only; the hot path stays
       exception-free so no unwinding cost sits on the critical trade path

Expert checkpoints:
    - For every mutating operation, state which guarantee it offers and why.
    - Identify the single line that could throw and reason about the state at
      that point (what is committed, what must roll back).
    - Never let a destructor throw; know why (std::terminate during unwinding).
    - Prefer copy-and-swap or "do all throwing work first, then commit with
      nothrow moves" to upgrade the basic guarantee to strong.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ---------------------------------------------------------------------------
// 1. throw / catch and the handler search
// A throw transfers control to the nearest dynamically-enclosing handler whose
// declared type matches the thrown object by exact type or public base class.
// Catch base classes by const reference to catch the whole hierarchy without
// slicing the derived object.
// ---------------------------------------------------------------------------
void demo_throw_catch() {
    std::cout << "Demo: throw/catch with base-class handler and rethrow\n";
    auto risky = [](int mode) {
        if (mode == 0) throw std::out_of_range("index past end");
        if (mode == 1) throw std::runtime_error("venue rejected order");
        return mode;
    };
    for (int mode : {0, 1, 2}) {
        try {
            int r = risky(mode);
            std::cout << "  mode " << mode << " returned " << r << '\n';
        } catch (const std::out_of_range& e) {
            // More-derived handler must appear before the base handler.
            std::cout << "  caught out_of_range: " << e.what() << '\n';
        } catch (const std::exception& e) {
            // std::out_of_range and std::runtime_error both derive from this.
            std::cout << "  caught exception: " << e.what() << '\n';
        }
    }
}

// ---------------------------------------------------------------------------
// 2. Stack unwinding: when an exception propagates, every automatic object
// whose constructor completed is destroyed in reverse order of construction.
// This is what turns "an error happened" into "resources were released".
// ---------------------------------------------------------------------------
struct Tracer {
    std::string name;
    explicit Tracer(std::string n) : name(std::move(n)) {
        std::cout << "    construct " << name << '\n';
    }
    ~Tracer() {
        // A destructor invoked during unwinding must NOT throw. Doing so with
        // an exception already in flight calls std::terminate.
        std::cout << "    destruct  " << name << '\n';
    }
};

void demo_stack_unwinding() {
    std::cout << "Demo: stack unwinding destroys locals in reverse order\n";
    try {
        Tracer a("a");
        Tracer b("b");
        Tracer c("c");
        std::cout << "    about to throw\n";
        throw std::runtime_error("boom");
    } catch (const std::exception& e) {
        std::cout << "  handler saw: " << e.what() << " (a/b/c already gone)\n";
    }
}

// ---------------------------------------------------------------------------
// 3. Basic guarantee: if an operation throws, no resources leak and every
// object is left in a valid (destructible, usable) but unspecified state.
// Here push_back may throw on reallocation, but vector's own internals keep
// the container valid. Our wrapper adds a side effect that may be half-done.
// ---------------------------------------------------------------------------
class BasicGuaranteeBook {
    std::vector<int> orders_;
    long long total_ = 0;  // invariant we CLAIM to maintain: sum of orders_
public:
    // Basic guarantee: on throw, orders_ and total_ stay individually valid,
    // but total_ may not equal the sum of orders_ (invariant weakened).
    void add(int qty) {
        total_ += qty;            // nothrow side effect applied first...
        orders_.push_back(qty);   // ...may throw here, leaving total_ != sum(orders_)
    }
    long long total() const { return total_; }
    std::size_t count() const { return orders_.size(); }
};

void demo_basic_guarantee() {
    std::cout << "Demo: basic guarantee (valid but unspecified on failure)\n";
    BasicGuaranteeBook book;
    book.add(10);
    book.add(20);
    std::cout << "  count=" << book.count() << " total=" << book.total() << '\n';
}

// ---------------------------------------------------------------------------
// 4. Strong guarantee: commit-or-rollback. If the operation throws, program
// state is exactly as it was before the call. The classic recipe: do all the
// work that can throw on a *copy* / temporary, then swap it into place using
// only nothrow operations (copy-and-swap).
// ---------------------------------------------------------------------------
class StrongGuaranteeConfig {
    std::vector<std::string> venues_;
public:
    const std::vector<std::string>& venues() const { return venues_; }

    // Strong guarantee via copy-and-swap: the potentially-throwing work
    // (building `next`) happens on a temporary. The commit is a nothrow swap.
    void replace_all(const std::vector<std::string>& incoming) {
        std::vector<std::string> next = incoming;  // may throw: harmless, no state touched yet
        // ... more validation / transformation that might throw ...
        venues_.swap(next);  // noexcept: the point of no return, cannot fail
    }
};

void demo_strong_guarantee() {
    std::cout << "Demo: strong guarantee via copy-and-swap\n";
    StrongGuaranteeConfig cfg;
    cfg.replace_all({"CME", "NYSE"});
    try {
        cfg.replace_all({"ARCA", "BATS", "EDGX"});
    } catch (...) {
        // If replace_all had thrown, venues_ would still be {CME, NYSE}.
    }
    std::cout << "  venues:";
    for (const auto& v : cfg.venues()) std::cout << ' ' << v;
    std::cout << '\n';
}

// ---------------------------------------------------------------------------
// 5. Nothrow guarantee: the operation cannot throw. Required for destructors,
// swap, and move operations used inside strong-guarantee code. Mark with
// noexcept so the compiler and callers can rely on it.
// ---------------------------------------------------------------------------
struct NothrowSwappable {
    std::unique_ptr<int> handle;
    void swap(NothrowSwappable& other) noexcept { handle.swap(other.handle); }
};

void demo_nothrow_guarantee() {
    std::cout << "Demo: nothrow swap underpins strong-guarantee commits\n";
    NothrowSwappable a{std::make_unique<int>(1)};
    NothrowSwappable b{std::make_unique<int>(2)};
    a.swap(b);
    std::cout << "  a=" << *a.handle << " b=" << *b.handle
              << " noexcept(swap)=" << noexcept(a.swap(b)) << '\n';
}

// ---------------------------------------------------------------------------
// 6. RAII is THE mechanism: a guard whose destructor runs the cleanup makes
// every code path (normal return, early return, exception) release the
// resource. Manual try/finally-style cleanup does not exist in C++; RAII is
// how you get it.
// ---------------------------------------------------------------------------
class FileGuard {
    std::FILE* fp_;
public:
    explicit FileGuard(std::FILE* fp) : fp_(fp) {}
    ~FileGuard() { if (fp_) std::fclose(fp_); }
    FileGuard(const FileGuard&) = delete;
    FileGuard& operator=(const FileGuard&) = delete;
    std::FILE* get() const { return fp_; }
};

void demo_raii_and_exceptions() {
    std::cout << "Demo: RAII guarantees release on the exceptional path\n";
    try {
        // tmpfile auto-deletes on close; safe demo with no filesystem litter.
        FileGuard f(std::tmpfile());
        if (!f.get()) throw std::runtime_error("could not open temp file");
        std::fputs("tick", f.get());
        throw std::runtime_error("simulated failure mid-write");
    } catch (const std::exception& e) {
        // FileGuard::~FileGuard already closed the handle during unwinding.
        std::cout << "  handled: " << e.what() << " (file already closed)\n";
    }
}

// ---------------------------------------------------------------------------
// 7. HFT angle: exceptions off the hot path. The trade path returns error
// codes / Result types (zero unwinding cost, predictable latency); exceptions
// are reserved for startup, config load, and other cold paths where a rare
// failure can afford the unwinding machinery.
// ---------------------------------------------------------------------------
void demo_hft_hot_vs_cold_path() {
    std::cout << "Demo: HFT keeps the hot path exception-free\n";
    // Cold path (startup): exceptions are fine, failures are rare and fatal.
    auto load_config = [](bool ok) {
        if (!ok) throw std::runtime_error("bad config");
        return 42;
    };
    // Hot path (per-tick): no throw, branch on a status instead.
    enum class Status { Ok, Rejected };
    auto handle_tick = [](int price) -> std::pair<Status, int> {
        if (price <= 0) return {Status::Rejected, 0};
        return {Status::Ok, price * 2};
    };
    try {
        int cfg = load_config(true);
        auto [st, out] = handle_tick(cfg);
        std::cout << "  cold-path cfg=" << cfg
                  << " hot-path status=" << (st == Status::Ok ? "Ok" : "Rejected")
                  << " out=" << out << '\n';
    } catch (const std::exception& e) {
        std::cout << "  startup failed: " << e.what() << '\n';
    }
}

}  // namespace curriculum


int main() {
    std::cout << "Day 37: Exceptions and Exception-Safety Guarantees\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "throw / catch / rethrow and handler matching",
        "stack unwinding and destructor ordering",
        "basic guarantee (valid but unspecified)",
        "strong guarantee (commit-or-rollback via copy-and-swap)",
        "nothrow guarantee (noexcept swap/move)",
        "RAII as the enabling mechanism for all guarantees",
        "HFT: exceptions on the cold path only, hot path stays exception-free"
    });
    curriculum::demo_throw_catch();
    curriculum::demo_stack_unwinding();
    curriculum::demo_basic_guarantee();
    curriculum::demo_strong_guarantee();
    curriculum::demo_nothrow_guarantee();
    curriculum::demo_raii_and_exceptions();
    curriculum::demo_hft_hot_vs_cold_path();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — Exceptions: the throw/catch model, stack unwinding, and the
//   type-matched handler search.
//   https://en.cppreference.com/w/cpp/language/exceptions
// - C++ Core Guidelines E.2 — throw an exception to signal that a function
//   cannot perform its assigned task.
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#re-throw
// - C++ Core Guidelines E.6 — use RAII to prevent leaks; it is the mechanism
//   that makes the basic/strong guarantees achievable during unwinding.
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#re-raii
// - Herb Sutter, "Exceptional C++" — Items 8-19: the three exception-safety
//   guarantees and the copy-and-swap idiom for the strong guarantee.
// =============================================================================

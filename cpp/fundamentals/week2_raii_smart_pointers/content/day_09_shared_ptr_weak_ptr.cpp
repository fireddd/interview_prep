#include <atomic>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Day 9: std::shared_ptr, the Control Block, and std::weak_ptr
============================================================

std::shared_ptr<T> models shared ownership: the pointee lives until the last
shared_ptr referring to it is destroyed. It does this with a heap-allocated
CONTROL BLOCK holding two atomic reference counts (strong and weak) plus the
deleter. std::weak_ptr<T> is a non-owning observer that breaks reference cycles
and can be promoted to a shared_ptr with lock() if the object is still alive.

Topics Covered:
    1. Shared ownership and the strong reference count (use_count)
    2. The control block: strong count, weak count, deleter/allocator
    3. Cost of shared_ptr: atomic increments/decrements, cache traffic, double alloc
    4. Reference cycles leak memory; break them with weak_ptr
    5. weak_ptr::lock() and expired() for safe observation
    6. shared_ptr is thread-safe for the control block, NOT for the pointee

Expert checkpoints:
    - Identify the invariant: object destroyed exactly when strong count hits 0;
      control block freed when both strong and weak counts hit 0.
    - Explain the happens-before edge from the atomic refcount decrement that
      reaches zero to the deleter call (the release-acquire on the counter).
    - State the failure mode of two shared_ptrs owning each other (cycle => leak)
      and how a weak_ptr back-edge fixes it.
    - HFT angle: shared_ptr's atomic refcount is a contended cache line; prefer
      unique_ptr/value semantics on the hot path and reserve shared_ptr for
      genuinely shared, cold-path lifetimes.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

struct Quote {
    std::string symbol;
    double px;
    explicit Quote(std::string s, double p) : symbol(std::move(s)), px(p) {
        std::cout << "  Quote(" << symbol << ") constructed\n";
    }
    ~Quote() { std::cout << "  Quote(" << symbol << ") destroyed\n"; }
};

void demo_shared_counting() {
    std::cout << "Demo: strong reference counting\n";
    std::shared_ptr<Quote> a = std::make_shared<Quote>("AAPL", 190.0);
    std::cout << "  use_count after create = " << a.use_count() << '\n';
    {
        std::shared_ptr<Quote> b = a;  // copy: atomic increment
        std::cout << "  use_count with b alive = " << a.use_count() << '\n';
    }  // b destroyed: atomic decrement
    std::cout << "  use_count after b gone  = " << a.use_count() << '\n';
    // a destroyed at end of scope -> count hits 0 -> Quote destroyed.
}

void demo_control_block_cost() {
    std::cout << "Demo: shared_ptr carries a control block (2 pointers wide)\n";
    std::cout << "  sizeof(Quote*)             = " << sizeof(Quote*) << '\n';
    std::cout << "  sizeof(shared_ptr<Quote>)  = " << sizeof(std::shared_ptr<Quote>)
              << " (ptr + ptr-to-control-block)\n";
    std::cout << "  sizeof(weak_ptr<Quote>)    = " << sizeof(std::weak_ptr<Quote>) << '\n';
    std::cout << "  each copy/destroy is an ATOMIC refcount op -> cache-line contention\n";
}

// A reference cycle: parent holds child (shared), child holds parent (shared).
// Neither count ever reaches 0 -> both objects LEAK.
namespace cycle_bad {
struct Node {
    std::string name;
    std::shared_ptr<Node> peer;  // strong back-edge => CYCLE
    explicit Node(std::string n) : name(std::move(n)) {
        std::cout << "  [bad] Node(" << name << ") constructed\n";
    }
    ~Node() { std::cout << "  [bad] Node(" << name << ") destroyed\n"; }
};
}  // namespace cycle_bad

void demo_cycle_leak() {
    std::cout << "Demo: a strong cycle leaks (destructors never run)\n";
    auto a = std::make_shared<cycle_bad::Node>("A");
    auto b = std::make_shared<cycle_bad::Node>("B");
    a->peer = b;
    b->peer = a;  // A<->B strong cycle
    std::cout << "  A.use_count=" << a.use_count() << " B.use_count=" << b.use_count()
              << " -> both stay 1 after scope; NO destructor output below == leak\n";
}

// The fix: make the back-edge a weak_ptr so it does not contribute to strong count.
namespace cycle_good {
struct Node {
    std::string name;
    std::shared_ptr<Node> next;  // owns forward
    std::weak_ptr<Node> prev;    // observes backward (no ownership)
    explicit Node(std::string n) : name(std::move(n)) {
        std::cout << "  [good] Node(" << name << ") constructed\n";
    }
    ~Node() { std::cout << "  [good] Node(" << name << ") destroyed\n"; }
};
}  // namespace cycle_good

void demo_weak_breaks_cycle() {
    std::cout << "Demo: weak_ptr back-edge breaks the cycle (destructors run)\n";
    auto a = std::make_shared<cycle_good::Node>("A");
    auto b = std::make_shared<cycle_good::Node>("B");
    a->next = b;
    b->prev = a;  // weak: does not raise A's strong count
    std::cout << "  A.use_count=" << a.use_count() << " (still 1 => no leak)\n";
    // Promote the weak back-edge safely:
    if (auto locked = b->prev.lock()) {
        std::cout << "  b->prev.lock() succeeded, sees Node(" << locked->name << ")\n";
    }
}

void demo_weak_expired() {
    std::cout << "Demo: weak_ptr observes lifetime without extending it\n";
    std::weak_ptr<Quote> observer;
    {
        auto owner = std::make_shared<Quote>("MSFT", 420.0);
        observer = owner;  // weak: does NOT bump strong count
        std::cout << "  inside scope: expired=" << std::boolalpha << observer.expired()
                  << " lock() ok=" << static_cast<bool>(observer.lock()) << '\n';
    }  // owner gone -> Quote destroyed even though 'observer' still exists
    std::cout << "  after scope: expired=" << observer.expired()
              << " lock() ok=" << static_cast<bool>(observer.lock()) << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 9: std::shared_ptr, the Control Block, and std::weak_ptr\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "shared ownership and use_count",
        "the control block (strong + weak counts + deleter)",
        "atomic refcount cost and cache contention",
        "reference cycles leak memory",
        "weak_ptr breaks cycles; lock()/expired()",
        "thread-safe control block, not the pointee"
    });
    curriculum::demo_shared_counting();
    curriculum::demo_control_block_cost();
    curriculum::demo_cycle_leak();
    curriculum::demo_weak_breaks_cycle();
    curriculum::demo_weak_expired();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. shared_ptr shares ownership via a heap control block holding atomic\n"
                 "     strong and weak counts; the object dies when strong hits 0.\n";
    std::cout << "  2. Every copy/destroy is an atomic refcount op -> real cost and cache\n"
                 "     contention; do not default to shared_ptr on the hot path.\n";
    std::cout << "  3. Two shared_ptrs owning each other form a cycle that never frees;\n"
                 "     make one edge a weak_ptr to break it.\n";
    std::cout << "  4. weak_ptr observes without owning; lock() yields a shared_ptr only if\n"
                 "     the object is still alive, else expired().\n";
    std::cout << "  5. The control block is thread-safe, but concurrent access to the\n"
                 "     pointed-to object still needs your own synchronization.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::shared_ptr — reference-counted ownership, the control
//   block, and thread-safety of the count
//   https://en.cppreference.com/w/cpp/memory/shared_ptr
// - cppreference: std::weak_ptr — a non-owning observer that breaks
//   shared_ptr reference cycles
//   https://en.cppreference.com/w/cpp/memory/weak_ptr
// - Scott Meyers, Effective Modern C++, Items 19-20 — shared_ptr for shared
//   ownership and weak_ptr for shared_ptr-like pointers that can dangle
// =============================================================================

#include <cstdio>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Day 8: std::unique_ptr and Exclusive Ownership
==============================================

std::unique_ptr<T> models exclusive ownership: exactly one unique_ptr owns the
pointee at a time. It is move-only (copying is deleted), zero-overhead compared
to a raw pointer for the default deleter, and it frees the resource in its
destructor. This is the default smart pointer; reach for shared_ptr only when
ownership is genuinely shared.

Topics Covered:
    1. Exclusive ownership and the move-only, non-copyable contract
    2. Ownership transfer with std::move; reset(), release(), get()
    3. Custom deleters (function pointer, lambda, stateful) and their size cost
    4. unique_ptr as a factory return type and as a class member (pImpl)
    5. unique_ptr<T[]> for arrays; why you rarely need it
    6. Zero-overhead: sizeof(unique_ptr<T>) == sizeof(T*) with default deleter

Expert checkpoints:
    - Identify the invariant: one owner, one delete; moving transfers the invariant.
    - Explain why release() returns the raw pointer WITHOUT deleting, and who is
      then responsible for freeing it.
    - State the failure mode of calling release() and forgetting to adopt the
      pointer (leak) vs get() and deleting it (double free).
    - HFT angle: unique_ptr is the zero-cost RAII owner for pool-allocated objects;
      a custom deleter returns a slab to a freelist instead of calling ::operator delete.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

struct Order {
    int id;
    double price;
    explicit Order(int i, double p) : id(i), price(p) {
        std::cout << "  Order#" << id << " constructed\n";
    }
    ~Order() { std::cout << "  Order#" << id << " destroyed\n"; }
};

// Factory: returning unique_ptr expresses "the caller now owns this".
std::unique_ptr<Order> make_order(int id, double price) {
    return std::make_unique<Order>(id, price);
}

void demo_exclusive_ownership() {
    std::cout << "Demo: exclusive ownership and move transfer\n";
    std::unique_ptr<Order> a = make_order(1, 100.5);
    // std::unique_ptr<Order> bad = a;   // ERROR: copy ctor is deleted
    std::unique_ptr<Order> b = std::move(a);  // ownership moves a -> b
    std::cout << "  after move: a is " << (a ? "non-null" : "null")
              << ", b owns Order#" << b->id << '\n';
    // b's destructor deletes the Order at end of scope.
}

void demo_reset_release() {
    std::cout << "Demo: reset() frees now, release() hands off ownership\n";
    std::unique_ptr<Order> p = make_order(2, 42.0);
    p.reset(new Order(3, 43.0));  // deletes Order#2, adopts Order#3
    std::cout << "  reset replaced the pointee (Order#2 freed above)\n";

    Order* raw = p.release();     // p gives up ownership WITHOUT deleting
    std::cout << "  released raw ptr to Order#" << raw->id
              << "; p is now " << (p ? "non-null" : "null") << '\n';
    delete raw;                   // caller is now responsible for the delete
}

// Custom deleter via lambda: stateless lambda keeps unique_ptr pointer-sized
// only if stored via a function-object type; here we show the FILE* pattern.
void demo_custom_deleter_file() {
    std::cout << "Demo: custom deleter wrapping a C FILE*\n";
    const char* path = "/tmp/curriculum_unique_demo.txt";
    auto closer = [](std::FILE* f) {
        if (f) { std::fclose(f); std::cout << "  FILE* closed by custom deleter\n"; }
    };
    std::unique_ptr<std::FILE, decltype(closer)> fp(std::fopen(path, "w"), closer);
    if (fp) std::fputs("data\n", fp.get());
    std::cout << "  wrote via unique_ptr-managed FILE*\n";
    // fp's destructor invokes 'closer' automatically.
    std::remove(path);
}

// Stateful custom deleter that returns memory to a pool instead of deleting.
// This is the HFT pattern: object lifetime is RAII, but freeing is O(1) push.
struct PoolDeleter {
    std::vector<Order*>* freelist;
    void operator()(Order* o) const {
        std::cout << "  returning Order#" << o->id << " to pool (no ::delete)\n";
        o->~Order();               // run destructor
        freelist->push_back(o);    // recycle the storage slot
    }
};

void demo_pool_deleter() {
    std::cout << "Demo: custom deleter recycles into a freelist (HFT pattern)\n";
    alignas(Order) static unsigned char slab[sizeof(Order)];
    std::vector<Order*> freelist;
    Order* raw = new (slab) Order(7, 99.9);  // placement-new into the slab
    {
        std::unique_ptr<Order, PoolDeleter> owned(raw, PoolDeleter{&freelist});
        std::cout << "  using pooled Order#" << owned->id << '\n';
    }  // deleter runs: destructor + push to freelist, storage reused later
    std::cout << "  freelist now holds " << freelist.size() << " recycled slot(s)\n";
}

void demo_size_cost() {
    std::cout << "Demo: default-deleter unique_ptr is zero-overhead\n";
    std::cout << "  sizeof(Order*)                 = " << sizeof(Order*) << '\n';
    std::cout << "  sizeof(unique_ptr<Order>)      = " << sizeof(std::unique_ptr<Order>) << '\n';
    std::cout << "  (equal => no space overhead over a raw pointer)\n";
}

void demo_array_form() {
    std::cout << "Demo: unique_ptr<T[]> manages a dynamic array\n";
    std::unique_ptr<int[]> buf = std::make_unique<int[]>(4);
    for (int i = 0; i < 4; ++i) buf[i] = i * i;
    std::cout << "  buf[3]=" << buf[3] << " (delete[] used automatically)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 8: std::unique_ptr and Exclusive Ownership\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "exclusive, move-only ownership",
        "ownership transfer with std::move",
        "reset / release / get semantics",
        "custom deleters (lambda, stateful, pool)",
        "unique_ptr as factory return and class member",
        "zero-overhead vs raw pointer"
    });
    curriculum::demo_exclusive_ownership();
    curriculum::demo_reset_release();
    curriculum::demo_custom_deleter_file();
    curriculum::demo_pool_deleter();
    curriculum::demo_size_cost();
    curriculum::demo_array_form();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. unique_ptr = exclusive ownership; it is move-only, and the move\n"
                 "     transfers the one-owner-one-delete invariant.\n";
    std::cout << "  2. release() surrenders ownership without deleting (caller must free);\n"
                 "     reset() deletes the current pointee and optionally adopts a new one.\n";
    std::cout << "  3. Custom deleters let unique_ptr manage FILE*, sockets, or pool slabs;\n"
                 "     a stateless deleter keeps it pointer-sized.\n";
    std::cout << "  4. Return unique_ptr from factories and hold it as a member (pImpl) to\n"
                 "     express ownership in the type system.\n";
    std::cout << "  5. HFT: unique_ptr with a freelist deleter gives RAII safety with O(1),\n"
                 "     allocation-free teardown on the hot path.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::unique_ptr — exclusive-ownership smart pointer, custom
//   deleters, and move-only semantics
//   https://en.cppreference.com/w/cpp/memory/unique_ptr
// - C++ Core Guidelines R.20/R.21 — use smart pointers for ownership; prefer
//   unique_ptr unless you truly need shared ownership
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rr-unique
// - Scott Meyers, Effective Modern C++, Item 18 — use std::unique_ptr for
//   exclusive-ownership resource management
// - CppCon Back to Basics: Smart Pointers (Arthur O'Dwyer, 2019) — how
//   unique_ptr and shared_ptr work under the hood
//   https://www.youtube.com/watch?v=xGDLkt-jBJ4
// =============================================================================

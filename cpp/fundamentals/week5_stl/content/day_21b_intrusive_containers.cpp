#include <cassert>
#include <cstddef>
#include <iostream>
#include <list>
#include <string>
#include <vector>

/*
Day 21b: Intrusive Containers -- Removing the Allocation From the Data Structure
===============================================================================

Every std container OWNS its elements and allocates for them. `std::list<Order>`
does not store your Orders; it stores *nodes*, and each node is a separate heap
allocation containing {prev, next, Order}. Insert an order, call the allocator.
Cancel it, call the allocator again. On a hot path this is the wrong shape twice
over: the allocation itself has an unbounded tail (a slow path through the
allocator's free lists, or worse, a trip to the kernel for more arena), and the
nodes land wherever the allocator felt like putting them, so traversal is a
random walk that the hardware prefetcher cannot help with.

An INTRUSIVE container inverts the ownership. Instead of the container wrapping
your object in a node, your object carries the node fields itself:

    struct Order {          // the "hook" IS part of the object
        Order* prev; Order* next;
        OrderId id; Price px; Qty qty;
    };

The list is then just the pointers threading through objects you already own and
already allocated (in a pool, an arena, a fixed array -- your choice). Linking an
order costs four pointer writes and ZERO allocations. This is why every serious
order book, every kernel (Linux's `list_head` is exactly this), and every
low-latency framework uses intrusive lists rather than std::list.

THREE THINGS YOU GET, beyond dropping the allocation:

1. O(1) ERASE FROM THE OBJECT ALONE. With std::list you can only erase in O(1)
   if you kept the iterator; otherwise it is an O(N) search. With an intrusive
   list, the object *is* its own iterator -- given `Order&` you can unlink it
   immediately. That is precisely the order-book cancel path: an exchange sends
   you a cancel with an order ID, you look the ID up in a hash map to get the
   Order*, and you unlink it in constant time without touching the price level.

2. ONE OBJECT, MANY LISTS. Give the object two hooks and it can be on two lists
   at once -- its price level's FIFO queue AND its client's open-order list --
   with one copy of the data. With std containers you would need two std::lists
   and either two copies or a list of pointers, which reintroduces the chase.

3. NO SURPRISE COPIES. std::list<Order> copies or moves an Order into the node.
   An intrusive list never touches the payload; it only writes the hook.

WHAT YOU PAY, and you must volunteer this before the interviewer digs for it:

    - OWNERSHIP BECOMES YOURS. The list does not free anything. If an object is
      destroyed while still linked, its neighbours now point into dead memory and
      the corruption surfaces somewhere else entirely. Boost.Intrusive's answer
      is the `auto_unlink` hook, which unlinks in its own destructor -- but
      auto_unlink is INCOMPATIBLE with constant-time size(), because unlinking
      without a list reference cannot decrement a counter the list owns. You pick
      one. That trade is a real Boost.Intrusive design decision and a good thing
      to be able to name.
    - THE HOOK IS IN YOUR TYPE'S LAYOUT. sizeof(Order) grows, the hook shares
      cache lines with your payload, and the container type leaks into your
      domain type's definition.
    - No value semantics: you cannot copy the list and get an independent copy.

This file implements a real intrusive list with tagged hooks so one object sits
on two lists, and measures the allocation counts against std::list.

What you will be able to do after this lesson:
    - Write an intrusive doubly linked list with a sentinel and O(1) unlink.
    - Put one object on two lists using distinct hook tags.
    - State the ownership hazard and the auto_unlink / constant-time-size trade.
    - Justify the design in an order-book interview in allocator terms.

Interview checkpoints:
    - "Design a limit order book." -> hash map ID->Order* for O(1) cancel, and an
      INTRUSIVE FIFO list per price level for price-time priority.
    - "Why not std::list for the price level?" -> one allocation per order, the
      allocator is the tail-latency source, and traversal pointer-chases.
    - "What breaks with intrusive containers?" -> ownership; destroying a linked
      object corrupts its neighbours. Name auto_unlink and its size() trade.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// --- A counting allocator, so "one allocation per insert" is measured ---------
inline std::size_t& alloc_count() {
    static std::size_t n = 0;
    return n;
}

template <class T>
struct CountingAllocator {
    using value_type = T;
    CountingAllocator() noexcept = default;
    // Implicit on purpose: the container rebinds this to its internal node type.
    template <class U>
    CountingAllocator(const CountingAllocator<U>&) noexcept {}  // NOLINT

    T* allocate(std::size_t n) {
        ++alloc_count();
        return static_cast<T*>(::operator new(n * sizeof(T)));
    }
    void deallocate(T* p, std::size_t) noexcept { ::operator delete(p); }

    template <class U>
    bool operator==(const CountingAllocator<U>&) const noexcept { return true; }
};


// --- The hook ----------------------------------------------------------------
// Tagged so a single type can inherit several hooks and be on several lists.
// This is Boost.Intrusive's "base hook" shape, and the tag is what makes the
// two base subobjects distinguishable to the compiler.
template <class Tag>
struct ListHook {
    ListHook* prev = nullptr;
    ListHook* next = nullptr;
    bool linked() const { return prev != nullptr; }
};

// --- The list ----------------------------------------------------------------
// A circular list with a SENTINEL node. The sentinel means insert and unlink
// have no special cases for "empty" or "at the ends" -- no branches on the hot
// path, which is the same reason the Linux kernel's list_head is circular.
template <class T, class Tag>
class IntrusiveList {
public:
    using Hook = ListHook<Tag>;

    IntrusiveList() { sentinel_.prev = sentinel_.next = &sentinel_; }

    // Non-copyable: the hooks live in the elements, so a copy would need to
    // decide what to do with objects it does not own. It cannot.
    IntrusiveList(const IntrusiveList&) = delete;
    IntrusiveList& operator=(const IntrusiveList&) = delete;

    // ZERO allocations. Four pointer writes.
    void push_back(T& x) {
        Hook& h = hook(x);
        assert(!h.linked() && "already on a list with this tag");
        h.prev = sentinel_.prev;
        h.next = &sentinel_;
        sentinel_.prev->next = &h;
        sentinel_.prev = &h;
        ++size_;
    }

    // O(1) FROM THE OBJECT ITSELF -- no iterator, no search. This is the whole
    // point for an order-book cancel.
    void unlink(T& x) {
        Hook& h = hook(x);
        assert(h.linked() && "not on a list with this tag");
        h.prev->next = h.next;
        h.next->prev = h.prev;
        h.prev = h.next = nullptr;
        --size_;
    }

    bool empty() const { return size_ == 0; }
    std::size_t size() const { return size_; }

    T& front() {
        assert(!empty());
        return owner(sentinel_.next);
    }

    template <class F>
    void for_each(F&& f) {
        // Stop at the sentinel: it is a bare Hook, NOT part of a T, so it must
        // never be downcast. Everything else is a real element.
        for (Hook* h = sentinel_.next; h != &sentinel_; h = h->next) {
            f(owner(h));
        }
    }

private:
    static Hook& hook(T& x) { return static_cast<Hook&>(x); }
    // Legal downcast: h really points at the Hook base subobject of a T.
    static T& owner(Hook* h) { return static_cast<T&>(*h); }

    Hook sentinel_;
    std::size_t size_ = 0;
};


// --- The domain type ---------------------------------------------------------
// Two tags -> two independent hooks -> this Order can sit on its price level's
// FIFO queue and on its client's open-order list simultaneously, one copy.
struct ByPrice {};
struct ByClient {};

struct Order : ListHook<ByPrice>, ListHook<ByClient> {
    int id = 0;
    int qty = 0;
    std::string client;

    Order(int i, int q, std::string c)
        : id(i), qty(q), client(std::move(c)) {}

    ~Order() {
        // The production discipline: assert you are not destroying a linked
        // object. Without this the corruption shows up in an unrelated
        // traversal hours later. Boost.Intrusive's auto_unlink hook automates
        // it -- at the cost of constant-time size().
        assert(!ListHook<ByPrice>::linked() && "destroyed while on a price list");
        assert(!ListHook<ByClient>::linked() && "destroyed while on a client list");
    }
};


// --- Demos -------------------------------------------------------------------

void demo_allocation_count() {
    std::cout << "Demo 1: allocations -- std::list vs intrusive\n";
    constexpr int kN = 1000;

    // std::list<Order>: one node allocation per push_back, forever.
    {
        std::list<Order, CountingAllocator<Order>> lst;
        const std::size_t before = alloc_count();
        for (int i = 0; i < kN; ++i) lst.emplace_back(i, 10, "C1");
        std::cout << "  std::list<Order>:  " << (alloc_count() - before)
                  << " allocations for " << kN << " inserts\n";
    }

    // Intrusive: the objects already exist (here in one vector; in production a
    // slab or object pool). Linking them allocates nothing at all.
    {
        std::vector<Order> pool;
        pool.reserve(kN);                       // the ONLY allocation
        for (int i = 0; i < kN; ++i) pool.emplace_back(i, 10, "C1");

        IntrusiveList<Order, ByPrice> level;
        const std::size_t before = alloc_count();
        for (auto& o : pool) level.push_back(o);
        std::cout << "  IntrusiveList:     " << (alloc_count() - before)
                  << " allocations for " << kN << " inserts"
                  << "  (list size=" << level.size() << ")\n";

        // Unlink everything before the pool dies -- see Demo 4.
        while (!level.empty()) level.unlink(level.front());
    }

    std::cout << "  The allocator is the largest source of tail latency in most\n"
                 "  hot paths. An intrusive list simply does not call it.\n";
}

void demo_o1_cancel_from_the_object() {
    std::cout << "Demo 2: O(1) cancel given only the Order (the order-book path)\n";
    std::vector<Order> pool;
    pool.reserve(5);
    for (int i = 1; i <= 5; ++i) pool.emplace_back(i, i * 100, "C1");

    IntrusiveList<Order, ByPrice> level;
    for (auto& o : pool) level.push_back(o);

    std::cout << "  price level FIFO before cancel: ";
    level.for_each([](Order& o) { std::cout << o.id << ' '; });
    std::cout << "(size=" << level.size() << ")\n";

    // The exchange cancels order 3. In a real book a hash map ID->Order* gets us
    // here in O(1); the unlink itself is O(1) and never walks the level.
    Order& victim = pool[2];
    level.unlink(victim);

    std::cout << "  after unlink(order 3):          ";
    level.for_each([](Order& o) { std::cout << o.id << ' '; });
    std::cout << "(size=" << level.size() << ")\n";
    std::cout << "  std::list can only match this if you STORED the iterator at\n"
                 "  insert time; otherwise erase is an O(N) search of the level.\n";

    while (!level.empty()) level.unlink(level.front());
}

void demo_two_lists_one_object() {
    std::cout << "Demo 3: one object, two lists (distinct hook tags)\n";
    std::vector<Order> pool;
    pool.reserve(4);
    pool.emplace_back(1, 100, "ALICE");
    pool.emplace_back(2, 200, "BOB");
    pool.emplace_back(3, 300, "ALICE");
    pool.emplace_back(4, 400, "BOB");

    IntrusiveList<Order, ByPrice> level;      // the price level's FIFO
    IntrusiveList<Order, ByClient> alice;     // ALICE's open orders

    for (auto& o : pool) {
        level.push_back(o);
        if (o.client == "ALICE") alice.push_back(o);
    }

    std::cout << "  price level (all):   ";
    level.for_each([](Order& o) { std::cout << o.id << ' '; });
    std::cout << '\n';
    std::cout << "  ALICE's open orders: ";
    alice.for_each([](Order& o) { std::cout << o.id << ' '; });
    std::cout << '\n';
    std::cout << "  Same Order objects, no duplication, no pointer indirection.\n"
                 "  'Cancel all of ALICE's orders' now walks ALICE's list and\n"
                 "  unlinks each from the price level in O(1) -- the mass-cancel\n"
                 "  path every exchange gateway needs.\n";

    // Mass cancel, exercising exactly that path.
    while (!alice.empty()) {
        Order& o = alice.front();
        alice.unlink(o);
        level.unlink(o);
    }
    std::cout << "  after ALICE mass-cancel, level: ";
    level.for_each([](Order& o) { std::cout << o.id << ' '; });
    std::cout << "(size=" << level.size() << ")\n";

    while (!level.empty()) level.unlink(level.front());
}

void demo_ownership_hazard() {
    std::cout << "Demo 4: ownership is now YOURS (the failure mode)\n";
    std::cout <<
        "  The list stores no elements and frees nothing. Destroying a linked\n"
        "  object leaves its neighbours pointing at dead memory, and the crash\n"
        "  surfaces in an unrelated traversal much later.\n"
        "  Three defences, in increasing order of automation:\n"
        "    1. assert(!linked()) in the destructor  <- what Order does here;\n"
        "       every demo above unlinks before its pool goes out of scope.\n"
        "    2. an RAII owner that unlinks in its own destructor.\n"
        "    3. Boost.Intrusive's auto_unlink hook -- unlinks itself, but is\n"
        "       INCOMPATIBLE with constant-time size(), because unlinking\n"
        "       without a list reference cannot decrement the list's counter.\n"
        "  Being able to state that trade is the signal that you have actually\n"
        "  used Boost.Intrusive rather than read about it.\n";

    // Show the safe pattern working: unlink, then destroy. The destructor
    // assertions in ~Order fire if this discipline is ever broken.
    {
        std::vector<Order> pool;
        pool.reserve(2);
        pool.emplace_back(1, 100, "C1");
        pool.emplace_back(2, 200, "C1");
        IntrusiveList<Order, ByPrice> level;
        for (auto& o : pool) level.push_back(o);
        while (!level.empty()) level.unlink(level.front());   // discipline
    }
    std::cout << "  (clean teardown: all hooks unlinked before the pool died)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 21b: Intrusive Containers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "std containers own and allocate; intrusive containers do neither",
        "the hook lives in your type; the list is just threaded pointers",
        "O(1) unlink from the object alone -- the order-book cancel path",
        "tagged hooks: one object on several lists at once",
        "circular sentinel: no special cases, no branches at the ends",
        "the cost: ownership, layout intrusion, auto_unlink vs O(1) size()"
    });
    curriculum::demo_allocation_count();
    std::cout << '\n';
    curriculum::demo_o1_cancel_from_the_object();
    std::cout << '\n';
    curriculum::demo_two_lists_one_object();
    std::cout << '\n';
    curriculum::demo_ownership_hazard();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. std::list<T> allocates one node per element. An intrusive list\n"
        "     allocates nothing -- the hook is already inside your object.\n"
        "  2. That matters because the ALLOCATOR is the dominant tail-latency\n"
        "     source in most hot paths, not the pointer arithmetic.\n"
        "  3. Erase is O(1) given only the object -- no iterator to keep, no\n"
        "     search. This is why order books use intrusive FIFOs per price\n"
        "     level plus a hash map from order ID to Order*.\n"
        "  4. Tagged hooks put one object on several lists at once with a single\n"
        "     copy of the data (price level + client open orders).\n"
        "  5. A circular sentinel removes the empty/end special cases, which is\n"
        "     why the Linux kernel's list_head is shaped this way.\n"
        "  6. You now own lifetime. Destroying a linked object corrupts its\n"
        "     neighbours. Boost.Intrusive's auto_unlink automates it but gives\n"
        "     up constant-time size() -- know that trade by name.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Boost.Intrusive — "Intrusive and non-intrusive containers": the canonical
//   write-up of the trade-offs, base vs member hooks, and the auto_unlink /
//   constant-time-size incompatibility.
//   https://www.boost.org/doc/libs/release/doc/html/intrusive/intrusive_vs_nontrusive.html
// - Boost.Intrusive — safe_link / auto_unlink hook modes: what each checks and
//   what each costs.
//   https://www.boost.org/doc/libs/release/doc/html/intrusive/safe_hook.html
// - Linux kernel — include/linux/list.h: `struct list_head`, the circular
//   sentinel list this file mirrors, plus the container_of trick used when the
//   hook is a member rather than a base.
//   https://github.com/torvalds/linux/blob/master/include/linux/list.h
// - Bjarne Stroustrup, "Are lists evil?" (C++ Core Guidelines FAQ) — why
//   std::list loses to std::vector even on insert-in-the-middle; the same cache
//   argument is why an intrusive list must be paired with pooled storage to pay
//   off.
//   https://isocpp.org/blog/2014/06/stroustrup-lists
// =============================================================================

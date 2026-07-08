#include <atomic>
#include <cstdint>
#include <iostream>
#include <optional>
#include <string>
#include <thread>
#include <vector>

/*
Day 42: The Treiber Lock-Free Stack
===================================

A lock-free stack lets many threads push and pop with no mutex: threads never
block each other, and the whole system always makes progress even if any single
thread is paused mid-operation. The classic design is the *Treiber stack*
(R. K. Treiber, 1986): a singly linked list whose `head` pointer is a single
`std::atomic<Node*>`, updated with a compare-and-swap (CAS) retry loop.

The mental model: to push, you build a new node, point its `next` at whatever
`head` currently is, then atomically swing `head` to your node -- but ONLY if
`head` hasn't changed since you looked. If another thread beat you to it, the
CAS fails, hands you the new `head`, and you retry. That "read, prepare, swap-
if-unchanged, else retry" shape is the heartbeat of almost all lock-free code.

Two things make this genuinely hard, and interviews always probe them:

  1. Memory ordering. The successful push must *publish* the new node's `next`
     field to a concurrent popper. We use release on the store side and acquire
     on the load side so the popper that sees our node also sees a fully
     constructed node (a happens-before edge), not garbage.

  2. Memory reclamation + ABA. A popper reads `head`, plans to swing it to
     `head->next`, but between the read and the CAS another thread could pop
     that node and `delete` it -- now the popper dereferences freed memory. And
     even pointer values can be recycled: `head` goes A -> B -> A, the CAS sees
     "A, unchanged!" and succeeds wrongly. This is the ABA problem. Naively
     calling `delete` in pop() is UNSAFE under concurrent poppers. Real systems
     fix it with hazard pointers, epoch-based reclamation, or RCU. We show the
     hazard clearly rather than hiding it.

What you will be able to do after this lesson:
    - Implement push() with a release CAS retry loop and explain every ordering.
    - Implement pop() and articulate exactly why immediate delete is unsafe.
    - Reproduce the ABA problem deterministically and name three fixes.
    - Choose weak vs strong compare_exchange correctly and say why.

Interview checkpoints:
    - "Implement a Treiber stack. Why compare_exchange_weak, not strong?"
    - "Where is the linearization point of push? of pop?"
    - "Your lock-free stack use-after-frees under load -- walk me through why."
*/


namespace curriculum {

// --- A correct Treiber stack (push is fully safe; pop's reclamation caveat is
//     documented and demonstrated below) --------------------------------------
template <class T>
class TreiberStack {
public:
    TreiberStack() = default;
    TreiberStack(const TreiberStack&) = delete;
    TreiberStack& operator=(const TreiberStack&) = delete;

    void push(T value) {
        Node* n = new Node(std::move(value));
        // Read the current head as our node's successor. relaxed is fine: we do
        // not yet publish anything, and the CAS below re-reads on failure.
        n->next = head_.load(std::memory_order_relaxed);
        // Swing head to n. On SUCCESS use release so a popper that acquire-loads
        // head sees a fully constructed n (n->value, n->next). On FAILURE,
        // compare_exchange writes the fresh head back into n->next for us, and
        // we retry. weak is correct here: a spurious failure just loops again,
        // and weak is cheaper than strong on LL/SC architectures (ARM/Power).
        while (!head_.compare_exchange_weak(n->next, n,
                                            std::memory_order_release,
                                            std::memory_order_relaxed)) {
            // n->next now holds the updated head; loop and try again.
        }
    }

    // Returns nullopt if empty. SAFE only when no other thread can pop the same
    // node concurrently (see demo_reclamation_hazard). This is the textbook
    // Treiber pop; production code adds hazard pointers/epochs before delete.
    std::optional<T> pop() {
        // acquire so we synchronize-with the release in push(): if we observe a
        // node, we observe its fully written fields.
        Node* old = head_.load(std::memory_order_acquire);
        while (old != nullptr &&
               !head_.compare_exchange_weak(old, old->next,
                                            std::memory_order_acquire,
                                            std::memory_order_relaxed)) {
            // old was refreshed to the current head; retry with the new head.
        }
        if (old == nullptr) return std::nullopt;
        T value = std::move(old->value);
        delete old;  // <-- the reclamation hazard lives here (see below).
        return value;
    }

    // Non-thread-safe size, for single-threaded verification only.
    std::size_t unsafe_size() const {
        std::size_t n = 0;
        for (Node* p = head_.load(); p; p = p->next) ++n;
        return n;
    }

    ~TreiberStack() {
        Node* p = head_.load();
        while (p) { Node* nx = p->next; delete p; p = nx; }
    }

private:
    struct Node {
        T value;
        Node* next{nullptr};
        explicit Node(T v) : value(std::move(v)) {}
    };
    std::atomic<Node*> head_{nullptr};
};

// --- Demo 1: many producers push concurrently; then one consumer drains -------
// This workload is SAFE for the naive stack: pushes race each other (fine), and
// the single-threaded drain has no concurrent popper, so delete is safe. It
// proves push()'s CAS loop loses no elements under contention.
void demo_concurrent_push() {
    std::cout << "Demo 1: 8 producers x 1000 pushes, then single-threaded drain\n";
    TreiberStack<int> stack;
    constexpr int kProducers = 8;
    constexpr int kPer = 1000;

    std::vector<std::thread> producers;
    for (int t = 0; t < kProducers; ++t) {
        producers.emplace_back([&stack, t] {
            for (int i = 0; i < kPer; ++i) stack.push(t * kPer + i);
        });
    }
    for (auto& th : producers) th.join();

    long long sum = 0;
    long long count = 0;
    while (auto v = stack.pop()) { sum += *v; ++count; }

    // Every pushed value 0..(kProducers*kPer-1) should appear exactly once.
    const long long n = static_cast<long long>(kProducers) * kPer;
    const long long expected_sum = n * (n - 1) / 2;
    std::cout << "  popped " << count << " items (expected " << n << "), sum="
              << sum << " (expected " << expected_sum << ") -> "
              << (count == n && sum == expected_sum ? "OK, no lost pushes\n"
                                                    : "MISMATCH\n");
}

// --- Demo 2: the reclamation hazard, explained --------------------------------
// We do NOT run a racy multi-consumer delete loop (it would be undefined
// behavior and might merely *appear* to work). Instead we narrate the exact
// interleaving that breaks the naive pop(), so the reader knows why production
// code needs hazard pointers/epochs.
void demo_reclamation_hazard() {
    std::cout << "Demo 2: why naive pop() is unsafe with concurrent consumers\n";
    std::cout <<
        "  T1: old = head            (old -> node A)\n"
        "  T2: pops A, delete A      (A is now freed memory)\n"
        "  T1: reads old->next       (USE-AFTER-FREE: A was deleted)\n"
        "  Fix: publish 'I am reading A' via a hazard pointer so T2 defers the\n"
        "       delete until no reader holds A; or use epoch-based reclamation\n"
        "       / RCU; or an atomic<shared_ptr<Node>> stack (simpler, slower).\n";
}

// --- Demo 3: the ABA problem, made deterministic ------------------------------
// ABA: a CAS checks a value, not a history. If head goes A -> B -> A between a
// popper's read and its CAS, the CAS sees "still A" and succeeds -- but the A it
// swaps in was recycled and its next pointer is now stale. We simulate the
// interleaving step by step so it is reproducible, not timing-dependent.
void demo_aba_problem() {
    std::cout << "Demo 3: ABA -- a CAS on a recycled pointer succeeds wrongly\n";

    struct N { const char* id; N* next; };
    N a{"A", nullptr}, b{"B", nullptr}, c{"C", nullptr};
    a.next = &c;                       // initial stack: A -> C
    std::atomic<N*> head{&a};

    // Popper reads head (A) and snapshots desired = A->next (C): "if I win the
    // CAS, head becomes C." Then it STALLS before doing the CAS.
    N* expected = head.load();         // expected == &a
    N* desired  = expected->next;      // desired  == &c

    // Meanwhile other threads mutate the stack and RECYCLE node A:
    head.store(&b);                    // (conceptually) A popped, head = B
    a.next = &b;                       // node A reused and re-pushed above B ...
    head.store(&a);                    // ... head = A again, but now A->next = B

    // Popper wakes and runs its CAS. head==&a and expected==&a, so it SUCCEEDS,
    // wrongly setting head to the stale desired (&c) and losing B entirely.
    bool cas_ok = head.compare_exchange_strong(expected, desired);
    std::cout << "  CAS saw head=='A' and succeeded=" << std::boolalpha << cas_ok
              << "; head is now '" << head.load()->id
              << "' -- but node B was silently lost (stale next). That is ABA.\n";
    std::cout <<
        "  Fixes: tagged/versioned pointer (CAS a {ptr,counter} pair so the tag\n"
        "  differs after reuse), or DCAS, or hazard pointers/epochs that prevent\n"
        "  the node from being reused while a reader holds it.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 42: The Treiber Lock-Free Stack\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_concurrent_push();
    std::cout << '\n';
    curriculum::demo_reclamation_hazard();
    std::cout << '\n';
    curriculum::demo_aba_problem();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Treiber stack = linked list + atomic<Node*> head + CAS retry loop.\n"
        "  2. push: release on success publishes the node; weak CAS retries on\n"
        "     spurious/real failure and re-reads head into node->next for free.\n"
        "  3. pop: acquire load synchronizes-with push's release. The retry loop\n"
        "     re-reads head on every failed CAS.\n"
        "  4. Immediate delete in pop() is a use-after-free under concurrent\n"
        "     poppers -- the reclamation problem. Fix with hazard pointers,\n"
        "     epoch-based reclamation, RCU, or atomic<shared_ptr>.\n"
        "  5. ABA: CAS checks a value, not a history. Defeat it with a versioned\n"
        "     pointer, DCAS, or a reclamation scheme that blocks node reuse.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Wikipedia: Treiber stack — the canonical CAS-on-head lock-free stack and
//   its push/pop retry loop —
//   https://en.wikipedia.org/wiki/Treiber_stack
// - Wikipedia: ABA problem — why a CAS can succeed on stale state, and the
//   tagged-pointer and hazard-pointer fixes —
//   https://en.wikipedia.org/wiki/ABA_problem
// - Preshing — "An Introduction to Lock-Free Programming" — the memory-order
//   and CAS foundations this stack relies on —
//   https://preshing.com/20120612/an-introduction-to-lock-free-programming/
// =============================================================================

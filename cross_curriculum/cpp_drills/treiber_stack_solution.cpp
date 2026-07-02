// treiber_stack_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread treiber_stack_solution.cpp
//
// Drill: a lock-free (Treiber) stack. A singly linked list whose head is a
// std::atomic<Node*> updated with a compare-and-swap retry loop -- the heartbeat
// of almost all lock-free code. Asked at HRT, Jump, Optiver/IMC, Citadel
// Securities, Tower, Headlands, Flow Traders.
//
// Reference logic mirrors cpp/concurrency/.../day_42_lock_free_stack.cpp.
//
// RECLAMATION NOTE (interview gold): the naive pop() below calls delete, which
// is a use-after-free under CONCURRENT poppers (a second popper can free the
// node between your head-load and your CAS). Production code fixes this with
// hazard pointers / epoch reclamation / RCU. So the stress test here uses the
// SAFE workload the interviewer accepts: many concurrent PUSHERS, then a single-
// threaded drain (no concurrent popper -> delete is safe). It proves the push
// CAS loop loses nothing under contention.

#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <optional>
#include <thread>
#include <utility>
#include <vector>

namespace drill {

template <class T>
class TreiberStack {
public:
    TreiberStack() = default;
    TreiberStack(const TreiberStack&) = delete;
    TreiberStack& operator=(const TreiberStack&) = delete;

    void push(T value) {
        Node* n = new Node(std::move(value));
        // relaxed load: we publish nothing yet, and the CAS re-reads on failure.
        n->next = head_.load(std::memory_order_relaxed);
        // release on success: a popper that acquire-loads head sees a fully
        // constructed n. weak: a spurious failure just loops (and rewrites n->next).
        while (!head_.compare_exchange_weak(n->next, n,
                                            std::memory_order_release,
                                            std::memory_order_relaxed)) {
            // n->next now holds the refreshed head; retry.
        }
    }

    // SAFE only with no concurrent popper (see the reclamation note above).
    std::optional<T> pop() {
        Node* old = head_.load(std::memory_order_acquire);   // synchronize-with push
        while (old != nullptr &&
               !head_.compare_exchange_weak(old, old->next,
                                            std::memory_order_acquire,
                                            std::memory_order_relaxed)) {
            // old refreshed to current head; retry.
        }
        if (old == nullptr) return std::nullopt;
        T value = std::move(old->value);
        delete old;                                          // safe: no concurrent popper
        return value;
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

}  // namespace drill

static void tests() {
    using drill::TreiberStack;

    // Single-threaded LIFO sanity.
    {
        TreiberStack<int> s;
        assert(s.pop() == std::nullopt);
        s.push(1); s.push(2); s.push(3);
        assert(s.pop() == 3);
        assert(s.pop() == 2);
        assert(s.pop() == 1);
        assert(s.pop() == std::nullopt);
    }

    // Concurrent pushers, then a single-threaded drain: nothing lost, no dup.
    {
        TreiberStack<int> s;
        constexpr int kProducers = 8;
        constexpr int kPer = 1000;

        std::vector<std::thread> producers;
        producers.reserve(kProducers);
        for (int t = 0; t < kProducers; ++t) {
            producers.emplace_back([&s, t] {
                for (int i = 0; i < kPer; ++i) s.push(t * kPer + i);
            });
        }
        for (auto& th : producers) th.join();

        long long sum = 0, count = 0;
        while (auto v = s.pop()) { sum += *v; ++count; }   // drain terminates (no more nodes)

        const long long n = static_cast<long long>(kProducers) * kPer;
        assert(count == n && "lost or duplicated a pushed value under contention");
        assert(sum == n * (n - 1) / 2 && "checksum mismatch: a push was dropped");
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

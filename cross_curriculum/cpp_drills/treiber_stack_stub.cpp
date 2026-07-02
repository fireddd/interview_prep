// treiber_stack_stub.cpp -- YOUR DRILL (implement, then compile & run)
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread treiber_stack_stub.cpp
//
// Implement a lock-free (Treiber) stack: a singly linked list whose head is a
// std::atomic<Node*> updated with a compare-and-swap retry loop.
// Target: ~15 minutes. Firms: HRT, Jump, Optiver/IMC, Citadel Securities.
//
// RECLAMATION NOTE (interview gold): a naive pop() that calls delete is a
// use-after-free under CONCURRENT poppers. The test uses the SAFE workload the
// interviewer accepts: many concurrent PUSHERS, then a single-threaded drain
// (no concurrent popper -> delete is safe). Be ready to name the fixes: hazard
// pointers, epoch-based reclamation, RCU.
//
// Hints:
//   push: n = new Node(v); n->next = head_.load(relaxed);
//         while(!head_.compare_exchange_weak(n->next, n, release, relaxed)) {}
//   pop:  old = head_.load(acquire);
//         while(old && !head_.compare_exchange_weak(old, old->next, acquire, relaxed)) {}
//         if(!old) return nullopt; move value out; delete old; return value;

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
        // TODO(you): build a node and CAS it onto head_ (release on success).
        (void)value;
    }

    // SAFE only with no concurrent popper (see the reclamation note above).
    std::optional<T> pop() {
        // TODO(you): CAS head_ to head_->next (acquire); return the popped value.
        return std::nullopt;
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
        while (auto v = s.pop()) { sum += *v; ++count; }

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

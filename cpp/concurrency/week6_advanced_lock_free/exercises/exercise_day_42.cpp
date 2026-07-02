#include <atomic>
#include <cassert>
#include <cstdio>
#include <optional>
#include <thread>
#include <vector>

/*
Exercise -- Day 42: Implement the Treiber lock-free stack
=========================================================

Fill in push() and pop() below so the asserts in tests() pass. Study
content/day_42_lock_free_stack.cpp first, then implement from memory.

Rules to get right:
  - push: create the node, set next to the current head, then CAS head to your
    node with memory_order_release on success; retry while the CAS fails (the
    failed CAS reloads the current head into your node's next for you).
  - pop: acquire-load head, then CAS head to head->next, retrying on failure;
    return nullopt when the stack is empty.

Quiz:
Q1: Why compare_exchange_WEAK rather than strong in the retry loop?
A1: weak may fail spuriously but is cheaper on LL/SC CPUs (ARM/Power); the loop
    already retries, so spurious failures cost nothing.
Q2: Why is push's successful CAS a release, and pop's load an acquire?
A2: release publishes the fully-built node; the paired acquire guarantees a
    popper that observes the node also observes its value/next (happens-before).
Q3: Why is the test's drain single-threaded?
A3: the naive pop() delete is a use-after-free under CONCURRENT poppers; a
    single-threaded drain avoids that so we can test push under contention.
*/

namespace curriculum {

template <class T>
class TreiberStack {
public:
    TreiberStack() = default;
    TreiberStack(const TreiberStack&) = delete;
    TreiberStack& operator=(const TreiberStack&) = delete;

    void push(T value) {
        Node* n = new Node(std::move(value));
        // TODO(you): point n->next at the current head, then CAS head to n with
        // release-on-success, retrying until it succeeds.
        (void)n;  // remove once implemented
    }

    std::optional<T> pop() {
        // TODO(you): acquire-load head; CAS head to head->next retrying on
        // failure; return the value, or nullopt if empty.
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

}  // namespace curriculum

static void tests() {
    using curriculum::TreiberStack;
    TreiberStack<int> s;
    assert(s.pop() == std::nullopt);
    s.push(1); s.push(2); s.push(3);
    assert(s.pop() == 3);
    assert(s.pop() == 2);
    assert(s.pop() == 1);
    assert(s.pop() == std::nullopt);

    TreiberStack<int> big;
    constexpr int kThreads = 8, kPer = 2000;
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t)
        ts.emplace_back([&big, t] { for (int i = 0; i < kPer; ++i) big.push(t * kPer + i); });
    for (auto& th : ts) th.join();
    long long sum = 0, count = 0;
    while (auto v = big.pop()) { sum += *v; ++count; }
    const long long n = (long long)kThreads * kPer;
    assert(count == n);
    assert(sum == n * (n - 1) / 2);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

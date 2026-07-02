#include <atomic>
#include <cassert>
#include <cstdio>
#include <optional>
#include <thread>
#include <vector>

/*
Reference solution -- Day 42: Treiber lock-free stack.
push(): build node, point next at head, release-CAS head to node, retry on fail.
pop():  acquire-load head, CAS head to head->next, read value, (deferred) delete.
Test workload is push-concurrent / drain-single-threaded, which is safe for the
naive reclamation (no concurrent pop). See content/day_42 for the full write-up.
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
        n->next = head_.load(std::memory_order_relaxed);
        while (!head_.compare_exchange_weak(n->next, n,
                   std::memory_order_release, std::memory_order_relaxed)) {
        }
    }

    std::optional<T> pop() {
        Node* old = head_.load(std::memory_order_acquire);
        while (old && !head_.compare_exchange_weak(old, old->next,
                          std::memory_order_acquire, std::memory_order_relaxed)) {
        }
        if (!old) return std::nullopt;
        T v = std::move(old->value);
        delete old;
        return v;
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
    // 1) single-threaded LIFO
    TreiberStack<int> s;
    assert(s.pop() == std::nullopt);
    s.push(1); s.push(2); s.push(3);
    assert(s.pop() == 3);
    assert(s.pop() == 2);
    assert(s.pop() == 1);
    assert(s.pop() == std::nullopt);

    // 2) concurrent push, single-threaded drain: no lost items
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

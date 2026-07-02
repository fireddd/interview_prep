#include <atomic>
#include <cassert>
#include <cstdio>
#include <optional>
#include <thread>
#include <vector>

/*
Reference solution -- Day 43: the Michael-Scott lock-free MPMC FIFO.
A dummy node keeps head/tail non-null; enqueue links n into tail->next (release)
then swings tail forward, with lagging tails HELPED by whichever thread notices.
dequeue reads next->value before CAS-ing head forward, then retires the old dummy.
Reclamation is DEFERRED to a lock-free retired list freed in the destructor, which
makes the MPMC workload use-after-free-safe (production uses hazard pointers/epochs).
head/tail loads are acquire to pair with enqueue's release stores.
*/

namespace curriculum {

template <class T>
class MichaelScottQueue {
public:
    MichaelScottQueue() {
        Node* dummy = new Node();
        head_.store(dummy, std::memory_order_relaxed);
        tail_.store(dummy, std::memory_order_relaxed);
    }
    MichaelScottQueue(const MichaelScottQueue&) = delete;
    MichaelScottQueue& operator=(const MichaelScottQueue&) = delete;

    void enqueue(T v) {
        Node* n = new Node(std::move(v));
        while (true) {
            Node* tail = tail_.load(std::memory_order_acquire);
            Node* next = tail->next.load(std::memory_order_acquire);
            if (tail == tail_.load(std::memory_order_acquire)) {   // tail consistent?
                if (next == nullptr) {
                    if (tail->next.compare_exchange_weak(next, n,
                            std::memory_order_release,
                            std::memory_order_relaxed)) {
                        tail_.compare_exchange_strong(tail, n,
                            std::memory_order_release,
                            std::memory_order_relaxed);
                        return;
                    }
                } else {
                    tail_.compare_exchange_strong(tail, next,   // tail lagged: help
                        std::memory_order_release,
                        std::memory_order_relaxed);
                }
            }
        }
    }

    std::optional<T> dequeue() {
        while (true) {
            Node* head = head_.load(std::memory_order_acquire);
            Node* tail = tail_.load(std::memory_order_acquire);
            Node* next = head->next.load(std::memory_order_acquire);
            if (head == head_.load(std::memory_order_acquire)) {   // head consistent?
                if (head == tail) {
                    if (next == nullptr) return std::nullopt;      // truly empty
                    tail_.compare_exchange_strong(tail, next,      // tail lagged: help
                        std::memory_order_release,
                        std::memory_order_relaxed);
                } else {
                    T value = *next->value;                        // read BEFORE CAS
                    if (head_.compare_exchange_weak(head, next,
                            std::memory_order_release,
                            std::memory_order_relaxed)) {
                        retire(head);                              // defer the free
                        return value;
                    }
                }
            }
        }
    }

    ~MichaelScottQueue() {
        Node* p = head_.load(std::memory_order_relaxed);
        while (p) { Node* nx = p->next.load(std::memory_order_relaxed); delete p; p = nx; }
        Node* r = retired_.load(std::memory_order_relaxed);
        while (r) { Node* nx = r->retire_next; delete r; r = nx; }
    }

private:
    struct Node {
        std::optional<T> value;                 // empty on the dummy node
        std::atomic<Node*> next{nullptr};
        Node* retire_next{nullptr};             // used only after retirement
        Node() = default;
        explicit Node(T v) : value(std::move(v)) {}
    };

    void retire(Node* n) {
        n->retire_next = retired_.load(std::memory_order_relaxed);
        while (!retired_.compare_exchange_weak(n->retire_next, n,
                   std::memory_order_release, std::memory_order_relaxed)) {
        }
    }

    std::atomic<Node*> head_{nullptr};
    std::atomic<Node*> tail_{nullptr};
    std::atomic<Node*> retired_{nullptr};
};

}  // namespace curriculum

static void tests() {
    using curriculum::MichaelScottQueue;

    // 1) single-threaded FIFO
    MichaelScottQueue<int> q;
    assert(q.dequeue() == std::nullopt);
    q.enqueue(1); q.enqueue(2); q.enqueue(3);
    assert(q.dequeue() == 1);
    assert(q.dequeue() == 2);
    assert(q.dequeue() == 3);
    assert(q.dequeue() == std::nullopt);

    // 2) MPMC: producers enqueue disjoint ranges; consumers drain to the total.
    MichaelScottQueue<int> mq;
    constexpr int kProducers = 4, kConsumers = 4, kPer = 5000;
    const int total = kProducers * kPer;
    std::atomic<int> popped{0};
    std::atomic<long long> sum{0};
    std::vector<std::thread> threads;
    for (int p = 0; p < kProducers; ++p)
        threads.emplace_back([&mq, p] {
            for (int i = 0; i < kPer; ++i) mq.enqueue(p * kPer + i);
        });
    for (int c = 0; c < kConsumers; ++c)
        threads.emplace_back([&] {
            long long local = 0;
            while (popped.load(std::memory_order_relaxed) < total) {
                if (auto v = mq.dequeue()) {
                    local += *v;
                    popped.fetch_add(1, std::memory_order_relaxed);
                }
            }
            sum.fetch_add(local, std::memory_order_relaxed);
        });
    for (auto& t : threads) t.join();
    const long long n = total;
    assert(popped.load() == total);
    assert(sum.load() == n * (n - 1) / 2);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

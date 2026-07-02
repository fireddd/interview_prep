#include <atomic>
#include <cassert>
#include <cstdio>
#include <optional>
#include <thread>
#include <vector>

/*
Exercise -- Day 43: The Michael-Scott lock-free queue (MPMC FIFO)
================================================================

Fill in enqueue() and dequeue() so the asserts in tests() pass. Study
content/day_43_lock_free_queue.cpp first. The queue always holds a DUMMY node, so
head/tail are never null and "empty" is head==tail with head->next==null.

Rules to get right:
  - enqueue (link-then-swing): loop; load tail and tail->next (acquire). If tail
    is still current: when next==null, CAS n into tail->next (release); on success
    swing tail forward to n (strong CAS, ok to fail) and return. When next!=null
    the tail lagged -- HELP by swinging tail to next, then retry.
  - dequeue: loop; load head, tail, head->next (acquire). If head==tail: return
    nullopt when next==null (empty), else help swing tail forward. Otherwise read
    next->value BEFORE CAS-ing head forward to next; on success retire the old
    dummy and return the value.
  - Reclamation is deferred: retire() parks the old node on a lock-free list freed
    only in the destructor (after all threads join). Immediate delete would be a
    use-after-free under concurrent dequeuers; retire() is already provided.

Quiz:
Q1: Why must the queue keep a dummy node at all times?
A1: it guarantees head and tail are never null, so "empty" is a single condition
    (head==tail && head->next==null) instead of a two-pointer race that no single
    atomic can update consistently.
Q2: Why does a dequeuer read next->value BEFORE moving head?
A2: once head advances, another dequeuer can retire that node; reading the value
    first makes the operation correct regardless of who wins the head CAS.
Q3: Why is deferring frees to the destructor safe here but a naive delete is not?
A3: a concurrent dequeuer may still be dereferencing a node you just unlinked;
    keeping it alive until every thread has joined removes the use-after-free.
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
        // TODO(you): link-then-swing. Loop: load tail (acquire) and tail->next
        // (acquire); if tail is still current, when next==null CAS n into
        // tail->next (release) then swing tail forward and return; when next!=null
        // help swing tail forward and retry.
        (void)n;  // remove once implemented -- the item is currently dropped
    }

    std::optional<T> dequeue() {
        // TODO(you): loop: load head, tail, head->next (acquire). If head==tail,
        // return nullopt when next==null else help swing tail. Otherwise read
        // next->value, CAS head forward to next; on success retire(head) and
        // return the value.
        return std::nullopt;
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

    // Park a retired node on a lock-free stack; freed only at destruction.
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

    // 1) single-threaded FIFO (fails first while the stubs are empty)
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
            long long local = 0, idle = 0;
            const long long kMaxIdle = 200'000'000;  // bail out instead of hanging
            while (popped.load(std::memory_order_relaxed) < total) {
                if (auto v = mq.dequeue()) {
                    local += *v;
                    popped.fetch_add(1, std::memory_order_relaxed);
                    idle = 0;
                } else if (++idle > kMaxIdle) {
                    break;  // enqueue/dequeue not implemented yet -> don't spin forever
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

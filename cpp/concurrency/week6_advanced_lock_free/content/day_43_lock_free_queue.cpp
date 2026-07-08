#include <atomic>
#include <optional>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 43: The Michael-Scott Lock-Free Queue (MPMC FIFO)
=====================================================

The Treiber stack (Day 42) had one hot pointer, `head`. A FIFO queue has two --
`head` (dequeue end) and `tail` (enqueue end) -- and they must stay consistent
while many producers and consumers hammer both ends. The Michael & Scott queue
(1996) is the canonical lock-free MPMC FIFO, and it appears in production runtimes
(java.util.concurrent's ConcurrentLinkedQueue is essentially this).

Two ideas make it work:

  1. A DUMMY (sentinel) node. The queue always holds at least one node. `head`
     points at the dummy; the first real value lives in `head->next`. This
     removes the nasty special case where an empty queue would need head and
     tail to be null at the same time, which two threads can't update atomically
     together. With a dummy, "empty" is simply `head == tail && head->next ==
     null`, and enqueue/dequeue never touch a null head or tail.

  2. TAIL LAGS, and threads HELP. Enqueue is two atomic steps: (a) CAS the new
     node into `tail->next`, then (b) swing `tail` forward to it. Between (a) and
     (b) `tail` is "stale" -- it points one behind the real last node. Any thread
     that notices this (`tail->next != null`) HELPS by swinging `tail` forward
     before proceeding. This cooperative helping is what keeps the structure
     lock-free even though a single enqueue isn't a single atomic write.

Reclamation, honestly: freeing a dequeued node immediately is unsafe for the
same reason as the Treiber stack -- another thread may still be reading it. Here
we DEFER reclamation: dequeued nodes go onto a lock-free "retired" list and are
freed only in the destructor, after all threads have joined. That makes the
concurrent demo genuinely safe (and ThreadSanitizer-clean) while keeping the
queue algorithm real. Production replaces deferral with hazard pointers/epochs.

What you will be able to do after this lesson:
    - Explain why the dummy node removes the empty-queue race.
    - Implement enqueue/dequeue with the tail-helping CAS protocol.
    - Say why a dequeuer must read the value BEFORE swinging head.
    - Explain why nodes can't be freed immediately and how deferral fixes it.

Interview checkpoints:
    - "Implement the Michael-Scott queue. Why is the dummy node necessary?"
    - "Why does a dequeuer sometimes advance the tail before it can proceed?"
    - "Why can't you delete a dequeued node immediately? What breaks?"
*/


namespace curriculum {

template <class T>
class MichaelScottQueue {
public:
    MichaelScottQueue() {
        Node* dummy = new Node();          // sentinel: head==tail==dummy, empty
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
            if (tail == tail_.load(std::memory_order_acquire)) {  // tail consistent?
                if (next == nullptr) {
                    // Try to link n after the current last node. release so a
                    // consumer acquiring next sees n fully constructed.
                    if (tail->next.compare_exchange_weak(next, n,
                            std::memory_order_release,
                            std::memory_order_relaxed)) {
                        // Linked. Swing tail forward (may fail if another thread
                        // already helped -- that's fine, the enqueue succeeded).
                        tail_.compare_exchange_strong(tail, n,
                            std::memory_order_release,
                            std::memory_order_relaxed);
                        return;
                    }
                } else {
                    // tail was lagging: HELP swing it forward, then retry.
                    tail_.compare_exchange_strong(tail, next,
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
            if (head == head_.load(std::memory_order_acquire)) {  // head consistent?
                if (head == tail) {
                    if (next == nullptr) return std::nullopt;     // truly empty
                    // head==tail but there IS a next -> tail lagged; help it.
                    tail_.compare_exchange_strong(tail, next,
                        std::memory_order_release,
                        std::memory_order_relaxed);
                } else {
                    // Read the value BEFORE the CAS: once head moves, another
                    // dequeuer could retire `next`. (Deferral keeps it alive,
                    // but reading first is the correct, order-independent rule.)
                    T value = *next->value;
                    if (head_.compare_exchange_weak(head, next,
                            std::memory_order_release,
                            std::memory_order_relaxed)) {
                        retire(head);        // old dummy: defer its free
                        return value;
                    }
                }
            }
        }
    }

    ~MichaelScottQueue() {
        // Single-threaded here: free the live list, then the retired list.
        Node* p = head_.load(std::memory_order_relaxed);
        while (p) { Node* nx = p->next.load(std::memory_order_relaxed); delete p; p = nx; }
        Node* r = retired_.load(std::memory_order_relaxed);
        while (r) { Node* nx = r->retire_next; delete r; r = nx; }
    }

private:
    struct Node {
        std::optional<T> value;                  // empty on the dummy node
        std::atomic<Node*> next{nullptr};
        Node* retire_next{nullptr};              // used only after retirement
        Node() = default;
        explicit Node(T v) : value(std::move(v)) {}
    };

    // Push a retired node onto a lock-free stack; freed only at destruction.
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

// --- Demo: MPMC -- 4 producers and 4 consumers hammer both ends concurrently --
void demo_mpmc_queue() {
    std::cout << "Demo: 4 producers + 4 consumers on one lock-free queue\n";
    MichaelScottQueue<int> q;
    constexpr int kProducers = 4, kConsumers = 4, kPer = 5000;
    const int total = kProducers * kPer;

    std::atomic<int> popped{0};
    std::atomic<long long> consumed_sum{0};

    std::vector<std::thread> threads;
    for (int p = 0; p < kProducers; ++p) {
        threads.emplace_back([&, p] {
            for (int i = 0; i < kPer; ++i) q.enqueue(p * kPer + i);
        });
    }
    for (int c = 0; c < kConsumers; ++c) {
        threads.emplace_back([&] {
            long long local = 0;
            while (popped.load(std::memory_order_relaxed) < total) {
                if (auto v = q.dequeue()) {
                    local += *v;
                    popped.fetch_add(1, std::memory_order_relaxed);
                }
                // else: momentarily empty (producers behind); spin and retry.
            }
            consumed_sum.fetch_add(local, std::memory_order_relaxed);
        });
    }
    for (auto& t : threads) t.join();

    const long long n = total;
    const long long expected_sum = n * (n - 1) / 2;
    std::cout << "  consumed " << popped.load() << " items (expected " << total
              << "), sum=" << consumed_sum.load() << " (expected " << expected_sum
              << ") -> "
              << (popped.load() == total && consumed_sum.load() == expected_sum
                      ? "OK: FIFO delivered every item exactly once\n"
                      : "MISMATCH\n");
}

// --- Demo: the empty/lagging-tail transitions, single-threaded and visible ----
void demo_dummy_and_empty() {
    std::cout << "Demo: dummy node makes 'empty' unambiguous\n";
    MichaelScottQueue<std::string> q;
    std::cout << "  fresh queue dequeue() empty? "
              << std::boolalpha << (q.dequeue() == std::nullopt) << '\n';
    q.enqueue("first");
    q.enqueue("second");
    auto a = q.dequeue();
    auto b = q.dequeue();
    auto c = q.dequeue();
    std::cout << "  dequeued: " << a.value_or("<none>") << ", "
              << b.value_or("<none>") << ", then empty? "
              << (c == std::nullopt) << " (FIFO order preserved)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 43: The Michael-Scott Lock-Free Queue\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_dummy_and_empty();
    std::cout << '\n';
    curriculum::demo_mpmc_queue();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. The dummy node guarantees head/tail are never null and makes\n"
        "     'empty' == (head==tail && head->next==null) -- no two-pointer race.\n"
        "  2. enqueue is link-then-swing: CAS node into tail->next (release), then\n"
        "     CAS tail forward. A lagging tail is normal; threads HELP swing it.\n"
        "  3. dequeue reads the value BEFORE moving head, then retires the old\n"
        "     dummy. head/tail loads are acquire to pair with enqueue's releases.\n"
        "  4. Immediate free is a use-after-free; we DEFER reclamation to a retired\n"
        "     list (freed at destruction). Production uses hazard pointers/epochs.\n"
        "  5. Helping is why a multi-step operation stays lock-free: some thread\n"
        "     always completes the pending swing and makes system progress.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Michael & Scott, PODC 1996 (PDF) — the original lock-free MPMC queue with
//   the dummy node and the tail-help protocol —
//   https://www.cs.rochester.edu/~scott/papers/1996_PODC_queues.pdf
// - Fedor Pikus, CppCon 2015 — "Live Lock-Free or Deadlock" Part 2 —
//   building and stress-testing lock-free queues —
//   https://www.youtube.com/watch?v=1obZeHnAwz4
// =============================================================================

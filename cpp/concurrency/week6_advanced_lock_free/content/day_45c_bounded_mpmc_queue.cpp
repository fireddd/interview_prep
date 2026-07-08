#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 45c: The Bounded MPMC Queue (Vyukov's array queue)
======================================================

Day 43's Michael-Scott queue is lock-free and unbounded, but it pays for that on
the hot path: every enqueue allocates a node, every dequeue must safely reclaim
one (hence Day 45b's hazard pointers), and the linked list pointer-chases through
cache-cold memory. In a low-latency system you almost never want any of that. You
want a FIXED-CAPACITY queue, laid out in one contiguous array, that never
allocates after construction and never has a reclamation problem -- because slots
are reused, not freed. That structure is the bounded MPMC (multi-producer /
multi-consumer) queue, and Dmitry Vyukov's array design is the one the whole
industry actually ships (folly's MPMCQueue, moodycamel, countless in-house feeds).

THE CORE IDEA -- a per-slot sequence number. A plain ring buffer (Day 44's SPSC)
works with one producer and one consumer because each index has exactly one owner.
With MANY producers all trying to claim the same tail slot, a bare `head`/`tail`
pair is not enough: two producers can read the same tail, both think the slot is
free, and clobber each other. Vyukov's fix gives EACH cell its own atomic
`seq` counter that encodes whose turn it is:

    slot i starts with seq == i.
    A producer may write cell i when   seq == tail   (the slot is empty & mine).
      After writing it sets            seq = tail + 1 (now "full", readable).
    A consumer may read  cell i when   seq == head + 1 (the slot is full & mine).
      After reading it sets            seq = head + N  (empty again, one lap later).

Producers CAS the shared `enqueue_` counter to claim a ticket; the winner owns
that cell. `seq` acts as a tiny state machine per slot, so a slow producer can
still be mid-write in slot 3 while other producers race ahead into slots 4,5,6 --
no global lock, no head-of-line blocking. `push`/`pop` are lock-free (some thread
always makes progress) and, crucially, ALLOCATION-FREE and RECLAMATION-FREE.

WHY HFT CARES. This is the queue between a feed-handler thread pool and a set of
strategy workers, or between order-gateway threads and a risk stage. Bounded means
backpressure is explicit (a full queue tells you to drop or throttle -- you never
silently grow memory under a burst). Contiguous means the ring lives in a handful
of cache lines. And note the `alignas(64)` on `enqueue_` and `dequeue_`: without
it the producer and consumer counters share a cache line and every producer CAS
invalidates the consumers' line (false sharing) -- so we pad them onto separate
lines. That one line of padding is a routine interview follow-up.

What you will be able to do after this lesson:
    - Implement a bounded MPMC queue with per-cell sequence numbers.
    - Explain why SPSC needs no CAS, MPSC/MPMC do, and how the seq counter
      serializes writers to the same slot without a lock.
    - Say why this is preferred over Michael-Scott on the hot path (no alloc,
      no reclamation, cache-friendly) and what you give up (fixed capacity).
    - Point to the false-sharing padding and justify it.

Interview checkpoints:
    - "Design a lock-free queue with N producers and N consumers."
    - "Your Michael-Scott queue allocates per node. How would you avoid that?"
    - "Where is the false sharing in a ring buffer, and how do you fix it?"
    - "How does a producer know a slot is free without locking the whole ring?"
*/


namespace curriculum {

// Bounded, lock-free, allocation-free MPMC queue (Vyukov array algorithm).
// Capacity N must be a power of two so `& mask_` replaces a modulo.
template <class T, std::size_t N>
class MpmcQueue {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");
    static_assert(N >= 2, "capacity must be at least 2");

    struct Cell {
        std::atomic<std::size_t> seq;
        T data;
    };

public:
    MpmcQueue() {
        // Prime each cell's turn-counter: slot i is "empty and waiting for the
        // producer holding ticket i". This is the whole initial state.
        for (std::size_t i = 0; i < N; ++i)
            buf_[i].seq.store(i, std::memory_order_relaxed);
    }

    MpmcQueue(const MpmcQueue&) = delete;
    MpmcQueue& operator=(const MpmcQueue&) = delete;

    // Any number of producer threads may call this concurrently.
    // Returns false if the queue is full (bounded => explicit backpressure).
    bool push(const T& v) {
        Cell* cell;
        std::size_t pos = enqueue_.load(std::memory_order_relaxed);
        for (;;) {
            cell = &buf_[pos & mask_];
            std::size_t seq = cell->seq.load(std::memory_order_acquire);
            // diff == 0: this slot is empty AND it is our ticket -> try to claim.
            auto diff = static_cast<std::intptr_t>(seq)
                      - static_cast<std::intptr_t>(pos);
            if (diff == 0) {
                // Claim ticket `pos`. On success we exclusively own this cell.
                if (enqueue_.compare_exchange_weak(pos, pos + 1,
                                                   std::memory_order_relaxed))
                    break;
                // Lost the race: `pos` was reloaded by CAS; retry with new ticket.
            } else if (diff < 0) {
                // seq < pos: the slot a full lap behind us is still occupied,
                // i.e. the ring is full. No node leaked, nothing to reclaim.
                return false;
            } else {
                // seq > pos: another producer already advanced enqueue_ past us;
                // catch up and retry.
                pos = enqueue_.load(std::memory_order_relaxed);
            }
        }
        cell->data = v;
        // Release-store publishes both `data` and "slot is now full" to the
        // consumer whose acquire-load of this same seq will pair with it.
        cell->seq.store(pos + 1, std::memory_order_release);
        return true;
    }

    // Any number of consumer threads may call this concurrently.
    // Returns false if the queue is empty.
    bool pop(T& out) {
        Cell* cell;
        std::size_t pos = dequeue_.load(std::memory_order_relaxed);
        for (;;) {
            cell = &buf_[pos & mask_];
            std::size_t seq = cell->seq.load(std::memory_order_acquire);
            // A full slot ready for consumer ticket `pos` has seq == pos + 1.
            auto diff = static_cast<std::intptr_t>(seq)
                      - static_cast<std::intptr_t>(pos + 1);
            if (diff == 0) {
                if (dequeue_.compare_exchange_weak(pos, pos + 1,
                                                   std::memory_order_relaxed))
                    break;
            } else if (diff < 0) {
                // Slot not yet full -> queue empty.
                return false;
            } else {
                pos = dequeue_.load(std::memory_order_relaxed);
            }
        }
        out = cell->data;
        // Mark the slot empty for the producer one lap ahead (ticket pos + N).
        cell->seq.store(pos + mask_ + 1, std::memory_order_release);
        return true;
    }

private:
    static constexpr std::size_t mask_ = N - 1;
    std::array<Cell, N> buf_{};
    // Pad the two hot counters onto their own cache lines: without this, every
    // producer's CAS on enqueue_ would invalidate the consumers' cache line that
    // holds dequeue_ (false sharing), and vice versa.
    alignas(64) std::atomic<std::size_t> enqueue_{0};
    alignas(64) std::atomic<std::size_t> dequeue_{0};
};


// Demo 1: many producers + many consumers move every item exactly once.
void demo_mpmc_correctness() {
    std::cout << "Demo 1: 4 producers + 4 consumers, each item delivered once\n";
    MpmcQueue<int, 1024> q;
    constexpr int kProducers = 4, kConsumers = 4, kPerProducer = 100000;
    constexpr long long kTotal =
        static_cast<long long>(kProducers) * kPerProducer;

    std::atomic<long long> produced_sum{0}, consumed_sum{0}, delivered{0};
    std::atomic<int> producers_done{0};

    std::vector<std::thread> prod;
    for (int p = 0; p < kProducers; ++p) {
        prod.emplace_back([&, p] {
            long long local = 0;
            for (int i = 0; i < kPerProducer; ++i) {
                int val = p * kPerProducer + i;   // globally unique payload
                while (!q.push(val)) { /* full: spin until a consumer drains */ }
                local += val;
            }
            produced_sum.fetch_add(local, std::memory_order_relaxed);
            producers_done.fetch_add(1, std::memory_order_release);
        });
    }

    std::vector<std::thread> cons;
    for (int c = 0; c < kConsumers; ++c) {
        cons.emplace_back([&] {
            long long local_sum = 0;
            int v;
            for (;;) {
                if (q.pop(v)) {
                    local_sum += v;
                    // Shared per-item counter: consumers collectively know when
                    // every produced item has been drained (a per-thread count
                    // never reaches the global total on its own).
                    delivered.fetch_add(1, std::memory_order_relaxed);
                } else if (producers_done.load(std::memory_order_acquire)
                               == kProducers
                           && delivered.load(std::memory_order_relaxed)
                                  >= kTotal) {
                    break;  // all produced and nothing left to drain
                }
            }
            consumed_sum.fetch_add(local_sum, std::memory_order_relaxed);
        });
    }
    for (auto& t : prod) t.join();
    for (auto& t : cons) t.join();

    const bool ok = delivered.load() == kTotal
                    && consumed_sum.load() == produced_sum.load();
    std::cout << "  produced=" << kTotal << " consumed=" << delivered.load()
              << " sum_match=" << (consumed_sum.load() == produced_sum.load())
              << " -> " << (ok ? "OK: no loss, no duplication\n"
                               : "MISMATCH: item lost or double-delivered\n");
}

// Demo 2: bounded capacity gives explicit backpressure (push fails when full).
void demo_backpressure() {
    std::cout << "Demo 2: a full queue refuses pushes (backpressure, no growth)\n";
    MpmcQueue<int, 4> q;   // per-cell seq lets all N=4 slots be used (no wasted slot)
    int accepted = 0;
    for (int i = 0; i < 100; ++i)
        if (q.push(i)) ++accepted;
    std::cout << "  offered 100 items into a capacity-4 ring, accepted "
              << accepted << " before push() returned false -> "
              << "memory never grew\n";
    int v, drained = 0;
    while (q.pop(v)) ++drained;
    std::cout << "  drained " << drained << " back out (FIFO), queue empty again\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45c: The Bounded MPMC Queue (Vyukov's array queue)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_mpmc_correctness();
    std::cout << '\n';
    curriculum::demo_backpressure();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A per-cell sequence number turns a plain ring into a correct MPMC\n"
        "     queue: seq encodes whose turn a slot is, so many producers serialize\n"
        "     on one slot without a lock and without blocking each other on others.\n"
        "  2. Producers CAS a shared enqueue_ ticket to claim a cell, then\n"
        "     release-store seq to publish the payload; consumers acquire-load it.\n"
        "  3. It is lock-free, ALLOCATION-FREE, and RECLAMATION-FREE (slots are\n"
        "     reused, never freed) -- so no hazard pointers, unlike Michael-Scott.\n"
        "     The trade-off is FIXED capacity, which is exactly the explicit\n"
        "     backpressure you want on a market-data / order hot path.\n"
        "  4. alignas(64) separates enqueue_ and dequeue_ onto their own cache\n"
        "     lines; without it, producer and consumer CASes false-share and the\n"
        "     queue's throughput collapses under contention.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Dmitry Vyukov — "Bounded MPMC queue" — the per-cell sequence-number array
//   queue this lesson implements, with the full rationale —
//   https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue
// - Erik Rigtorp — ring-buffer design notes — cache-line layout and
//   false-sharing avoidance for array-backed queues —
//   https://rigtorp.se/ringbuffer/
// =============================================================================

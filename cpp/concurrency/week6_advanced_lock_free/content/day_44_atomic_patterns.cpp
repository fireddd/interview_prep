#include <array>
#include <atomic>
#include <cstdint>
#include <iostream>
#include <string>
#include <thread>
#include <utility>
#include <vector>

/*
Day 44: Atomic Patterns -- Seqlock and the SPSC Ring Buffer
===========================================================

Not every lock-free structure is a linked list with CAS. Two patterns dominate
low-latency C++ because they are cheap and cache-friendly, and both show up
constantly in HFT interviews.

1) THE SEQLOCK (sequence lock). For read-mostly data that spans multiple words
   (a price + size + timestamp, say), a mutex is overkill and a reader-writer
   lock still serializes readers. A seqlock lets readers take a CONSISTENT
   SNAPSHOT without ever blocking the (single) writer. The trick is a version
   counter: the writer bumps it to ODD before writing and to EVEN after. A reader
   samples the counter, reads the data, then re-samples: if the counter changed
   or was odd, a write overlapped its read, so it retries. Readers never write,
   never block the writer, and never observe a torn (half-updated) value.

2) THE SPSC RING BUFFER (single-producer / single-consumer queue). The fastest
   possible queue: a fixed array plus two indices, `head` (consumer) and `tail`
   (producer). Because exactly one thread owns each index, no CAS is needed at
   all -- just one release-store and one acquire-load to hand ownership of a slot
   across the cache. This is the queue that carries market data from a feed-
   handler thread to a strategy thread on the hot path.

Both hinge on acquire/release: the release-store PUBLISHES the payload writes
that preceded it, and the paired acquire-load on the other thread guarantees it
observes them. Getting the orderings right is the whole game.

What you will be able to do after this lesson:
    - Implement a seqlock and explain why readers retry and never tear.
    - Implement a wait-free SPSC ring buffer with correct head/tail orderings.
    - Say why SPSC needs no CAS but MPMC (Day 43) does.
    - Contrast fetch_add (one LOCK XADD) with a CAS retry loop under contention.

Interview checkpoints:
    - "Implement a seqlock reader. When does it retry?"
    - "Build a lock-free SPSC ring buffer. Which orderings do head/tail need?"
    - "fetch_add vs a CAS loop for a counter under contention -- which wins, why?"
*/


namespace curriculum {

// --- Pattern 1: Seqlock (single writer, many wait-free readers) ---------------
// Payload words are atomics so concurrent access is well-defined (relaxed); the
// version counter + fences provide the consistent-snapshot guarantee.
class PriceSeqlock {
public:
    // Single-writer only. Publishes {px, sz} as one atomic snapshot.
    void write(std::int64_t px, std::int64_t sz) {
        std::uint64_t s = seq_.load(std::memory_order_relaxed);
        seq_.store(s + 1, std::memory_order_relaxed);      // enter: odd = writing
        std::atomic_thread_fence(std::memory_order_release);
        px_.store(px, std::memory_order_relaxed);
        sz_.store(sz, std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_release);
        seq_.store(s + 2, std::memory_order_relaxed);      // leave: even = stable
    }

    std::pair<std::int64_t, std::int64_t> read() const {
        while (true) {
            std::uint64_t s1 = seq_.load(std::memory_order_acquire);
            if (s1 & 1) continue;                          // writer mid-update
            std::int64_t px = px_.load(std::memory_order_relaxed);
            std::int64_t sz = sz_.load(std::memory_order_relaxed);
            std::atomic_thread_fence(std::memory_order_acquire);
            std::uint64_t s2 = seq_.load(std::memory_order_relaxed);
            if (s1 == s2) return {px, sz};                 // no write overlapped
            // else a write straddled our read -> retry
        }
    }

private:
    std::atomic<std::uint64_t> seq_{0};
    std::atomic<std::int64_t> px_{0};
    std::atomic<std::int64_t> sz_{0};
};

void demo_seqlock() {
    std::cout << "Demo 1: seqlock -- readers snapshot a 2-word value, never torn\n";
    PriceSeqlock book;
    book.write(100, 5);
    std::atomic<bool> stop{false};
    std::atomic<long long> reads{0}, tears{0};

    // One writer maintains the invariant sz == px * 2 on every published update.
    std::thread writer([&] {
        for (std::int64_t p = 1; p <= 200000; ++p) book.write(p, p * 2);
        stop.store(true);
    });
    // Readers must NEVER observe a pair that breaks the invariant (a torn read).
    std::vector<std::thread> readers;
    for (int r = 0; r < 3; ++r) {
        readers.emplace_back([&] {
            while (!stop.load(std::memory_order_relaxed)) {
                auto [px, sz] = book.read();
                ++reads;
                if (sz != px * 2) ++tears;   // would mean a half-updated snapshot
            }
        });
    }
    writer.join();
    for (auto& t : readers) t.join();
    std::cout << "  " << reads.load() << " snapshots read, torn reads = "
              << tears.load() << " -> "
              << (tears.load() == 0 ? "OK: every snapshot was consistent\n"
                                    : "TORN READ DETECTED\n");
}

// --- Pattern 2: SPSC ring buffer (one producer, one consumer, no CAS) ---------
template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");
public:
    // Producer only. Returns false if full.
    bool push(const T& v) {
        const std::size_t t = tail_.load(std::memory_order_relaxed);   // we own tail
        const std::size_t next = (t + 1) & (N - 1);
        if (next == head_.load(std::memory_order_acquire)) return false; // full
        buf_[t] = v;                                    // write slot we own
        tail_.store(next, std::memory_order_release);   // publish it to consumer
        return true;
    }
    // Consumer only. Returns false if empty.
    bool pop(T& out) {
        const std::size_t h = head_.load(std::memory_order_relaxed);   // we own head
        if (h == tail_.load(std::memory_order_acquire)) return false;  // empty
        out = buf_[h];                                  // read published slot
        head_.store((h + 1) & (N - 1), std::memory_order_release);
        return true;
    }
private:
    std::array<T, N> buf_{};
    std::atomic<std::size_t> head_{0};   // consumer index
    std::atomic<std::size_t> tail_{0};   // producer index
};

void demo_spsc_ring() {
    std::cout << "Demo 2: wait-free SPSC ring buffer hands values across threads\n";
    SpscRing<int, 1024> ring;
    constexpr int kItems = 200000;

    std::thread producer([&] {
        for (int i = 0; i < kItems; ++i)
            while (!ring.push(i)) { /* full: spin until consumer drains */ }
    });
    long long sum = 0;
    int count = 0;
    std::thread consumer([&] {
        int v;
        while (count < kItems) {
            if (ring.pop(v)) { sum += v; ++count; }
            // else empty: spin until producer publishes more
        }
    });
    producer.join();
    consumer.join();

    const long long expected = static_cast<long long>(kItems) * (kItems - 1) / 2;
    std::cout << "  moved " << count << " items, sum=" << sum << " (expected "
              << expected << ") -> "
              << (count == kItems && sum == expected ? "OK: FIFO, nothing lost\n"
                                                     : "MISMATCH\n");
}

// --- fetch_add vs CAS loop: both correct; hardware cost differs ----------------
void demo_fetch_add_vs_cas() {
    std::cout << "Demo 3: fetch_add vs CAS loop (correctness identical)\n";
    std::atomic<long long> a{0}, b{0};
    constexpr int kThreads = 8, kPer = 50000;
    std::vector<std::thread> ts;
    for (int i = 0; i < kThreads; ++i) {
        ts.emplace_back([&] {
            for (int n = 0; n < kPer; ++n) {
                a.fetch_add(1, std::memory_order_relaxed);        // one LOCK XADD
                long long cur = b.load(std::memory_order_relaxed);
                while (!b.compare_exchange_weak(cur, cur + 1,      // CMPXCHG + retry
                        std::memory_order_relaxed)) { }
            }
        });
    }
    for (auto& t : ts) t.join();
    std::cout << "  fetch_add=" << a.load() << " cas_loop=" << b.load()
              << " (both expected " << (long long)kThreads * kPer << ")\n"
              << "  Under contention fetch_add wins: it is a single unconditional\n"
              << "  atomic add; the CAS loop re-reads and retries every time it\n"
              << "  loses the race, so it does more work as threads increase.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 44: Atomic Patterns -- Seqlock and the SPSC Ring Buffer\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_seqlock();
    std::cout << '\n';
    curriculum::demo_spsc_ring();
    std::cout << '\n';
    curriculum::demo_fetch_add_vs_cas();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Seqlock: writer bumps a version odd-before/even-after; readers take\n"
        "     a snapshot and retry if the version changed or was odd. Wait-free\n"
        "     readers, never torn, never block the single writer.\n"
        "  2. SPSC ring: one owner per index means NO CAS -- a release-store on the\n"
        "     producer's index publishes the slot; the consumer's acquire-load\n"
        "     observes it. Fastest queue on the hot path.\n"
        "  3. SPSC needs no CAS; MPMC (Day 43) does, because multiple writers\n"
        "     contend for the same index.\n"
        "  4. fetch_add (one atomic add) beats a CAS loop under contention; reach\n"
        "     for CAS only when you must compute the new value from the old.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Wikipedia: Seqlock — the odd/even version counter that gives readers a
//   consistent snapshot without blocking the writer —
//   https://en.wikipedia.org/wiki/Seqlock
// - Erik Rigtorp — a single-producer/single-consumer lock-free ring buffer:
//   a production SPSC queue with cache-line and false-sharing analysis —
//   https://rigtorp.se/ringbuffer/
// - Preshing — "Acquire and Release Semantics" — the exact memory-ordering
//   pairing that publishes a slot safely —
//   https://preshing.com/20120913/acquire-and-release-semantics/
// =============================================================================

#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <utility>
#include <vector>

/*
Reference solution -- Day 44: seqlock + SPSC ring buffer.
Seqlock: writer brackets the payload store with an odd (enter) / even (leave)
version and two release fences; a reader samples seq, reads the payload, then an
acquire fence and re-samples -- if seq changed or was odd, a write overlapped and
it retries, so readers never keep a torn snapshot and never block the one writer.
SPSC ring: one owner per index means no CAS -- the producer's release-store of
tail publishes the slot it wrote, and the consumer's acquire-load of tail observes
it (and symmetrically for head). Both patterns are ThreadSanitizer-clean.
*/

namespace curriculum {

// --- Pattern 1: seqlock -------------------------------------------------------
class PriceSeqlock {
public:
    void write(std::int64_t px, std::int64_t sz) {
        std::uint64_t s = seq_.load(std::memory_order_relaxed);
        seq_.store(s + 1, std::memory_order_relaxed);        // enter: odd = writing
        std::atomic_thread_fence(std::memory_order_release);
        px_.store(px, std::memory_order_relaxed);
        sz_.store(sz, std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_release);
        seq_.store(s + 2, std::memory_order_relaxed);        // leave: even = stable
    }

    std::pair<std::int64_t, std::int64_t> read() const {
        while (true) {
            std::uint64_t s1 = seq_.load(std::memory_order_acquire);
            if (s1 & 1) continue;                            // writer mid-update
            std::int64_t px = px_.load(std::memory_order_relaxed);
            std::int64_t sz = sz_.load(std::memory_order_relaxed);
            std::atomic_thread_fence(std::memory_order_acquire);
            std::uint64_t s2 = seq_.load(std::memory_order_relaxed);
            if (s1 == s2) return {px, sz};                   // no write overlapped
        }
    }

private:
    std::atomic<std::uint64_t> seq_{0};
    std::atomic<std::int64_t> px_{0};
    std::atomic<std::int64_t> sz_{0};
};

// --- Pattern 2: SPSC ring buffer ----------------------------------------------
template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "N must be a power of two");
public:
    bool push(const T& v) {
        const std::size_t t = tail_.load(std::memory_order_relaxed);      // we own tail
        const std::size_t next = (t + 1) & (N - 1);
        if (next == head_.load(std::memory_order_acquire)) return false;  // full
        buf_[t] = v;                                        // write slot we own
        tail_.store(next, std::memory_order_release);       // publish it
        return true;
    }

    bool pop(T& out) {
        const std::size_t h = head_.load(std::memory_order_relaxed);      // we own head
        if (h == tail_.load(std::memory_order_acquire)) return false;     // empty
        out = buf_[h];                                      // read published slot
        head_.store((h + 1) & (N - 1), std::memory_order_release);
        return true;
    }

private:
    std::array<T, N> buf_{};
    std::atomic<std::size_t> head_{0};   // consumer index
    std::atomic<std::size_t> tail_{0};   // producer index
};

}  // namespace curriculum

static void tests() {
    using curriculum::PriceSeqlock;
    using curriculum::SpscRing;

    // 1) seqlock single-threaded round trip
    PriceSeqlock book;
    book.write(7, 14);
    auto snap = book.read();
    assert(snap.first == 7 && snap.second == 14);

    // 2) seqlock: 1 writer + N readers hold the invariant sz == px*2, never torn
    {
        PriceSeqlock b;
        b.write(1, 2);
        std::atomic<bool> stop{false};
        std::atomic<long long> tears{0};
        constexpr std::int64_t kUpdates = 100000;
        std::thread writer([&] {
            for (std::int64_t p = 1; p <= kUpdates; ++p) b.write(p, p * 2);
            stop.store(true, std::memory_order_relaxed);
        });
        std::vector<std::thread> readers;
        for (int r = 0; r < 3; ++r)
            readers.emplace_back([&] {
                while (!stop.load(std::memory_order_relaxed)) {
                    auto [px, sz] = b.read();
                    if (sz != px * 2) tears.fetch_add(1, std::memory_order_relaxed);
                }
            });
        writer.join();
        for (auto& t : readers) t.join();
        assert(tears.load() == 0);
        auto fin = b.read();
        assert(fin.first == kUpdates && fin.second == kUpdates * 2);
    }

    // 3) SPSC ring: 1 producer + 1 consumer, FIFO order, nothing lost
    {
        SpscRing<int, 1024> ring;
        constexpr int kItems = 200000;
        std::thread producer([&] {
            for (int i = 0; i < kItems; ++i)
                while (!ring.push(i)) { /* full: spin */ }
        });
        long long sum = 0;
        int count = 0, expect = 0;
        bool ordered = true;
        std::thread consumer([&] {
            int v;
            while (count < kItems) {
                if (ring.pop(v)) {
                    if (v != expect) ordered = false;
                    ++expect;
                    sum += v;
                    ++count;
                }
            }
        });
        producer.join();
        consumer.join();
        const long long e = static_cast<long long>(kItems) * (kItems - 1) / 2;
        assert(ordered);
        assert(count == kItems && sum == e);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

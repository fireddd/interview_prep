#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <thread>
#include <utility>
#include <vector>

/*
Exercise -- Day 44: Atomic patterns -- seqlock + SPSC ring buffer
================================================================

Two hot-path lock-free patterns. Fill in the four stubs so the asserts pass.
Study content/day_44_atomic_patterns.cpp first.

PriceSeqlock (single writer, many wait-free readers):
  - write(): bump seq to ODD (enter), release-fence, store px_/sz_ (relaxed),
    release-fence, bump seq to EVEN (leave). The odd value flags "write in flight".
  - read(): sample seq (acquire); if odd, a write is in flight -> retry. Read
    px_/sz_ (relaxed), acquire-fence, re-sample seq; if it changed, a write
    straddled the read -> retry; otherwise return the consistent snapshot.

SpscRing (one producer, one consumer, no CAS -- one owner per index):
  - push(): compute next tail; if next == head (acquire) the ring is full ->
    return false; else write buf_[tail], then release-store tail = next.
  - pop(): if head == tail (acquire) the ring is empty -> return false; else read
    buf_[head], then release-store head = (head+1) & (N-1); return true.

Quiz:
Q1: Why must the seqlock writer bump seq to odd BEFORE writing and even AFTER?
A1: odd tells readers a write is in flight so they retry; the even bump both marks
    "stable" and, being a different value, makes any reader whose sample straddled
    the write see s1 != s2 and retry -- so a reader never keeps a torn snapshot.
Q2: Why does the SPSC ring need no CAS while the MS queue (Day 43) does?
A2: exactly one thread owns each index; the producer alone writes tail, the
    consumer alone writes head, so a plain release-store publishes ownership. MPMC
    has many writers contending for one index and must CAS.
Q3: Which single edge carries the seqlock's happens-before, and where is it in read?
A3: the writer's release-fence-before-even-store pairs with the reader's
    acquire-fence-after-reading-the-payload, so payload writes are visible before
    the reader validates seq and accepts the snapshot.
*/

namespace curriculum {

// --- Pattern 1: seqlock -------------------------------------------------------
class PriceSeqlock {
public:
    // Single-writer only. Publishes {px, sz} as one atomic snapshot.
    void write(std::int64_t px, std::int64_t sz) {
        // TODO(you): seq -> odd (relaxed), release-fence, store px_/sz_ (relaxed),
        // release-fence, seq -> even (relaxed).
        (void)px;
        (void)sz;
    }

    std::pair<std::int64_t, std::int64_t> read() const {
        // TODO(you): loop: s1 = seq (acquire); if s1 is odd continue; read px_/sz_
        // (relaxed); acquire-fence; s2 = seq (relaxed); if s1 == s2 return {px,sz}
        // else retry.
        return {0, 0};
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
    // Producer only. Returns false if full.
    bool push(const T& v) {
        // TODO(you): const t = tail_ (relaxed, we own it); next = (t+1)&(N-1);
        // if next == head_ (acquire) return false; buf_[t] = v; tail_ = next
        // (release); return true.
        (void)v;
        return false;
    }

    // Consumer only. Returns false if empty.
    bool pop(T& out) {
        // TODO(you): const h = head_ (relaxed, we own it); if h == tail_ (acquire)
        // return false; out = buf_[h]; head_ = (h+1)&(N-1) (release); return true.
        (void)out;
        return false;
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

    // 1) seqlock single-threaded round trip (fails first while stubs are empty)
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

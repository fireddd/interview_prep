#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>

/*
Exercise -- Day 45h: a conflating (coalescing) quote queue
==========================================================

Fill in ConflatingQueue::publish and ConflatingQueue::consume so the asserts
pass. Study content/day_45h_backpressure_conflation.cpp first. The seqlock
read helper and the SPSC pending ring are provided.

publish(sym, q)  [feed thread]:
  Slot& s = slots_[sym];
  1. seqlock write: v = version (relaxed); store version = v+1 (relaxed);
     FENCE(release); s.quote = q; store version = v+2 (SEQ_CST).
  2. dirty admission: CAS s.dirty false -> true (SEQ_CST); ONLY if the CAS
     succeeded, pending_.push(sym) (assert it returned true).

consume(sym_out, q_out)  [consumer thread]:
  1. if (!pending_.pop(sym_out)) return false;
  2. slots_[sym_out].dirty.store(false, SEQ_CST);   // clear BEFORE reading
  3. q_out = read_slot(slots_[sym_out]); return true;

Why all the seq_cst (quiz Q3) matters is derived in the content file.

Quiz:
Q1: A symbol gets 1000 updates while pending. How many pending entries?
A1: one -- only the false->true transition of dirty enqueues; the other 999
    updates just overwrite the slot. That IS the conflation.
Q2: Why clear dirty BEFORE reading the slot, not after?
A2: an update landing between read and a later clear would be silently lost
    (dirty stays... cleared, nothing re-queued). Clear-then-read means such an
    update re-marks dirty and re-queues the symbol -- freshness survives.
Q3: Why seq_cst on the closing version store, the dirty CAS, the clear, and
    the reader's first version load?
A3: when the producer's CAS FAILS the update is NOT re-queued, so the pending
    consumer's read must be guaranteed fresh; seq_cst puts all four ops in one
    total order (version=v+2 < failed-CAS < clear < reader's load), forcing
    the reader to observe >= v+2. Plain acq/rel permits a stale read with no
    re-queue -- a silently lost quote.
*/

namespace curriculum {

struct Quote {
    std::int64_t  bid = 0, ask = 0;
    std::uint64_t update_id = 0;
};

template <std::size_t kSymbols>
class ConflatingQueue {
    static_assert((kSymbols & (kSymbols - 1)) == 0);

public:
    void publish(std::uint32_t sym, const Quote& q) {
        // TODO(you): seqlock write + dirty-CAS admission per the recipe.
        (void)sym;
        (void)q;
    }

    bool consume(std::uint32_t& sym_out, Quote& q_out) {
        // TODO(you): pop pending, clear dirty, then read_slot.
        (void)sym_out;
        (void)q_out;
        return false;
    }

private:
    struct Slot {
        std::atomic<std::uint64_t> version{0};
        Quote quote{};
        std::atomic<bool> dirty{false};
    };

    static Quote read_slot(Slot& s) {          // provided: seqlock read
        for (;;) {
            const std::uint64_t v1 = s.version.load(std::memory_order_seq_cst);
            if (v1 & 1) continue;              // writer inside
            Quote q = s.quote;
            std::atomic_thread_fence(std::memory_order_acquire);
            if (s.version.load(std::memory_order_relaxed) == v1) return q;
        }
    }

    template <class T, std::size_t N>
    struct Ring {                              // provided: SPSC pending ring
        static_assert((N & (N - 1)) == 0);
        bool push(const T& v) {
            const std::size_t t = tail_.load(std::memory_order_relaxed);
            if (t - head_.load(std::memory_order_acquire) == N) return false;
            buf_[t & (N - 1)] = v;
            tail_.store(t + 1, std::memory_order_release);
            return true;
        }
        bool pop(T& out) {
            const std::size_t h = head_.load(std::memory_order_relaxed);
            if (h == tail_.load(std::memory_order_acquire)) return false;
            out = buf_[h & (N - 1)];
            head_.store(h + 1, std::memory_order_release);
            return true;
        }
        std::array<T, N> buf_{};
        alignas(64) std::atomic<std::size_t> head_{0};
        alignas(64) std::atomic<std::size_t> tail_{0};
    };

    std::array<Slot, kSymbols> slots_{};
    Ring<std::uint32_t, kSymbols> pending_;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) single-threaded semantics: bursts conflate to one entry, latest wins.
    {
        ConflatingQueue<8> cq;
        std::uint32_t sym;
        Quote q;
        assert(!cq.consume(sym, q));                       // empty

        cq.publish(3, Quote{10, 11, 1});
        cq.publish(3, Quote{20, 21, 2});
        cq.publish(3, Quote{30, 31, 3});                   // burst of 3
        cq.publish(5, Quote{50, 51, 4});

        assert(cq.consume(sym, q));                        // exactly TWO
        assert(sym == 3 && q.bid == 30 && q.update_id == 3);   // latest only
        assert(cq.consume(sym, q));
        assert(sym == 5 && q.bid == 50);
        assert(!cq.consume(sym, q));                       // drained

        cq.publish(3, Quote{40, 41, 5});                   // re-arms after consume
        assert(cq.consume(sym, q) && sym == 3 && q.bid == 40);
        assert(!cq.consume(sym, q));
    }

    // 2) threaded: fast producer, consumer sees exact final state, no tearing.
    {
        constexpr std::size_t kSymbols = 16;
        constexpr std::uint64_t kUpdates = 300'000;
        ConflatingQueue<kSymbols> cq;
        std::array<Quote, kSymbols> last_pub{};
        std::array<Quote, kSymbols> last_seen{};
        std::atomic<bool> done{false};
        std::uint64_t consumed = 0, violations = 0;

        std::thread consumer([&] {
            std::uint32_t sym;
            Quote q;
            auto handle = [&] {
                if (q.ask != q.bid + 1) ++violations;          // torn read
                if (q.update_id < last_seen[sym].update_id) ++violations;
                last_seen[sym] = q;
                ++consumed;
            };
            for (;;) {
                if (cq.consume(sym, q)) handle();
                else if (done.load(std::memory_order_acquire)) {
                    if (!cq.consume(sym, q)) break;
                    handle();
                }
            }
        });

        std::uint64_t rng = 0x2545F4914F6CDD1Dull;
        for (std::uint64_t u = 0; u < kUpdates; ++u) {
            rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
            const auto sym = static_cast<std::uint32_t>(rng % kSymbols);
            const auto px = static_cast<std::int64_t>(u);
            const Quote q{px, px + 1, u};
            cq.publish(sym, q);
            last_pub[sym] = q;
        }
        done.store(true, std::memory_order_release);
        consumer.join();

        assert(violations == 0);
        assert(consumed <= kUpdates);                      // never amplified
        for (std::size_t s = 0; s < kSymbols; ++s)         // final state exact
            assert(last_seen[s].update_id == last_pub[s].update_id);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

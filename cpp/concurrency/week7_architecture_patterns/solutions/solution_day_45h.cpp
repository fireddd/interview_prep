#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>

/*
Reference solution -- Day 45h: conflating quote queue.
Seqlock write (odd = writer inside) publishes the latest quote; the dirty-flag
CAS admits each symbol into the pending ring at most once until consumed; the
consumer clears dirty BEFORE reading so racing updates re-queue themselves.
The seq_cst points (closing version store, dirty CAS, clear, reader's first
version load) form the total order that makes a non-requeued update impossible
to miss -- see the content file for the derivation.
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
        Slot& s = slots_[sym];
        const std::uint64_t v = s.version.load(std::memory_order_relaxed);
        s.version.store(v + 1, std::memory_order_relaxed);      // odd: writing
        std::atomic_thread_fence(std::memory_order_release);
        s.quote = q;
        s.version.store(v + 2, std::memory_order_seq_cst);      // even: done
        bool expected = false;
        if (s.dirty.compare_exchange_strong(expected, true,
                                            std::memory_order_seq_cst)) {
            const bool ok = pending_.push(sym);
            assert(ok);            // dirty admits each symbol at most once
        }
    }

    bool consume(std::uint32_t& sym_out, Quote& q_out) {
        if (!pending_.pop(sym_out)) return false;
        Slot& s = slots_[sym_out];
        s.dirty.store(false, std::memory_order_seq_cst);   // clear THEN read
        q_out = read_slot(s);
        return true;
    }

private:
    struct Slot {
        std::atomic<std::uint64_t> version{0};
        Quote quote{};
        std::atomic<bool> dirty{false};
    };

    static Quote read_slot(Slot& s) {
        for (;;) {
            const std::uint64_t v1 = s.version.load(std::memory_order_seq_cst);
            if (v1 & 1) continue;
            Quote q = s.quote;
            std::atomic_thread_fence(std::memory_order_acquire);
            if (s.version.load(std::memory_order_relaxed) == v1) return q;
        }
    }

    template <class T, std::size_t N>
    struct Ring {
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

    {
        ConflatingQueue<8> cq;
        std::uint32_t sym;
        Quote q;
        assert(!cq.consume(sym, q));

        cq.publish(3, Quote{10, 11, 1});
        cq.publish(3, Quote{20, 21, 2});
        cq.publish(3, Quote{30, 31, 3});
        cq.publish(5, Quote{50, 51, 4});

        assert(cq.consume(sym, q));
        assert(sym == 3 && q.bid == 30 && q.update_id == 3);
        assert(cq.consume(sym, q));
        assert(sym == 5 && q.bid == 50);
        assert(!cq.consume(sym, q));

        cq.publish(3, Quote{40, 41, 5});
        assert(cq.consume(sym, q) && sym == 3 && q.bid == 40);
        assert(!cq.consume(sym, q));
    }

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
                if (q.ask != q.bid + 1) ++violations;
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
        assert(consumed <= kUpdates);
        for (std::size_t s = 0; s < kSymbols; ++s)
            assert(last_seen[s].update_id == last_pub[s].update_id);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 45h: Backpressure -- Block, Drop, and Conflate
==================================================

Every bounded queue in this curriculum eventually returns false from push().
That moment is not an error -- it is the SYSTEM TELLING YOU THE TRUTH: the
consumer is slower than the producer. What you do next is a design decision
called the OVERFLOW POLICY, and it is one of the highest-signal questions in a
systems interview because each answer changes WHO pays for the overload:

  BLOCK (or spin) until space  -- the PRODUCER pays. Loss-free, and pressure
      propagates upstream stage by stage (day 45d's pipeline blocks all the
      way back to the feed). Right for order flow, journals, anything where
      losing a message is unacceptable. Wrong when the producer is an
      exchange: the exchange will not slow down for you; your kernel socket
      buffer overflows instead and you lose data ANYWAY, just invisibly.
  DROP-NEWEST (reject)         -- the NEW message pays. push() fails, you
      count it and move on. Keeps the oldest data; right when late entries
      are worthless anyway (a stale-order gateway under attack).
  DROP-OLDEST (overwrite)      -- the OLD message pays. The ring overwrites
      the tail like a flight recorder. Right for telemetry: the newest
      sample is the valuable one.

For MARKET DATA there is a fourth policy that dominates the other three, and
implementing it is a rite of passage: CONFLATION (coalescing). The insight is
that quote updates for one symbol are not a log, they are a STATE: if AAPL
ticked 5 times while your consumer was busy, the consumer does not need 5
messages -- it needs the LATEST one. So instead of a queue of updates, keep
one SLOT per symbol holding the newest quote plus a "dirty" flag, and a small
queue of WHICH symbols are dirty. A burst of 1,000 updates to one symbol
collapses into one slot write and (at most) one pending entry. The consumer
always reads fresh data, memory is O(symbols) not O(updates), and nothing
important is ever lost -- intermediate quotes were superseded, not dropped.
This is exactly what every real feed handler ships between the fast feed
thread and slower strategy/GUI/risk consumers.

The implementation below is lock-free and allocation-free on the hot path:
per-symbol SEQLOCK slots (version counter: odd = writer inside; readers retry
-- writers never wait for readers, the right bias when the writer is the
exchange feed) plus a dirty-flag CAS so a symbol is enqueued at most once
until consumed. The dirty flag and the seqlock version deliberately use
seq_cst at their meeting points; the comment at publish() derives the subtle
missed-update interleaving that anything weaker would permit. Demos assert
the conservation law of each policy and the conflation guarantees: final
state exact, consumed count <= produced count, and every consumed quote
internally consistent (never torn).

What you will be able to do after this lesson:
    - Choose and justify block vs drop-newest vs drop-oldest vs conflate for
      a given stream (order flow / telemetry / market data).
    - Implement a conflating queue: seqlock slots + dirty CAS + pending ring.
    - Explain why a seqlock favors the writer and how a reader detects a torn
      read (version changed / odd).
    - State each policy's conservation law and test for it.

Interview checkpoints:
    - "Your strategy thread handles 50k updates/s but the feed peaks at 2M/s.
      What sits between them?" (a conflating queue keyed by symbol)
    - "What do you lose by conflating?" (the update HISTORY -- fine for
      quotes/state, never for orders/fills, which must block or fail loudly)
    - "Why a seqlock instead of a mutex per slot?" (feed thread must never
      block on a slow reader; readers retry instead -- writer-priority)
    - "How do you stop one symbol flooding the pending queue?" (dirty flag
      CAS: a symbol is in flight at most once until the consumer clears it)
*/


namespace curriculum {

// ---------------------------------------------------------------------------
// The three classic policies on one tiny SPSC ring, so their conservation
// laws sit side by side. Slots are atomic<T> because under drop-oldest the
// producer may overwrite a slot a consumer is speculatively reading (the
// consumer's index CAS then fails and it discards the value) -- atomic slots
// make that benign instead of a data race.
// ---------------------------------------------------------------------------
template <class T, std::size_t N>
class PolicyRing {
    static_assert((N & (N - 1)) == 0);
    static_assert(std::is_trivially_copyable_v<T>);

public:
    enum class Policy { kBlock, kDropNewest, kDropOldest };

    explicit PolicyRing(Policy p) : policy_(p) {}

    // Producer side. Returns false only when a message was REJECTED
    // (drop-newest); block spins, drop-oldest always succeeds.
    bool push(const T& v) {
        for (;;) {
            const std::size_t t = tail_.load(std::memory_order_relaxed);
            if (t - head_.load(std::memory_order_acquire) == N) {  // full
                if (policy_ == Policy::kBlock) continue;   // producer pays
                if (policy_ == Policy::kDropNewest) return false;  // new pays
                // kDropOldest: old message pays. Advance head like a consumer
                // would; the CAS races fairly with the real consumer's pop.
                std::size_t h = head_.load(std::memory_order_relaxed);
                if (head_.compare_exchange_strong(h, h + 1,
                                                  std::memory_order_acq_rel,
                                                  std::memory_order_relaxed))
                    ++overwritten_;
                continue;                       // re-evaluate fullness
            }
            buf_[t & (N - 1)].store(v, std::memory_order_relaxed);
            tail_.store(t + 1, std::memory_order_release);  // publish slot
            return true;
        }
    }

    bool pop(T& out) {
        std::size_t h = head_.load(std::memory_order_relaxed);
        for (;;) {
            if (h == tail_.load(std::memory_order_acquire)) return false;
            out = buf_[h & (N - 1)].load(std::memory_order_relaxed);
            // CAS, not a plain store: under drop-oldest the PRODUCER also
            // advances head. Success = our read was of a live slot; failure =
            // the slot was overwritten under us, discard and retry.
            if (head_.compare_exchange_strong(h, h + 1,
                                              std::memory_order_acq_rel,
                                              std::memory_order_relaxed))
                return true;
        }
    }

    std::uint64_t overwritten() const { return overwritten_; }

private:
    const Policy policy_;
    std::array<std::atomic<T>, N> buf_{};
    std::uint64_t overwritten_ = 0;             // producer-thread private
    alignas(64) std::atomic<std::size_t> head_{0};
    alignas(64) std::atomic<std::size_t> tail_{0};
};

void demo_three_policies() {
    std::cout << "Demo 1: block / drop-newest / drop-oldest conservation laws\n";
    constexpr int kMsgs = 100'000;
    using Ring = PolicyRing<int, 64>;

    auto run = [&](Ring::Policy p, const char* name) {
        Ring ring(p);
        std::uint64_t accepted = 0, rejected = 0;
        std::uint64_t consumed = 0, consumed_sum = 0;
        int last_consumed = -1;
        bool order_ok = true;
        std::atomic<bool> done{false};

        std::thread consumer([&] {
            auto handle = [&](int v) {
                // Survivors must be strictly increasing: proves FIFO order
                // is kept and nothing is ever delivered twice.
                if (v <= last_consumed) order_ok = false;
                last_consumed = v;
                ++consumed;
                consumed_sum += static_cast<std::uint64_t>(v);
            };
            int v;
            for (;;) {
                if (ring.pop(v)) {
                    handle(v);
                } else if (done.load(std::memory_order_acquire)) {
                    // Producer finished AND ring observed empty afterwards:
                    // one more pop covers items pushed between our failed
                    // pop and the done-flag read; then we can safely exit.
                    if (!ring.pop(v)) break;
                    handle(v);
                }
            }
        });

        for (int i = 0; i < kMsgs; ++i) {
            if (ring.push(i)) ++accepted; else ++rejected;
        }
        done.store(true, std::memory_order_release);
        consumer.join();

        // Conservation laws:
        assert(accepted + rejected == kMsgs);              // every msg decided
        switch (p) {
            case Ring::Policy::kBlock:
                assert(rejected == 0 && consumed == kMsgs);        // loss-free
                assert(consumed_sum ==
                       static_cast<std::uint64_t>(kMsgs) * (kMsgs - 1) / 2);
                break;
            case Ring::Policy::kDropNewest:
                assert(consumed == accepted);           // all accepted arrive
                break;
            case Ring::Policy::kDropOldest:
                assert(accepted == kMsgs);              // producer never fails
                assert(consumed + ring.overwritten() == kMsgs);  // rest crushed
                assert(last_consumed == kMsgs - 1);     // newest data survives
                break;
        }
        assert(order_ok);                               // survivors in order

        std::cout << "  " << name << ": accepted=" << accepted
                  << " rejected=" << rejected << " consumed=" << consumed
                  << " overwritten=" << ring.overwritten() << "\n";
    };

    run(Ring::Policy::kBlock, "block       ");
    run(Ring::Policy::kDropNewest, "drop-newest ");
    run(Ring::Policy::kDropOldest, "drop-oldest ");
    std::cout << "  who pays: block->producer, drop-newest->new msg, "
                 "drop-oldest->old msg\n";
}

// ---------------------------------------------------------------------------
// THE market-data pattern: a conflating quote queue.
//   - One seqlock slot per symbol holds the LATEST quote (writer-priority).
//   - A dirty-flag CAS admits each symbol into the pending ring at most once.
//   - The consumer pops a symbol id, clears dirty FIRST, then snapshots the
//     slot. (Clear-then-read: an update racing with the read simply re-marks
//     dirty and re-queues -- freshness is never lost. Read-then-clear would
//     open a window where a newer quote is silently missed.)
// ---------------------------------------------------------------------------
struct Quote {
    std::int64_t  bid = 0, ask = 0;
    std::uint64_t update_id = 0;                // producer's update counter
};

template <std::size_t kSymbols>
class ConflatingQueue {
    static_assert((kSymbols & (kSymbols - 1)) == 0);

public:
    // Producer (feed thread): overwrite the slot, enqueue symbol if newly dirty.
    void publish(std::uint32_t sym, const Quote& q) {
        Slot& s = slots_[sym];
        // Seqlock write: odd version = "writer inside".
        const std::uint64_t v = s.version.load(std::memory_order_relaxed);
        s.version.store(v + 1, std::memory_order_relaxed);      // -> odd
        std::atomic_thread_fence(std::memory_order_release);    // before data
        s.quote = q;
        // seq_cst (not just release) on the closing version store, and
        // seq_cst on the dirty CAS below and on the consumer's clear/first
        // version load. Why: if the CAS FAILS (dirty already true), this
        // update is not re-queued -- correctness then requires that the
        // consumer's upcoming read of the slot cannot be stale. seq_cst puts
        // all four operations in one total order S:
        //     version=v+2  <S  CAS(fail reads true)  <S  clear(false)
        //     <S consumer's version load
        // so that load is guaranteed to see >= v+2 (the fresh quote). With
        // only acq/rel there is no such chain, and a reader that popped the
        // last pending entry could miss the newest quote forever.
        s.version.store(v + 2, std::memory_order_seq_cst);      // -> even
        bool expected = false;
        if (s.dirty.compare_exchange_strong(expected, true,
                                            std::memory_order_seq_cst)) {
            const bool ok = pending_.push(sym);
            // dirty admits each symbol at most once until consumed and the
            // ring holds kSymbols entries, so overflow is impossible:
            assert(ok);
        }
        // A hot symbol bursting 1000x therefore costs 1000 slot writes but
        // at most ONE pending entry -- that's the conflation.
    }

    // Consumer: false if nothing pending. Never blocks the producer.
    bool consume(std::uint32_t& sym_out, Quote& q_out) {
        if (!pending_.pop(sym_out)) return false;
        Slot& s = slots_[sym_out];
        // Clear BEFORE reading (seq_cst, see publish): any update racing with
        // our read re-marks dirty and re-queues the symbol.
        s.dirty.store(false, std::memory_order_seq_cst);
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
        for (;;) {                              // seqlock read: retry if torn
            const std::uint64_t v1 = s.version.load(std::memory_order_seq_cst);
            if (v1 & 1) continue;               // writer inside right now
            Quote q = s.quote;
            std::atomic_thread_fence(std::memory_order_acquire);  // data first
            const std::uint64_t v2 = s.version.load(std::memory_order_relaxed);
            if (v1 == v2) return q;             // stable snapshot: not torn
        }
    }

    // Pending ring: SPSC (one feed thread, one consumer), capacity kSymbols.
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

void demo_conflation() {
    std::cout << "Demo 2: conflating quote queue -- bursts collapse to state\n";
    constexpr std::size_t kSymbols = 64;
    constexpr std::uint64_t kUpdates = 1'000'000;

    ConflatingQueue<kSymbols> cq;
    std::array<Quote, kSymbols> last_published{};   // producer's ground truth
    std::atomic<bool> producer_done{false};

    std::array<Quote, kSymbols> last_seen{};        // consumer's view
    std::uint64_t consumed = 0, violations = 0;

    std::thread consumer([&] {
        auto handle = [&](std::uint32_t sym, const Quote& q) {
            // Internal consistency: the producer always writes ask = bid + 1
            // and update_id == bid. A torn read would break this.
            if (q.ask != q.bid + 1 ||
                q.update_id != static_cast<std::uint64_t>(q.bid))
                ++violations;
            // Freshness is monotone: never see an OLDER update than before.
            if (q.update_id < last_seen[sym].update_id) ++violations;
            last_seen[sym] = q;
            ++consumed;
            // A realistic consumer does WORK per quote (strategy eval, GUI
            // paint). Simulate it so the feed genuinely outruns us -- that
            // pressure is what conflation absorbs. (Demonstration only; no
            // assert depends on this timing.)
            for (volatile int spin = 0; spin < 2000; spin = spin + 1) {}
        };
        std::uint32_t sym;
        Quote q;
        for (;;) {
            if (cq.consume(sym, q)) {
                handle(sym, q);
            } else if (producer_done.load(std::memory_order_acquire)) {
                if (!cq.consume(sym, q)) break;     // final drain
                handle(sym, q);
            }
        }
    });

    // Feed thread: bursty updates across symbols, strictly increasing prices.
    std::uint64_t rng = 0x9E3779B97F4A7C15ull;
    for (std::uint64_t u = 0; u < kUpdates; ++u) {
        rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
        const auto sym = static_cast<std::uint32_t>(rng % kSymbols);
        const auto px = static_cast<std::int64_t>(u);
        const Quote q{px, px + 1, static_cast<std::uint64_t>(px)};
        cq.publish(sym, q);
        last_published[sym] = q;
    }
    producer_done.store(true, std::memory_order_release);
    consumer.join();

    // The conflation guarantees:
    assert(violations == 0);                        // no torn or stale reads
    assert(consumed <= kUpdates);                   // coalesced, never amplified
    for (std::size_t s = 0; s < kSymbols; ++s)      // FINAL state is exact
        assert(last_seen[s].update_id == last_published[s].update_id &&
               last_seen[s].bid == last_published[s].bid);

    std::cout << "  produced " << kUpdates << " updates -> consumer handled "
              << consumed << " (" << (kUpdates / (consumed ? consumed : 1))
              << "x conflation)\n"
              << "  asserted: zero torn/stale reads, and final state per symbol\n"
              << "  EXACTLY equals the last published quote -- history\n"
              << "  collapsed, truth preserved\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45h: Backpressure -- Block, Drop, and Conflate\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_three_policies();
    std::cout << '\n';
    curriculum::demo_conflation();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A full bounded queue is information, not an error. The overflow\n"
        "     policy decides who pays: block -> producer (loss-free, pressure\n"
        "     propagates upstream), drop-newest -> the new message, drop-oldest\n"
        "     -> the old (flight recorder). Each has a conservation law you can\n"
        "     assert -- demo 1 does.\n"
        "  2. Market data is STATE, not a log: conflate. One seqlock slot per\n"
        "     symbol + a dirty-flag CAS + a pending ring turns a 2M-update burst\n"
        "     into 'read the latest quote per symbol'. Consumed <= produced,\n"
        "     final state exact, O(symbols) memory.\n"
        "  3. Seqlock = writer-priority: the feed thread NEVER waits for a slow\n"
        "     reader; readers retry on odd/changed versions. That bias is why\n"
        "     it beats a per-slot mutex here.\n"
        "  4. Clear-dirty-THEN-read in the consumer, with the version store,\n"
        "     dirty CAS, clear, and first version load all seq_cst: that total\n"
        "     order is what guarantees a non-requeued update can never be\n"
        "     missed. Acquire/release alone is NOT enough here.\n"
        "  5. Never conflate orders or fills -- those ARE a log. Conflation is\n"
        "     for superseded state (quotes, positions, risk snapshots).\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Fred Hebert — "Handling Overload" — block vs shed vs drop as explicit
//   overflow policies, and who pays under load —
//   https://ferd.ca/handling-overload.html
// - AWS Builders' Library — "Avoiding insurmountable queue backlogs" —
//   backpressure, load shedding, and bounded queues in production —
//   https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/
// =============================================================================

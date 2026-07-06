#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#elif defined(__APPLE__)
#include <pthread.h>
#include <pthread/qos.h>
#endif

/*
Capstone -- Week 7: A Market-Data Pipeline, End to End
======================================================

Everything this week built, assembled into one program shaped like the real
thing:

    [feed]  --SPSC-->  [book builder]  --SPSC-->  [strategy]
                             |
                             +--conflated tap--> [slow monitor thread]

  - Thread-per-core stages (day 45d): three pinned workers, each the sole
    owner of its state, connected by bounded SPSC rings. Pinning is real on
    Linux (pthread_setaffinity_np) and honestly reduced to a QoS hint on
    macOS/Apple Silicon.
  - Backpressure policy (day 45h): the hot path BLOCKS (order-flow-grade,
    loss-free); the monitor tap CONFLATES (market-data-grade: the monitor is
    deliberately slow and only ever needs the latest book per symbol).
  - Measurement (the part interviewers push on): every tick is timestamped at
    the feed with steady_clock; the strategy records end-to-end tick-to-signal
    latency into a pre-allocated buffer. After the run we report p50/p90/p99/
    max. In production you'd use rdtsc at each hop; the methodology --
    timestamp at ingress, histogram at egress, look at the TAIL, never the
    mean -- is identical.

Correctness is asserted the way the week taught: the concurrent pipeline must
produce EXACTLY the same book checksum and signal count as a single-threaded
reference run of the same deterministic tick stream, per-symbol sequence
numbers must arrive strictly in order, and the conflated tap's final state
must equal the last true book state per symbol. Latency numbers are printed,
never asserted -- they are machine facts, not program invariants.

Interview checkpoints:
    - "Draw your feed-to-signal architecture and justify every queue." (SPSC
      per hop: single writer, single reader, no CAS; bounded: explicit
      backpressure; block on the trade path, conflate on the monitoring tap)
    - "How do you measure tick-to-trade, and which percentile do you quote?"
      (ingress timestamp riding in the message; p99/p99.9 -- the tail is
      where the money dies)
    - "What happens when the strategy stalls for 1ms?" (rings fill feed-side;
      feed blocks -- loss-free; the monitor tap just conflates harder)
*/


namespace curriculum {

// --------------------------- pinning (day 45d) ------------------------------
bool pin_this_thread_to_core(int core) {
#if defined(__linux__)
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(core, &set);
    return pthread_setaffinity_np(pthread_self(), sizeof(set), &set) == 0;
#elif defined(__APPLE__)
    (void)core;
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    return false;   // macOS: hint only -- no hard affinity on Apple Silicon
#else
    (void)core;
    return false;
#endif
}

// ------------------------------ SPSC ring -----------------------------------
template <class T, std::size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0);

public:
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

private:
    std::array<T, N> buf_{};
    alignas(64) std::atomic<std::size_t> head_{0};
    alignas(64) std::atomic<std::size_t> tail_{0};
};

// ------------------------------ messages ------------------------------------
using clock_type = std::chrono::steady_clock;

constexpr std::size_t kSymbols = 16;            // power of two (conflator ring)
constexpr std::uint32_t kTicks = 300'000;
constexpr std::uint32_t kWarmup = 20'000;       // excluded from the histogram

struct Tick {
    std::uint64_t ingress_ns;                   // steady_clock at the feed
    std::uint32_t symbol;
    std::uint32_t seq;                          // per-symbol
    std::int64_t  price;
    std::int64_t  qty;
    bool          done;
};

struct BookMsg {
    std::uint64_t ingress_ns;
    std::uint32_t symbol;
    std::uint32_t seq;
    std::int64_t  best_bid;
    std::int64_t  best_ask;
    bool          done;
};

// ------------------------- deterministic tick source ------------------------
struct TickGen {
    std::uint64_t s = 0x853C49E6748FEA9Bull;
    std::uint64_t raw() {
        s ^= s << 13; s ^= s >> 7; s ^= s << 17;
        return s;
    }
    Tick next(std::array<std::uint32_t, kSymbols>& seqs) {
        const std::uint64_t r = raw();
        const auto sym = static_cast<std::uint32_t>(r % kSymbols);
        Tick t{};
        t.symbol = sym;
        t.seq = seqs[sym]++;
        t.price = 100'000 + static_cast<std::int64_t>((r >> 8) % 512)
                  - 256;                         // random walk around 100k
        t.qty = 1 + static_cast<std::int64_t>((r >> 24) % 100);
        return t;
    }
};

// ------------------------------ stage logic ---------------------------------
// Book builder: per-symbol one-level book. Buys lift the ask, sells hit the
// bid; we synthesize side from qty parity to stay deterministic. Invariant
// (asserted downstream): best_bid < best_ask always.
struct BookState {
    struct Level { std::int64_t bid = 99'000, ask = 101'000; };
    std::array<Level, kSymbols> levels{};

    BookMsg apply(const Tick& t) {
        Level& lv = levels[t.symbol];
        if (t.qty & 1) {                        // "buy": improve the bid
            lv.bid = std::max(lv.bid, t.price - 1);
            if (lv.bid >= lv.ask) lv.ask = lv.bid + 1;
        } else {                                // "sell": improve the ask
            lv.ask = std::min(lv.ask, t.price + 1);
            if (lv.ask <= lv.bid) lv.bid = lv.ask - 1;
        }
        return BookMsg{t.ingress_ns, t.symbol, t.seq, lv.bid, lv.ask, false};
    }
};

// Strategy: fold every book update into a checksum, count signal fires.
struct StrategyState {
    std::uint64_t checksum = 0;
    std::uint64_t signals = 0;
    std::array<std::uint32_t, kSymbols> next_seq{};
    bool order_ok = true;
    bool book_ok = true;

    void apply(const BookMsg& m) {
        if (m.seq != next_seq[m.symbol]) order_ok = false;
        next_seq[m.symbol] = m.seq + 1;
        if (m.best_bid >= m.best_ask) book_ok = false;   // book invariant
        checksum = checksum * 1099511628211ull
                   ^ (static_cast<std::uint64_t>(m.best_bid) * 31
                      + static_cast<std::uint64_t>(m.best_ask) + m.symbol);
        if (m.best_ask - m.best_bid <= 2) ++signals;     // tight-spread signal
    }
};

StrategyState reference_run() {
    TickGen gen;
    std::array<std::uint32_t, kSymbols> seqs{};
    BookState book;
    StrategyState strat;
    for (std::uint32_t i = 0; i < kTicks; ++i)
        strat.apply(book.apply(gen.next(seqs)));
    return strat;
}

// ------------------- conflated monitor tap (day 45h) ------------------------
struct BookSnap {
    std::int64_t bid = 0, ask = 0;
    std::uint32_t seq = 0;
};

class Conflator {
public:
    void publish(std::uint32_t sym, const BookSnap& snap) {
        Slot& s = slots_[sym];
        const std::uint64_t v = s.version.load(std::memory_order_relaxed);
        s.version.store(v + 1, std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_release);
        s.snap = snap;
        s.version.store(v + 2, std::memory_order_seq_cst);  // see day 45h
        bool expected = false;
        if (s.dirty.compare_exchange_strong(expected, true,
                                            std::memory_order_seq_cst)) {
            const bool ok = pending_.push(sym);
            assert(ok);                          // capacity == kSymbols
        }
    }

    bool consume(std::uint32_t& sym, BookSnap& out) {
        if (!pending_.pop(sym)) return false;
        Slot& s = slots_[sym];
        s.dirty.store(false, std::memory_order_seq_cst);
        for (;;) {                               // seqlock read
            const std::uint64_t v1 = s.version.load(std::memory_order_seq_cst);
            if (v1 & 1) continue;
            BookSnap snap = s.snap;
            std::atomic_thread_fence(std::memory_order_acquire);
            if (s.version.load(std::memory_order_relaxed) == v1) {
                out = snap;
                return true;
            }
        }
    }

private:
    struct Slot {
        std::atomic<std::uint64_t> version{0};
        BookSnap snap{};
        std::atomic<bool> dirty{false};
    };
    std::array<Slot, kSymbols> slots_{};
    SpscRing<std::uint32_t, kSymbols> pending_;
};

// ----------------------------- the pipeline ---------------------------------
std::uint64_t now_ns() {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            clock_type::now().time_since_epoch())
            .count());
}

void run_capstone() {
    SpscRing<Tick, 8192> feed_to_book;
    SpscRing<BookMsg, 8192> book_to_strat;
    Conflator tap;

    StrategyState strat_result;
    std::vector<std::uint64_t> latencies_ns;     // pre-sized: no hot-path alloc
    latencies_ns.resize(kTicks - kWarmup);
    std::size_t lat_count = 0;

    std::array<BookSnap, kSymbols> monitor_final{};
    std::uint64_t monitor_reads = 0;
    std::atomic<bool> book_done{false};

    // Stage 1: feed -- timestamp at ingress, block when downstream is full.
    std::thread feed([&] {
        pin_this_thread_to_core(0);
        TickGen gen;
        std::array<std::uint32_t, kSymbols> seqs{};
        for (std::uint32_t i = 0; i < kTicks; ++i) {
            Tick t = gen.next(seqs);
            t.ingress_ns = now_ns();             // the tick-to-signal clock
            while (!feed_to_book.push(t)) { /* block: loss-free hot path */ }
        }
        Tick done{};
        done.done = true;
        while (!feed_to_book.push(done)) {}
    });

    // Stage 2: book builder -- owns the book; also feeds the conflated tap.
    std::thread book([&] {
        pin_this_thread_to_core(1);
        BookState state;
        Tick t;
        for (;;) {
            while (!feed_to_book.pop(t)) {}
            if (t.done) break;
            BookMsg m = state.apply(t);
            while (!book_to_strat.push(m)) {}    // block: loss-free
            // Non-blocking tap: the slow monitor NEVER back-pressures us.
            tap.publish(t.symbol,
                        BookSnap{m.best_bid, m.best_ask, m.seq});
        }
        BookMsg done{};
        done.done = true;
        while (!book_to_strat.push(done)) {}
        book_done.store(true, std::memory_order_release);
    });

    // Stage 3: strategy -- folds updates, records end-to-end latency.
    std::thread strat([&] {
        pin_this_thread_to_core(2);
        StrategyState state;
        std::uint32_t seen = 0;
        BookMsg m;
        for (;;) {
            while (!book_to_strat.pop(m)) {}
            if (m.done) break;
            state.apply(m);
            if (++seen > kWarmup)               // skip cold-start noise
                latencies_ns[lat_count++] = now_ns() - m.ingress_ns;
        }
        strat_result = state;
    });

    // Stage 4 (off the hot path): slow monitor draining the conflated tap.
    std::thread monitor([&] {
        std::uint32_t sym;
        BookSnap snap;
        for (;;) {
            if (tap.consume(sym, snap)) {
                monitor_final[sym] = snap;
                ++monitor_reads;
                // Deliberately slow consumer (GUI/risk cadence).
                for (volatile int spin = 0; spin < 5000; spin = spin + 1) {}
            } else if (book_done.load(std::memory_order_acquire)) {
                if (!tap.consume(sym, snap)) break;
                monitor_final[sym] = snap;
                ++monitor_reads;
            }
        }
    });

    feed.join();
    book.join();
    strat.join();
    monitor.join();

    // ------------------------- correctness gate ----------------------------
    const StrategyState ref = reference_run();
    assert(strat_result.order_ok);               // per-symbol FIFO end to end
    assert(strat_result.book_ok);                // bid < ask at every update
    assert(strat_result.checksum == ref.checksum);   // bit-exact vs reference
    assert(strat_result.signals == ref.signals);
    assert(lat_count == kTicks - kWarmup);       // every post-warmup tick timed

    // Monitor: conflated view's FINAL state must match the true final book.
    BookState final_book;
    {
        TickGen gen;
        std::array<std::uint32_t, kSymbols> seqs{};
        for (std::uint32_t i = 0; i < kTicks; ++i)
            final_book.apply(gen.next(seqs));
    }
    for (std::size_t s = 0; s < kSymbols; ++s) {
        assert(monitor_final[s].bid == final_book.levels[s].bid);
        assert(monitor_final[s].ask == final_book.levels[s].ask);
    }
    assert(monitor_reads <= kTicks);             // conflation never amplifies

    // --------------------------- latency report ----------------------------
    std::sort(latencies_ns.begin(), latencies_ns.end());
    auto pct = [&](double p) {
        const auto idx = static_cast<std::size_t>(
            p / 100.0 * static_cast<double>(lat_count - 1));
        return latencies_ns[idx];
    };
    std::cout << "  ticks processed:      " << kTicks << " (histogram over "
              << lat_count << " post-warmup)\n"
              << "  checksum & signals:   bit-exact vs single-threaded "
                 "reference (asserted)\n"
              << "  monitor tap:          " << monitor_reads
              << " conflated reads covered " << kTicks
              << " updates; final state exact (asserted)\n"
              << "  tick-to-signal latency (feed ingress -> strategy, 2 hops):\n"
              << "      p50: " << pct(50) << " ns\n"
              << "      p90: " << pct(90) << " ns\n"
              << "      p99: " << pct(99) << " ns\n"
              << "      max: " << latencies_ns[lat_count - 1] << " ns\n"
              << "  (latency figures are machine facts -- reported, never "
                 "asserted)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone -- Week 7: Market-Data Pipeline End to End\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::run_capstone();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. The architecture: pinned stage-per-core workers, bounded SPSC\n"
        "     ring per hop, blocking policy on the trade path, conflation on\n"
        "     the monitoring tap. Every piece was built this week; this file\n"
        "     is just composition.\n"
        "  2. Correctness of a concurrent pipeline is testable: determinize\n"
        "     the input, then assert bit-exact equality with a serial\n"
        "     reference plus per-symbol ordering and domain invariants\n"
        "     (bid < ask) at every step.\n"
        "  3. Latency methodology: timestamp rides IN the message from\n"
        "     ingress; egress computes the histogram; quote the tail (p99),\n"
        "     not the mean. Warmup is excluded -- cold caches and page faults\n"
        "     are a different conversation.\n"
        "  4. The slow consumer never touches the hot path: the tap is\n"
        "     non-blocking for the producer by construction (seqlock +\n"
        "     dirty-CAS conflation), yet its final state is provably exact.\n"
        "\nEXTENSIONS (clearly optional):\n"
        "  - Replace steady_clock with rdtsc/cntvct_el0 and calibrate.\n"
        "  - Add a journaller as a second consumer on book_to_strat via a\n"
        "     Disruptor-style sequence barrier (single writer, two readers).\n"
        "  - Shard the book stage by symbol hash (day 45d demo 2) and measure\n"
        "     the throughput/latency trade.\n";
    return 0;
}

#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Capstone -- Week 3: A Simulated NIC Behind the Full Four-Ring Protocol
======================================================================

Day 08's single-threaded demo taught the ownership dance; this capstone runs
the REAL thing, minus only the silicon: a NIC thread and an app thread
communicate exclusively through the four AF_XDP-style descriptor rings, with
every frame's ownership tracked and asserted on every transition, under
concurrency, at rate.

           app                          "NIC" (thread)
      ------------                     ----------------
      FILL ring  ------ frame ids ------>  DMA targets      (app -> nic)
      RX ring    <----- frame ids -------  packets arrived  (nic -> app)
      TX ring    ------ frame ids ------>  please transmit  (app -> nic)
      COMP ring  <----- frame ids -------  sent, yours again(nic -> app)

The app is a market-data forwarder: it takes each arriving "MDPK" packet,
parses and validates it IN PLACE (zero copy -- the payload never leaves its
frame), rewrites it into an "ORDR" packet in the same frame, and hands the
same frame to TX. The NIC validates every transmitted packet byte-for-byte
(sequence order, checksum) -- so any ownership bug, torn write, or recycled-
too-early frame becomes an assertion failure, not a mystery. Frames flow
fill -> RX -> (app) -> TX -> completion -> fill, forever, with only
kFrames = 64 frames backing an unbounded packet stream: steady-state
allocation is ZERO, exactly like a production mempool/UMEM.

Measurement, because a capstone must measure: the NIC stamps each packet's
frame with its arrival time (steady_clock ns -- the stand-in for the NIC's
hardware timestamp); the app records (tx_handoff - arrival) per packet: the
full RX-queue wait + parse + rewrite latency of a busy-polled bypass path.
We report p50/p90/p99/max after warmup. On this machine expect double-digit
to low-hundreds of ns at p50 -- the same order as day 06's SPSC hop and
40-100x below its kernel path, which is the whole point of the week.

Correctness gate (all asserted): every one of the 300k packets is forwarded
exactly once, in order, with valid rewritten checksums, by construction of
the asserts in both threads; every ownership transition is legal; at
shutdown all 64 frames are back in app custody with the fill+idle count
exactly 64 (conservation: no frame leaked, none duplicated).

Interview checkpoints:
    - "Implement the UMEM fill/completion protocol." (this file, minus the
      simulation seams)
    - "How many frames do you need?" (enough to cover RX burst depth + app
      latency x arrival rate + TX in flight; too few -> fill starvation ->
      the NIC drops -- day 08 demonstrated that failure mode)
    - "Where's the zero-copy?" (parse and REWRITE in the frame; only frame
      IDS move through rings; assert the payload address never changes)
    - "How would you measure this path in production?" (NIC hardware
      timestamps at RX, rdtsc at each stage, histogram the deltas, watch
      p99 -- mean is a lie)
*/


namespace curriculum {

using clock_type = std::chrono::steady_clock;

constexpr std::size_t kFrames = 64;
constexpr std::size_t kFrameSize = 2048;
constexpr std::uint32_t kPackets = 300'000;
constexpr std::uint32_t kWarmup = 20'000;

// ---------------------------------------------------------------------------
// SPSC descriptor ring (day 44's design; descriptors are frame ids).
// ---------------------------------------------------------------------------
template <std::size_t N>
class DescRing {
    static_assert((N & (N - 1)) == 0);

public:
    bool push(std::uint32_t v) {
        const std::size_t t = tail_.load(std::memory_order_relaxed);
        if (t - head_.load(std::memory_order_acquire) == N) return false;
        buf_[t & (N - 1)] = v;
        // Release: the frame's payload writes (done by the pusher while it
        // OWNED the frame) become visible to the popper. This store is the
        // ownership handover -- there is no other synchronization, and none
        // is needed.
        tail_.store(t + 1, std::memory_order_release);
        return true;
    }
    bool pop(std::uint32_t& v) {
        const std::size_t h = head_.load(std::memory_order_relaxed);
        if (h == tail_.load(std::memory_order_acquire)) return false;
        v = buf_[h & (N - 1)];
        head_.store(h + 1, std::memory_order_release);
        return true;
    }
    std::size_t size() const {
        return tail_.load(std::memory_order_acquire) -
               head_.load(std::memory_order_acquire);
    }

private:
    std::array<std::uint32_t, N> buf_{};
    alignas(64) std::atomic<std::size_t> head_{0};
    alignas(64) std::atomic<std::size_t> tail_{0};
};

// ---------------------------------------------------------------------------
// UMEM + explicit ownership. Transitions are synchronized by the rings'
// release/release pairs; the atomic owner tags exist to ASSERT the protocol
// (relaxed is enough -- they piggyback on the rings' ordering).
// ---------------------------------------------------------------------------
enum class Owner : std::uint8_t { kApp = 0, kNic = 1 };

struct Umem {
    std::array<std::array<std::uint8_t, kFrameSize>, kFrames> frame{};
    std::array<std::atomic<Owner>, kFrames> owner{};

    std::uint8_t* data(std::uint32_t f) { return frame[f].data(); }

    void transfer(std::uint32_t f, Owner from, Owner to) {
        const Owner cur = owner[f].load(std::memory_order_relaxed);
        assert(cur == from && "ownership protocol violation");
        (void)cur;
        owner[f].store(to, std::memory_order_relaxed);
    }
};

// Packet layout inside a frame:
//   [0..3]   magic "MDPK" (market data) / "ORDR" (rewritten by the app)
//   [4..7]   u32 sequence number
//   [8..15]  u64 arrival timestamp (ns) -- the "NIC hardware timestamp"
//   [16..19] u32 payload length P
//   [20..20+P) payload bytes
//   [20+P..20+P+4) u32 checksum = sum of payload bytes
struct PacketView {
    std::uint8_t* p;
    char magic(int i) const { return static_cast<char>(p[i]); }
    void set_magic(const char* m) { std::memcpy(p, m, 4); }
    std::uint32_t seq() const { std::uint32_t v; std::memcpy(&v, p + 4, 4); return v; }
    void set_seq(std::uint32_t v) { std::memcpy(p + 4, &v, 4); }
    std::uint64_t ts() const { std::uint64_t v; std::memcpy(&v, p + 8, 8); return v; }
    void set_ts(std::uint64_t v) { std::memcpy(p + 8, &v, 8); }
    std::uint32_t len() const { std::uint32_t v; std::memcpy(&v, p + 16, 4); return v; }
    void set_len(std::uint32_t v) { std::memcpy(p + 16, &v, 4); }
    std::uint8_t* payload() { return p + 20; }
    const std::uint8_t* payload() const { return p + 20; }
    std::uint32_t checksum_field() const {
        std::uint32_t v;
        std::memcpy(&v, p + 20 + len(), 4);
        return v;
    }
    void set_checksum_field(std::uint32_t v) { std::memcpy(p + 20 + len(), &v, 4); }
    std::uint32_t compute_checksum() const {
        std::uint32_t s = 0;
        const std::uint32_t n = len();
        for (std::uint32_t i = 0; i < n; ++i) s += payload()[i];
        return s;
    }
};

std::uint64_t now_ns() {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            clock_type::now().time_since_epoch())
            .count());
}

// ---------------------------------------------------------------------------
// The run.
// ---------------------------------------------------------------------------
struct Report {
    std::uint32_t forwarded = 0;
    std::uint32_t nic_validated = 0;
    std::uint32_t rx_starved_polls = 0;
    std::vector<std::uint64_t> latencies_ns;
    const std::uint8_t* first_payload_addr = nullptr;
    const std::uint8_t* last_payload_addr = nullptr;
};

void run_capstone() {
    Umem umem;
    DescRing<kFrames> fill, rx, tx, comp;
    std::atomic<bool> nic_done{false};
    Report rep;
    rep.latencies_ns.resize(kPackets - kWarmup);

    // App loans every frame before the NIC starts (thread-creation HB edge).
    for (std::uint32_t f = 0; f < kFrames; ++f) {
        umem.transfer(f, Owner::kApp, Owner::kNic);
        const bool ok = fill.push(f);
        assert(ok);
    }

    // ---------------- the "hardware": wire in, validator out ---------------
    std::thread nic([&] {
        std::uint32_t rx_seq = 0;              // next seq to deliver
        std::uint32_t tx_expect = 0;           // next seq we must see sent
        std::uint64_t rng = 0xA5A5A5A55A5A5A5Aull;

        while (rx_seq < kPackets || tx_expect < kPackets) {
            // RX side: if the wire has packets and we hold a loaned frame,
            // "DMA" one in and publish it.
            std::uint32_t f;
            if (rx_seq < kPackets && fill.pop(f)) {
                assert(umem.owner[f].load(std::memory_order_relaxed) ==
                       Owner::kNic);           // may only touch loaned frames
                PacketView pkt{umem.data(f)};
                rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
                const std::uint32_t plen = 64 + (rng % 256);   // 64..319B
                pkt.set_magic("MDPK");
                pkt.set_seq(rx_seq);
                pkt.set_len(plen);
                for (std::uint32_t i = 0; i < plen; ++i)
                    pkt.payload()[i] =
                        static_cast<std::uint8_t>((rx_seq + i * 7) & 0xFF);
                pkt.set_checksum_field(pkt.compute_checksum());
                pkt.set_ts(now_ns());          // "hardware" RX timestamp
                const bool ok = rx.push(f);    // release: publish payload
                assert(ok);
                ++rx_seq;
            }

            // TX side: validate and "send" anything the app handed us.
            if (tx.pop(f)) {
                assert(umem.owner[f].load(std::memory_order_relaxed) ==
                       Owner::kNic);
                PacketView pkt{umem.data(f)};
                // The app must have rewritten MDPK -> ORDR, in order, with a
                // correct checksum -- byte-exact validation on every packet.
                assert(pkt.magic(0) == 'O' && pkt.magic(1) == 'R' &&
                       pkt.magic(2) == 'D' && pkt.magic(3) == 'R');
                assert(pkt.seq() == tx_expect);
                assert(pkt.checksum_field() == pkt.compute_checksum());
                ++tx_expect;
                ++rep.nic_validated;           // nic-thread-private counter
                const bool ok = comp.push(f);  // "sent": frame back to app
                assert(ok);
            }
        }
        nic_done.store(true, std::memory_order_release);
    });

    // ------------------------- the app: forwarder --------------------------
    std::thread app([&] {
        std::uint32_t next_seq = 0;
        std::uint32_t forwarded = 0;
        std::size_t lat_i = 0;

        while (forwarded < kPackets) {
            std::uint32_t f;
            // Reap completions first: recycling promptly is what keeps the
            // fill ring fed (day 08's starvation lesson).
            while (comp.pop(f)) {
                umem.transfer(f, Owner::kNic, Owner::kApp);  // ours again
                umem.transfer(f, Owner::kApp, Owner::kNic);  // ...re-loaned
                const bool ok = fill.push(f);
                assert(ok);
            }

            if (!rx.pop(f)) {                  // busy-poll the RX ring
                ++rep.rx_starved_polls;
                continue;
            }
            umem.transfer(f, Owner::kNic, Owner::kApp);

            // Parse + validate IN PLACE -- zero copy, and we prove it by
            // recording payload addresses (they must live inside umem).
            PacketView pkt{umem.data(f)};
            assert(pkt.magic(0) == 'M' && pkt.magic(1) == 'D' &&
                   pkt.magic(2) == 'P' && pkt.magic(3) == 'K');
            assert(pkt.seq() == next_seq);                 // in order
            assert(pkt.checksum_field() == pkt.compute_checksum());
            if (rep.first_payload_addr == nullptr)
                rep.first_payload_addr = pkt.payload();
            rep.last_payload_addr = pkt.payload();

            // Rewrite into an order -- same frame, same bytes rearranged:
            // flip magic, tweak the payload's first byte (a "side" flag),
            // recompute the checksum. NO memcpy to another buffer, ever.
            pkt.set_magic("ORDR");
            pkt.payload()[0] = static_cast<std::uint8_t>('B');
            pkt.set_checksum_field(pkt.compute_checksum());

            // Latency: NIC arrival stamp -> TX handoff, the bypass path's
            // queueing + processing time.
            if (next_seq >= kWarmup)
                rep.latencies_ns[lat_i++] = now_ns() - pkt.ts();

            umem.transfer(f, Owner::kApp, Owner::kNic);
            while (!tx.push(f)) {}             // hand the SAME frame to TX
            ++next_seq;
            ++forwarded;
        }
        rep.forwarded = forwarded;

        // Shutdown: reap the remaining completions so every frame comes home.
        while (!nic_done.load(std::memory_order_acquire) ||
               comp.size() > 0) {
            std::uint32_t f;
            if (comp.pop(f)) {
                umem.transfer(f, Owner::kNic, Owner::kApp);
                umem.transfer(f, Owner::kApp, Owner::kNic);
                const bool ok = fill.push(f);
                assert(ok);
            }
        }
    });

    nic.join();
    app.join();

    // -------------------------- correctness gate ---------------------------
    assert(rep.forwarded == kPackets);
    assert(rep.nic_validated == kPackets);     // every packet sent, in order
    // Conservation: all frames are back in the fill ring (loaned, idle).
    assert(fill.size() + rx.size() + tx.size() + comp.size() == kFrames);
    assert(rx.size() == 0 && tx.size() == 0 && comp.size() == 0);
    // Zero-copy evidence: payload pointers always lived inside the UMEM.
    const auto* base = umem.data(0);
    const auto* end = umem.data(kFrames - 1) + kFrameSize;
    assert(rep.first_payload_addr >= base && rep.first_payload_addr < end);
    assert(rep.last_payload_addr >= base && rep.last_payload_addr < end);

    // ------------------------------ report ---------------------------------
    std::sort(rep.latencies_ns.begin(), rep.latencies_ns.end());
    auto pct = [&](double p) {
        return rep.latencies_ns[static_cast<std::size_t>(
            p / 100.0 * static_cast<double>(rep.latencies_ns.size() - 1))];
    };
    std::cout << "  packets forwarded:     " << rep.forwarded
              << " (every one validated byte-exact by the NIC, in order)\n"
              << "  frames backing it all: " << kFrames
              << " (conserved -- all home at shutdown, asserted)\n"
              << "  empty RX polls (busy-poll cost of being early): "
              << rep.rx_starved_polls << "\n"
              << "  rx->tx latency over " << rep.latencies_ns.size()
              << " post-warmup packets:\n"
              << "      p50: " << pct(50) << " ns\n"
              << "      p90: " << pct(90) << " ns\n"
              << "      p99: " << pct(99) << " ns\n"
              << "      max: " << rep.latencies_ns.back() << " ns\n"
              << "  (compare day 06: the kernel path costs ~1.5us per hop\n"
              << "   BEFORE any parsing -- this whole pipeline fits in a\n"
              << "   fraction of one wakeup; numbers printed, not asserted)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone -- Week 3: Simulated NIC, Four Rings, Zero Copy\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::run_capstone();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. The four-ring protocol IS kernel bypass: fill (loan), RX\n"
        "     (arrive), TX (send), completion (return). Frame ids move;\n"
        "     payloads never do. 64 frames served 300k packets with zero\n"
        "     steady-state allocation.\n"
        "  2. Ownership is the safety contract: one owner per frame, flips\n"
        "     only at ring boundaries, and the ring's release-store is the\n"
        "     only synchronization needed. Every transition here is asserted\n"
        "     -- in production the assert is a segfault or silent corruption.\n"
        "  3. Recycle completions BEFORE polling RX: the fill ring is the\n"
        "     NIC's oxygen (day 08 showed the drops when it starves).\n"
        "  4. Measure rx->tx with the NIC's arrival stamp and report tails:\n"
        "     this path p50s in the low hundreds of ns -- day 06's kernel\n"
        "     hop wouldn't even have woken up yet.\n"
        "\nEXTENSIONS (clearly optional):\n"
        "  - Batch the rings (peek/consume k at a time) and measure the\n"
        "     throughput/latency trade like rx_burst(32) does.\n"
        "  - Add a second app consumer on a second RX ring (RSS by seq%2)\n"
        "     and preserve per-flow order.\n"
        "  - Replace steady_clock with cntvct_el0 reads and calibrate.\n";
    return 0;
}

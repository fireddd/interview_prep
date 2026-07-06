#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>

/*
Exercise -- Day 08: the UMEM ownership protocol
===============================================

Fill in Forwarder::loan_all, Forwarder::process_one and Forwarder::recycle
so the asserts pass. Study content/day_08_userspace_networking.cpp and the
capstone first. The rings, UMEM, and simulated NIC are provided; you are
writing the APP side of the AF_XDP dance -- exactly the code that breaks in
production when someone touches a frame they no longer own.

loan_all(): move every frame app -> nic (set owner FIRST, then push to the
  fill ring -- after the push the other side may touch it instantly) and
  fill.push it. All pushes must succeed (assert).

process_one(): pop one descriptor from rx (return false if empty). Take
  ownership (nic -> app). Validate the packet in place: magic "PKT!", read
  the u32 seq at offset 4, assert it equals expected_seq_, advance
  expected_seq_. Then rewrite byte 0 to 'A' (an "ack", in place -- zero
  copy) and RECYCLE the frame (app -> nic, push to fill; assert success).
  Return true.

recycle_leftovers(): after the NIC stops, frames may still sit in rx. Pop
  them all, taking ownership back (nic -> app), WITHOUT processing (their
  seq order was already fixed by the ring). Return how many were reclaimed.

Quiz:
Q1: Why must the owner tag flip BEFORE pushing the frame id into a ring,
    not after?
A1: the push publishes the frame to the other side, which may act on it
    immediately (on real hardware: DMA into it). Flipping after the push is
    a window where both sides believe they own the frame.
Q2: The NIC "drops" when fill is empty. Map that to real AF_XDP.
A2: identical: if the fill ring has no frames when packets arrive, the
    driver has nowhere to DMA -- packets are dropped at the NIC. Keeping
    the fill ring fed (recycling promptly) is the app's responsibility.
Q3: Why does the exercise validate packets IN the frame instead of
    memcpying them out first?
A3: the copy is exactly what bypass exists to avoid; production parsers
    read the NIC's memory directly. The discipline is: only while you own
    the frame.
*/

namespace curriculum {

constexpr std::size_t kFrames = 8;
constexpr std::size_t kFrameSize = 64;

enum class Owner : std::uint8_t { kApp, kNic };

template <std::size_t N>
class DescRing {
    static_assert((N & (N - 1)) == 0);

public:
    bool push(std::uint32_t v) {
        if (tail_ - head_ == N) return false;
        buf_[tail_ & (N - 1)] = v;
        ++tail_;
        return true;
    }
    bool pop(std::uint32_t& v) {
        if (head_ == tail_) return false;
        v = buf_[head_ & (N - 1)];
        ++head_;
        return true;
    }
    std::size_t size() const { return tail_ - head_; }

private:
    std::array<std::uint32_t, N> buf_{};
    std::size_t head_ = 0, tail_ = 0;
};

struct Umem {
    std::array<std::array<std::uint8_t, kFrameSize>, kFrames> frame{};
    std::array<Owner, kFrames> owner{};        // starts kApp
};

// Provided: the simulated NIC. It asserts IT only touches loaned frames.
struct SimNic {
    Umem& umem;
    DescRing<kFrames>& fill;
    DescRing<kFrames>& rx;
    std::uint32_t wire_seq = 0;
    std::uint32_t dropped = 0;

    void deliver(int packets) {
        for (int i = 0; i < packets; ++i) {
            std::uint32_t f;
            if (!fill.pop(f)) {
                ++dropped;                     // fill starvation = drop
                continue;
            }
            assert(umem.owner[f] == Owner::kNic);
            auto* d = umem.frame[f].data();
            std::memcpy(d, "PKT!", 4);
            std::memcpy(d + 4, &wire_seq, 4);
            ++wire_seq;
            const bool ok = rx.push(f);
            assert(ok);
        }
    }
};

class Forwarder {
public:
    Forwarder(Umem& u, DescRing<kFrames>& fill, DescRing<kFrames>& rx)
        : umem_(u), fill_(fill), rx_(rx) {}

    void loan_all() {
        // TODO(you)
        (void)umem_;                    // silence unused-member warnings --
        (void)fill_;                    // delete these lines as you use the
        (void)rx_;                      // members for real
        (void)expected_seq_;
    }

    bool process_one() {
        // TODO(you)
        return false;
    }

    std::uint32_t recycle_leftovers() {
        // TODO(you)
        return 0;
    }

    std::uint32_t processed() const { return processed_; }

private:
    Umem& umem_;
    DescRing<kFrames>& fill_;
    DescRing<kFrames>& rx_;
    std::uint32_t expected_seq_ = 0;
    std::uint32_t processed_ = 0;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    Umem umem;
    DescRing<kFrames> fill, rx;
    SimNic nic{umem, fill, rx, 0, 0};
    Forwarder app(umem, fill, rx);

    // 1) loan_all puts every frame in the fill ring, owned by the NIC.
    app.loan_all();
    assert(fill.size() == kFrames);
    for (std::size_t f = 0; f < kFrames; ++f)
        assert(umem.owner[f] == Owner::kNic);

    // 2) steady state: NIC delivers bursts, app keeps up -> no drops,
    //    everything in order, frames keep cycling.
    for (int round = 0; round < 50; ++round) {
        nic.deliver(4);
        for (int i = 0; i < 4; ++i) assert(app.process_one());
        assert(!app.process_one());            // rx drained each round
    }
    assert(nic.dropped == 0);
    assert(app.processed() == 200);

    // 3) overload: NIC floods more than the app drains -> drops appear at
    //    the NIC (not corruption, not crashes -- DROPS).
    nic.deliver(static_cast<int>(kFrames) + 5);     // more than frames exist
    assert(nic.dropped == 5);                       // exactly the overflow
    while (app.process_one()) {}
    assert(app.processed() == 200 + kFrames);

    // 4) shutdown conservation: nothing left in rx, all frames re-loaned.
    assert(app.recycle_leftovers() == 0);           // we drained everything
    assert(fill.size() == kFrames);                 // all frames home
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

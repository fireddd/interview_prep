#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>

/*
Reference solution -- Day 08: the app side of the UMEM ownership dance.
Owner flips strictly BEFORE ring pushes (the push is the publication);
packets are validated and acked in place (zero copy); recycling is
immediate so the fill ring never starves while we're keeping up.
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
    std::array<Owner, kFrames> owner{};
};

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
                ++dropped;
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
        for (std::uint32_t f = 0; f < kFrames; ++f) {
            assert(umem_.owner[f] == Owner::kApp);
            umem_.owner[f] = Owner::kNic;      // flip BEFORE publishing
            const bool ok = fill_.push(f);
            assert(ok);
        }
    }

    bool process_one() {
        std::uint32_t f;
        if (!rx_.pop(f)) return false;
        assert(umem_.owner[f] == Owner::kNic);
        umem_.owner[f] = Owner::kApp;          // the RX entry hands it to us

        auto* d = umem_.frame[f].data();       // parse IN PLACE (zero copy)
        assert(std::memcmp(d, "PKT!", 4) == 0);
        std::uint32_t seq;
        std::memcpy(&seq, d + 4, 4);
        assert(seq == expected_seq_);
        ++expected_seq_;
        d[0] = 'A';                            // ack, rewritten in the frame

        umem_.owner[f] = Owner::kNic;          // flip BEFORE publishing
        const bool ok = fill_.push(f);         // recycle promptly
        assert(ok);
        ++processed_;
        return true;
    }

    std::uint32_t recycle_leftovers() {
        std::uint32_t reclaimed = 0;
        std::uint32_t f;
        while (rx_.pop(f)) {
            assert(umem_.owner[f] == Owner::kNic);
            umem_.owner[f] = Owner::kApp;
            umem_.owner[f] = Owner::kNic;      // straight back on loan
            const bool ok = fill_.push(f);
            assert(ok);
            ++reclaimed;
        }
        return reclaimed;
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

    app.loan_all();
    assert(fill.size() == kFrames);
    for (std::size_t f = 0; f < kFrames; ++f)
        assert(umem.owner[f] == Owner::kNic);

    for (int round = 0; round < 50; ++round) {
        nic.deliver(4);
        for (int i = 0; i < 4; ++i) assert(app.process_one());
        assert(!app.process_one());
    }
    assert(nic.dropped == 0);
    assert(app.processed() == 200);

    nic.deliver(static_cast<int>(kFrames) + 5);
    assert(nic.dropped == 5);
    while (app.process_one()) {}
    assert(app.processed() == 200 + kFrames);

    assert(app.recycle_leftovers() == 0);
    assert(fill.size() == kFrames);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>

/*
Solution - Day 22: The C++ Memory Model, Deep Dive
==================================================

Reference implementation of the message-passing handoff.

publish() writes the non-atomic payload and then RELEASE-stores the flag:
everything written before the release becomes visible to any thread that later
ACQUIRE-loads the flag and sees the stored value. consume() spins on an
ACQUIRE-load of the flag, so once it reads 1 the release store synchronizes-with
this load, giving:

    payload writes  --seq-before-->  release store
    release store   --sync-with-->   acquire load
    acquire load    --seq-before-->  payload reads
    => every write happens-before every read; no data race; full payload seen.

The same tests() as the exercise; prints "All tests passed."
*/

namespace curriculum {

constexpr int kN = 64;

struct Channel {
    int payload[kN];            // NON-atomic buffer
    std::atomic<int> ready{0};  // handoff flag
};

// Producer: fill the payload, then RELEASE-store the flag to publish it.
void publish(Channel& ch, int base) {
    for (int i = 0; i < kN; ++i)
        ch.payload[i] = base + i;                       // (1) fill buffer
    ch.ready.store(1, std::memory_order_release);       // (2) publish
}

// Consumer: ACQUIRE-load the flag until it reads 1, then read the payload.
void consume(const Channel& ch, int* out) {
    while (ch.ready.load(std::memory_order_acquire) == 0) {
        // spin until the published flag is observed
    }
    for (int i = 0; i < kN; ++i)                          // now race-free
        out[i] = ch.payload[i];
}

}  // namespace curriculum

static void tests() {
    constexpr int kRounds = 3000;
    for (int r = 0; r < kRounds; ++r) {
        curriculum::Channel ch;
        int out[curriculum::kN];
        for (int i = 0; i < curriculum::kN; ++i) out[i] = -1;  // sentinel

        const int base = r * 1000;
        std::thread producer([&] { curriculum::publish(ch, base); });
        std::thread consumer([&] { curriculum::consume(ch, out); });
        producer.join();
        consumer.join();

        for (int i = 0; i < curriculum::kN; ++i)
            assert(out[i] == base + i && "consumer did not observe full payload");
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

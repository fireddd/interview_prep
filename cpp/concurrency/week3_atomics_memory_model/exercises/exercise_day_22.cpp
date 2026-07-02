#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>

/*
Exercise - Day 22: The C++ Memory Model, Deep Dive
==================================================

Problem:
    Implement the two sides of a message-passing handoff between two threads.
    A producer writes a non-atomic payload buffer and then flips an atomic
    `ready` flag. A consumer spins on the flag and, once it sees `ready == 1`,
    reads the payload. You must:

      (A) publish(): fill payload[0..N) with payload[i] = base + i, then set the
          flag using the CORRECT memory_order so the writes are published.
      (B) consume(): spin-load the flag using the CORRECT memory_order, and once
          it observes ready == 1, read payload back into `out[i]`.

    Choose the orderings that create a synchronizes-with edge between the store
    and the load, so every payload write happens-before every payload read. Get
    them right and the handoff is race-free and always returns the full payload.

    The stubs below are unimplemented -- consume() returns without filling `out`,
    so tests() will FAIL until you write both halves correctly.

Quiz:
Q1: Define SEQUENCED-BEFORE.
A1: An ordering WITHIN a single thread: A is sequenced-before B if A comes before
    B in program order at a sequence point. It says nothing across threads.

Q2: Define SYNCHRONIZES-WITH.
A2: A cross-thread edge: a release store on an atomic synchronizes-with an
    acquire load of the SAME atomic that reads the stored value.

Q3: Define HAPPENS-BEFORE.
A3: The transitive closure of sequenced-before and synchronizes-with. If A
    happens-before B, B is guaranteed to observe everything A did. Two unordered
    conflicting accesses (one a write) form a data race = undefined behavior.

Q4: Which relation does a release store / acquire load pair create, and what does
    it buy the message-passing handoff?
A4: It creates a synchronizes-with edge from the store to the load. Combined with
    sequenced-before on each side, every payload write happens-before every
    payload read, so reading the payload after seeing the flag is race-free.

Q5: For a pure statistics counter vs. publishing a payload pointer, relaxed or
    acq_rel?
A5: Counter: relaxed -- you need atomicity (no lost/torn increments) but not any
    ordering of surrounding memory. Publishing a pointer to data the reader will
    dereference: you need release on the store (and acquire on the load) so the
    pointed-to data is visible; relaxed would be a data race on that data.

Q6: What does seq_cst cost on x86 vs ARM, and why prefer acquire/release?
A6: x86 has a strong hardware model: acquire/release loads and stores are
    essentially free; only a seq_cst STORE needs an expensive fence (MFENCE /
    lock xchg). ARM/Power are weakly ordered: acquire/release are cheap real
    barriers while seq_cst is pricier. Downgrading seq_cst -> acquire/release is
    a real latency win when you need only the pairwise edge, not a global total
    order.
*/

namespace curriculum {

constexpr int kN = 64;

// Shared handoff state for one round.
struct Channel {
    int payload[kN];            // NON-atomic buffer
    std::atomic<int> ready{0};  // handoff flag
};

// (A) Producer side. Fill ch.payload[i] = base + i for i in [0, kN), then set
// ch.ready to 1 so the consumer can observe it. Pick the memory_order that
// PUBLISHES the payload writes.
void publish(Channel& ch, int base) {
    (void)ch;
    (void)base;
    // TODO(you): write payload[0..kN) = base + i, then release-store ready = 1.
    // Hint: the flag store should use std::memory_order_release.
}

// (B) Consumer side. Spin until ch.ready is observed as 1 using the memory_order
// that pairs with publish()'s store, then copy the payload into out[0..kN).
void consume(const Channel& ch, int* out) {
    (void)ch;
    (void)out;
    // TODO(you): spin on ch.ready.load(<order>) until it reads 1, then copy
    // ch.payload[i] into out[i]. Hint: the flag load should use
    // std::memory_order_acquire so it synchronizes-with the release store.
}

}  // namespace curriculum

// tests(): run the handoff across two threads many times. If publish/consume use
// orderings that establish happens-before, the consumer always reads the full
// payload. Left unimplemented, `out` keeps its sentinel and the assert fires.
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

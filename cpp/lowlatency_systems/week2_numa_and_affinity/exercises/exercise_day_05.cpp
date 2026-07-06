#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <new>
#include <thread>

#include <pthread.h>
#if defined(__linux__)
#include <sched.h>
#elif defined(__APPLE__)
#include <pthread/qos.h>
#endif

/*
Exercise -- Day 05: placement primitives + the ping-pong harness
================================================================

Fill in the three pieces so the asserts pass. Study
content/day_05_thread_affinity.cpp first.

1. PaddedCounters: lay out two atomic counters so they CANNOT false-share:
   each on its own cache line (alignas with
   std::hardware_destructive_interference_size). The test asserts the
   layout with offsetof-style pointer arithmetic, so this is deterministic.

2. request_top_scheduling_class(): the portable "do the best this OS can"
   placement call. On Linux: pin the CALLING thread to `preferred_core` with
   pthread_setaffinity_np and return true iff it stuck (verify with
   pthread_getaffinity_np). On macOS: set QOS_CLASS_USER_INTERACTIVE, verify
   with pthread_get_qos_class_np, and return false (be honest: it is a class,
   not a pin). Elsewhere: return false.

3. pingpong(rounds): the cross-core handoff harness. Two threads share ONE
   atomic counter; thread A increments only when the value is even, thread B
   only when odd (spin otherwise, acquire loads / acq_rel RMW). After
   joining, the counter must equal exactly 2*rounds -- the proof that every
   single increment alternated cores.

Quiz:
Q1: Why do the two counters in PaddedCounters need SEPARATE lines even
    though two different threads never touch the same counter?
A1: coherence works on whole lines, not variables: a write to counter A
    invalidates the line in the other core's cache, taking innocent counter
    B with it -- that IS false sharing.
Q2: hardware_destructive_interference_size vs
    hardware_constructive_interference_size?
A2: destructive = keep things AT LEAST this far apart to avoid ping-pong
    (pad to it); constructive = keep things WITHIN this to share a line on
    purpose (pack hot read-together fields).
Q3: Your pinned Linux thread still shows latency spikes every 4ms. What's
    left to turn off?
A3: the scheduler tick and stray IRQs on that core: nohz_full + isolcpus +
    IRQ affinity; also SMT sibling noise (disable HT or pin nothing there).
*/

namespace curriculum {

struct PaddedCounters {
    // TODO(you): two atomics, each on its own destructive-interference line.
    std::atomic<std::uint64_t> a{0};
    std::atomic<std::uint64_t> b{0};
};

bool request_top_scheduling_class(int preferred_core) {
    // TODO(you): per-OS behavior described above.
    (void)preferred_core;
    return true;   // wrong on purpose for non-Linux: be honest about hints
}

std::uint64_t pingpong(std::uint64_t rounds) {
    // TODO(you): two threads alternating on one atomic; return final value.
    (void)rounds;
    return 0;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) layout: the two counters must sit on different cache lines.
    {
        PaddedCounters c;
        const auto pa = reinterpret_cast<std::uintptr_t>(&c.a);
        const auto pb = reinterpret_cast<std::uintptr_t>(&c.b);
        const std::size_t line =
#ifdef __cpp_lib_hardware_interference_size
            std::hardware_destructive_interference_size;
#else
            64;
#endif
        const std::uintptr_t distance = pb > pa ? pb - pa : pa - pb;
        assert(distance >= line);                    // not on one line
        assert(sizeof(PaddedCounters) >= 2 * line);  // padding is real
    }

    // 2) honest placement: on macOS this MUST return false (QoS != pin);
    //    on Linux it must return true (hard pin verified).
    {
        const bool pinned = request_top_scheduling_class(0);
#if defined(__linux__)
        assert(pinned == true);
#else
        assert(pinned == false);
#endif
    }

    // 3) the handoff protocol is exact: every increment alternates.
    {
        assert(pingpong(1) == 2);
        assert(pingpong(100'000) == 200'000);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

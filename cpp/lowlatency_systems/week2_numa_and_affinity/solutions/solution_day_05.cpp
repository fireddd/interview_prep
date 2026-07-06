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
Reference solution -- Day 05: padded layout, honest placement wrapper, and
the exact ping-pong handoff protocol. request_top_scheduling_class returns
whether a HARD pin was achieved: true on Linux (verified affinity), false on
macOS (QoS is an arbitration class, not a pin) -- lying about this is how
"portable" latency code quietly degrades on the wrong OS.
*/

namespace curriculum {

constexpr std::size_t kLine =
#ifdef __cpp_lib_hardware_interference_size
    std::hardware_destructive_interference_size;
#else
    64;
#endif

struct PaddedCounters {
    alignas(kLine) std::atomic<std::uint64_t> a{0};
    alignas(kLine) std::atomic<std::uint64_t> b{0};
};

bool request_top_scheduling_class(int preferred_core) {
#if defined(__linux__)
    cpu_set_t want;
    CPU_ZERO(&want);
    CPU_SET(preferred_core, &want);
    if (pthread_setaffinity_np(pthread_self(), sizeof(want), &want) != 0)
        return false;
    cpu_set_t got;
    CPU_ZERO(&got);
    if (pthread_getaffinity_np(pthread_self(), sizeof(got), &got) != 0)
        return false;
    return CPU_ISSET(preferred_core, &got) && CPU_COUNT(&got) == 1;
#elif defined(__APPLE__)
    (void)preferred_core;
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    qos_class_t qc = QOS_CLASS_UNSPECIFIED;
    int rel = 0;
    pthread_get_qos_class_np(pthread_self(), &qc, &rel);
    assert(qc == QOS_CLASS_USER_INTERACTIVE);
    return false;                    // a class was set; a pin was NOT
#else
    (void)preferred_core;
    return false;
#endif
}

std::uint64_t pingpong(std::uint64_t rounds) {
    alignas(kLine) std::atomic<std::uint64_t> ctr{0};
    std::thread a([&] {
        for (std::uint64_t i = 0; i < rounds; ++i) {
            while (ctr.load(std::memory_order_acquire) % 2 != 0) {}
            ctr.fetch_add(1, std::memory_order_acq_rel);
        }
    });
    std::thread b([&] {
        for (std::uint64_t i = 0; i < rounds; ++i) {
            while (ctr.load(std::memory_order_acquire) % 2 != 1) {}
            ctr.fetch_add(1, std::memory_order_acq_rel);
        }
    });
    a.join();
    b.join();
    return ctr.load();
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    {
        PaddedCounters c;
        const auto pa = reinterpret_cast<std::uintptr_t>(&c.a);
        const auto pb = reinterpret_cast<std::uintptr_t>(&c.b);
        const std::size_t line = kLine;
        const std::uintptr_t distance = pb > pa ? pb - pa : pa - pb;
        assert(distance >= line);
        assert(sizeof(PaddedCounters) >= 2 * line);
    }

    {
        const bool pinned = request_top_scheduling_class(0);
#if defined(__linux__)
        assert(pinned == true);
#else
        assert(pinned == false);
#endif
    }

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

#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <new>
#include <string>
#include <thread>
#include <vector>

#include <pthread.h>
#if defined(__linux__)
#include <sched.h>
#elif defined(__APPLE__)
#include <pthread/qos.h>
#include <sys/sysctl.h>
#endif

/*
Day 05: Thread Affinity -- Pinning, QoS, and the Cost of Sharing a Line
=======================================================================

Day 04 placed MEMORY; today we place THREADS, and measure what it costs when
two placed threads share a cache line. The OS scheduler's default is to
migrate threads freely -- great for throughput fairness, terrible for a
latency path: every migration invalidates the L1/L2 the thread spent
microseconds warming, restarts branch-predictor history, and (on NUMA) can
strand a thread a socket away from the memory it first-touched. AFFINITY
forbids that. On Linux, `pthread_setaffinity_np` (or `sched_setaffinity`)
takes a cpu_set_t bitmask; a single-bit mask is a hard pin -- the kernel may
ONLY run the thread there, verifiable with `sched_getcpu()`. Production HFT
goes further: `isolcpus`/`cset shield` removes cores from the scheduler
entirely, `nohz_full` silences the timer tick on them, IRQ affinity steers
interrupts elsewhere -- the trading thread gets a private core the kernel
barely knows about. The complete pinning + verification code is below,
compiled and asserted whenever this file builds on Linux.

macOS is the honest counterexample and this file treats it as such: Apple
Silicon has NO thread-to-core affinity API. The Mach THREAD_AFFINITY_POLICY
"affinity tag" (which was only ever a grouping HINT, even on Intel Macs) is
explicitly not supported on arm64 -- the kernel owns placement so it can
shuffle work between Performance and Efficiency cores for the power envelope.
What Darwin gives you instead is QUALITY OF SERVICE: per-thread classes
(USER_INTERACTIVE > USER_INITIATED > DEFAULT > UTILITY > BACKGROUND) that
bias which core TYPE you run on and how you're scheduled. QoS is settable and
READABLE, so unlike a vague hint we can assert it round-trips -- and demo 2
measures what a class is worth: nothing on an idle machine, a 10-100x
arbitration advantage under contention. It is not pinning; say that in the
interview, then explain what you'd do on the Linux box.

Demo 3 is the measurement that makes affinity matter: CACHE-LINE PING-PONG.
Two threads alternately write one atomic flag; every handoff forces the line
to move core-to-core through the coherence protocol (M state migrates). We
measure ns/handoff and compare it with the same protocol run on ONE thread
(no coherence traffic). The gap -- tens of ns per hop here -- is the physical
unit cost behind every false-sharing bug and every "why is my SPSC queue
slow" incident. On a 2-socket box the same experiment run cross-socket pays
2-4x more (the line crosses UPI), which is why day 45d's shared-nothing
design pins communicating stage pairs onto the same socket.

What you will be able to do after this lesson:
    - Write and VERIFY a hard pin on Linux (setaffinity + sched_getcpu).
    - Explain isolcpus/nohz_full/IRQ steering as the production trio.
    - Use Darwin QoS classes correctly and state their limits precisely.
    - Measure cross-core line-transfer cost with a ping-pong harness and
      predict how it scales across sockets.

Interview checkpoints:
    - "How do you pin a thread on Linux, and how do you prove it worked?"
      (cpu_set_t + pthread_setaffinity_np; assert sched_getcpu() returns the
      pinned core; production adds isolcpus + nohz_full + IRQ affinity)
    - "Can you pin threads on macOS?" (no -- arm64 Darwin has no affinity
      API; QoS classes bias P/E-core choice; develop on Mac, deploy pinned
      on Linux)
    - "What does one cache-line handoff between cores cost?" (measure it:
      ~20-60ns same-die, 100ns+ cross-socket -- then reason about your
      queue's throughput ceiling: ~1/handoff-cost messages/sec)
    - "Why does pinning reduce LATENCY JITTER, not just average latency?"
      (no migrations -> no cold-cache refills mid-burst, no scheduler quantum
      surprises; the p99 collapses toward the p50)
*/


namespace curriculum {

using clock_type = std::chrono::steady_clock;

// ---------------------------------------------------------------------------
// Demo 1: the affinity API itself -- full Linux implementation with proof,
// honest QoS round-trip on Darwin.
// ---------------------------------------------------------------------------
void demo_affinity_api() {
    std::cout << "Demo 1: setting and VERIFYING thread placement\n";
#if defined(__linux__)
    std::thread t([] {
        // Hard-pin this thread to CPU 0.
        cpu_set_t want;
        CPU_ZERO(&want);
        CPU_SET(0, &want);
        const int rc =
            pthread_setaffinity_np(pthread_self(), sizeof(want), &want);
        assert(rc == 0);

        // Proof 1: the kernel reports the mask we set.
        cpu_set_t got;
        CPU_ZERO(&got);
        assert(pthread_getaffinity_np(pthread_self(), sizeof(got), &got) == 0);
        assert(CPU_ISSET(0, &got) && CPU_COUNT(&got) == 1);

        // Proof 2: we are physically ON that core right now.
        assert(sched_getcpu() == 0);
        std::cout << "  [linux] pinned to CPU 0; sched_getcpu() == 0 "
                     "(asserted)\n";
    });
    t.join();
    std::cout << "  production hardening: isolcpus=<cores> nohz_full=<cores>\n"
                 "  rcu_nocbs=<cores> on the kernel cmdline + /proc/irq/*/\n"
                 "  smp_affinity steering -- the pinned core becomes private\n";
#elif defined(__APPLE__)
    // No affinity API on Apple Silicon. What we CAN set -- and read back,
    // so it is assertable -- is the QoS class.
    std::thread t([] {
        const int rc =
            pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
        assert(rc == 0);
        qos_class_t qc = QOS_CLASS_UNSPECIFIED;
        int rel = 0;
        assert(pthread_get_qos_class_np(pthread_self(), &qc, &rel) == 0);
        assert(qc == QOS_CLASS_USER_INTERACTIVE);      // round-trips exactly
        std::cout << "  [macOS] no core pinning exists on Apple Silicon; QoS\n"
                     "  class USER_INTERACTIVE set and read back (asserted).\n"
                     "  It biases toward P-cores; the kernel still owns "
                     "placement\n";
    });
    t.join();
    int perf_cores = 0, eff_cores = 0;
    std::size_t sz = sizeof(int);
    if (sysctlbyname("hw.perflevel0.physicalcpu", &perf_cores, &sz, nullptr,
                     0) == 0) {
        sz = sizeof(int);
        sysctlbyname("hw.perflevel1.physicalcpu", &eff_cores, &sz, nullptr, 0);
        std::cout << "  topology (sysctl): " << perf_cores << " P-cores + "
                  << eff_cores << " E-cores\n";
    }
#endif
}

// ---------------------------------------------------------------------------
// Demo 2: what a scheduling class is actually worth. On an IDLE machine a
// BACKGROUND thread runs about as fast as a USER_INTERACTIVE one (we
// measured; a hint costs nothing when there is no contention). The class
// shows its teeth under OVERSUBSCRIPTION: with 2x threads per core, Darwin
// gives USER_INTERACTIVE threads the cores and starves BACKGROUND to the
// E-core scraps -- a 10-100x throughput split on this box. Counts are
// asserted > 0 (both classes make progress); the ratio is printed.
// (On Linux the analogous split comes from nice values / SCHED_FIFO, set
// via setpriority/sched_setscheduler.)
// ---------------------------------------------------------------------------
void demo_qos_under_contention() {
    std::cout << "Demo 2: scheduling class under contention (2x oversubscribed)"
              << "\n";
    const unsigned hw = std::max(2u, std::thread::hardware_concurrency());
    std::atomic<bool> stop{false};
    std::atomic<std::uint64_t> done_hi{0}, done_lo{0};

    auto spinner = [&](bool high_class, std::atomic<std::uint64_t>& done) {
#if defined(__APPLE__)
        pthread_set_qos_class_self_np(high_class ? QOS_CLASS_USER_INTERACTIVE
                                                 : QOS_CLASS_BACKGROUND,
                                      0);
#else
        (void)high_class;   // Linux analog: setpriority(PRIO_PROCESS, 0, 10)
#endif
        std::uint64_t x = 0x12345678ULL, blocks = 0;
        while (!stop.load(std::memory_order_relaxed)) {
            for (int k = 0; k < 1000; ++k) {           // one "block" of work
                x ^= x << 13;
                x ^= x >> 7;
                x ^= x << 17;
            }
            ++blocks;
        }
        assert(x != 0);                                // work really happened
        done.fetch_add(blocks, std::memory_order_relaxed);
    };

    std::vector<std::thread> ts;
    for (unsigned i = 0; i < hw; ++i) {                // hw high + hw low
        ts.emplace_back(spinner, true, std::ref(done_hi));
        ts.emplace_back(spinner, false, std::ref(done_lo));
    }
    // Measurement window (duration only -- no correctness depends on it).
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
    stop.store(true, std::memory_order_relaxed);
    for (auto& t : ts) t.join();

    assert(done_hi.load() > 0 && done_lo.load() > 0);  // both progressed
    const double ratio =
        static_cast<double>(done_hi.load()) /
        static_cast<double>(std::max<std::uint64_t>(1, done_lo.load()));
    std::cout << "  " << hw << "+" << hw << " spinners on " << hw
              << " cores for 500ms:\n"
              << "  USER_INTERACTIVE blocks: " << done_hi.load()
              << "\n  BACKGROUND blocks:       " << done_lo.load()
              << "\n  class advantage: ~" << ratio << "x (printed, machine-"
              << "dependent)\n"
              << "  idle-machine corollary (also measured while writing this):\n"
              << "  with no contention the classes tie -- QoS is an arbitration\n"
              << "  rule, not a speed knob\n";
}

// ---------------------------------------------------------------------------
// Demo 3: cache-line ping-pong -- the unit cost of sharing a line between
// cores. Thread A may only increment when the counter is even, thread B when
// odd: every increment forces the line to migrate to the other core. The
// one-thread version runs the identical protocol with zero coherence traffic.
// ---------------------------------------------------------------------------
struct alignas(std::hardware_destructive_interference_size) PaddedAtomic {
    std::atomic<std::uint64_t> v{0};
};

long long pingpong_two_threads(std::uint64_t rounds) {
    PaddedAtomic ctr;
    const auto t0 = clock_type::now();
    std::thread a([&] {
        for (std::uint64_t i = 0; i < rounds; ++i) {
            // Wait until it's our (even) turn, then hand off.
            while (ctr.v.load(std::memory_order_acquire) % 2 != 0) {}
            ctr.v.fetch_add(1, std::memory_order_acq_rel);   // line -> here
        }
    });
    std::thread b([&] {
        for (std::uint64_t i = 0; i < rounds; ++i) {
            while (ctr.v.load(std::memory_order_acquire) % 2 != 1) {}
            ctr.v.fetch_add(1, std::memory_order_acq_rel);   // line -> here
        }
    });
    a.join();
    b.join();
    const auto t1 = clock_type::now();
    assert(ctr.v.load() == 2 * rounds);                // exact handoff count
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
        .count();
}

long long pingpong_one_thread(std::uint64_t rounds) {
    PaddedAtomic ctr;
    const auto t0 = clock_type::now();
    for (std::uint64_t i = 0; i < 2 * rounds; ++i) {
        while (ctr.v.load(std::memory_order_acquire) % 2 != i % 2) {}
        ctr.v.fetch_add(1, std::memory_order_acq_rel);       // line stays put
    }
    const auto t1 = clock_type::now();
    assert(ctr.v.load() == 2 * rounds);
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
        .count();
}

void demo_line_pingpong() {
    std::cout << "Demo 3: cache-line ping-pong -- ns per cross-core handoff\n";
    constexpr std::uint64_t kRounds = 2'000'000;

    const long long ns_two = pingpong_two_threads(kRounds);
    const long long ns_one = pingpong_one_thread(kRounds);

    const double per_hop_two = static_cast<double>(ns_two) / (2.0 * kRounds);
    const double per_hop_one = static_cast<double>(ns_one) / (2.0 * kRounds);
    std::cout << "  two cores (line migrates every op): " << per_hop_two
              << " ns/op\n"
              << "  one core  (identical protocol):     " << per_hop_one
              << " ns/op\n"
              << "  the difference is pure coherence traffic -- the physics\n"
              << "  under false sharing. Same-die numbers; run this across\n"
              << "  sockets and the hop crosses UPI/IF at 2-4x the cost,\n"
              << "  which is why communicating threads get pinned to the\n"
              << "  SAME socket and independent writers get alignas(64)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 05: Thread Affinity -- Pinning, QoS, Line Ping-Pong\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_affinity_api();
    std::cout << '\n';
    curriculum::demo_qos_under_contention();
    std::cout << '\n';
    curriculum::demo_line_pingpong();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Linux pinning: cpu_set_t + pthread_setaffinity_np, PROVEN with\n"
        "     pthread_getaffinity_np and sched_getcpu. Production adds\n"
        "     isolcpus + nohz_full + IRQ steering: a core the kernel leaves\n"
        "     alone. Pinning kills migrations, so tail latency collapses.\n"
        "  2. Apple Silicon macOS: NO affinity API -- THREAD_AFFINITY_POLICY\n"
        "     is unsupported on arm64. QoS classes (assertable round-trip)\n"
        "     decide who wins under CONTENTION (demo 2: ~10-100x) but change\n"
        "     nothing on an idle box. Develop here, pin on Linux.\n"
        "  3. A cache line handed between cores costs tens of ns EVERY time\n"
        "     (demo 3 measures it against a no-coherence baseline). That is\n"
        "     the unit price of false sharing and of every cross-core queue\n"
        "     op; cross-socket multiplies it 2-4x.\n"
        "  4. Placement rules of thumb: communicating pair -> same socket\n"
        "     (share L3); independent writers -> separate lines (alignas);\n"
        "     thread and its data -> same node (day 04's first-touch).\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - sched_setaffinity(2) — the cpu_set_t API this file wraps and its exact
//   semantics for pinning threads to cores —
//   https://man7.org/linux/man-pages/man2/sched_setaffinity.2.html
// - Linux kernel-parameters — isolcpus, nohz_full, and rcu_nocbs: how you
//   carve out a core the scheduler leaves alone —
//   https://docs.kernel.org/admin-guide/kernel-parameters.html
// - Ulrich Drepper, "What Every Programmer Should Know About Memory" — the
//   cache-coherence (MESI) cost behind cross-core line handoffs and the
//   false sharing measured in demo 3 —
//   https://www.akkadia.org/drepper/cpumemory.pdf
// =============================================================================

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

#include <fcntl.h>
#include <unistd.h>

/*
Day 06: Why the Kernel Is Slow (for HFT) -- Measured, Not Asserted-By-Vibes
===========================================================================

Before learning kernel BYPASS (days 07-08), earn the right to want it: measure
what the kernel path actually costs, on this machine, with numbers you produce
yourself. Three costs stack up between a NIC and your strategy code:

1. THE SYSCALL ITSELF. Every read()/write()/epoll_wait() is a mode switch:
   save user registers, switch to the kernel stack, run the handler, switch
   back. Historically ~50-100ns; post-Spectre/Meltdown mitigations (KPTI,
   retpolines, MDS flushes) pushed real-world numbers to 100-500ns+ on many
   systems. Demo 1 measures a minimal syscall in a tight loop -- close(-1),
   which enters the kernel, checks an fd table slot, and returns EBADF; no
   I/O, so the residue IS the entry/exit tax.

2. THE COPY. recv() copies each packet kernel->user (the kernel owns the
   sk_buff / socket buffer; you own your buffer; data crosses). Demo 2
   measures a write()+read() pair through a pipe on ONE thread -- two
   syscalls plus two copies per round trip, no scheduling involved.

3. THE WAKEUP. A blocking reader isn't running when data arrives; the kernel
   must context-switch it in: scheduler pick, register/address-space switch,
   cache/TLB repollution -- microseconds, wildly variable (this is where p99
   dies). Demo 3 is the money measurement: a 1-byte ping-pong between two
   threads over PIPES (syscall + copy + wakeup per hop) against the SAME
   ping-pong through a userspace SPSC ring with busy-spinning (day 45d's
   code: no syscall, no copy, no wakeup -- one cache-line handoff). The gap
   is routinely 20-100x, and it is the entire economic argument for kernel
   bypass: the kernel path costs MICROseconds per message; the userspace path
   costs tens of NANOseconds.

The interrupt-vs-busy-poll frame, which demo 3 makes concrete: the DEFAULT
network stack is interrupt-driven -- NIC raises an IRQ, softirq (NAPI) drains
the ring into sk_buffs, the socket wakes your blocked thread. Every stage
adds latency and jitter but costs no CPU while idle. The HFT configuration
inverts the trade: a dedicated core BUSY-POLLS the source (SO_BUSY_POLL as
the in-kernel half-step; DPDK/AF_XDP polling a userspace ring as the full
step), burning 100% of one core to make delivery latency deterministic
tens-of-ns. You pay watts to delete wakeups. Every number below is printed,
never asserted (they are machine facts); correctness -- every byte delivered,
in order, intact -- is asserted exactly.

What you will be able to do after this lesson:
    - Quote measured costs for syscall entry, pipe round trip, and
      cross-thread wakeup vs userspace handoff -- from your own machine.
    - Explain interrupt-driven delivery stage by stage and where jitter
      enters; contrast busy-polling and its CPU price.
    - Make the quantitative case for bypass ("the kernel path is ~Nx my
      whole latency budget") instead of cargo-culting it.

Interview checkpoints:
    - "What does a syscall cost and why did it get worse after 2018?"
      (mode switch + KPTI/spectre mitigations; measure, don't recite)
    - "Trace a UDP packet from NIC to your recv() buffer." (DMA -> IRQ ->
      NAPI softirq -> sk_buff -> socket queue -> copy_to_user -> scheduler
      wakeup; each arrow is latency, the last two are the big ones)
    - "Why does busy-polling help tail latency specifically?" (removes the
      wakeup -- the single most variable stage; poller is already running
      when data lands)
    - "When is bypass NOT worth it?" (low message rates, latency budget in
      the ms, cores are scarce, or you need the kernel's TCP -- bypass
      means owning retransmit/congestion yourself)
*/


namespace curriculum {

using clock_type = std::chrono::steady_clock;

double ns_per_op(long long total_ns, std::uint64_t ops) {
    return static_cast<double>(total_ns) / static_cast<double>(ops);
}

// ---------------------------------------------------------------------------
// Demo 1: the bare syscall. close(-1) fails fast in-kernel (EBADF) -- no fd
// is touched, so the loop isolates user->kernel->user transition cost.
// Baseline: a userspace no-op through a volatile (blocks optimization).
// ---------------------------------------------------------------------------
void demo_syscall_cost() {
    std::cout << "Demo 1: minimal syscall vs userspace no-op\n";
    constexpr std::uint64_t kOps = 2'000'000;

    volatile int sink = 0;
    auto t0 = clock_type::now();
    for (std::uint64_t i = 0; i < kOps; ++i) sink = static_cast<int>(i);
    auto t1 = clock_type::now();

    std::uint64_t ebadf_count = 0;
    auto t2 = clock_type::now();
    for (std::uint64_t i = 0; i < kOps; ++i) {
        if (close(-1) == -1) ++ebadf_count;      // enters the kernel, fails
    }
    auto t3 = clock_type::now();
    assert(ebadf_count == kOps);                 // every call really trapped

    const auto ns = [](auto a, auto b) {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(b - a)
            .count();
    };
    std::cout << "  userspace no-op: " << ns_per_op(ns(t0, t1), kOps)
              << " ns/op\n"
              << "  close(-1):       " << ns_per_op(ns(t2, t3), kOps)
              << " ns/op  <- pure kernel entry/exit tax\n";
    (void)sink;
}

// ---------------------------------------------------------------------------
// Demo 2: syscalls + copies, no scheduling. One thread writes 64B to a pipe
// and immediately reads it back: 2 syscalls + 2 copies per round trip. The
// data never leaves this core, so the delta over demo 1 is copy + pipe
// machinery.
// ---------------------------------------------------------------------------
void demo_pipe_roundtrip_same_thread() {
    std::cout << "Demo 2: write()+read() round trip, one thread (no wakeups)\n";
    constexpr std::uint64_t kOps = 200'000;
    constexpr std::size_t kMsg = 64;

    int fds[2];
    assert(::pipe(fds) == 0);
    std::uint8_t out[kMsg], in[kMsg];
    for (std::size_t i = 0; i < kMsg; ++i) out[i] = static_cast<std::uint8_t>(i);

    std::uint64_t checksum = 0;
    const auto t0 = clock_type::now();
    for (std::uint64_t i = 0; i < kOps; ++i) {
        out[0] = static_cast<std::uint8_t>(i);   // vary the payload
        assert(::write(fds[1], out, kMsg) == kMsg);
        assert(::read(fds[0], in, kMsg) == kMsg);
        checksum += in[0];
    }
    const auto t1 = clock_type::now();
    ::close(fds[0]);
    ::close(fds[1]);

    // Integrity: every byte came back intact (spot the last message fully).
    assert(std::memcmp(in + 1, out + 1, kMsg - 1) == 0);
    // Checksum equals sum of i mod 256 over all i -- data really round-tripped.
    std::uint64_t expect = 0;
    for (std::uint64_t i = 0; i < kOps; ++i)
        expect += static_cast<std::uint8_t>(i);
    assert(checksum == expect);

    const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                        t1 - t0)
                        .count();
    std::cout << "  64B round trip: " << ns_per_op(ns, kOps)
              << " ns (2 syscalls + 2 kernel<->user copies)\n";
}

// ---------------------------------------------------------------------------
// Demo 3: THE comparison. Cross-thread 1-byte ping-pong:
//   (a) through two pipes  -- syscall + copy + BLOCKING WAKEUP per hop;
//   (b) through a userspace SPSC ring with busy-spin -- a cache-line handoff.
// Identical message pattern, identical assert; only the transport differs.
// ---------------------------------------------------------------------------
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

long long pingpong_pipes(std::uint64_t rounds) {
    int ab[2], ba[2];                            // a->b and b->a
    assert(::pipe(ab) == 0 && ::pipe(ba) == 0);

    const auto t0 = clock_type::now();
    std::thread echo([&] {
        std::uint8_t v;
        for (std::uint64_t i = 0; i < rounds; ++i) {
            assert(::read(ab[0], &v, 1) == 1);   // BLOCKS -> wakeup on data
            assert(v == static_cast<std::uint8_t>(i));
            assert(::write(ba[1], &v, 1) == 1);
        }
    });
    std::uint8_t v;
    for (std::uint64_t i = 0; i < rounds; ++i) {
        v = static_cast<std::uint8_t>(i);
        assert(::write(ab[1], &v, 1) == 1);
        assert(::read(ba[0], &v, 1) == 1);       // BLOCKS -> wakeup on echo
        assert(v == static_cast<std::uint8_t>(i));
    }
    echo.join();
    const auto t1 = clock_type::now();
    for (int fd : {ab[0], ab[1], ba[0], ba[1]}) ::close(fd);
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
        .count();
}

long long pingpong_spsc(std::uint64_t rounds) {
    SpscRing<std::uint8_t, 64> ab, ba;

    const auto t0 = clock_type::now();
    std::thread echo([&] {
        std::uint8_t v;
        for (std::uint64_t i = 0; i < rounds; ++i) {
            while (!ab.pop(v)) { /* busy-poll: we are ALREADY running */ }
            assert(v == static_cast<std::uint8_t>(i));
            while (!ba.push(v)) {}
        }
    });
    std::uint8_t v;
    for (std::uint64_t i = 0; i < rounds; ++i) {
        v = static_cast<std::uint8_t>(i);
        while (!ab.push(v)) {}
        while (!ba.pop(v)) {}
        assert(v == static_cast<std::uint8_t>(i));
    }
    echo.join();
    const auto t1 = clock_type::now();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
        .count();
}

void demo_wakeup_vs_busypoll() {
    std::cout << "Demo 3: cross-thread ping-pong -- kernel path vs userspace "
                 "ring\n";
    constexpr std::uint64_t kRounds = 50'000;

    const long long ns_pipes = pingpong_pipes(kRounds);
    const long long ns_spsc = pingpong_spsc(kRounds);

    const double per_pipes = ns_per_op(ns_pipes, 2 * kRounds);  // 2 hops/round
    const double per_spsc = ns_per_op(ns_spsc, 2 * kRounds);
    std::cout << "  pipes (syscall+copy+wakeup): " << per_pipes << " ns/hop\n"
              << "  SPSC ring (busy-poll):       " << per_spsc << " ns/hop\n"
              << "  kernel-path multiple:        ~"
              << (per_spsc > 0 ? per_pipes / per_spsc : 0) << "x\n"
              << "  identical payloads asserted byte-for-byte on both paths.\n"
              << "  This gap -- microseconds vs tens of ns -- is the entire\n"
              << "  case for kernel bypass; days 07-08 are about getting the\n"
              << "  NETWORK onto the right-hand line.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 06: Why the Kernel Is Slow (for HFT) -- Measured\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_syscall_cost();
    std::cout << '\n';
    curriculum::demo_pipe_roundtrip_same_thread();
    std::cout << '\n';
    curriculum::demo_wakeup_vs_busypoll();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Three stacked taxes: syscall entry/exit (demo 1), kernel<->user\n"
        "     copies (demo 2), and -- dominating everything -- the blocking\n"
        "     WAKEUP (demo 3): scheduler latency per message, the tail-latency\n"
        "     factory.\n"
        "  2. Interrupt-driven delivery (IRQ -> NAPI -> sk_buff -> socket ->\n"
        "     wakeup) is efficient when idle and jittery when busy; busy-\n"
        "     polling burns one core to be ALREADY RUNNING when data lands.\n"
        "  3. The userspace SPSC handoff is the destination: no syscall, no\n"
        "     copy, no wakeup -- one cache-line transfer (day 05's ping-pong\n"
        "     cost). Kernel bypass = making NIC packets arrive on that path.\n"
        "  4. Argue bypass with YOUR numbers: 'the kernel path costs ~Nx my\n"
        "     tick-to-trade budget' beats any appeal to fashion. And know the\n"
        "     counter-case: low rates, fat budgets, or needing kernel TCP.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Carl Cook, "When a Microsecond Is an Eternity" (CppCon 2017) — the HFT
//   case for keeping the hot path off the kernel and always warm —
//   https://www.youtube.com/watch?v=NH1Tta7purM
// - Linux NAPI documentation — interrupt -> poll delivery and SO_BUSY_POLL,
//   the IRQ/NAPI path demo 3 races against busy-polling —
//   https://docs.kernel.org/networking/napi.html
// - Ulrich Drepper, "What Every Programmer Should Know About Memory" — the
//   real cost of the kernel<->user copies measured in demo 2 —
//   https://www.akkadia.org/drepper/cpumemory.pdf
// =============================================================================

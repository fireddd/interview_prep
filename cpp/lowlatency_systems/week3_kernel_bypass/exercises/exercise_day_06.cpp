#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <thread>

#include <unistd.h>

/*
Exercise -- Day 06: build the measurement toolkit
=================================================

Fill in the three functions so the asserts pass. Study
content/day_06_kernel_cost.cpp first. These are the tools you use to argue
for (or against!) kernel bypass with numbers instead of folklore.

time_ns(f, reps): run f() exactly `reps` times inside ONE steady_clock
  bracket (t0 before the loop, t1 after) and return TOTAL elapsed ns.
  Timing each call individually would measure the clock, not f.

pipe_roundtrip(fds_w, fds_r, payload, reps): write the 1-byte payload to
  fds_w and read it back from fds_r, `reps` times, on THIS thread. Return
  the sum of all bytes read (so the test can prove data really moved).
  Assert each write/read returns 1.

spsc_pingpong(rounds): two threads, two SpscRing<uint8_t, 64> (provided).
  Thread A pushes i&0xFF into ring1 and busy-pops ring2; the echo thread
  busy-pops ring1 and pushes the value back into ring2. Return the sum of
  everything A popped. (Same protocol as the pipe version -- that symmetry
  is what makes the timing comparison fair.)

Quiz:
Q1: Why is close(-1) a good syscall to time, and getpid() a risky one?
A1: close(-1) always enters the kernel and fails fast with no side effects;
    getpid may be cached in userspace by libc (vDSO-like), so you'd time a
    function call and conclude syscalls are free.
Q2: Your pipe ping-pong shows 2us/hop but production shows 20us. Name two
    things the microbenchmark is missing.
A2: a loaded scheduler (run queues, other wakeups -> longer wakeup latency)
    and cold caches/TLB after real context switches between different
    working sets; microbenchmarks ping-pong between two hot threads.
Q3: The SPSC version burns two cores at 100%. When is that the WRONG trade?
A3: when message rates are low and cores are scarce/energy-bound: you pay
    two cores forever to save microseconds nobody needs; blocking (or
    adaptive spin-then-park) is then correct.
*/

namespace curriculum {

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

template <class F>
long long time_ns(F&& f, std::uint64_t reps) {
    // TODO(you): one clock bracket around the whole loop; return total ns.
    (void)f;
    (void)reps;
    return -1;
}

std::uint64_t pipe_roundtrip(int fd_w, int fd_r, std::uint8_t payload,
                             std::uint64_t reps) {
    // TODO(you): write+read the byte `reps` times; return sum of bytes read.
    (void)fd_w;
    (void)fd_r;
    (void)payload;
    (void)reps;
    return 0;
}

std::uint64_t spsc_pingpong(std::uint64_t rounds) {
    // TODO(you): two rings, one echo thread, busy-poll both sides; return
    // the sum of the values thread A receives back.
    (void)rounds;
    return 0;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) time_ns: a real bracket. A loop of 1M trivial ops must take a
    //    positive, sane amount of time (< 1s), and more reps more time-ish
    //    (we only assert positivity + ordering of magnitude bounds --
    //    timing VALUES are never asserted tightly).
    {
        volatile int sink = 0;
        const long long t = time_ns([&] { sink = sink + 1; }, 1'000'000);
        assert(t > 0);
        assert(t < 1'000'000'000);              // < 1s for 1M no-ops
    }

    // 2) pipe_roundtrip: bytes really move through the kernel.
    {
        int fds[2];
        assert(::pipe(fds) == 0);
        const std::uint64_t sum = pipe_roundtrip(fds[1], fds[0], 7, 1000);
        assert(sum == 7ull * 1000);             // every byte came back
        ::close(fds[0]);
        ::close(fds[1]);
    }

    // 3) spsc_pingpong: sum of (i & 0xFF) over rounds.
    {
        std::uint64_t expect = 0;
        for (std::uint64_t i = 0; i < 5000; ++i) expect += (i & 0xFF);
        assert(spsc_pingpong(5000) == expect);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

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
Reference solution -- Day 06: the measurement toolkit. One clock bracket
around the whole rep loop; a same-thread pipe round trip (2 syscalls + 2
copies each); and the SPSC busy-poll ping-pong that the pipe version is
raced against in the content file.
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
    const auto t0 = std::chrono::steady_clock::now();
    for (std::uint64_t i = 0; i < reps; ++i) f();
    const auto t1 = std::chrono::steady_clock::now();
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
        .count();
}

std::uint64_t pipe_roundtrip(int fd_w, int fd_r, std::uint8_t payload,
                             std::uint64_t reps) {
    std::uint64_t sum = 0;
    for (std::uint64_t i = 0; i < reps; ++i) {
        std::uint8_t v = payload;
        assert(::write(fd_w, &v, 1) == 1);      // user -> kernel copy
        assert(::read(fd_r, &v, 1) == 1);       // kernel -> user copy
        sum += v;
    }
    return sum;
}

std::uint64_t spsc_pingpong(std::uint64_t rounds) {
    SpscRing<std::uint8_t, 64> to_echo, from_echo;
    std::thread echo([&] {
        std::uint8_t v;
        for (std::uint64_t i = 0; i < rounds; ++i) {
            while (!to_echo.pop(v)) {}
            while (!from_echo.push(v)) {}
        }
    });
    std::uint64_t sum = 0;
    std::uint8_t v;
    for (std::uint64_t i = 0; i < rounds; ++i) {
        v = static_cast<std::uint8_t>(i & 0xFF);
        while (!to_echo.push(v)) {}
        while (!from_echo.pop(v)) {}
        sum += v;
    }
    echo.join();
    return sum;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    {
        volatile int sink = 0;
        const long long t = time_ns([&] { sink = sink + 1; }, 1'000'000);
        assert(t > 0);
        assert(t < 1'000'000'000);
    }

    {
        int fds[2];
        assert(::pipe(fds) == 0);
        const std::uint64_t sum = pipe_roundtrip(fds[1], fds[0], 7, 1000);
        assert(sum == 7ull * 1000);
        ::close(fds[0]);
        ::close(fds[1]);
    }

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

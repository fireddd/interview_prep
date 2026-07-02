#include <cassert>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <optional>
#include <queue>
#include <thread>

/*
Solution - Day 37: Inter-Process Communication (IPC)
====================================================
Reference implementation for exercise_day_37.cpp. Standalone; compiles, runs,
prints "All tests passed."
*/

namespace curriculum {

void encode_u32(std::uint32_t v, unsigned char out[4]) {
    out[0] = static_cast<unsigned char>(v >> 24);   // most significant byte first
    out[1] = static_cast<unsigned char>(v >> 16);
    out[2] = static_cast<unsigned char>(v >> 8);
    out[3] = static_cast<unsigned char>(v);
}

std::uint32_t decode_u32(const unsigned char in[4]) {
    return (static_cast<std::uint32_t>(in[0]) << 24) |
           (static_cast<std::uint32_t>(in[1]) << 16) |
           (static_cast<std::uint32_t>(in[2]) << 8) |
            static_cast<std::uint32_t>(in[3]);
}

template <class T>
class Channel {
public:
    void send(T value) {
        {
            std::lock_guard<std::mutex> lk(mu_);
            q_.push(std::move(value));
        }
        cv_.notify_one();
    }
    void close() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            closed_ = true;
        }
        cv_.notify_all();
    }
    std::optional<T> receive() {
        std::unique_lock<std::mutex> lk(mu_);
        cv_.wait(lk, [&] { return !q_.empty() || closed_; });
        if (q_.empty()) return std::nullopt;   // closed and drained
        T v = std::move(q_.front());
        q_.pop();
        return v;
    }
private:
    std::mutex mu_;
    std::condition_variable cv_;
    std::queue<T> q_;
    bool closed_ = false;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    unsigned char buf[4];
    encode_u32(0x01020304u, buf);
    assert(buf[0] == 0x01 && buf[1] == 0x02 && buf[2] == 0x03 && buf[3] == 0x04);
    assert(decode_u32(buf) == 0x01020304u);
    encode_u32(0u, buf);
    assert(decode_u32(buf) == 0u);
    encode_u32(0xFFFFFFFFu, buf);
    assert(decode_u32(buf) == 0xFFFFFFFFu);

    Channel<int> ch;
    std::thread producer([&ch] {
        for (int i = 1; i <= 100; ++i) ch.send(i);
        ch.close();
    });
    long long sum = 0;
    int count = 0;
    while (auto v = ch.receive()) { sum += *v; ++count; }
    producer.join();
    assert(count == 100);
    assert(sum == 5050);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

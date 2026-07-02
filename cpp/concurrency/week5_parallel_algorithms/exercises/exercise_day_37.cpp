#include <cassert>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <optional>
#include <queue>
#include <thread>

/*
Exercise - Day 37: Inter-Process Communication (IPC)
====================================================

Problem: implement the two building blocks a real IPC layer needs.

    1. A stable big-endian wire format for a 32-bit value:
         void  encode_u32(std::uint32_t v, unsigned char out[4])
         std::uint32_t decode_u32(const unsigned char in[4])
       Encode MSB-first (network order) so the bytes are identical on any CPU,
       and decode must invert encode exactly (round-trip).

    2. A thread-safe channel Channel<T> (mutex + condition_variable + queue):
         send(T)      push a value, wake a waiter
         close()      mark no-more-values, wake all waiters
         receive()    block until a value is available OR closed+drained;
                      return std::nullopt only when closed and empty
       This models the producer/consumer shape of a pipe using shared memory.
       (It is thread-to-thread, NOT real cross-process IPC -- see the lesson.)

Fill in every TODO(you). tests() fails (assert) until correct.

Quiz:
Q1: You write a C++ struct straight onto a pipe and read it as the same struct
    on the other end. Name three things that can make the two sides disagree.
A1: Struct padding (compiler-inserted gaps), field ordering / ABI differences,
    integer width, and endianness (byte order of multi-byte integers).

Q2: Rank pipe, Unix domain socket, and shared memory by latency and say why.
A2: Shared memory is lowest latency (no syscall per message -- both processes
    read/write the same mapped pages); a pipe is a simple kernel byte stream; a
    Unix domain socket is bidirectional and flexible but a touch more overhead.

Q3: Forked workers write results into a shared-memory segment that the parent
    reads. What synchronization can you NOT use, and what can you?
A3: You cannot use an ordinary std::mutex (it is not shared across processes).
    You can use a process-shared mutex (PTHREAD_PROCESS_SHARED) placed inside the
    segment, or lock-free atomics / a ring buffer laid out in the shared region.

Q4: Why encode big-endian specifically, rather than just memcpy the int?
A4: Big-endian (network order) is a fixed, agreed byte order independent of the
    host CPU, so a little-endian and a big-endian machine decode the same bytes
    to the same value. A raw memcpy depends on the sender's endianness.
*/

namespace curriculum {

// ---- 1. Wire format ----------------------------------------------------------
// TODO(you): write v MSB-first into out[0..3].
void encode_u32(std::uint32_t v, unsigned char out[4]) {
    (void)v; (void)out;   // TODO(you): implement big-endian encode
}

// TODO(you): reconstruct the value from big-endian bytes in[0..3].
std::uint32_t decode_u32(const unsigned char in[4]) {
    (void)in;
    return 0;             // TODO(you): implement big-endian decode
}

// ---- 2. Thread-safe channel --------------------------------------------------
template <class T>
class Channel {
public:
    void send(T value) {
        // TODO(you): lock, push value, unlock, notify one waiter.
        (void)value;
    }
    void close() {
        // TODO(you): lock, set closed_ = true, unlock, notify all waiters.
    }
    std::optional<T> receive() {
        // TODO(you): wait until the queue is non-empty OR closed_; if the queue
        // is empty (closed + drained) return nullopt, else pop and return front.
        return std::nullopt;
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

    // 1. Wire format round-trips, and the byte order is big-endian.
    unsigned char buf[4];
    encode_u32(0x01020304u, buf);
    assert(buf[0] == 0x01 && buf[1] == 0x02 && buf[2] == 0x03 && buf[3] == 0x04);
    assert(decode_u32(buf) == 0x01020304u);
    encode_u32(0u, buf);
    assert(decode_u32(buf) == 0u);
    encode_u32(0xFFFFFFFFu, buf);
    assert(decode_u32(buf) == 0xFFFFFFFFu);

    // 2. Channel delivers every message in order, then reports closed+drained.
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
    assert(sum == 5050);            // 1 + 2 + ... + 100
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

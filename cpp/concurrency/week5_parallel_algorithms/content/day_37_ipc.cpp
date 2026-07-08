#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <mutex>
#include <optional>
#include <queue>
#include <string>
#include <thread>

#if defined(__unix__) || defined(__APPLE__)
#  include <sys/wait.h>   // waitpid
#  include <unistd.h>     // pipe, fork, read, write, close
#  define HAVE_POSIX_IPC 1
#else
#  define HAVE_POSIX_IPC 0
#endif

/*
Day 37: Inter-Process Communication (IPC)
=========================================

Day 36 established the wall between processes: separate memory, no shared
variables. So how do two processes cooperate -- say a market-data receiver that
feeds a strategy process? They need an explicit *channel* the OS provides. The
common ones, fastest-last:

  - Pipe: a kernel byte-stream with a read end and a write end. `pipe()` hands
    you two file descriptors; bytes written to one come out the other, in order.
    Unidirectional and simple. A shell's `a | b` is exactly this.
  - Unix domain socket: like a network socket but same-machine; bidirectional,
    supports datagrams and passing file descriptors. Slightly more overhead than
    a pipe, far more flexible.
  - Shared memory (`shm_open` + `mmap`): the OS maps the SAME physical pages into
    both processes' address spaces, so after setup they read/write plain memory
    with NO syscall per message -- the lowest latency option, which is why HFT
    feed handlers use it. The catch: the kernel gives you the shared bytes but
    NOT synchronization. You must place your own coordination (a lock or atomics
    in a process-shared mode, or a lock-free ring buffer) *inside* the region;
    an ordinary std::mutex won't work across processes.

A subtlety that bites people: a pipe/socket/shm segment carries *bytes*, not C++
objects. If you `write()` a struct and `read()` it on the other side, you are
depending on both sides agreeing on the exact byte layout -- struct padding,
field order, integer size, and endianness (byte order of multi-byte integers).
Two builds with different compilers or CPUs can disagree. A *stable wire format*
fixes this: fixed-width types (`std::uint32_t`), a defined byte order (network
order via a manual big-endian encode), and no reliance on struct padding. We
demonstrate an explicit big-endian encode/decode below.

Everything above is a real OS facility guarded for POSIX. For portability and to
isolate the *concept* of a channel, we also build an in-process channel: a
thread-safe queue shared by a producer thread and a consumer thread. Be honest
about what it is -- this is NOT inter-process; both threads share one address
space (Day 36). It models the producer/consumer shape of a real pipe using
memory we already know how to share, so the pattern is clear even where fork()
is unavailable.

What you will be able to do after this lesson:
    - Send bytes between a parent and child via a POSIX pipe.
    - Explain why raw struct writes are unsafe across an ABI/endianness boundary
      and encode a stable big-endian wire format instead.
    - Build a thread-safe in-process channel (mutex + condvar + queue).
    - Say what shared memory gives you (bytes) and what it does NOT (sync).

Interview checkpoints:
    - "Compare pipes, Unix domain sockets, and shared memory for IPC. Latency?"
    - "You serialize a struct across a pipe. What breaks with padding/endianness?"
    - "Forked workers write into a shared-memory segment -- what synchronization
      can you NOT use across the process boundary, and what can you?"
*/

namespace curriculum {

// --- A stable wire format: 8-byte big-endian message --------------------------
// Two uint32 fields encoded MSB-first, independent of the host's endianness and
// of struct padding. Both sides agree on these exact 8 bytes.
struct Tick { std::uint32_t symbol_id; std::uint32_t price_cents; };

void encode_tick(const Tick& t, unsigned char out[8]) {
    // Big-endian (network order): most significant byte first.
    out[0] = static_cast<unsigned char>(t.symbol_id >> 24);
    out[1] = static_cast<unsigned char>(t.symbol_id >> 16);
    out[2] = static_cast<unsigned char>(t.symbol_id >> 8);
    out[3] = static_cast<unsigned char>(t.symbol_id);
    out[4] = static_cast<unsigned char>(t.price_cents >> 24);
    out[5] = static_cast<unsigned char>(t.price_cents >> 16);
    out[6] = static_cast<unsigned char>(t.price_cents >> 8);
    out[7] = static_cast<unsigned char>(t.price_cents);
}

Tick decode_tick(const unsigned char in[8]) {
    Tick t;
    t.symbol_id = (static_cast<std::uint32_t>(in[0]) << 24) |
                  (static_cast<std::uint32_t>(in[1]) << 16) |
                  (static_cast<std::uint32_t>(in[2]) << 8) |
                   static_cast<std::uint32_t>(in[3]);
    t.price_cents = (static_cast<std::uint32_t>(in[4]) << 24) |
                    (static_cast<std::uint32_t>(in[5]) << 16) |
                    (static_cast<std::uint32_t>(in[6]) << 8) |
                     static_cast<std::uint32_t>(in[7]);
    return t;
}

// --- A portable in-process channel: mutex + condvar + queue -------------------
// Invariant: the queue holds messages in FIFO order; `closed_` becomes true only
// after the last push. The mutex protects both fields; the condvar wakes the
// consumer when data arrives or the channel closes. This is thread-to-thread
// (shared memory), NOT process-to-process -- stated plainly.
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
    // Blocks until a value is available or the channel is closed and drained.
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

void demo_inprocess_channel() {
    std::cout << "Demo 1: in-process channel (thread + queue) -- NOT real IPC\n";
    Channel<int> ch;
    std::thread producer([&ch] {
        for (int i = 1; i <= 5; ++i) ch.send(i * 10);
        ch.close();
    });
    long long sum = 0;
    int count = 0;
    while (auto v = ch.receive()) { sum += *v; ++count; }
    producer.join();
    std::cout << "  consumer received " << count << " messages, sum=" << sum
              << " (expected 5 msgs, sum 150)\n"
              << "  Both threads share one address space -- this models the\n"
              << "  producer/consumer SHAPE of a pipe, it is not cross-process.\n";
}

void demo_wire_format() {
    std::cout << "Demo 2: stable big-endian wire format (padding/endianness-safe)\n";
    Tick sent{7, 12345};
    unsigned char bytes[8];
    encode_tick(sent, bytes);
    std::cout << "  encoded Tick{symbol=7, price=12345} as 8 bytes:";
    for (unsigned char b : bytes) std::printf(" %02X", b);
    std::cout << '\n';
    Tick got = decode_tick(bytes);
    std::cout << "  decoded -> symbol=" << got.symbol_id
              << " price=" << got.price_cents
              << (got.symbol_id == sent.symbol_id && got.price_cents == sent.price_cents
                      ? "  OK (round-trips on any CPU)\n" : "  MISMATCH\n");
}

#if HAVE_POSIX_IPC
// --- A REAL pipe between a parent and a forked child --------------------------
// The child encodes ticks and writes the 8-byte frames into the pipe; the parent
// reads and decodes them. This is genuine inter-process communication: the two
// share NO memory, only the kernel pipe.
void demo_pipe_ipc() {
    std::cout << "Demo 3: REAL POSIX pipe between parent and child process\n";
    int fds[2];                     // fds[0] = read end, fds[1] = write end
    if (::pipe(fds) != 0) { std::cout << "  pipe() failed; skipping.\n"; return; }
    std::cout.flush();              // flush before fork (Day 36 buffering lesson)

    pid_t pid = ::fork();
    if (pid < 0) { std::cout << "  fork() failed; skipping.\n"; return; }

    if (pid == 0) {
        // ---- Child: writer. Close the read end, send 3 ticks, close write. ----
        ::close(fds[0]);
        Tick ticks[3] = {{1, 100}, {2, 250}, {3, 999}};
        for (const Tick& t : ticks) {
            unsigned char buf[8];
            encode_tick(t, buf);
            ssize_t w = ::write(fds[1], buf, sizeof buf);
            (void)w;
        }
        ::close(fds[1]);            // EOF for the reader
        ::_exit(0);
    }

    // ---- Parent: reader. Close the write end, read frames until EOF. ----
    ::close(fds[1]);
    unsigned char buf[8];
    ssize_t n;
    int received = 0;
    std::uint32_t price_sum = 0;
    // read() returns the count; a full 8-byte frame arrives at once for pipes
    // this small. (A robust reader would loop to reassemble partial frames.)
    while ((n = ::read(fds[0], buf, sizeof buf)) == 8) {
        Tick t = decode_tick(buf);
        std::cout << "  parent read Tick{symbol=" << t.symbol_id
                  << ", price=" << t.price_cents << "}\n";
        price_sum += t.price_cents;
        ++received;
    }
    ::close(fds[0]);
    ::waitpid(pid, nullptr, 0);     // reap the child
    std::cout << "  received " << received << " ticks over the pipe, price sum="
              << price_sum << " (expected 3 ticks, sum 1349)\n";
}
#else
void demo_pipe_ipc() {
    std::cout << "Demo 3: REAL POSIX pipe between parent and child process\n";
    std::cout << "  [skipped] pipe()/fork() are POSIX facilities; not on this OS.\n"
              << "  Demo 1's in-process channel illustrates the same shape.\n";
}
#endif

}  // namespace curriculum

int main() {
    std::cout << "Day 37: Inter-Process Communication (IPC)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_inprocess_channel();
    std::cout << '\n';
    curriculum::demo_wire_format();
    std::cout << '\n';
    curriculum::demo_pipe_ipc();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Processes don't share memory, so they need an explicit OS channel:\n"
        "     pipe (simple byte stream) < Unix socket (bidirectional, flexible)\n"
        "     < shared memory (lowest latency, no per-message syscall).\n"
        "  2. Shared memory gives you shared BYTES but NOT synchronization. A\n"
        "     normal std::mutex won't work across processes; put a process-shared\n"
        "     lock or a lock-free ring buffer INSIDE the segment.\n"
        "  3. Channels carry bytes, not C++ objects. Raw struct writes break on\n"
        "     padding, field order, integer width, and endianness differences.\n"
        "  4. Define a stable wire format: fixed-width types, explicit byte order\n"
        "     (big-endian encode/decode), no reliance on padding.\n"
        "  5. A thread+queue is a same-process channel -- great for the pattern,\n"
        "     but honestly NOT IPC. A real pipe crosses the process boundary.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - man7 pipe(2) — the kernel byte-stream channel with a read end and a
//   write end; blocking and buffering behavior —
//   https://man7.org/linux/man-pages/man2/pipe.2.html
// - man7 shm_overview(7) — POSIX shared memory: the fastest IPC, mapping the
//   same physical pages into two address spaces —
//   https://man7.org/linux/man-pages/man7/shm_overview.7.html
// - Beej's Guide to Unix IPC — friendly worked examples of pipes, FIFOs,
//   message queues, and shared memory —
//   https://beej.us/guide/bgipc/html/#pipes
// =============================================================================

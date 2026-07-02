#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <optional>
#include <queue>
#include <string>
#include <thread>
#include <vector>

// Optional REAL-IPC eyeball demo (POSIX only). The graded exercise is the
// portable channel below; this just lets you see a real fork/pipe if you run it.
#if defined(__unix__) || defined(__APPLE__)
  #include <sys/wait.h>
  #include <unistd.h>
  #define EX_HAVE_POSIX 1
#else
  #define EX_HAVE_POSIX 0
#endif

/*
Exercise - Day 23: Processes and IPC
====================================

fork() is awkward to unit-test, so the GRADED task is a portable, in-process
message-passing channel -- the same "send a copy, receive a copy" shape that
real IPC gives you across a process boundary, but implemented with threads so it
is deterministic and testable.

Your task: implement BlockingChannel<T>, a bounded FIFO channel that hands
messages from producer threads to consumer threads.

    - send(v): block while the channel is full, then append v. If the channel
      is closed, do nothing (drop) -- a real closed pipe would error; dropping
      keeps the test simple.
    - recv():  block while the channel is empty AND not closed. Return the next
      value in FIFO order, or std::nullopt once the channel is empty and closed
      (the "end of stream" signal, like read() returning 0 on a closed pipe).
    - close(): mark closed and wake every blocked thread so no one waits forever.

Invariant: the queue holds at most `capacity_` items; every sent message is
received exactly once, in the order it was sent. The mutex protects queue_ and
closed_; the condition variables signal "space freed" and "item available".

Fill in the four TODO blocks. Do not look at solutions/solution_day_23.cpp until
tests() passes.

Quiz:
Q1: A thread and a process both run code. What is the ONE structural difference
    that gives a process its isolation?
A1: A process has its own private address space; a thread shares its process's
    address space. The OS (via the MMU) enforces that one process cannot read or
    write another's memory, so a memory bug in one process cannot corrupt another.

Q2: After fork(), the child sets a variable it inherited from the parent. Does
    the parent see the change? What mechanism decides this?
A2: No. fork() gives the child a copy-on-write copy of the parent's memory. The
    child's write triggers the kernel to duplicate just that page, so the change
    is private to the child; the parent keeps its own value.

Q3: A multithreaded program calls fork() while another thread holds a mutex.
    Why can the child deadlock, and what is the rule that avoids it?
A3: fork() copies only the calling thread, but copies the mutex in its LOCKED
    state -- and the thread that would unlock it does not exist in the child. Any
    child code that tries to take that lock (including locks inside malloc/stdio)
    deadlocks. Rule: between fork() and exec(), call only async-signal-safe
    functions (no allocation, no locking) -- the "fork-then-exec only" discipline.

Q4: Rank pipe, shared memory, and message passing on copy cost and on how much
    synchronization YOU must write.
A4: Shared memory: zero copies but you must supply all synchronization (easiest
    to get wrong). Pipe: kernel copies bytes each way, kernel handles buffering
    (little sync from you). Message passing: pays a copy but has no shared
    mutable state, so there are no shared-state races to synchronize at all.
*/

namespace curriculum {

template <class T>
class BlockingChannel {
public:
    explicit BlockingChannel(std::size_t capacity) : capacity_(capacity) {}

    BlockingChannel(const BlockingChannel&) = delete;
    BlockingChannel& operator=(const BlockingChannel&) = delete;

    // Block while full; then append `v`. If closed, drop silently.
    void send(T v) {
        // TODO(you): lock; wait on not_full_ until (queue_.size() < capacity_
        // || closed_); if closed_ return; push v; notify one waiter on
        // not_empty_.
        (void)v;  // remove once implemented
    }

    // Block while empty and open. Return next value FIFO, or nullopt when the
    // channel is empty and closed.
    std::optional<T> recv() {
        // TODO(you): lock; wait on not_empty_ until (!queue_.empty() ||
        // closed_); if queue_.empty() (so it must be closed) return nullopt;
        // pop the front value; notify one waiter on not_full_; return the value.
        return std::nullopt;  // wrong sentinel; replace with your implementation
    }

    // Mark closed and wake everyone so no thread waits forever.
    void close() {
        // TODO(you): lock; set closed_ = true; notify_all on BOTH condition
        // variables (blocked senders and receivers must all wake).
    }

private:
    std::mutex mu_;
    std::condition_variable not_full_;   // signaled when an item is removed
    std::condition_variable not_empty_;  // signaled when an item is added
    std::queue<T> queue_;
    std::size_t capacity_;
    bool closed_ = false;
};

}  // namespace curriculum

// --- Test harness: send K messages, receive exactly K in order -----------------
static void tests() {
    constexpr int kMessages = 1000;
    curriculum::BlockingChannel<int> channel(/*capacity=*/4);  // small -> exercises blocking

    std::thread producer([&] {
        for (int i = 0; i < kMessages; ++i) channel.send(i);
        channel.close();
    });

    std::vector<int> received;
    received.reserve(kMessages);
    while (auto v = channel.recv()) received.push_back(*v);

    producer.join();

    // Exactly K messages, in the exact order they were sent (FIFO).
    assert(received.size() == static_cast<std::size_t>(kMessages));
    for (int i = 0; i < kMessages; ++i) assert(received[static_cast<std::size_t>(i)] == i);
}

// --- Optional: eyeball a REAL fork/pipe round trip (not graded) ----------------
#if EX_HAVE_POSIX
static void eyeball_real_ipc() {
    int fds[2];
    if (::pipe(fds) == -1) return;
    std::fflush(stdout);
    const pid_t pid = ::fork();
    if (pid == -1) { ::close(fds[0]); ::close(fds[1]); return; }
    if (pid == 0) {
        ::close(fds[0]);
        const char msg[] = "real message from child process";
        ssize_t off = 0;
        const ssize_t len = static_cast<ssize_t>(sizeof(msg) - 1);
        while (off < len) {
            const ssize_t w = ::write(fds[1], msg + off, static_cast<size_t>(len - off));
            if (w <= 0) break;
            off += w;
        }
        ::close(fds[1]);
        ::_exit(0);
    }
    ::close(fds[1]);
    char buf[128];
    const ssize_t n = ::read(fds[0], buf, sizeof(buf) - 1);
    ::close(fds[0]);
    ::waitpid(pid, nullptr, 0);
    if (n > 0) {
        buf[n] = '\0';
        std::printf("Eyeball (real IPC): parent received \"%s\"\n", buf);
    }
}
#else
static void eyeball_real_ipc() {
    std::puts("Eyeball: fork/pipe are POSIX-only; skipped on this platform.");
}
#endif

int main() {
    tests();
    std::puts("All tests passed.");
    eyeball_real_ipc();
    return 0;
}

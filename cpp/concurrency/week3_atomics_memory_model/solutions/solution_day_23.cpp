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

// Optional REAL-IPC eyeball demo (POSIX only). The graded core is the portable
// channel below; this just shows a real fork/pipe round trip when you run it.
#if defined(__unix__) || defined(__APPLE__)
  #include <sys/wait.h>
  #include <unistd.h>
  #define EX_HAVE_POSIX 1
#else
  #define EX_HAVE_POSIX 0
#endif

/*
Solution - Day 23: Processes and IPC
====================================

Reference implementation of BlockingChannel<T>: a bounded FIFO channel that
passes messages between producer and consumer threads -- the portable, testable
analogue of a pipe crossing a process boundary.

Design notes:
    - mu_ protects queue_ and closed_ (the only shared mutable state).
    - not_full_ is signaled whenever an item is removed; a blocked sender wakes
      and rechecks its predicate (queue has room, or the channel closed).
    - not_empty_ is signaled whenever an item is added, or when the channel is
      closed; a blocked receiver wakes and rechecks (item available, or closed).
    - Every wait uses the predicate overload, which loops internally and so is
      immune to spurious wakeups and lost/duplicate notifications.
    - recv() returns nullopt only when the queue is drained AND closed -- the
      end-of-stream signal, exactly like read() returning 0 on a closed pipe.
*/

namespace curriculum {

template <class T>
class BlockingChannel {
public:
    explicit BlockingChannel(std::size_t capacity) : capacity_(capacity) {}

    BlockingChannel(const BlockingChannel&) = delete;
    BlockingChannel& operator=(const BlockingChannel&) = delete;

    void send(T v) {
        std::unique_lock<std::mutex> lock(mu_);
        not_full_.wait(lock, [&] { return queue_.size() < capacity_ || closed_; });
        if (closed_) return;                 // channel closed: drop silently.
        queue_.push(std::move(v));
        not_empty_.notify_one();             // wake one waiting receiver.
    }

    std::optional<T> recv() {
        std::unique_lock<std::mutex> lock(mu_);
        not_empty_.wait(lock, [&] { return !queue_.empty() || closed_; });
        if (queue_.empty()) return std::nullopt;  // empty && closed -> end of stream.
        T v = std::move(queue_.front());
        queue_.pop();
        not_full_.notify_one();              // wake one waiting sender (space freed).
        return v;
    }

    void close() {
        {
            std::lock_guard<std::mutex> lock(mu_);
            closed_ = true;
        }
        not_empty_.notify_all();             // wake every blocked receiver...
        not_full_.notify_all();              // ...and every blocked sender.
    }

private:
    std::mutex mu_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
    std::queue<T> queue_;
    std::size_t capacity_;
    bool closed_ = false;
};

}  // namespace curriculum

static void tests() {
    constexpr int kMessages = 1000;
    curriculum::BlockingChannel<int> channel(/*capacity=*/4);

    std::thread producer([&] {
        for (int i = 0; i < kMessages; ++i) channel.send(i);
        channel.close();
    });

    std::vector<int> received;
    received.reserve(kMessages);
    while (auto v = channel.recv()) received.push_back(*v);

    producer.join();

    assert(received.size() == static_cast<std::size_t>(kMessages));
    for (int i = 0; i < kMessages; ++i) assert(received[static_cast<std::size_t>(i)] == i);
}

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

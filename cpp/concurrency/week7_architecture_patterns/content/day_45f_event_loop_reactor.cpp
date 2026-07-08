#include <cassert>
#include <cerrno>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <iostream>
#include <string>
#include <thread>
#include <map>
#include <vector>

#include <fcntl.h>
#include <poll.h>
#include <unistd.h>

/*
Day 45f: The Event Loop / Reactor Pattern
=========================================

A trading gateway holds hundreds of connections but at any instant only a few
have data. Thread-per-connection wastes memory (a stack each) and drowns you in
context switches; the classic answer is the REACTOR: ONE thread, ONE loop, and
an OS readiness demultiplexer. You register every file descriptor plus a
handler; the loop blocks in poll()/epoll_wait()/kevent() until the kernel says
"these fds are readable"; it then DISPATCHES each ready fd's handler, which
runs to completion, and loops. All handlers share the thread, so none of them
may ever block -- every fd is non-blocking (O_NONBLOCK) and a handler that
can't finish (short write, partial message) saves its state and yields back to
the loop. Concurrency without threads: you get I/O overlap because the KERNEL
watches all fds at once, while your logic stays single-threaded -- no locks, no
races, deterministic per-connection state.

The vocabulary an interviewer probes: poll/epoll/kqueue implement READINESS
notification ("fd 7 is now readable -- you go read it"); this is the reactor.
io_uring and Windows IOCP implement COMPLETION notification ("that read you
submitted has finished; the data is already in your buffer") -- the PROACTOR,
where the kernel does the I/O and hands you results (day 07 of the
lowlatency_systems track builds both). Within reactors: poll() is portable but
O(n) per call -- the kernel rescans your whole fd array every time; epoll
(Linux) and kqueue (BSD/macOS) keep the interest set IN the kernel so each wait
returns only ready fds, O(ready). And LEVEL-triggered ("fires while readable")
vs EDGE-triggered ("fires once, on the transition to readable"): edge saves
wakeups but obligates you to drain the fd until EAGAIN, because you will not be
told again -- forget the drain loop and a connection silently starves.

This file builds a real single-threaded reactor over poll() (portable: runs
identically on this Mac and on Linux) with non-blocking pipes standing in for
sockets. Demo 1 drives two "connections" and asserts every framed message
arrives, in per-connection order, on one thread, including the
drain-until-EAGAIN discipline. Demo 2 shows the pattern's Achilles heel: one
handler that burns 2ms holds up every other connection's messages -- measured
head-of-line blocking, which is exactly why gateways scale to a
reactor-per-core (day 45d) rather than threads-per-connection.

What you will be able to do after this lesson:
    - Build a poll()-based reactor: fd registry, wait, dispatch,
      run-to-completion handlers.
    - Write the drain-until-EAGAIN loop and explain why edge-triggered mode
      makes it mandatory.
    - Place reactor vs proactor, poll vs epoll/kqueue, level vs edge.
    - Explain head-of-line blocking in an event loop and how reactor-per-core
      fixes it.

Interview checkpoints:
    - "Design an event loop for a market-data gateway." (register fds ->
      poll/epoll wait -> dispatch non-blocking run-to-completion handlers)
    - "Reactor vs proactor?" (readiness vs completion; epoll/kqueue vs
      io_uring/IOCP; who owns the buffer during the I/O)
    - "Why must every handler be non-blocking, and what happens if one
      isn't?" (one thread: a blocked handler stalls ALL connections --
      demonstrated below)
    - "Edge-triggered epoll: what bug do you write if you don't drain?"
      (unread bytes never re-notify; that connection starves)
*/


namespace curriculum {

// ---------------------------------------------------------------------------
// The reactor. One thread. A registry of fd -> handler. Each iteration:
// rebuild the pollfd array (the O(n) cost epoll/kqueue eliminate), block in
// poll(), then dispatch every ready fd's handler run-to-completion.
// ---------------------------------------------------------------------------
class Reactor {
public:
    using Handler = std::function<void(int fd)>;

    void add(int fd, Handler h) { handlers_[fd] = std::move(h); }
    void remove(int fd) { handlers_.erase(fd); }
    void stop() { running_ = false; }
    bool has_fds() const { return !handlers_.empty(); }

    void run() {
        running_ = true;
        while (running_ && !handlers_.empty()) {
            // Rebuild interest list each pass. poll() makes the kernel scan
            // this whole array on every call -- fine for 2 fds, ruinous for
            // 100k. epoll/kqueue register interest once, in the kernel.
            std::vector<pollfd> pfds;
            pfds.reserve(handlers_.size());
            for (const auto& [fd, h] : handlers_)
                pfds.push_back(pollfd{fd, POLLIN, 0});

            const int n = ::poll(pfds.data(), pfds.size(), /*timeout_ms=*/100);
            if (n <= 0) continue;              // timeout or EINTR: just re-loop

            for (const auto& p : pfds) {
                if ((p.revents & (POLLIN | POLLHUP)) == 0) continue;
                auto it = handlers_.find(p.fd);
                if (it == handlers_.end()) continue;   // removed by a peer
                it->second(p.fd);              // run-to-completion dispatch
            }
        }
    }

private:
    std::map<int, Handler> handlers_;  // ordered: dispatch scans in fd order
    bool running_ = false;                     // loop-thread private
};

void make_nonblocking(int fd) {
    const int flags = fcntl(fd, F_GETFL, 0);
    assert(flags != -1);
    const int rc = fcntl(fd, F_SETFL, flags | O_NONBLOCK);
    assert(rc != -1);
}

// A "connection": the read end of a non-blocking pipe carrying fixed-size
// frames { conn_id, seq }. Fixed frames keep the parsing story out of the way;
// a real gateway layers a length-prefixed framer here.
struct Frame {
    std::uint32_t conn;
    std::uint32_t seq;
};

// ---------------------------------------------------------------------------
// Demo 1: two producers, one reactor thread, everything delivered in order.
// The handler drains until EAGAIN -- the loop you MUST write under
// edge-triggered epoll, and good hygiene even level-triggered (fewer wakeups).
// ---------------------------------------------------------------------------
void demo_reactor_dispatch() {
    std::cout << "Demo 1: one reactor thread demultiplexing 2 connections\n";
    constexpr std::uint32_t kFramesPerConn = 20'000;

    int pipe_a[2], pipe_b[2];
    assert(::pipe(pipe_a) == 0 && ::pipe(pipe_b) == 0);
    make_nonblocking(pipe_a[0]);
    make_nonblocking(pipe_b[0]);

    Reactor reactor;
    std::uint32_t received[2] = {0, 0};        // next expected seq per conn
    std::uint32_t drains = 0, frames_seen = 0;
    const auto loop_thread_id = std::this_thread::get_id();  // we run the loop
    std::thread::id handler_thread{};

    auto handler = [&](int fd) {
        ++drains;
        // Drain until the kernel says EAGAIN: under edge-triggered epoll this
        // is the difference between working code and a starved connection.
        for (;;) {
            Frame f;
            const ssize_t r = ::read(fd, &f, sizeof f);
            if (r == static_cast<ssize_t>(sizeof f)) {
                handler_thread = std::this_thread::get_id();
                assert(f.conn < 2);
                assert(f.seq == received[f.conn]);   // per-conn FIFO order
                received[f.conn] = f.seq + 1;
                ++frames_seen;
                if (received[0] == kFramesPerConn &&
                    received[1] == kFramesPerConn)
                    reactor.stop();
            } else if (r == -1 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
                break;                          // drained: yield to the loop
            } else if (r == 0) {
                reactor.remove(fd);             // writer closed
                break;
            } else {
                assert(false && "pipe delivered a partial frame");
            }
        }
    };
    reactor.add(pipe_a[0], handler);
    reactor.add(pipe_b[0], handler);

    auto producer = [](int wfd, std::uint32_t conn, std::uint32_t count) {
        for (std::uint32_t i = 0; i < count; ++i) {
            Frame f{conn, i};
            // Blocking write end: the pipe's 64KB buffer is our backpressure.
            const ssize_t w = ::write(wfd, &f, sizeof f);
            assert(w == static_cast<ssize_t>(sizeof f));
        }
    };
    std::thread pa(producer, pipe_a[1], 0u, kFramesPerConn);
    std::thread pb(producer, pipe_b[1], 1u, kFramesPerConn);

    reactor.run();                             // single-threaded event loop
    pa.join();
    pb.join();
    for (int fd : {pipe_a[0], pipe_a[1], pipe_b[0], pipe_b[1]}) ::close(fd);

    assert(frames_seen == 2 * kFramesPerConn);            // nothing lost
    assert(received[0] == kFramesPerConn && received[1] == kFramesPerConn);
    assert(handler_thread == loop_thread_id);  // ALL handlers ran on this thread

    std::cout << "  " << frames_seen << " frames from 2 connections, "
              << "in per-connection order, on ONE thread\n"
              << "  poll() wakeups (each followed by drain-to-EAGAIN): "
              << drains << " -- batching under load is automatic\n";
}

// ---------------------------------------------------------------------------
// Demo 2: head-of-line blocking. Connection A's handler is "slow" (2ms of
// work). Connection B's lone frame is already sitting in its pipe -- but the
// loop can't get to it until A's handler returns. We measure B's delivery
// delay with and without the slow peer. Correctness is asserted; the latency
// numbers are printed (never asserted -- they're machine-dependent).
// ---------------------------------------------------------------------------
void demo_head_of_line_blocking() {
    std::cout << "Demo 2: one slow handler stalls every other connection\n";
    using clock = std::chrono::steady_clock;

    auto run_case = [&](bool slow_peer) -> long long {
        int slow_pipe[2], fast_pipe[2];
        assert(::pipe(slow_pipe) == 0 && ::pipe(fast_pipe) == 0);
        make_nonblocking(slow_pipe[0]);
        make_nonblocking(fast_pipe[0]);

        Reactor reactor;
        long long fast_delay_us = -1;
        clock::time_point sent_at{};
        bool fast_done = false, slow_done = false;

        reactor.add(slow_pipe[0], [&](int fd) {
            Frame f;
            while (::read(fd, &f, sizeof f) == static_cast<ssize_t>(sizeof f)) {
                if (slow_peer) {
                    // A handler doing real work (or worse, blocking I/O).
                    // NOTHING else in this reactor runs until it returns.
                    const auto until = clock::now() + std::chrono::milliseconds(2);
                    while (clock::now() < until) { /* burn: simulated work */ }
                }
                slow_done = true;
                if (fast_done) reactor.stop();
            }
        });
        reactor.add(fast_pipe[0], [&](int fd) {
            Frame f;
            while (::read(fd, &f, sizeof f) == static_cast<ssize_t>(sizeof f)) {
                fast_delay_us = std::chrono::duration_cast<
                                    std::chrono::microseconds>(clock::now() -
                                                               sent_at)
                                    .count();
                fast_done = true;
                if (slow_done) reactor.stop();
            }
        });

        // Enqueue both frames before starting the loop: poll() reports both
        // fds ready in ONE wait, and our dispatch scans in fd order, so the
        // slow pipe (created first -> lower fd) is handled first.
        Frame f0{0, 0}, f1{1, 0};
        assert(::write(slow_pipe[1], &f0, sizeof f0) == sizeof f0);
        sent_at = clock::now();
        assert(::write(fast_pipe[1], &f1, sizeof f1) == sizeof f1);

        reactor.run();
        for (int fd : {slow_pipe[0], slow_pipe[1], fast_pipe[0], fast_pipe[1]})
            ::close(fd);
        assert(fast_done && slow_done);        // both delivered eventually
        assert(fast_delay_us >= 0);
        return fast_delay_us;
    };

    const long long baseline_us = run_case(false);
    const long long stalled_us = run_case(true);
    std::cout << "  fast connection's frame delay, quiet peer:   "
              << baseline_us << " us\n"
              << "  fast connection's frame delay, 2ms peer:     "
              << stalled_us << " us  <- head-of-line blocking\n"
              << "  fix: never block in a handler; shard connections across\n"
              << "  reactor-per-core loops (day 45d) so one loop's stall\n"
              << "  can't touch another core's connections\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45f: The Event Loop / Reactor Pattern\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_reactor_dispatch();
    std::cout << '\n';
    curriculum::demo_head_of_line_blocking();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Reactor = one thread + readiness demultiplexer (poll/epoll/\n"
        "     kqueue) + non-blocking run-to-completion handlers. I/O overlaps\n"
        "     because the kernel watches every fd at once; your logic stays\n"
        "     single-threaded and lock-free.\n"
        "  2. Readiness ('fd is readable, you read it') = reactor; completion\n"
        "     ('your read finished, data's in the buffer') = proactor\n"
        "     (io_uring/IOCP). Buffer ownership during I/O is the key contrast.\n"
        "  3. poll() rescans all fds per call (O(n)); epoll/kqueue keep the\n"
        "     interest set in-kernel and return only ready fds (O(ready)).\n"
        "  4. Edge-triggered notifications fire once per transition: you MUST\n"
        "     drain until EAGAIN or the leftover bytes never re-notify and the\n"
        "     connection starves. Demo 1's handler is that loop.\n"
        "  5. Handlers share one thread: a 2ms handler delayed an unrelated\n"
        "     connection by ~2ms (measured). Never block in a handler; scale\n"
        "     with reactor-per-core, not threads-per-connection.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Douglas Schmidt — "Reactor" pattern (PDF) — the original write-up of the
//   single-thread readiness-dispatch design —
//   https://www.dre.vanderbilt.edu/~schmidt/PDF/reactor-siemens.pdf
// - Wikipedia: Reactor pattern — the demultiplexer/handler structure in one
//   page —
//   https://en.wikipedia.org/wiki/Reactor_pattern
// - man7 epoll(7) — the Linux readiness interface a real reactor is built on;
//   level- vs edge-triggered modes —
//   https://man7.org/linux/man-pages/man7/epoll.7.html
// =============================================================================

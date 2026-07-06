#include <cassert>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <map>
#include <thread>
#include <vector>

#include <fcntl.h>
#include <poll.h>
#include <unistd.h>

/*
Exercise -- Day 45f: a poll()-based reactor with drain-to-EAGAIN handlers
=========================================================================

Fill in drain_frames() and Reactor::run() so the asserts pass. Study
content/day_45f_event_loop_reactor.cpp first.

drain_frames(fd, on_frame):
  Loop reading sizeof(Frame) bytes from the NON-BLOCKING fd:
    - full frame read      -> call on_frame(frame), keep looping (drain!)
    - read == -1 && errno is EAGAIN/EWOULDBLOCK -> return true  (drained)
    - read == 0 (EOF)      -> return false (peer closed; caller deregisters)
  Under edge-triggered epoll this drain loop is MANDATORY; write it that way.

Reactor::run():
  While running_ and handlers remain:
    1. Build a std::vector<pollfd> from handlers_ (events = POLLIN).
    2. ::poll(data, size, 100) -- the 100 is a ms timeout; on <= 0, continue.
    3. For each entry with (revents & (POLLIN | POLLHUP)): look the fd up in
       handlers_ (it may have been removed by an earlier handler this pass --
       skip if gone) and invoke the handler with the fd.

Quiz:
Q1: Why must the fd be non-blocking if poll() said it was readable?
A1: readiness is a hint, not a contract; another consumer (or a short payload)
    can leave less data than you ask for, and a blocking read would then stall
    the whole loop.
Q2: What breaks if a handler reads exactly ONE frame per wakeup under
    edge-triggered epoll?
A2: remaining buffered frames never re-trigger an event; that connection
    starves until new data happens to arrive.
Q3: Why does the reactor re-check handlers_ before dispatching each ready fd?
A3: an earlier handler in the same pass may have removed it (e.g. on EOF);
    dispatching to a dead entry would call a stale callback.
*/

namespace curriculum {

struct Frame {
    std::uint32_t conn;
    std::uint32_t seq;
};

void make_nonblocking(int fd) {
    const int flags = fcntl(fd, F_GETFL, 0);
    assert(flags != -1);
    const int rc = fcntl(fd, F_SETFL, flags | O_NONBLOCK);
    assert(rc != -1);
}

// Returns true if the fd was drained (EAGAIN), false on EOF.
bool drain_frames(int fd, const std::function<void(const Frame&)>& on_frame) {
    // TODO(you): implement the drain-until-EAGAIN loop per the recipe.
    (void)fd;
    (void)on_frame;
    return false;
}

class Reactor {
public:
    using Handler = std::function<void(int fd)>;

    void add(int fd, Handler h) { handlers_[fd] = std::move(h); }
    void remove(int fd) { handlers_.erase(fd); }
    void stop() { running_ = false; }

    void run() {
        running_ = true;
        while (running_ && !handlers_.empty()) {
            // TODO(you): build pollfds, ::poll, dispatch ready handlers.
            break;  // remove this once implemented
        }
    }

private:
    std::map<int, Handler> handlers_;   // ordered: dispatch in fd order
    bool running_ = false;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) drain_frames alone: everything buffered comes out in one call.
    {
        int p[2];
        assert(::pipe(p) == 0);
        make_nonblocking(p[0]);
        for (std::uint32_t i = 0; i < 5; ++i) {
            Frame f{1, i};
            assert(::write(p[1], &f, sizeof f) == sizeof f);
        }
        std::vector<std::uint32_t> seqs;
        assert(drain_frames(p[0], [&](const Frame& f) {
            seqs.push_back(f.seq);
        }) == true);                                     // drained, not EOF
        assert(seqs.size() == 5);
        for (std::uint32_t i = 0; i < 5; ++i) assert(seqs[i] == i);
        ::close(p[1]);
        assert(drain_frames(p[0], [](const Frame&) {}) == false);   // EOF now
        ::close(p[0]);
    }

    // 2) the full reactor: two connections, one loop thread, exact delivery.
    {
        constexpr std::uint32_t kPer = 5'000;
        int a[2], b[2];
        assert(::pipe(a) == 0 && ::pipe(b) == 0);
        make_nonblocking(a[0]);
        make_nonblocking(b[0]);

        Reactor r;
        std::uint32_t next[2] = {0, 0};
        std::uint32_t total = 0;
        auto handler = [&](int fd) {
            drain_frames(fd, [&](const Frame& f) {
                assert(f.seq == next[f.conn]);           // per-conn FIFO
                next[f.conn] = f.seq + 1;
                if (++total == 2 * kPer) r.stop();
            });
        };
        r.add(a[0], handler);
        r.add(b[0], handler);

        auto produce = [](int wfd, std::uint32_t conn, std::uint32_t n) {
            for (std::uint32_t i = 0; i < n; ++i) {
                Frame f{conn, i};
                assert(::write(wfd, &f, sizeof f) == sizeof f);
            }
        };
        std::thread ta(produce, a[1], 0u, kPer);
        std::thread tb(produce, b[1], 1u, kPer);
        r.run();
        ta.join();
        tb.join();
        for (int fd : {a[0], a[1], b[0], b[1]}) ::close(fd);

        assert(total == 2 * kPer);
        assert(next[0] == kPer && next[1] == kPer);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

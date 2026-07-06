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
Reference solution -- Day 45f: poll()-based reactor.
drain_frames loops until EAGAIN (mandatory under edge-triggered notification);
the reactor rebuilds its pollfd array each pass, blocks in poll(), and
dispatches ready fds run-to-completion on the single loop thread.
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

bool drain_frames(int fd, const std::function<void(const Frame&)>& on_frame) {
    for (;;) {
        Frame f;
        const ssize_t r = ::read(fd, &f, sizeof f);
        if (r == static_cast<ssize_t>(sizeof f)) {
            on_frame(f);                       // full frame: deliver, keep going
        } else if (r == -1 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
            return true;                       // drained -- yield to the loop
        } else if (r == 0) {
            return false;                      // EOF: writer closed
        } else {
            assert(false && "partial frame from pipe");
        }
    }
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
            std::vector<pollfd> pfds;
            pfds.reserve(handlers_.size());
            for (const auto& [fd, h] : handlers_)
                pfds.push_back(pollfd{fd, POLLIN, 0});

            const int n = ::poll(pfds.data(), pfds.size(), 100);
            if (n <= 0) continue;              // timeout / EINTR

            for (const auto& p : pfds) {
                if ((p.revents & (POLLIN | POLLHUP)) == 0) continue;
                auto it = handlers_.find(p.fd);
                if (it == handlers_.end()) continue;   // removed this pass
                it->second(p.fd);
            }
        }
    }

private:
    std::map<int, Handler> handlers_;   // ordered: dispatch in fd order
    bool running_ = false;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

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
        }) == true);
        assert(seqs.size() == 5);
        for (std::uint32_t i = 0; i < 5; ++i) assert(seqs[i] == i);
        ::close(p[1]);
        assert(drain_frames(p[0], [](const Frame&) {}) == false);
        ::close(p[0]);
    }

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
                assert(f.seq == next[f.conn]);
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

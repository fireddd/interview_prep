#include <cassert>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <thread>

#include <sys/socket.h>
#include <unistd.h>

#if defined(__APPLE__)
#include <sys/event.h>
#endif

/*
Reference solution -- Day 07: kqueue echo loop. Registration is a kevent
call with only a changelist; the serve loop harvests one event per kevent
and drains the socket to EAGAIN, echoing byte-exact.
*/

namespace curriculum {

#if defined(__APPLE__)
bool kqueue_register_read(int kq, int fd) {
    struct kevent change;
    EV_SET(&change, static_cast<uintptr_t>(fd), EVFILT_READ, EV_ADD, 0, 0,
           nullptr);
    return ::kevent(kq, &change, 1, nullptr, 0, nullptr) == 0;
}

int kqueue_echo_server(int fd, int n_messages, std::size_t msg_size) {
    const int kq = ::kqueue();
    assert(kq >= 0);
    assert(kqueue_register_read(kq, fd));

    std::uint8_t buf[4096];
    assert(msg_size <= sizeof(buf));
    int echoed = 0;
    while (echoed < n_messages) {
        struct kevent ev;
        const int n = ::kevent(kq, nullptr, 0, &ev, 1, nullptr);  // harvest
        assert(n == 1);
        assert(static_cast<int>(ev.ident) == fd);
        assert(ev.filter == EVFILT_READ);
        for (;;) {                                   // drain until EAGAIN
            const ssize_t r = ::recv(fd, buf, msg_size, MSG_DONTWAIT);
            if (r == -1 && (errno == EAGAIN || errno == EWOULDBLOCK)) break;
            assert(r == static_cast<ssize_t>(msg_size));
            assert(::send(fd, buf, msg_size, 0) ==
                   static_cast<ssize_t>(msg_size));
            if (++echoed == n_messages) break;
        }
    }
    ::close(kq);
    return echoed;
}
#endif

}  // namespace curriculum

static void tests() {
#if defined(__APPLE__)
    using namespace curriculum;
    constexpr int kMsgs = 2'000;
    constexpr std::size_t kSize = 32;

    int sp[2];
    assert(::socketpair(AF_UNIX, SOCK_STREAM, 0, sp) == 0);

    std::thread server([&] {
        const int echoed = kqueue_echo_server(sp[0], kMsgs, kSize);
        assert(echoed == kMsgs);
    });

    std::uint8_t out[kSize], in[kSize];
    for (int i = 0; i < kMsgs; ++i) {
        for (std::size_t b = 0; b < kSize; ++b)
            out[b] = static_cast<std::uint8_t>((i + 3 * static_cast<int>(b)) &
                                               0xFF);
        assert(::send(sp[1], out, kSize, 0) == static_cast<ssize_t>(kSize));
        std::size_t got = 0;
        while (got < kSize) {
            const ssize_t r = ::recv(sp[1], in + got, kSize - got, 0);
            assert(r > 0);
            got += static_cast<std::size_t>(r);
        }
        assert(std::memcmp(in, out, kSize) == 0);
    }
    server.join();
    ::close(sp[0]);
    ::close(sp[1]);
#else
    std::puts("(kqueue tests skipped on this platform -- see the content "
              "file's io_uring block for the Linux rep)");
#endif
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

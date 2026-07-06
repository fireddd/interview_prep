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
Exercise -- Day 07: a kqueue echo loop (the runnable half of io_uring day)
==========================================================================

Fill in kqueue_register_read() and kqueue_echo_server() so the asserts pass
on macOS. Study content/day_07_io_uring_and_kqueue.cpp first. (On Linux this
exercise's kqueue tests are skipped -- your rep there is the content file's
io_uring block; port this echo server to epoll or io_uring as a stretch.)

kqueue_register_read(kq, fd):
  EV_SET(&change, fd, EVFILT_READ, EV_ADD, 0, 0, nullptr);
  return kevent(kq, &change, 1, nullptr, 0, nullptr) == 0;
  (kevent with ONLY a changelist = pure registration, like epoll_ctl.)

kqueue_echo_server(fd, n_messages, msg_size):
  kq = kqueue(); register fd for read.
  Loop until n_messages echoed:
    - kevent(kq, nullptr, 0, &ev, 1, nullptr): harvest ONE ready event
      (like epoll_wait with maxevents=1).
    - assert it is our fd with EVFILT_READ.
    - drain: recv(fd, buf, msg_size, MSG_DONTWAIT) until EAGAIN, echoing
      each full message back with send() (assert full sizes; a socketpair
      with these tiny counts never short-reads full frames in practice --
      assert r == msg_size to catch surprises rather than paper over them).
  Close kq. Return the number of messages echoed.

Quiz:
Q1: kevent() plays both epoll_ctl and epoll_wait. How?
A1: it takes a changelist (registrations to apply) AND an eventlist (ready
    events to return) in one call -- either side may be empty.
Q2: Where does the buffer live during a kqueue read vs an io_uring read?
A2: kqueue: your buffer is untouched until YOU call recv after readiness --
    you own it throughout. io_uring: the kernel writes into your buffer
    between submit and CQE -- the kernel owns it until completion.
Q3: Why does an SQPOLL io_uring submit cost ~0 syscalls, and what is the
    catch?
A3: a kernel thread busy-polls the SQ tail, so submission is a shared-memory
    store; the catch is a permanently busy kernel thread (a burned core) and
    it naps after sq_thread_idle ms, after which one io_uring_enter re-arms.
*/

namespace curriculum {

#if defined(__APPLE__)
bool kqueue_register_read(int kq, int fd) {
    // TODO(you): register interest per the recipe.
    (void)kq;
    (void)fd;
    return false;
}

int kqueue_echo_server(int fd, int n_messages, std::size_t msg_size) {
    // TODO(you): the harvest + drain-and-echo loop per the recipe.
    (void)fd;
    (void)n_messages;
    (void)msg_size;
    return -1;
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
        assert(std::memcmp(in, out, kSize) == 0);   // byte-exact echo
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

#include <cassert>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#include <sys/socket.h>
#include <unistd.h>

#if defined(__APPLE__)
#include <sys/event.h>     // kqueue/kevent
#include <sys/time.h>
#endif

#if defined(__linux__) && __has_include(<liburing.h>)
#include <liburing.h>      // compile with -luring (liburing-dev)
#define HAVE_LIBURING 1
#else
#define HAVE_LIBURING 0
#endif

/*
Day 07: io_uring -- Rings Against the Syscall Tax (with kqueue to Run Here)
===========================================================================

Day 06 priced the syscall at ~100-500ns. epoll/kqueue reactors (day 45f)
still pay it CONSTANTLY: one epoll_wait per batch, then one read/write PER
OPERATION. io_uring is Linux's structural fix, and its design will look
familiar -- it is a pair of lock-free SINGLE-PRODUCER/SINGLE-CONSUMER RINGS
(day 44's data structure!) in memory SHARED between your process and the
kernel:

  SQ (submission queue): you are the producer. You fill a Submission Queue
      Entry -- SQE{opcode=IORING_OP_READ, fd, buffer, len, user_data} -- and
      advance the ring tail with a release-store. user_data is your
      correlation cookie; it comes back untouched.
  CQ (completion queue): the kernel is the producer. When the operation
      FINISHES it posts a CQE{user_data, res} (res = byte count or -errno).
      You consume with an acquire-load of the head. No readiness dance: the
      data is already in your buffer -- io_uring is a PROACTOR (day 45f
      vocabulary), where epoll/kqueue are reactors.

The syscall economics: io_uring_enter(ring, to_submit, min_complete, flags)
submits AND reaps a whole BATCH in one syscall -- N operations amortize one
tax. Then each knob deletes another kernel touch:
  - SQPOLL: a kernel thread busy-polls your SQ tail; submission becomes a
    plain memory write -- ZERO syscalls on the submit path while the poller
    is awake (idle_timeout re-arms it via one enter()). This is the kernel
    meeting HFT halfway: busy-polling, inside the kernel, on your behalf.
  - Registered buffers (io_uring_register_buffers): pre-pin your I/O buffers
    once; per-op the kernel skips get_user_pages/address validation --
    the same "pin once, reuse forever" idea as DPDK hugepage pools (day 08).
  - Registered files: skip per-op fd-table lookup + refcount.
  - IORING_SETUP_IOPOLL: for storage, poll the device instead of IRQs.

macOS has no io_uring, so this file's RUNNABLE demo is the strongest local
analog plus the full contrast: a kqueue-driven echo server (kqueue = BSD's
in-kernel interest list -- register once with EV_ADD like epoll_ctl, harvest
many events per kevent() call; still READINESS + one syscall per I/O op). The
complete io_uring implementation of the same echo workload -- setup, SQE
prep, batched submit_and_wait, CQE reap, plus the SQPOLL/registered-buffer
setup calls -- is in this file under #if HAVE_LIBURING, compiles on any Linux
box with liburing (add -luring), and asserts the same invariants. Same
workload, same asserts, two I/O models: run one here, read both, explain
either at the whiteboard.

What you will be able to do after this lesson:
    - Draw io_uring's SQ/CQ rings, place the acquire/release pairs, and
      explain user_data correlation.
    - Say precisely which syscalls SQPOLL, registered buffers, and
      registered files delete, and why that matters at 1M ops/s.
    - Write a kqueue event loop (kevent registration + harvest) and map each
      piece onto epoll and onto io_uring.
    - Classify epoll/kqueue vs io_uring/IOCP as reactor vs proactor and
      state who owns the buffer during the operation.

Interview checkpoints:
    - "epoll says readable, io_uring says done. Unpack that." (readiness ->
      you still do the I/O syscall + copy; completion -> kernel did it into
      your buffer while you did something else)
    - "How does io_uring submit work without a syscall?" (shared-memory SQ
      ring + SQPOLL kernel poller; tail store with release semantics -- it
      is a Vyukov-style ring you happen to share with the kernel)
    - "Who owns the buffer between submit and completion, and what's the
      classic bug?" (the KERNEL does; freeing/reusing it before the CQE is a
      use-after-free you hand to an async writer -- pin it, pool it, or
      use registered buffers)
    - "Why is io_uring still not what HFT runs on the market-data path?"
      (still kernel code, still the kernel network stack underneath for
      sockets, still jitter; it fixes syscall COUNT, not the stack -- day 08
      removes the stack itself)
*/


namespace curriculum {

constexpr int kMessages = 5'000;
constexpr std::size_t kMsgSize = 64;

// Deterministic payload for message i; both implementations must echo these
// bytes exactly.
void fill_payload(std::uint8_t* buf, int i) {
    for (std::size_t b = 0; b < kMsgSize; ++b)
        buf[b] = static_cast<std::uint8_t>((i * 31 + static_cast<int>(b)) & 0xFF);
}

bool check_payload(const std::uint8_t* buf, int i) {
    for (std::size_t b = 0; b < kMsgSize; ++b)
        if (buf[b] !=
            static_cast<std::uint8_t>((i * 31 + static_cast<int>(b)) & 0xFF))
            return false;
    return true;
}

#if defined(__APPLE__)
// ===========================================================================
// The RUNNABLE demo on this machine: kqueue echo server.
// kqueue anatomy: kqueue() makes an in-kernel interest list; kevent() both
// REGISTERS changes (EV_ADD/EV_DELETE, like epoll_ctl) and HARVESTS ready
// events (like epoll_wait) -- one syscall can do both. Filters are richer
// than epoll: EVFILT_READ/WRITE but also timers, signals, file changes.
// Still a REACTOR: it tells us the fd is ready; we still pay read()/write()
// (syscall + copy) per operation -- exactly the tax io_uring deletes.
// ===========================================================================
void run_echo_kqueue() {
    std::cout << "Demo (macOS, runnable): kqueue echo server, " << kMessages
              << " x " << kMsgSize << "B round trips\n";

    int sp[2];   // sp[0]: server side (event-driven), sp[1]: client side
    assert(::socketpair(AF_UNIX, SOCK_STREAM, 0, sp) == 0);

    std::thread server([&] {
        const int kq = ::kqueue();
        assert(kq >= 0);

        // Register interest: "tell me when sp[0] is readable".
        struct kevent change;
        EV_SET(&change, static_cast<uintptr_t>(sp[0]), EVFILT_READ,
               EV_ADD, 0, 0, nullptr);
        assert(::kevent(kq, &change, 1, nullptr, 0, nullptr) == 0);

        std::uint8_t buf[kMsgSize];
        long served = 0;
        while (served < kMessages) {
            struct kevent ev;                      // harvest one ready event
            const int n = ::kevent(kq, nullptr, 0, &ev, 1, nullptr);
            assert(n == 1);
            assert(static_cast<int>(ev.ident) == sp[0]);
            assert(ev.filter == EVFILT_READ);
            // ev.data hints how many bytes are buffered -- drain full frames.
            while (served < kMessages) {
                const ssize_t r = ::recv(sp[0], buf, kMsgSize, MSG_DONTWAIT);
                if (r == -1 && (errno == EAGAIN || errno == EWOULDBLOCK))
                    break;                          // drained (day 45f loop)
                assert(r == static_cast<ssize_t>(kMsgSize));
                assert(::send(sp[0], buf, kMsgSize, 0) ==
                       static_cast<ssize_t>(kMsgSize));   // echo back
                ++served;
            }
        }
        ::close(kq);
    });

    // Client: synchronous round trips; verify every echoed byte.
    std::uint8_t out[kMsgSize], in[kMsgSize];
    for (int i = 0; i < kMessages; ++i) {
        fill_payload(out, i);
        assert(::send(sp[1], out, kMsgSize, 0) ==
               static_cast<ssize_t>(kMsgSize));
        std::size_t got = 0;                       // stream socket: re-read
        while (got < kMsgSize) {
            const ssize_t r = ::recv(sp[1], in + got, kMsgSize - got, 0);
            assert(r > 0);
            got += static_cast<std::size_t>(r);
        }
        assert(check_payload(in, i));              // byte-exact echo
    }
    server.join();
    ::close(sp[0]);
    ::close(sp[1]);
    std::cout << "  " << kMessages << " messages echoed byte-exact "
                 "(asserted). Costs per op: 1 kevent + 1 recv + 1 send --\n"
              << "  three syscalls the io_uring version below amortizes or "
                 "deletes\n";
}
#endif  // __APPLE__

#if HAVE_LIBURING
// ===========================================================================
// The COMPLETE io_uring implementation of the same workload (Linux; compile
// with -luring). Echo server over a socketpair driven entirely by CQEs.
// Demonstrates: queue init, fixed (registered) buffers, SQE prep for
// read/write, batched submit-and-wait, CQE reap with user_data correlation,
// and (commented at the setup site) the SQPOLL variant.
// ===========================================================================
void run_echo_io_uring() {
    std::cout << "Demo (Linux, runnable there): io_uring echo, " << kMessages
              << " x " << kMsgSize << "B round trips\n";

    int sp[2];
    assert(::socketpair(AF_UNIX, SOCK_STREAM, 0, sp) == 0);

    struct io_uring ring;
    // Plain setup. The zero-syscall-submit variant is:
    //   struct io_uring_params p{};
    //   p.flags = IORING_SETUP_SQPOLL;      // kernel thread polls our SQ
    //   p.sq_thread_idle = 2000;            // ms before the poller naps
    //   io_uring_queue_init_params(256, &ring, &p);
    // after which io_uring_submit() is usually just a release-store of the
    // SQ tail -- no io_uring_enter() while the poller is awake. (SQPOLL may
    // require CAP_SYS_NICE / recent kernels for unprivileged use, so the
    // teaching default stays portable.)
    assert(io_uring_queue_init(256, &ring, 0) == 0);

    // Registered (fixed) buffers: pin once, kernel skips per-op page walks.
    // Use read_fixed/write_fixed with the buffer INDEX afterwards.
    static std::uint8_t rxbuf[kMsgSize], txbuf[kMsgSize];
    struct iovec iov[2] = {{rxbuf, kMsgSize}, {txbuf, kMsgSize}};
    assert(io_uring_register_buffers(&ring, iov, 2) == 0);
    // (Registered files would be: io_uring_register_files(&ring, sp, 2);)

    std::thread client([&] {
        // Client stays plain-socket so the uring side is the whole lesson.
        std::uint8_t out[kMsgSize], in[kMsgSize];
        for (int i = 0; i < kMessages; ++i) {
            fill_payload(out, i);
            assert(::send(sp[1], out, kMsgSize, 0) ==
                   static_cast<ssize_t>(kMsgSize));
            std::size_t got = 0;
            while (got < kMsgSize) {
                const ssize_t r = ::recv(sp[1], in + got, kMsgSize - got, 0);
                assert(r > 0);
                got += static_cast<std::size_t>(r);
            }
            assert(check_payload(in, i));
        }
    });

    enum : std::uint64_t { kTagRead = 1, kTagWrite = 2 };  // user_data cookies

    // Prime the pump: one fixed-buffer read in flight.
    struct io_uring_sqe* sqe = io_uring_get_sqe(&ring);
    assert(sqe != nullptr);
    io_uring_prep_read_fixed(sqe, sp[0], rxbuf, kMsgSize, 0, /*buf_index=*/0);
    io_uring_sqe_set_data64(sqe, kTagRead);
    assert(io_uring_submit(&ring) == 1);           // 1 syscall, 1 op (here)

    int echoed = 0;
    std::size_t pending_rx = 0;                    // bytes gathered so far
    while (echoed < kMessages) {
        struct io_uring_cqe* cqe = nullptr;
        assert(io_uring_wait_cqe(&ring, &cqe) == 0);   // reap a completion
        const std::uint64_t tag = io_uring_cqe_get_data64(cqe);
        const int res = cqe->res;                  // bytes or -errno
        assert(res > 0);
        io_uring_cqe_seen(&ring, cqe);             // advance CQ head

        if (tag == kTagRead) {
            pending_rx += static_cast<std::size_t>(res);
            if (pending_rx < kMsgSize) {           // stream short read: more
                sqe = io_uring_get_sqe(&ring);
                io_uring_prep_read_fixed(sqe, sp[0], rxbuf + pending_rx,
                                         kMsgSize - pending_rx, 0, 0);
                io_uring_sqe_set_data64(sqe, kTagRead);
                assert(io_uring_submit(&ring) == 1);
                continue;
            }
            pending_rx = 0;
            std::memcpy(txbuf, rxbuf, kMsgSize);   // stage the echo
            // Batch BOTH next ops -- the write and the next read -- into ONE
            // submit: this is the io_uring_enter amortization in miniature.
            sqe = io_uring_get_sqe(&ring);
            io_uring_prep_write_fixed(sqe, sp[0], txbuf, kMsgSize, 0, 1);
            io_uring_sqe_set_data64(sqe, kTagWrite);
            sqe = io_uring_get_sqe(&ring);
            io_uring_prep_read_fixed(sqe, sp[0], rxbuf, kMsgSize, 0, 0);
            io_uring_sqe_set_data64(sqe, kTagRead);
            assert(io_uring_submit(&ring) == 2);   // 1 syscall, 2 ops
        } else {
            assert(tag == kTagWrite);
            assert(res == static_cast<int>(kMsgSize));
            ++echoed;
        }
    }
    client.join();
    io_uring_unregister_buffers(&ring);
    io_uring_queue_exit(&ring);
    ::close(sp[0]);
    ::close(sp[1]);
    std::cout << "  " << kMessages << " messages echoed byte-exact via "
                 "SQE/CQE (asserted)\n";
}
#endif  // HAVE_LIBURING

void explain_contrast() {
    std::cout <<
        "\nReadiness vs completion, side by side:\n"
        "  epoll/kqueue (REACTOR): kernel says 'fd ready' -> you syscall the\n"
        "    I/O -> data copies while YOU wait. Buffer is yours throughout.\n"
        "  io_uring/IOCP (PROACTOR): you post the op; kernel does the I/O and\n"
        "    completes into YOUR buffer. Buffer belongs to the KERNEL between\n"
        "    submit and CQE -- reuse before completion = async use-after-free.\n"
        "  Syscalls/op: kqueue path ~3 here; io_uring ~0.5-1 (batching), ~0\n"
        "    submit-side with SQPOLL.\n"
        "  Both SQ and CQ are the same SPSC ring you built on day 44 -- the\n"
        "    kernel is just the thread on the other end.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 07: io_uring vs kqueue -- Rings Against the Syscall Tax\n";
    std::cout << std::string(72, '=') << "\n";
#if defined(__APPLE__)
    curriculum::run_echo_kqueue();
#endif
#if HAVE_LIBURING
    curriculum::run_echo_io_uring();
#elif defined(__linux__)
    std::cout << "  (liburing headers not found -- install liburing-dev and\n"
                 "   add -luring to run the io_uring demo on this box)\n";
#endif
    curriculum::explain_contrast();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. io_uring = two shared-memory SPSC rings: you produce SQEs, the\n"
        "     kernel produces CQEs; user_data correlates them. One\n"
        "     io_uring_enter moves a whole batch -- the day-06 syscall tax,\n"
        "     amortized to ~zero.\n"
        "  2. SQPOLL deletes submit syscalls (kernel busy-polls your tail);\n"
        "     registered buffers/files delete per-op pinning and fd lookups.\n"
        "     Completion model means the kernel owns your buffer until the\n"
        "     CQE -- the lifetime bug interviewers fish for.\n"
        "  3. kqueue (here) and epoll (Linux) are readiness engines: superb\n"
        "     fan-in, but still a syscall + copy per operation. Reactor vs\n"
        "     proactor is the one-line answer; buffer ownership is the probe.\n"
        "  4. io_uring fixes syscall COUNT, not the network stack: packets\n"
        "     still traverse kernel TCP/UDP. That's why HFT market data goes\n"
        "     further -- day 08 removes the stack entirely.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Jens Axboe, "Efficient IO with io_uring" — the SQ/CQ ring model, SQPOLL,
//   and registered buffers/files, straight from the author —
//   https://kernel.dk/io_uring.pdf
// - io_uring_setup(2) — the ring-setup syscall, flags (IORING_SETUP_SQPOLL),
//   and the mmap'd SQ/CQ layout —
//   https://man7.org/linux/man-pages/man2/io_uring_setup.2.html
// - kqueue(2) (FreeBSD/macOS) — the readiness engine used in this file:
//   EV_SET, changelist vs eventlist, edge/oneshot flags —
//   https://man.freebsd.org/cgi/man.cgi?query=kqueue&sektion=2
// =============================================================================

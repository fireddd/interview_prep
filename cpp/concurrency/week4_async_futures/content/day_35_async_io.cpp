#include <functional>
#include <iostream>
#include <queue>
#include <string>
#include <unordered_map>
#include <vector>

/*
Day 35: The Reactor Pattern -- an Event Loop over Simulated Readiness
====================================================================

Almost every network server you have used -- Nginx, Redis, Node.js, a game
server -- is built on one idea: instead of dedicating a thread to each
connection and letting it block on a slow read, a single thread watches *many*
connections at once and only touches one when the operating system says "this
one has data ready now." That single-thread-many-connections design is the
REACTOR pattern, and the loop at its heart is an EVENT LOOP.

The vocabulary, defined once:
  - "file descriptor" (fd): an integer the OS hands you to name an open thing --
    a socket, a pipe, a file. Here we do not open real sockets (this lesson is
    fully portable, no networking); an fd is just an int id we assign to a
    logical connection.
  - "handler" / "callback": the function you registered to run when a given fd
    becomes ready. The reactor stores a table fd -> callback.
  - "readiness": the signal "fd X can be read *right now* without blocking." In
    a real server this comes from epoll (Linux) / kqueue (macOS/BSD). We SIMULATE
    it with an injected queue of events, each saying "fd X is ready" plus a small
    payload (the bytes that would have arrived).
  - "demultiplexer": the part that, given many fds, tells you *which* are ready.
    Real code calls epoll_wait/kevent; our poll() just drains the injected queue.
  - "dispatcher": the part that takes each ready fd and calls its handler. That
    is the reactor's run() loop.

So the flow is: register_handler(fd, cb) fills the table; poll() returns the set
of ready events from the readiness source; run() dispatches each event to its
handler until there is no more work. The handler does the actual read/parse/
reply. One thread, one loop, many connections.

REACTOR vs PROACTOR -- the interview's favorite contrast. A reactor signals
READINESS: "you can read now; YOU do the read." The application still performs
the I/O inside the callback, owning the buffer it reads into. This maps to
epoll and kqueue. A PROACTOR signals COMPLETION: "the read you asked for is
already DONE; here is the filled buffer." The kernel (or a library) performed
the I/O; the callback just consumes the result. This maps to Windows IOCP and
Linux io_uring. The practical difference is buffer ownership and timing: with a
reactor you supply the buffer at read time and read synchronously in the
callback; with a proactor you supply the buffer up front, the system fills it
asynchronously, and your callback runs only once bytes are already in memory.

The event loop's cardinal rule: NEVER BLOCK INSIDE A CALLBACK. The loop is
single-threaded, so a handler that sleeps, does a synchronous database call, or
runs a slow CPU loop freezes EVERY other connection until it returns -- the
whole server goes unresponsive. Real reactors keep callbacks tiny and push slow
work to a thread pool or break it into more non-blocking steps. We demonstrate
the effect below with a comment-annotated "bad" handler versus fast ones.

What you will be able to do after this lesson:
    - Explain what a reactor, event loop, demultiplexer, and dispatcher are.
    - Implement register_handler / poll / run for a single-threaded reactor.
    - Route a script of readiness events to the right callbacks and aggregate
      their effects (an echo transcript, a running sum).
    - Articulate reactor vs proactor and who owns the buffer in each.

Interview checkpoints:
    - "Design an event loop. What does poll() return and what does run() do?"
    - "Reactor vs proactor -- what does each signal, and who does the I/O?"
    - "What happens if a callback blocks in a single-threaded reactor?"
    - "Which real APIs are reactors (epoll/kqueue) vs proactors (IOCP/io_uring)?"
*/


namespace curriculum {

// One readiness event from the simulated source: "fd is ready to read, and here
// is the payload that arrived." In a real reactor the payload is bytes you would
// read from the socket; here we hand it to you directly to keep it portable.
struct Event {
    int fd;
    std::string payload;
};

// The reactor: an fd -> handler table plus an event loop. Single-threaded, so
// there is no shared state across threads and no locking needed. The handler
// signature is void(int fd, const std::string& payload).
class Reactor {
public:
    using Handler = std::function<void(int fd, const std::string& payload)>;

    // Register (or replace) the callback for an fd. Invariant: after this call,
    // handlers_[fd] is the function run when fd becomes ready.
    void register_handler(int fd, Handler cb) {
        handlers_[fd] = std::move(cb);
    }

    // Feed the simulated readiness source. In production these events would be
    // produced by the kernel as data arrives; here a test/script injects them.
    void post_event(int fd, std::string payload) {
        ready_.push(Event{fd, std::move(payload)});
    }

    // The demultiplexer: return the next ready event, or nullopt if none. Real
    // code blocks in epoll_wait/kevent here; we just pop the injected queue.
    // (We expose it so the shape "poll then dispatch" is visible in run().)
    bool poll(Event& out) {
        if (ready_.empty()) return false;
        out = std::move(ready_.front());
        ready_.pop();
        return true;
    }

    // The dispatcher / event loop: pull ready events and call each fd's handler
    // until the readiness source is drained. An unknown fd (no handler) is
    // dropped -- a real server would log it. Returns how many events it handled.
    int run() {
        int dispatched = 0;
        Event ev;
        while (poll(ev)) {
            auto it = handlers_.find(ev.fd);
            if (it != handlers_.end()) {
                it->second(ev.fd, ev.payload);  // run the callback synchronously
                ++dispatched;
            }
        }
        return dispatched;
    }

private:
    std::unordered_map<int, Handler> handlers_;
    std::queue<Event> ready_;
};

// Small mutex-free print helper: this whole lesson is single-threaded, so plain
// cout is fine. We keep it as a named helper only for consistent formatting.
template <class... Args>
void say(Args&&... args) {
    (std::cout << ... << args) << '\n';
}

// Demo 1: register handlers, inject a script of events, run the loop, verify.
void demo_reactor_dispatch() {
    say("Demo 1: a reactor routing readiness events to per-fd handlers");
    Reactor reactor;

    // fd 1 is an "echo" connection: every payload is appended to a transcript.
    std::string transcript;
    reactor.register_handler(1, [&transcript](int, const std::string& p) {
        if (!transcript.empty()) transcript += "|";
        transcript += p;
    });

    // fd 2 is an "accumulator" connection: payloads are integers we sum.
    long long sum = 0;
    reactor.register_handler(2, [&sum](int, const std::string& p) {
        sum += std::stoll(p);
    });

    // Inject a script of readiness events, interleaved across the two fds. This
    // stands in for the kernel telling us "fd is ready" as bytes arrive.
    reactor.post_event(1, "hello");
    reactor.post_event(2, "10");
    reactor.post_event(1, "world");
    reactor.post_event(2, "32");
    reactor.post_event(1, "!");
    reactor.post_event(9, "ignored");  // fd 9 has no handler -> dropped

    int handled = reactor.run();

    say("  events dispatched = ", handled, " (expected 5; fd 9 had no handler)");
    say("  echo transcript   = \"", transcript, "\" (expected \"hello|world|!\")");
    say("  accumulator sum   = ", sum, " (expected 42)");
    bool ok = handled == 5 && transcript == "hello|world|!" && sum == 42;
    say("  -> ", (ok ? "OK, callbacks fired in order with correct results"
                     : "WRONG"));
}

// Demo 2: reactor vs proactor, and why a blocking callback is fatal.
void demo_reactor_vs_proactor() {
    say("Demo 2: reactor vs proactor, and the no-blocking rule");
    say("  REACTOR  signals READINESS: 'fd is readable now, YOU do the read'.");
    say("           You own the read buffer and read synchronously in the");
    say("           callback. Maps to epoll (Linux) and kqueue (macOS/BSD).");
    say("  PROACTOR signals COMPLETION: 'the read is DONE, here is the buffer'.");
    say("           The system filled a buffer you supplied up front; the");
    say("           callback just consumes it. Maps to IOCP (Windows) and");
    say("           io_uring (Linux).");
    say("  Buffer ownership is the tell: reactor buffers are supplied at read");
    say("  time; proactor buffers are supplied in advance and filled for you.");
    say("");
    say("  The loop is single-threaded, so a callback that blocks (sleep, a");
    say("  synchronous DB call, a long CPU loop) freezes EVERY other connection");
    say("  until it returns. Rule: keep callbacks tiny and non-blocking; offload");
    say("  slow work to a thread pool (see Day 34) or split it into more steps.");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 35: The Reactor Pattern -- an Event Loop over Simulated Readiness\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_reactor_dispatch();
    std::cout << '\n';
    curriculum::demo_reactor_vs_proactor();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A reactor = fd->handler table + event loop. register_handler fills\n"
        "     the table; poll() (the demultiplexer) reports which fds are ready;\n"
        "     run() (the dispatcher) calls each ready fd's callback.\n"
        "  2. One thread serves many connections by only touching an fd when it\n"
        "     is ready -- no thread-per-connection, no blocking on idle sockets.\n"
        "  3. Reactor signals READINESS (you do the read; epoll/kqueue). Proactor\n"
        "     signals COMPLETION (the read is already done; IOCP/io_uring). The\n"
        "     difference shows up as who owns the buffer and when I/O happens.\n"
        "  4. NEVER block inside a callback: the loop is single-threaded, so one\n"
        "     slow handler stalls every other connection. Offload slow work.\n"
        "  5. Real readiness comes from the kernel; here we injected an event\n"
        "     queue so the same dispatch logic runs portably with no sockets.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - man7.org: epoll(7) -- the Linux readiness interface a real reactor is built
//   on: register many fds, block once, wake only for the ones that are ready
//   https://man7.org/linux/man-pages/man7/epoll.7.html
// - Beej's Guide to Network Programming -- select()/poll() and single-thread,
//   many-connection event loops with runnable socket examples
//   https://beej.us/guide/bgnet/
// - Dan Kegel, "The C10K problem" -- the classic argument for readiness-based
//   I/O over thread-per-connection, the reason the reactor pattern exists
//   http://www.kegel.com/c10k.html
// =============================================================================

#include <cassert>
#include <cstdio>
#include <functional>
#include <queue>
#include <string>
#include <unordered_map>
#include <vector>

/*
Exercise -- Day 35: The Reactor Pattern (Event Loop over Simulated Readiness)
=============================================================================

Problem: finish the Reactor. Two methods are stubbed; implement them so the
readiness events are dispatched to the right handlers, in order, and tests()
passes. Do NOT open solutions/solution_day_35.cpp until you have tried.

  1. register_handler(fd, cb): store cb as the callback for fd (replacing any
     existing one). After this, run() must call cb whenever an event for fd is
     dispatched.

  2. run(): the event loop / dispatcher. Repeatedly take the next ready event
     (use the provided poll(out)), look up its fd's handler, and call it with
     (fd, payload). Skip events whose fd has no registered handler. Return the
     number of events actually dispatched to a handler.

Quiz (answer before you code):
  Q1: In a reactor, what does poll() (the demultiplexer) return?
  A1: The set of fds that are ready now (here, the next ready Event). Real code
      gets this from epoll_wait/kevent; we drain an injected queue.

  Q2: Reactor vs proactor -- what does each signal?
  A2: Reactor signals READINESS ("you can read now; you do the read"; epoll/
      kqueue). Proactor signals COMPLETION ("the read is already done; here is
      the buffer"; IOCP/io_uring).

  Q3: What happens if a callback blocks in a single-threaded reactor?
  A3: The whole loop stalls -- every other connection is frozen until the
      callback returns. Keep callbacks non-blocking; offload slow work.

  Q4: Who owns the read buffer in a reactor vs a proactor?
  A4: Reactor: the app supplies/owns the buffer at read time and reads into it.
      Proactor: the app supplies the buffer up front and the system fills it.
*/


namespace curriculum {

struct Event {
    int fd;
    std::string payload;
};

class Reactor {
public:
    using Handler = std::function<void(int fd, const std::string& payload)>;

    // 1. Store cb as the handler for fd.
    void register_handler(int fd, Handler cb) {
        // TODO(you): record cb in handlers_ keyed by fd.
        (void)fd;
        (void)cb;
    }

    void post_event(int fd, std::string payload) {
        ready_.push(Event{fd, std::move(payload)});
    }

    // Provided demultiplexer: pop the next ready event, false if none.
    bool poll(Event& out) {
        if (ready_.empty()) return false;
        out = std::move(ready_.front());
        ready_.pop();
        return true;
    }

    // 2. Dispatch every ready event to its handler; return the count dispatched.
    int run() {
        // TODO(you): loop poll(ev); find handlers_[ev.fd]; if present call it and
        // count it; skip unknown fds. Return the number dispatched.
        return -1;  // wrong sentinel
    }

private:
    std::unordered_map<int, Handler> handlers_;
    std::queue<Event> ready_;
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    Reactor reactor;

    std::string transcript;
    reactor.register_handler(1, [&transcript](int, const std::string& p) {
        if (!transcript.empty()) transcript += "|";
        transcript += p;
    });

    long long sum = 0;
    reactor.register_handler(2, [&sum](int, const std::string& p) {
        sum += std::stoll(p);
    });

    reactor.post_event(1, "hello");
    reactor.post_event(2, "10");
    reactor.post_event(1, "world");
    reactor.post_event(2, "32");
    reactor.post_event(1, "!");
    reactor.post_event(9, "ignored");  // no handler for fd 9

    int handled = reactor.run();

    assert(handled == 5);                     // fd 9 event is skipped
    assert(transcript == "hello|world|!");     // fd 1 callbacks fired in order
    assert(sum == 42);                         // fd 2 callbacks summed 10 + 32

    // Re-registering an fd replaces its handler.
    int calls = 0;
    reactor.register_handler(1, [&calls](int, const std::string&) { ++calls; });
    reactor.post_event(1, "x");
    reactor.post_event(1, "y");
    int handled2 = reactor.run();
    assert(handled2 == 2);
    assert(calls == 2);
    assert(transcript == "hello|world|!");  // old handler no longer runs
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

#include <cassert>
#include <cstdio>
#include <functional>
#include <queue>
#include <string>
#include <unordered_map>
#include <vector>

/*
Solution -- Day 35: The Reactor Pattern (Event Loop over Simulated Readiness)
=============================================================================
Reference implementation for exercise_day_35.cpp. Same tests(), correctly
implemented. Prints "All tests passed." when the assertions hold.
*/


namespace curriculum {

struct Event {
    int fd;
    std::string payload;
};

class Reactor {
public:
    using Handler = std::function<void(int fd, const std::string& payload)>;

    // 1. Store cb as the handler for fd (operator[] replaces any existing one).
    void register_handler(int fd, Handler cb) {
        handlers_[fd] = std::move(cb);
    }

    void post_event(int fd, std::string payload) {
        ready_.push(Event{fd, std::move(payload)});
    }

    // Demultiplexer: pop the next ready event, false if none.
    bool poll(Event& out) {
        if (ready_.empty()) return false;
        out = std::move(ready_.front());
        ready_.pop();
        return true;
    }

    // 2. Dispatcher: pull ready events, call each fd's handler, count dispatches.
    int run() {
        int dispatched = 0;
        Event ev;
        while (poll(ev)) {
            auto it = handlers_.find(ev.fd);
            if (it != handlers_.end()) {
                it->second(ev.fd, ev.payload);
                ++dispatched;
            }
        }
        return dispatched;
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

#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <future>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <variant>
#include <vector>

/*
Reference solution -- Day 45e: actor = bounded mailbox + serial worker.
The mailbox's lock is the only synchronization; the actor's state needs none
because exactly one thread (the worker) touches it. Get replies ride a
promise moved through the mailbox.
*/

namespace curriculum {

template <class T>
class Mailbox {
public:
    explicit Mailbox(std::size_t cap) : cap_(cap) {}

    void push(T&& msg) {
        std::unique_lock<std::mutex> lk(m_);
        not_full_.wait(lk, [&] { return q_.size() < cap_; });
        q_.push_back(std::move(msg));
        not_empty_.notify_one();
    }

    T pop() {
        std::unique_lock<std::mutex> lk(m_);
        not_empty_.wait(lk, [&] { return !q_.empty(); });
        T msg = std::move(q_.front());
        q_.pop_front();
        not_full_.notify_one();
        return msg;
    }

private:
    std::mutex m_;                 // protects q_ (invariant: size() <= cap_)
    std::condition_variable not_empty_, not_full_;
    std::deque<T> q_;
    const std::size_t cap_;
};

struct Add  { std::uint32_t key; std::int64_t delta; };
struct Get  { std::uint32_t key; std::promise<std::int64_t> reply; };
struct Stop {};
using Msg = std::variant<Add, Get, Stop>;

class CounterActor {
public:
    CounterActor() : mailbox_(256), worker_([this] { run(); }) {}
    ~CounterActor() {
        if (worker_.joinable()) {
            send(Msg{Stop{}});
            worker_.join();
        }
    }

    void send(Msg&& m) { mailbox_.push(std::move(m)); }

    std::int64_t get(std::uint32_t key) {
        std::promise<std::int64_t> p;
        auto f = p.get_future();
        send(Msg{Get{key, std::move(p)}});
        // Timeout instead of hanging forever on an unimplemented actor: a
        // correct implementation answers in microseconds.
        const auto status = f.wait_for(std::chrono::seconds(5));
        assert(status == std::future_status::ready && "actor never replied");
        return f.get();
    }

private:
    void run() {
        for (;;) {
            Msg m = mailbox_.pop();
            if (std::holds_alternative<Stop>(m)) return;
            if (auto* add = std::get_if<Add>(&m)) {
                counts_[add->key] += add->delta;
            } else {
                auto& g = std::get<Get>(m);
                g.reply.set_value(counts_[g.key]);
            }
        }
    }

    Mailbox<Msg> mailbox_;
    std::unordered_map<std::uint32_t, std::int64_t> counts_;  // worker-only
    std::thread worker_;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    {
        Mailbox<int> mb(4);
        mb.push(10);
        mb.push(20);
        assert(mb.pop() == 10);
        assert(mb.pop() == 20);
    }

    {
        CounterActor a;
        a.send(Msg{Add{7, 5}});
        a.send(Msg{Add{7, -2}});
        assert(a.get(7) == 3);
        assert(a.get(99) == 0);
    }

    {
        CounterActor a;
        constexpr int kSenders = 4, kPer = 20'000;
        std::vector<std::thread> ts;
        for (int s = 0; s < kSenders; ++s)
            ts.emplace_back([&a, s] {
                for (int i = 0; i < kPer; ++i)
                    a.send(Msg{Add{static_cast<std::uint32_t>(s % 2),
                                   (i % 2) ? std::int64_t{1}
                                           : std::int64_t{2}}});
            });
        for (auto& t : ts) t.join();
        const std::int64_t per_key = 2 * (kPer / 2) * 3;
        assert(a.get(0) == per_key);
        assert(a.get(1) == per_key);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

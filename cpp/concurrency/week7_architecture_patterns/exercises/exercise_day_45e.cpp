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
Exercise -- Day 45e: build an actor (mailbox + serial worker)
=============================================================

Fill in Mailbox::push / Mailbox::pop and CounterActor::run so the asserts
pass. Study content/day_45e_actor_model.cpp first.

Mailbox (bounded, blocking):
  push(msg): under a unique_lock, wait on not_full_ until size < cap; move the
    message into the deque; notify not_empty_.
  pop(): under a unique_lock, wait on not_empty_ until non-empty; move the
    front message out; pop_front; notify not_full_; return it.

CounterActor::run() (the ONLY thread touching counts_):
  loop: msg = mailbox_.pop().
    - Add{key, delta}   -> counts_[key] += delta
    - Get{key, reply}   -> reply.set_value(counts_[key])
    - Stop{}            -> return
  Use std::holds_alternative / std::get (or std::visit).

Quiz:
Q1: counts_ has no mutex. Why is that not a data race?
A1: only the actor's worker thread ever touches it; the mailbox's internal
    lock provides the happens-before edge between a sender's message and the
    worker's processing of it.
Q2: Why must push() MOVE the message rather than copy it?
A2: ownership of any heap payload (here: the promise) must transfer to the
    actor; promises are move-only precisely so two threads can't both hold
    the reply channel.
Q3: Why does a Get reply also prove all earlier Adds from the same sender
    were applied?
A3: the mailbox is FIFO: the actor processed everything that sender pushed
    before the Get, before answering it.
*/

namespace curriculum {

template <class T>
class Mailbox {
public:
    explicit Mailbox(std::size_t cap) : cap_(cap) {}

    void push(T&& msg) {
        // TODO(you): blocking bounded push per the recipe above.
        (void)msg;
    }

    T pop() {
        // TODO(you): blocking pop per the recipe above.
        return T{};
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
        // TODO(you): drain the mailbox; handle Add/Get; return on Stop.
    }

    Mailbox<Msg> mailbox_;
    std::unordered_map<std::uint32_t, std::int64_t> counts_;  // worker-only
    std::thread worker_;
};

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 0) the mailbox alone: bounded blocking FIFO.
    {
        Mailbox<int> mb(4);
        mb.push(10);
        mb.push(20);
        assert(mb.pop() == 10);
        assert(mb.pop() == 20);
    }

    // 1) serial sanity: adds then a get.
    {
        CounterActor a;
        a.send(Msg{Add{7, 5}});
        a.send(Msg{Add{7, -2}});
        assert(a.get(7) == 3);
        assert(a.get(99) == 0);
    }

    // 2) concurrent senders: totals must be exact with NO mutex on counts_.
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
        // per sender: kPer/2 ones + kPer/2 twos = 1.5 * kPer; 2 senders/key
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

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <optional>
#include <unordered_set>
#include <vector>

/*
Solution -- Day 50: Distributed Task Queue (At-Least-Once + Idempotency)
=======================================================================

Reference implementation of exercise_day_50.cpp. The Broker enforces a
visibility timeout (lease hides a message until now + timeout; ack deletes it),
and IdempotentConsumer dedups on the stable request_id so a redelivered task's
effect is applied exactly once (effectively-once). Same tests() as the exercise;
prints "All tests passed." when correct.
*/


namespace curriculum {

struct Msg {
    int request_id;
    int amount;
    long visibility_deadline = 0;   // visible to lease() when this <= now
};

class Broker {
public:
    explicit Broker(long visibility_timeout) : timeout_(visibility_timeout) {}

    void enqueue(int request_id, int amount) {
        messages_.push_back(Msg{request_id, amount, /*visible now*/ 0});
    }

    // First visible message, hidden until now + timeout_. nullopt if none.
    std::optional<Msg> lease(long now) {
        for (Msg& m : messages_) {
            if (m.visibility_deadline <= now) {   // visible right now
                m.visibility_deadline = now + timeout_;  // hide from other workers
                return m;                                // hand a copy to the caller
            }
        }
        return std::nullopt;
    }

    // Final ack: delete the message. True if one matched.
    bool ack(int request_id) {
        auto it = std::find_if(messages_.begin(), messages_.end(),
                               [&](const Msg& m) { return m.request_id == request_id; });
        if (it == messages_.end()) return false;
        messages_.erase(it);
        return true;
    }

    std::size_t size() const { return messages_.size(); }

private:
    std::vector<Msg> messages_;
    long timeout_;
};

class IdempotentConsumer {
public:
    // Apply once per request_id; duplicates are no-ops. True if applied.
    bool apply(int request_id, int amount) {
        if (!processed_.insert(request_id).second) return false;  // already seen
        balance_ += amount;
        return true;
    }

    long balance() const { return balance_; }

private:
    long balance_ = 0;
    std::unordered_set<int> processed_;
};

}  // namespace curriculum


static void tests() {
    using curriculum::Broker;
    using curriculum::IdempotentConsumer;

    // --- Visibility timeout: lease hides the message; ack removes it ----------
    {
        Broker b(/*visibility_timeout=*/10);
        b.enqueue(/*request_id=*/42, /*amount=*/100);

        auto a = b.lease(/*now=*/0);
        assert(a.has_value());
        assert(a->request_id == 42);
        assert(a->amount == 100);

        assert(!b.lease(/*now=*/5).has_value());

        auto redelivered = b.lease(/*now=*/10);
        assert(redelivered.has_value());
        assert(redelivered->request_id == 42);

        assert(b.ack(42));
        assert(b.size() == 0);
        assert(!b.lease(/*now=*/100).has_value());
        assert(!b.ack(42));
    }

    // --- Idempotency: a redelivered task applies its effect EXACTLY ONCE ------
    {
        Broker b(/*visibility_timeout=*/10);
        IdempotentConsumer consumer;
        b.enqueue(/*request_id=*/7, /*amount=*/100);

        auto first = b.lease(0);
        assert(first.has_value());
        assert(consumer.apply(first->request_id, first->amount));
        auto again = b.lease(10);
        assert(again.has_value());
        assert(!consumer.apply(again->request_id, again->amount));
        assert(b.ack(again->request_id));

        assert(consumer.balance() == 100);
    }

    // --- A distinct request_id is a distinct effect (dedup is per-id) ---------
    {
        IdempotentConsumer consumer;
        assert(consumer.apply(1, 100));
        assert(consumer.apply(2, 100));
        assert(!consumer.apply(1, 100));
        assert(consumer.balance() == 200);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

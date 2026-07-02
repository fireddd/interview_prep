#include <cassert>
#include <cstdio>
#include <optional>
#include <unordered_set>
#include <vector>

/*
Exercise -- Day 50: Distributed Task Queue (At-Least-Once + Idempotency)
=======================================================================

Build the two pieces that make an at-least-once queue safe, then let the tests
prove a redelivered task applies its effect EXACTLY ONCE.

Time is a logical clock: an integer `now` you pass into lease(). There are no
threads and no sleeps -- the redelivery race is reproduced deterministically by
advancing `now` past a message's visibility deadline.

What to implement (search for "TODO(you)"):

  1. Broker::lease(now)
        - Return the first message whose visibility_deadline <= now.
        - Before returning it, HIDE it: set visibility_deadline = now + timeout_
          so no other lease() at a time < that deadline can see it.
        - Return std::nullopt if no message is currently visible.
  2. Broker::ack(request_id)
        - Remove the message with that id (final acknowledgement). Return whether
          one was removed.
  3. IdempotentConsumer::apply(request_id, amount)
        - Guard with a processed-set keyed on request_id: apply the amount only
          the FIRST time an id is seen; every duplicate is a silent no-op.

The stubs below fail on purpose. `tests()` will assert its way to the truth;
`main()` prints "All tests passed." only once every assert holds.

Quiz (answer before you code -- these are the interview questions):

Q1: How does a visibility timeout stop two workers from running the same task?
A1: lease() does not delete the message; it hides it until now + timeout. While
    invisible, no other lease() can return it, so at most one worker holds the
    task at a time. The task reappears only if the holder never acks and the
    deadline lapses -- the mechanism doubles as the crash-recovery trigger.

Q2: Contrast at-least-once with exactly-once and "effectively-once".
A2: At-least-once = the transport guarantees >= 1 delivery, so duplicates are
    possible. True exactly-once delivery is unachievable over an unreliable
    network (an ack can always be lost, forcing a resend). Effectively-once =
    at-least-once delivery + an IDEMPOTENT consumer, so the observable EFFECT
    happens once even though delivery may not. The once comes from the consumer,
    never from the broker alone.

Q3: Idempotency key vs processed-set -- what is the difference and the cost?
A3: The idempotency key is the STABLE id the producer stamps on the message
    (here, request_id); it is the same across redeliveries. The processed-set is
    the consumer-side store of keys already applied, used to detect a repeat.
    Cost: the set must be durable and shared across all workers (or the effect
    itself must be a conditional write, e.g. INSERT ... ON CONFLICT DO NOTHING),
    which adds storage and a read-before-write latency on every task. A per-
    delivery id would NOT work -- it differs each redelivery, so it can never
    match and would never dedup.

Q4: What is a dead-letter queue and when does a task go there?
A4: A separate queue for messages that have been delivered N times without a
    successful ack (a "poison" task that fails every worker). Routing it aside
    after a bounded number of attempts stops an infinite redelivery loop and
    surfaces the bad message for a human to inspect, instead of it clogging the
    main queue forever.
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

    // Return the first message whose visibility_deadline <= now, after hiding it
    // until now + timeout_. Return std::nullopt if nothing is visible.
    std::optional<Msg> lease(long now) {
        (void)now;
        // TODO(you): scan messages_ for the first with visibility_deadline <= now;
        //            set its visibility_deadline = now + timeout_; return a copy.
        //            Return std::nullopt when none is visible.
        return std::nullopt;  // wrong sentinel: never leases anything yet
    }

    // Remove the message with this id (final ack). Return true if one existed.
    bool ack(int request_id) {
        (void)request_id;
        // TODO(you): erase the message with matching request_id; report success.
        return false;  // wrong: pretends nothing was ever acked
    }

    std::size_t size() const { return messages_.size(); }

private:
    std::vector<Msg> messages_;
    [[maybe_unused]] long timeout_;   // you will use this in lease()
};

class IdempotentConsumer {
public:
    // Apply `amount` only the first time `request_id` is seen; a duplicate id is
    // a no-op. Return true if the effect was applied, false if it was skipped.
    bool apply(int request_id, int amount) {
        // TODO(you): use processed_ (an unordered_set<int>) to dedup. On a fresh
        //            id: record it, do balance_ += amount, return true. On a
        //            repeat: return false without changing balance_.
        balance_ += amount;      // BUG on purpose: applies every time (no dedup)
        (void)request_id;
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

        auto a = b.lease(/*now=*/0);         // worker A leases at t=0
        assert(a.has_value());
        assert(a->request_id == 42);
        assert(a->amount == 100);

        // Still invisible before the deadline: no second worker can grab it.
        assert(!b.lease(/*now=*/5).has_value());

        // A crashes without acking; at t=10 the deadline lapses -> redelivery.
        auto redelivered = b.lease(/*now=*/10);
        assert(redelivered.has_value());
        assert(redelivered->request_id == 42);

        // Worker B acks; the message is gone and cannot be leased again.
        assert(b.ack(42));
        assert(b.size() == 0);
        assert(!b.lease(/*now=*/100).has_value());
        assert(!b.ack(42));                  // acking an unknown id fails
    }

    // --- Idempotency: a redelivered task applies its effect EXACTLY ONCE ------
    {
        Broker b(/*visibility_timeout=*/10);
        IdempotentConsumer consumer;
        b.enqueue(/*request_id=*/7, /*amount=*/100);

        auto first = b.lease(0);             // worker A leases and applies
        assert(first.has_value());
        assert(consumer.apply(first->request_id, first->amount));   // applied
        // A crashes before ack; task reappears at t=10.
        auto again = b.lease(10);            // worker B gets the duplicate
        assert(again.has_value());
        assert(!consumer.apply(again->request_id, again->amount));  // no-op
        assert(b.ack(again->request_id));

        // Delivered twice, applied once.
        assert(consumer.balance() == 100);
    }

    // --- A distinct request_id is a distinct effect (dedup is per-id) ---------
    {
        IdempotentConsumer consumer;
        assert(consumer.apply(1, 100));
        assert(consumer.apply(2, 100));
        assert(!consumer.apply(1, 100));     // repeat of id 1: skipped
        assert(consumer.balance() == 200);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

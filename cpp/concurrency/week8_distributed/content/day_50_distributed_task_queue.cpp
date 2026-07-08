#include <algorithm>
#include <cstddef>
#include <iostream>
#include <optional>
#include <string>
#include <unordered_set>
#include <vector>

/*
Day 50: A Distributed Task Queue -- At-Least-Once Delivery + Idempotency
=======================================================================

A distributed task queue (think AWS SQS, RabbitMQ, or a Kafka-consumer group)
is a broker that hands out units of work to a fleet of worker machines. The
workers and the broker live on different hosts connected by an unreliable
network, so the queue must assume the worst: any worker can crash mid-task, any
acknowledgement can be lost, and the same task may end up running more than once.
This lesson builds the standard machinery that makes that safe. It is an
IN-PROCESS SIMULATION -- there are no sockets and no sleeps. The broker is a
plain object, the "workers" are just calls into it, and time is a *logical
clock*: an integer `now` that WE advance by hand. That determinism is a feature,
not a shortcut: it lets us reproduce a crash-and-redelivery race exactly, every
run, instead of hoping a real thread stalls at the right microsecond.

The core mechanism is the VISIBILITY TIMEOUT. When a worker leases (dequeues) a
message, the broker does not delete it; it hides it -- makes it invisible to
every other worker -- until a deadline `now + visibility_timeout`. While the
message is invisible, no second worker can lease it, so two workers never run the
same task at the same time. If the worker finishes, it sends an ACK and the
broker deletes the message for good. But if the worker crashes and never acks,
the deadline eventually passes, the message becomes visible again, and the broker
hands it to a *different* worker. That redelivery is exactly why this is called
AT-LEAST-ONCE delivery: every task runs one or more times, never zero, but
"more" is a real possibility you must design around.

"Design around" means IDEMPOTENCY. An operation is idempotent if applying it
twice has the same effect as applying it once. A raw `balance += 100` is NOT
idempotent -- run it twice on a redelivered task and the account is credited
$200. The fix is a dedup guard keyed on a stable `request_id` (an *idempotency
key* the producer stamps on the message, not a per-delivery id): the consumer
records processed ids in a set and turns any repeat into a no-op. Now the effect
lands EXACTLY ONCE even though delivery happened twice. This is the honest
version of the "exactly-once" marketing claim: the transport is still
at-least-once, but the *observable effect* is once. Practitioners call it
EFFECTIVELY-ONCE, and it always requires the consumer to be idempotent -- the
broker alone cannot give it to you.

Two more pieces round out a production queue and appear below. HEARTBEATS: a
worker running a genuinely long task periodically tells the broker "still alive,
extend my lease", pushing the visibility deadline forward so the task is not
redelivered out from under a healthy worker. And a DEAD-LETTER QUEUE (DLQ): a
message that fails on every attempt -- a "poison" task -- would otherwise be
redelivered forever, so after N deliveries the broker sets it aside in a separate
queue for humans to inspect instead of retrying it into eternity.

What you will be able to do after this lesson:
    - Implement a broker whose lease() enforces a visibility timeout so two
      workers never hold the same task concurrently.
    - Trace a crash-and-redelivery and explain why at-least-once implies
      duplicates.
    - Show, in numbers, a non-idempotent consumer double-applying a redelivered
      task, then fix it with a processed-set to get effectively-once.
    - Explain heartbeats (lease extension) and dead-letter queues, and say when
      each fires.

Interview checkpoints:
    - "How does a visibility timeout stop two workers from running one task?"
    - "Your queue delivered a task twice -- walk me through dedup: idempotency
      key vs processed-set, and their storage/latency costs."
    - "Exactly-once vs effectively-once -- what must the CONSUMER guarantee?"
    - "A worker crashes after its visibility timeout expires: trace the in-flight
      message. How do heartbeats extend the lease safely?"
    - "What is a dead-letter queue and when does a task go there?"
*/


namespace curriculum {

// A message the broker stores. `request_id` is the producer-stamped idempotency
// key -- it is STABLE across redeliveries (that is what makes dedup possible).
// `visibility_deadline` is a logical-clock time: the message is visible to
// lease() only when deadline <= now. `delivery_count` drives the DLQ.
struct Message {
    int request_id;
    std::string payload;            // the work body; here, a deposit amount
    long visibility_deadline = 0;   // visible when this <= now
    int delivery_count = 0;         // number of times leased without a final ack
};

// The broker. Single object standing in for a networked queue service.
//
// Invariant: at any logical time `now`, at most one worker can hold a lease on a
// given message, because lease() hides the message (pushes its deadline to
// now + timeout) before returning it, and no other lease() can see it until the
// deadline passes. `ack` is the only way a message leaves the queue normally.
class TaskQueue {
public:
    explicit TaskQueue(long visibility_timeout, int max_deliveries)
        : visibility_timeout_(visibility_timeout),
          max_deliveries_(max_deliveries) {}

    void enqueue(int request_id, std::string payload) {
        // Visible immediately: deadline 0 <= any now >= 0.
        messages_.push_back(Message{request_id, std::move(payload), 0, 0});
    }

    // Return the first visible message, hiding it until now + timeout and
    // bumping its delivery_count. A message that has already been delivered
    // max_deliveries times without an ack is a poison task: route it to the
    // dead-letter queue and skip it. Returns nullopt if nothing is visible.
    std::optional<Message> lease(long now) {
        for (std::size_t i = 0; i < messages_.size();) {
            Message& m = messages_[i];
            const bool visible = m.visibility_deadline <= now;
            if (!visible) { ++i; continue; }

            if (m.delivery_count >= max_deliveries_) {
                dead_letter_.push_back(m);
                messages_.erase(messages_.begin() + static_cast<std::ptrdiff_t>(i));
                continue;  // do not advance i; a new message now sits at index i
            }
            ++m.delivery_count;
            m.visibility_deadline = now + visibility_timeout_;  // hide it
            return m;                                            // copy to caller
        }
        return std::nullopt;
    }

    // Final acknowledgement: the work is done, delete the message for good.
    // Returns false if the id is unknown (e.g. it was already acked, or the
    // lease expired and another worker owns it now) -- a real failure mode.
    bool ack(int request_id) {
        auto it = std::find_if(messages_.begin(), messages_.end(),
                               [&](const Message& m) { return m.request_id == request_id; });
        if (it == messages_.end()) return false;
        messages_.erase(it);
        return true;
    }

    // Heartbeat: a live worker extends its lease so a long task is not
    // redelivered. Only succeeds while the message still exists in the queue.
    bool heartbeat(int request_id, long now) {
        auto it = std::find_if(messages_.begin(), messages_.end(),
                               [&](const Message& m) { return m.request_id == request_id; });
        if (it == messages_.end()) return false;
        it->visibility_deadline = now + visibility_timeout_;
        return true;
    }

    std::size_t size() const { return messages_.size(); }
    std::size_t dead_letter_size() const { return dead_letter_.size(); }

private:
    std::vector<Message> messages_;
    std::vector<Message> dead_letter_;
    long visibility_timeout_;
    int max_deliveries_;
};

// A consumer whose effect (crediting a balance) is made idempotent by a
// processed-set keyed on request_id. The first delivery applies; every repeat is
// a no-op. This is the piece that upgrades at-least-once DELIVERY into
// effectively-once EFFECT.
class IdempotentConsumer {
public:
    // Returns true if the effect was applied, false if this request_id was
    // already processed (a duplicate) and therefore skipped.
    bool apply(int request_id, long amount) {
        if (!processed_.insert(request_id).second) return false;  // duplicate
        balance_ += amount;
        return true;
    }
    long balance() const { return balance_; }

private:
    long balance_ = 0;
    std::unordered_set<int> processed_;
};

// --- Demo 1: the happy path -- lease then ack, message is gone ----------------
void demo_lease_and_ack() {
    std::cout << "Demo 1: happy path -- lease, process, ack\n";
    TaskQueue q(/*visibility_timeout=*/10, /*max_deliveries=*/5);
    q.enqueue(42, "100");

    auto leased = q.lease(/*now=*/0);
    std::cout << "  leased request_id=" << leased->request_id
              << " (queue now hides it until t=10)\n";
    const bool acked = q.ack(leased->request_id);
    std::cout << "  acked=" << std::boolalpha << acked
              << ", queue size=" << q.size() << " -> task done exactly once\n";
}

// --- Demo 2: at-least-once -- a crash causes redelivery -----------------------
void demo_at_least_once_redelivery() {
    std::cout << "Demo 2: worker A crashes; the visibility timeout redelivers\n";
    TaskQueue q(/*visibility_timeout=*/10, /*max_deliveries=*/5);
    q.enqueue(42, "100");

    auto a = q.lease(/*now=*/0);   // worker A leases at t=0, deadline -> 10
    std::cout << "  t=0  worker A leases id=" << a->request_id
              << " delivery_count=" << a->delivery_count << " (A then CRASHES)\n";

    auto none = q.lease(/*now=*/5);  // still invisible: 10 > 5
    std::cout << "  t=5  another worker leases -> "
              << (none ? "got one" : "nothing (still invisible)") << '\n';

    auto b = q.lease(/*now=*/10);  // deadline passed: redelivered to worker B
    std::cout << "  t=10 worker B leases id=" << b->request_id
              << " delivery_count=" << b->delivery_count
              << " -> SAME task delivered a 2nd time (at-least-once)\n";
    q.ack(b->request_id);
}

// --- Demo 3: the FAILURE -- a non-idempotent consumer double-applies ----------
void demo_double_apply_without_dedup() {
    std::cout << "Demo 3: WITHOUT dedup, the redelivery double-applies the effect\n";
    TaskQueue q(/*visibility_timeout=*/10, /*max_deliveries=*/5);
    q.enqueue(42, "100");

    long balance = 0;  // raw shared state; `+=` is NOT idempotent
    auto a = q.lease(0);
    balance += std::stol(a->payload);   // worker A applies +100, then crashes (no ack)
    auto b = q.lease(10);               // redelivered to worker B
    balance += std::stol(b->payload);   // worker B applies +100 AGAIN
    q.ack(b->request_id);

    std::cout << "  expected balance=100  actual balance=" << balance
              << " -> WRONG: the duplicate delivery was charged twice\n";
}

// --- Demo 4: the FIX -- an idempotent consumer applies exactly once -----------
void demo_idempotent_effectively_once() {
    std::cout << "Demo 4: WITH a processed-set, the redelivery is a no-op\n";
    TaskQueue q(/*visibility_timeout=*/10, /*max_deliveries=*/5);
    q.enqueue(42, "100");

    IdempotentConsumer consumer;
    auto a = q.lease(0);
    bool applied_a = consumer.apply(a->request_id, std::stol(a->payload));  // A: applies
    // A crashes before ack; message becomes visible again at t=10.
    auto b = q.lease(10);
    bool applied_b = consumer.apply(b->request_id, std::stol(b->payload));  // B: dedup no-op
    q.ack(b->request_id);

    std::cout << "  A applied=" << std::boolalpha << applied_a
              << "  B applied=" << applied_b << " (B saw a duplicate request_id)\n";
    std::cout << "  expected balance=100  actual balance=" << consumer.balance()
              << " -> CORRECT: effectively-once despite two deliveries\n";
}

// --- Demo 5: heartbeats extend a lease so a long task is not redelivered ------
void demo_heartbeat_extends_lease() {
    std::cout << "Demo 5: a live worker heartbeats to keep its lease on a long task\n";
    TaskQueue q(/*visibility_timeout=*/10, /*max_deliveries=*/5);
    q.enqueue(7, "long-running");

    auto m = q.lease(/*now=*/0);        // deadline -> 10
    std::cout << "  t=0  worker leases id=" << m->request_id << " (deadline=10)\n";
    q.heartbeat(7, /*now=*/8);          // still alive at t=8: deadline -> 18
    auto steal = q.lease(/*now=*/12);   // past the ORIGINAL deadline of 10...
    std::cout << "  t=12 another worker leases -> "
              << (steal ? "stole it (bug!)" : "nothing (heartbeat protected it)")
              << '\n';
    q.heartbeat(7, /*now=*/16);         // deadline -> 26
    const bool acked = q.ack(7);        // finishes at t=20 and acks
    std::cout << "  t=20 worker acks=" << std::boolalpha << acked
              << " -> no spurious redelivery of a healthy worker\n";
}

// --- Demo 6: a poison task lands in the dead-letter queue after N tries --------
void demo_dead_letter_queue() {
    std::cout << "Demo 6: a poison task is dead-lettered after max_deliveries\n";
    TaskQueue q(/*visibility_timeout=*/10, /*max_deliveries=*/3);
    q.enqueue(99, "poison");

    long now = 0;
    int deliveries = 0;
    // Every worker crashes on this task (never acks). Each visibility timeout
    // redelivers it; after 3 deliveries the broker sets it aside.
    while (auto leased = q.lease(now)) {
        ++deliveries;
        std::cout << "  t=" << now << " delivered id=" << leased->request_id
                  << " (attempt " << leased->delivery_count << ") -> worker crashes\n";
        now += 10;  // advance past the visibility deadline for the next attempt
    }
    std::cout << "  delivered " << deliveries << " times, then dead-lettered; "
              << "queue size=" << q.size()
              << " dlq size=" << q.dead_letter_size()
              << " -> stops retrying forever\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 50: A Distributed Task Queue -- At-Least-Once + Idempotency\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_lease_and_ack();
    std::cout << '\n';
    curriculum::demo_at_least_once_redelivery();
    std::cout << '\n';
    curriculum::demo_double_apply_without_dedup();
    std::cout << '\n';
    curriculum::demo_idempotent_effectively_once();
    std::cout << '\n';
    curriculum::demo_heartbeat_extends_lease();
    std::cout << '\n';
    curriculum::demo_dead_letter_queue();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A visibility timeout hides a leased message until a deadline, so at\n"
        "     most one worker holds a task at a time -- that is mutual exclusion\n"
        "     across machines without a shared lock.\n"
        "  2. Ack deletes the message; a crash-before-ack lets the deadline lapse\n"
        "     and the task is redelivered. Hence AT-LEAST-ONCE: never zero runs,\n"
        "     sometimes more than one.\n"
        "  3. A non-idempotent effect (balance += x) double-applies on redelivery\n"
        "     (100 becomes 200). A processed-set keyed on the STABLE request_id\n"
        "     makes repeats no-ops -> the effect lands EXACTLY ONCE.\n"
        "  4. That is EFFECTIVELY-ONCE: the transport stays at-least-once; the\n"
        "     CONSUMER's idempotency provides the once. The broker cannot do it\n"
        "     alone.\n"
        "  5. Heartbeats extend a live worker's lease so long tasks are not\n"
        "     redelivered; a dead-letter queue catches poison tasks after N tries\n"
        "     instead of retrying them forever.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - AWS SQS — "Visibility timeout" — the lease-and-hide mechanism behind
//   at-least-once delivery and redelivery after a crash —
//   https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html
// - "Designing Data-Intensive Applications" (Kleppmann), Ch. 11 (Stream
//   Processing) — at-least-once, idempotence, exactly-once — book, no URL.
// =============================================================================

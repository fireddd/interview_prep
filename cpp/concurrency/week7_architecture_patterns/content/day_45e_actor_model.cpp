#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <future>
#include <iostream>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <variant>
#include <vector>

/*
Day 45e: The Actor Model -- Message Passing vs Shared State
===========================================================

Weeks 2-3 taught you to guard shared state with mutexes and atomics. The actor
model is the OTHER answer to concurrency, and the one an interviewer wants you
to weigh against locks: don't share the state at all. An ACTOR is a unit of
state plus a MAILBOX (a bounded MPSC queue) plus one logical thread that drains
the mailbox and processes messages ONE AT A TIME. Because exactly one thread
ever touches the actor's state, the state needs no mutex, no atomics, nothing
-- all races are structurally impossible. The synchronization did not vanish,
though; it MOVED into the mailbox. That relocation is the whole trade: instead
of N threads contending on a lock around every operation (convoying, priority
inversion, critical-section bugs), N threads contend only on a queue push,
which is short, uniform, and already a solved lock-free problem (day 45c).

Ownership is the C++-specific half of the lesson. A message must carry its
payload INTO the actor -- if sender and receiver both kept pointers to it you
would have reinvented shared state through the back door. So messages are
moved: `mailbox.push(std::move(msg))` transfers ownership of any heap payload
(a `std::unique_ptr`, a `std::string`'s buffer) to the queue, then to the
actor, with zero deep copies. Replies work the same way in reverse, and for
request/response you ship a `std::promise` inside the message: the actor
fulfills it, the caller waits on the `std::future`. Message types are naturally
a `std::variant` of small structs -- a closed set the actor pattern-matches
with `std::visit`.

Cost side, because interviews always ask: every actor hop is a queue push, a
wake-up (or a poll), and a queue pop -- hundreds of nanoseconds to microseconds
that a plain uncontended mutex would not pay. Under LOW contention, locks win.
Under HIGH contention and for complex multi-step state changes, the actor wins:
throughput stays flat as writers are added (they only fight over an enqueue),
each message is processed as one atomic-by-construction transaction, and the
single-writer state stays cache-hot on one core (which is why day 45d pins it).
The demos below build a real actor and race it against the identical
mutex-guarded design, asserting both compute the same final state.

What you will be able to do after this lesson:
    - Implement an actor: bounded mailbox + serial worker + variant messages.
    - Say where the mutex "went" in an actor design, and what you now contend
      on instead.
    - Move ownership into a message (and prove no copy happened).
    - Do request/response with a promise riding inside the message.
    - Argue locks-vs-actors with the real trade-offs: per-hop latency vs
      contention behavior, transactionality, and cache locality.

Interview checkpoints:
    - "Your actor has no mutex around its state. Why is that safe?" (one
      consumer thread; serial processing; the queue provides the
      happens-before edge between sender and actor)
    - "Message passing sounds like copying. How do you avoid deep copies in
      C++?" (move-only messages; ownership transfers through the queue)
    - "How does a caller get an answer back from an actor?" (promise in the
      message, future at the call site)
    - "When would you NOT use an actor?" (uncontended or read-mostly state;
      latency-critical single hops where a queue traversal costs more than an
      uncontended lock; when you need multi-actor transactions)
*/


namespace curriculum {

// ---------------------------------------------------------------------------
// A bounded MPSC mailbox. Mutex+condvar keeps THIS lesson about the actor
// pattern, not queue internals -- on a hot path you would drop in day 45c's
// lock-free MPMC (single consumer) unchanged. Bounded => senders feel
// backpressure instead of the mailbox growing without limit (day 45h).
// ---------------------------------------------------------------------------
template <class T>
class Mailbox {
public:
    explicit Mailbox(std::size_t capacity) : cap_(capacity) {}

    void push(T&& msg) {                       // move-only: ownership enters here
        std::unique_lock<std::mutex> lk(m_);
        not_full_.wait(lk, [&] { return q_.size() < cap_; });
        q_.push_back(std::move(msg));
        not_empty_.notify_one();
    }

    T pop() {                                  // called only by the actor thread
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

// ---------------------------------------------------------------------------
// The actor: a toy position keeper (symbol -> net position). Its message set
// is a closed variant; its state is a plain unordered_map with NO mutex.
// ---------------------------------------------------------------------------
struct Fill      { std::uint32_t symbol; std::int64_t qty; };
struct GetPos    { std::uint32_t symbol; std::promise<std::int64_t> reply; };
struct Shutdown  {};
using ActorMsg = std::variant<Fill, GetPos, Shutdown>;

class PositionActor {
public:
    explicit PositionActor(std::size_t mailbox_cap)
        : mailbox_(mailbox_cap), worker_([this] { run(); }) {}

    ~PositionActor() {
        if (worker_.joinable()) {              // idempotent shutdown
            send(Shutdown{});
            worker_.join();
        }
    }

    void send(ActorMsg&& msg) { mailbox_.push(std::move(msg)); }

    // Request/response: the promise travels INSIDE the message; the actor
    // fulfills it while holding exclusive (structural) access to the state.
    std::int64_t query(std::uint32_t symbol) {
        std::promise<std::int64_t> p;
        std::future<std::int64_t> f = p.get_future();
        send(GetPos{symbol, std::move(p)});
        return f.get();
    }

private:
    void run() {                               // THE only thread touching pos_
        for (;;) {
            ActorMsg msg = mailbox_.pop();
            if (std::holds_alternative<Shutdown>(msg)) return;
            std::visit([this](auto&& m) { handle(std::move(m)); },
                       std::move(msg));
        }
    }
    void handle(Fill&& f)   { pos_[f.symbol] += f.qty; }
    void handle(GetPos&& g) { g.reply.set_value(pos_[g.symbol]); }
    void handle(Shutdown&&) {}

    Mailbox<ActorMsg> mailbox_;
    std::unordered_map<std::uint32_t, std::int64_t> pos_;  // NO mutex: serial
    std::thread worker_;
};

// The identical logic as shared state behind a mutex, for the head-to-head.
class PositionShared {
public:
    void fill(std::uint32_t symbol, std::int64_t qty) {
        std::scoped_lock lk(m_);
        pos_[symbol] += qty;
    }
    std::int64_t query(std::uint32_t symbol) {
        std::scoped_lock lk(m_);
        return pos_[symbol];
    }
private:
    std::mutex m_;                 // protects pos_
    std::unordered_map<std::uint32_t, std::int64_t> pos_;
};

// ---------------------------------------------------------------------------
// Demo 1: correctness head-to-head. 4 sender threads hammer both designs with
// the same deterministic fill stream; final positions must be identical.
// ---------------------------------------------------------------------------
void demo_actor_vs_shared_state() {
    std::cout << "Demo 1: actor vs mutex-guarded shared state (same workload)\n";
    constexpr int kSenders = 4, kPerSender = 50'000;
    constexpr std::uint32_t kSymbols = 16;

    auto qty_of = [](int sender, int i) {      // deterministic +/- quantities
        return static_cast<std::int64_t>((sender * 31 + i * 7) % 201 - 100);
    };

    PositionActor actor(1024);
    PositionShared shared;

    auto run_senders = [&](auto&& op) {
        std::vector<std::thread> ts;
        for (int s = 0; s < kSenders; ++s)
            ts.emplace_back([&, s] {
                for (int i = 0; i < kPerSender; ++i)
                    op(static_cast<std::uint32_t>((s * kPerSender + i)
                                                  % kSymbols),
                       qty_of(s, i));
            });
        for (auto& t : ts) t.join();
    };

    auto t0 = std::chrono::steady_clock::now();
    run_senders([&](std::uint32_t sym, std::int64_t q) {
        actor.send(Fill{sym, q});
    });
    // query() round-trips through the mailbox, so it also acts as a barrier:
    // every fill sent before it is processed before the reply.
    std::int64_t actor_total = 0;
    for (std::uint32_t s = 0; s < kSymbols; ++s) actor_total += actor.query(s);
    auto t1 = std::chrono::steady_clock::now();

    run_senders([&](std::uint32_t sym, std::int64_t q) { shared.fill(sym, q); });
    std::int64_t shared_total = 0;
    for (std::uint32_t s = 0; s < kSymbols; ++s) shared_total += shared.query(s);
    auto t2 = std::chrono::steady_clock::now();

    // Both must equal the serial reference: order of += doesn't matter.
    std::int64_t ref_total = 0;
    for (int s = 0; s < kSenders; ++s)
        for (int i = 0; i < kPerSender; ++i) ref_total += qty_of(s, i);
    assert(actor_total == ref_total);
    assert(shared_total == ref_total);

    for (std::uint32_t s = 0; s < kSymbols; ++s)
        assert(actor.query(s) == shared.query(s));   // per-symbol identical

    auto us = [](auto a, auto b) {
        return std::chrono::duration_cast<std::chrono::microseconds>(b - a)
            .count();
    };
    std::cout << "  " << kSenders * kPerSender
              << " fills -> identical positions (total=" << ref_total << ")\n"
              << "  actor (mailbox hop per op):   " << us(t0, t1) << " us\n"
              << "  mutex (lock per op):          " << us(t1, t2) << " us\n"
              << "  (relative numbers vary by machine/contention -- the point\n"
              << "   is the actor state had NO mutex and still raced clean)\n";
}

// ---------------------------------------------------------------------------
// Demo 2: ownership moves through the mailbox -- prove there is no deep copy.
// The payload counts its copies; sending it through the actor must show 0.
// ---------------------------------------------------------------------------
struct CountingPayload {
    static inline std::atomic<int> copies{0};
    std::unique_ptr<std::uint8_t[]> blob;      // move-only "market data block"
    std::size_t size = 0;

    CountingPayload() = default;
    explicit CountingPayload(std::size_t n)
        : blob(std::make_unique<std::uint8_t[]>(n)), size(n) {}
    CountingPayload(CountingPayload&&) noexcept = default;
    CountingPayload& operator=(CountingPayload&&) noexcept = default;
    CountingPayload(const CountingPayload& o)      // if this ever runs, we copied
        : blob(o.size ? std::make_unique<std::uint8_t[]>(o.size) : nullptr),
          size(o.size) {
        copies.fetch_add(1, std::memory_order_relaxed);
    }
    CountingPayload& operator=(const CountingPayload&) = delete;
};

struct SinkMsg  { CountingPayload payload; };
struct SinkStop { std::promise<std::size_t> total_bytes; };
using SinkVariant = std::variant<SinkMsg, SinkStop>;

void demo_move_only_messages() {
    std::cout << "Demo 2: ownership transfer -- payloads move, never copy\n";
    CountingPayload::copies.store(0);

    Mailbox<SinkVariant> box(64);
    std::thread sink([&] {
        std::size_t bytes = 0;
        for (;;) {
            SinkVariant v = box.pop();
            if (auto* stop = std::get_if<SinkStop>(&v)) {
                stop->total_bytes.set_value(bytes);
                return;
            }
            bytes += std::get<SinkMsg>(v).payload.size;  // actor now owns blob
        }
    });

    constexpr int kMsgs = 1'000;
    constexpr std::size_t kBlock = 4096;
    for (int i = 0; i < kMsgs; ++i) {
        CountingPayload p(kBlock);
        box.push(SinkVariant{SinkMsg{std::move(p)}});    // ownership leaves us
        assert(p.blob == nullptr);                        // moved-from: empty
    }
    std::promise<std::size_t> done;
    auto fut = done.get_future();
    box.push(SinkVariant{SinkStop{std::move(done)}});
    const std::size_t bytes = fut.get();
    sink.join();

    assert(bytes == kMsgs * kBlock);                     // every byte arrived
    assert(CountingPayload::copies.load() == 0);         // and none was copied
    std::cout << "  " << kMsgs << " x " << kBlock
              << "B blocks through the mailbox: deep copies = "
              << CountingPayload::copies.load() << " (asserted zero)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45e: The Actor Model -- Message Passing vs Shared State\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_actor_vs_shared_state();
    std::cout << '\n';
    curriculum::demo_move_only_messages();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Actor = state + bounded mailbox + ONE serial worker. Races on the\n"
        "     state are structurally impossible; the synchronization moved into\n"
        "     the queue, where contention is short and uniform.\n"
        "  2. Messages are a closed std::variant handled with std::visit; a\n"
        "     promise inside the message gives request/response, and a query\n"
        "     doubles as a barrier (mailbox is FIFO).\n"
        "  3. Ownership MOVES through the mailbox: std::move into push()\n"
        "     transfers heap payloads with zero deep copies (asserted), so\n"
        "     message passing is not 'copying' in C++.\n"
        "  4. Trade-off: each hop pays queue+wakeup latency a lone mutex\n"
        "     wouldn't, but under write contention throughput stays flat, every\n"
        "     message is a transaction, and single-writer state stays cache-hot\n"
        "     (pin it per day 45d).\n"
        "  5. Bounded mailboxes make overload explicit -- senders block at the\n"
        "     push. Day 45h turns that into a policy choice (block/drop/conflate).\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Wikipedia: Actor model — actors, mailboxes, and message passing as an
//   alternative to shared-state concurrency —
//   https://en.wikipedia.org/wiki/Actor_model
// - Sean Parent — "Better Code: Concurrency" — why to prefer message passing
//   and futures over locks, with C++ examples —
//   https://www.youtube.com/watch?v=QIHy8pXbneI
// =============================================================================

#include <algorithm>
#include <condition_variable>
#include <cstddef>
#include <deque>
#include <functional>
#include <future>
#include <iostream>
#include <memory>
#include <mutex>
#include <optional>
#include <queue>
#include <string>
#include <thread>
#include <type_traits>
#include <utility>
#include <vector>

/*
Capstone: A Simulated In-Process Chat Server
============================================

This capstone builds a small but complete publish/subscribe chat server that
runs entirely inside one process -- no sockets, no network -- yet exercises the
same concurrency machinery a real server needs: a thread pool, per-connection
message queues, a broadcast fan-out, per-client backpressure, futures to await
asynchronous work, and a clean shutdown that joins every thread. It runs to
completion and prints a deterministic, reproducible transcript.

The mental model is the one every chat/feed/matching system uses. Each connected
client owns a private *outbound queue* (its "outbox"): the mailbox of messages
the server still owes that client. When any client sends a message, the server
performs a *broadcast* -- it fans the message out by enqueuing a copy into every
OTHER client's outbox. Later, each client *delivers* by draining its own outbox.
Delivery is the asynchronous work we hand to the thread pool, and we wait for it
with std::future, the week's central abstraction: a handle to a value that
another thread will produce later.

The hard part any real server must solve is *backpressure*: what happens when
one consumer is slower than the rate messages arrive for it. If the broadcaster
blocked whenever a slow client's mailbox was full, that one straggler would
stall every sender and freeze the whole server -- head-of-line blocking. So each
outbox is a BOUNDED queue with a non-blocking push: if it is full, the message
is dropped for THAT client only and counted, and the broadcaster moves on
instantly to the next recipient. Fast clients are never punished for a slow
peer. This capstone makes that concrete: one client is deliberately given a tiny
mailbox so its queue overflows while the others receive everything.

Shared-state invariants (each datum, its rule, and its guard):
  - ThreadPool::tasks_ : a FIFO of pending closures; only touched while holding
    ThreadPool::mu_. Workers block on cv_ until a task exists or we shut down.
  - Client::outbox (BoundedQueue): the deque, its size, and its dropped-count
    are only ever read or written under the queue's own mutex; the invariant
    size() <= capacity always holds, and try_push never blocks.
  - Client::transcript : written by exactly ONE delivery task (the client's own)
    and read by main only AFTER that task's future is ready. That future.get()
    creates a happens-before edge, so the single-writer/later-single-reader
    handoff needs no additional lock.

What you will be able to do after this lesson:
    - Build a thread pool whose submit() returns a std::future for its result.
    - Implement a bounded, non-blocking queue and explain drop-on-full
      backpressure versus block-on-full.
    - Fan a message out to many per-consumer queues without a slow consumer
      stalling the others.
    - Coordinate asynchronous delivery with futures and shut down cleanly,
      joining every thread, and print a reproducible transcript.

Interview checkpoints:
    - "A slow client is backing up. How do you keep it from stalling everyone?"
    - "Where is the backpressure boundary, and what is your drop/block policy?"
    - "How does main safely read data a pool thread wrote? Name the happens-
      before edge." (Answer: future.get() synchronizes-with the task's return.)
*/


namespace curriculum {

// A tiny mutex-guarded printer. libc++ on this toolchain may lack
// std::osyncstream, so we funnel every line through one lock to keep output
// from interleaving if several threads ever print at once.
class SyncCout {
public:
    template <class... Ts>
    void line(Ts&&... parts) {
        std::scoped_lock lk(mu_);
        (std::cout << ... << parts);
        std::cout << '\n';
    }
private:
    std::mutex mu_;
};
SyncCout g_out;

// -------------------------------------------------------------------------
// ThreadPool: a fixed set of worker threads draining one shared task queue.
// submit() wraps the callable in a packaged_task so the caller gets a future
// to the result; the pool joins all workers on destruction.
// -------------------------------------------------------------------------
class ThreadPool {
public:
    explicit ThreadPool(unsigned n_workers) {
        for (unsigned i = 0; i < n_workers; ++i)
            workers_.emplace_back([this] { worker_loop(); });
    }

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    // Enqueue a job and return a future for its eventual result.
    template <class F>
    auto submit(F job) -> std::future<std::invoke_result_t<F>> {
        using R = std::invoke_result_t<F>;
        // packaged_task is move-only; std::function needs copyable, so we hold
        // the task in a shared_ptr and copy that pointer into the queue closure.
        auto task = std::make_shared<std::packaged_task<R()>>(std::move(job));
        std::future<R> fut = task->get_future();
        {
            std::scoped_lock lk(mu_);
            tasks_.emplace([task] { (*task)(); });
        }
        cv_.notify_one();
        return fut;
    }

    ~ThreadPool() {
        {
            std::scoped_lock lk(mu_);
            stop_ = true;
        }
        cv_.notify_all();
        for (auto& w : workers_) w.join();
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock lk(mu_);
                cv_.wait(lk, [this] { return stop_ || !tasks_.empty(); });
                if (stop_ && tasks_.empty()) return;
                job = std::move(tasks_.front());
                tasks_.pop();
            }
            job();  // run outside the lock so workers do not serialize
        }
    }

    std::vector<std::thread> workers_;
    std::queue<std::function<void()>> tasks_;
    std::mutex mu_;
    std::condition_variable cv_;
    bool stop_ = false;
};

// -------------------------------------------------------------------------
// BoundedQueue: the per-client outbox. Non-blocking, drop-on-full.
// Invariant: the deque, its size, and dropped_ are only touched under mu_,
// and size() never exceeds capacity_. try_push NEVER blocks -- that is what
// prevents a full (slow) client from stalling the broadcaster.
// -------------------------------------------------------------------------
template <class T>
class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

    // Returns true if stored, false if the queue was full (message dropped).
    bool try_push(T value) {
        std::scoped_lock lk(mu_);
        if (q_.size() >= capacity_) {
            ++dropped_;
            return false;
        }
        q_.push_back(std::move(value));
        return true;
    }

    std::optional<T> try_pop() {
        std::scoped_lock lk(mu_);
        if (q_.empty()) return std::nullopt;
        T v = std::move(q_.front());
        q_.pop_front();
        return v;
    }

    std::size_t dropped() const {
        std::scoped_lock lk(mu_);
        return dropped_;
    }

    std::size_t capacity() const { return capacity_; }

private:
    mutable std::mutex mu_;
    std::deque<T> q_;
    const std::size_t capacity_;
    std::size_t dropped_ = 0;
};

// A broadcast message: a monotonically increasing sequence number (assigned in
// the single-threaded send phase, so it fixes a total order), the sender's
// name, and the text.
struct Message {
    std::size_t seq;
    std::string from;
    std::string text;
};

// A connected client: identity, its private outbox, and the transcript it
// accumulates when it delivers.
struct Client {
    int id;
    std::string name;
    BoundedQueue<Message> outbox;
    std::vector<std::string> transcript;  // single-writer: this client's task

    Client(int id_, std::string name_, std::size_t outbox_capacity)
        : id(id_), name(std::move(name_)), outbox(outbox_capacity) {}
};

// -------------------------------------------------------------------------
// ChatServer: owns the clients, performs broadcast fan-out, and schedules
// delivery on the pool.
// -------------------------------------------------------------------------
class ChatServer {
public:
    explicit ChatServer(ThreadPool& pool) : pool_(pool) {}

    int connect(std::string name, std::size_t outbox_capacity) {
        int id = static_cast<int>(clients_.size());
        clients_.push_back(std::make_unique<Client>(id, std::move(name),
                                                    outbox_capacity));
        return id;
    }

    // A client sends text. The server fans it out to every OTHER client's
    // outbox. try_push is non-blocking: a full (slow) recipient just drops this
    // one message and the loop continues, so the sender is never stalled.
    void send(int from_id, const std::string& text) {
        const std::size_t seq = ++seq_counter_;
        const std::string from_name = clients_.at(from_id)->name;
        for (auto& c : clients_) {
            if (c->id == from_id) continue;  // do not echo to the sender
            c->outbox.try_push(Message{seq, from_name, text});
        }
    }

    // Hand each client's delivery (draining its outbox into its transcript) to
    // the pool. Each task touches only its own client, so the tasks are
    // independent. Returns a future per client yielding how many it delivered.
    std::vector<std::future<std::size_t>> deliver_all() {
        std::vector<std::future<std::size_t>> futures;
        futures.reserve(clients_.size());
        for (auto& c : clients_) {
            Client* cp = c.get();
            futures.push_back(pool_.submit([cp]() -> std::size_t {
                std::size_t delivered = 0;
                while (auto m = cp->outbox.try_pop()) {
                    cp->transcript.push_back(
                        "#" + std::to_string(m->seq) + " " + m->from + ": " +
                        m->text);
                    ++delivered;
                }
                return delivered;
            }));
        }
        return futures;
    }

    const std::vector<std::unique_ptr<Client>>& clients() const {
        return clients_;
    }

private:
    ThreadPool& pool_;
    std::vector<std::unique_ptr<Client>> clients_;
    std::size_t seq_counter_ = 0;  // only advanced in single-threaded send()
};

// Drive the whole simulation and print a reproducible report.
void run_chat_simulation() {
    g_out.line("Starting chat server (4 workers, in-process, no sockets)");

    ThreadPool pool(4);
    ChatServer server(pool);

    // Four clients connect. dave is the deliberately SLOW client: it consumes
    // messages more slowly than they arrive, which we model as a tiny outbox
    // (capacity 2) that overflows. The others have ample capacity.
    constexpr std::size_t kNormalCap = 64;
    constexpr std::size_t kSlowCap = 2;
    const int alice = server.connect("alice", kNormalCap);
    const int bob   = server.connect("bob",   kNormalCap);
    const int carol = server.connect("carol", kNormalCap);
    const int dave  = server.connect("dave",  kSlowCap);   // slow subscriber
    (void)dave;

    // A fixed script of sends. It is processed in order on this single thread,
    // so the sequence numbers and per-outbox ordering are fully deterministic.
    // alice, bob, and carol each say three things; dave only listens. Every
    // send fans out to the other three clients, so dave receives 9 messages
    // into an outbox of capacity 2 -> 2 delivered, 7 dropped by backpressure.
    const std::vector<std::pair<int, std::string>> script = {
        {alice, "hello everyone"},
        {bob,   "hi alice"},
        {carol, "good morning all"},
        {alice, "standup in 5"},
        {bob,   "on my way"},
        {carol, "joining now"},
        {alice, "who has the deploy token?"},
        {bob,   "i do, pushing"},
        {carol, "lgtm, thanks"},
    };
    for (const auto& [sender, text] : script) server.send(sender, text);

    g_out.line("Broadcast phase complete: ", script.size(),
               " messages sent, none stalled by the slow client");

    // Deliver asynchronously on the pool and await the per-client counts.
    auto futures = server.deliver_all();
    std::vector<std::size_t> delivered(futures.size());
    for (std::size_t i = 0; i < futures.size(); ++i)
        delivered[i] = futures[i].get();  // happens-before: transcript is safe

    // Build a report ordered by client id so the transcript is reproducible.
    std::vector<const Client*> ordered;
    for (const auto& c : server.clients()) ordered.push_back(c.get());
    std::sort(ordered.begin(), ordered.end(),
              [](const Client* a, const Client* b) { return a->id < b->id; });

    g_out.line("");
    g_out.line("=== Per-client transcript (ordered by client id) ===");
    for (const Client* c : ordered) {
        const std::size_t drops = c->outbox.dropped();
        std::string header = "[" + std::to_string(c->id) + "] " + c->name +
                             "  delivered=" +
                             std::to_string(delivered[static_cast<std::size_t>(c->id)]) +
                             " dropped=" + std::to_string(drops);
        if (c->outbox.capacity() == kSlowCap)
            header += "  (SLOW client, outbox capacity=" +
                      std::to_string(c->outbox.capacity()) + ")";
        g_out.line(header);
        for (const std::string& line : c->transcript)
            g_out.line("      ", line);
        if (drops > 0)
            g_out.line("      -- ", drops,
                       " message(s) dropped by backpressure (outbox full) --");
    }
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: A Simulated In-Process Chat Server\n";
    std::cout << std::string(72, '=') << "\n";

    curriculum::run_chat_simulation();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A chat/pub-sub server = thread pool + one bounded outbox per\n"
        "     client + a broadcast that fans a message into every other outbox.\n"
        "  2. Backpressure lives at each outbox. A non-blocking, drop-on-full\n"
        "     push means a slow client's full queue never stalls the broadcaster\n"
        "     or the other clients -- it only drops its own overflow, counted.\n"
        "  3. Delivery is async work handed to the pool; ThreadPool::submit\n"
        "     returns a std::future so main can await each client's result.\n"
        "  4. future.get() is the happens-before edge: main safely reads the\n"
        "     transcript a pool thread wrote because get() synchronizes-with the\n"
        "     task's completion. Each transcript has a single writer.\n"
        "  5. Clean shutdown: the pool joins every worker in its destructor; a\n"
        "     fixed send script plus id-sorted output make the run reproducible.\n";

    // Extension TODOs (the core above fully works):
    //   TODO: add a block-with-timeout push policy and compare to drop-on-full.
    //   TODO: interleave delivery with sending and add per-client backlog metrics.
    //   TODO: add private (unicast) messages and room/topic subscriptions.
    return 0;
}

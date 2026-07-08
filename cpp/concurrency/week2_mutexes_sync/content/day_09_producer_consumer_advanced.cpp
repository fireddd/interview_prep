#include <condition_variable>
#include <iostream>
#include <mutex>
#include <optional>
#include <queue>
#include <string>
#include <thread>
#include <vector>

/*
Day 9: Producer-Consumer at Scale (MPMC + Graceful Shutdown)
============================================================

Day 8 built a bounded buffer for one producer and one consumer. Real systems
have MANY of each: an order-entry gateway fans work out to a pool of matching
workers; a logging pipeline has dozens of threads writing and a few draining to
disk. This is the *MPMC* case -- Multiple Producers, Multiple Consumers -- on a
single shared bounded queue. Two new problems appear that the 1:1 case let us
ignore.

Problem 1: how do you STOP? When the producers are done, the consumers are
sitting blocked inside `pop()`, asleep on the not_empty condition variable ("cv"
from here on), waiting for an item that will never come. If you just `join()`
them they hang forever. You need a *shutdown protocol*. Two standard designs:

  (a) A close() flag on the queue. `close()` sets a `closed_` boolean under the
      lock and then calls `notify_all()` on BOTH cvs to wake every blocked
      thread. A woken consumer re-tests its predicate -- now "queue non-empty OR
      closed" -- and, seeing the queue drained and closed, returns a "no more
      items" sentinel (we use `std::optional<T>` and return `std::nullopt`).
      Consumers loop `while (auto v = q.pop()) { use(*v); }`. This drains
      remaining items first, then everyone exits cleanly. One flag stops N
      consumers. This is the design we implement.

  (b) Poison pills. Push one special "you're done" sentinel value per consumer;
      each consumer that pops a pill exits. Simple, but you must know N in
      advance, the pills queue behind real work (fine, that drains first), and
      with work-stealing or re-queueing they are easy to lose or double-count.
      close() is generally cleaner because it is O(1) and needs no head count.

Problem 2: notify_one or notify_all on push? This is the interview trap. With
ONE cv shared by producers-waiting-for-space AND consumers-waiting-for-items,
`notify_one` can wake the WRONG kind of waiter -- e.g. a push notifies, but the
single thread woken is another producer (who still can't proceed, the queue is
full-ish for it) while the consumer that could have taken the item stays asleep.
That is a *lost wakeup*: a usable signal was delivered to a thread that couldn't
use it, and the thread that needed it slept on. The robust fixes:

  - Use TWO cvs (not_full_, not_empty_), so a push only ever wakes consumers and
    a pop only ever wakes producers. Then `notify_one` per side is correct and
    cheap: each signal targets a thread that can actually make progress.
  - For the one-time broadcast events (close()), use `notify_all` -- you truly
    must wake everyone so they all observe `closed_` and exit.

Why not just `notify_all` everywhere to be safe? It works, but it causes the
*thundering herd*: 200 blocked threads all wake, all contend for the one mutex,
199 re-check the predicate, fail, and go back to sleep -- O(N) wasted wakeups per
push. With two cvs + notify_one you wake exactly one useful thread per item.
Reserve notify_all for state changes that genuinely affect all waiters (close).

What you will be able to do after this lesson:
    - Build one bounded queue serving M producers and N consumers correctly.
    - Implement graceful shutdown with a close() flag and drain-then-exit.
    - Explain poison-pill vs close() and when each is appropriate.
    - Justify notify_one vs notify_all and name the lost-wakeup and thundering-
      herd hazards.

Interview checkpoints:
    - "Multiple producers and consumers on one bounded queue: notify_one or
       notify_all on push? Prove your choice can't lose a wakeup." (HRT)
    - "How do you signal end-of-stream to N consumers? Poison pill vs close()?"
       (Two Sigma)
    - "200 threads wait on a cv and you notify_all -- explain the thundering herd
       and lost-wakeup hazard and how you'd bound wakeups." (Virtu)
*/

namespace curriculum {

// A bounded MPMC queue with graceful shutdown.
//
// Shared state (all guarded by mutex_):
//   q_       : FIFO of items.  invariant: q_.size() <= capacity_.
//   closed_  : once true, no more push() succeeds; pop() drains then returns
//              nullopt. Monotonic: only ever flips false -> true.
// Condition variables (wakeup bells, carry no data):
//   not_full_  : predicate (size < capacity) OR closed_. Producers wait here.
//   not_empty_ : predicate (size > 0)        OR closed_. Consumers wait here.
// Both predicates also fire on closed_ so shutdown can wake every blocked thread.
template <class T>
class BoundedBlockingQueue {
public:
    explicit BoundedBlockingQueue(std::size_t capacity) : capacity_(capacity) {}

    // Returns true if the item was enqueued, false if the queue is closed.
    bool push(T value) {
        std::unique_lock<std::mutex> lock(mutex_);
        not_full_.wait(lock, [this] { return q_.size() < capacity_ || closed_; });
        if (closed_) return false;                 // reject: no new work after close
        q_.push(std::move(value));
        lock.unlock();
        not_empty_.notify_one();                   // wake ONE consumer: an item exists
        return true;
    }

    // Returns the next item, or nullopt if the queue is closed AND drained.
    // Consumers loop:  while (auto v = q.pop()) { use(*v); }
    std::optional<T> pop() {
        std::unique_lock<std::mutex> lock(mutex_);
        not_empty_.wait(lock, [this] { return !q_.empty() || closed_; });
        if (q_.empty()) return std::nullopt;       // closed_ && empty -> end of stream
        T value = std::move(q_.front());
        q_.pop();
        lock.unlock();
        not_full_.notify_one();                    // wake ONE producer: a slot opened
        return value;
    }

    // Idempotent. Flip the flag under the lock, then broadcast on BOTH cvs so
    // every blocked producer and consumer wakes, re-tests, and exits/drains.
    void close() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            closed_ = true;
        }
        not_full_.notify_all();
        not_empty_.notify_all();
    }

private:
    const std::size_t capacity_;
    std::queue<T> q_;
    bool closed_ = false;
    std::mutex mutex_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
};

// --- Demo 1: MPMC correctness + graceful shutdown, no lost/dup items ---------
// M producers each push a disjoint block of integers; N consumers drain until
// close() + empty. We check TWO things: the total count consumed equals the
// total produced, and the sum consumed equals the sum produced. Equal count +
// equal sum over distinct values means every item was delivered exactly once.
void demo_mpmc_shutdown() {
    std::cout << "Demo 1: 4 producers + 3 consumers, close() shutdown, verify\n";
    constexpr int kProducers = 4;
    constexpr int kConsumers = 3;
    constexpr int kPerProducer = 5000;
    BoundedBlockingQueue<long long> q(16);

    // Producers push values id*kPerProducer + i, all distinct across producers.
    std::vector<std::thread> producers;
    for (int p = 0; p < kProducers; ++p) {
        producers.emplace_back([&q, p] {
            for (int i = 0; i < kPerProducer; ++i) {
                long long v = static_cast<long long>(p) * kPerProducer + i;
                q.push(v);
            }
        });
    }

    // Each consumer accumulates its own count and sum (no shared counter =>
    // no contention beyond the queue). We merge after joining.
    std::vector<long long> counts(kConsumers, 0);
    std::vector<long long> sums(kConsumers, 0);
    std::vector<std::thread> consumers;
    for (int c = 0; c < kConsumers; ++c) {
        consumers.emplace_back([&q, &counts, &sums, c] {
            while (auto v = q.pop()) {       // nullopt => closed and drained
                counts[c] += 1;
                sums[c]   += *v;
            }
        });
    }

    for (auto& t : producers) t.join();      // all work has been enqueued...
    q.close();                               // ...so tell consumers to drain+exit
    for (auto& t : consumers) t.join();

    long long total_count = 0, total_sum = 0;
    for (int c = 0; c < kConsumers; ++c) { total_count += counts[c]; total_sum += sums[c]; }

    const long long n = static_cast<long long>(kProducers) * kPerProducer;
    const long long expected_sum = n * (n - 1) / 2;  // 0+1+...+(n-1)
    std::cout << "  consumed count=" << total_count << " (expected " << n << ")\n";
    std::cout << "  consumed sum=" << total_sum << " (expected " << expected_sum << ") -> "
              << (total_count == n && total_sum == expected_sum
                      ? "OK, each item delivered exactly once\n"
                      : "MISMATCH\n");
    std::cout << "  per-consumer counts:";
    for (int c = 0; c < kConsumers; ++c) std::cout << ' ' << counts[c];
    std::cout << "  (work was shared, none idle-starved)\n";
}

// --- Demo 2: push after close() is rejected, not silently dropped ------------
// A closed queue must refuse new work so a producer learns the pipeline is gone
// (push returns false) rather than blocking forever or losing the item quietly.
void demo_push_after_close() {
    std::cout << "Demo 2: push() after close() returns false (rejected cleanly)\n";
    BoundedBlockingQueue<int> q(4);
    bool ok_before = q.push(1);
    q.close();
    bool ok_after = q.push(2);
    // Drain what made it in.
    int drained = 0;
    while (auto v = q.pop()) { (void)v; ++drained; }
    std::cout << "  push before close=" << std::boolalpha << ok_before
              << ", push after close=" << ok_after
              << ", drained=" << drained << " -> "
              << (ok_before && !ok_after && drained == 1 ? "OK\n" : "WRONG\n");
}

// --- Demo 3: notify_one vs notify_all, the reasoning ------------------------
void demo_notify_choice() {
    std::cout << "Demo 3: notify_one vs notify_all -- when each is correct\n";
    std::cout <<
        "  TWO cvs + notify_one (our push/pop): a push signals not_empty_, which\n"
        "  ONLY consumers wait on, so the one thread woken can always take the\n"
        "  item. No wakeup is wasted, no herd. This is the fast, correct default.\n"
        "\n"
        "  ONE shared cv + notify_one: a push might wake another *producer*, who\n"
        "  can't use the item and sleeps again, while the consumer that needed it\n"
        "  stays blocked -> LOST WAKEUP / stall. If you are forced to share one\n"
        "  cv, you MUST notify_all, accepting the cost.\n"
        "\n"
        "  notify_all everywhere: always correct but O(N) wakeups per item --\n"
        "  200 threads wake, 199 re-check, fail, and sleep again: the THUNDERING\n"
        "  HERD. Reserve notify_all for one-shot state changes like close(),\n"
        "  where every waiter genuinely must observe the new state and exit.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 9: Producer-Consumer at Scale (MPMC + Graceful Shutdown)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_mpmc_shutdown();
    std::cout << '\n';
    curriculum::demo_push_after_close();
    std::cout << '\n';
    curriculum::demo_notify_choice();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. MPMC = many producers + many consumers on one bounded queue. Same\n"
        "     mutex + two cvs as Day 8, plus a shutdown protocol.\n"
        "  2. Graceful shutdown: a close() flag under the lock + notify_all on\n"
        "     BOTH cvs. pop() returns nullopt only when closed AND drained, so\n"
        "     in-flight items are consumed before anyone exits.\n"
        "  3. close() beats poison pills: O(1), no head count, can't be lost or\n"
        "     double-counted. Poison pills need one sentinel per consumer.\n"
        "  4. Two cvs + notify_one is the correct fast default: a push only wakes\n"
        "     a consumer, a pop only wakes a producer, so no wakeup is wasted.\n"
        "  5. One shared cv forces notify_all or you risk a LOST WAKEUP (the\n"
        "     woken thread can't use the signal). notify_all on a big waiter set\n"
        "     causes the THUNDERING HERD: O(N) wakeups, 1 useful.\n"
        "  6. Reserve notify_all for one-shot broadcasts (close) that every\n"
        "     waiter must observe.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — wait_for/wait_until and
//   handling notify_all with multiple waiting consumers
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Rainer Grimm: "Be Aware of the Traps of Condition Variables" —
//   lost wakeups, the two-CV bounded buffer, and spurious wakeups
//   https://www.modernescpp.com/index.php/c-core-guidelines-be-aware-of-the-traps-of-condition-variables/
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 —
//   refining the thread-safe queue: full/empty signalling and shutdown
// =============================================================================

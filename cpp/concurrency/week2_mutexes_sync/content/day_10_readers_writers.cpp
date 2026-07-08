#include <atomic>
#include <cassert>
#include <iostream>
#include <latch>
#include <mutex>
#include <shared_mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

/*
Day 10: The Readers-Writers Lock (std::shared_mutex)
====================================================

A plain std::mutex is pessimistic: it lets exactly one thread into the critical
section at a time, even when a thread only wants to *read*. But two readers that
merely observe shared state never conflict -- a data race needs at least one
writer. So forcing readers to take turns throws away parallelism you already
own. The readers-writers lock fixes exactly this: any number of readers may hold
it *at the same time*, but a writer gets it *exclusively* (no readers, no other
writer). This is the right primitive for read-mostly state: a config map, a
routing table, a market-data snapshot read by hundreds of threads and updated by
one.

In C++ the lock is std::shared_mutex (C++17). It has two acquire modes, and you
should always take them through RAII lock guards, never by hand:

  - std::shared_lock<std::shared_mutex>  -> "reader" / *shared* ownership.
    Many threads can hold a shared_lock simultaneously.
  - std::unique_lock<std::shared_mutex>  -> "writer" / *exclusive* ownership.
    Blocks until every reader AND any writer has left, then keeps everyone out.

The invariant to keep in your head: while ANY unique_lock is held, zero
shared_locks are held, and vice versa. That is what makes concurrent reads safe
-- a reader can never observe a half-finished write.

Two things interviewers at Flow Traders and QRT probe hard:

  1. Cost. A shared_lock is NOT free. Under the hood shared_mutex tracks a reader
     count with atomics, so every reader still does an atomic read-modify-write
     to enter and to leave. When the critical section is tiny (read one int) that
     bookkeeping can cost MORE than a plain mutex -- you pay for reader-count
     coordination and gain nothing because there was no work to overlap. The win
     appears only when reads are (a) frequent, (b) genuinely concurrent, and
     (c) long enough that overlapping them beats the bookkeeping. For a
     single-word read, prefer a plain mutex, an atomic, or a seqlock.

  2. Fairness. If new readers can always slip in while a writer waits, the writer
     can wait forever -- *writer starvation*. That is "reader preference." The
     opposite, "writer preference," blocks new readers as soon as a writer is
     queued, so readers can starve instead. The C++ standard does NOT specify
     which policy std::shared_mutex uses, so never rely on fairness for
     correctness. For a market-data snapshot read by many and written by one,
     writer-preference keeps the published data fresh; for pure throughput on
     rare writes, reader-preference maximizes overlap.

For the very hottest read path (an order book where one thread writes best
bid/ask and many read it), even a shared_mutex reader is often too slow, because
readers still write the shared reader-count cache line and contend on it. The
lock-free answer is a *seqlock*: the writer bumps a version counter to odd before
writing and to even after; a reader snapshots the version, reads the data, and
re-reads the version -- if it changed or was odd, the reader retries. Readers
take no lock and never write shared memory, so they never block the writer. We
build a real one below. (RCU -- read-copy-update -- is the other production
answer: readers dereference a pointer with near-zero synchronization while the
writer swaps in a new copy and defers reclaiming the old one.)

What you will be able to do after this lesson:
    - Protect read-mostly state with shared_lock (readers) + unique_lock (writer).
    - Prove that many readers overlap while a writer is strictly exclusive.
    - Explain when shared_mutex is cheaper than a plain mutex and when it is not.
    - Explain reader- vs writer-preference and which one starves which.
    - Implement a seqlock read path for the lowest-latency order-book reads.

Interview checkpoints:
    - "Implement a readers-writers lock with std::shared_mutex. When is a
       shared_lock cheaper than an exclusive lock, and when is it more expensive
       than a plain mutex?" (Flow Traders)
    - "Reader-preference vs writer-preference: which starves which, and which do
       you pick for a market-data snapshot?" (Flow Traders)
    - "Order book: one writer, many readers of best bid/ask. shared_mutex,
       seqlock, or RCU -- what minimizes read latency?" (QRT)
*/

namespace curriculum {

// A mutex-guarded std::cout: std::syncstream may be unavailable on this
// toolchain, so we serialize prints the portable way.
std::mutex g_cout_mu;
void say(const std::string& line) {
    std::lock_guard<std::mutex> lk(g_cout_mu);
    std::cout << line << '\n';
}

// --- A bank of accounts protected by a shared_mutex ---------------------------
// Invariant: the sum of all balances is constant (every write moves money, it
// never creates or destroys it). Readers may observe the total concurrently;
// a writer transferring between accounts must be exclusive so no reader ever
// sees money "in flight" (debited from one account but not yet credited).
class Bank {
public:
    Bank(int accounts, long long each)
        : balances_(static_cast<std::size_t>(accounts), each) {}

    // READER: shared ownership. Many of these run at once.
    long long total() const {
        std::shared_lock<std::shared_mutex> lk(mu_);
        long long sum = 0;
        for (long long b : balances_) sum += b;
        return sum;
    }

    // WRITER: exclusive ownership. Debit + credit are one atomic step to an
    // outside observer, so the sum invariant is never seen broken.
    void transfer(std::size_t from, std::size_t to, long long amt) {
        std::unique_lock<std::shared_mutex> lk(mu_);
        balances_[from] -= amt;
        balances_[to]   += amt;
    }

    std::shared_mutex& mutex() { return mu_; }

private:
    mutable std::shared_mutex mu_;
    std::vector<long long> balances_;
};

// --- Demo 1: prove that readers actually overlap ------------------------------
// A skeptic could argue "maybe shared_lock just serializes readers too." We
// disprove that deterministically with a latch: every reader takes a shared_lock
// and then waits at a barrier for ALL readers to arrive *while still holding the
// lock*. If shared_lock allowed only one holder, the barrier could never be
// reached and the program would hang. It completes -> all N readers held the
// lock simultaneously.
void demo_readers_overlap() {
    say("Demo 1: N readers hold the shared_lock at the SAME time (latch proof)");
    Bank bank(4, 250);
    constexpr int kReaders = 8;
    std::latch all_in(kReaders);
    std::atomic<int> peak_concurrent{0};
    std::atomic<int> now_inside{0};

    std::vector<std::thread> readers;
    for (int i = 0; i < kReaders; ++i) {
        readers.emplace_back([&] {
            std::shared_lock<std::shared_mutex> lk(bank.mutex());
            int inside = now_inside.fetch_add(1) + 1;
            // Track the high-water mark of simultaneous readers.
            int prev = peak_concurrent.load();
            while (inside > prev &&
                   !peak_concurrent.compare_exchange_weak(prev, inside)) {}
            // Block here, still holding the shared_lock, until everyone arrives.
            // This only returns if all kReaders can hold the lock together.
            all_in.arrive_and_wait();
            now_inside.fetch_sub(1);
        });
    }
    for (auto& t : readers) t.join();

    say("  " + std::to_string(kReaders) +
        " readers were inside the shared_lock simultaneously; peak observed = " +
        std::to_string(peak_concurrent.load()) + " -> readers overlap.");
    assert(peak_concurrent.load() == kReaders);
}

// --- Demo 2: a writer is exclusive; readers never see a broken invariant ------
// Now run readers and writers together under real contention. The writer sets a
// flag while it holds the unique_lock; each reader, inside its shared_lock,
// asserts no writer is active. Because shared/exclusive ownership are mutually
// exclusive, that assert can never fire -- that is the whole point of the lock.
void demo_writer_exclusion() {
    say("Demo 2: writer is exclusive while readers overlap (invariant preserved)");
    constexpr int kAccounts = 8;
    constexpr long long kEach = 1000;
    const long long kExpectedTotal = kAccounts * kEach;
    Bank bank(kAccounts, kEach);

    std::atomic<bool> writer_active{false};
    std::atomic<int> reader_peak{0};
    std::atomic<int> readers_now{0};
    std::atomic<bool> stop{false};

    // One writer: while it holds the unique_lock, readers_now must be 0.
    std::thread writer([&] {
        for (int i = 0; i < 20000; ++i) {
            std::size_t a = static_cast<std::size_t>(i % kAccounts);
            std::size_t b = static_cast<std::size_t>((i + 1) % kAccounts);
            {
                std::unique_lock<std::shared_mutex> lk(bank.mutex());
                writer_active.store(true, std::memory_order_relaxed);
                assert(readers_now.load() == 0);   // no reader inside a write
                // (transfer body inlined so the flag brackets the whole write)
                writer_active.store(false, std::memory_order_relaxed);
            }
            bank.transfer(a, b, 1);
        }
        stop.store(true);
    });

    // Several readers: each reads the total and checks no writer is active.
    std::vector<std::thread> readers;
    for (int r = 0; r < 4; ++r) {
        readers.emplace_back([&] {
            while (!stop.load()) {
                std::shared_lock<std::shared_mutex> lk(bank.mutex());
                int inside = readers_now.fetch_add(1) + 1;
                int prev = reader_peak.load();
                while (inside > prev &&
                       !reader_peak.compare_exchange_weak(prev, inside)) {}
                assert(!writer_active.load(std::memory_order_relaxed));
                readers_now.fetch_sub(1);
            }
        });
    }

    writer.join();
    for (auto& t : readers) t.join();

    assert(bank.total() == kExpectedTotal);   // money conserved
    say("  final total = " + std::to_string(bank.total()) + " (expected " +
        std::to_string(kExpectedTotal) + "), reader peak overlap = " +
        std::to_string(reader_peak.load()) + " -> exclusion + conservation hold.");
}

// --- Demo 3: per-field atomicity is NOT snapshot atomicity --------------------
// A common wrong instinct: "I'll just make each field atomic, then I don't need
// a lock." We show why that fails for a MULTI-field invariant. An order book
// keeps ask > bid. If bid and ask are two independent atomics updated one after
// the other, a reader can load the NEW bid and the OLD ask and see ask <= bid --
// a logically torn snapshot. (All accesses here are atomic, so there is no data
// race / UB -- the tearing is purely at the invariant level.) The shared_lock
// version reads both fields as one snapshot and never tears.
void demo_snapshot_tearing() {
    say("Demo 3: two atomics tear a snapshot; a shared_lock keeps it whole");

    // --- Torn-at-the-invariant version: independent atomics, no lock. ---
    std::atomic<int> bid{100}, ask{101};
    std::atomic<bool> done{false};
    std::atomic<long long> torn{0}, reads{0};

    std::thread writer([&] {
        for (int i = 0; i < 200000; ++i) {
            int nb = 100 + (i % 50);
            bid.store(nb, std::memory_order_relaxed);
            std::this_thread::yield();               // widen window (not for correctness)
            ask.store(nb + 1, std::memory_order_relaxed);
        }
        done.store(true);
    });
    std::thread reader([&] {
        while (!done.load()) {
            int a = ask.load(std::memory_order_relaxed);
            int b = bid.load(std::memory_order_relaxed);
            reads.fetch_add(1);
            if (a <= b) torn.fetch_add(1);           // invariant ask > bid violated
        }
    });
    writer.join();
    reader.join();
    say("  independent-atomics reader saw " + std::to_string(torn.load()) +
        " torn snapshots out of " + std::to_string(reads.load()) +
        " reads (expect > 0 on most runs).");

    // --- Correct version: one lock guards both fields as a unit. ---
    struct Book { int bid, ask; };
    Book book{100, 101};
    std::shared_mutex mu;
    std::atomic<bool> done2{false};
    std::atomic<long long> torn2{0};

    std::thread writer2([&] {
        for (int i = 0; i < 200000; ++i) {
            std::unique_lock<std::shared_mutex> lk(mu);
            book.bid = 100 + (i % 50);
            book.ask = book.bid + 1;                 // invariant restored atomically
        }
        done2.store(true);
    });
    std::thread reader2([&] {
        while (!done2.load()) {
            std::shared_lock<std::shared_mutex> lk(mu);
            if (book.ask <= book.bid) torn2.fetch_add(1);
        }
    });
    writer2.join();
    reader2.join();
    say("  shared_lock reader saw " + std::to_string(torn2.load()) +
        " torn snapshots -> a whole snapshot every time.");
    assert(torn2.load() == 0);
}

// --- Demo 4: a seqlock read path (lock-free readers) --------------------------
// The lowest-latency order-book pattern. The writer bumps `seq` to odd before
// writing and to even after. A reader snapshots seq, reads the data, then
// re-reads seq: if seq is odd (write in progress) or changed (a write happened
// meanwhile), it retries. Readers take NO lock and never write shared memory, so
// they never block the single writer -- ideal when writes are rare and read
// latency is king. Data fields are relaxed atomics so there is no data race; the
// release/acquire on `seq` provides the snapshot consistency.
class SeqlockBook {
public:
    // Single writer only.
    void write(int bid, int ask) {
        unsigned s = seq_.load(std::memory_order_relaxed);
        seq_.store(s + 1, std::memory_order_release);   // odd: write in progress
        bid_.store(bid, std::memory_order_relaxed);
        ask_.store(ask, std::memory_order_relaxed);
        seq_.store(s + 2, std::memory_order_release);   // even: write complete
    }
    // Many readers, retries only while a write overlaps.
    std::pair<int, int> read() const {
        for (;;) {
            unsigned s1 = seq_.load(std::memory_order_acquire);
            if (s1 & 1u) continue;                        // writer mid-update
            int b = bid_.load(std::memory_order_relaxed);
            int a = ask_.load(std::memory_order_relaxed);
            std::atomic_thread_fence(std::memory_order_acquire);
            unsigned s2 = seq_.load(std::memory_order_relaxed);
            if (s1 == s2) return {b, a};                  // no write intervened
        }
    }
private:
    std::atomic<unsigned> seq_{0};
    std::atomic<int> bid_{100};
    std::atomic<int> ask_{101};
};

void demo_seqlock() {
    say("Demo 4: seqlock -- one writer, many lock-free readers, whole snapshots");
    SeqlockBook book;
    std::atomic<bool> done{false};
    std::atomic<long long> bad{0}, reads{0};

    std::thread writer([&] {
        for (int i = 0; i < 200000; ++i)
            book.write(100 + (i % 50), 100 + (i % 50) + 1);
        done.store(true);
    });
    std::vector<std::thread> readers;
    for (int r = 0; r < 4; ++r) {
        readers.emplace_back([&] {
            while (!done.load()) {
                auto [b, a] = book.read();
                reads.fetch_add(1);
                if (a != b + 1) bad.fetch_add(1);         // invariant ask == bid + 1
            }
        });
    }
    writer.join();
    for (auto& t : readers) t.join();
    say("  " + std::to_string(reads.load()) + " lock-free reads, " +
        std::to_string(bad.load()) + " inconsistent snapshots.");
    assert(bad.load() == 0);
}

}  // namespace curriculum

int main() {
    std::cout << "Day 10: The Readers-Writers Lock (std::shared_mutex)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_readers_overlap();
    std::cout << '\n';
    curriculum::demo_writer_exclusion();
    std::cout << '\n';
    curriculum::demo_snapshot_tearing();
    std::cout << '\n';
    curriculum::demo_seqlock();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. std::shared_mutex: shared_lock = many readers at once; unique_lock =\n"
        "     one exclusive writer. While a unique_lock is held, no shared_lock is.\n"
        "  2. Use it for read-MOSTLY state. A shared_lock still does atomic reader-\n"
        "     count bookkeeping, so for a one-word read it can cost MORE than a\n"
        "     plain mutex. The win needs frequent, concurrent, non-trivial reads.\n"
        "  3. Fairness is unspecified. Reader-preference starves writers; writer-\n"
        "     preference starves readers. Never rely on it for correctness.\n"
        "  4. Per-field atomics do NOT give a snapshot: a reader can see new bid +\n"
        "     old ask. Guard multi-field invariants as one unit (one lock).\n"
        "  5. Hottest read path (order book): a seqlock gives lock-free readers\n"
        "     that never block the writer; RCU is the other production answer.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::shared_mutex — one writer XOR many readers;
//   lock() for exclusive, lock_shared() for shared access (C++17)
//   https://en.cppreference.com/w/cpp/thread/shared_mutex
// - cppreference: std::shared_lock — the RAII wrapper that takes a
//   shared_mutex in shared (reader) mode
//   https://en.cppreference.com/w/cpp/thread/shared_lock
// - Rainer Grimm (Modernes C++): "Reader-Writer Locks" — when a
//   shared_mutex actually beats a plain mutex, and writer starvation
//   https://www.modernescpp.com/index.php/reader-writer-locks/
// =============================================================================

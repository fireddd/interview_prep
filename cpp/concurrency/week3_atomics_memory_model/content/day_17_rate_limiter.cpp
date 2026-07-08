#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Day 17: Rate Limiter (Token Bucket vs Sliding Window)
=====================================================

A *rate limiter* answers one question under concurrency: "May this request
proceed right now, or have we already served too many recently?" It is the
throttle in front of an API, a login endpoint, an order-entry gateway, or any
shared resource you must protect from being hammered. In an HFT/systems context
it is also how you honor an exchange's message-per-second quota without getting
your session throttled or killed.

The core difficulty is that "how many recently" is *shared mutable state* read
and written by many threads at once. Get the synchronization wrong and you
either (a) admit far more than the limit (a race in the accounting) or (b)
corrupt the state entirely. This lesson builds two classic limiters and makes
the cap *visible* by hammering them from 8 threads and printing the grant count.

  * TOKEN BUCKET. Imagine a bucket that holds up to `capacity` tokens. Every
    request must remove one token to proceed; if the bucket is empty, the
    request is denied. Tokens drip back in at `refill_per_sec`. Because a full
    bucket can be spent all at once, the token bucket permits a *burst* up to
    `capacity`, but over any long stretch it bounds the AVERAGE rate to the
    refill rate. This is the most common production limiter (bursts are usually
    fine; sustained overload is not).

  * SLIDING WINDOW. Keep the timestamps of the last N grants. On each request,
    throw away every timestamp older than `window`, then admit only if fewer
    than `limit` remain. This bounds the count within ANY window of that width
    -- it is stricter than a token bucket because it never lets a burst exceed
    `limit` per window. The cost is memory: one timestamp per in-window grant.

WHY A LONE ATOMIC IS NOT ENOUGH (the crux of the interview):
    You might reach for `tokens.fetch_sub(1)` -- a single atomic read-modify-
    write, no mutex. That works ONLY if tokens never come back. But the token
    bucket must REFILL based on elapsed time, and the refill step is a *compound
    invariant*: it reads BOTH the token count AND the last-refill timestamp,
    computes how many tokens elapsed_time earned, then writes BOTH back together
    (new token count, new timestamp). Two values must move atomically as a pair.
    A lone `std::atomic<int> tokens` cannot do that: another thread can refill
    against the same timestamp between your read and your write, minting tokens
    twice ("double refill") and blowing the cap. The pair {tokens, timestamp}
    needs either a mutex around the whole read-compute-write, or a CAS loop over
    a single packed atomic word holding both. We use a mutex here -- it is the
    correct, readable default; the packed-CAS trick is a documented micro-opt.

  * LEAKY BUCKET vs TOKEN BUCKET (prose, since interviewers ask to compare):
    A *leaky bucket* models requests as water poured into a bucket with a hole:
    it drains (is served) at a CONSTANT output rate no matter how bursty the
    input, smoothing traffic to a steady stream (excess overflows / is dropped).
    A *token bucket* instead lets tokens ACCUMULATE up to capacity while idle, so
    it permits a burst and only then falls back to the average rate. Rule of
    thumb: leaky bucket = shape to a constant rate (good for smoothing egress);
    token bucket = bound the average but tolerate bursts (good for API quotas).

What you will be able to do after this lesson:
    - Implement a thread-safe token-bucket limiter with time-based refill.
    - Explain precisely why the refill cannot be a lone atomic fetch_sub.
    - Implement a thread-safe sliding-window limiter over a deque of timestamps.
    - State the burst/average trade-off between the two, and vs a leaky bucket.

Interview checkpoints:
    - "Why does token-bucket refill need a mutex (or CAS), not just an atomic?"
    - "Token bucket vs leaky bucket vs sliding window -- when each?"
    - "What invariant does the mutex protect in your limiter?"
    - "Your limiter admits 2x the limit under load -- where is the race?"
*/


namespace curriculum {

using Clock = std::chrono::steady_clock;   // monotonic: never jumps backward,
                                           // unlike system_clock (wall time).
using Seconds = std::chrono::duration<double>;

// --- Token bucket -----------------------------------------------------------
// Invariant protected by mu_: the PAIR {tokens_, last_refill_} is always
// mutually consistent -- tokens_ reflects exactly the tokens earned up to
// last_refill_ (clamped to capacity_). Any thread that wants to spend a token
// must first bring that pair up to "now", then decide. Because refill reads and
// writes both fields together, the whole read-compute-write runs under one lock.
class TokenBucket {
public:
    TokenBucket(double capacity, double refill_per_sec)
        : capacity_(capacity),
          refill_per_sec_(refill_per_sec),
          tokens_(capacity),                 // start full: a fresh bucket may burst
          last_refill_(Clock::now()) {}

    // Returns true and consumes one token if available; false otherwise.
    bool try_acquire() {
        std::scoped_lock lock(mu_);          // RAII: unlocks on every exit path.
        refill_locked();                     // bring {tokens_, last_refill_} to now.
        if (tokens_ >= 1.0) {
            tokens_ -= 1.0;
            return true;
        }
        return false;
    }

private:
    // MUST be called with mu_ held. This is the compound read-modify-write that a
    // lone atomic cannot express: it consumes both tokens_ AND last_refill_ and
    // republishes both as a consistent pair.
    void refill_locked() {
        const auto now = Clock::now();
        const double elapsed = Seconds(now - last_refill_).count();
        tokens_ = std::min(capacity_, tokens_ + elapsed * refill_per_sec_);
        last_refill_ = now;
    }

    const double capacity_;
    const double refill_per_sec_;
    double tokens_;
    Clock::time_point last_refill_;
    std::mutex mu_;
};

// --- Sliding window ---------------------------------------------------------
// Invariant protected by mu_: grants_ holds the timestamps of exactly the
// admitted requests whose time is within [now - window_, now]. On each call we
// evict the stale front, then admit iff the surviving count < limit_.
class SlidingWindow {
public:
    SlidingWindow(std::size_t limit, Seconds window)
        : limit_(limit), window_(window) {}

    bool try_acquire() {
        const auto now = Clock::now();
        std::scoped_lock lock(mu_);
        // Evict timestamps that have aged out of the window (deque is ordered
        // oldest-front, so we pop from the front until the front is fresh).
        while (!grants_.empty() && (now - grants_.front()) > window_) {
            grants_.pop_front();
        }
        if (grants_.size() < limit_) {
            grants_.push_back(now);          // record this grant.
            return true;
        }
        return false;                        // window is full -> deny.
    }

private:
    const std::size_t limit_;
    const Seconds window_;
    std::deque<Clock::time_point> grants_;
    std::mutex mu_;
};

// --- Shared load harness ----------------------------------------------------
// Spawn `threads` callers that hammer try_acquire() in a tight loop until a
// fixed wall-clock deadline, and total the grants. Returns the grant count.
template <class Limiter>
long hammer(Limiter& lim, int threads, std::chrono::milliseconds duration) {
    std::vector<long> per_thread(static_cast<std::size_t>(threads), 0);
    std::vector<std::thread> workers;
    const auto deadline = Clock::now() + duration;
    for (int t = 0; t < threads; ++t) {
        workers.emplace_back([&, t] {
            long granted = 0;
            while (Clock::now() < deadline) {
                if (lim.try_acquire()) ++granted;
            }
            per_thread[static_cast<std::size_t>(t)] = granted;
        });
    }
    for (auto& w : workers) w.join();
    long total = 0;
    for (long g : per_thread) total += g;
    return total;
}

// --- Demo 1: token bucket caps the AVERAGE rate but allows an initial burst --
void demo_token_bucket() {
    std::cout << "Demo 1: token bucket under 8 concurrent callers\n";
    constexpr double kCapacity = 50.0;       // burst budget: up to 50 at once.
    constexpr double kRefill   = 100.0;      // then 100 tokens/sec sustained.
    constexpr auto   kRun      = std::chrono::milliseconds(120);

    TokenBucket bucket(kCapacity, kRefill);
    const long granted = hammer(bucket, 8, kRun);

    // Upper bound on grants = initial full bucket + tokens minted over the run.
    // We add a small slack (a few tokens) because the run may last marginally
    // longer than kRun while threads observe the deadline. Assert the CAP holds.
    const double elapsed_s = std::chrono::duration<double>(kRun).count();
    const long cap = static_cast<long>(kCapacity + kRefill * elapsed_s) + 5;
    std::cout << "  granted=" << granted << "  cap(capacity+refill*elapsed)~="
              << cap << "  -> " << (granted <= cap ? "OK, bounded\n"
                                                   : "OVER CAP (bug!)\n");
    std::cout << "  note: without the mutex, concurrent double-refills would let\n"
                 "        grants blow past this cap.\n";
    if (granted > cap) {
        std::cerr << "  ASSERT FAILED: token bucket exceeded its cap\n";
        std::abort();
    }
}

// --- Demo 2: sliding window caps grants per window (no burst beyond limit) ----
void demo_sliding_window() {
    std::cout << "Demo 2: sliding window under 8 concurrent callers\n";
    constexpr std::size_t kLimit = 20;                        // 20 per window ...
    const auto            kWindow = std::chrono::milliseconds(30);  // ... of 30ms.
    constexpr auto        kRun    = std::chrono::milliseconds(120);

    SlidingWindow window(kLimit, std::chrono::duration_cast<Seconds>(kWindow));
    const long granted = hammer(window, 8, kRun);

    // Over kRun there are ~ceil(kRun/kWindow) windows, each admitting <= kLimit.
    // +1 window of slack for the partially-open window at the boundaries.
    const long windows = (kRun.count() + kWindow.count() - 1) / kWindow.count();
    const long cap = static_cast<long>(kLimit) * (windows + 1);
    std::cout << "  granted=" << granted << "  cap(limit*windows)~=" << cap
              << "  -> " << (granted <= cap ? "OK, bounded\n"
                                            : "OVER CAP (bug!)\n");
    std::cout << "  sliding window is STRICTER: it never admits a burst larger\n"
                 "        than " << kLimit << " within any " << kWindow.count()
              << "ms span, whereas the token bucket allowed a "
              << "one-time burst.\n";
    if (granted > cap) {
        std::cerr << "  ASSERT FAILED: sliding window exceeded its cap\n";
        std::abort();
    }
}

// --- Demo 3: WHY a lone atomic fetch_sub is wrong for a refilling bucket ------
// We narrate the broken interleaving rather than run undefined behavior. Two
// threads both refill against the SAME stale timestamp -> tokens minted twice.
void demo_why_not_atomic() {
    std::cout << "Demo 3: why 'atomic<int> tokens; tokens.fetch_sub(1)' is wrong\n";
    std::cout <<
        "  The refill step is a compound read-modify-write of TWO values:\n"
        "      elapsed     = now - last_refill      (reads timestamp)\n"
        "      tokens      = min(cap, tokens + elapsed*rate)  (reads+writes count)\n"
        "      last_refill = now                    (writes timestamp)\n"
        "  A lone atomic<int> tokens protects only the COUNT, not the pair.\n"
        "  Broken interleaving with no lock:\n"
        "      T1: reads last_refill = t0, computes +N tokens for elapsed\n"
        "      T2: reads last_refill = t0 (still!), computes +N tokens too\n"
        "      T1: writes tokens += N, last_refill = now\n"
        "      T2: writes tokens += N again  <-- DOUBLE REFILL, cap exceeded\n"
        "  Fixes: (a) a mutex around the whole read-compute-write (what we do),\n"
        "         or (b) pack {tokens,timestamp} into one 64-bit atomic and CAS\n"
        "            the pair in a retry loop so both move together atomically.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 17: Rate Limiter (Token Bucket vs Sliding Window)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_token_bucket();
    std::cout << '\n';
    curriculum::demo_sliding_window();
    std::cout << '\n';
    curriculum::demo_why_not_atomic();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A rate limiter guards shared mutable state (recent-request count)\n"
        "     read/written by many threads -- it needs real synchronization.\n"
        "  2. Token bucket: capacity + refill/sec. Refill is time-based:\n"
        "     tokens = min(cap, tokens + elapsed*rate). Bounds AVERAGE rate,\n"
        "     allows a burst up to capacity.\n"
        "  3. The refill is a compound {tokens, timestamp} read-modify-write, so\n"
        "     a lone atomic fetch_sub is UNSAFE (double-refill race). Use a mutex\n"
        "     around the pair, or CAS a packed 64-bit {count,ts} word.\n"
        "  4. Sliding window: deque of recent grant timestamps; evict stale, admit\n"
        "     iff size < limit. Bounds count in ANY window -- stricter, no burst.\n"
        "  5. Leaky bucket smooths to a CONSTANT output rate; token bucket bounds\n"
        "     the AVERAGE while permitting bursts. Pick by whether bursts are ok.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::mutex -- the lock that must guard the bucket's token
//   count / the sliding window's timestamp deque against concurrent requests
//   https://en.cppreference.com/w/cpp/thread/mutex
// - cppreference: std::chrono::steady_clock -- why a rate limiter must measure
//   elapsed time with a MONOTONIC clock, never the wall clock (system_clock)
//   https://en.cppreference.com/w/cpp/chrono/steady_clock
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.3 -- protecting
//   shared mutable state (the counters/deque here) correctly with mutexes.
// =============================================================================

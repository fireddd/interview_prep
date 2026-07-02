#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <deque>
#include <stdexcept>

/*
Exercise -- Day 17: Rate Limiter (Token Bucket + Sliding Window)
================================================================

Problem: implement two thread-safe rate limiters. Here we test the CORE LOGIC
single-threaded and deterministically by injecting a FAKE clock (advance_time),
so there are no real sleeps and no flakiness. (The mutex that makes them
thread-safe in production is orthogonal to the logic you implement here; add it
around the same read-compute-write once the logic is correct -- see the
solution.)

  1. TokenBucket(capacity, refill_per_sec): starts FULL (capacity tokens).
     - refill(): bring the bucket up to virtual "now". The number of tokens
       earned since last_refill_ is elapsed_seconds * refill_per_sec_, clamped
       so tokens never exceed capacity_. This step reads AND writes BOTH tokens_
       and last_refill_ -- that compound pair is exactly why a lone atomic
       fetch_sub cannot express it.
     - try_acquire(): refill first, then consume one token if >= 1 is available.

  2. SlidingWindow(limit, window_seconds): admit iff fewer than `limit` grants
     happened within the last `window_seconds`.
     - try_acquire(): evict timestamps older than the window from the front of
       the deque, then admit (and record now) iff size < limit.

Quiz (know these cold before an interview):
  Q1: Why can't the token-bucket refill be a single atomic fetch_sub?
  A1: Refill is a COMPOUND read-modify-write of a PAIR {tokens, last_refill}:
      it reads the timestamp, computes earned tokens, then writes back BOTH the
      new count and the new timestamp. A lone atomic guards only the count, so
      two threads can refill against the same stale timestamp and double-mint
      tokens. You need a mutex around the whole step (or a CAS over a packed
      {count,timestamp} word so both move atomically).

  Q2: What invariant does the mutex protect?
  A2: That {tokens_, last_refill_} stay a consistent pair -- tokens_ equals the
      tokens earned up to last_refill_, clamped to capacity_. For the sliding
      window: that the deque holds exactly the grant timestamps within the
      current window.

  Q3: Token bucket vs leaky bucket?
  A3: Token bucket accumulates tokens up to capacity while idle, so it permits a
      BURST up to capacity, then bounds the AVERAGE rate. Leaky bucket drains at
      a CONSTANT output rate regardless of input burstiness, smoothing traffic
      (excess overflows/drops). Token bucket = bound average, tolerate bursts;
      leaky bucket = shape to a steady constant rate.

  Q4: Token bucket vs sliding window?
  A4: Token bucket allows a one-time burst up to capacity; sliding window is
      stricter -- it never admits more than `limit` within ANY window of the
      given width, at the cost of storing one timestamp per in-window grant.

Fill in every // TODO(you). Then run: it must print "All tests passed."
*/


namespace curriculum {

// A FAKE clock measured in seconds as a double. advance_time() is the only way
// virtual time moves -- so tests are deterministic with no real sleeping.
class TokenBucket {
public:
    TokenBucket(double capacity, double refill_per_sec)
        : capacity_(capacity),
          refill_per_sec_(refill_per_sec),
          tokens_(capacity),          // start full: a fresh bucket may burst.
          now_(0.0),
          last_refill_(0.0) {}

    // Move virtual time forward (fake clock). Fully provided.
    void advance_time(double seconds) { now_ += seconds; }

    // Consume one token if available (after refilling to now_). Returns whether
    // a token was granted.
    bool try_acquire() {
        // TODO(you): call refill(), then if tokens_ >= 1 consume one and
        //            return true; otherwise return false.
        throw std::logic_error("TokenBucket::try_acquire not implemented");
    }

private:
    // Bring {tokens_, last_refill_} up to now_: add elapsed*rate tokens, clamp
    // to capacity_, and advance last_refill_ to now_.
    void refill() {
        // TODO(you): compute elapsed = now_ - last_refill_;
        //            tokens_ = min(capacity_, tokens_ + elapsed*refill_per_sec_);
        //            last_refill_ = now_;
    }

    // [[maybe_unused]] only because the stubs below don't touch them yet; once
    // you implement try_acquire()/refill() these are all used. Remove if you like.
    [[maybe_unused]] const double capacity_;
    [[maybe_unused]] const double refill_per_sec_;
    [[maybe_unused]] double tokens_;
    double now_;
    [[maybe_unused]] double last_refill_;
};

class SlidingWindow {
public:
    SlidingWindow(std::size_t limit, double window_seconds)
        : limit_(limit), window_(window_seconds), now_(0.0) {}

    void advance_time(double seconds) { now_ += seconds; }

    // Admit iff fewer than limit_ grants fall within the last window_ seconds.
    bool try_acquire() {
        // TODO(you): pop_front() every grants_ entry with (now_ - entry) >
        //            window_; then if grants_.size() < limit_, push_back(now_)
        //            and return true; otherwise return false.
        throw std::logic_error("SlidingWindow::try_acquire not implemented");
    }

private:
    [[maybe_unused]] const std::size_t limit_;
    [[maybe_unused]] const double window_;
    double now_;
    std::deque<double> grants_;
};

}  // namespace curriculum


// Deterministic, single-threaded tests. They FAIL until the stubs are correct.
static void tests() {
    using curriculum::TokenBucket;
    using curriculum::SlidingWindow;

    // --- Token bucket: capacity 5, refill 10 tokens/sec, starts full. ---
    {
        TokenBucket tb(5.0, 10.0);
        // Burst: 5 immediate grants, then the 6th is denied (bucket empty).
        for (int i = 0; i < 5; ++i) assert(tb.try_acquire());
        assert(!tb.try_acquire());

        // 0.1s at 10/sec earns exactly 1 token -> one more grant, then denied.
        tb.advance_time(0.1);
        assert(tb.try_acquire());
        assert(!tb.try_acquire());

        // A long idle period must CLAMP at capacity (not accumulate unbounded).
        tb.advance_time(100.0);            // would be 1000 tokens if unclamped.
        for (int i = 0; i < 5; ++i) assert(tb.try_acquire());  // exactly capacity
        assert(!tb.try_acquire());         // clamped: no 6th token.
    }

    // --- Sliding window: limit 3 per 1.0s window. ---
    {
        SlidingWindow sw(3, 1.0);
        // At t=0: 3 grants ok, 4th denied.
        assert(sw.try_acquire());
        assert(sw.try_acquire());
        assert(sw.try_acquire());
        assert(!sw.try_acquire());

        // t=0.5: all 3 grants still within the 1.0s window -> still denied.
        sw.advance_time(0.5);
        assert(!sw.try_acquire());

        // t=1.1: the three t=0 grants are now older than 1.0s -> evicted, so
        // three fresh grants are admitted again.
        sw.advance_time(0.6);
        assert(sw.try_acquire());
        assert(sw.try_acquire());
        assert(sw.try_acquire());
        assert(!sw.try_acquire());
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

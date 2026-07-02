#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <deque>

/*
Solution -- Day 17: Rate Limiter (Token Bucket + Sliding Window)
================================================================

Reference implementation for exercise_day_17.cpp. Uses the same fake-clock
(advance_time) design so the tests are deterministic and single-threaded. In
production you would wrap each try_acquire() body in a std::scoped_lock over a
member mutex so the compound {tokens, last_refill} update (and the deque
eviction) are atomic across threads -- see content/day_17_rate_limiter.cpp,
which does exactly that with a real steady_clock. The logic below is identical;
only the clock source and the mutex differ.
*/


namespace curriculum {

class TokenBucket {
public:
    TokenBucket(double capacity, double refill_per_sec)
        : capacity_(capacity),
          refill_per_sec_(refill_per_sec),
          tokens_(capacity),
          now_(0.0),
          last_refill_(0.0) {}

    void advance_time(double seconds) { now_ += seconds; }

    bool try_acquire() {
        refill();
        if (tokens_ >= 1.0) {
            tokens_ -= 1.0;
            return true;
        }
        return false;
    }

private:
    // Compound read-modify-write of the pair {tokens_, last_refill_}: this is
    // why a lone atomic fetch_sub is insufficient for a refilling bucket.
    void refill() {
        const double elapsed = now_ - last_refill_;
        tokens_ = std::min(capacity_, tokens_ + elapsed * refill_per_sec_);
        last_refill_ = now_;
    }

    const double capacity_;
    const double refill_per_sec_;
    double tokens_;
    double now_;
    double last_refill_;
};

class SlidingWindow {
public:
    SlidingWindow(std::size_t limit, double window_seconds)
        : limit_(limit), window_(window_seconds), now_(0.0) {}

    void advance_time(double seconds) { now_ += seconds; }

    bool try_acquire() {
        // Evict grants that have aged out of the window (oldest at the front).
        while (!grants_.empty() && (now_ - grants_.front()) > window_) {
            grants_.pop_front();
        }
        if (grants_.size() < limit_) {
            grants_.push_back(now_);
            return true;
        }
        return false;
    }

private:
    const std::size_t limit_;
    const double window_;
    double now_;
    std::deque<double> grants_;
};

}  // namespace curriculum


static void tests() {
    using curriculum::TokenBucket;
    using curriculum::SlidingWindow;

    // --- Token bucket: capacity 5, refill 10 tokens/sec, starts full. ---
    {
        TokenBucket tb(5.0, 10.0);
        for (int i = 0; i < 5; ++i) assert(tb.try_acquire());
        assert(!tb.try_acquire());

        tb.advance_time(0.1);              // +1 token
        assert(tb.try_acquire());
        assert(!tb.try_acquire());

        tb.advance_time(100.0);            // would be 1000 tokens if unclamped
        for (int i = 0; i < 5; ++i) assert(tb.try_acquire());
        assert(!tb.try_acquire());         // clamped to capacity
    }

    // --- Sliding window: limit 3 per 1.0s window. ---
    {
        SlidingWindow sw(3, 1.0);
        assert(sw.try_acquire());
        assert(sw.try_acquire());
        assert(sw.try_acquire());
        assert(!sw.try_acquire());

        sw.advance_time(0.5);              // grants still in window
        assert(!sw.try_acquire());

        sw.advance_time(0.6);              // t=1.1: t=0 grants evicted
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

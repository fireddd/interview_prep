#include <cassert>
#include <cstdio>

/*
Solution - Day 47: Lease-Based Distributed Locking with Fencing Tokens
======================================================================

Reference implementation for exercise_day_47.cpp. Deterministic in-process
simulation: no threads, no sockets; "time" is an integer LogicalClock advanced
by hand. The two methods the exercise leaves as TODOs are implemented here:

  - LockService::acquire grants the lock only when free and hands out a strictly
    increasing fencing token with a fresh TTL-based expiry.
  - Resource::write fences stale writers by rejecting any token that is not
    strictly greater than the highest token it has already accepted.

Running this prints "All tests passed."
*/


namespace curriculum {

struct LogicalClock {
    long long now = 0;
    void advance(long long ticks) { now += ticks; }
};

struct Lease {
    long long token = 0;
    long long expiry = 0;
    bool held() const { return token != 0; }
};

class LockService {
public:
    explicit LockService(long long ttl) : ttl_(ttl) {}

    // Grant only if free at clock.now (never granted, or the outstanding lease
    // has expired). A fresh grant takes the next strictly-increasing token and
    // a new expiry = now + ttl. If a live lease still covers now, deny (token 0).
    Lease acquire(const LogicalClock& clock) {
        if (clock.now < current_expiry_) {
            return Lease{};  // still held by a live lease
        }
        long long token = ++next_token_;        // strictly increasing, forever
        current_expiry_ = clock.now + ttl_;
        return Lease{token, current_expiry_};
    }

    long long ttl() const { return ttl_; }

private:
    long long ttl_;
    long long next_token_ = 0;
    long long current_expiry_ = 0;
};

class Resource {
public:
    // Fenced write: accept only strictly-increasing tokens; otherwise reject and
    // leave state untouched. This is what neutralizes a stale lock holder.
    bool write(long long token, int value) {
        if (token <= highest_token_) {
            return false;
        }
        highest_token_ = token;
        value_ = value;
        return true;
    }

    int value() const { return value_; }
    long long highest_token() const { return highest_token_; }

private:
    int value_ = 0;
    long long highest_token_ = 0;
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) Leases: monotonic tokens, denial while held, expiry frees the lock.
    {
        LockService svc(/*ttl=*/10);
        LogicalClock clk;                    // now = 0

        Lease a = svc.acquire(clk);          // free -> token 1, expiry 10
        assert(a.held());
        assert(a.token == 1);
        assert(a.expiry == 10);

        Lease denied = svc.acquire(clk);     // still t=0: A's lease is live
        assert(!denied.held());
        assert(denied.token == 0);

        clk.advance(15);                     // now = 15 > expiry 10
        Lease b = svc.acquire(clk);          // free again -> token 2
        assert(b.held());
        assert(b.token == 2);
        assert(b.token > a.token);           // strictly increasing
        assert(b.expiry == 25);
    }

    // 2) Fencing: the resource accepts strictly-increasing tokens only.
    {
        Resource r;
        assert(r.highest_token() == 0);
        assert(r.value() == 0);

        assert(r.write(2, 100) == true);     // 2 > 0 -> accepted
        assert(r.value() == 100);
        assert(r.highest_token() == 2);

        assert(r.write(2, 555) == false);    // equal token -> rejected
        assert(r.write(1, 999) == false);    // lower token -> rejected (stale)
        assert(r.value() == 100);            // unchanged by rejected writes
        assert(r.highest_token() == 2);

        assert(r.write(3, 300) == true);     // higher token -> accepted
        assert(r.value() == 300);
        assert(r.highest_token() == 3);
    }

    // 3) End-to-end stale-holder scenario is safely fenced.
    {
        LockService svc(/*ttl=*/10);
        LogicalClock clk;
        Resource r;

        Lease a = svc.acquire(clk);          // A -> token 1
        clk.advance(15);                     // A "GC pauses" past its lease
        Lease b = svc.acquire(clk);          // B -> token 2

        assert(r.write(b.token, 100) == true);   // B's write accepted
        assert(r.write(a.token, 999) == false);  // A's stale write fenced off
        assert(r.value() == 100);                // B's value survives
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

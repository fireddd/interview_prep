#include <cassert>
#include <cstdio>

/*
Exercise - Day 47: Lease-Based Distributed Locking with Fencing Tokens
======================================================================

Implement a lease-based distributed lock with fencing tokens, as a deterministic
in-process simulation (no threads, no sockets; "time" is an integer clock you
advance by hand). You will fill in two methods:

  1. LockService::acquire(clock) -> Lease
        Grant the lock only if it is free at clock.now (never granted, or the
        outstanding lease has expired: clock.now >= current_expiry_). A fresh
        grant gets the NEXT fencing token (strictly increasing: 1, 2, 3, ...)
        and expiry = clock.now + ttl. If a live lease still covers now, deny by
        returning a Lease whose token is 0.

  2. Resource::write(token, value) -> bool
        Accept the write only if `token` is STRICTLY GREATER than the highest
        token ever accepted; then record it as the new high-water mark, store
        the value, and return true. Otherwise (token <= high-water mark) reject:
        return false and change nothing. This is the fencing check that makes a
        stale lock holder harmless.

The static tests() below FAIL (via assert) until both methods are correct. Do
not peek at solutions/solution_day_47.cpp until you have made them pass.

Quiz (make sure you can answer these out loud):

Q1: A lock holder GC-pauses for longer than its TTL and another node acquires
    the lock. What goes wrong, and why can't a bigger TTL fix it?
A1: For an interval two clients believe they hold the same lock; when the paused
    one wakes it may still issue a write. A TTL bounds how long the SERVER
    honors a lease, not how long a CLIENT can be frozen -- you cannot put an
    upper bound on a pause, so no TTL is large enough. The fix is fencing tokens.

Q2: What exactly is a fencing token, and which component must enforce it?
A2: A number attached to each lock grant that strictly increases per grant. The
    protected RESOURCE (not the lock server) must remember the highest token it
    has accepted and reject any write with a token <= that high-water mark, so a
    late writer's stale token is refused even if the lock briefly overlapped.

Q3: Why does Kleppmann argue Redlock is unsafe for correctness, and when is it
    acceptable?
A3: Redlock's safety depends on bounded clocks and pauses; a GC pause or clock
    jump lets a client hold the lock past expiry while another acquires it, so
    without fencing tokens it can corrupt state. It is acceptable for EFFICIENCY
    (avoiding duplicate work) where an occasional double-run is merely wasteful.

Q4: How do ZooKeeper/etcd ephemeral sessions implement a lock, and what happens
    when the client's heartbeat lapses? Where is the fencing token?
A4: The client holds an ephemeral znode / lease kept alive by heartbeats; if the
    heartbeat lapses the session expires and the node is auto-deleted, releasing
    the lock for someone else. ZooKeeper's monotonically increasing zxid (etcd's
    revision) is the fencing token the resource can use to reject stale writers.
*/


namespace curriculum {

// A simulated logical clock: a single integer advanced by hand.
struct LogicalClock {
    long long now = 0;
    void advance(long long ticks) { now += ticks; }
};

// The grant returned by the lock service. token == 0 means "not granted".
struct Lease {
    long long token = 0;
    long long expiry = 0;
    bool held() const { return token != 0; }
};

class LockService {
public:
    explicit LockService(long long ttl) : ttl_(ttl) {}

    // TODO(you): grant the lock only if it is free at clock.now
    //   (clock.now >= current_expiry_). On a fresh grant: take the next
    //   strictly-increasing token, set current_expiry_ = clock.now + ttl_, and
    //   return Lease{token, current_expiry_}. If a live lease still covers now,
    //   return a denied Lease (token 0).
    // The stub below ALWAYS denies, so tests() fails until you implement this.
    Lease acquire(const LogicalClock& clock) {
        (void)clock;
        (void)next_token_;      // you will need these two fields; the (void)
        (void)current_expiry_;  // casts just quiet "unused" warnings for now.
        return Lease{};  // TODO(you): replace this always-deny stub.
    }

    long long ttl() const { return ttl_; }

private:
    long long ttl_;
    long long next_token_ = 0;      // last token handed out; 0 = none yet
    long long current_expiry_ = 0;  // logical time the live lease expires
};

class Resource {
public:
    // TODO(you): accept only strictly-increasing tokens.
    //   If token > highest_token_: set highest_token_ = token, value_ = value,
    //   return true. Otherwise reject: return false and change nothing.
    // The stub below accepts EVERYTHING (unsafe), so tests() fails until fixed.
    bool write(long long token, int value) {
        (void)token;
        (void)value;
        return true;  // TODO(you): replace this accept-everything stub.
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

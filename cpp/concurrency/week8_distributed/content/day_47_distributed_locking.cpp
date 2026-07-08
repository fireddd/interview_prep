#include <iostream>
#include <string>

/*
Day 47: Lease-Based Distributed Locking with Fencing Tokens
===========================================================

A distributed lock is supposed to guarantee that at most one client at a time
may touch some shared resource (a file, a row, an order book). The classic
implementation hands the winner a *lease*: a grant that is valid only for a
bounded amount of time (its TTL, "time to live"). If the holder crashes, the
lease simply expires and someone else can acquire the lock -- no human has to
come unstick a dead process. This is exactly how ZooKeeper ephemeral znodes and
etcd/Redis leases behave: keep sending heartbeats and you keep the lock; go
silent (crash, network drop, or a long garbage-collection pause) and the session
lapses, the lock is released, and another client wins it.

Here is the trap that every senior interviewer probes. A TTL bounds how long a
LOCK SERVER will consider a lease valid -- it does NOT bound how long a CLIENT
might be frozen. Suppose Client A holds the lock with a lease good until logical
time t=10. Then A hits a stop-the-world GC pause (or its packets are delayed)
and does nothing until t=15. From the lock server's view the lease expired at
t=10, so it happily grants the lock to Client B. Now A un-pauses. A never
learned that time moved on; from A's perspective it still holds the lock, so it
proceeds to write to the resource. For a moment TWO clients believe they hold
the same lock, and the stale one is about to corrupt shared state. You cannot
fix this by picking a bigger TTL, because you cannot put an upper bound on a
pause. This is the heart of Martin Kleppmann's critique of Redlock: a lock
service alone cannot make a late writer safe.

The fix is a *fencing token*. Every time the lock is granted, the service also
hands out a number that STRICTLY INCREASES with each grant (1, then 2, then 3,
...). The client must present that token on every write, and -- this is the
crucial half -- the RESOURCE remembers the highest token it has ever accepted
and rejects any write whose token is less than or equal to that high-water mark.
Now the ordering is enforced at the point of the write, not merely at the lock
server. When B acquires the lock it gets token 2 and writes; the resource's
high-water mark becomes 2. When the zombie A wakes and writes with its old token
1, the resource sees 1 <= 2 and rejects it. A's staleness becomes harmless even
though, for an instant, two clients "held" the lock.

This lesson is a DETERMINISTIC IN-PROCESS SIMULATION: clients and the lock
service are plain objects, and "time" is a `LogicalClock` -- a single integer we
advance by hand. There are no sockets, no real threads, no real sleeps, so the
GC-pause scenario replays identically every run. The algorithm, though, is the
real one: monotonic tokens on grant, high-water-mark rejection at the resource.

What you will be able to do after this lesson:
    - Model a lease as {token, expiry} and grant it only when the lock is free.
    - Explain why a TTL cannot save you from a paused lock holder.
    - Implement a resource that fences stale writers by rejecting non-increasing
      tokens, and demonstrate corruption WITHOUT fencing vs. safety WITH it.
    - Answer the Redlock and ZooKeeper/etcd session-lease interview questions.

Interview checkpoints:
    - "Implement a distributed lock with a TTL lease. What happens if the holder
       GC-pauses longer than the TTL and another node acquires the lock?"
    - "What is a fencing token and how does it stop a stale holder from
       corrupting shared state after its lease expired?"
    - "Why does Kleppmann call Redlock unsafe for correctness, and when is it OK?"
    - "How do ZooKeeper/etcd ephemeral sessions implement locks, and what happens
       when the client's heartbeat lapses?"
*/


namespace curriculum {

// A simulated logical clock. In a real system this is wall-clock time or a
// server-side lease deadline; here it is one integer we advance by hand so the
// entire scenario is reproducible. Advancing it models the passage of time --
// including the passage of time during which a paused client does nothing.
struct LogicalClock {
    long long now = 0;
    void advance(long long ticks) { now += ticks; }
};

// The grant a client receives from the lock service. `token` is the fencing
// token: it is unique per grant and strictly increasing. `expiry` is the
// logical time at which the lease becomes void. A token of 0 is the sentinel
// for "you did not get the lock."
struct Lease {
    long long token = 0;
    long long expiry = 0;
    bool held() const { return token != 0; }
};

// The lock service. It owns the lock's state: who holds it (via the outstanding
// expiry) and what the next fencing token will be. It is the ONLY source of
// tokens, which is what keeps them globally increasing.
class LockService {
public:
    explicit LockService(long long ttl) : ttl_(ttl) {}

    // Grant the lock if it is free at the given logical time -- i.e. it has
    // never been granted, or the outstanding lease has already expired
    // (clock.now >= current_expiry_). A fresh grant gets the next token and a
    // new expiry = now + ttl. If a live lease still covers `now`, deny by
    // returning a Lease with token 0.
    Lease acquire(const LogicalClock& clock) {
        if (clock.now < current_expiry_) {
            return Lease{};  // still held by a live lease; caller must wait
        }
        long long token = ++next_token_;        // strictly increasing, forever
        current_expiry_ = clock.now + ttl_;
        return Lease{token, current_expiry_};
    }

    long long ttl() const { return ttl_; }

private:
    long long ttl_;
    long long next_token_ = 0;      // last token handed out; 0 = none yet
    long long current_expiry_ = 0;  // logical time the live lease expires
};

// The protected shared state. In the real world this is a database row or a
// file; the point is that IT, not the lock server, is the last line of defense.
class Resource {
public:
    // FENCED write. Accept only if `token` is strictly greater than the highest
    // token ever accepted; then record it as the new high-water mark. A write
    // carrying a stale token (<= high-water mark) is rejected and changes
    // nothing. This single check is what makes a late writer harmless.
    bool write(long long token, int value) {
        if (token <= highest_token_) {
            return false;  // stale writer: its grant was already superseded
        }
        highest_token_ = token;
        value_ = value;
        return true;
    }

    // UNFENCED write. The resource has no notion of tokens and blindly applies
    // whatever the most recent caller sends. This is the pre-fencing world, and
    // it is exactly where the stale holder corrupts state.
    void write_unfenced(int value) { value_ = value; }

    int value() const { return value_; }
    long long highest_token() const { return highest_token_; }

private:
    int value_ = 0;
    long long highest_token_ = 0;
};

// --- Demo 1: leases, monotonic tokens, and TTL expiry -------------------------
// Show the mechanics before the bug: acquiring while free, being denied while a
// live lease exists, and getting a strictly-greater token after expiry.
void demo_lease_basics() {
    std::cout << "Demo 1: leases hand out strictly-increasing tokens with a TTL\n";
    LockService svc(/*ttl=*/10);
    LogicalClock clock;                     // now = 0

    Lease a = svc.acquire(clock);           // lock is free -> token 1
    std::cout << "  t=" << clock.now << ": A acquired  token=" << a.token
              << " expiry=" << a.expiry << '\n';

    Lease denied = svc.acquire(clock);      // still t=0, A's lease is live
    std::cout << "  t=" << clock.now << ": B acquire   held="
              << std::boolalpha << denied.held()
              << " (denied: A's lease is still valid)\n";

    clock.advance(10);                      // now = 10, A's lease (expiry 10) is dead
    Lease b = svc.acquire(clock);           // free again -> token 2
    std::cout << "  t=" << clock.now << ": B acquired  token=" << b.token
              << " expiry=" << b.expiry
              << " (token strictly increased " << a.token << " -> " << b.token
              << ")\n";
}

// --- Demo 2: the stale-lock-holder problem WITHOUT fencing (the failure) ------
// A acquires, GC-pauses past its lease, B acquires and writes, then A wakes and
// writes with no token check. A's stale write clobbers B's correct value.
void demo_stale_write_without_fencing() {
    std::cout << "Demo 2: WITHOUT fencing, a paused holder corrupts state\n";
    LockService svc(/*ttl=*/10);
    LogicalClock clock;                     // now = 0
    Resource resource;

    Lease a = svc.acquire(clock);           // A gets token 1, lease until t=10
    std::cout << "  t=" << clock.now << ": A acquired token=" << a.token
              << " (plans to write 999)\n";

    // A hits a stop-the-world GC pause. We model it by advancing the clock past
    // A's lease while A does NO work -- time passes for everyone but A.
    clock.advance(15);                      // now = 15; A's lease expired at 10
    std::cout << "  t=" << clock.now << ": A is GC-paused; its lease (expiry "
              << a.expiry << ") has expired\n";

    Lease b = svc.acquire(clock);           // lock is free -> B gets token 2
    resource.write_unfenced(100);           // B does its work: the correct value
    std::cout << "  t=" << clock.now << ": B acquired token=" << b.token
              << ", wrote value=" << resource.value() << " (correct)\n";

    // A un-pauses. It never learned its lease expired, so it writes anyway.
    resource.write_unfenced(999);           // STALE write, no token to stop it
    std::cout << "  t=" << clock.now << ": A woke up and blindly wrote 999\n";
    std::cout << "  final value=" << resource.value()
              << " (expected 100) -> CORRUPTED by the stale holder\n";
}

// --- Demo 3: the same scenario WITH fencing (the fix) -------------------------
// Identical timing, but every write now carries its lease token and the
// resource rejects any token <= the highest it has accepted. A's stale write is
// refused, so B's value survives.
void demo_stale_write_with_fencing() {
    std::cout << "Demo 3: WITH fencing, the resource rejects the stale write\n";
    LockService svc(/*ttl=*/10);
    LogicalClock clock;                     // now = 0
    Resource resource;

    Lease a = svc.acquire(clock);           // A gets token 1
    std::cout << "  t=" << clock.now << ": A acquired token=" << a.token
              << " (plans to write 999)\n";

    clock.advance(15);                      // A GC-pauses past its lease
    Lease b = svc.acquire(clock);           // B gets token 2

    bool b_ok = resource.write(b.token, 100);   // 2 > high-water 0 -> accepted
    std::cout << "  t=" << clock.now << ": B write(token=" << b.token
              << ", 100) accepted=" << std::boolalpha << b_ok
              << " value=" << resource.value()
              << " high_water=" << resource.highest_token() << '\n';

    bool a_ok = resource.write(a.token, 999);   // 1 <= high-water 2 -> rejected
    std::cout << "  t=" << clock.now << ": A write(token=" << a.token
              << ", 999) accepted=" << a_ok
              << " (fenced: " << a.token << " <= " << resource.highest_token()
              << ")\n";
    std::cout << "  final value=" << resource.value()
              << " (expected 100) -> SAFE, stale write was fenced off\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 47: Lease-Based Distributed Locking with Fencing Tokens\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_lease_basics();
    std::cout << '\n';
    curriculum::demo_stale_write_without_fencing();
    std::cout << '\n';
    curriculum::demo_stale_write_with_fencing();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A lease is a time-bounded lock grant {token, expiry}; if the holder\n"
        "     dies the lease just expires, so no one has to unstick a dead node.\n"
        "  2. A TTL bounds how long the SERVER honors a lease -- it cannot bound a\n"
        "     client's GC pause. A frozen holder can wake after expiry, so two\n"
        "     clients may briefly believe they hold the same lock.\n"
        "  3. WITHOUT fencing the woken-up stale holder writes and corrupts state\n"
        "     (Demo 2: final value 999, not B's correct 100).\n"
        "  4. A fencing token is a strictly-increasing number issued per grant.\n"
        "     The RESOURCE keeps the highest token it accepted and rejects any\n"
        "     write with token <= that high-water mark (Demo 3: A's token 1 <= 2\n"
        "     is refused, B's 100 survives).\n"
        "  5. This is Kleppmann's fix to Redlock: a lock service alone can't make\n"
        "     a late writer safe; the ordering must be enforced at the write.\n"
        "     ZooKeeper's zxid / etcd's revision are real-world fencing tokens.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Martin Kleppmann — "How to do distributed locking" — the fencing-token
//   argument and the critique of TTL-only locks (Redlock) —
//   https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html
// - "Designing Data-Intensive Applications" (Kleppmann), Ch. 8 — "The Truth
//   Is Defined by the Majority" and fencing tokens — book, no URL.
// =============================================================================

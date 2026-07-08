"""
Day 68: Distributed Locking
========================================

Topics Covered:
    SETNX pattern, lock expiry, fencing tokens

In distributed systems, multiple processes on different machines may need
exclusive access to a shared resource (a database row, a file, a critical
section of business logic). Unlike threading locks that live in one
process's memory, distributed locks must be coordinated across a network.

1. Why Local Locks Are Not Enough
---------------------------------

    Process A (Machine 1)        Process B (Machine 2)
    =====================        =====================
    threading.Lock()             threading.Lock()
         |                            |
         v                            v
    acquired!                    acquired!
         |                            |
         +-----> Shared DB <----------+
                  CONFLICT!

    Each process has its own lock object in its own memory.
    They know nothing about each other. Both "acquire" their
    local lock and proceed to clobber the shared resource.

    We need a CENTRAL lock visible to all participants.


2. The SETNX Pattern (Set If Not Exists)
-----------------------------------------

    The classic approach uses an atomic "set if not exists" operation
    on a shared key-value store (like Redis). In pseudocode:

        if store.set_if_not_exists("my_lock", owner_id):
            # We got the lock
            do_critical_work()
            store.delete("my_lock")
        else:
            # Someone else holds it
            retry_or_wait()

    The atomicity guarantee means only ONE caller succeeds even if
    thousands race simultaneously:

        Time -->
        Client A: SETNX "lock" "A"  --> OK (created)
        Client B: SETNX "lock" "B"  --> FAIL (already exists)
        Client C: SETNX "lock" "C"  --> FAIL (already exists)
        Client A: DEL "lock"         --> released
        Client B: SETNX "lock" "B"  --> OK (now B gets it)


3. Lock Expiry: Preventing Deadlocks
--------------------------------------

    What if the lock holder crashes before releasing?

        Client A: SETNX "lock" "A"  --> OK
        Client A: *crashes*
        Client B: SETNX "lock" "B"  --> FAIL ... forever!

    Solution: attach a TTL (time-to-live) to every lock.

        Client A: SETNX "lock" "A", TTL=30s  --> OK
        Client A: *crashes*
        ... 30 seconds pass ...
        Lock auto-expires
        Client B: SETNX "lock" "B", TTL=30s  --> OK

    Danger: if TTL is too short, the lock expires while the holder
    is still working, and a second client sneaks in:

        +--- Client A holds lock (TTL=5s) ---+
        |   doing slow work...               |
        |          +--- TTL expires! ---+    |
        |          | Client B grabs it  |    |
        |          +--------------------+    |
        +--- A thinks it still has lock -----+
                  BOTH WORKING!


4. Fencing Tokens: Detecting Stale Locks
------------------------------------------

    A fencing token is a monotonically increasing number handed out
    each time a lock is acquired. The protected resource checks
    that the token is >= the last token it saw:

        Lock Server                Resource Server
        ===========                ===============
        acquire() -> token=34
        acquire() -> token=35

        Client A (token=34) -----> write(data, token=34)
                                   last_token=0, 34>0, ACCEPT
                                   last_token=34

        ... A is slow, lock expires, B gets token=35 ...

        Client B (token=35) -----> write(data, token=35)
                                   last_token=34, 35>34, ACCEPT
                                   last_token=35

        Client A (stale!) -------> write(data, token=34)
                                   last_token=35, 34<35, REJECT!

    The fencing token lets the resource reject stale writes even
    after a lock has been erroneously handed to two clients.


5. Retry Strategies
--------------------

    When a lock acquisition fails, callers must decide how to retry:

    a) Spin (busy wait):     while not acquire(): pass
       Simple but wastes CPU and creates thundering herd.

    b) Fixed backoff:        sleep(1) between attempts
       Better, but all waiters wake at the same cadence.

    c) Exponential backoff:  sleep(2^attempt) with jitter
       Best for distributed systems. Spreads out retries.

        Attempt 1: wait 0.1s + random(0, 0.05)
        Attempt 2: wait 0.2s + random(0, 0.1)
        Attempt 3: wait 0.4s + random(0, 0.2)
        Attempt 4: wait 0.8s + random(0, 0.4)


6. Owner Identity and Safe Release
------------------------------------

    Only the owner should release a lock. Without identity checks:

        Client A: acquires lock
        Client A: lock expires (TTL)
        Client B: acquires lock
        Client A: DEL "lock"  <-- deletes B's lock!

    Fix: store the owner's identity in the lock value, and only
    delete if the stored identity matches:

        if store.get("lock") == my_id:
            store.delete("lock")

    This must itself be atomic (compare-and-delete), or a race
    can still occur between the GET and DEL.

    INTERVIEW: "How does distributed locking work and what can go wrong?" -->
    A central store (e.g., Redis) holds a lock key.  SETNX (set-if-not-
    exists) atomically creates the key only if it does not exist, so
    exactly one client succeeds.  The lock must have a TTL to prevent
    deadlocks when the holder crashes.  The danger: if TTL is too short
    the lock expires while the holder is still working, and a second
    client acquires it -- now two clients are in the critical section.
    Fencing tokens solve this: the lock server issues a monotonically
    increasing token on each acquisition, and the protected resource
    rejects writes with a token older than the last one it accepted.

    INTERVIEW: "What is a fencing token and why is it necessary?" -->
    A fencing token is a monotonically increasing integer attached to
    every lock grant.  Even if two clients hold the "same" lock due to
    TTL expiry, the resource server compares the token to the last
    accepted token and rejects stale writes.  Without fencing, a slow
    client whose lock expired can silently overwrite a newer client's
    data.  This is critical in HFT settlement systems where a stale
    order acknowledgment could cause incorrect position accounting.
"""

import threading
import time
import random
import uuid
from collections import OrderedDict


# =============================================================================
# Simulated distributed key-value store (stands in for Redis/etcd/ZooKeeper)
# =============================================================================

class DistributedStore:
    """Simulates an atomic key-value store shared across processes."""

    def __init__(self):
        self._data = {}
        self._expiry = {}
        self._lock = threading.Lock()
        self._fencing_counter = 0

    def setnx(self, key, value, ttl=None):
        """Set key to value only if key does not exist. Returns True on success."""
        with self._lock:
            self._purge_expired()
            if key in self._data:
                return False, -1
            self._data[key] = value
            if ttl is not None:
                self._expiry[key] = time.monotonic() + ttl
            self._fencing_counter += 1
            return True, self._fencing_counter

    def get(self, key):
        """Get value for key, or None if missing/expired."""
        with self._lock:
            self._purge_expired()
            return self._data.get(key)

    def delete(self, key, expected_value=None):
        """Delete key. If expected_value given, only delete if it matches."""
        with self._lock:
            self._purge_expired()
            if key not in self._data:
                return False
            if expected_value is not None and self._data[key] != expected_value:
                return False
            del self._data[key]
            self._expiry.pop(key, None)
            return True

    def _purge_expired(self):
        now = time.monotonic()
        expired = [k for k, exp in self._expiry.items() if now >= exp]
        for k in expired:
            del self._data[k]
            del self._expiry[k]


# =============================================================================
# Distributed lock built on the simulated store
# =============================================================================

class DistributedLock:
    """A distributed lock with SETNX, TTL, owner identity, and fencing tokens."""

    def __init__(self, store, lock_name, ttl=5.0):
        self.store = store
        self.lock_name = lock_name
        self.ttl = ttl
        self.owner_id = str(uuid.uuid4())[:8]
        self.fencing_token = -1

    def acquire(self, timeout=10.0, backoff_base=0.05):
        """Try to acquire lock with exponential backoff. Returns fencing token or -1."""
        deadline = time.monotonic() + timeout
        attempt = 0
        while time.monotonic() < deadline:
            success, token = self.store.setnx(self.lock_name, self.owner_id, ttl=self.ttl)
            if success:
                self.fencing_token = token
                return token
            wait = min(backoff_base * (2 ** attempt), 1.0) + random.uniform(0, 0.02)
            time.sleep(wait)
            attempt += 1
        return -1

    def release(self):
        """Release the lock only if we are still the owner."""
        deleted = self.store.delete(self.lock_name, expected_value=self.owner_id)
        return deleted


# =============================================================================
# Demo 1: Basic SETNX locking
# =============================================================================

def demo_setnx_pattern():
    """Demonstrates the basic SETNX acquire/release pattern with multiple
    threads competing for a single distributed lock."""
    print("=" * 60)
    print("DEMO: Basic SETNX Locking Pattern")
    print("=" * 60)

    store = DistributedStore()
    shared_counter = {"value": 0}
    acquisition_log = []
    log_lock = threading.Lock()

    def worker(worker_id):
        lock = DistributedLock(store, "counter_lock", ttl=2.0)
        for _ in range(5):
            token = lock.acquire(timeout=5.0)
            if token > 0:
                old = shared_counter["value"]
                time.sleep(random.uniform(0.005, 0.015))
                shared_counter["value"] = old + 1
                with log_lock:
                    acquisition_log.append(
                        f"  Worker {worker_id} (owner={lock.owner_id}): "
                        f"incremented {old} -> {shared_counter['value']} "
                        f"[fencing token={token}]"
                    )
                lock.release()
            else:
                with log_lock:
                    acquisition_log.append(
                        f"  Worker {worker_id}: FAILED to acquire lock (timeout)"
                    )

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("\nAcquisition log (chronological):")
    for entry in acquisition_log:
        print(entry)
    print(f"\nFinal counter value: {shared_counter['value']}")
    expected = 20  # 4 workers * 5 increments
    print(f"Expected: {expected}  --  "
          f"{'CORRECT' if shared_counter['value'] == expected else 'RACE CONDITION'}")
    print()


# =============================================================================
# Demo 2: Lock expiry preventing deadlocks
# =============================================================================

def demo_lock_expiry():
    """Shows how TTL-based expiry prevents deadlock when a lock holder
    crashes (simulated by not releasing the lock)."""
    print("=" * 60)
    print("DEMO: Lock Expiry Prevents Deadlock")
    print("=" * 60)

    store = DistributedStore()
    results = []
    results_lock = threading.Lock()

    def crashy_worker():
        """Acquires the lock but 'crashes' without releasing it."""
        lock = DistributedLock(store, "resource_lock", ttl=0.5)
        token = lock.acquire(timeout=3.0)
        if token > 0:
            msg = f"  Crashy worker acquired lock (token={token}), now 'crashing'..."
            with results_lock:
                results.append(msg)
            # Simulate crash: never calls lock.release()
        else:
            with results_lock:
                results.append("  Crashy worker could not acquire lock")

    def patient_worker():
        """Waits a bit, then tries to acquire the same lock."""
        time.sleep(0.1)  # Let crashy worker go first
        lock = DistributedLock(store, "resource_lock", ttl=2.0)
        start = time.monotonic()
        token = lock.acquire(timeout=3.0)
        elapsed = time.monotonic() - start
        if token > 0:
            msg = (f"  Patient worker acquired lock after {elapsed:.2f}s "
                   f"(token={token}) -- TTL expiry rescued us!")
            with results_lock:
                results.append(msg)
            lock.release()
        else:
            with results_lock:
                results.append("  Patient worker gave up waiting")

    t1 = threading.Thread(target=crashy_worker)
    t2 = threading.Thread(target=patient_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print()
    for r in results:
        print(r)
    print()


# =============================================================================
# Demo 3: Fencing tokens rejecting stale writes
# =============================================================================

def demo_fencing_tokens():
    """Demonstrates how fencing tokens protect a resource from stale writes
    when a lock holder is slow and its lock expires."""
    print("=" * 60)
    print("DEMO: Fencing Tokens Reject Stale Writes")
    print("=" * 60)

    class ProtectedResource:
        """A resource that validates fencing tokens before accepting writes."""

        def __init__(self):
            self._last_token = 0
            self._value = None
            self._lock = threading.Lock()
            self.log = []

        def write(self, value, fencing_token, writer):
            with self._lock:
                if fencing_token >= self._last_token:
                    self._last_token = fencing_token
                    self._value = value
                    self.log.append(
                        f"  ACCEPTED: {writer} wrote '{value}' "
                        f"(token={fencing_token})"
                    )
                    return True
                else:
                    self.log.append(
                        f"  REJECTED: {writer} tried to write '{value}' "
                        f"(token={fencing_token} < last={self._last_token})"
                    )
                    return False

    store = DistributedStore()
    resource = ProtectedResource()

    def slow_writer():
        """Acquires lock, works slowly, lock expires, then tries to write."""
        lock = DistributedLock(store, "write_lock", ttl=0.3)
        token = lock.acquire(timeout=2.0)
        if token > 0:
            print(f"\n  Slow writer got lock (token={token}), working slowly...")
            time.sleep(0.6)  # Exceeds TTL of 0.3s -- lock will expire
            resource.write("slow_data", token, "SlowWriter")

    def fast_writer():
        """Waits for the slow writer's lock to expire, then grabs it."""
        time.sleep(0.4)  # Wait for slow writer's lock to expire
        lock = DistributedLock(store, "write_lock", ttl=2.0)
        token = lock.acquire(timeout=2.0)
        if token > 0:
            print(f"  Fast writer got lock (token={token}), writing quickly...")
            resource.write("fast_data", token, "FastWriter")
            lock.release()

    t1 = threading.Thread(target=slow_writer)
    t2 = threading.Thread(target=fast_writer)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print("\nResource operation log:")
    for entry in resource.log:
        print(entry)
    print(f"\n  Final resource value: '{resource._value}'")
    print("  (Fencing tokens ensured the fast writer's data was preserved)")
    print()


# =============================================================================
# Demo 4: Exponential backoff with jitter
# =============================================================================

def demo_exponential_backoff():
    """Shows how exponential backoff with jitter spreads out retry attempts
    compared to fixed-interval retries under contention."""
    print("=" * 60)
    print("DEMO: Exponential Backoff with Jitter")
    print("=" * 60)

    store = DistributedStore()
    attempt_times = {"fixed": [], "exponential": []}
    times_lock = threading.Lock()

    def fixed_backoff_worker():
        """Uses fixed 0.1s backoff between retry attempts."""
        lock_name = "backoff_test_lock"
        owner = str(uuid.uuid4())[:8]
        start = time.monotonic()
        attempts = 0
        while attempts < 8:
            success, token = store.setnx(lock_name, owner, ttl=0.15)
            elapsed = time.monotonic() - start
            with times_lock:
                attempt_times["fixed"].append((elapsed, attempts, success))
            if success:
                time.sleep(0.08)  # Hold lock briefly
                store.delete(lock_name, expected_value=owner)
                return
            attempts += 1
            time.sleep(0.1)  # Fixed backoff

    def exponential_backoff_worker():
        """Uses exponential backoff with jitter between retry attempts."""
        lock_name = "backoff_test_lock"
        owner = str(uuid.uuid4())[:8]
        start = time.monotonic()
        attempts = 0
        while attempts < 8:
            success, token = store.setnx(lock_name, owner, ttl=0.15)
            elapsed = time.monotonic() - start
            with times_lock:
                attempt_times["exponential"].append((elapsed, attempts, success))
            if success:
                time.sleep(0.08)  # Hold lock briefly
                store.delete(lock_name, expected_value=owner)
                return
            attempts += 1
            wait = min(0.05 * (2 ** attempts), 1.0) + random.uniform(0, 0.03)
            time.sleep(wait)

    # Pre-hold the lock so both workers must retry
    store.setnx("backoff_test_lock", "blocker", ttl=0.4)

    t1 = threading.Thread(target=fixed_backoff_worker)
    t2 = threading.Thread(target=exponential_backoff_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print("\nFixed backoff attempts:")
    for elapsed, attempt, success in attempt_times["fixed"]:
        status = "ACQUIRED" if success else "blocked"
        print(f"  Attempt {attempt} at t={elapsed:.3f}s  --> {status}")

    print("\nExponential backoff attempts:")
    for elapsed, attempt, success in attempt_times["exponential"]:
        status = "ACQUIRED" if success else "blocked"
        print(f"  Attempt {attempt} at t={elapsed:.3f}s  --> {status}")

    print("\n  Notice: exponential backoff spaces retries further apart,")
    print("  reducing contention on the lock store under heavy load.")
    print()


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("DAY 68: DISTRIBUTED LOCKING")
    print("*" * 60)
    print()

    demo_setnx_pattern()
    demo_lock_expiry()
    demo_fencing_tokens()
    demo_exponential_backoff()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. SETNX (set-if-not-exists) provides the atomic foundation for
     distributed locks -- only one client wins the race to create
     the lock key, all others see it already exists.

  2. Lock expiry (TTL) is essential to prevent permanent deadlocks
     when a lock holder crashes. Choose TTL carefully: too short
     risks premature expiry, too long delays recovery.

  3. Fencing tokens (monotonically increasing integers) let the
     protected resource detect and reject stale writes from clients
     whose locks expired while they were still working.

  4. Owner identity must be stored in the lock value so that only
     the rightful owner can release it. Compare-and-delete avoids
     one client accidentally releasing another's lock.

  5. Exponential backoff with jitter is the preferred retry strategy
     for distributed locks -- it reduces thundering herd problems
     and spreads contention across time.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Martin Kleppmann, "How to do distributed locking" — why lock expiry
#   alone is unsafe and how fencing tokens fix the stale-lock problem (the
#   Redlock debate) —
#   https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html
# - Redis, "Distributed Locks with Redis" (Redlock) — the reference SETNX-
#   with-expiry pattern and the multi-node Redlock algorithm, straight from
#   the source —
#   https://redis.io/docs/latest/develop/use/patterns/distributed-locks/
# =============================================================================

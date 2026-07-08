"""
Day 21: Rate Limiter
=====================

Topics Covered:
    1. Token Bucket Algorithm -- classic, bursty-friendly rate limiter
    2. Sliding Window Algorithm -- smoother, time-window-based limiter
    3. Thread-safe rate limiting for concurrent API calls
    4. Per-client rate limiting with independent quotas

=============================================================================
1. TOKEN BUCKET ALGORITHM
=============================================================================

    A bucket holds up to `capacity` tokens, refilled at `refill_rate`
    tokens/sec. Each request consumes one token; empty bucket means reject.

        Bucket: [T] [T] [T] [ ] [ ]   capacity=5, 3 tokens present
            request arrives --> consume 1 --> [T] [T] [ ] [ ] [ ]

    Allows bursts up to capacity; long-run throughput = refill_rate.
    Refill is lazy: computed from elapsed time, no background thread.

    INTERVIEW: "Design a thread-safe rate limiter." → Use a token bucket: a
    counter of available tokens (capped at capacity) that refills at a fixed
    rate. On each request, compute tokens added since the last call (lazy
    refill), then try to consume one. Wrap the refill-and-consume in a mutex
    to prevent TOCTOU races under concurrency.

=============================================================================
2. SLIDING WINDOW ALGORITHM
=============================================================================

    Tracks timestamps of recent requests. If count within the last
    `window_seconds` >= `max_requests`, the request is rejected.

    Strict limit (no bursting), but memory grows with request volume.

    INTERVIEW: "Token bucket vs sliding window?" → Token bucket allows bursts
    up to the bucket capacity and is O(1) per request since it only tracks a
    counter and timestamp. Sliding window enforces a strict per-window limit
    with no bursting, but must store individual request timestamps so memory
    grows with throughput. Choose token bucket when short bursts are acceptable;
    choose sliding window when you need hard per-interval guarantees.

=============================================================================
3. THREAD-SAFE RATE LIMITING
=============================================================================

    The check ("tokens available?") and update ("consume token") must be
    atomic via threading.Lock to prevent TOCTOU race conditions.
"""

import threading
import time
import collections


# =============================================================================
# DEMO 1: Token Bucket Rate Limiter
# =============================================================================

class TokenBucketRateLimiter:
    """Thread-safe token bucket rate limiter."""

    def __init__(self, capacity, refill_rate):
        self.capacity = capacity
        self.refill_rate = refill_rate
        self.tokens = capacity
        self.last_refill = time.monotonic()
        self.lock = threading.Lock()

    def _refill(self):
        """Add tokens based on elapsed time since last refill."""
        now = time.monotonic()
        elapsed = now - self.last_refill
        new_tokens = elapsed * self.refill_rate
        if new_tokens > 0:
            self.tokens = min(self.capacity, self.tokens + new_tokens)
            self.last_refill = now

    def acquire(self):
        """Try to consume one token. Returns True if allowed, False if rejected."""
        with self.lock:
            self._refill()
            if self.tokens >= 1:
                self.tokens -= 1
                return True
            return False


def demo_token_bucket():
    """Demonstrate the token bucket rate limiter with concurrent access."""
    print("=" * 60)
    print("DEMO 1: TOKEN BUCKET RATE LIMITER")
    print("=" * 60)

    limiter = TokenBucketRateLimiter(capacity=5, refill_rate=2.0)

    # Burst test: rapidly fire 8 requests, only 5 should succeed (bucket capacity)
    print("\n  [Burst test] Firing 8 rapid requests (capacity=5):")
    results = []
    for i in range(8):
        allowed = limiter.acquire()
        results.append(allowed)
        status = "ALLOWED" if allowed else "REJECTED"
        print(f"    Request {i + 1}: {status}")

    allowed_count = sum(results)
    print(f"  Result: {allowed_count}/8 allowed (expected ~5 from burst capacity)")

    # Refill test: wait for tokens to replenish
    print("\n  [Refill test] Waiting 1.5 seconds for refill (rate=2/sec)...")
    time.sleep(1.5)
    refill_results = []
    for i in range(4):
        allowed = limiter.acquire()
        refill_results.append(allowed)
        status = "ALLOWED" if allowed else "REJECTED"
        print(f"    Request {i + 1}: {status}")

    refill_allowed = sum(refill_results)
    print(f"  Result: {refill_allowed}/4 allowed (expected ~3 from 1.5s * 2/sec)")
    print()


# =============================================================================
# DEMO 2: Sliding Window Rate Limiter
# =============================================================================

class SlidingWindowRateLimiter:
    """Thread-safe sliding window rate limiter."""

    def __init__(self, max_requests, window_seconds):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.timestamps = collections.deque()
        self.lock = threading.Lock()

    def _prune_expired(self, now):
        """Remove timestamps older than the current window."""
        cutoff = now - self.window_seconds
        while self.timestamps and self.timestamps[0] < cutoff:
            self.timestamps.popleft()

    def acquire(self):
        """Try to record a request. Returns True if within limit, False otherwise."""
        with self.lock:
            now = time.monotonic()
            self._prune_expired(now)
            if len(self.timestamps) < self.max_requests:
                self.timestamps.append(now)
                return True
            return False

    def current_count(self):
        """Return the number of requests currently in the window."""
        with self.lock:
            self._prune_expired(time.monotonic())
            return len(self.timestamps)


def demo_sliding_window():
    """Demonstrate the sliding window rate limiter."""
    print("=" * 60)
    print("DEMO 2: SLIDING WINDOW RATE LIMITER")
    print("=" * 60)

    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=1.0)

    # Fill the window
    print("\n  [Window fill test] 5 rapid requests (limit=3 per second):")
    for i in range(5):
        allowed = limiter.acquire()
        status = "ALLOWED" if allowed else "REJECTED"
        print(f"    Request {i + 1}: {status}  (window count: {limiter.current_count()})")

    # Wait for window to expire, then retry
    print("\n  [Window expiry test] Waiting 1.1 seconds for window to clear...")
    time.sleep(1.1)
    print(f"    Window count after wait: {limiter.current_count()}")

    for i in range(3):
        allowed = limiter.acquire()
        status = "ALLOWED" if allowed else "REJECTED"
        print(f"    Request {i + 1}: {status}  (window count: {limiter.current_count()})")
    print()


# =============================================================================
# DEMO 3: Rate-Limited API Calls with Multiple Threads
# =============================================================================

def demo_rate_limited_api_calls():
    """20 threads making API calls, limited to 5 per second via token bucket."""
    print("=" * 60)
    print("DEMO 3: RATE-LIMITED API CALLS (20 THREADS, 5/SEC)")
    print("=" * 60)

    limiter = TokenBucketRateLimiter(capacity=5, refill_rate=5.0)
    results = {"allowed": 0, "rejected": 0}
    results_lock = threading.Lock()
    call_log = []
    log_lock = threading.Lock()
    start_time = time.monotonic()

    def api_caller(thread_id):
        """Simulate an API call that respects the rate limiter."""
        # Small stagger so threads do not all arrive at the exact same instant
        time.sleep(thread_id * 0.02)
        allowed = limiter.acquire()
        elapsed = time.monotonic() - start_time
        with results_lock:
            if allowed:
                results["allowed"] += 1
            else:
                results["rejected"] += 1
        with log_lock:
            call_log.append((thread_id, elapsed, allowed))

    threads = []
    for i in range(20):
        t = threading.Thread(target=api_caller, args=(i,))
        threads.append(t)

    print(f"\n  Launching 20 threads (rate limit: 5/sec, burst capacity: 5)...")
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Sort log by time for readable output
    call_log.sort(key=lambda x: x[1])
    print(f"\n  {'Thread':>8}  {'Time':>8}  {'Status':>10}")
    print(f"  {'-' * 8}  {'-' * 8}  {'-' * 10}")
    for thread_id, elapsed, allowed in call_log:
        status = "ALLOWED" if allowed else "REJECTED"
        print(f"  {thread_id:>8}  {elapsed:>7.3f}s  {status:>10}")

    print(f"\n  Summary: {results['allowed']} allowed, {results['rejected']} rejected")
    print(f"  Total requests: {results['allowed'] + results['rejected']}")
    print()


# =============================================================================
# DEMO 4: Per-Client Rate Limiting
# =============================================================================

class PerClientRateLimiter:
    """Manages independent rate limiters per client with configurable limits."""

    def __init__(self, default_max_requests=5, window_seconds=1.0):
        self.default_max_requests = default_max_requests
        self.window_seconds = window_seconds
        self.limiters = {}
        self.client_limits = {}
        self.lock = threading.Lock()

    def set_client_limit(self, client_id, max_requests):
        """Configure a custom rate limit for a specific client."""
        with self.lock:
            self.client_limits[client_id] = max_requests
            if client_id in self.limiters:
                self.limiters[client_id] = SlidingWindowRateLimiter(
                    max_requests, self.window_seconds
                )

    def _get_limiter(self, client_id):
        """Get or create the limiter for a given client. Caller must hold self.lock."""
        if client_id not in self.limiters:
            limit = self.client_limits.get(client_id, self.default_max_requests)
            self.limiters[client_id] = SlidingWindowRateLimiter(
                limit, self.window_seconds
            )
        return self.limiters[client_id]

    def acquire(self, client_id):
        """Try to allow a request for the given client."""
        with self.lock:
            limiter = self._get_limiter(client_id)
        # Release registry lock before per-client acquire to reduce contention
        return limiter.acquire()


def demo_per_client_limiting():
    """Different rate limits per client, tested with concurrent threads."""
    print("=" * 60)
    print("DEMO 4: PER-CLIENT RATE LIMITING")
    print("=" * 60)

    manager = PerClientRateLimiter(default_max_requests=3, window_seconds=1.0)
    manager.set_client_limit("premium", 10)
    manager.set_client_limit("basic", 2)
    # "unknown" client will get the default limit of 3

    client_results = {}
    results_lock = threading.Lock()

    def client_worker(client_id, num_requests):
        """Send num_requests for a given client and record results."""
        allowed = 0
        rejected = 0
        for _ in range(num_requests):
            if manager.acquire(client_id):
                allowed += 1
            else:
                rejected += 1
            time.sleep(0.005)  # Small delay to simulate realistic spacing
        with results_lock:
            client_results[client_id] = (allowed, rejected)

    clients = [
        ("premium", 12),   # limit 10, sending 12 rapid requests
        ("basic", 5),      # limit 2, sending 5 rapid requests
        ("unknown", 6),    # limit 3 (default), sending 6 rapid requests
    ]

    print(f"\n  Client configs:")
    print(f"    premium  -- limit 10/sec, sending 12 requests")
    print(f"    basic    -- limit  2/sec, sending  5 requests")
    print(f"    unknown  -- limit  3/sec (default), sending  6 requests")

    threads = []
    for client_id, num_requests in clients:
        t = threading.Thread(target=client_worker, args=(client_id, num_requests))
        threads.append(t)

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n  {'Client':>10}  {'Allowed':>8}  {'Rejected':>9}  {'Limit':>6}")
    print(f"  {'-' * 10}  {'-' * 8}  {'-' * 9}  {'-' * 6}")
    for client_id, num_requests in clients:
        allowed, rejected = client_results[client_id]
        limit = manager.client_limits.get(client_id, manager.default_max_requests)
        print(f"  {client_id:>10}  {allowed:>8}  {rejected:>9}  {limit:>6}")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 21: RATE LIMITER")
    print("=" * 60 + "\n")

    demo_token_bucket()
    demo_sliding_window()
    demo_rate_limited_api_calls()
    demo_per_client_limiting()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Token Bucket allows bursts up to capacity, then throttles to
       refill_rate. Lazy refill avoids background threads.

    2. Sliding Window enforces a strict count in any rolling window.
       No bursting -- simpler but less flexible than token bucket.

    3. Thread safety: check + update must be atomic via Lock to
       prevent TOCTOU races where two threads consume the same token.

    4. Per-client limiting: registry of independent limiters, each
       with its own lock to minimize cross-client contention.

    5. In production, use Redis or similar shared stores so limits
       apply across multiple server processes.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Stripe Engineering — 'Scaling your API with rate limiters' — token bucket
#   and other production rate-limiting strategies —
#   https://stripe.com/blog/rate-limiters
# - Python docs — Semaphore objects — bounding in-flight concurrent requests
#   as a companion to rate limiting —
#   https://docs.python.org/3/library/threading.html#semaphore-objects
# =============================================================================

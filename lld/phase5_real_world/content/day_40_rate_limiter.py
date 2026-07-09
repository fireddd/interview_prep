"""
=============================================================================
PROBLEM 6: Rate Limiter — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Limit requests per user/IP/API key
  - Multiple algorithms: Token Bucket, Sliding Window, Fixed Window
  - Configurable limits (e.g., 100 req/min)
  - Return allow/deny decision
  - Track remaining quota

Non-Functional:
  - O(1) time per check
  - Thread-safe
  - Memory-efficient for millions of users

=============================================================================
KEY CLASSES
=============================================================================

  RateLimiter (Strategy pattern)
    ├── TokenBucket
    ├── SlidingWindowLog
    ├── FixedWindowCounter
    └── SlidingWindowCounter

  RateLimiterMiddleware → integrate with request handling
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
import time
import threading
from collections import defaultdict, deque


# --- Strategy Interface ---

class RateLimitStrategy(ABC):
    """
    WHY DO WE NEED THIS?
    There is no single "right" rate-limiting algorithm — each trades accuracy for
    memory and burst behaviour. Token bucket tolerates bursts up to a capacity;
    fixed window is cheapest but lets 2x the limit through at a window boundary;
    sliding window is accurate but stores per-request timestamps. Real systems
    pick different ones per route (a burst-friendly bucket on a public API, a
    strict window on login), and you want to swap or A/B them without touching
    the code that enforces the decision. Behind this interface every caller just
    asks is_allowed(key) / get_remaining(key), so the three algorithms below are
    drop-in interchangeable — which is exactly what the "multiple algorithms"
    requirement above demands.
    """

    @abstractmethod
    def is_allowed(self, key: str) -> bool:
        """Returns True if request is allowed."""
        pass

    @abstractmethod
    def get_remaining(self, key: str) -> int:
        """Returns remaining requests in current window."""
        pass


# --- Algorithm 1: Token Bucket ---

class TokenBucket(RateLimitStrategy):
    """
    Analogy: A bucket that fills with tokens at a constant rate.
    Each request consumes a token. If bucket is empty → denied.

    Properties:
      - Allows bursts (up to bucket capacity)
      - Smooth rate limiting over time
      - Used by: AWS, Stripe API
    """
    def __init__(self, capacity: int, refill_rate: float):
        self._capacity = capacity          # max tokens
        self._refill_rate = refill_rate    # tokens per second
        self._buckets: dict[str, list] = {}  # key → [tokens, last_refill_time]
        self._lock = threading.Lock()

    def _get_bucket(self, key: str) -> list:
        if key not in self._buckets:
            self._buckets[key] = [float(self._capacity), time.time()]
        return self._buckets[key]

    def _refill(self, bucket: list):
        now = time.time()
        elapsed = now - bucket[1]
        tokens_to_add = elapsed * self._refill_rate
        bucket[0] = min(self._capacity, bucket[0] + tokens_to_add)
        bucket[1] = now

    def is_allowed(self, key: str) -> bool:
        with self._lock:
            bucket = self._get_bucket(key)
            self._refill(bucket)
            if bucket[0] >= 1:
                bucket[0] -= 1
                return True
            return False

    def get_remaining(self, key: str) -> int:
        with self._lock:
            bucket = self._get_bucket(key)
            self._refill(bucket)
            return int(bucket[0])


# --- Algorithm 2: Fixed Window Counter ---

class FixedWindowCounter(RateLimitStrategy):
    """
    Divide time into fixed windows (e.g., 1-minute windows).
    Count requests per window. Deny when count exceeds limit.

    Properties:
      - Simple to implement
      - Can allow 2x burst at window boundaries
      - Used by: simple APIs
    """
    def __init__(self, max_requests: int, window_seconds: int):
        self._max = max_requests
        self._window = window_seconds
        self._counters: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _get_window_key(self) -> int:
        return int(time.time()) // self._window

    def is_allowed(self, key: str) -> bool:
        with self._lock:
            window_key = self._get_window_key()
            if key not in self._counters:
                self._counters[key] = {}
            counter = self._counters[key]

            if window_key not in counter:
                counter.clear()
                counter[window_key] = 0

            if counter[window_key] < self._max:
                counter[window_key] += 1
                return True
            return False

    def get_remaining(self, key: str) -> int:
        with self._lock:
            window_key = self._get_window_key()
            counter = self._counters.get(key, {})
            used = counter.get(window_key, 0)
            return max(0, self._max - used)


# --- Algorithm 3: Sliding Window Log ---

class SlidingWindowLog(RateLimitStrategy):
    """
    Store timestamp of each request. Count requests in the
    sliding window [now - window_size, now].

    Properties:
      - Most accurate
      - Memory intensive (stores all timestamps)
      - Used by: strict rate limiting
    """
    def __init__(self, max_requests: int, window_seconds: int):
        self._max = max_requests
        self._window = window_seconds
        self._logs: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def is_allowed(self, key: str) -> bool:
        with self._lock:
            now = time.time()
            log = self._logs[key]

            while log and log[0] <= now - self._window:
                log.popleft()

            if len(log) < self._max:
                log.append(now)
                return True
            return False

    def get_remaining(self, key: str) -> int:
        with self._lock:
            now = time.time()
            log = self._logs[key]
            while log and log[0] <= now - self._window:
                log.popleft()
            return max(0, self._max - len(log))


# --- Rate Limiter Facade ---

@dataclass
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after: float = 0.0


class RateLimiter:
    """Facade that wraps any strategy."""
    def __init__(self, strategy: RateLimitStrategy):
        self._strategy = strategy

    def check(self, key: str) -> RateLimitResult:
        allowed = self._strategy.is_allowed(key)
        remaining = self._strategy.get_remaining(key)
        return RateLimitResult(allowed=allowed, remaining=remaining)


"""
=============================================================================
ALGORITHM COMPARISON
=============================================================================

| Algorithm           | Accuracy | Memory    | Burst handling | Complexity |
|---------------------|----------|-----------|----------------|------------|
| Token Bucket        | Good     | O(1)/user | Allows bursts  | O(1)       |
| Fixed Window        | Fair     | O(1)/user | 2x at boundary | O(1)       |
| Sliding Window Log  | Best     | O(N)/user | No burst       | O(N)       |
| Sliding Window Count| Good     | O(1)/user | Weighted       | O(1)       |

=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Strategy   → RateLimitStrategy (Token Bucket, Fixed Window, etc.)
  Facade     → RateLimiter
  Decorator  → can be used as middleware decorator
"""

if __name__ == "__main__":
    print("=== Token Bucket (5 tokens, 2/sec refill) ===")
    limiter = RateLimiter(TokenBucket(capacity=5, refill_rate=2))
    for i in range(8):
        result = limiter.check("user-1")
        print(f"  Request {i+1}: {'✅' if result.allowed else '❌'} (remaining: {result.remaining})")

    time.sleep(1)
    result = limiter.check("user-1")
    print(f"  After 1s: {'✅' if result.allowed else '❌'} (remaining: {result.remaining})")

    print("\n=== Fixed Window (3 req/sec) ===")
    limiter2 = RateLimiter(FixedWindowCounter(max_requests=3, window_seconds=1))
    for i in range(5):
        result = limiter2.check("user-2")
        print(f"  Request {i+1}: {'✅' if result.allowed else '❌'} (remaining: {result.remaining})")

    print("\n=== Sliding Window Log (3 req/sec) ===")
    limiter3 = RateLimiter(SlidingWindowLog(max_requests=3, window_seconds=1))
    for i in range(5):
        result = limiter3.check("user-3")
        print(f"  Request {i+1}: {'✅' if result.allowed else '❌'} (remaining: {result.remaining})")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: swap limiting algorithms (token
#   bucket, fixed/sliding window) behind one interface
#   https://refactoring.guru/design-patterns/strategy
# - Wikipedia -- Token bucket: burst-tolerant rate-limiting algorithm
#   https://en.wikipedia.org/wiki/Token_bucket
# - Wikipedia -- Leaky bucket: the smoothing counterpart to token
#   bucket
#   https://en.wikipedia.org/wiki/Leaky_bucket
# =============================================================================

"""
Phase 5, Problem 6: Rate Limiter
Key Patterns: Strategy, Decorator, Singleton

Design a rate limiter that:
- Multiple algorithms: Token Bucket, Sliding Window, Fixed Window
- Can be applied as a decorator to any function
- Tracks per-client rate limits
"""

# ============================================================================
# SOLUTION
# ============================================================================
import time
import functools
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from typing import Protocol


class RateLimitStrategy(ABC):
    @abstractmethod
    def allow_request(self, client_id: str) -> bool:
        pass

    @abstractmethod
    def reset(self, client_id: str) -> None:
        pass


class TokenBucket(RateLimitStrategy):
    def __init__(self, capacity=10, refill_rate=1.0):
        self._capacity = capacity
        self._refill_rate = refill_rate
        self._buckets = {}

    def _get_bucket(self, client_id):
        now = time.time()
        if client_id not in self._buckets:
            self._buckets[client_id] = {"tokens": self._capacity, "last_refill": now}
        bucket = self._buckets[client_id]
        elapsed = now - bucket["last_refill"]
        bucket["tokens"] = min(self._capacity, bucket["tokens"] + elapsed * self._refill_rate)
        bucket["last_refill"] = now
        return bucket

    def allow_request(self, client_id):
        bucket = self._get_bucket(client_id)
        if bucket["tokens"] >= 1:
            bucket["tokens"] -= 1
            return True
        return False

    def reset(self, client_id):
        self._buckets.pop(client_id, None)


class SlidingWindowLog(RateLimitStrategy):
    def __init__(self, max_requests=10, window_seconds=60):
        self._max = max_requests
        self._window = window_seconds
        self._logs = defaultdict(deque)

    def allow_request(self, client_id):
        now = time.time()
        log = self._logs[client_id]
        while log and log[0] < now - self._window:
            log.popleft()
        if len(log) < self._max:
            log.append(now)
            return True
        return False

    def reset(self, client_id):
        self._logs.pop(client_id, None)


class FixedWindow(RateLimitStrategy):
    def __init__(self, max_requests=10, window_seconds=60):
        self._max = max_requests
        self._window = window_seconds
        self._windows = {}

    def allow_request(self, client_id):
        now = time.time()
        window_start = int(now // self._window) * self._window
        key = (client_id, window_start)
        self._windows[key] = self._windows.get(key, 0) + 1
        return self._windows[key] <= self._max

    def reset(self, client_id):
        keys_to_remove = [k for k in self._windows if k[0] == client_id]
        for k in keys_to_remove:
            del self._windows[k]


def rate_limit(strategy: RateLimitStrategy, client_id_arg=0):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            cid = str(args[client_id_arg]) if len(args) > client_id_arg else "default"
            if not strategy.allow_request(cid):
                raise Exception(f"Rate limit exceeded for {cid}")
            return func(*args, **kwargs)
        return wrapper
    return decorator


if __name__ == "__main__":
    print("=== Rate Limiter ===\n")

    for name, strategy in [("Token Bucket", TokenBucket(5, 2.0)),
                           ("Sliding Window", SlidingWindowLog(5, 1.0)),
                           ("Fixed Window", FixedWindow(5, 1.0))]:
        print(f"\n--- {name} ---")
        for i in range(8):
            allowed = strategy.allow_request("user1")
            print(f"  Request {i+1}: {'✅' if allowed else '❌'}")

    print("\n--- Decorator Usage ---")
    limiter = TokenBucket(3, 1.0)

    @rate_limit(limiter)
    def api_call(client_id, data):
        return f"Processed {data} for {client_id}"

    for i in range(5):
        try:
            result = api_call("user1", f"request_{i}")
            print(f"  {result}")
        except Exception as e:
            print(f"  ❌ {e}")

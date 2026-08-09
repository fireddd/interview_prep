"""Extension 2 (Senior) — Response cache with single-flight (request coalescing).

Follow-up question 3 asks for response caching "at a band outside the breaker and retry". This
is that filter, plus the part the one-liner hides: what happens when N requests miss the *same*
key at the same instant. A plain cache turns one cold key into N upstream calls — and the
colder the cache, the more likely that is, so the cache stampedes hardest exactly when the
upstream is least able to take it. Single-flight makes the first miss the leader, parks the rest
on its result, and issues one call.

**The band is the design, again.** Filters sort ascending and lower numbers wrap higher ones, so
`RATE_LIMIT + 5` (35) puts the cache:

  * *inside* auth (20) and rate limit (30) — a hit still needs a valid key and still spends a
    quota token. A cache in front of auth is an authorization bypass; a cache in front of the
    quota is a free unmetered API for whoever finds a hot key.
  * *outside* retry (50), the breaker (60) and the envelope (70) — so a hit costs literally
    nothing downstream, and the stored body is the fully transformed one the client would have
    seen. This is what lets a hit be served *while the breaker is open*, which is most of the
    reason to want the cache at all.
  * *outside* the rewrite (40), so the key is the public path the client asked for, not the
    internal path the rewrite filter mutates `request.path` into.

`MisplacedCacheFilter` is the same class one band too deep (65, inside the breaker) and the demo
runs it as a control: with the breaker open, the deep cache never gets asked, so a request whose
answer is sitting in memory is answered 503. Nothing raises, nothing logs — it just quietly
stops being a cache during the one outage it was bought for.

Two more decisions worth stating:
  * **Followers inherit the leader's failure** rather than each retrying. Letting them retry
    reintroduces the stampede on the exact failure where the upstream is already sick, and the
    breaker inside would reject them anyway.
  * **Every hit is a fresh `GatewayResponse` over a deep-copied body.** Handing the same mutable
    object to every caller means one caller's response transformation silently rewrites the
    entry for everyone.

This is also the first filter here that actually takes a lock. The README names the rate limiter
and the breaker as racy on purpose; single-flight is different, because "exactly one call" is the
whole feature and a check-then-act with no lock does not have it.

Client contract delta:
  * `handle` may now answer from cache: a response the upstream did not produce for *this*
    request, up to `ttl` seconds stale, carrying `X-Cache: HIT`. Only GET, only 200.
  * A cached route can return 200 while its circuit is open. Freshness is traded for
    availability, bounded by the TTL.
  * Auth and quota are still enforced on a hit; a hit is not free to the caller, only to the
    upstream.
  * A route whose body varies by caller must be declared `private=True`; the default cache is
    shared across clients, which is the point and also the footgun.

    python3 problems/api-gateway/extension_2_response_cache.py
"""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass
from typing import Any, Callable

from solution import (
    AccessLogFilter,
    ApiGateway,
    ApiKeyAuthFilter,
    BreakerState,
    CircuitBreakerFilter,
    ErrorTranslationFilter,
    FakeClock,
    Filter,
    FilterOrder,
    GatewayError,
    GatewayRequest,
    GatewayResponse,
    Method,
    PathRewriteFilter,
    RateLimitFilter,
    ResponseEnvelopeFilter,
    RetryFilter,
    RouteBuilder,
    RouteTable,
    ServiceRegistry,
    Upstream,
    UpstreamError,
)


@dataclass(slots=True)
class _Entry:
    status: int
    body: Any
    headers: dict[str, str]
    expires_at: float


class _Call:
    """One in-flight upstream call that later arrivals may attach themselves to."""

    __slots__ = ("done", "entry", "error")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.entry: _Entry | None = None
        self.error: GatewayError | None = None


class ResponseCacheFilter(Filter):
    """TTL cache with request coalescing. Band 35: inside auth and quota, outside retry."""

    order, name = FilterOrder.RATE_LIMIT + 5, "cache"

    def __init__(self, ttl: float, clock: Callable[[], float], private: bool = False) -> None:
        self._ttl = ttl
        self._clock = clock
        self._private = private
        self._entries: dict[tuple[Any, ...], _Entry] = {}
        self._inflight: dict[tuple[Any, ...], _Call] = {}
        self.cv = threading.Condition()  # guards both dicts and `waiting`
        self.hits = self.misses = self.coalesced = 0
        self.waiting = 0  # followers currently parked; the demo watches this

    def _key(self, request: GatewayRequest) -> tuple[Any, ...]:
        # request.path is still the *public* path here: the rewrite filter is at band 40, inside.
        who = request.client_id if self._private else "*"
        return (request.method, request.path, who)

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        if request.method is not Method.GET:
            return nxt(request)
        key = self._key(request)

        with self.cv:
            entry = self._entries.get(key)
            if entry is not None and entry.expires_at > self._clock():
                self.hits += 1
                return self._render(entry, "HIT")
            self._entries.pop(key, None)  # expired: drop it rather than serve it
            call = self._inflight.get(key)
            if call is None:
                call, leader = _Call(), True
                self._inflight[key] = call
                self.misses += 1
            else:
                leader = False
                self.coalesced += 1
                self.waiting += 1
                self.cv.notify_all()

        if not leader:
            call.done.wait()
            with self.cv:
                self.waiting -= 1
                self.cv.notify_all()
            if call.error is not None:
                raise call.error  # the leader's failure, not a second trip upstream
            assert call.entry is not None
            return self._render(call.entry, "HIT-COALESCED")

        try:
            response = nxt(request)
        except GatewayError as exc:
            call.error = exc
            raise
        else:
            if response.status == 200:
                call.entry = _Entry(response.status, response.body, dict(response.headers),
                                    self._clock() + self._ttl)
            else:  # a 4xx/5xx that came back as a response, not an exception: do not store it
                call.error = UpstreamError(f"uncacheable status {response.status}")
            return self._render(call.entry, "MISS") if call.entry else response
        finally:
            with self.cv:
                self._inflight.pop(key, None)
                if call.entry is not None:
                    self._entries[key] = call.entry
            call.done.set()  # release the followers only after the entry is published

    @staticmethod
    def _render(entry: _Entry, marker: str) -> GatewayResponse:
        # Fresh object, deep-copied body: callers below may mutate what they are handed.
        headers = dict(entry.headers)
        headers["X-Cache"] = marker
        return GatewayResponse(entry.status, copy.deepcopy(entry.body), headers)


class MisplacedCacheFilter(ResponseCacheFilter):
    """Identical code, band 65 — inside retry and inside the breaker. The control group."""

    order, name = FilterOrder.CIRCUIT_BREAK + 5, "cache-inner"


class ControllableUpstream(Upstream):
    """Fails when told to, and can be held inside `handle` by a gate so the demo can pile
    concurrent requests onto one in-flight call without a single sleep."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.fail = False
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def handle(self, request: GatewayRequest) -> GatewayResponse:
        self.calls += 1
        self.entered.set()
        if self.gate is not None:
            self.gate.wait()
        if self.fail:
            raise UpstreamError(f"{self.name} unavailable (call {self.calls})")
        return GatewayResponse(200, {"served_by": self.name, "path": request.path,
                                     "n": self.calls}, {"X-Upstream": self.name})


def build(clock: FakeClock) -> tuple[ApiGateway, dict[str, Any]]:
    reports = ControllableUpstream("reports-1")
    inner = ControllableUpstream("reports-2")
    profile = ControllableUpstream("profile-1")
    hot = ControllableUpstream("hot-1")

    registry = ServiceRegistry()
    registry.register("reports", [reports])
    registry.register("inner", [inner])
    registry.register("profile", [profile])
    registry.register("hot", [hot])

    cache = ResponseCacheFilter(ttl=30.0, clock=clock)
    deep = MisplacedCacheFilter(ttl=30.0, clock=clock)
    private = ResponseCacheFilter(ttl=30.0, clock=clock, private=True)
    hot_cache = ResponseCacheFilter(ttl=30.0, clock=clock)
    breaker = CircuitBreakerFilter(threshold=2, cooldown=5.0, clock=clock)
    deep_breaker = CircuitBreakerFilter(threshold=2, cooldown=5.0, clock=clock)
    retry = RetryFilter(attempts=2, sleeper=lambda _: None)
    tight = RateLimitFilter(capacity=3, refill_per_second=0.0, clock=clock)

    table = RouteTable()
    table.add(RouteBuilder("/api/reports/{rid}", "reports").named("reports")
              .rewrite("/internal/reports/{rid}")
              .filter(cache, PathRewriteFilter(), retry, breaker,
                      ResponseEnvelopeFilter()).build())
    table.add(RouteBuilder("/api/inner/{rid}", "inner").named("inner")
              .filter(deep, retry, deep_breaker, ResponseEnvelopeFilter()).build())
    table.add(RouteBuilder("/api/me", "profile").named("profile")
              .filter(private).build())
    table.add(RouteBuilder("/api/hot", "hot").named("hot")
              .filter(hot_cache, tight).build())

    log, errors = AccessLogFilter(), ErrorTranslationFilter()
    auth = ApiKeyAuthFilter({"key-ada": "ada", "key-grace": "grace"})
    limiter = RateLimitFilter(capacity=100, refill_per_second=0.0, clock=clock)
    gateway = ApiGateway(table, registry, globals_=[log, errors, auth, limiter])
    return gateway, {"cache": cache, "deep": deep, "private": private, "retry": retry,
                     "breaker": breaker, "deep_breaker": deep_breaker, "reports": reports,
                     "inner": inner, "profile": profile, "log": log, "hot": hot,
                     "hot_cache": hot_cache}


def get(path: str, key: str = "key-ada") -> GatewayRequest:
    return GatewayRequest(Method.GET, path, {"X-Api-Key": key})


def concurrently(gateway: ApiGateway, requests: list[GatewayRequest],
                 ) -> tuple[list[threading.Thread], list[GatewayResponse | None]]:
    out: list[GatewayResponse | None] = [None] * len(requests)

    def run(i: int, request: GatewayRequest) -> None:
        out[i] = gateway.handle(request)

    threads = [threading.Thread(target=run, args=(i, r)) for i, r in enumerate(requests)]
    for t in threads:
        t.start()
    return threads, out


def main() -> None:
    clock = FakeClock()
    gateway, parts = build(clock)
    cache, reports = parts["cache"], parts["reports"]

    print("== cold miss, then a hit that never reaches the upstream ==")
    first = gateway.handle(get("/api/reports/7"))
    assert first.status == 200 and first.headers["X-Cache"] == "MISS", first
    # Stored outside the envelope filter, so the entry is what the client sees, envelope and all.
    assert first.body == {"data": {"served_by": "reports-1", "path": "/internal/reports/7",
                                   "n": 1}, "route": "/internal/reports/7"}, first.body
    second = gateway.handle(get("/api/reports/7"))
    assert second.headers["X-Cache"] == "HIT" and second.body == first.body, second
    assert reports.calls == 1, reports.calls
    assert parts["retry"].retries == 0
    print(f"  MISS then HIT, upstream calls={reports.calls}, key was the public path")

    print("\n== a hit is free for the upstream, not for the caller ==")
    hot = parts["hot"]  # /api/hot carries a route-level quota of 3
    marks = [gateway.handle(get("/api/hot")).headers["X-Cache"] for _ in range(3)]
    assert marks == ["MISS", "HIT", "HIT"], marks
    limited = gateway.handle(get("/api/hot"))
    assert limited.status == 429, limited
    assert hot.calls == 1, hot.calls
    print(f"  {marks} then {limited.status}: two hits still cost two tokens, "
          f"upstream calls={hot.calls}")

    print("\n== N concurrent misses on one key => one upstream call ==")
    reports.gate, reports.entered = threading.Event(), threading.Event()
    threads, out = concurrently(gateway, [get("/api/reports/9") for _ in range(5)])
    reports.entered.wait(timeout=5)
    with cache.cv:
        assert cache.cv.wait_for(lambda: cache.waiting == 4, timeout=5), cache.waiting
    parked = cache.waiting
    reports.gate.set()
    for t in threads:
        t.join(timeout=5)
    assert parked == 4, parked
    assert reports.calls == 2, reports.calls          # the one cold call for /9, and nothing else
    assert cache.misses == 2 and cache.coalesced == 4, (cache.misses, cache.coalesced)
    bodies = [r.body for r in out]                    # type: ignore[union-attr]
    assert all(b == bodies[0] for b in bodies), bodies
    assert bodies[0]["data"]["n"] == 2, bodies[0]
    print(f"  5 requests, {parked} parked on the leader, {reports.calls - 1} upstream call, "
          f"all 5 bodies identical")

    print("\n== followers inherit the leader's failure instead of re-stampeding ==")
    reports.fail = True
    reports.gate, reports.entered = threading.Event(), threading.Event()
    before = reports.calls
    threads, out = concurrently(gateway, [get("/api/reports/13") for _ in range(3)])
    reports.entered.wait(timeout=5)
    with cache.cv:
        assert cache.cv.wait_for(lambda: cache.waiting == 2, timeout=5), cache.waiting
    reports.gate.set()
    for t in threads:
        t.join(timeout=5)
    assert [r.status for r in out] == [502, 502, 502], out   # type: ignore[union-attr]
    # 2 upstream calls, not 6: the leader's own retry attempts, and none from the followers.
    assert reports.calls - before == 2, reports.calls - before
    assert parts["breaker"].state is BreakerState.OPEN, parts["breaker"].state
    print(f"  3 requests, {reports.calls - before} upstream calls, all 502, breaker now "
          f"{parts['breaker'].state.value}")

    print("\n== and this is what the band buys: a hit served through an open circuit ==")
    reports.gate = None
    warm = gateway.handle(get("/api/reports/7"))
    assert warm.status == 200 and warm.headers["X-Cache"] == "HIT", warm
    cold = gateway.handle(get("/api/reports/99"))
    assert cold.status == 503 and cold.body["type"] == "CircuitOpenError", cold
    print(f"  /api/reports/7 -> {warm.status} from cache, /api/reports/99 -> {cold.status}")

    print("\n== control: the same cache one band too deep (inside the breaker) ==")
    deep, inner = parts["deep"], parts["inner"]
    assert gateway.handle(get("/api/inner/7")).headers["X-Cache"] == "MISS"
    assert gateway.handle(get("/api/inner/7")).headers["X-Cache"] == "HIT"
    inner.fail = True
    assert gateway.handle(get("/api/inner/8")).status == 502
    assert parts["deep_breaker"].state is BreakerState.OPEN
    hits_before = deep.hits
    stale = gateway.handle(get("/api/inner/7"))
    # The entry is still there and still fresh. The breaker wraps the cache, so nobody asks.
    assert stale.status == 503 and stale.body["type"] == "CircuitOpenError", stale
    assert deep.hits == hits_before, "the deep cache was never consulted"
    print(f"  entry present and unexpired, answer {stale.status} — cache consulted "
          f"{deep.hits - hits_before} times")

    print("\n== a private route keys on the caller; a shared one must not carry tenant data ==")
    profile = parts["profile"]
    assert gateway.handle(get("/api/me")).status == 200 and profile.calls == 1
    assert gateway.handle(get("/api/me", key="key-grace")).status == 200 and profile.calls == 2
    assert gateway.handle(get("/api/me")).headers["X-Cache"] == "HIT" and profile.calls == 2
    print(f"  ada and grace do not share an entry: upstream calls={profile.calls}")

    print("\n== TTL bounds the staleness, and a hit cannot be poisoned by its caller ==")
    hit = gateway.handle(get("/api/reports/7"))
    hit.body["data"]["served_by"] = "tampered"
    assert gateway.handle(get("/api/reports/7")).body["data"]["served_by"] == "reports-1"
    reports.fail = False
    clock.advance(31.0)  # past the TTL, and past the breaker's cooldown
    before = reports.calls
    expired = gateway.handle(get("/api/reports/7"))
    # An expired entry is dropped, not served: the request goes downstream again, which here
    # also happens to be the breaker's half-open probe.
    assert expired.status == 200 and expired.headers["X-Cache"] == "MISS", expired
    assert reports.calls == before + 1, reports.calls
    assert parts["breaker"].state is BreakerState.CLOSED, parts["breaker"].state
    print(f"  poisoning a hit did not touch the entry; after 31s the entry expired and was "
          f"refetched (upstream calls {before} -> {reports.calls})")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()

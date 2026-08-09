"""Extension 3 (Staff) — What the gateway is allowed to retry, and what it demands in return.

`RetryFilter` decides whether to replay a request by asking `Method.idempotent`. That property
is a statement about the HTTP specification, not about the service on the other end of the
socket, and the gateway does not own that service. So the shipped rule is wrong in both
directions:

  * It **replays PUT and DELETE on faith.** `PUT /pay/{order}` gets retried because the RFC says
    PUT ought to be idempotent. If the handler behind it appends a charge row, the customer is
    billed twice and — because `handle` never raises — the client is handed a 200 and never
    learns. The demo below runs exactly that and asserts the double charge.
  * It **refuses POST and calls that safety.** Refusing only moves the retry somewhere the
    gateway cannot see: the client gets a 502, the client retries, the charge lands twice
    anyway. A 502 on a write is not "it did not happen", it is "I do not know", and the shipped
    contract never says so.

The real question is not which *verb* is safe but which *failure* is. Two failures wear the same
502:

  * **Not delivered** — connection refused, no healthy instance, rejected before the handler ran.
    The write provably did not happen, so replaying it is safe for any verb, POST included.
  * **Ambiguous** — a timeout, or a socket closed mid-response (and extension 1's
    `DeadlineExceededError` is an `UpstreamError`, so adding timeouts *widened* this class).
    The effect may or may not have been applied. Nothing the gateway can observe distinguishes
    the two, and no amount of care on the gateway's side can.

**The resolution.** The gateway cannot make a write idempotent; only the upstream can. What the
gateway *can* guarantee is that every attempt at one logical request is indistinguishable to the
upstream, so a cooperating upstream can collapse them. So:

  1. Retryability is a property of the failure and the route's declared upstream capability, not
     of the verb. Safe verbs (GET) replay freely; a `NotDeliveredError` replays for any verb.
  2. An ambiguous failure on a write is replayed **only** when the request carries an
     `Idempotency-Key` and the route declares `upstream_dedupes=True`. Otherwise the gateway
     fails closed — one attempt, 502, `refused` incremented. It will not replay work it cannot
     identify.
  3. A write route may **require** a client key: no key, no forwarding. That is a new 400 and it
     is a deliberate break of the old contract, which promised a failed POST came back 502 with
     the retry counter untouched. Some POSTs now never reach the upstream at all. The gateway
     stops pretending it can silently absorb this risk and pushes it to the only party that can
     name the logical request — the caller.

**The band is the whole design, again.** `IdempotencyFilter` sits at `AUTHENTICATE + 5` (25),
*outside* `RETRY` (50). Filters sort ascending and lower numbers wrap higher ones, so the key is
stamped once per logical request and `RetryFilter`'s per-attempt `request.copy()` carries it
unchanged into every attempt. Put the same filter at 55 — inside retry, which is where "generate
a key just before we call the upstream" naturally lands — and every attempt mints a *fresh* key,
the upstream's dedupe table never matches, and you double-charge with a fully wired idempotency
system. Nothing raises. `/pay/v3` in the demo is that mistake, asserted.

**The honest limitation.** A gateway-minted key (`mint=True`, for legacy clients that cannot send
one) makes the gateway's *own* retries safe and nothing else. A client that retries after a 502
sends a new logical request and gets a new minted key, so it double-charges. `/pay/v4` asserts
that too, because the difference between "safe against my retries" and "safe against yours" is
the whole reason idempotency keys are the client's job.

Client contract delta:
  * `handle` may now answer **400 `IdempotencyKeyRequiredError`** — a write to a key-required
    route with no `Idempotency-Key` header is rejected before any upstream work.
  * Retries are no longer derived from `Method.idempotent`. A POST *is* retried when the failure
    is `NotDeliveredError` or when a key plus a dedupe-capable upstream make replay observable;
    a PUT is *not* retried on a route that declares neither.
  * New guarantee, deliberately narrow: **all attempts at one request reach the upstream under
    one idempotency key.** At-most-once billing is a joint promise — the gateway supplies the
    identity, the upstream must store the key in the same transaction as the effect. The gateway
    alone cannot promise it, and this contract says so rather than implying otherwise.

    python3 problems/api-gateway/extension_3_idempotency.py
"""
from __future__ import annotations

from typing import Any, Callable

from solution import (
    AccessLogFilter,
    ApiGateway,
    CircuitOpenError,
    ErrorTranslationFilter,
    FakeClock,
    Filter,
    FilterOrder,
    GatewayError,
    GatewayRequest,
    GatewayResponse,
    Method,
    RetryFilter,
    RouteBuilder,
    RouteTable,
    ServiceRegistry,
    Upstream,
    UpstreamError,
)

KEY_HEADER = "Idempotency-Key"


class IdempotencyKeyRequiredError(GatewayError):
    """400: this route will not forward a write it cannot name."""

    status = 400


class NotDeliveredError(UpstreamError):
    """The request provably never reached the handler, so replaying it applies nothing twice.

    A subclass of `UpstreamError` so the breaker still counts it — an unreachable instance is
    exactly what a breaker exists for — while the retry filter can tell it apart from the
    ambiguous 502 it is otherwise indistinguishable from.
    """


class IdempotencyFilter(Filter):
    """Stamps one key per logical request. Band 25: outside RETRY (50), which is the point."""

    order, name = FilterOrder.AUTHENTICATE + 5, "idempotency"

    def __init__(self, mint: bool = False) -> None:
        self._mint = mint
        self.minted = 0
        self.rejected = 0

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        if request.method is Method.GET:  # safe verb: replay changes nothing, needs no key
            return nxt(request)
        if not request.headers.get(KEY_HEADER):
            if not self._mint:
                self.rejected += 1
                raise IdempotencyKeyRequiredError(
                    f"{request.method.value} {request.path} requires an {KEY_HEADER} header")
            self.minted += 1
            # Deterministic, and deliberately gateway-scoped: it identifies this arrival, not
            # the caller's intent, so it cannot survive a client-side retry.
            request.headers[KEY_HEADER] = f"gw-{self.minted}"
        return nxt(request)


class MisplacedIdempotencyFilter(IdempotencyFilter):
    """Identical code at band 55 — inside the retry loop. The control group."""

    order, name = FilterOrder.RETRY + 5, "idempotency-inner"


class SafeRetryFilter(RetryFilter):
    """Retries on the failure and the route's declared capability, never on the verb."""

    order, name = FilterOrder.RETRY, "safe-retry"

    def __init__(self, attempts: int = 3, sleeper: Callable[[float], None] = lambda _: None,
                 upstream_dedupes: bool = False) -> None:
        super().__init__(attempts, sleeper)
        self._dedupes = upstream_dedupes
        self.refused = 0

    def _may_replay(self, request: GatewayRequest, exc: UpstreamError) -> bool:
        if isinstance(exc, NotDeliveredError):
            return True                       # it did not happen; any verb may be replayed
        if request.method is Method.GET:
            return True                       # safe verb; a read has nothing to duplicate
        return self._dedupes and bool(request.headers.get(KEY_HEADER))

    def apply(self, request: GatewayRequest,
              nxt: Callable[[GatewayRequest], GatewayResponse]) -> GatewayResponse:
        last: UpstreamError | None = None
        for attempt in range(1, self._attempts + 1):
            try:
                return nxt(request.copy())    # the copy carries the key stamped at band 25
            except CircuitOpenError:
                raise                         # a decision, not a transient failure
            except UpstreamError as exc:
                last = exc
                if attempt >= self._attempts:
                    break
                if not self._may_replay(request, exc):
                    self.refused += 1         # fail closed: unidentifiable work is not replayed
                    break
                self.retries += 1
                self._sleep(0.001 * attempt)
        raise last  # type: ignore[misc]


class Ledger(Upstream):
    """A payments service. Charges are appended, so a replay is a second charge unless the
    service dedupes — and a dedupe table only helps if it is written in the same transaction as
    the charge, which is why `seen` is populated *before* the ambiguous failure is raised."""

    def __init__(self, name: str, dedupes: bool = False, ambiguous_on: frozenset[int] = frozenset(),
                 undelivered_on: frozenset[int] = frozenset()) -> None:
        super().__init__(name)
        self._dedupes = dedupes
        self._ambiguous = ambiguous_on
        self._undelivered = undelivered_on
        self.charges: list[tuple[str, int, str]] = []
        self._seen: dict[str, dict[str, Any]] = {}

    @property
    def total(self) -> int:
        return sum(amount for _, amount, _ in self.charges)

    def handle(self, request: GatewayRequest) -> GatewayResponse:
        self.calls += 1
        if self.calls in self._undelivered:
            raise NotDeliveredError(f"{self.name}: connection refused (call {self.calls})")
        key = request.headers.get(KEY_HEADER, "")
        if self._dedupes and key and key in self._seen:
            return GatewayResponse(200, {**self._seen[key], "replayed": True})
        order, amount = request.body["order"], request.body["amount"]
        self.charges.append((order, amount, key or "<none>"))
        receipt = {"charge_id": len(self.charges), "order": order, "amount": amount,
                   "replayed": False}
        if self._dedupes and key:
            self._seen[key] = receipt
        if self.calls in self._ambiguous:
            # The charge is committed; the response is what got lost. This is the failure the
            # verb cannot tell you about.
            raise UpstreamError(f"{self.name}: timed out after committing charge {len(self.charges)}")
        return GatewayResponse(200, receipt)


def build() -> tuple[ApiGateway, dict[str, Any]]:
    naive = Ledger("naive", dedupes=False, ambiguous_on=frozenset({1, 3}))
    smart = Ledger("smart", dedupes=True, ambiguous_on=frozenset({1}))
    misbanded = Ledger("misbanded", dedupes=True, ambiguous_on=frozenset({1}))
    legacy = Ledger("legacy", dedupes=True, ambiguous_on=frozenset({1}))
    flaky = Ledger("flaky", dedupes=False, undelivered_on=frozenset({1}))
    unnamed = Ledger("unnamed", dedupes=True, ambiguous_on=frozenset({1}))

    registry = ServiceRegistry()
    for service, upstream in [("naive", naive), ("smart", smart), ("misbanded", misbanded),
                              ("legacy", legacy), ("flaky", flaky), ("unnamed", unnamed)]:
        registry.register(service, [upstream])

    stock_retry = RetryFilter(attempts=2, sleeper=lambda _: None)
    misbanded_retry = RetryFilter(attempts=2, sleeper=lambda _: None)
    keys = IdempotencyFilter()
    minting = IdempotencyFilter(mint=True)
    inner_keys = MisplacedIdempotencyFilter(mint=True)
    safe = SafeRetryFilter(attempts=2, upstream_dedupes=True)
    legacy_retry = SafeRetryFilter(attempts=2, upstream_dedupes=True)
    unguarded = SafeRetryFilter(attempts=2, upstream_dedupes=True)
    delivery = SafeRetryFilter(attempts=2, upstream_dedupes=False)

    table = RouteTable()
    writes = (Method.POST, Method.PUT)
    table.add(RouteBuilder("/pay/v1", "naive").named("as-shipped")
              .methods(*writes).filter(stock_retry).build())
    table.add(RouteBuilder("/pay/v2", "smart").named("key-required")
              .methods(*writes).filter(keys, safe).build())
    table.add(RouteBuilder("/pay/v3", "misbanded").named("key-minted-too-deep")
              .methods(*writes).filter(inner_keys, misbanded_retry).build())
    table.add(RouteBuilder("/pay/v4", "legacy").named("key-minted-by-gateway")
              .methods(*writes).filter(minting, legacy_retry).build())
    table.add(RouteBuilder("/pay/v5", "flaky").named("not-delivered")
              .methods(*writes).filter(delivery).build())
    table.add(RouteBuilder("/pay/v6", "unnamed").named("no-key-filter")
              .methods(*writes).filter(unguarded).build())

    log, errors = AccessLogFilter(), ErrorTranslationFilter()
    gateway = ApiGateway(table, registry, globals_=[log, errors])
    return gateway, {"naive": naive, "smart": smart, "misbanded": misbanded, "legacy": legacy,
                     "flaky": flaky, "unnamed": unnamed, "stock_retry": stock_retry,
                     "keys": keys, "minting": minting, "inner_keys": inner_keys, "safe": safe,
                     "unguarded": unguarded, "delivery": delivery, "log": log}


def pay(path: str, order: str, amount: int = 100, key: str | None = None,
        method: Method = Method.POST) -> GatewayRequest:
    headers = {KEY_HEADER: key} if key else {}
    return GatewayRequest(method, path, headers, {"order": order, "amount": amount})


def main() -> None:
    gateway, parts = build()

    print("== as shipped: PUT is retried on faith, and the customer pays twice ==")
    naive = parts["naive"]
    response = gateway.handle(pay("/pay/v1", "A-1", method=Method.PUT))
    assert response.status == 200, response          # the client is told it worked
    assert parts["stock_retry"].retries == 1
    assert len(naive.charges) == 2 and naive.total == 200, naive.charges
    print(f"  200 to the client, ledger holds {len(naive.charges)} charges totalling "
          f"{naive.total} — and nothing raised, so nobody finds out")

    print("\n== refusing POST is not safety, it just moves the retry out of view ==")
    before, retries = len(naive.charges), parts["stock_retry"].retries
    first = gateway.handle(pay("/pay/v1", "A-2"))
    assert first.status == 502 and parts["stock_retry"].retries == retries, first
    # The charge landed anyway — 502 means "I do not know", not "it did not happen". The client
    # cannot tell those apart either, so it retries, and duplicates the charge the gateway
    # politely declined to duplicate itself.
    second = gateway.handle(pay("/pay/v1", "A-2"))
    assert second.status == 200, second
    assert [c[0] for c in naive.charges[before:]] == ["A-2", "A-2"], naive.charges
    print(f"  502 with the retry counter untouched, exactly as promised — and A-2 is charged "
          f"twice, once by the failed call and once by the client's own replay")

    print("\n== the design: one key, all attempts, one charge ==")
    smart = parts["smart"]
    response = gateway.handle(pay("/pay/v2", "B-1", key="ord-B-1"))
    assert response.status == 200 and response.body["replayed"] is True, response.body
    assert parts["safe"].retries == 1, parts["safe"].retries
    # The hard part, asserted: the upstream was called twice under one key and charged once.
    assert smart.calls == 2 and len(smart.charges) == 1 and smart.total == 100, smart.charges
    assert smart.charges[0][2] == "ord-B-1", smart.charges
    print(f"  {smart.calls} upstream calls, {len(smart.charges)} charge, total {smart.total}; "
          f"the retry came back as a replayed receipt")
    gateway.handle(pay("/pay/v2", "B-1", key="ord-B-1"))  # the client's own retry, same key
    assert len(smart.charges) == 1 and smart.total == 100, smart.charges
    print(f"  the client's own retry with the same key: still {len(smart.charges)} charge")

    print("\n== a write with no key is refused before any upstream work ==")
    before = smart.calls
    response = gateway.handle(pay("/pay/v2", "B-2"))
    assert response.status == 400, response
    assert response.body["type"] == "IdempotencyKeyRequiredError", response.body
    assert smart.calls == before, "a rejected write must not reach the upstream"
    assert parts["keys"].rejected == 1
    print(f"  {response.status} {response.body['error']} (upstream never called)")

    print("\n== the band trap: the same key filter one band too deep ==")
    misbanded = parts["misbanded"]
    response = gateway.handle(pay("/pay/v3", "C-1", method=Method.PUT))
    assert response.status == 200, response
    assert parts["inner_keys"].minted == 2, parts["inner_keys"].minted
    # Dedupe-capable upstream, idempotency filter wired, keys on every request — and two
    # charges, because each attempt minted its own key inside the retry loop.
    assert len(misbanded.charges) == 2 and misbanded.total == 200, misbanded.charges
    assert [c[2] for c in misbanded.charges] == ["gw-1", "gw-2"], misbanded.charges
    print(f"  keys minted per attempt {[c[2] for c in misbanded.charges]} -> "
          f"{len(misbanded.charges)} charges, total {misbanded.total}")

    print("\n== a gateway-minted key is safe against the gateway's retry, not the client's ==")
    legacy = parts["legacy"]
    gateway.handle(pay("/pay/v4", "D-1"))
    assert len(legacy.charges) == 1 and legacy.charges[0][2] == "gw-1", legacy.charges
    gateway.handle(pay("/pay/v4", "D-1"))  # same logical payment, second arrival
    assert len(legacy.charges) == 2, legacy.charges
    assert [c[2] for c in legacy.charges] == ["gw-1", "gw-2"], legacy.charges
    print(f"  gateway retry deduped; the client's replay minted gw-2 and charged again — "
          f"only the caller can name the intent")

    print("\n== a POST that provably never landed is retried, verb notwithstanding ==")
    flaky = parts["flaky"]
    response = gateway.handle(pay("/pay/v5", "E-1"))
    assert response.status == 200, response
    assert parts["delivery"].retries == 1 and parts["delivery"].refused == 0
    assert flaky.calls == 2 and len(flaky.charges) == 1, flaky.charges
    print(f"  NotDeliveredError -> replayed a POST with no key at all, "
          f"{len(flaky.charges)} charge from {flaky.calls} calls")

    print("\n== and an ambiguous failure it cannot identify is not replayed ==")
    unnamed = parts["unnamed"]
    response = gateway.handle(pay("/pay/v6", "F-1"))
    assert response.status == 502, response
    assert parts["unguarded"].refused == 1 and parts["unguarded"].retries == 0
    assert unnamed.calls == 1 and len(unnamed.charges) == 1, unnamed.charges
    print(f"  {response.status} after one attempt; the gateway fails closed rather than "
          f"replay work it cannot name")

    print("\n== access log ==")
    for line in parts["log"].entries:
        print(f"  {line}")
    assert [int(e.rsplit(" ", 1)[1]) for e in parts["log"].entries] == [
        200, 502, 200, 200, 200, 400, 200, 200, 200, 200, 502], parts["log"].entries

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

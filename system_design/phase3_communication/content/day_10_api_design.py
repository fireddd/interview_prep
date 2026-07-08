"""
=============================================================================
Day 10 — API Design: REST, Pagination, Idempotency, Versioning
=============================================================================

Probed at: Stripe, Amazon, Uber, Google, Shopify — any product-backend loop.

An interviewer asking you to "design the API" is testing whether you can turn a
domain into RESOURCES, pick the right STATUS CODES, paginate at scale, make
writes SAFE TO RETRY, and evolve the surface without breaking clients. Below is
the theory plus a small IN-PROCESS MODEL: a cursor (keyset) paginator over a
dataset, and an idempotent request handler that dedups by key. No real HTTP —
we model the request/response contract with plain Python so every claim runs.

-----------------------------------------------------------------------------
REST RESOURCE MODELING
-----------------------------------------------------------------------------
Model NOUNS (resources), not verbs. The HTTP method IS the verb.

    Collection:  /users                GET (list)   POST (create)
    Item:        /users/{id}           GET (read)   PUT/PATCH (update) DELETE
    Sub-resource:/users/{id}/orders    GET (list a user's orders)

- PUT = full replace, must be IDEMPOTENT (same body, same end-state).
- PATCH = partial update (not required idempotent, but usually is).
- POST = create / non-idempotent action (each call is a new effect) — this is
  the one that needs idempotency KEYS to be safe on retry.

-----------------------------------------------------------------------------
STATUS CODES THE INTERVIEWER WANTS YOU TO GET RIGHT
-----------------------------------------------------------------------------
    2xx success        200 OK, 201 Created (+ Location), 202 Accepted (async),
                       204 No Content (delete)
    3xx redirect       301/308 moved, 304 Not Modified (caching)
    4xx client error   400 bad request, 401 unauthenticated, 403 forbidden,
                       404 not found, 409 conflict (dup / version clash),
                       422 unprocessable (semantic), 429 too many requests
    5xx server error   500 internal, 502/503/504 upstream/unavailable/timeout

Gotchas: 401 = "who are you?" (authN), 403 = "I know you, no" (authZ). 409 is
the idempotency/conflict code. 429 carries Retry-After. NEVER return 200 with an
error body — clients and proxies key ret/cache behavior off the STATUS.

-----------------------------------------------------------------------------
PAGINATION — OFFSET vs CURSOR (KEYSET). WHY CURSOR WINS AT SCALE.
-----------------------------------------------------------------------------
OFFSET pagination:  LIMIT 20 OFFSET 10000
  The engine must WALK and DISCARD the first 10000 rows to return page 501 —
  O(offset) per page, so deep pages get linearly slower (the classic
  "OFFSET 1,000,000" table scan). And if a row is inserted/deleted while a user
  pages, the window SHIFTS: they see a duplicate or skip a row.

CURSOR / KEYSET pagination:  WHERE (id) > :last_id ORDER BY id LIMIT 20
  You remember the last row's SORT KEY and ask for "the next 20 AFTER this".
  With an index on the sort key each page is an O(log n) SEEK + a range scan —
  cost is INDEPENDENT of how deep you are. Inserts before your cursor don't
  shift your window. The tradeoff: no random "jump to page 500" (you can only
  go next/prev), and the cursor must be a STABLE, UNIQUE, ORDERED key (use a
  tiebreaker like (created_at, id) when the sort column isn't unique).

    offset:  [====================.........] discard 10k, then read 20
    cursor:  index-seek to last_id ------->| read the next 20   (flat cost)

-----------------------------------------------------------------------------
IDEMPOTENCY — SAFE RETRIES FOR NON-IDEMPOTENT WRITES
-----------------------------------------------------------------------------
The network can drop a RESPONSE after the server already did the work. The
client retries. Without protection, "POST /charges" charges the card twice.

Fix (Stripe's model): the client sends an IDEMPOTENCY-KEY header (a UUID it
generates per logical operation). The server stores key -> saved response the
FIRST time. On a retry with the same key it REPLAYS the stored response instead
of re-executing. Same key + different body = 409 (the key is being reused
wrongly). Keys expire after a window (e.g. 24h). This turns an at-least-once
delivery into effectively-once EFFECT.

-----------------------------------------------------------------------------
VERSIONING
-----------------------------------------------------------------------------
- URL path:   /v1/users, /v2/users        (visible, easy to route, coarse)
- Header:     Accept: application/vnd.api+json; version=2   (clean URLs)
- Date-based: Stripe pins each account to the version it signed up on.
Rule: ADD fields freely (backward compatible); never REMOVE/RENAME/retype a
field in the same version. Breaking changes => a new version.

-----------------------------------------------------------------------------
REST vs gRPC vs GraphQL — THE TRADEOFF TABLE
-----------------------------------------------------------------------------
REST/JSON  : ubiquitous, cacheable (HTTP verbs+status), human-debuggable, but
             over/under-fetching and many round-trips for nested data.
gRPC/proto : binary + HTTP/2 multiplexing + streaming => low latency/high
             throughput for INTERNAL service-to-service; needs codegen, not
             browser-native, harder to eyeball on the wire. HFT-adjacent: use
             it east-west, not for public APIs.
GraphQL    : client asks for EXACTLY the fields it needs in ONE request (kills
             over/under-fetch, great for varied mobile/web clients); but caching
             is hard (everything is POST /graphql), and a naive resolver invites
             the N+1 query problem and expensive arbitrary queries.
Pick: public/edge + cache => REST; internal low-latency => gRPC; aggregating
many resources for diverse frontends => GraphQL.
=============================================================================
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# =============================================================================
# CURSOR (KEYSET) PAGINATION — importable, deterministic helper
# =============================================================================

@dataclass
class Page:
    """One page of results plus the cursor to fetch the next page."""
    items: list[dict]
    next_cursor: Optional[str]  # None => no more pages


def _encode_cursor(last_id: int) -> str:
    """Opaque, URL-safe cursor. Real APIs sign/encrypt this; we just base64 it
    so clients treat it as opaque and don't hand-craft offsets."""
    raw = json.dumps({"after_id": last_id}).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(cursor: str) -> int:
    raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
    return int(json.loads(raw)["after_id"])


def cursor_paginate(rows: list[dict], limit: int,
                    cursor: Optional[str] = None,
                    key: str = "id") -> Page:
    """Keyset pagination over `rows` sorted ascending by `key`.

    Returns up to `limit` items strictly AFTER the cursor's key. Cost model in a
    real DB: an index SEEK to the cursor key + a range scan of `limit` rows,
    independent of how deep the page is (unlike OFFSET). Here we model the same
    contract in memory. `rows` must be sorted by `key`.
    """
    after_id = _decode_cursor(cursor) if cursor is not None else None
    # The "index seek": jump to the first row whose key > after_id.
    window = [r for r in rows if after_id is None or r[key] > after_id]
    page_items = window[:limit]
    has_more = len(window) > limit
    next_cursor = _encode_cursor(page_items[-1][key]) if (page_items and has_more) else None
    return Page(items=page_items, next_cursor=next_cursor)


def offset_paginate(rows: list[dict], limit: int, offset: int) -> list[dict]:
    """Offset pagination for comparison. Note the model cost: to return the
    page we conceptually WALK `offset` rows before yielding — O(offset)."""
    return rows[offset:offset + limit]


# =============================================================================
# IDEMPOTENT REQUEST HANDLER — dedup by Idempotency-Key
# =============================================================================

class IdempotencyConflict(Exception):
    """Same key reused with a DIFFERENT request body — HTTP 409."""


@dataclass
class StoredResult:
    body_fingerprint: str
    status: int
    response: Any


@dataclass
class IdempotentHandler:
    """Executes a side-effecting operation at most ONCE per idempotency key.

    First call with a key: run `operation`, store (fingerprint, response).
    Retry with the SAME key + SAME body: REPLAY the stored response (the
    operation does NOT run again). Same key + DIFFERENT body: raise 409.

    `store` is an in-memory dict standing in for Redis/a table with TTL.
    """
    store: dict[str, StoredResult] = field(default_factory=dict)
    execution_count: int = 0  # instrumentation: proves the op ran once

    @staticmethod
    def _fingerprint(body: dict) -> str:
        return json.dumps(body, sort_keys=True)

    def handle(self, key: str, body: dict,
               operation: Callable[[dict], Any]) -> tuple[int, Any]:
        """Return (status, response). 200 on replay, 201 on first execution."""
        fp = self._fingerprint(body)
        prior = self.store.get(key)
        if prior is not None:
            if prior.body_fingerprint != fp:
                raise IdempotencyConflict(f"key {key!r} reused with a different body")
            return (200, prior.response)  # REPLAY — no re-execution
        # First time we've seen this key: actually do the work.
        self.execution_count += 1
        response = operation(body)
        self.store[key] = StoredResult(fp, 201, response)
        return (201, response)


# =============================================================================
# STATUS-CODE HELPER (importable) — maps a domain outcome to an HTTP status
# =============================================================================

def status_for(outcome: str) -> int:
    """Tiny decision table used by demos and the exercise tests."""
    table = {
        "created": 201,
        "ok": 200,
        "deleted": 204,
        "bad_input": 400,
        "unauthenticated": 401,
        "forbidden": 403,
        "not_found": 404,
        "conflict": 409,
        "rate_limited": 429,
        "server_error": 500,
    }
    if outcome not in table:
        raise KeyError(f"unknown outcome {outcome!r}")
    return table[outcome]


# =============================================================================
# DEMOS
# =============================================================================

def _dataset(n: int) -> list[dict]:
    return [{"id": i, "name": f"item-{i}"} for i in range(1, n + 1)]


def demo_cursor_pagination() -> None:
    print("== cursor (keyset) pagination ==")
    rows = _dataset(25)
    seen: list[int] = []
    cursor: Optional[str] = None
    pages = 0
    while True:
        page = cursor_paginate(rows, limit=10, cursor=cursor)
        seen.extend(r["id"] for r in page.items)
        pages += 1
        print(f"  page {pages}: ids {page.items[0]['id']}..{page.items[-1]['id']}"
              f"  next_cursor={'<opaque>' if page.next_cursor else None}")
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    # Walked every row exactly once, in order, across pages.
    assert seen == list(range(1, 26)), seen
    assert pages == 3  # 10 + 10 + 5
    print("[ok] full scan via cursor, no dupes/skips, 3 pages")


def demo_cursor_is_stable_under_insert() -> None:
    print("== cursor is stable when rows are inserted mid-paging ==")
    rows = _dataset(20)
    page1 = cursor_paginate(rows, limit=10, cursor=None)
    assert [r["id"] for r in page1.items] == list(range(1, 11))
    # A new row (id=0) would sort at the FRONT — with OFFSET it would shift the
    # window and cause a duplicate; with a cursor keyed on id we ask for id>10,
    # so page 2 is unaffected.
    rows_with_insert = sorted(rows + [{"id": 0, "name": "brand-new"}],
                              key=lambda r: r["id"])
    page2 = cursor_paginate(rows_with_insert, limit=10, cursor=page1.next_cursor)
    assert [r["id"] for r in page2.items] == list(range(11, 21)), page2.items
    print("[ok] insert before cursor did NOT duplicate/shift page 2")


def demo_offset_shifts_under_insert() -> None:
    print("== why offset pagination breaks under concurrent insert ==")
    rows = _dataset(20)
    page1 = offset_paginate(rows, limit=10, offset=0)  # ids 1..10
    assert [r["id"] for r in page1] == list(range(1, 11))
    # Insert id=0 at the front; now OFFSET 10 points one row earlier.
    shifted = sorted(rows + [{"id": 0, "name": "new"}], key=lambda r: r["id"])
    page2 = offset_paginate(shifted, limit=10, offset=10)  # ids 10..19 — DUP 10!
    dup = set(r["id"] for r in page1) & set(r["id"] for r in page2)
    assert dup == {10}, dup  # id 10 shown on BOTH pages — the classic bug
    print(f"[ok] offset produced a duplicate row across pages: {dup}")


def demo_idempotency_replay() -> None:
    print("== idempotent POST: retry replays, does not double-charge ==")
    handler = IdempotentHandler()
    charged: list[int] = []

    def charge(body: dict) -> dict:
        charged.append(body["amount"])          # the side effect
        return {"charge_id": "ch_1", "amount": body["amount"]}

    body = {"amount": 500, "currency": "usd"}
    key = "idem-abc-123"
    s1, r1 = handler.handle(key, body, charge)   # first call -> executes
    s2, r2 = handler.handle(key, body, charge)   # retry -> replays
    assert s1 == 201 and s2 == 200
    assert r1 == r2
    assert handler.execution_count == 1          # ran EXACTLY once
    assert charged == [500]                       # card charged once
    print(f"[ok] statuses {s1} then {s2}; charged {charged}; ran once")


def demo_idempotency_conflict() -> None:
    print("== same key + different body => 409 conflict ==")
    handler = IdempotentHandler()
    handler.handle("k1", {"amount": 500}, lambda b: {"ok": True})
    try:
        handler.handle("k1", {"amount": 999}, lambda b: {"ok": True})
        assert False, "should have raised"
    except IdempotencyConflict:
        print(f"[ok] reuse with different body rejected: status "
              f"{status_for('conflict')}")


def demo_status_codes() -> None:
    print("== status-code decision table ==")
    assert status_for("created") == 201
    assert status_for("not_found") == 404
    assert status_for("rate_limited") == 429
    assert status_for("conflict") == 409
    print("[ok] 201 create, 404 missing, 429 throttle, 409 conflict")


def main() -> None:
    demo_cursor_pagination()
    demo_cursor_is_stable_under_insert()
    demo_offset_shifts_under_insert()
    demo_idempotency_replay()
    demo_idempotency_conflict()
    demo_status_codes()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Model resources as nouns; the HTTP METHOD is the verb. PUT is idempotent
#   (full replace), POST is not — POST is exactly what needs idempotency keys.
# - Status codes carry contract: 401 vs 403 (authN vs authZ), 409 conflict,
#   429 + Retry-After. Never return 200 with an error body; proxies/clients
#   branch on the status line.
# - Cursor/keyset pagination beats OFFSET at scale: each page is an index SEEK +
#   range scan (cost independent of depth) and is STABLE under concurrent
#   inserts, whereas OFFSET is O(offset) and shifts the window (dupes/skips).
#   The cost: cursors only go next/prev, and the key must be unique+ordered.
# - Idempotency keys turn at-least-once delivery into effectively-once EFFECT:
#   store key->response, REPLAY on retry, 409 on same-key-different-body, expire
#   keys after a window. This is how Stripe makes "charge" safe to retry.
# - Version by adding fields, never removing/retyping in place; a breaking
#   change means a new version (URL path, header, or Stripe-style date pin).
# - REST for cacheable public edges, gRPC for internal low-latency east-west,
#   GraphQL to aggregate many resources for diverse clients (watch N+1).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 9110 — HTTP Semantics: the method registry (safe vs idempotent),
#   status-code definitions, and conditional requests —
#   https://www.rfc-editor.org/rfc/rfc9110
# - Stripe API reference — Idempotent requests: how the Idempotency-Key
#   header replays a stored response so a POST is safe to retry —
#   https://docs.stripe.com/api/idempotent_requests
# - Use The Index, Luke! — "No Offset": why keyset (cursor) pagination is
#   an index seek independent of depth while OFFSET degrades and shifts —
#   https://use-the-index-luke.com/no-offset
# =============================================================================

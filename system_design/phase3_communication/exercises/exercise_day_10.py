"""
Exercise — Day 10: API Design (pagination, idempotency, status codes)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build two small pieces of an HTTP API's machinery, IN PROCESS (no real network):

  Part A — a CURSOR (keyset) paginator over a sorted dataset. Given a list of
  rows sorted ascending by "id", return up to `limit` rows strictly AFTER an
  opaque cursor, plus the cursor for the next page (None when exhausted).

  Part B — an IDEMPOTENT write handler. Given an idempotency key, a request
  body, and an operation, execute the operation AT MOST ONCE per key: first call
  runs it and stores the response (status 201); a retry with the same key+body
  REPLAYS the stored response (status 200) without re-running; a same key with a
  DIFFERENT body raises a conflict (would be HTTP 409).

Constraints: Python 3 stdlib only, deterministic, no input(), no real sleep.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does OFFSET pagination get slower on deep pages while cursor/keyset
    pagination stays flat?
Q2. Give a concrete failure OFFSET pagination suffers under a concurrent INSERT
    that cursor pagination avoids.
Q3. Which HTTP methods are expected to be idempotent, and which common one is
    NOT — hence needs an idempotency key?
Q4. What should the server return when the same idempotency key arrives with a
    DIFFERENT request body, and why?
Q5. Why must a pagination cursor be based on a UNIQUE, ORDERED key (and what do
    you do when the sort column isn't unique)?

--- ANSWERS ---
A1. OFFSET N makes the engine WALK and DISCARD the first N matching rows before
    returning the page => O(N) per page, so page depth adds linear cost. Keyset
    does an index SEEK to the cursor key then a range scan of `limit` rows — cost
    is independent of depth (O(log n) seek + O(limit)).
A2. If a row is inserted BEFORE the current window, OFFSET shifts by one: the
    next page repeats a row already shown (a duplicate) or skips one. Keyset asks
    for "id > last_id", so rows inserted before the cursor don't move the window.
A3. GET, PUT, DELETE (and usually PATCH) are idempotent — repeating them yields
    the same end state. POST is NOT (each call creates a new effect), so a
    retried POST needs an idempotency key to be safe.
A4. HTTP 409 Conflict. The key identifies a specific logical operation; reusing
    it with a different body means the client is misusing the key (or a bug), so
    the server must refuse rather than silently run a different request.
A5. The cursor is "everything after THIS key"; if the key isn't unique+ordered,
    two rows share a cursor value and you can skip or duplicate at the boundary.
    When the sort column isn't unique, add a tiebreaker (e.g. (created_at, id))
    so the composite cursor is strictly ordered and unique.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class Page:
    items: list[dict]
    next_cursor: Optional[str]


def cursor_paginate(rows: list[dict], limit: int,
                    cursor: Optional[str] = None) -> Page:
    """Return up to `limit` rows with id strictly greater than the cursor's id,
    plus an opaque next_cursor (None when there are no more rows). `rows` is
    sorted ascending by "id"."""
    # TODO(you): decode cursor -> after_id (None on first page); take the rows
    # with id > after_id; slice `limit`; set next_cursor from the last item's id
    # only if more rows remain.
    raise NotImplementedError


class IdempotencyConflict(Exception):
    pass


class IdempotentHandler:
    def __init__(self) -> None:
        # TODO(you): a store mapping key -> (body_fingerprint, response) and an
        # execution counter for testing.
        raise NotImplementedError

    def handle(self, key: str, body: dict,
               operation: Callable[[dict], Any]) -> tuple[int, Any]:
        """Return (status, response). 201 on first execution, 200 on replay,
        raise IdempotencyConflict on same key + different body."""
        # TODO(you): fingerprint the body (json.dumps sort_keys); if key seen and
        # fingerprint differs -> raise; if seen and same -> replay (200); else run
        # operation, store, return (201, response).
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_encode(last_id: int) -> str:
    return base64.urlsafe_b64encode(
        json.dumps({"after_id": last_id}).encode()).decode()


def _ref_decode(cursor: str) -> int:
    return int(json.loads(base64.urlsafe_b64decode(cursor.encode()))["after_id"])


def _ref_cursor_paginate(rows: list[dict], limit: int,
                         cursor: Optional[str] = None) -> Page:
    after_id = _ref_decode(cursor) if cursor is not None else None
    window = [r for r in rows if after_id is None or r["id"] > after_id]
    items = window[:limit]
    has_more = len(window) > limit
    next_cursor = _ref_encode(items[-1]["id"]) if (items and has_more) else None
    return Page(items=items, next_cursor=next_cursor)


@dataclass
class _RefStored:
    fingerprint: str
    response: Any


class _RefIdempotentHandler:
    def __init__(self) -> None:
        self.store: dict[str, _RefStored] = {}
        self.execution_count = 0

    @staticmethod
    def _fp(body: dict) -> str:
        return json.dumps(body, sort_keys=True)

    def handle(self, key, body, operation):
        fp = self._fp(body)
        prior = self.store.get(key)
        if prior is not None:
            if prior.fingerprint != fp:
                raise IdempotencyConflict(key)
            return (200, prior.response)
        self.execution_count += 1
        response = operation(body)
        self.store[key] = _RefStored(fp, response)
        return (201, response)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    rows = [{"id": i, "name": f"n{i}"} for i in range(1, 26)]

    # Part A: full scan via cursor, no dupes/skips.
    seen: list[int] = []
    cursor: Optional[str] = None
    pages = 0
    while True:
        page = _ref_cursor_paginate(rows, limit=10, cursor=cursor)
        seen.extend(r["id"] for r in page.items)
        pages += 1
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    assert seen == list(range(1, 26))
    assert pages == 3

    # Cursor stable under an insert before the window.
    p1 = _ref_cursor_paginate(rows, limit=10, cursor=None)
    assert [r["id"] for r in p1.items] == list(range(1, 11))
    rows2 = sorted(rows + [{"id": 0, "name": "new"}], key=lambda r: r["id"])
    p2 = _ref_cursor_paginate(rows2, limit=10, cursor=p1.next_cursor)
    assert [r["id"] for r in p2.items] == list(range(11, 21))  # no dup/skip

    # Part B: idempotent replay, one execution.
    h = _RefIdempotentHandler()
    charged: list[int] = []

    def charge(body):
        charged.append(body["amount"])
        return {"charge_id": "ch_1"}

    body = {"amount": 500, "currency": "usd"}
    s1, r1 = h.handle("k", body, charge)
    s2, r2 = h.handle("k", body, charge)
    assert (s1, s2) == (201, 200)
    assert r1 == r2
    assert h.execution_count == 1
    assert charged == [500]

    # Conflict on same key + different body.
    try:
        h.handle("k", {"amount": 999}, charge)
        assert False
    except IdempotencyConflict:
        pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")

"""
Exercise — Day 41: Lakehouse Architecture — quality routing, platform choice

Asked (in various forms) at: Databricks (design round), Uber, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two design-round decisions as pure functions:
  1. route_event(event, known_cities, seen_ids) — the bronze->silver quality
     gate: silver, or quarantine WITH a reason (never a silent drop).
  2. pick_platform(needs) — warehouse vs data lake vs lakehouse from workload
     requirements (the trade-off table, as code).
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is each medallion layer FOR (bronze/silver/gold), in one line each?
Q2. Why quarantine bad records instead of dropping or failing the batch?
Q3. Name the three commit protocols: Delta vs Iceberg vs Hudi, one line each.
Q4. When does a classic warehouse still beat a lakehouse? Name two conditions.
Q5. What does a Unity-style catalog add that the table format itself doesn't?

--- ANSWERS ---
A1. Bronze: raw append-only replay insurance. Silver: validated/deduped/
    conformed entities with enforced schema. Gold: business-facing aggregates.
A2. Dropping destroys evidence (and violates conservation: in = clean +
    rejected); failing the whole batch turns one bad producer into an outage.
    Quarantine keeps the pipeline flowing AND the rejects triageable.
A3. Delta: atomically CREATE the next _delta_log JSON file. Iceberg: CAS the
    catalog's pointer to a new metadata-tree root. Hudi: append events to a
    timeline, organized for record-level upserts (COW/MOR).
A4. Pure-BI shop with no ML/unstructured needs; very high concurrent
    dashboard traffic at sub-second latency; no team to own lake ops
    (OPTIMIZE/VACUUM/small files).
A5. Cross-engine governance: one namespace, ACLs (row/column masking),
    lineage, credential vending — the format is truth for DATA, the catalog
    for ACCESS.

=============================================================================
YOUR TASK
=============================================================================
1. route_event(event, known_cities, seen_ids) -> ("silver", None) or
   ("quarantine", reason). Check in ORDER: city not in known_cities ->
   "unknown_city"; amount < 0 -> "negative_amount"; event_id in seen_ids ->
   "duplicate". On success ADD event_id to seen_ids.
2. pick_platform(needs) with boolean keys ml_or_unstructured, needs_acid,
   open_format_required:
     ml_or_unstructured and (needs_acid or open_format_required) -> "lakehouse"
     ml_or_unstructured (no ACID need)                            -> "data_lake"
     needs_acid and not open_format_required                      -> "warehouse"
     otherwise                                                    -> "lakehouse"
"""

from __future__ import annotations


def route_event(event: dict, known_cities: set, seen_ids: set) -> tuple:
    # TODO(you)
    raise NotImplementedError


def pick_platform(needs: dict) -> str:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_route_event(event, known_cities, seen_ids):
    if event["city"] not in known_cities:
        return ("quarantine", "unknown_city")
    if event["amount"] < 0:
        return ("quarantine", "negative_amount")
    if event["event_id"] in seen_ids:
        return ("quarantine", "duplicate")
    seen_ids.add(event["event_id"])
    return ("silver", None)


def _ref_pick_platform(needs):
    if needs["ml_or_unstructured"]:
        if needs["needs_acid"] or needs["open_format_required"]:
            return "lakehouse"
        return "data_lake"
    if needs["needs_acid"] and not needs["open_format_required"]:
        return "warehouse"
    return "lakehouse"


# =============================================================================
# TESTS
# =============================================================================

def _run(route_fn, pick_fn) -> None:
    cities = {"BLR", "SFO"}
    seen: set = set()
    ok = {"event_id": 1, "city": "BLR", "amount": 100}
    assert route_fn(ok, cities, seen) == ("silver", None)
    assert 1 in seen, "accepted ids must be recorded for dedup"
    assert route_fn(ok, cities, seen) == ("quarantine", "duplicate")
    assert route_fn({"event_id": 2, "city": "???", "amount": 5}, cities, seen) \
        == ("quarantine", "unknown_city")
    assert route_fn({"event_id": 3, "city": "SFO", "amount": -1}, cities, seen) \
        == ("quarantine", "negative_amount")
    # a rejected event must NOT poison dedup state
    assert 3 not in seen
    # conservation over a batch: every event lands exactly one place
    batch = [{"event_id": i, "city": "BLR" if i % 2 else "??", "amount": i}
             for i in range(10, 20)]
    routed = [route_fn(e, cities, seen) for e in batch]
    assert len(routed) == len(batch)
    assert all(dest in ("silver", "quarantine") for dest, _ in routed)

    assert pick_fn({"ml_or_unstructured": True, "needs_acid": True,
                    "open_format_required": False}) == "lakehouse"
    assert pick_fn({"ml_or_unstructured": True, "needs_acid": False,
                    "open_format_required": False}) == "data_lake"
    assert pick_fn({"ml_or_unstructured": False, "needs_acid": True,
                    "open_format_required": False}) == "warehouse"
    assert pick_fn({"ml_or_unstructured": False, "needs_acid": True,
                    "open_format_required": True}) == "lakehouse"


def tests() -> None:
    _run(_ref_route_event, _ref_pick_platform)
    try:
        _run(route_event, pick_platform)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()

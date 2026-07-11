"""
Exercise — Day 6b: Feature stores (point-in-time correctness)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the feature store's load-bearing guarantee: the POINT-IN-TIME (as-of)
read, and a training-set join that uses it. Get this wrong and you leak the
future into training — the subtle bug that makes an offline-great model collapse
in production.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does a feature store exist — what bug is it built to prevent?
Q2. What is point-in-time correctness, and what goes wrong without it?
Q3. Why is joining a feature's CURRENT value onto a historical label a leak?
Q4. Name two ways online/offline parity breaks (training-serving skew).
Q5. What lives in the online store vs the offline store?

--- ANSWERS ---
A1. TRAINING-SERVING SKEW: features computed differently (or with different
    freshness/defaults) offline for training vs online for serving, so the model
    trains on one distribution and serves on another. The store defines a feature
    ONCE and materializes it to both.
A2. To build a training row for a label at time T, each feature must be joined AS
    OF T (its latest value with event_time <= T) — what was known at prediction
    time. Without it you leak future info; offline metrics inflate and production
    collapses.
A3. The current value reflects events AFTER T that the model won't have at serving
    time for that prediction. Training on it teaches the model from the future.
A4. Any two: online defaults a missing feature to 0 while offline drops the row;
    different units (s vs ms); the online value is staler than training assumed;
    two separate code paths compute "the same" feature differently.
A5. Online store: latest value per entity in a low-latency KV (Redis/DynamoDB) for
    ms serving reads. Offline store: full history in a warehouse/columnar store
    for point-in-time joins to build training sets.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  value_as_of(history, t) -> Optional[float]
    history is a list of (event_time, value) sorted by event_time. Return the
    value of the latest entry with event_time <= t, or None if none exists.
  training_features(history, label_times) -> list[float]
    For each label time, return value_as_of(history, t) (or 0.0 if None) — the
    correct, leak-free training features.
"""

from __future__ import annotations

import bisect
from typing import List, Optional, Tuple

History = List[Tuple[int, float]]


def value_as_of(history: History, t: int) -> Optional[float]:
    # TODO(you): latest value with event_time <= t (None if none). Remove & implement.
    raise NotImplementedError


def training_features(history: History, label_times: List[int]) -> List[float]:
    # TODO(you): as-of feature per label time, 0.0 if unknown. Remove & implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_value_as_of(history: History, t: int) -> Optional[float]:
    times = [et for et, _ in history]
    i = bisect.bisect_right(times, t) - 1
    return history[i][1] if i >= 0 else None


def _ref_training_features(history: History, label_times: List[int]) -> List[float]:
    return [(_ref_value_as_of(history, t) or 0.0) for t in label_times]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    hist: History = [(10, 2.0), (30, 5.0), (60, 9.0)]

    # as-of picks the latest value known at time t
    assert _ref_value_as_of(hist, 40) == 5.0        # known at T=40, not 9
    assert _ref_value_as_of(hist, 10) == 2.0        # boundary: inclusive of ==t
    assert _ref_value_as_of(hist, 59) == 5.0
    assert _ref_value_as_of(hist, 60) == 9.0
    assert _ref_value_as_of(hist, 5) is None        # nothing known yet

    # the correct training features are the as-of values, NOT the current 9.0
    labels = [20, 40, 70]
    feats = _ref_training_features(hist, labels)
    assert feats == [2.0, 5.0, 9.0]                 # leak-free
    assert feats != [9.0, 9.0, 9.0]                 # what a current-value leak gives

    # unknown entity/time imputes 0.0 (define the default once!)
    assert _ref_training_features(hist, [1]) == [0.0]

    # match the student stubs if implemented
    try:
        v = value_as_of(hist, 40)
        tf = training_features(hist, labels)
    except NotImplementedError:
        v = None
        tf = None
    if v is not None or tf is not None:
        assert value_as_of(hist, 40) == 5.0
        assert training_features(hist, labels) == [2.0, 5.0, 9.0]


if __name__ == "__main__":
    tests()
    print("All tests passed.")

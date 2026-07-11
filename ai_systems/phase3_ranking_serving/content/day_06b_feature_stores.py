"""
=============================================================================
Day 06b — Feature Stores: the data layer that keeps train == serve
=============================================================================

Probed at: Uber (they built Michelangelo/Palette), DoorDash, DE Shaw, and any
ranking/ML-platform loop. Day 06 named TRAINING-SERVING SKEW as the classic bug
that makes an offline-great model flop online. This lesson is the system built to
prevent it — the FEATURE STORE — and the two hard problems it exists to solve:
ONLINE/OFFLINE PARITY and POINT-IN-TIME CORRECTNESS.

-----------------------------------------------------------------------------
WHY A FEATURE STORE EXISTS (the problem)
-----------------------------------------------------------------------------
A model uses features like "user's 7-day order count" or "restaurant avg rating."
Those features must be computed in TWO places:
  - OFFLINE, over history, to build the TRAINING set (batch, big joins).
  - ONLINE, per request, at low latency, to SERVE a prediction.
If those two computations disagree — different code, different defaults, a
different freshness — the model trains on one distribution and serves on another:
TRAINING-SERVING SKEW. Offline metrics look great, production tanks, and it's
invisible until you measure it. A feature store is the shared system that
DEFINES a feature once and provides both an offline (historical) and an online
(low-latency) read of it, from the same definition.

-----------------------------------------------------------------------------
PROBLEM 1: POINT-IN-TIME CORRECTNESS (label leakage — the subtle killer)
-----------------------------------------------------------------------------
To build a training row for "did user U convert at time T?", you attach U's
features. The trap: you must use each feature's value AS OF T — what was known at
prediction time — NOT its value now. If you join the CURRENT feature value onto a
historical label, you leak FUTURE information into training: the model learns from
data it won't have at serving time, offline accuracy is inflated, and it collapses
in production. The fix is a POINT-IN-TIME (as-of) JOIN: for each label at time T,
pick the latest feature value with event_time <= T. This is the feature store's
single most important guarantee.

  timeline for user U's "7-day order count":
     t=10 -> 2     t=30 -> 5     t=60 -> 9
  label event at T=40:
     WRONG (leak):  join current value 9   (from t=60, the FUTURE)
     RIGHT (as-of): join value 5           (latest with event_time <= 40)

-----------------------------------------------------------------------------
PROBLEM 2: ONLINE/OFFLINE PARITY
-----------------------------------------------------------------------------
The SAME feature definition must produce the same value offline and online. Skew
sneaks in when: online defaults a missing feature to 0 but offline drops the row;
a unit differs (seconds vs ms); the online value is staler than training assumed;
or two separate code paths compute "the same" feature slightly differently. The
store's job: one definition, one transformation, materialized to BOTH an offline
table (for training) and an online KV store (for serving), plus monitoring that
the online distribution matches training.

-----------------------------------------------------------------------------
ONLINE vs OFFLINE STORE (the dual-store architecture)
-----------------------------------------------------------------------------
  OFFLINE store: columnar/warehouse (big, historical, supports point-in-time
    joins to build training sets). Latency doesn't matter; completeness does.
  ONLINE store: low-latency KV (Redis/DynamoDB/Cassandra) holding the LATEST
    feature value per entity for ~ms serving reads. A materialization job keeps
    it fresh from the offline pipeline. Some features are computed STREAMING
    (real-time counters) and written to the online store directly.

This is a CLEARLY-LABELED IN-PROCESS MODEL. We build a tiny feature store with a
historical log + an online store, and demonstrate: a naive current-value join
LEAKS the future while a point-in-time join is correct, and how an online default
mismatch creates training-serving skew.
=============================================================================
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class FeatureStore:
    """A feature's history per entity (offline) + a latest-value online store."""
    # entity -> sorted list of (event_time, value)
    history: Dict[str, List[Tuple[int, float]]] = field(default_factory=dict)
    online: Dict[str, float] = field(default_factory=dict)

    def write(self, entity: str, event_time: int, value: float) -> None:
        self.history.setdefault(entity, []).append((event_time, value))
        self.history[entity].sort()
        # online store keeps only the LATEST value seen (what serving reads).
        cur = self.history[entity][-1]
        self.online[entity] = cur[1]

    # ---- offline reads ----
    def value_as_of(self, entity: str, t: int) -> Optional[float]:
        """POINT-IN-TIME read: the latest value with event_time <= t. This is the
        correct feature for a training label at time t (no future leakage)."""
        hist = self.history.get(entity, [])
        times = [et for et, _ in hist]
        i = bisect.bisect_right(times, t) - 1        # rightmost event_time <= t
        return hist[i][1] if i >= 0 else None

    def value_current(self, entity: str) -> Optional[float]:
        """The value NOW — WRONG to join onto a historical label (leaks future)."""
        hist = self.history.get(entity, [])
        return hist[-1][1] if hist else None

    # ---- online read (serving) ----
    def serve(self, entity: str, default: float) -> float:
        """Low-latency serving read: latest value, or a default if unknown."""
        return self.online.get(entity, default)


@dataclass(frozen=True)
class Label:
    entity: str
    event_time: int
    y: int


def build_training_set(fs: FeatureStore, labels: List[Label], point_in_time: bool
                       ) -> List[Tuple[float, int]]:
    """Join features onto labels. With point_in_time=True this is correct; with
    False it leaks the current (future) value — the classic bug."""
    rows = []
    for lab in labels:
        if point_in_time:
            feat = fs.value_as_of(lab.entity, lab.event_time)
        else:
            feat = fs.value_current(lab.entity)      # LEAK: uses the future
        rows.append((feat if feat is not None else 0.0, lab.y))
    return rows


# --- demos -------------------------------------------------------------------

def _seed_store() -> FeatureStore:
    fs = FeatureStore()
    # user U's "7-day order count" evolving over time
    for t, v in [(10, 2.0), (30, 5.0), (60, 9.0)]:
        fs.write("U", t, v)
    return fs


def demo_point_in_time_vs_leak() -> None:
    fs = _seed_store()
    # A label at T=40 must see the value known at 40 (=5), not the current 9.
    assert fs.value_as_of("U", 40) == 5.0            # correct as-of value
    assert fs.value_current("U") == 9.0              # the future value
    assert fs.value_as_of("U", 5) is None            # nothing known yet at t=5
    print(f"[ok] point-in-time: as-of(40)=5.0 (known at T=40) vs current=9.0 "
          f"(the FUTURE) — joining current leaks future info into training")


def demo_leaky_training_set_differs() -> None:
    # The same labels produce DIFFERENT training features under the two joins;
    # the leaky one uses future values it won't have at serving time.
    fs = _seed_store()
    labels = [Label("U", 20, 0), Label("U", 40, 1), Label("U", 70, 1)]
    correct = build_training_set(fs, labels, point_in_time=True)
    leaky = build_training_set(fs, labels, point_in_time=False)
    assert [f for f, _ in correct] == [2.0, 5.0, 9.0]   # as-of each label time
    assert [f for f, _ in leaky] == [9.0, 9.0, 9.0]     # all see the future 9
    assert correct != leaky
    print(f"[ok] leak changes the data: correct features {[f for f,_ in correct]} "
          f"vs leaky {[f for f,_ in leaky]} (all future) -> inflated offline metric")


def demo_training_serving_skew_from_default() -> None:
    # Parity bug: training drops unknown users, but serving DEFAULTS them to 0.
    # A cold-start user is scored on a value the model never saw in training.
    fs = _seed_store()
    # training only ever saw U's real values (>=2). Serving a NEW user:
    train_min = min(v for _, v in fs.history["U"])
    served_cold = fs.serve("NEW_USER", default=0.0)
    assert served_cold == 0.0
    assert served_cold < train_min                    # out of the trained range
    # the fix: use the SAME default/imputation offline and online (and monitor).
    print(f"[ok] skew: serving defaults unknown entity to {served_cold} but "
          f"training never saw < {train_min} -> define the default ONCE, in the "
          f"store, used both offline and online")


def demo_online_serve_is_latest() -> None:
    # The online store returns the latest value for low-latency serving.
    fs = _seed_store()
    assert fs.serve("U", default=0.0) == 9.0
    fs.write("U", 90, 12.0)
    assert fs.serve("U", default=0.0) == 12.0         # materialization kept fresh
    print("[ok] online store serves the latest value (9.0 -> 12.0 after a write) "
          "for ~ms reads; offline keeps the full history for point-in-time joins")


def main() -> None:
    demo_point_in_time_vs_leak()
    demo_leaky_training_set_differs()
    demo_training_serving_skew_from_default()
    demo_online_serve_is_latest()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A feature store DEFINES a feature once and materializes it to BOTH an offline
#   table (training) and an online low-latency KV store (serving), so the same
#   value is used in both places — the systemic fix for TRAINING-SERVING SKEW
#   (Day 06).
# - POINT-IN-TIME CORRECTNESS is the killer guarantee: to build a training row for
#   a label at time T, join each feature's value AS OF T (latest event_time <= T),
#   never its current value. Joining the current value LEAKS future information,
#   inflates offline metrics, and collapses in production.
# - ONLINE/OFFLINE PARITY: skew sneaks in via mismatched defaults, units,
#   freshness, or two code paths for "the same" feature. Define the transformation
#   and the default ONCE; monitor that the online feature distribution matches
#   training.
# - DUAL-STORE architecture: offline = warehouse/columnar (big, historical,
#   point-in-time joins); online = Redis/DynamoDB/Cassandra (latest value per
#   entity, ~ms reads), kept fresh by a materialization job (batch or streaming).
# - The interview tell: when asked "why did the model regress online," answer
#   "training-serving skew — check point-in-time correctness and online/offline
#   parity," not "retrain with more data."
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Uber — "Michelangelo: Uber's Machine Learning Platform" (Palette feature
#   store) — https://www.uber.com/blog/michelangelo-machine-learning-platform/
# - Feast — the open-source feature store; docs on point-in-time joins and the
#   online/offline split — https://docs.feast.dev/
# - Google — "Data Validation for Machine Learning" (training-serving skew
#   detection) — https://mlsys.org/Conferences/2019/doc/2019/167.pdf
# =============================================================================

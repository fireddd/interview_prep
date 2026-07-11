"""
Exercise — Day 27: Scaling Curveballs (the moving-bottleneck finder)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
The "now handle 10x" curveball has a repeatable move: DON'T redesign — find the
component that SATURATES FIRST (the least-headroom resource), scale THAT with a
named technique, then find the NEW next bottleneck. Scaling is a sequence of
moving bottlenecks. Implement that finder and the scale-sequence loop.

A component is (name, load, capacity, scalable). Under a load MULTIPLIER, its
utilization is load*multiplier / capacity; it SATURATES when utilization > 1.0.
The next bottleneck is the saturating component with the HIGHEST utilization.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Under a load multiplier, which component do you address first, and why not
    the stateless app tier everyone scales first?
Q2. Why is "scaling is a sequence of moving bottlenecks" the staff framing?
Q3. Give the scaling ladder move for: single-DB writes, a hot key, a coordination
    point.
Q4. What kind of component usually CAN'T be scaled out, and what do you do?
Q5. Why find the saturating component instead of re-deriving the whole design?

--- ANSWERS ---
A1. The one with the LEAST HEADROOM — highest utilization under the new load —
    because that's what breaks first. It's usually a SINGLE point (one primary DB,
    one coordinator, one hot partition), not the stateless tier, which scales
    out trivially and is rarely the true limit.
A2. Because relieving one bottleneck just exposes the next; a staff answer names
    the current one, scales it with a named technique, then says "the new
    bottleneck is X" — instead of freezing or redesigning from scratch.
A3. Single-DB writes -> SHARD by a good partition key. Hot key -> split the key /
    per-key cache / dedicated shard. Coordination point -> redesign to REMOVE it
    (it can't scale out).
A4. A coordination point / single serialization point (a global lock, a single
    sequencer, one primary). You can't add replicas of it, so you redesign to
    eliminate or partition the coordination.
A5. The design is mostly right; only the saturating resource needs a change.
    Re-deriving wastes the clock and signals you can't reason incrementally about
    a load change — the exact senior-vs-staff tell this round scores.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
Implement:
  utilization(component, multiplier) -> float
  next_bottleneck(components, multiplier) -> Optional[str]
      the name of the saturating (utilization > 1.0) component with the HIGHEST
      utilization, or None if nothing saturates.
  scale_sequence(components, multiplier) -> list[str]
      repeatedly: find the next bottleneck; if it's scalable, "scale" it by
      doubling its capacity and record its name; stop when nothing saturates OR
      the bottleneck is NOT scalable (a coordination point you can't scale out —
      record it prefixed with "REDESIGN:" and stop). Return the ordered list of
      bottlenecks addressed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass
class Component:
    name: str
    load: float
    capacity: float
    scalable: bool = True      # False = a coordination/serialization point


def utilization(c: Component, multiplier: float) -> float:
    # TODO(you): load*multiplier / capacity. Remove and implement.
    raise NotImplementedError


def next_bottleneck(components: List[Component], multiplier: float) -> Optional[str]:
    # TODO(you): saturating component (util > 1.0) with the highest util, else None.
    raise NotImplementedError


def scale_sequence(components: List[Component], multiplier: float) -> List[str]:
    # TODO(you): relieve bottlenecks in order; double a scalable one's capacity;
    # stop at a non-scalable one (prefix "REDESIGN:"). Remove and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_utilization(c: Component, multiplier: float) -> float:
    return c.load * multiplier / c.capacity


def _ref_next_bottleneck(components, multiplier):
    saturating = [(c.name, _ref_utilization(c, multiplier))
                  for c in components if _ref_utilization(c, multiplier) > 1.0]
    if not saturating:
        return None
    return max(saturating, key=lambda nv: nv[1])[0]


def _ref_scale_sequence(components, multiplier):
    # work on copies so we can mutate capacity as we "scale"
    comps = [Component(c.name, c.load, c.capacity, c.scalable) for c in components]
    by_name = {c.name: c for c in comps}
    addressed: List[str] = []
    while True:
        nb = _ref_next_bottleneck(comps, multiplier)
        if nb is None:
            break
        c = by_name[nb]
        if not c.scalable:
            addressed.append(f"REDESIGN:{nb}")   # coordination point -> redesign
            break
        c.capacity *= 2                            # scale it (named technique)
        addressed.append(nb)
    return addressed


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # A read-heavy system at 10x: the stateless tier has headroom; the single
    # primary DB and a hot cache saturate. The DB (highest util) is the FIRST
    # bottleneck, not the app tier.
    comps = [
        Component("app_tier", load=100, capacity=1000, scalable=True),   # 10x -> util 1.0
        Component("primary_db", load=100, capacity=140, scalable=True),  # 10x -> util 7.1
        Component("cache", load=100, capacity=300, scalable=True),       # 10x -> util 3.3
    ]
    assert abs(_ref_utilization(comps[1], 10) - (1000 / 140)) < 1e-9
    assert _ref_next_bottleneck(comps, 10) == "primary_db"    # least headroom
    assert _ref_next_bottleneck(comps, 1) is None             # nothing saturates at 1x

    # The moving-bottleneck sequence: the primary DB is addressed FIRST (least
    # headroom), the cache next; the stateless app_tier has headroom and is
    # NEVER a bottleneck — the staff point that you don't scale the app tier first.
    seq = _ref_scale_sequence(comps, 10)
    assert seq[0] == "primary_db"
    assert "cache" in seq
    assert "app_tier" not in seq
    assert _ref_next_bottleneck(
        [Component("app_tier", 100, 2000), Component("primary_db", 100, 1120),
         Component("cache", 100, 1200)], 10) is None           # all relieved

    # A coordination point can't be scaled out -> the sequence flags REDESIGN.
    with_coord = [
        Component("primary_db", 100, 2000, scalable=True),     # fits at 10x
        Component("global_sequencer", 100, 150, scalable=False),  # saturates, unscalable
    ]
    seq2 = _ref_scale_sequence(with_coord, 10)
    assert seq2 == ["REDESIGN:global_sequencer"]

    # match the student stubs if implemented
    try:
        u = utilization(comps[1], 10)
    except NotImplementedError:
        u = None
    if u is not None:
        assert abs(utilization(comps[1], 10) - _ref_utilization(comps[1], 10)) < 1e-9
        assert next_bottleneck(comps, 10) == "primary_db"
        assert scale_sequence(with_coord, 10) == ["REDESIGN:global_sequencer"]


if __name__ == "__main__":
    tests()
    print("All tests passed.")

"""
=============================================================================
Day 27 — Scaling Curveballs: "now 10x / now multi-region / now they disagree"
=============================================================================

Probed at: every staff loop, always in the last 15 minutes. Once you've drawn a
working design, the interviewer perturbs it — and how you react is the highest-
signal part of the round. Freezing here caps you at senior no matter how clean
the diagram was. The fix is not raw cleverness; it's having a PLAYBOOK so you
respond structurally instead of re-deriving from scratch under pressure.

Three curveballs recur. Each has a repeatable move.

=============================================================================
CURVEBALL 1 — "Now handle 10x the traffic."
=============================================================================
The move: DON'T redesign. Find the component that SATURATES FIRST, because a
system's next bottleneck under a load multiplier is always the resource closest
to its limit. Name it, scale it with a named technique, then find the NEW next
bottleneck. Scaling is a sequence of moving bottlenecks, and staff engineers say
so out loud.

  The scaling ladder (the vocabulary to reach for, in rough order):
    stateless app tier → horizontal scale-out behind an LB (easy; do first)
    single DB reads    → read replicas + cache (read-heavy relief)
    single DB writes   → SHARD by a good partition key (the hard one)
    hot key/partition  → split the key, add a per-key cache, or dedicated shard
    cache              → shard the cache; watch stampede on the 10x cold start
    cross-service call  → async/queue to absorb the burst (backpressure)
    coordination point → the thing that CAN'T scale out; redesign to remove it

  The trap: the true bottleneck is usually a SINGLE point (one primary DB, one
  coordinator, one hot partition), not the stateless tier everyone scales first.

=============================================================================
CURVEBALL 2 — "Now make it multi-region."
=============================================================================
Multi-region is a CONSISTENCY-and-latency question, not a "add more boxes" one.
The move: state the axis first — "the hard part is writes; reads replicate
easily." Then pick a posture and OWN its cost:
    - Active-passive (failover): simple, RPO/RTO on failover; wasted standby.
    - Active-active: low latency everywhere, but concurrent writes → CONFLICTS
      you must resolve (last-writer-wins? CRDTs? partition ownership per region?).
    - Read-local / write-home: reads local, writes routed to a home region — a
      common pragmatic middle. Name the cross-region write latency you're eating.
Always name: data residency/compliance, cross-region replication lag, and the
split-brain risk under a partition. (Ties to system_design Day 9b and Day 14.)

=============================================================================
CURVEBALL 3 — "A senior engineer / another team disagrees with your approach."
=============================================================================
This tests INFLUENCE, not architecture — the most staff-specific probe of all.
The move (and the anti-patterns to avoid):
    - Steelman their position first ("their concern is operational simplicity,
      which is legitimate"). Never dismiss.
    - Reduce it to the DECIDING TRADEOFF and the evidence that would settle it
      ("if write latency p99 matters more than ops cost, my approach; if not,
      theirs — let's measure X").
    - Propose a reversible step / spike to decide with data, not authority.
    - Disagree-and-commit: if overruled on a two-way-door decision, commit and
      set a checkpoint to revisit. (Maps to behavioral/probes/cross_team_influence.)
Anti-patterns: winning by title, digging in on a two-way-door decision, or
folding instantly with no technical spine. Staff = judgment about WHICH
disagreements are worth the fight (one-way vs two-way doors).

Below: a runnable capacity model that, given each component's current
utilization and a load multiplier, tells you WHICH component saturates first and
the fix to name — the "what breaks first" reflex, made mechanical so you never
freeze on curveball 1.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class Component:
    name: str
    current_load: float       # current requests/s (or writes/s) hitting it
    capacity: float           # max it can serve before saturating
    scale_fix: str            # the technique to relieve it
    can_scale_out: bool = True  # False = a coordination point that can't just add boxes

    def utilization(self, multiplier: float = 1.0) -> float:
        return (self.current_load * multiplier) / self.capacity


class CapacityModel:
    """A design's components with their headroom. Under a load multiplier it
    reports the SATURATION ORDER — the sequence of bottlenecks you'd hit — which
    is exactly the structured answer to 'now handle 10x'."""

    def __init__(self, components: List[Component]):
        self.components = components

    def next_bottleneck(self, multiplier: float) -> Optional[Component]:
        """The first component to exceed 100% utilization as load scales — i.e.
        what breaks first. None if everything still has headroom."""
        over = [c for c in self.components if c.utilization(multiplier) > 1.0]
        if not over:
            return None
        # The one that saturates 'hardest' (highest utilization) breaks first.
        return max(over, key=lambda c: c.utilization(multiplier))

    def saturation_order(self, multiplier: float) -> List[Tuple[str, float, str]]:
        """All saturated components, worst first, each with its fix — the
        bottleneck sequence to walk the interviewer through."""
        over = [c for c in self.components if c.utilization(multiplier) > 1.0]
        over.sort(key=lambda c: c.utilization(multiplier), reverse=True)
        return [(c.name, c.utilization(multiplier), c.scale_fix) for c in over]

    def hardest_to_scale(self, multiplier: float) -> Optional[Component]:
        """Among saturated components, the one that CAN'T just scale out — the
        real design problem (a coordination point / single writer)."""
        stuck = [c for c in self.components
                 if c.utilization(multiplier) > 1.0 and not c.can_scale_out]
        return max(stuck, key=lambda c: c.utilization(multiplier), default=None)


# --- Demos -------------------------------------------------------------------

def _feed_design() -> CapacityModel:
    # A feed service at 1x: app tier and cache have headroom; the single write
    # primary is already near its limit — the classic hidden single point.
    return CapacityModel([
        Component("app_tier", current_load=8_000, capacity=50_000,
                  scale_fix="horizontal scale-out behind LB", can_scale_out=True),
        Component("read_replica", current_load=30_000, capacity=60_000,
                  scale_fix="add replicas + cache", can_scale_out=True),
        Component("write_primary", current_load=4_000, capacity=5_000,
                  scale_fix="SHARD by user_id (the hard one)", can_scale_out=False),
        Component("cache", current_load=40_000, capacity=200_000,
                  scale_fix="shard cache; guard stampede on cold start", can_scale_out=True),
    ])


def demo_finds_the_hidden_single_point() -> None:
    m = _feed_design()
    # At 1x everything is fine.
    assert m.next_bottleneck(1.0) is None
    # At 2x, the write primary (already 80% loaded) blows first — NOT the app
    # tier everyone instinctively scales.
    first = m.next_bottleneck(2.0)
    assert first.name == "write_primary"
    print(f"[ok] 2x load: first bottleneck is '{first.name}' "
          f"(util {first.utilization(2.0):.0%}) → {first.scale_fix}")


def demo_saturation_order_at_10x() -> None:
    m = _feed_design()
    order = m.saturation_order(10.0)
    names = [n for n, _, _ in order]
    # At 10x several saturate; the answer is the ORDERED sequence + each fix.
    assert "write_primary" in names and "read_replica" in names
    print("[ok] 10x saturation order (walk these in order):")
    for name, util, fix in order:
        print(f"       - {name:<14} {util:>5.0%}  → {fix}")


def demo_names_the_unscalable_point() -> None:
    m = _feed_design()
    stuck = m.hardest_to_scale(10.0)
    # The write primary can't just add boxes — sharding is the real design work.
    assert stuck.name == "write_primary" and not stuck.can_scale_out
    print(f"[ok] the component that can't scale out: '{stuck.name}' → {stuck.scale_fix}")


def demo_scaling_relieves_then_moves_bottleneck() -> None:
    m = _feed_design()
    # "I shard the write primary" → raise its capacity; the NEXT bottleneck appears.
    for c in m.components:
        if c.name == "write_primary":
            c.capacity = 50_000        # sharded 10x
            c.can_scale_out = True
    nxt = m.next_bottleneck(10.0)
    assert nxt is not None and nxt.name != "write_primary"
    print(f"[ok] after sharding the primary, the NEW bottleneck is '{nxt.name}' "
          f"— scaling is a sequence of moving bottlenecks")


def main() -> None:
    demo_finds_the_hidden_single_point()
    demo_saturation_order_at_10x()
    demo_names_the_unscalable_point()
    demo_scaling_relieves_then_moves_bottleneck()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Curveballs are the highest-signal part of the round; freezing here caps you
#   at senior. Respond with a PLAYBOOK, not fresh cleverness under pressure.
# - "Now 10x": don't redesign — find what SATURATES FIRST (the resource closest
#   to its limit), name the fix, then find the NEW next bottleneck. Scaling is a
#   sequence of moving bottlenecks; say that out loud.
# - The real bottleneck is usually a SINGLE point (one write primary, one
#   coordinator, one hot partition), not the stateless tier you scale first. The
#   model proves it: at 2x the app tier is fine and the write primary blows.
# - The component that CAN'T scale out (a coordination point / single writer) is
#   the actual design problem — sharding/removing it is where the deep dive goes.
# - "Now multi-region": lead with the axis — reads replicate, WRITES are the hard
#   part. Pick active-passive / active-active / write-home and OWN its cost
#   (conflict resolution, replication lag, residency, split-brain). See Day 9b/14.
# - "They disagree": it tests INFLUENCE. Steelman, reduce to the deciding
#   tradeoff + the evidence that settles it, propose a spike, disagree-and-commit
#   on two-way doors. Judgment about WHICH fights matter is the staff signal.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Jeffrey Dean & Luiz André Barroso, "The Tail at Scale" (CACM 2013, PDF) —
#   the tail-latency framing and hedged / backup-request techniques a staff
#   answer reaches for under "now 10x" —
#   https://www.barroso.org/publications/TheTailAtScale.pdf
# - Google SRE Book, Ch. 22 "Addressing Cascading Failures" — how overload and
#   thundering herds make one saturated component take down the rest —
#   https://sre.google/resources/book-update/addressing-cascading-failures/
# - AWS Builders' Library, "Using load shedding to avoid overload" — shed
#   excess work to hold predictable latency: the backpressure move under load —
#   https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/
# - AWS Builders' Library, "Timeouts, retries, and backoff with jitter"
#   (Marc Brooker) — jittered backoff to defuse retry storms / thundering herd —
#   https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/
# =============================================================================

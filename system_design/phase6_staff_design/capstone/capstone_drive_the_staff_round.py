"""
=============================================================================
CAPSTONE — Drive the Staff Design Round
=============================================================================

Probed at: every staff/senior HLD loop — Databricks, Stripe, Uber, DE Shaw,
Google. Days 18-25 taught WHAT the components are; phase 6 (Days 26-28) taught
the meta-skill the round actually scores: whether YOU drive. This capstone ties
the three together into one runnable "staff round driver" and proves, with
asserts, the behaviors that separate a staff pass from a senior downgrade:

  (1) SURFACE TRADEOFFS UNPROMPTED for the system's context   (Day 28)
  (2) DRIVE THE SCALING CURVEBALL as a sequence of moving bottlenecks  (Day 27)
  (3) OWN THE MULTI-REGION posture and its cost               (Day 27)
  (4) SCORE THE ROUND on driving vs being-led behaviors       (Day 26)

Deterministic, stdlib only, exits 0.

=============================================================================
THE PROBLEM WE DRIVE — "design a URL-shortener read path at scale"
=============================================================================
Context tags: read_heavy, low_latency, spiky (a viral link), multi_region.
Components (load / capacity, and whether they can scale out):
    app_tier      : stateless, scales out
    redirect_cache: the hot read path
    primary_db     : the write + source-of-truth store
    id_sequencer   : a single global counter (a COORDINATION point)
The staff move is to name the tradeoffs, then when hit with "now 10x / now
multi-region", respond structurally instead of freezing.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


# =============================================================================
# Day 28 — surface tradeoffs unprompted, by context
# =============================================================================

_TRADEOFF = {
    "read_heavy": "cache/replica: trade freshness (lag) for read throughput",
    "write_heavy": "shard by key: trade cross-shard txns for write scale",
    "strong_consistency": "consistency vs availability (CAP): trade availability for correctness",
    "spiky": "async queue / request-coalescing: trade latency for burst absorption",
    "multi_region": "consistency posture: trade write latency / global consistency for locality",
    "low_latency": "precompute/denormalize: trade write amplification for O(1) reads",
}
_ORDER = ["read_heavy", "write_heavy", "strong_consistency", "spiky",
          "multi_region", "low_latency"]


def tradeoffs_to_raise(tags: List[str]) -> List[str]:
    present = set(tags)
    return [_TRADEOFF[t] for t in _ORDER if t in present]


# =============================================================================
# Day 27 — the moving-bottleneck scaling driver
# =============================================================================

@dataclass
class Component:
    name: str
    load: float
    capacity: float
    scalable: bool = True


def _util(c: Component, mult: float) -> float:
    return c.load * mult / c.capacity


def next_bottleneck(components: List[Component], mult: float) -> Optional[str]:
    saturating = [(c.name, _util(c, mult)) for c in components if _util(c, mult) > 1.0]
    return max(saturating, key=lambda nv: nv[1])[0] if saturating else None


def scale_sequence(components: List[Component], mult: float) -> List[str]:
    comps = [Component(c.name, c.load, c.capacity, c.scalable) for c in components]
    by_name = {c.name: c for c in comps}
    addressed: List[str] = []
    while True:
        nb = next_bottleneck(comps, mult)
        if nb is None:
            break
        c = by_name[nb]
        if not c.scalable:
            addressed.append(f"REDESIGN:{nb}")
            break
        c.capacity *= 2
        if nb not in addressed:
            addressed.append(nb)
    return addressed


# =============================================================================
# Day 27 — multi-region: state the axis, pick a posture, own its cost
# =============================================================================

_REGION_POSTURE = {
    # posture -> (what it optimizes, the cost you own)
    "single_write_region": ("strong consistency, simple", "cross-region write latency for far users"),
    "multi_primary": ("low local write latency", "conflict resolution / eventual consistency"),
    "read_local_write_global": ("fast local reads", "writes still pay the global hop"),
}


def region_posture(need_strong_writes: bool) -> Tuple[str, str, str]:
    """Name the axis (writes are the hard part; reads replicate) and pick a
    posture with its cost owned."""
    if need_strong_writes:
        posture = "single_write_region"
    else:
        posture = "multi_primary"
    optimizes, cost = _REGION_POSTURE[posture]
    return posture, optimizes, cost


# =============================================================================
# Day 26 — score the round: driving vs being led
# =============================================================================

_DRIVING = {"proposed_scope", "tradeoff_unprompted", "made_recommendation",
            "self_selected_hard_part", "timeboxed", "stated_assumptions"}


def round_verdict(behaviors: List[str]) -> Tuple[float, str]:
    if not behaviors:
        return (0.0, "senior: had to drive the conversation")
    frac = sum(1 for b in behaviors if b in _DRIVING) / len(behaviors)
    return (frac, "staff" if frac >= 0.6 else "senior: had to drive the conversation")


# =============================================================================
# THE DRIVER — run the whole staff round on the problem
# =============================================================================

@dataclass
class StaffRound:
    tags: List[str]
    components: List[Component]

    def drive(self, load_multiplier: float, need_strong_writes: bool,
              behaviors: List[str]) -> Dict:
        return {
            "tradeoffs_raised": tradeoffs_to_raise(self.tags),
            "first_bottleneck": next_bottleneck(self.components, load_multiplier),
            "scaling_sequence": scale_sequence(self.components, load_multiplier),
            "region": region_posture(need_strong_writes),
            "verdict": round_verdict(behaviors),
        }


def _problem() -> StaffRound:
    return StaffRound(
        tags=["read_heavy", "low_latency", "spiky", "multi_region"],
        components=[
            Component("app_tier", load=100, capacity=1000, scalable=True),
            Component("redirect_cache", load=100, capacity=250, scalable=True),
            Component("primary_db", load=100, capacity=180, scalable=True),
            Component("id_sequencer", load=100, capacity=350, scalable=False),  # coordination point
        ],
    )


# =============================================================================
# DEMOS — prove the staff behaviors
# =============================================================================

def demo_surfaces_the_right_tradeoffs() -> None:
    r = _problem()
    raised = tradeoffs_to_raise(r.tags)
    # the read-heavy, low-latency, spiky, multi-region system must volunteer all
    # four of those tradeoffs, unprompted and in a stable order.
    assert any("read throughput" in t for t in raised)
    assert any("burst absorption" in t for t in raised)
    assert any("consistency posture" in t for t in raised)
    assert len(raised) == 4
    print(f"[ok] Day 28 — raised {len(raised)} tradeoffs UNPROMPTED for the "
          f"context (read-heavy / low-latency / spiky / multi-region)")


def demo_scaling_finds_the_coordination_point() -> None:
    r = _problem()
    # At 10x, the stateless app_tier has headroom; the real limit is the single
    # id_sequencer (a coordination point) — the staff catch, not the app tier.
    assert next_bottleneck(r.components, 1) is None            # fits at 1x
    seq = scale_sequence(r.components, 10)
    assert "app_tier" not in seq                               # never the bottleneck
    assert seq[-1] == "REDESIGN:id_sequencer"                  # the unscalable point
    # cache and db get scaled before the coordination wall is hit
    assert "redirect_cache" in seq and "primary_db" in seq
    print(f"[ok] Day 27 — drove 10x as moving bottlenecks {seq} → the single "
          f"id_sequencer can't scale out, so REDESIGN it (partitioned/batched ids)")


def demo_owns_the_region_posture() -> None:
    # Strong writes -> single write region, and you OWN the cost (far-user write
    # latency). Relaxed writes -> multi-primary, owning conflict resolution.
    posture, optimizes, cost = region_posture(need_strong_writes=True)
    assert posture == "single_write_region" and "latency" in cost
    posture2, _, cost2 = region_posture(need_strong_writes=False)
    assert posture2 == "multi_primary" and "conflict" in cost2
    print(f"[ok] Day 27 — multi-region: picked '{posture}' and owned its cost "
          f"('{cost}') instead of hand-waving 'add regions'")


def demo_scores_driving_vs_led() -> None:
    r = _problem()
    # A candidate who drove: proposed scope, volunteered tradeoffs, recommended,
    # self-selected the hard part, timeboxed -> staff.
    driving = ["proposed_scope", "tradeoff_unprompted", "made_recommendation",
               "self_selected_hard_part", "timeboxed"]
    out = r.drive(10, need_strong_writes=True, behaviors=driving)
    assert out["verdict"][1] == "staff"
    # Same diagram, but the interviewer had to steer -> senior downgrade.
    led = ["waited_for_scope", "tradeoff_when_asked", "enumerated_options",
           "followed_pointer", "ran_out_of_time"]
    out2 = r.drive(10, need_strong_writes=True, behaviors=led)
    assert out2["verdict"][1] == "senior: had to drive the conversation"
    # both produced the SAME technical output — only the driving differs
    assert out["scaling_sequence"] == out2["scaling_sequence"]
    print(f"[ok] Day 26 — same design, two verdicts: driving → '{out['verdict'][1]}' "
          f"vs led → '{out2['verdict'][1]}' (the round scores who steered)")


def main() -> None:
    demo_surfaces_the_right_tradeoffs()
    demo_scaling_finds_the_coordination_point()
    demo_owns_the_region_posture()
    demo_scores_driving_vs_led()
    print("\nCapstone passed — drove scope, tradeoffs, the 10x + multi-region "
          "curveballs, and scored the round at staff altitude.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The staff round scores WHO DROVE, not the diagram: two identical designs get
#   different levels on scoping, unprompted tradeoffs, recommendations, deep-dive
#   selection, timeboxing, and stated assumptions.
# - Surface the tradeoff for each context tag UNPROMPTED (Day 28) — choice, what
#   you give up, and the condition you'd switch on.
# - Drive the 10x curveball as a SEQUENCE OF MOVING BOTTLENECKS (Day 27): find the
#   least-headroom component, scale it with a named technique, find the next — and
#   catch that the true limit is usually a single COORDINATION point you must
#   REDESIGN, not the stateless tier.
# - Own the multi-region posture and its cost; state the axis ("writes are the
#   hard part; reads replicate") before picking.
# - The most repeated downgrade is "strong engineer, but I had to drive the
#   conversation." Everything here exists so that never gets written.
# =============================================================================

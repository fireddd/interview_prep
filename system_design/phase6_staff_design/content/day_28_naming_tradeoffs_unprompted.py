"""
=============================================================================
Day 28 — Naming Tradeoffs Unprompted
=============================================================================

Probed at: every senior/staff design round, continuously. The habit that most
separates "drew a correct system" from "reasoned about a system": surfacing the
tradeoff behind each choice BEFORE the interviewer asks "why?". A design is a
sequence of decisions; a staff answer narrates the decision AND its cost, in the
same breath, unprompted.

    Weak:   "I'll use a NoSQL store."
    Staff:  "I'll use a sharded KV store — I'm trading query flexibility and
             multi-key transactions for predictable O(1) reads at 200k QPS.
             If we later needed ad-hoc analytics I'd add a separate OLAP path
             rather than compromise the serving store."

Notice the shape: CHOICE → what you're GIVING UP → the CONDITION under which
you'd choose differently. That third clause ("if X changed, I'd do Y") is the
staff tell — it proves you chose, not defaulted.

=============================================================================
THE POINT: there is no free lunch — every choice buys one thing with another
=============================================================================

You should be able to state the axis for every building block you place. The
catalog below is the vocabulary; the skill is reaching for the right one in
context and volunteering it. The interviewer is listening for whether you KNOW
what you gave up.

Below: a runnable catalog of the recurring design tradeoffs (each as
choice A vs B, the axis, and the "pick A when…/pick B when…" conditions), plus a
`tradeoffs_to_raise()` helper that, given a design's context tags (read-heavy,
needs-strong-consistency, spiky, multi-region…), returns the specific tradeoffs
you should surface UNPROMPTED for that system. Drill it: before each design, list
the context tags, then rehearse volunteering each tradeoff it returns.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set


@dataclass(frozen=True)
class Tradeoff:
    decision: str            # the choice point
    option_a: str
    option_b: str
    axis: str                # what you're trading
    pick_a_when: str
    pick_b_when: str
    triggers: frozenset = field(default_factory=frozenset)  # context tags that raise it


# The recurring design tradeoffs — the ones a staff candidate volunteers.
CATALOG: List[Tradeoff] = [
    Tradeoff("Consistency model", "Strong", "Eventual",
             "correctness/latency vs availability/throughput",
             "money, inventory, uniqueness — reads must reflect last write",
             "feeds, counts, social — stale-by-seconds is fine and cheaper",
             frozenset({"needs-strong-consistency", "read-heavy", "multi-region"})),
    Tradeoff("Feed/materialization", "Fan-out on write (push)", "Fan-out on read (pull)",
             "write amplification vs read cost",
             "read-heavy, bounded fan-out — precompute for cheap reads",
             "write-heavy or huge fan-out (celebrity) — compute at read time",
             frozenset({"read-heavy", "social-graph"})),
    Tradeoff("Datastore", "SQL / relational", "NoSQL / KV / wide-column",
             "query flexibility + transactions vs horizontal scale + O(1) access",
             "complex queries, joins, ACID across rows",
             "known access patterns, massive scale, predictable latency",
             frozenset({"high-scale", "simple-access", "needs-transactions"})),
    Tradeoff("Sync vs async", "Synchronous call", "Async via queue",
             "simplicity/latency vs decoupling/burst absorption",
             "the caller needs the result now and the callee is fast",
             "spiky load, slow work, or you need to decouple failures",
             frozenset({"spiky", "slow-downstream"})),
    Tradeoff("Write path", "Single primary", "Sharded / multi-writer",
             "simple ordering vs write scalability + rebalancing cost",
             "write volume fits one node; you want simple ordering",
             "writes exceed one node — shard on a good partition key",
             frozenset({"high-scale", "write-heavy"})),
    Tradeoff("Cache write policy", "Write-through", "Write-back",
             "durability/consistency vs write latency",
             "can't lose writes; reads must be fresh",
             "write-heavy and can tolerate a small loss window for speed",
             frozenset({"write-heavy", "read-heavy"})),
    Tradeoff("Multi-region posture", "Active-passive", "Active-active",
             "simplicity vs local latency + write-conflict complexity",
             "simple DR, can tolerate failover RTO/RPO",
             "need low latency + availability everywhere; will resolve conflicts",
             frozenset({"multi-region", "low-latency-global"})),
    Tradeoff("Delivery semantics", "At-least-once + idempotency", "Exactly-once (illusion)",
             "practical reliability vs the cost of pretending",
             "almost always — make consumers idempotent",
             "rarely worth the coordination; usually a red flag if demanded",
             frozenset({"messaging", "needs-transactions"})),
]


def tradeoffs_to_raise(context_tags: Set[str]) -> List[Tradeoff]:
    """Given a system's context (its tags), return the tradeoffs you should
    surface UNPROMPTED — the ones whose triggers match this system. This is the
    pre-flight checklist: tag the problem, then volunteer each of these."""
    hits = [t for t in CATALOG if t.triggers & set(context_tags)]
    # Stable, decision-alphabetical order for a predictable rehearsal script.
    return sorted(hits, key=lambda t: t.decision)


def phrase(t: Tradeoff, chosen: str) -> str:
    """Format the staff-shaped sentence: choice → cost → condition."""
    other = t.option_b if chosen == t.option_a else t.option_a
    other_when = t.pick_b_when if chosen == t.option_a else t.pick_a_when
    return (f"I'll use {chosen} — trading {t.axis}. "
            f"I'd switch to {other} if: {other_when}.")


# --- Demos -------------------------------------------------------------------

def demo_feed_context_surfaces_right_tradeoffs() -> None:
    # A news-feed design: read-heavy + social-graph + high-scale.
    raise_list = tradeoffs_to_raise({"read-heavy", "social-graph", "high-scale"})
    decisions = {t.decision for t in raise_list}
    # It should tell you to volunteer the fan-out and consistency tradeoffs.
    assert "Feed/materialization" in decisions
    assert "Consistency model" in decisions
    print(f"[ok] feed context → raise {len(raise_list)} tradeoffs unprompted:")
    for t in raise_list:
        print(f"       - {t.decision}: {t.option_a} vs {t.option_b}")


def demo_payments_context_raises_consistency_and_txns() -> None:
    raise_list = tradeoffs_to_raise({"needs-strong-consistency", "needs-transactions"})
    decisions = {t.decision for t in raise_list}
    assert "Consistency model" in decisions
    assert "Datastore" in decisions or "Delivery semantics" in decisions
    print(f"[ok] payments context → {sorted(decisions)}")


def demo_phrase_has_the_staff_shape() -> None:
    fanout = next(t for t in CATALOG if t.decision == "Feed/materialization")
    sentence = phrase(fanout, "Fan-out on write (push)")
    # choice + trade + the 'I'd switch if' condition all present
    assert "trading" in sentence and "switch to" in sentence and "if:" in sentence
    print(f"[ok] staff-shaped sentence: \"{sentence}\"")


def demo_no_matching_context_is_empty() -> None:
    assert tradeoffs_to_raise({"totally-unknown-tag"}) == []
    print("[ok] unknown context raises nothing (tag your problem honestly first)")


def main() -> None:
    demo_feed_context_surfaces_right_tradeoffs()
    demo_payments_context_raises_consistency_and_txns()
    demo_phrase_has_the_staff_shape()
    demo_no_matching_context_is_empty()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Every design choice buys one property with another. State the axis for every
#   building block you place — unprompted. The interviewer is scoring whether you
#   KNOW what you gave up.
# - The staff sentence shape: CHOICE → what you're GIVING UP → the CONDITION
#   under which you'd choose differently ("I'd switch to X if Y"). The third
#   clause proves you chose rather than defaulted.
# - Pre-flight the design: tag the problem (read-heavy? strong-consistency?
#   spiky? multi-region?) and let that surface the specific tradeoffs to raise —
#   don't wait to be asked "why?".
# - Memorize the catalog's axes: strong vs eventual, push vs pull, SQL vs NoSQL,
#   sync vs async, single-primary vs sharded, write-through vs write-back,
#   active-passive vs active-active, at-least-once+idempotent vs "exactly-once".
# - "Exactly-once" as a demand is usually a red flag — volunteer at-least-once +
#   idempotent consumers instead, and say why.
# - Pair with Day 26 (driving) and Day 27 (curveballs): scoping, tradeoffs, and
#   curveball playbooks are the three staff-design muscles.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Martin Kleppmann, "Please stop calling databases CP or AP" — the discipline
#   of naming the specific consistency / latency tradeoff instead of defaulting
#   to a label; Day 28's exact thesis, from the DDIA author —
#   https://martin.kleppmann.com/2015/05/11/please-stop-calling-databases-cp-or-ap.html
# - Michael Nygard, "Documenting Architecture Decisions" (ADRs) — the
#   Context -> Decision -> Consequences shape: state each decision AND what it
#   costs — https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions
# =============================================================================

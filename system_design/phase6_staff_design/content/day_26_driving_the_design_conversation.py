"""
=============================================================================
Day 26 — Driving the Design Conversation (Senior → Staff)
=============================================================================

Probed at: every staff/senior loop — Databricks, Stripe, Uber, DE Shaw, Google.
This is the phase the earlier case studies (Days 18-25) DON'T teach: they teach
WHAT the components are; this teaches the meta-skill the round actually scores at
staff level — whether YOU drive the design or the interviewer has to.

The uncomfortable truth about the staff design round: two candidates can produce
the SAME architecture and get different levels. The delta is not the diagram —
it's who was steering. Staff signal = you led the scoping, surfaced the
tradeoffs before you were asked, made recommendations (not just enumerations),
and drove the deep dive to the part that actually mattered.

=============================================================================
SENIOR vs STAFF — the same problem, a different altitude
=============================================================================

  Behavior              Senior (being led)            Staff (driving)
  --------------------  ----------------------------  ------------------------------
  Requirements          waits for interviewer to      proposes scope, states what's
                        specify scale/constraints     IN and OUT, gets agreement
  Tradeoffs             names them WHEN ASKED          surfaces them UNPROMPTED, with
                                                       a recommendation + the "why"
  Options               lists A, B, C                  "I'd pick B because X; A if Y
                                                       changes" — commits + conditions
  Deep dive             goes where interviewer points  self-selects the riskiest part
                                                       and says why it's the hard part
  Curveball (10x/       reacts, sometimes freezes      has a playbook: names the next
   region/disagreement)                                bottleneck before re-deriving
  Clock                 runs out in the deep dive      timeboxes; "let me spend 10 of
                                                       our 40 min on the hard part"
  Uncertainty           hides it or bluffs             states assumptions explicitly,
                                                       flags what he'd validate

The single most repeated staff downgrade: "strong engineer, but I had to drive
the conversation." Everything below is designed so that never gets written.

=============================================================================
THE DRIVING MOVES (say these out loud, every design)
=============================================================================

1. SCOPE OUT LOUD: "I'll assume read-heavy, 100M DAU, eventual consistency OK
   for the feed; I'm treating ranking and ads as out of scope. Sound right?"
   → You proposed the box you're going to fill. That's leadership.

2. TRADEOFF-FIRST, UNPROMPTED: don't wait to be asked "why NoSQL?". Say "I'll
   shard on user_id in a KV store — I'm trading ad-hoc query flexibility for
   predictable O(1) reads at this scale; if we needed analytical queries I'd add
   a separate OLAP path." Name the cost of your own choice.

3. RECOMMEND, DON'T ENUMERATE: "push vs pull vs hybrid — I recommend hybrid,
   push for the 99% and pull for celebrities" beats reciting three options and
   looking up for approval.

4. SELF-SELECT THE DEEP DIVE: "The interesting part here isn't the CRUD — it's
   the fan-out under the celebrity skew. Can I spend our deep-dive time there?"

5. TIMEBOX AND NARRATE THE PLAN: "45 minutes — I'll take 8 on requirements +
   estimation, 10 on the high-level, 20 on the hard part, 7 buffer." Then hold it.

6. MANAGE UNCERTAINTY HONESTLY: "I don't remember Kafka's exact default
   retention; the point is the log is replayable — I'd verify the number."
   Honesty about the boundary of your knowledge reads as senior, not weak.

Below: a runnable rubric that scores a design SESSION (as a set of driving moves
you did/didn't make) against the staff bar, so you can rehearse until the score
is consistently staff-level. Use it to self-grade after each out-loud drill.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set


# The driving moves, each mapped to the staff signal it produces.
DRIVING_MOVES = {
    "scoped_out_loud":        "Proposed scope + in/out, got agreement",
    "tradeoff_unprompted":    "Surfaced a tradeoff before being asked",
    "made_recommendation":    "Committed to a choice with a 'why' (not just A/B/C)",
    "self_selected_deepdive": "Named the hard part and drove to it",
    "timeboxed":              "Stated and held a time budget",
    "quantified":             "Back-of-envelope numbers shaped a decision",
    "handled_curveball":      "Had a playbook for 10x / region / disagreement",
    "stated_assumptions":     "Flagged uncertainty instead of bluffing",
}

# The four that most separate staff from senior — missing these caps your level.
STAFF_CRITICAL = {
    "tradeoff_unprompted", "made_recommendation",
    "self_selected_deepdive", "handled_curveball",
}


@dataclass
class DesignSession:
    """A rehearsed (or real) session, recorded as the moves you actually made."""
    moves_made: Set[str] = field(default_factory=set)


def grade_session(s: DesignSession) -> Dict[str, object]:
    """Score against the staff bar. Returns level, coverage, and the specific
    driving moves to add next — the debrief you run after each out-loud rep."""
    made = s.moves_made & set(DRIVING_MOVES)
    missing = set(DRIVING_MOVES) - made
    critical_missing = STAFF_CRITICAL & missing
    coverage = len(made) / len(DRIVING_MOVES)
    if not critical_missing and coverage >= 0.75:
        level = "STAFF"
    elif coverage >= 0.5:
        level = "SENIOR (led the conversation only partly)"
    else:
        level = "MID (interviewer had to drive)"
    return {
        "level": level,
        "coverage": coverage,
        "critical_missing": sorted(critical_missing),
        "next_reps": [DRIVING_MOVES[m] for m in sorted(critical_missing)] or ["hold this bar"],
    }


# --- Demos -------------------------------------------------------------------

def demo_staff_session_grades_staff() -> None:
    s = DesignSession(moves_made=set(DRIVING_MOVES))     # made every move
    r = grade_session(s)
    assert r["level"] == "STAFF"
    assert r["critical_missing"] == []
    print(f"[ok] full-driving session → {r['level']} (coverage {r['coverage']:.0%})")


def demo_good_diagram_but_led_downgrades() -> None:
    # The classic trap: correct architecture, but the interviewer drove — no
    # unprompted tradeoffs, no recommendation, no self-selected deep dive.
    s = DesignSession(moves_made={"scoped_out_loud", "quantified",
                                  "timeboxed", "stated_assumptions"})
    r = grade_session(s)
    assert r["level"].startswith("SENIOR")
    assert "made_recommendation" in r["critical_missing"]
    assert "self_selected_deepdive" in r["critical_missing"]
    print(f"[ok] 'strong but I had to drive' → {r['level']}")
    print(f"      next reps: {r['next_reps']}")


def demo_mid_session() -> None:
    s = DesignSession(moves_made={"quantified"})
    r = grade_session(s)
    assert r["level"].startswith("MID")
    print(f"[ok] mostly-led session → {r['level']} (coverage {r['coverage']:.0%})")


def demo_missing_one_critical_caps_level() -> None:
    # Seven of eight moves — but NOT handling the curveball. Still capped.
    s = DesignSession(moves_made=set(DRIVING_MOVES) - {"handled_curveball"})
    r = grade_session(s)
    assert r["level"] != "STAFF"                 # one critical gap caps it
    assert r["critical_missing"] == ["handled_curveball"]
    print(f"[ok] 7/8 moves but froze on the curveball → {r['level']} "
          f"(the curveball playbook is Day 27)")


def main() -> None:
    demo_staff_session_grades_staff()
    demo_good_diagram_but_led_downgrades()
    demo_mid_session()
    demo_missing_one_critical_caps_level()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Staff isn't a better diagram — it's who DROVE. The recurring downgrade note
#   is "strong engineer, but I had to drive the conversation." Never earn it.
# - The four staff-critical moves: surface tradeoffs UNPROMPTED, make a
#   RECOMMENDATION (commit + condition, not A/B/C), SELF-SELECT the deep dive,
#   and have a CURVEBALL playbook (Day 27). Missing any one caps your level.
# - Scope OUT LOUD and get agreement — proposing the box you'll fill is
#   leadership; waiting to be told the constraints is being led.
# - Name the cost of your OWN choice before you're asked ("I'm trading query
#   flexibility for O(1) reads"). Self-critique reads as senior judgment.
# - Timebox and narrate the plan ("8 min requirements, 20 on the hard part");
#   running out of clock in the deep dive is a preventable mid-level tell.
# - State assumptions and flag the edge of your knowledge instead of bluffing —
#   honesty about uncertainty is a staff signal, not a weakness.
# - Rehearse with the 8 drills in cross_curriculum/verbal_rehearsal/design_drills/
#   and self-grade with grade_session() until STAFF is consistent. See Day 27 for
#   the curveball playbook and Day 28 for surfacing tradeoffs unprompted.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Hello Interview, "5 Keys to Staff-Level System Design Interviews" — the
#   signals staff+ interviewers actually score: proactiveness, self-selecting
#   the deep dive, cutting complexity, peer-level communication —
#   https://www.hellointerview.com/blog/staff-level-system-design
# - Hello Interview, "Delivery Framework" — the timed sequence for driving a
#   design round (requirements -> high-level -> deep dive) so you narrate and
#   hold a plan instead of being led —
#   https://www.hellointerview.com/learn/system-design/in-a-hurry/delivery
# - Will Larson, StaffEng "Staff Archetypes" — how the Tech Lead / Architect
#   roles create and drive technical direction (the leadership this phase
#   rehearses) — https://staffeng.com/guides/staff-archetypes/
# =============================================================================

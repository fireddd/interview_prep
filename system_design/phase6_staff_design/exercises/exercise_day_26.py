"""
Exercise — Day 26: Driving the Design Conversation (senior vs staff scorer)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two candidates can draw the SAME architecture and get different levels; the delta
is who was STEERING. Implement a scorer that, given the behaviors a candidate
exhibited across a design round, decides staff (driving) vs senior (being led) —
and reproduces the single most common downgrade: "strong engineer, but I had to
drive the conversation."

Each design moment has a senior (led) and a staff (driving) version:
    scope       : waited_for_scope        vs proposed_scope
    tradeoffs   : tradeoff_when_asked      vs tradeoff_unprompted
    options     : enumerated_options       vs made_recommendation
    deep_dive   : followed_pointer         vs self_selected_hard_part
    clock       : ran_out_of_time          vs timeboxed
    uncertainty : bluffed                  vs stated_assumptions

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Two candidates produce the same diagram; one is staff, one senior. What's the
    delta the round actually scores?
Q2. What is the single most repeated staff downgrade line?
Q3. Contrast the senior vs staff move for "options".
Q4. What does a staff engineer do with the deep dive that a senior doesn't?
Q5. How should you handle uncertainty at staff level?

--- ANSWERS ---
A1. Who was DRIVING — did the candidate lead scoping, surface tradeoffs unprompted,
    make recommendations (not just enumerate), self-select the risky deep dive,
    and timebox — or did the interviewer have to steer?
A2. "Strong engineer, but I had to drive the conversation." It caps you at senior
    no matter how clean the diagram is.
A3. Senior ENUMERATES ("A, B, or C"); staff COMMITS with a condition ("I'd pick B
    because X; A if Y changes") — proving a decision, not a menu.
A4. Self-selects the RISKIEST part and says why it's the hard part, instead of
    waiting for the interviewer to point at what to deep-dive.
A5. State assumptions EXPLICITLY and flag what you'd validate — never hide it or
    bluff. Naming an assumption is a driving move; bluffing is a senior tell.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
Implement:
  is_driving(behavior) -> bool
      True iff `behavior` is a staff (driving) version (see the senior-vs-staff mapping at the top of this file).
  round_verdict(behaviors) -> (driving_fraction: float, verdict: str)
      driving_fraction = fraction of behaviors that are driving moves.
      verdict = "staff" if driving_fraction >= 0.6, else
                "senior: had to drive the conversation".
"""

from __future__ import annotations

from typing import List, Tuple

# The staff (driving) behavior for each design moment.
_DRIVING = {
    "proposed_scope",
    "tradeoff_unprompted",
    "made_recommendation",
    "self_selected_hard_part",
    "timeboxed",
    "stated_assumptions",
}
# The senior (being-led) counterparts (for validation of known tags).
_LED = {
    "waited_for_scope",
    "tradeoff_when_asked",
    "enumerated_options",
    "followed_pointer",
    "ran_out_of_time",
    "bluffed",
}


def is_driving(behavior: str) -> bool:
    # TODO(you): True iff behavior is a staff/driving move. Remove and implement.
    raise NotImplementedError


def round_verdict(behaviors: List[str]) -> Tuple[float, str]:
    # TODO(you): driving fraction + verdict ("staff" if >= 0.6 else the downgrade).
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_is_driving(behavior: str) -> bool:
    return behavior in _DRIVING


def _ref_round_verdict(behaviors):
    if not behaviors:
        return (0.0, "senior: had to drive the conversation")
    frac = sum(1 for b in behaviors if _ref_is_driving(b)) / len(behaviors)
    verdict = "staff" if frac >= 0.6 else "senior: had to drive the conversation"
    return (frac, verdict)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    assert _ref_is_driving("proposed_scope") is True
    assert _ref_is_driving("waited_for_scope") is False
    assert _ref_is_driving("made_recommendation") is True
    assert _ref_is_driving("enumerated_options") is False

    # every tag is either a driving or a led move (no typos in the catalog)
    assert _DRIVING.isdisjoint(_LED)

    # an all-driving round -> staff
    staff_round = list(_DRIVING)
    frac, verdict = _ref_round_verdict(staff_round)
    assert frac == 1.0 and verdict == "staff"

    # an all-led round -> the classic downgrade
    senior_round = list(_LED)
    frac, verdict = _ref_round_verdict(senior_round)
    assert frac == 0.0 and verdict == "senior: had to drive the conversation"

    # a mostly-led round (drove only scope) still downgrades: right diagram,
    # wrong altitude.
    mixed = ["proposed_scope", "tradeoff_when_asked", "enumerated_options",
             "followed_pointer", "bluffed"]
    frac, verdict = _ref_round_verdict(mixed)
    assert frac < 0.6 and verdict == "senior: had to drive the conversation"

    # drove 4 of 6 -> staff
    strong = ["proposed_scope", "tradeoff_unprompted", "made_recommendation",
              "self_selected_hard_part", "ran_out_of_time", "bluffed"]
    frac, verdict = _ref_round_verdict(strong)
    assert frac >= 0.6 and verdict == "staff"

    # match the student stubs if implemented
    try:
        d = is_driving("proposed_scope")
    except NotImplementedError:
        d = None
    if d is not None:
        assert is_driving("proposed_scope") is True
        assert round_verdict(senior_round)[1] == "senior: had to drive the conversation"
        assert round_verdict(staff_round)[1] == "staff"


if __name__ == "__main__":
    tests()
    print("All tests passed.")

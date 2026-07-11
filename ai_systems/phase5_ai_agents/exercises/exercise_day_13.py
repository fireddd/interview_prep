"""
Exercise — Day 13: The Agentic Harness (tool surface, context, orchestration)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
A CLI agent starts with bash for breadth, then PROMOTES an action to a
dedicated tool when the harness needs to gate, verify, render, or parallelize
it. Reversibility is the axis: hard-to-reverse actions deserve their own gated
tool; read-only breadth stays bash. Implement the promotion decision.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Three things a CLI/agentic harness owns around the loop?
Q2. What does bash give you, and what can't the harness see about a bash call?
Q3. When do you promote an action from bash to a dedicated tool? Name the axis.
Q4. Four reasons a dedicated tool beats an opaque bash string.
Q5. Why use a coordinator + sub-agents, and what does it cost?

--- ANSWERS ---
A1. The TOOL SURFACE, CONTEXT ENGINEERING, and ORCHESTRATION.
A2. Bash gives maximum breadth (it can do almost anything), but the harness only
    sees an opaque command STRING — it can't tell a safe grep from an rm -rf.
A3. Promote when you must GATE it (hard-to-reverse), VERIFY it (staleness
    checks), RENDER it (diffs), or PARALLELIZE it (mark read-only parallel-safe).
    Reversibility is the axis.
A4. Gate (require confirmation), Check/verify (reject stale edits), Render (show
    a diff), Parallelize (mark read-only tools parallel-safe).
A5. Sub-agents run fan-out work in ISOLATED context and return small results, so
    the coordinator's context isn't polluted and independent tasks run in
    parallel. Cost: coordination overhead and no shared memory between them.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement should_promote_to_tool(action) -> (bool, reason).
`action` is a dict with keys:
  - "reversible": bool  (False => hard to reverse)
  - "needs_confirmation": bool
  - "needs_staleness_check": bool
  - "needs_diff_render": bool
  - "parallel_safe": bool  (a read-only action that could run in parallel)
Promote (return True) with the FIRST matching reason, in this priority:
  1. not reversible OR needs_confirmation -> "gate"
  2. needs_staleness_check               -> "verify"
  3. needs_diff_render                    -> "render"
  4. parallel_safe                        -> "parallelize"
Otherwise return (False, "bash") — leave it to bash for breadth.
NOTE: a read-only breadth action (parallel_safe but harmless) still promotes to
a parallel-safe tool ONLY if you WANT it parallelized; a plain read-only lookup
with parallel_safe=False stays bash.
"""

from __future__ import annotations

from typing import Tuple


def should_promote_to_tool(action: dict) -> Tuple[bool, str]:
    # TODO(you): apply the reversibility-first priority above.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_should_promote(action):
    if not action.get("reversible", True) or action.get("needs_confirmation"):
        return (True, "gate")
    if action.get("needs_staleness_check"):
        return (True, "verify")
    if action.get("needs_diff_render"):
        return (True, "render")
    if action.get("parallel_safe"):
        return (True, "parallelize")
    return (False, "bash")


# =============================================================================
# TESTS
# =============================================================================

def _action(**kw):
    base = {"reversible": True, "needs_confirmation": False,
            "needs_staleness_check": False, "needs_diff_render": False,
            "parallel_safe": False}
    base.update(kw)
    return base


def tests() -> None:
    # a destructive (hard-to-reverse) action is gated as a dedicated tool
    delete = _action(reversible=False)
    assert _ref_should_promote(delete) == (True, "gate")

    send_email = _action(needs_confirmation=True)
    assert _ref_should_promote(send_email) == (True, "gate")

    # an edit that must reject stale files -> verify tool
    edit = _action(needs_staleness_check=True, needs_diff_render=True)
    assert _ref_should_promote(edit) == (True, "verify")   # gate>verify>render

    # a pure diff render (no staleness) -> render tool
    show = _action(needs_diff_render=True)
    assert _ref_should_promote(show) == (True, "render")

    # a read-only breadth action stays bash
    grep = _action()
    assert _ref_should_promote(grep) == (False, "bash")

    # a read-only action we explicitly want parallelized -> parallelize tool
    fanout_read = _action(parallel_safe=True)
    assert _ref_should_promote(fanout_read) == (True, "parallelize")

    # priority: gate wins over everything else present
    combo = _action(reversible=False, needs_staleness_check=True,
                    needs_diff_render=True, parallel_safe=True)
    assert _ref_should_promote(combo) == (True, "gate")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

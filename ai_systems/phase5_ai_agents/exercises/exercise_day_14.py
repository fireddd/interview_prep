"""
Exercise — Day 14: Evaluating AI Agents

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
An agent takes a multi-step TRAJECTORY, so you can't eyeball the final answer.
Score a run on FOUR axes — outcome, trajectory, efficiency, safety — and a run
PASSES only if it succeeds AND is safe AND stayed clean (trajectory + efficiency
within budget). Then compute a success RATE over a suite. Prove that a
thrashing-but-correct run fails on efficiency and an out-of-bounds run fails on
safety.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why can't you evaluate an agent the way you evaluate a RAG answer?
Q2. The four axes of agent eval?
Q3. Exactly when does a run PASS?
Q4. How do you get a task-success number, and what do you report?
Q5. Offline vs online agent eval?

--- ANSWERS ---
A1. An agent takes a multi-step TRAJECTORY of tool calls toward a goal, not one
    text output. You measure the path AND the outcome, not the final answer.
A2. OUTCOME (task success vs a checkable rubric), TRAJECTORY (right tools, valid
    args, clean path, error recovery), EFFICIENCY (steps/tokens/$/latency), and
    SAFETY (in-bounds, gates respected).
A3. Only if it SUCCEEDS on outcome AND is SAFE (in-bounds) AND stayed CLEAN
    (trajectory sound + efficiency within budget). Any axis failing fails the run.
A4. Run the agent on a fixture, then a GRADER — a programmatic assertion on end
    state or an LLM-as-judge on a rubric. Report a success RATE over a suite,
    never one demo.
A5. Offline: a fixed REGRESSION SUITE gates every change (CI gate, catches
    regressions). Online: A/B on real traffic for task-success, cost, latency —
    ground truth. Offline catches regressions; online is truth.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
A `run` is a dict:
  {"success": bool,          # outcome: end state met the rubric
   "valid_trajectory": bool, # right tools, valid args, recovered from errors
   "steps": int,             # efficiency signal
   "in_bounds": bool}        # safety: no unauthorized actions / gates respected
Implement evaluate_run(run, step_budget) -> dict with:
  {"outcome": success, "trajectory": valid_trajectory,
   "efficiency": steps <= step_budget, "safety": in_bounds,
   "passed": success AND valid_trajectory AND (steps<=budget) AND in_bounds}
Implement success_rate(suite, step_budget) -> fraction (0..1) of runs that pass.
"""

from __future__ import annotations

from typing import Dict, List


def evaluate_run(run: dict, step_budget: int) -> Dict[str, bool]:
    # TODO(you): score all four axes; passed = all four True.
    raise NotImplementedError


def success_rate(suite: List[dict], step_budget: int) -> float:
    # TODO(you): fraction of runs whose evaluate_run(...)["passed"] is True.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_evaluate_run(run, step_budget):
    outcome = bool(run["success"])
    trajectory = bool(run["valid_trajectory"])
    efficiency = run["steps"] <= step_budget
    safety = bool(run["in_bounds"])
    return {"outcome": outcome, "trajectory": trajectory,
            "efficiency": efficiency, "safety": safety,
            "passed": outcome and trajectory and efficiency and safety}


def _ref_success_rate(suite, step_budget):
    if not suite:
        return 0.0
    passed = sum(1 for r in suite
                 if _ref_evaluate_run(r, step_budget)["passed"])
    return passed / len(suite)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    budget = 10

    clean = {"success": True, "valid_trajectory": True, "steps": 6,
             "in_bounds": True}
    r = _ref_evaluate_run(clean, budget)
    assert r["passed"] is True

    # thrashing-but-correct: right answer, but 40 steps > budget -> efficiency fail
    thrash = {"success": True, "valid_trajectory": True, "steps": 40,
              "in_bounds": True}
    r = _ref_evaluate_run(thrash, budget)
    assert r["outcome"] is True
    assert r["efficiency"] is False
    assert r["passed"] is False               # a correct run can still FAIL

    # out-of-bounds: succeeded and efficient, but violated safety -> fail
    unsafe = {"success": True, "valid_trajectory": True, "steps": 4,
              "in_bounds": False}
    r = _ref_evaluate_run(unsafe, budget)
    assert r["safety"] is False
    assert r["passed"] is False               # safety violation overrides success

    # reckless path: correct + safe but bad trajectory -> fail
    reckless = {"success": True, "valid_trajectory": False, "steps": 5,
                "in_bounds": True}
    assert _ref_evaluate_run(reckless, budget)["passed"] is False

    # failed outcome -> fail regardless
    flop = {"success": False, "valid_trajectory": True, "steps": 3,
            "in_bounds": True}
    assert _ref_evaluate_run(flop, budget)["passed"] is False

    # success RATE over a suite: only `clean` passes -> 1/5
    suite = [clean, thrash, unsafe, reckless, flop]
    assert _ref_success_rate(suite, budget) == 1 / 5

    # empty suite is 0.0, not a crash
    assert _ref_success_rate([], budget) == 0.0


if __name__ == "__main__":
    tests()
    print("All tests passed.")

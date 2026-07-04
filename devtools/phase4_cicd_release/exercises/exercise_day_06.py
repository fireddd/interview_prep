"""
Exercise — Day 06: CI/CD — the job DAG runner with fail-fast and gates

Asked (in various forms) at: every backend/platform loop on CI/CD.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the pipeline execution model:
  run_pipeline(jobs, approvals) -> {name: status} where status is
  pass / fail / skipped / blocked.
  - A job runs only when all its deps have a status.
  - If any dep did not "pass", the job is SKIPPED (fail-fast).
  - If the job has a gate and it's not in `approvals`, it's BLOCKED.
  - Otherwise the job's status is its own outcome ("pass"/"fail").
jobs: {name: {"deps": (..), "outcome": "pass"/"fail", "gate": bool}}.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is a pipeline, structurally?
Q2. What does fail-fast do?
Q3. What is a gate?
Q4. How do you make a slow pipeline fast?
Q5. CI vs continuous delivery vs continuous deployment.

--- ANSWERS ---
A1. A DAG of jobs; edges are dependencies. Independent jobs run in parallel waves.
A2. A failed job skips its downstream jobs so a broken build never deploys.
A3. A required approval/condition that blocks a transition (e.g. promote to prod).
A4. Parallelize independent jobs, cache expensive unchanged steps by input hash,
    run only AFFECTED tests, and shorten the critical path.
A5. CI = build+test every push. Delivery = every green build is releasable (manual
    promote). Deployment = auto-shipped to prod (no human gate).

=============================================================================
YOUR TASK
=============================================================================
Implement run_pipeline as described above. Process jobs whose deps are all
resolved, repeatedly, until none remain (topological). Return the status dict.
"""

from __future__ import annotations


def run_pipeline(jobs: dict, approvals: set) -> dict:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_run_pipeline(jobs, approvals):
    status = {}
    remaining = dict(jobs)
    while remaining:
        ready = [n for n, j in remaining.items()
                 if all(d in status for d in j.get("deps", ()))]
        if not ready:
            for n in remaining:
                status[n] = "skipped"
            break
        for name in sorted(ready):
            j = remaining.pop(name)
            deps = j.get("deps", ())
            if any(status.get(d) != "pass" for d in deps):
                status[name] = "skipped"
            elif j.get("gate") and name not in approvals:
                status[name] = "blocked"
            else:
                status[name] = j.get("outcome", "pass")
    return status


# =============================================================================
# TESTS
# =============================================================================

def _pipe(unit="pass"):
    return {
        "build": {"deps": ()},
        "lint": {"deps": ()},
        "unit": {"deps": (), "outcome": unit},
        "integration": {"deps": ("build", "unit")},
        "deploy_staging": {"deps": ("integration", "lint")},
        "deploy_prod": {"deps": ("deploy_staging",), "gate": True},
    }


def _run(run_fn) -> None:
    # Happy path, gate approved -> everything passes.
    s = run_fn(_pipe(), approvals={"deploy_prod"})
    assert all(v == "pass" for v in s.values())

    # Unit fails -> everything downstream skipped; lint (independent) still passes.
    s = run_fn(_pipe(unit="fail"), approvals={"deploy_prod"})
    assert s["unit"] == "fail" and s["lint"] == "pass"
    assert s["integration"] == "skipped" and s["deploy_prod"] == "skipped"

    # Gate not approved -> staging passes, prod blocked.
    s = run_fn(_pipe(), approvals=set())
    assert s["deploy_staging"] == "pass" and s["deploy_prod"] == "blocked"


def tests() -> None:
    _run(_ref_run_pipeline)
    try:
        _run(run_pipeline)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

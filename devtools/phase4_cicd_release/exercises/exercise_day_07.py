"""
Exercise — Day 07: GitOps — the reconcile loop and canary rollout

Asked (in various forms) at: Argo/Flux-adjacent, k8s platform loops.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two control mechanisms:
  1. reconcile(desired, actual) -> changes applied (mutates `actual` to match
     `desired`, adding/updating/deleting keys). Idempotent on a converged system.
  2. canary_rollout(old, new, steps, health) -> (outcome, live_version, breached_at)
     where outcome is "promoted"/"rolled_back". Step through traffic %s; on the
     first health(new, pct) == False, roll back to `old`; if all pass, promote.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is GitOps in one sentence?
Q2. Why is a pull-based controller better than push for security?
Q3. Walk through a canary rollout.
Q4. Canary vs blue/green vs rolling.
Q5. When does canary NOT work?

--- ANSWERS ---
A1. Git is the source of truth for desired state; an in-cluster controller
    continuously reconciles actual -> desired (self-healing, audited).
A2. The controller inside the cluster pulls from git, so no external system needs
    to hold cluster credentials — smaller attack surface.
A3. Shift a small % to the new version, run analysis at each step; healthy ->
    promote to next %, breach -> auto-roll-back. Blast radius stays small.
A4. Canary = gradual % with analysis. Blue/green = full parallel stack, instant
    cutover/switch-back. Rolling = replace a few instances at a time.
A5. Without fast, meaningful health metrics, or for changes you can't run in two
    versions at once (incompatible DB schema) — use expand/contract migrations.

=============================================================================
YOUR TASK
=============================================================================
1. reconcile(desired, actual): set/overwrite keys to match desired, delete keys not
   in desired, return a list of change strings (any readable format). Mutates actual.
2. canary_rollout(old, new, steps, health): iterate steps; first failing step ->
   ("rolled_back", old, pct); all pass -> ("promoted", new, None).
"""

from __future__ import annotations


def reconcile(desired: dict, actual: dict) -> list:
    # TODO(you)
    raise NotImplementedError


def canary_rollout(old: str, new: str, steps: list, health) -> tuple:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_reconcile(desired, actual):
    changes = []
    for k, want in desired.items():
        if actual.get(k) != want:
            changes.append(f"set {k}={want}")
            actual[k] = want
    for k in list(actual):
        if k not in desired:
            changes.append(f"delete {k}")
            del actual[k]
    return changes


def _ref_canary_rollout(old, new, steps, health):
    for pct in steps:
        if not health(new, pct):
            return ("rolled_back", old, pct)
    return ("promoted", new, None)


# =============================================================================
# TESTS
# =============================================================================

def _run(reconcile_fn, canary_fn) -> None:
    desired = {"app": "v2", "replicas": 3}
    actual = {"app": "v1", "replicas": 3}
    reconcile_fn(desired, actual)
    assert actual == desired
    # Idempotent: a converged system reconciles to no changes.
    assert reconcile_fn(desired, actual) == []
    # Self-healing: drift is corrected.
    actual["replicas"] = 1
    reconcile_fn(desired, actual)
    assert actual["replicas"] == 3

    # Healthy canary -> promoted.
    assert canary_fn("v1", "v2", [5, 25, 50, 100], lambda v, p: True) == \
        ("promoted", "v2", None)
    # Breach at 25% -> rolled back to v1.
    assert canary_fn("v1", "v2", [5, 25, 50, 100], lambda v, p: p < 25) == \
        ("rolled_back", "v1", 25)


def tests() -> None:
    _run(_ref_reconcile, _ref_canary_rollout)
    try:
        _run(reconcile, canary_rollout)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

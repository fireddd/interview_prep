"""
=============================================================================
Day 07 — GitOps & Progressive Delivery: Reconcile Loops, Canaries, Rollback
=============================================================================

Probed at: Weaveworks/Argo-adjacent, Intuit (Argo's home), Uber, and any k8s
platform loop. Two ideas: GITOPS (git is the single source of truth; a controller
CONTINUOUSLY reconciles the cluster to match it) and PROGRESSIVE DELIVERY (ship a
new version to a SLICE of traffic, watch health, and either promote or auto-roll-
back). Together they make deploys declarative, auditable, and self-healing.

This file SIMULATES both in one Python process. No real Argo/k8s. A "cluster" is a
dict; a reconcile loop drives it toward a desired manifest; a canary rollout shifts
traffic in steps and rolls back on a failing health metric. The point is the
CONTROL LOOP and the rollout decision, made concrete and testable.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
GITOPS: the DESIRED STATE of your system (k8s manifests, versions, config) lives
in GIT. A CONTROLLER (Argo CD, Flux) runs a RECONCILE LOOP: observe the cluster's
ACTUAL state, diff against git's DESIRED state, and apply changes to converge. Same
desired-state idea as Terraform (Day 03), but CONTINUOUS and PULL-based:
  - PULL, not push: the controller inside the cluster pulls from git (nothing
    external needs cluster credentials — better security).
  - SELF-HEALING: manually delete a pod / edit a deployment and the controller
    reverts it to match git (drift correction, automatically and constantly).
  - GIT IS THE AUDIT LOG: every change is a commit — who/what/when, revertable by
    `git revert`. A rollback is "point the cluster at the previous commit".

    git (desired) --pull--> controller --diff+apply--> cluster (actual)
              ^-----------------------  reconcile loop  ---------------v
                     (repeats forever; corrects drift)

PROGRESSIVE DELIVERY: don't flip 100% of traffic to a new version at once. Shift it
GRADUALLY and watch health (error rate, latency, success rate):
  - CANARY: route a small % (5% -> 25% -> 50% -> 100%) to the new version; at each
    step check metrics; if a metric breaches its threshold, ROLL BACK to the old
    version; else PROMOTE to the next step.
  - BLUE/GREEN: run the new version (green) alongside old (blue) at full size, then
    switch the router over in one cut (instant rollback = switch back).
  - ROLLING: replace instances a few at a time (k8s default), keeping capacity.

The canary is an AUTOMATED CONTROL DECISION: analysis at each step gates the next.
This is what turns "deploy and pray" into "deploy, measure, promote-or-revert".

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Kubernetes fleets where you want declarative, audited, self-healing deploys —
  GitOps is close to the default there.
- High-stakes services where a bad deploy must be caught on 5% of traffic, not
  100% — canary/progressive delivery limits blast radius.
- Multi-cluster / multi-env consistency: one git repo, many clusters reconcile to
  their slice of it.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- Tiny setups / a single VM: a GitOps controller + k8s is heavy machinery for a
  cron + a script.
- Canary needs GOOD, FAST health signals; if you can't measure the new version's
  health quickly and meaningfully, the automated analysis is guessing — a bad
  metric auto-promotes a broken release or auto-rolls-back a good one.
- Stateful schema/database migrations don't "canary" cleanly (you can't run two
  incompatible schema versions on a slice) — those need expand/contract migrations,
  not a traffic split.
- Non-idempotent, non-reversible changes where "roll back" isn't actually possible.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- SYNC STATUS & DRIFT: is actual == desired (git)? How often does the controller
  correct drift, and are there sync FAILURES (a manifest that won't apply)?
- CANARY ANALYSIS metrics: error rate, p95/p99 latency, success rate of the canary
  vs baseline — the signals that gate promotion.
- ROLLBACK frequency and time-to-rollback (part of MTTR).
- Deploy frequency / lead time / change-failure rate (DORA, again).
- Reconcile loop latency (how quickly a git commit reaches the cluster).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What is GitOps?"
A: Git is the single source of truth for desired state; an in-cluster controller
   continuously reconciles actual -> desired (pull-based). It's self-healing (drift
   is auto-corrected) and git is the audit log + rollback mechanism.

Q: "Push vs pull deploys — why does GitOps pull?"
A: A pull controller inside the cluster needs no external system to hold cluster
   credentials, shrinking the attack surface, and it reconciles continuously rather
   than only when a pipeline fires.

Q: "Walk me through a canary rollout."
A: Shift a small traffic % to the new version, run automated analysis (error rate/
   latency) at each step; if healthy, promote to the next %; if a threshold
   breaches, auto-roll-back to the old version. Blast radius stays small.

Q: "Canary vs blue/green vs rolling?"
A: Canary = gradual % with analysis gates. Blue/green = full parallel stack, one
   instant cutover (and instant switch-back). Rolling = replace a few instances at
   a time keeping capacity. Trade instant-rollback (blue/green) vs cost/granularity.

Q: "When does canary NOT work?"
A: When you lack fast, meaningful health metrics, or for changes you can't run in
   two versions at once (incompatible DB schema) — use expand/contract migrations.

Q: "How do you roll back in GitOps?"
A: git revert to the previous manifest commit; the controller reconciles the
   cluster back. The rollback is itself an audited commit.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Argo/k8s)
# =============================================================================
# reconcile(): drive an 'actual' dict toward a 'desired' dict (self-healing).
# canary_rollout(): step traffic through stages, calling a health function on the
# new version at each step; promote on healthy, roll back on breach.


def reconcile(desired: dict, actual: dict) -> list[str]:
    """One reconcile pass: mutate `actual` to match `desired`. Returns the list of
    changes applied. Repeated calls are idempotent (a converged system does nothing)."""
    changes = []
    for key, want in desired.items():
        if actual.get(key) != want:
            changes.append(f"set {key}={want} (was {actual.get(key)})")
            actual[key] = want
    for key in list(actual):
        if key not in desired:
            changes.append(f"delete {key}")
            del actual[key]
    return changes


@dataclass
class RolloutResult:
    outcome: str            # "promoted" or "rolled_back"
    final_version: str      # the version live at the end
    steps_taken: list       # traffic %s the canary reached
    breached_at: int | None # the traffic % where analysis failed (if any)


def canary_rollout(old_version: str, new_version: str, steps: list,
                   health) -> RolloutResult:
    """Progressive delivery. `steps` is a list of traffic %s (e.g. [5,25,50,100]).
    At each step, `health(new_version, pct)` returns True/False. On the first
    False -> ROLL BACK to old_version; if all pass -> PROMOTE to new_version."""
    reached = []
    for pct in steps:
        reached.append(pct)
        if not health(new_version, pct):           # analysis breach at this step
            return RolloutResult("rolled_back", old_version, reached, pct)
    return RolloutResult("promoted", new_version, reached, None)


# --- Demos ------------------------------------------------------------------

def demo_reconcile_converges() -> None:
    print("Demo 1: reconcile drives actual -> desired, then is idempotent")
    desired = {"app": "v2", "replicas": 3}
    actual = {"app": "v1", "replicas": 3}
    changes = reconcile(desired, actual)
    print(f"  applied: {changes}")
    assert actual == desired
    # A second pass on a converged system does nothing.
    assert reconcile(desired, actual) == []
    print("  [ok] the control loop converges and then no-ops (like Terraform, continuous)")


def demo_self_healing() -> None:
    print("\nDemo 2: self-healing — a manual change is reverted to match git")
    desired = {"app": "v2", "replicas": 3}
    actual = dict(desired)
    # Someone kubectl-edits replicas to 1 out of band (drift).
    actual["replicas"] = 1
    changes = reconcile(desired, actual)
    print(f"  out-of-band edit reverted: {changes}")
    assert actual["replicas"] == 3
    print("  [ok] GitOps continuously corrects drift back to the git desired state")


def demo_canary_promote() -> None:
    print("\nDemo 3: a healthy canary is promoted step by step")
    healthy = lambda ver, pct: True                # analysis passes at every step
    res = canary_rollout("v1", "v2", steps=[5, 25, 50, 100], health=healthy)
    print(f"  outcome={res.outcome}, live={res.final_version}, steps={res.steps_taken}")
    assert res.outcome == "promoted" and res.final_version == "v2"
    assert res.steps_taken == [5, 25, 50, 100]
    print("  [ok] gradual shift with analysis gates -> full promotion")


def demo_canary_rollback() -> None:
    print("\nDemo 4: a failing canary auto-rolls-back, limiting blast radius")
    # New version's error rate spikes once it gets 25% of traffic.
    def health(ver, pct):
        return pct < 25                            # breaches at the 25% step
    res = canary_rollout("v1", "v2", steps=[5, 25, 50, 100], health=health)
    print(f"  outcome={res.outcome}, live={res.final_version}, "
          f"breached_at={res.breached_at}%")
    assert res.outcome == "rolled_back" and res.final_version == "v1"
    assert res.breached_at == 25 and res.steps_taken == [5, 25]
    print("  [ok] only ~25% saw the bad version; automated analysis reverted it")


def demo_rollback_is_a_reconcile() -> None:
    print("\nDemo 5: rollback in GitOps = point desired at the old version, reconcile")
    actual = {"app": "v2"}                          # bad version is live
    # `git revert` -> desired goes back to v1; the controller reconciles.
    desired_after_revert = {"app": "v1"}
    reconcile(desired_after_revert, actual)
    assert actual == {"app": "v1"}
    print("  git revert -> reconcile -> cluster back on v1")
    print("  [ok] rollback is an audited commit + a reconcile pass, not a special path")


def main() -> None:
    demo_reconcile_converges()
    demo_self_healing()
    demo_canary_promote()
    demo_canary_rollback()
    demo_rollback_is_a_reconcile()
    print("\nAll demos passed (in-process GitOps/rollout model — not real Argo/k8s).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - GITOPS: git holds the DESIRED state; an in-cluster controller runs a continuous
#   RECONCILE LOOP (observe actual, diff vs git, apply) to converge. Same desired-
#   state idea as Terraform, but continuous and PULL-based.
# - Pull beats push for security (no external system holds cluster creds) and gives
#   SELF-HEALING: out-of-band changes are auto-reverted to match git, and git is the
#   audit log + rollback mechanism (git revert -> reconcile).
# - PROGRESSIVE DELIVERY ships to a SLICE first. CANARY shifts traffic in steps
#   (5->25->50->100) with automated ANALYSIS gating each step: healthy -> promote,
#   breach -> auto-roll-back, so only a small % ever sees a bad release.
# - Blue/green (full parallel stack, instant cutover + instant switch-back) vs
#   rolling (replace a few at a time) vs canary (gradual % with analysis) — trade
#   instant rollback vs cost vs granularity.
# - Canary needs FAST, MEANINGFUL health metrics; without them the automated
#   analysis guesses. Incompatible DB schema changes can't canary — use expand/
#   contract migrations instead.
# - Rollback isn't a special code path: it's pointing desired at the previous commit
#   and letting the reconcile loop converge — auditable and idempotent.
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - Flux Docs — Core Concepts: the pull-based reconcile loop that drives a
#   cluster toward the desired state declared in git —
#   https://fluxcd.io/flux/concepts/
# - Argo Rollouts Docs — Canary: how traffic is stepped up with analysis
#   gates that promote or auto-roll-back at each step —
#   https://argoproj.github.io/argo-rollouts/features/canary/
# - Martin Fowler — "Canary Release": exposing a new version to a slice of
#   traffic to limit blast radius —
#   https://martinfowler.com/bliki/CanaryRelease.html
# - Martin Fowler — "Blue Green Deployment": full parallel stacks with an
#   instant router cutover (and instant switch-back) —
#   https://martinfowler.com/bliki/BlueGreenDeployment.html
# =============================================================================

"""
=============================================================================
CAPSTONE — GitOps Controller + Progressive-Delivery Rollout (end to end)
=============================================================================

Probed at: Weaveworks/Argo-adjacent, Intuit (Argo's home), Uber, and any k8s
platform loop ("who decides what's deployed, and how does a bad version get
stopped?").

This capstone welds Phase 4 (CI/CD & Release) into ONE system you could defend
in an interview: a `GitOpsController` where GIT holds the DESIRED version
(declarative source of truth), a RECONCILE loop drives the cluster toward it,
and a new desired version triggers a CANARY rollout that shifts traffic in
steps (10% -> 50% -> 100%), checking a health signal at each step and either
PROMOTING to the new version or ROLLING BACK to the last-good one.

What is REAL vs SIMULATED:
  - The CONTROL LOOP and the rollout DECISION are real and deterministic: a
    reconcile diffs desired vs actual and converges; the canary steps through a
    fixed traffic plan gating each step on a health function.
  - There is no real Argo/Flux/k8s and no network. The "git repo" is a version
    string, the "cluster" is an in-process object, and health is an injected
    function so a breach fires at a chosen step with no randomness or sleeps.

Days it draws from:
  - Day 06 (CI/CD pipelines): a green build produces a versioned artifact that
    is what git's desired state points AT; deploy is gated, not fire-and-hope.
  - Day 07 (GitOps & progressive delivery): git = desired state; a controller
    reconciles actual -> desired (pull-based, self-healing); canary shifts
    traffic gradually with analysis gates; rollback = converge to the last-good
    version, an ordinary reconcile, not a special path.

-----------------------------------------------------------------------------
THE FOUR PROPERTIES THIS SYSTEM PROVES
-----------------------------------------------------------------------------
  1. Healthy promotion   a new desired version passes analysis at every canary
                         step -> traffic ends 100% on the new version, and the
                         last-good marker advances to it.
  2. Auto rollback       a bad version fails the health check partway (at the
                         50% step) -> traffic is RESTORED to 100% old, the live
                         version is the previous one, and blast radius is bounded
                         to the steps that were reached.
  3. Drift correction    an out-of-band change to the cluster is REVERTED by the
                         next reconcile toward git's desired state (self-healing).
  4. Idempotent reconcile   re-reconciling an already-converged state does
                         nothing (no rollout, no traffic change) — a no-op.

-----------------------------------------------------------------------------
THE RECONCILE LOOP (the one control primitive everything reuses)
-----------------------------------------------------------------------------
    git (desired version) --observe--> controller --diff--> cluster (actual)
                 ^--------------------  reconcile  --------------------v
      new version   -> run a CANARY rollout (10->50->100, health-gated)
      same version  -> converge fields / correct drift, else no-op
      rollback      -> point desired at last-good, reconcile (ordinary path)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Argo/k8s)
# =============================================================================
# Cluster: the ACTUAL state — which version is live and the traffic split
# between the old and new version during a rollout.
# GitRepo: the DESIRED state — the version git says should be live.
# GitOpsController: the reconcile loop that converges the cluster to git,
# running a canary rollout when the desired version changes.


TRAFFIC_STEPS = [10, 50, 100]     # canary plan: % of traffic on the NEW version


@dataclass
class Cluster:
    """The ACTUAL deployed state. `live_version` is what serves 100% when no
    rollout is in flight; during a canary, `new_pct`% goes to `canary_version`
    and the remainder to `live_version`."""
    live_version: str
    canary_version: Optional[str] = None
    new_pct: int = 0                    # % of traffic on canary_version (0..100)

    def traffic_split(self) -> dict:
        """The live traffic map {version: percent}. Sums to 100."""
        if self.canary_version is None or self.new_pct == 0:
            return {self.live_version: 100}
        if self.new_pct >= 100:
            return {self.canary_version: 100}
        return {self.live_version: 100 - self.new_pct, self.canary_version: self.new_pct}


@dataclass
class GitRepo:
    """The DESIRED state (declarative source of truth). Setting `desired` is the
    analogue of a commit that changes the manifest."""
    desired: str


@dataclass
class RolloutResult:
    outcome: str                 # "promoted", "rolled_back", or "noop"
    live_version: str            # the version serving 100% after reconcile
    steps_reached: List[int]     # canary %s the rollout actually reached
    breached_at: Optional[int]   # traffic % where analysis failed (if any)
    changes: List[str]           # human-readable actions the reconcile took


# Health signal: given (version, pct) -> True if the new version looks healthy
# at that traffic level. Injected so tests are deterministic.
HealthFn = Callable[[str, int], bool]


class GitOpsController:
    """Reconciles a Cluster toward a GitRepo's desired version, running a canary
    rollout on a version change and auto-rolling-back on a health breach.

    `last_good` is the version to fall back to on a failed rollout — it advances
    only when a new version is fully promoted."""

    def __init__(self, git: GitRepo, cluster: Cluster, health: HealthFn) -> None:
        self._git = git
        self._cluster = cluster
        self._health = health
        self.last_good = cluster.live_version

    # -- the one public operation: converge actual -> desired ----------------

    def reconcile(self) -> RolloutResult:
        """One reconcile pass. If git's desired version differs from what's live,
        run a canary rollout (promote or roll back). Otherwise correct any drift
        in place; a fully-converged cluster is a no-op."""
        desired = self._git.desired
        c = self._cluster

        # Case 1: desired == live and no rollout in flight -> drift-correct/no-op.
        if desired == c.live_version and c.canary_version is None:
            return self._converge_no_rollout()

        # Case 2: desired differs -> progressive-delivery rollout.
        return self._canary_rollout(desired)

    # -- no version change: self-healing drift correction --------------------

    def _converge_no_rollout(self) -> RolloutResult:
        c = self._cluster
        changes: List[str] = []
        # A converged cluster serves 100% of the live version with no canary.
        if c.new_pct != 0:
            changes.append(f"reset stray canary traffic new_pct={c.new_pct}->0")
            c.new_pct = 0
        if c.canary_version is not None:
            changes.append(f"clear stray canary_version={c.canary_version}")
            c.canary_version = None
        outcome = "noop" if not changes else "promoted"
        return RolloutResult(outcome, c.live_version, [], None, changes)

    # -- version change: canary rollout with analysis gates ------------------

    def _canary_rollout(self, new_version: str) -> RolloutResult:
        c = self._cluster
        old_version = c.live_version
        changes = [f"rollout start {old_version} -> {new_version}"]
        c.canary_version = new_version
        reached: List[int] = []

        for pct in TRAFFIC_STEPS:
            c.new_pct = pct
            reached.append(pct)
            changes.append(f"shift {pct}% traffic to {new_version}")
            if not self._health(new_version, pct):          # analysis breach
                changes.append(f"health breach at {pct}% -> ROLL BACK to {old_version}")
                # Restore: last-good serves 100%, canary torn down.
                c.live_version = old_version
                c.canary_version = None
                c.new_pct = 0
                return RolloutResult("rolled_back", old_version, reached, pct, changes)

        # All steps healthy -> PROMOTE: new version becomes the live version.
        changes.append(f"all steps healthy -> PROMOTE {new_version} to 100%")
        c.live_version = new_version
        c.canary_version = None
        c.new_pct = 0
        self.last_good = new_version                          # advance the marker
        return RolloutResult("promoted", new_version, reached, None, changes)

    # -- rollback helper: point git back at last-good, reconcile -------------

    def rollback_to_last_good(self) -> RolloutResult:
        """A GitOps rollback is not a special path: repoint desired at the
        last-good version (a `git revert`) and let reconcile converge."""
        self._git.desired = self.last_good
        return self.reconcile()

    # -- read helpers --------------------------------------------------------

    def live_traffic(self) -> dict:
        return self._cluster.traffic_split()


# --- Demos ------------------------------------------------------------------

def demo_healthy_promote() -> None:
    print("Demo 1: a healthy new version is promoted through the canary to 100%")
    git = GitRepo(desired="v2")
    cluster = Cluster(live_version="v1")
    always_healthy: HealthFn = lambda ver, pct: True
    ctrl = GitOpsController(git, cluster, always_healthy)

    res = ctrl.reconcile()
    print(f"  outcome={res.outcome}, live={res.live_version}, "
          f"steps={res.steps_reached}, traffic={ctrl.live_traffic()}")
    assert res.outcome == "promoted"
    assert res.live_version == "v2"
    assert res.steps_reached == [10, 50, 100]
    assert ctrl.live_traffic() == {"v2": 100}                # 100% on the new version
    assert ctrl.last_good == "v2"                            # marker advanced
    print("  [ok] gradual 10->50->100 shift with analysis gates -> full promotion")


def demo_bad_version_rolls_back() -> None:
    print("\nDemo 2: a bad version fails at the 50% step -> auto rollback to v1")
    git = GitRepo(desired="v2")
    cluster = Cluster(live_version="v1")
    # New version's error rate spikes once it gets past 10% of traffic.
    def health(ver, pct):
        return pct <= 10                                     # breaches at 50%
    ctrl = GitOpsController(git, cluster, health)

    res = ctrl.reconcile()
    print(f"  outcome={res.outcome}, live={res.live_version}, "
          f"breached_at={res.breached_at}%, traffic={ctrl.live_traffic()}")
    assert res.outcome == "rolled_back"
    assert res.live_version == "v1"                          # back on the old version
    assert res.breached_at == 50
    assert res.steps_reached == [10, 50]                     # never reached 100%
    assert ctrl.live_traffic() == {"v1": 100}               # traffic restored to old
    assert ctrl.last_good == "v1"                            # marker did NOT advance
    print("  [ok] only up to 50% saw the bad version; traffic restored to 100% v1")


def demo_drift_is_reverted() -> None:
    print("\nDemo 3: out-of-band drift is reverted by the next reconcile toward git")
    git = GitRepo(desired="v2")
    cluster = Cluster(live_version="v1")
    ctrl = GitOpsController(git, cluster, lambda v, p: True)
    ctrl.reconcile()                                         # converge to v2
    assert cluster.live_version == "v2"

    # Someone edits the cluster out of band (a stray canary split appears).
    cluster.canary_version = "hotfix-x"
    cluster.new_pct = 30
    print(f"  after out-of-band edit: traffic={cluster.traffic_split()}")

    res = ctrl.reconcile()                                   # git still desires v2
    print(f"  after reconcile: outcome={res.outcome}, traffic={ctrl.live_traffic()}")
    assert ctrl.live_traffic() == {"v2": 100}               # drift wiped
    assert cluster.canary_version is None and cluster.new_pct == 0
    print("  [ok] GitOps self-heals: the cluster is driven back to git's desired state")


def demo_reconcile_is_idempotent() -> None:
    print("\nDemo 4: reconciling an already-converged state is a no-op")
    git = GitRepo(desired="v2")
    cluster = Cluster(live_version="v1")
    ctrl = GitOpsController(git, cluster, lambda v, p: True)
    ctrl.reconcile()                                         # converge to v2

    res = ctrl.reconcile()                                   # nothing left to do
    print(f"  outcome={res.outcome}, changes={res.changes}, traffic={ctrl.live_traffic()}")
    assert res.outcome == "noop"
    assert res.changes == []                                 # no actions taken
    assert ctrl.live_traffic() == {"v2": 100}
    print("  [ok] a converged system does nothing on re-reconcile (like Day 07)")


def demo_rollback_is_a_reconcile() -> None:
    print("\nDemo 5: an explicit rollback = repoint desired at last-good, reconcile")
    git = GitRepo(desired="v1")
    cluster = Cluster(live_version="v1")
    ctrl = GitOpsController(git, cluster, lambda v, p: True)
    # Promote v2 successfully so last_good advances to v2...
    git.desired = "v2"
    ctrl.reconcile()
    assert ctrl.last_good == "v2" and cluster.live_version == "v2"

    # ...now operators roll back to the last-good version via git.
    res = ctrl.rollback_to_last_good()                       # last_good is v2 here
    print(f"  desired now={git.desired}, live={res.live_version}, outcome={res.outcome}")
    assert git.desired == "v2" and res.live_version == "v2"
    print("  [ok] rollback is an ordinary reconcile toward the last-good commit")


def main() -> None:
    demo_healthy_promote()
    demo_bad_version_rolls_back()
    demo_drift_is_reverted()
    demo_reconcile_is_idempotent()
    demo_rollback_is_a_reconcile()
    print("\nCapstone passed: git-as-desired-state reconcile loop, health-gated "
          "canary promotion, auto-rollback with traffic restored, drift correction, "
          "and idempotent reconcile (in-process GitOps model — not real Argo/k8s).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - GIT IS THE DESIRED STATE. The controller runs a RECONCILE loop (observe
#   actual, diff vs git, apply) to converge the cluster — the same one primitive
#   handles a version change, drift correction, and rollback.
# - A NEW desired version triggers PROGRESSIVE DELIVERY: a canary shifts traffic
#   10% -> 50% -> 100% with an analysis gate at each step. Healthy every step ->
#   PROMOTE (new version live, last-good marker advances).
# - A HEALTH BREACH auto-ROLLS-BACK: traffic is restored to 100% of the last-good
#   version and the canary is torn down, so only the steps reached ever saw the
#   bad release — bounded blast radius, and last-good does NOT advance.
# - SELF-HEALING: an out-of-band change to the cluster is reverted by the next
#   reconcile toward git; a fully-converged state reconciles to a NO-OP.
# - ROLLBACK isn't a special code path: repoint git's desired at the last-good
#   version and let the ordinary reconcile converge — auditable and idempotent.
# - Canary is only as good as its HEALTH SIGNAL: without a fast, meaningful metric
#   the analysis guesses, auto-promoting a broken release or reverting a good one.
# =============================================================================

"""
=============================================================================
Day 03 — Terraform: Desired State, the Plan/Apply Loop, and Drift
=============================================================================

Probed at: HashiCorp, Uber, Stripe, most infra/platform/SRE loops. Terraform is
the default "Infrastructure as Code" answer. The interview idea: "you describe the
infrastructure you WANT in code; how does the tool figure out what to create,
change, or destroy to get there — and what happens when someone changes it by
hand?" That's DESIRED STATE + a DEPENDENCY GRAPH + PLAN/APPLY + DRIFT.

This file SIMULATES the reconciler in one Python process. No real Terraform, no
cloud. Resources are dicts; the "provider" is an in-memory world. The point is to
make the plan diff, apply-in-dependency-order, and drift detection concrete.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
You write DESIRED STATE declaratively (HCL): a set of RESOURCES with attributes
and references between them. Terraform is DECLARATIVE — you say WHAT you want, not
the steps. It computes the steps by DIFFING three things:
  - CONFIG (desired):     what your code says should exist.
  - STATE (last-applied): Terraform's record of what it created (the state file).
  - REAL WORLD (refresh):  what the provider says actually exists right now.

PLAN = the diff turned into ACTIONS, in dependency order:
  - CREATE: in config, not in state.
  - UPDATE (in place): in both, attributes differ, and the change is updatable.
  - REPLACE (destroy+create): an IMMUTABLE attribute changed (e.g. a resource's
    name/region) — can't edit in place, so destroy then recreate.
  - DELETE: in state, not in config.
  - NO-OP: identical.

DEPENDENCY GRAPH: resources REFERENCE each other (a subnet references its VPC's
id). Terraform builds a DAG from those references and applies in TOPOLOGICAL order
on create (VPC before subnet) and REVERSE order on destroy (subnet before VPC).
That ordering is derived, not written by you.

STATE is the source of truth for "what I manage". It maps config resources to real
resource ids and caches their last-known attributes. Lose or corrupt state and
Terraform no longer knows what it owns. Teams keep it REMOTE (S3 + a LOCK via
DynamoDB) so two applies can't run concurrently and clobber each other.

DRIFT: someone changes a managed resource OUTSIDE Terraform (a console click).
Now real world != state. A `plan` (which refreshes) shows the drift as a proposed
change back toward config; apply RECONCILES it. Terraform continuously pulls the
world back to your declared desired state — that's the whole value proposition.

IDEMPOTENCE: applying the same config twice = a second plan with NO changes.
Declarative + diff-based => running it again is safe and converges.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Provisioning cloud infra reproducibly across environments (dev/stage/prod from
  the same modules) — the core use case.
- Multi-provider setups (AWS + Cloudflare + Datadog) under one workflow.
- Anything you want VERSIONED, code-reviewed, and auditable rather than
  click-ops'd in a console.
- Teams that want a plan (a reviewable diff) BEFORE any change touches prod.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- In-instance CONFIGURATION MANAGEMENT (install packages, edit files on a running
  box) — that's Ansible/Chef/Puppet or a container image, not Terraform's job.
- Fast-changing APP deploys many times a day — a CD tool (Argo, Spinnaker) fits
  better than terraform apply per deploy.
- Imperative orchestration with complex conditional logic — HCL is declarative and
  fights you; a general-purpose-language IaC (Pulumi/CDK, Day 04) may fit better.
- When the team won't protect STATE (no remote backend/locking) — concurrent
  applies on local state corrupt it.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- DRIFT: scheduled `plan` (or drift detection) that alerts when real world diverges
  from config — unmanaged changes are a security and reliability risk.
- Plans with UNEXPECTED destroys/replaces: a plan proposing to destroy prod
  resources is the thing you gate a human approval on.
- STATE LOCK health: stuck locks block all applies; orphaned locks after a crash.
- Apply success/failure & duration; partial applies that leave half-created infra.
- State file size/growth and secret leakage (state can contain plaintext secrets —
  it must be encrypted and access-controlled).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How does terraform plan know what to change?"
A: It diffs three things — your CONFIG (desired), the STATE file (last-applied),
   and a REFRESH of the real world — and emits create/update/replace/delete
   actions in dependency order. Declarative: you write the destination, it derives
   the path.

Q: "Update vs replace — what forces a replace?"
A: An IMMUTABLE attribute changing (name, region, some ids) can't be edited in
   place, so Terraform destroys and recreates. Mutable attributes update in place.

Q: "What is state and why is it dangerous?"
A: The record of what Terraform manages (config -> real ids + cached attrs). It's
   the source of truth for ownership; lose it and Terraform forgets what it owns.
   Keep it remote, encrypted, and LOCKED so concurrent applies can't corrupt it.

Q: "What is drift and how does Terraform handle it?"
A: A managed resource changed outside Terraform. plan refreshes and shows the
   divergence; apply reconciles the real world back to config. That continuous
   pull-to-desired-state is the point.

Q: "Terraform vs Ansible?"
A: Terraform PROVISIONS infra declaratively (create the VM); Ansible CONFIGURES
   inside it imperatively (install nginx on the VM). Different layers.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Terraform)
# =============================================================================
# A Resource has a name, a type, mutable + immutable attrs, and deps (references).
# We compute a PLAN by diffing desired config vs state, order it topologically,
# and APPLY it into an in-memory "world". Drift = world changed out from under us.


@dataclass(frozen=True)
class Resource:
    name: str
    attrs: dict                        # desired attributes
    immutable: tuple = ()              # attr names that force REPLACE when changed
    deps: tuple = ()                   # names of resources this one references


def _topo_order(resources: dict) -> list[str]:
    """Topological sort by dependency (deps first). Deterministic tie-break by name."""
    order, seen = [], set()

    def visit(name: str):
        if name in seen:
            return
        for dep in sorted(resources[name].deps):
            visit(dep)
        seen.add(name)
        order.append(name)

    for name in sorted(resources):
        visit(name)
    return order


def plan(config: dict, state: dict) -> list[tuple]:
    """Diff desired `config` against last-applied `state`. Return a list of
    (action, name) in dependency order. Actions: create/update/replace/delete."""
    actions = []
    order = _topo_order(config) if config else []
    for name in order:
        desired = config[name]
        if name not in state:
            actions.append(("create", name))
        else:
            current = state[name]
            if current["attrs"] == desired.attrs:
                continue                                   # no-op
            # If any IMMUTABLE attr changed -> replace; else update in place.
            immutable_changed = any(
                current["attrs"].get(k) != desired.attrs.get(k)
                for k in desired.immutable)
            actions.append((("replace" if immutable_changed else "update"), name))
    # Deletes: in state, not in config -> destroy. (Real Terraform orders these in
    # REVERSE dependency order; here the deleted set is independent leaves.)
    for name in state:
        if name not in config:
            actions.append(("delete", name))
    return actions


def refresh(state: dict, world: dict) -> None:
    """Pull real-world attributes back into state before planning — how Terraform
    notices DRIFT. After refresh, state reflects reality, so a diff against config
    proposes the change that reconciles an out-of-band edit."""
    for name in state:
        if name in world:
            state[name] = {"attrs": dict(world[name])}


def apply(config: dict, state: dict, world: dict) -> dict:
    """Execute the plan into `world`, and update `state` to match. Returns the
    plan that was executed. Mutates state + world (like a real apply). Refreshes
    from the real world first so drift is detected and reconciled."""
    refresh(state, world)
    executed = plan(config, state)
    for action, name in executed:
        if action in ("create", "update", "replace"):
            world[name] = dict(config[name].attrs)
            state[name] = {"attrs": dict(config[name].attrs)}
        elif action == "delete":
            world.pop(name, None)
            state.pop(name, None)
    return executed


def detect_drift(state: dict, world: dict) -> list[str]:
    """Names whose REAL WORLD attrs differ from STATE (changed outside Terraform)."""
    drifted = []
    for name, st in state.items():
        if name not in world or world[name] != st["attrs"]:
            drifted.append(name)
    return drifted


# --- config builders --------------------------------------------------------

def base_config() -> dict:
    """A tiny stack: a VPC, a subnet in it, and a server in the subnet."""
    return {
        "vpc": Resource("vpc", {"cidr": "10.0.0.0/16"}, immutable=("cidr",)),
        "subnet": Resource("subnet", {"cidr": "10.0.1.0/24", "vpc": "vpc"},
                           immutable=("cidr",), deps=("vpc",)),
        "server": Resource("server", {"size": "small", "subnet": "subnet"},
                           deps=("subnet",)),
    }


# --- Demos ------------------------------------------------------------------

def demo_create_in_dependency_order() -> None:
    print("Demo 1: first apply creates everything in dependency order")
    config, state, world = base_config(), {}, {}
    executed = apply(config, state, world)
    print(f"  plan: {executed}")
    names = [n for _, n in executed]
    assert names == ["vpc", "subnet", "server"]         # vpc before subnet before server
    assert all(a == "create" for a, _ in executed)
    print("  [ok] DAG topological order: VPC -> subnet -> server")


def demo_idempotent_reapply() -> None:
    print("\nDemo 2: re-applying identical config is a NO-OP (idempotent)")
    config, state, world = base_config(), {}, {}
    apply(config, state, world)
    second = plan(config, state)                          # nothing changed
    print(f"  second plan: {second}")
    assert second == []
    print("  [ok] declarative + diff-based => converged, safe to re-run")


def demo_update_vs_replace() -> None:
    print("\nDemo 3: mutable attr -> UPDATE; immutable attr -> REPLACE")
    config, state, world = base_config(), {}, {}
    apply(config, state, world)
    # Change server size (mutable) -> update in place.
    config["server"] = Resource("server", {"size": "large", "subnet": "subnet"},
                                deps=("subnet",))
    p1 = plan(config, state)
    assert ("update", "server") in p1
    apply(config, state, world)
    # Change subnet cidr (IMMUTABLE) -> replace (destroy+create).
    config["subnet"] = Resource("subnet", {"cidr": "10.0.2.0/24", "vpc": "vpc"},
                                immutable=("cidr",), deps=("vpc",))
    p2 = plan(config, state)
    print(f"  size change -> {[a for a in p1 if a[1]=='server']}")
    print(f"  cidr change -> {[a for a in p2 if a[1]=='subnet']}")
    assert ("replace", "subnet") in p2
    print("  [ok] immutable attributes can't edit in place -> destroy+recreate")


def demo_drift_reconcile() -> None:
    print("\nDemo 4: drift — a hand change is detected and reconciled")
    config, state, world = base_config(), {}, {}
    apply(config, state, world)
    # Someone edits the server in the console: world diverges from state.
    world["server"]["size"] = "xlarge"
    drift = detect_drift(state, world)
    print(f"  out-of-band edit -> drift detected on: {drift}")
    assert drift == ["server"]
    # A refresh-aware apply pulls it back toward config (size stays 'small').
    apply(config, state, world)
    assert world["server"]["size"] == "small"
    assert detect_drift(state, world) == []
    print("  [ok] Terraform pulls the real world back to declared desired state")


def demo_delete_removed() -> None:
    print("\nDemo 5: removing a resource from config plans a DELETE")
    config, state, world = base_config(), {}, {}
    apply(config, state, world)
    del config["server"]                                 # drop server from desired
    executed = apply(config, state, world)
    print(f"  plan after removing server: {executed}")
    assert ("delete", "server") in executed and "server" not in world
    print("  [ok] in state but not config -> destroy")


def main() -> None:
    demo_create_in_dependency_order()
    demo_idempotent_reapply()
    demo_update_vs_replace()
    demo_drift_reconcile()
    demo_delete_removed()
    print("\nAll demos passed (in-process reconciler — not real Terraform).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Terraform is DECLARATIVE: you write DESIRED STATE, and it derives the steps by
#   diffing CONFIG (desired) vs STATE (last-applied) vs the REAL WORLD (refresh).
# - PLAN turns that diff into ordered ACTIONS: create / update-in-place /
#   replace (destroy+create, forced by an IMMUTABLE attribute change) / delete /
#   no-op. APPLY executes them in TOPOLOGICAL dependency order (reverse on destroy).
# - The DEPENDENCY GRAPH is derived from resource REFERENCES, not written by hand —
#   VPC before subnet before server on create.
# - STATE is the record of what Terraform manages; it's the ownership source of
#   truth. Keep it REMOTE, ENCRYPTED, and LOCKED so concurrent applies can't
#   corrupt it or leak the secrets it caches.
# - DRIFT (a change made outside Terraform) is detected by comparing real world to
#   state; apply reconciles back to config. That continuous pull-to-desired-state
#   is the core value. Re-applying unchanged config is a NO-OP (idempotent).
# - Terraform PROVISIONS infra; it doesn't CONFIGURE inside instances (Ansible) or
#   deploy apps many-times-a-day (a CD tool). Match the tool to the layer.
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - Terraform Docs — State: why Terraform keeps a state file, what it maps,
#   and why it must be remote, locked, and encrypted —
#   https://developer.hashicorp.com/terraform/language/state
# - Terraform Docs — Resource Behavior: exactly when a change is create /
#   update-in-place / replace (destroy+create) / destroy —
#   https://developer.hashicorp.com/terraform/language/resources/behavior
# - Terraform Docs — the `plan` command: how the desired-vs-state-vs-world
#   diff is computed and presented for review —
#   https://developer.hashicorp.com/terraform/cli/commands/plan
# =============================================================================

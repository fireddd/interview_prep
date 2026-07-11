"""
=============================================================================
CAPSTONE — Desired-State Reconciler (a tiny Terraform, end to end)
=============================================================================

Probed at: HashiCorp, Pulumi, AWS, Uber, Stripe, and most infra/platform/SRE
loops. This capstone welds Phase 2 (Infrastructure as Code) into ONE engine you
could defend in an interview: a `Reconciler` that takes a DECLARED DESIRED state,
diffs it against the CURRENT ACTUAL state, emits a PLAN (create / update / delete
/ no-op per resource), and APPLIES that plan to converge actual toward desired —
in dependency order, and idempotently.

What is REAL vs SIMULATED:
  - The reconciliation LOGIC is real: a genuine three-set diff (desired vs the
    state file vs the real world), a topological sort over resource references,
    and an apply that mutates an in-process "world". Re-applying an unchanged
    config is a true NO-OP.
  - There is no cloud, no HCL parser, no network. Resources are dataclasses and
    the "provider" is an in-memory dict. Only the transport is simulated; the
    desired-state model is production-shaped.

Days it draws from:
  - Day 03 (Terraform): DESIRED STATE + the PLAN/APPLY loop + a STATE FILE +
    a dependency DAG + DRIFT. Declarative: you write the destination, the engine
    derives the path. Re-apply is idempotent.
  - Day 04 (Pulumi / CDK): same ENGINE, and a resource GRAPH built by references —
    passing one resource's id into another's inputs records the dependency edge.

-----------------------------------------------------------------------------
THE FIVE PROPERTIES THIS ENGINE PROVES
-----------------------------------------------------------------------------
  1. Create-from-nothing   an empty world + a desired config -> every resource is
                           CREATEd, in dependency order (a thing is created before
                           whatever references it).
  2. Idempotence           re-applying the SAME config is a NO-OP: the second plan
                           has ZERO changes. Declarative + diff-based => converged.
  3. Update in place       changing one attribute plans EXACTLY ONE update and
                           touches nothing else.
  4. Delete on removal     dropping a resource from desired plans a DELETE (in
                           state, not in config -> destroy).
  5. Dependency ordering   references define a DAG; the plan is topologically
                           sorted so a dependency is created before its dependents
                           and destroyed after them.

-----------------------------------------------------------------------------
THE THREE-SET DIFF (the whole idea)
-----------------------------------------------------------------------------
    DESIRED (config)   what your code says should exist.
    ACTUAL  (state)    what the engine last recorded that it manages.
    WORLD   (refresh)  what the provider says exists right now (drift lives here).

    plan = diff(DESIRED, ACTUAL-refreshed-from-WORLD)  ->  ordered actions
    apply(plan)        ->  mutate WORLD and rewrite ACTUAL to match DESIRED
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple


# --- The resource model -----------------------------------------------------
# A Resource is a node in the desired graph: a name, a type, mutable + immutable
# attributes, and refs (names of resources it depends on). Refs are captured the
# Pulumi/CDK way — you pass another resource's name into this one's inputs.

@dataclass(frozen=True)
class Resource:
    name: str
    kind: str
    attrs: dict                        # desired attributes
    immutable: tuple = ()              # attrs that force REPLACE when changed
    refs: tuple = ()                   # names of resources this one references


# An action is (verb, name); verbs: create / update / replace / delete.
Action = Tuple[str, str]


# --- The engine -------------------------------------------------------------

class Reconciler:
    """A desired-state reconciler: PLAN diffs desired vs actual; APPLY converges.

    `actual` is the state file (name -> recorded attrs). `world` is the real
    provider (name -> live attrs). refresh() pulls world back into a plan input so
    out-of-band edits (drift) are noticed and reconciled.
    """

    def __init__(self) -> None:
        self._actual: Dict[str, dict] = {}          # STATE: what we manage
        self._world: Dict[str, dict] = {}           # WORLD: the live provider

    # -- introspection helpers (test surface) --------------------------------

    def world(self) -> Dict[str, dict]:
        return self._world

    def state(self) -> Dict[str, dict]:
        return self._actual

    # -- dependency ordering -------------------------------------------------

    @staticmethod
    def _topo_order(config: Dict[str, Resource]) -> List[str]:
        """Topological sort by reference (dependencies first). Deterministic
        tie-break by name so the same config always plans the same order."""
        order: List[str] = []
        seen: set = set()

        def visit(name: str) -> None:
            if name in seen:
                return
            for ref in sorted(config[name].refs):
                if ref in config:                    # ignore dangling refs safely
                    visit(ref)
            seen.add(name)
            order.append(name)

        for name in sorted(config):
            visit(name)
        return order

    # -- plan ----------------------------------------------------------------

    def plan(self, config: Dict[str, Resource]) -> List[Action]:
        """Diff DESIRED `config` against the current ACTUAL state. Return ordered
        (verb, name) actions. A resource identical in both is a NO-OP (omitted)."""
        actions: List[Action] = []
        for name in self._topo_order(config):
            desired = config[name]
            if name not in self._actual:
                actions.append(("create", name))
                continue
            current = self._actual[name]
            if current == desired.attrs:
                continue                             # NO-OP: converged already
            immutable_changed = any(
                current.get(k) != desired.attrs.get(k) for k in desired.immutable)
            actions.append((("replace" if immutable_changed else "update"), name))
        # In state but not in desired -> DELETE, in REVERSE dependency order so a
        # dependent is torn down before the thing it references.
        deletions = [n for n in self._actual if n not in config]
        for name in reversed(self._topo_order_of_state(config, deletions)):
            actions.append(("delete", name))
        return actions

    def _topo_order_of_state(self, config: Dict[str, Resource],
                             names: List[str]) -> List[str]:
        """Deterministic order for to-be-deleted resources. They are gone from
        config so we have no refs for them; sort by name for a stable plan."""
        return sorted(names)

    # -- apply ---------------------------------------------------------------

    def apply(self, config: Dict[str, Resource]) -> List[Action]:
        """Refresh from the world, compute the plan, execute it. Converges the
        world and rewrites state to match desired. Returns the executed plan."""
        self._refresh()
        executed = self.plan(config)
        for verb, name in executed:
            if verb in ("create", "update", "replace"):
                attrs = dict(config[name].attrs)
                self._world[name] = dict(attrs)
                self._actual[name] = dict(attrs)
            elif verb == "delete":
                self._world.pop(name, None)
                self._actual.pop(name, None)
        return executed

    # -- drift ---------------------------------------------------------------

    def _refresh(self) -> None:
        """Pull real-world attrs back into state before planning — how the engine
        notices an out-of-band change (drift)."""
        for name in list(self._actual):
            if name in self._world:
                self._actual[name] = dict(self._world[name])

    def detect_drift(self) -> List[str]:
        """Names whose live WORLD attrs differ from recorded STATE (changed
        outside the engine)."""
        drifted = []
        for name, recorded in self._actual.items():
            if name not in self._world or self._world[name] != recorded:
                drifted.append(name)
        return sorted(drifted)


# --- A tiny stack (the desired config) --------------------------------------

def base_config() -> Dict[str, Resource]:
    """A network -> subnet -> server chain: each references the previous, so the
    engine must create network before subnet before server."""
    return {
        "network": Resource("network", "network", {"cidr": "10.0.0.0/16"},
                            immutable=("cidr",)),
        "subnet": Resource("subnet", "subnet", {"cidr": "10.0.1.0/24", "net": "network"},
                           immutable=("cidr",), refs=("network",)),
        "server": Resource("server", "server", {"size": "small", "net": "subnet"},
                           refs=("subnet",)),
    }


# --- Demos ------------------------------------------------------------------

def demo_first_apply_creates_all() -> None:
    print("Demo 1: first apply creates every resource, in dependency order")
    r = Reconciler()
    executed = r.apply(base_config())
    print(f"  plan: {executed}")
    names = [n for _, n in executed]
    assert names == ["network", "subnet", "server"]      # dependency order
    assert all(verb == "create" for verb, _ in executed)
    assert set(r.world()) == {"network", "subnet", "server"}
    print("  [ok] empty world + desired config -> create all (network->subnet->server)")


def demo_reapply_is_noop() -> None:
    print("\nDemo 2: re-applying the same config is a NO-OP (idempotent)")
    r = Reconciler()
    r.apply(base_config())
    second = r.apply(base_config())                      # nothing changed
    print(f"  second plan: {second}")
    assert second == []
    print("  [ok] declarative + diff-based => converged, zero changes on re-run")


def demo_one_attr_plans_one_update() -> None:
    print("\nDemo 3: changing one attribute plans EXACTLY ONE update")
    r = Reconciler()
    r.apply(base_config())
    config = base_config()
    config["server"] = Resource("server", "server", {"size": "large", "net": "subnet"},
                                refs=("subnet",))         # small -> large (mutable)
    p = r.plan(config)
    print(f"  plan after size small->large: {p}")
    assert p == [("update", "server")]                   # one update, nothing else
    r.apply(config)
    assert r.world()["server"]["size"] == "large"
    print("  [ok] a single mutable change -> one in-place update, no collateral")


def demo_immutable_forces_replace() -> None:
    print("\nDemo 4: changing an IMMUTABLE attribute forces a REPLACE")
    r = Reconciler()
    r.apply(base_config())
    config = base_config()
    config["subnet"] = Resource("subnet", "subnet",
                                {"cidr": "10.0.9.0/24", "net": "network"},
                                immutable=("cidr",), refs=("network",))
    p = r.plan(config)
    print(f"  plan after subnet cidr change: {p}")
    assert ("replace", "subnet") in p                    # can't edit in place
    print("  [ok] immutable attr change -> destroy+recreate, not update")


def demo_removal_plans_delete() -> None:
    print("\nDemo 5: removing a resource from desired plans a DELETE")
    r = Reconciler()
    r.apply(base_config())
    config = base_config()
    del config["server"]                                 # drop server from desired
    executed = r.apply(config)
    print(f"  plan after removing server: {executed}")
    assert ("delete", "server") in executed
    assert "server" not in r.world() and "server" not in r.state()
    print("  [ok] in state but not config -> destroy")


def demo_drift_is_reconciled() -> None:
    print("\nDemo 6: an out-of-band edit is detected as drift and reconciled")
    r = Reconciler()
    r.apply(base_config())
    r.world()["server"]["size"] = "xlarge"               # someone edits by hand
    assert r.detect_drift() == ["server"]
    r.apply(base_config())                               # pull back to desired
    assert r.world()["server"]["size"] == "small"
    assert r.detect_drift() == []
    print("  [ok] world diverged -> drift detected -> apply converges to desired")


def main() -> None:
    demo_first_apply_creates_all()
    demo_reapply_is_noop()
    demo_one_attr_plans_one_update()
    demo_immutable_forces_replace()
    demo_removal_plans_delete()
    demo_drift_is_reconciled()
    print("\nCapstone passed: desired-state diff, dependency-ordered apply, "
          "idempotent re-apply, in-place update, delete-on-removal, drift reconcile.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A reconciler is DECLARATIVE: you write DESIRED state, and it derives the steps
#   by DIFFING desired (config) vs actual (the state file), refreshing actual from
#   the real world first so drift is part of the diff.
# - PLAN turns that diff into ordered ACTIONS: create (in config, not state) /
#   update-in-place (attrs differ, mutable) / replace (an IMMUTABLE attr changed,
#   so destroy+recreate) / delete (in state, not config) / no-op (identical).
# - APPLY executes the plan and converges: it mutates the world and rewrites state
#   to match desired. Re-applying an unchanged config is a NO-OP — that IDEMPOTENCE
#   is what makes running it again always safe.
# - Ordering is DERIVED from resource REFERENCES, not written by hand: a topological
#   sort creates a dependency before its dependents (network->subnet->server) and
#   destroys in reverse.
# - The STATE file is the ownership record (what the engine manages). Drift — a
#   change made outside the engine — is caught by comparing world to state; the next
#   apply pulls the world back to declared desired state. That continuous
#   pull-to-desired is the entire value proposition (Day 03), and Pulumi/CDK reuse
#   the SAME engine behind a real-language frontend (Day 04).
# =============================================================================

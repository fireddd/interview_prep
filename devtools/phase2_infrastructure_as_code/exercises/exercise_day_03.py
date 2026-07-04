"""
Exercise — Day 03: Terraform — the plan diff and drift detection

Asked (in various forms) at: HashiCorp, Uber, Stripe, SRE/platform loops.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the reconciler's two core computations:
  1. plan(config, state) -> ordered list of (action, name):
     create (in config not state), update (attrs differ, mutable),
     replace (an IMMUTABLE attr changed), delete (in state not config).
  2. detect_drift(state, world) -> names whose real-world attrs differ from state.
Deterministic, stdlib only. (Ignore dependency ordering here — sort names.)

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What three things does `terraform plan` diff?
Q2. What forces a REPLACE instead of an in-place update?
Q3. What is state and why must it be locked?
Q4. What is drift and how is it reconciled?
Q5. Why is re-applying unchanged config a no-op?

--- ANSWERS ---
A1. CONFIG (desired) vs STATE (last-applied) vs a REFRESH of the real world.
A2. An IMMUTABLE attribute changing (name/region/some ids) — it can't be edited in
    place, so destroy + recreate.
A3. The record of what Terraform manages (config -> real ids + cached attrs). Lock
    it (remote backend) so concurrent applies can't corrupt it.
A4. A managed resource changed outside Terraform; plan refreshes and shows it,
    apply reconciles the world back to config.
A5. Declarative + diff-based: config == state -> empty plan -> converged.

=============================================================================
YOUR TASK
=============================================================================
config: {name: {"attrs": {...}, "immutable": (..)}}. state/world: {name: {attr:val}}.
1. plan(config, state): for each config name (sorted): create if new; else compare
   attrs — if an immutable attr changed -> ("replace", name); elif attrs differ ->
   ("update", name); else skip. Then ("delete", name) for state-only names.
2. detect_drift(state, world): sorted names where world[name] != state[name].
"""

from __future__ import annotations


def plan(config: dict, state: dict) -> list:
    # TODO(you)
    raise NotImplementedError


def detect_drift(state: dict, world: dict) -> list:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_plan(config, state):
    actions = []
    for name in sorted(config):
        desired = config[name]["attrs"]
        immutable = config[name].get("immutable", ())
        if name not in state:
            actions.append(("create", name))
        else:
            current = state[name]
            if current == desired:
                continue
            if any(current.get(k) != desired.get(k) for k in immutable):
                actions.append(("replace", name))
            else:
                actions.append(("update", name))
    for name in sorted(state):
        if name not in config:
            actions.append(("delete", name))
    return actions


def _ref_detect_drift(state, world):
    return sorted(n for n in state if world.get(n) != state[n])


# =============================================================================
# TESTS
# =============================================================================

def _run(plan_fn, drift_fn) -> None:
    config = {
        "vpc": {"attrs": {"cidr": "10.0.0.0/16"}, "immutable": ("cidr",)},
        "server": {"attrs": {"size": "small"}, "immutable": ()},
    }
    # Cold plan -> create both (sorted: server, vpc).
    assert plan_fn(config, {}) == [("create", "server"), ("create", "vpc")]

    state = {"vpc": {"cidr": "10.0.0.0/16"}, "server": {"size": "small"}}
    # No change -> empty plan.
    assert plan_fn(config, state) == []
    # Mutable change -> update.
    config["server"]["attrs"]["size"] = "large"
    assert ("update", "server") in plan_fn(config, state)
    # Immutable change -> replace.
    config["vpc"]["attrs"]["cidr"] = "10.1.0.0/16"
    assert ("replace", "vpc") in plan_fn(config, state)
    # State-only resource -> delete.
    assert ("delete", "old") in plan_fn(config, {**state, "old": {"x": 1}})

    # Drift: world diverges from state on 'server'.
    world = {"vpc": {"cidr": "10.0.0.0/16"}, "server": {"size": "xlarge"}}
    assert drift_fn(state, world) == ["server"]


def tests() -> None:
    _run(_ref_plan, _ref_detect_drift)
    try:
        _run(plan, detect_drift)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

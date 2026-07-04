"""
Exercise — Day 04: Pulumi/CDK — a program builds the SAME desired graph

Asked (in various forms) at: Pulumi, AWS (CDK), platform loops.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Show that a real-language program produces the same declarative graph a
reconciler diffs:
  1. build_web_services(names, replicas) -> a desired graph {resource: {attrs,deps}}
     where each service depends on its own load balancer (a reusable component
     instantiated per name).
  2. diff(desired, state) -> create/update/delete actions (Day 03 engine, sorted).
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What do Pulumi/CDK change vs Terraform — the engine or the language?
Q2. How are dependencies captured in a real-language IaC program?
Q3. What does the real language buy you? What does it cost?
Q4. Does CDK have its own engine?
Q5. Why must an IaC program be deterministic?

--- ANSWERS ---
A1. The LANGUAGE (HCL -> Python/TS/Go). The desired-state engine (diff/plan/apply/
    state/drift) is the same idea.
A2. By passing one resource's output/ref into another resource's inputs — the
    engine records the edge automatically.
A3. Native loops/conditionals, reusable components/classes, and unit-testable infra.
    Cost: a Turing-complete language can smuggle non-determinism/side effects into
    a declarative description, and programs are harder to review than a flat diff.
A4. No — CDK synthesizes CloudFormation and that engine applies it; Pulumi has its
    own engine + state.
A5. Same program+inputs must yield the same graph, else a re-run plans phantom
    changes (drift that isn't real).

=============================================================================
YOUR TASK
=============================================================================
1. build_web_services(names, replicas): for each name, create "{name}-lb" (a
   loadbalancer) and "{name}-svc" (a service with {"replicas":replicas,"lb":lb}
   depending on the lb). Return {resource: {"attrs":{...}, "deps": (..)}}.
2. diff(desired, state): create if new; update if attrs differ; delete if dropped.
   Return a sorted list of (action, name). state maps name -> attrs dict.
"""

from __future__ import annotations


def build_web_services(names: list, replicas: int) -> dict:
    # TODO(you)
    raise NotImplementedError


def diff(desired: dict, state: dict) -> list:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_web_services(names, replicas):
    graph = {}
    for name in names:
        lb = f"{name}-lb"
        svc = f"{name}-svc"
        graph[lb] = {"attrs": {"scheme": "internet"}, "deps": ()}
        graph[svc] = {"attrs": {"replicas": replicas, "lb": lb}, "deps": (lb,)}
    return graph


def _ref_diff(desired, state):
    actions = []
    for name in sorted(desired):
        if name not in state:
            actions.append(("create", name))
        elif state[name] != desired[name]["attrs"]:
            actions.append(("update", name))
    for name in sorted(state):
        if name not in desired:
            actions.append(("delete", name))
    return actions


# =============================================================================
# TESTS
# =============================================================================

def _run(build_fn, diff_fn) -> None:
    g = build_fn(["api", "web"], replicas=3)
    assert len(g) == 4                                  # 2 services x (lb + svc)
    assert g["api-svc"]["deps"] == ("api-lb",)
    assert g["web-svc"]["attrs"]["replicas"] == 3

    # First apply: create all (sorted).
    plan1 = diff_fn(g, {})
    assert [a for a, _ in plan1] == ["create"] * 4
    # Bump replicas -> update the services.
    state = {n: d["attrs"] for n, d in g.items()}
    g2 = build_fn(["api", "web"], replicas=5)
    plan2 = diff_fn(g2, state)
    assert ("update", "api-svc") in plan2 and ("update", "web-svc") in plan2
    # Determinism: same inputs -> identical graph -> empty plan.
    assert build_fn(["api"], 3) == build_fn(["api"], 3)


def tests() -> None:
    _run(_ref_build_web_services, _ref_diff)
    try:
        _run(build_web_services, diff)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

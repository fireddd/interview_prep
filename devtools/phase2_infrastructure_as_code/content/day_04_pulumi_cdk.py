"""
=============================================================================
Day 04 — Pulumi & CDK: Infrastructure as REAL Code (Same Engine, New Frontend)
=============================================================================

Probed at: Pulumi, AWS (CDK), and platform loops that ask "why would you write
infra in Python/TypeScript instead of HCL?" The key insight this day drives home:
Pulumi/CDK do NOT replace Terraform's ENGINE — they replace its LANGUAGE. You
build the SAME desired-state resource graph (Day 03), but with a general-purpose
programming language, so loops, functions, classes, and unit tests are native.

This file SIMULATES that: a program constructs resources imperatively (with a
`for` loop and a reusable component), and the result is the SAME declarative graph
that a desired-state reconciler diffs and applies. No real Pulumi/CDK.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Terraform's frontend is HCL — a declarative DSL. Pulumi's and CDK's frontend is a
REAL LANGUAGE (Python, TypeScript, Go, C#). You write a PROGRAM that, when it runs,
REGISTERS resources with the engine:

    for i in range(3):                      # a real loop, not HCL count/for_each
        bucket(f"logs-{i}", versioning=True)

Running the program produces a RESOURCE GRAPH (the same nodes+edges as Day 03).
The Pulumi/CDK ENGINE then does exactly what Terraform's does: diff desired graph
vs STATE vs the real world, build a plan (create/update/replace/delete in
dependency order), and apply. CDK actually SYNTHESIZES CloudFormation and lets
that engine apply; Pulumi has its own engine + state backend. Either way:

    program (real language)  --run-->  desired resource GRAPH  --engine-->  plan/apply

DEPENDENCIES are captured through normal variable references: pass one resource's
output (an OUTPUT, a future value known only after create) into another resource's
input, and the engine records the edge — no explicit "depends_on" needed.

WHAT THE REAL LANGUAGE BUYS YOU:
  - LOOPS & CONDITIONALS natively (no HCL count/for_each contortions).
  - ABSTRACTION: wrap a common pattern (a "web service": load balancer + service +
    dns) in a CLASS/COMPONENT and instantiate it many times.
  - REUSE via packages, and UNIT TESTS of your infra logic with normal test tools.
  - Sharing types/logic with your application code.

WHAT IT COSTS:
  - You can write ARBITRARY code — including non-deterministic or side-effecting
    code — in what should be a declarative description. Discipline required.
  - A general language is more rope: harder to review than a flat HCL diff, easier
    to build leaky abstractions.
  - The plan/apply/state/drift model (and its risks) is IDENTICAL to Terraform —
    you did not escape state management, you just changed the syntax.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Complex infra with real logic: many similar resources, conditional topologies,
  computed configuration — where HCL's count/for_each/locals get painful.
- Teams that want to ABSTRACT infra into reusable components and UNIT-TEST them.
- Shops standardized on one language wanting infra in that same language/toolchain.
- CDK specifically: AWS-centric teams happy to synthesize CloudFormation.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- Simple, mostly-static infra: HCL's declarative flatness is EASIER to read and
  review than a program; the abstraction power is wasted.
- Teams that value a dead-simple, uniform config other tools/people can parse —
  a Turing-complete program is harder to reason about and lint.
- When the org already has deep Terraform module investment and skills — the
  language win rarely justifies a migration on its own.
- If your team will abuse the general language to embed imperative, side-effecting
  logic in what must stay declarative.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR  (same engine -> same signals as Day 03, plus)
-----------------------------------------------------------------------------
- DRIFT, unexpected replaces/destroys, STATE LOCK health, apply success/duration —
  identical to Terraform, because the engine is the same shape.
- Preview (plan) size and surprise: a program that generates resources can balloon
  the graph; watch for accidental fan-out (a loop bound by a wrong variable).
- Abstraction leakage: components that silently create expensive resources.
- Program determinism: the SAME program+inputs must yield the SAME graph; a plan
  that changes when nothing changed means non-deterministic program logic.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Pulumi/CDK vs Terraform — what's actually different?"
A: The FRONTEND LANGUAGE, not the model. Pulumi/CDK let you build the desired-state
   graph in a real language (loops, classes, tests); the engine still diffs
   desired vs state vs world and does plan/apply/drift exactly like Terraform.

Q: "Why would a loop in Python beat HCL for_each?"
A: Native control flow and abstraction: wrap a repeated pattern in a class, unit-
   test it, and instantiate it N times without HCL's meta-argument gymnastics.

Q: "What's the risk of infra-as-real-code?"
A: A Turing-complete language invites non-deterministic/side-effecting code into a
   declarative description, and programs are harder to review than a flat diff. You
   still own state, drift, and locking — nothing about that got easier.

Q: "Does CDK have its own engine?"
A: No — CDK SYNTHESIZES CloudFormation and that engine applies it. Pulumi has its
   own engine + state backend. Same desired-state idea either way.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Pulumi/CDK)
# =============================================================================
# A "program" runs and REGISTERS resources into a Stack, producing a desired
# resource graph. We then reuse a Day-03-style diff to show the graph feeds the
# SAME reconciler. Dependencies are captured by passing one resource's ref into
# another's inputs.


@dataclass
class ResourceNode:
    name: str
    kind: str
    inputs: dict
    deps: list = field(default_factory=list)


class Stack:
    """The engine's registration surface. A program calls register(...) as it runs;
    the accumulated nodes ARE the desired graph."""

    def __init__(self):
        self.nodes: dict[str, ResourceNode] = {}

    def register(self, name: str, kind: str, inputs: dict,
                 deps: list | None = None) -> str:
        self.nodes[name] = ResourceNode(name, kind, dict(inputs), list(deps or []))
        return name                        # returns a "ref" other resources use

    def desired(self) -> dict:
        """The declarative graph: name -> {attrs, deps} — the reconciler's input."""
        return {n.name: {"attrs": n.inputs, "deps": tuple(n.deps)}
                for n in self.nodes.values()}


# --- A reusable COMPONENT (the abstraction a real language gives you) --------

def web_service(stack: Stack, name: str, replicas: int) -> str:
    """A component: a load balancer + a service that depends on it. In HCL you'd
    copy resource blocks; here it's a function you call N times."""
    lb = stack.register(f"{name}-lb", "loadbalancer", {"scheme": "internet"})
    svc = stack.register(f"{name}-svc", "service",
                         {"replicas": replicas, "lb": lb}, deps=[lb])
    return svc


# --- diff (same shape as Day 03's reconciler) -------------------------------

def diff(desired: dict, state: dict) -> list[tuple]:
    """create if new; update if attrs differ; delete if dropped. (Day 03 engine.)"""
    actions = []
    for name, d in desired.items():
        if name not in state:
            actions.append(("create", name))
        elif state[name]["attrs"] != d["attrs"]:
            actions.append(("update", name))
    for name in state:
        if name not in desired:
            actions.append(("delete", name))
    return actions


# --- Demos ------------------------------------------------------------------

def demo_program_builds_graph() -> None:
    print("Demo 1: a PROGRAM (with a loop) registers the desired resource graph")
    stack = Stack()
    # A real for-loop creates 3 buckets — no HCL count/for_each needed.
    for i in range(3):
        stack.register(f"logs-{i}", "bucket", {"versioning": True})
    desired = stack.desired()
    print(f"  program produced {len(desired)} resources: {sorted(desired)}")
    assert len(desired) == 3 and all("bucket" for n in stack.nodes.values())
    print("  [ok] running the program yields a declarative graph (loops are native)")


def demo_component_reuse_and_deps() -> None:
    print("\nDemo 2: a reusable COMPONENT, instantiated twice, with deps captured")
    stack = Stack()
    web_service(stack, "api", replicas=3)
    web_service(stack, "web", replicas=2)
    desired = stack.desired()
    # Each service depends on its own load balancer (edge captured by reference).
    assert desired["api-svc"]["deps"] == ("api-lb",)
    assert desired["web-svc"]["deps"] == ("web-lb",)
    print(f"  built {len(desired)} resources from ONE component called twice")
    print(f"  api-svc deps={desired['api-svc']['deps']}, "
          f"web-svc deps={desired['web-svc']['deps']}")
    print("  [ok] passing a resource ref into another's inputs records the edge")


def demo_same_engine_diff() -> None:
    print("\nDemo 3: the graph feeds the SAME desired-state engine as Terraform")
    stack = Stack()
    web_service(stack, "api", replicas=3)
    desired = stack.desired()
    # First apply: everything is created.
    plan1 = diff(desired, state={})
    assert sorted(a for a, _ in plan1) == ["create", "create"]
    state = {n: {"attrs": d["attrs"]} for n, d in desired.items()}
    # Bump replicas in the program -> update, exactly like HCL would.
    stack2 = Stack(); web_service(stack2, "api", replicas=5)
    plan2 = diff(stack2.desired(), state)
    print(f"  first plan: {plan1}")
    print(f"  after replicas 3->5: {plan2}")
    assert ("update", "api-svc") in plan2
    print("  [ok] Pulumi/CDK changed the LANGUAGE, not the plan/apply/state model")


def demo_determinism_matters() -> None:
    print("\nDemo 4: the program must be DETERMINISTIC (same inputs -> same graph)")
    def build(seed_replicas: int) -> dict:
        s = Stack(); web_service(s, "api", replicas=seed_replicas); return s.desired()
    # Same inputs twice -> identical graph -> a re-run plans nothing.
    a, b = build(3), build(3)
    assert a == b
    plan_same = diff(b, {n: {"attrs": d["attrs"]} for n, d in a.items()})
    assert plan_same == []
    print("  same program+inputs -> identical graph -> empty plan on re-run")
    print("  [ok] a real language is powerful rope: keep the description deterministic")


def main() -> None:
    demo_program_builds_graph()
    demo_component_reuse_and_deps()
    demo_same_engine_diff()
    demo_determinism_matters()
    print("\nAll demos passed (in-process IaC-program model — not real Pulumi/CDK).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Pulumi and CDK replace Terraform's LANGUAGE (HCL) with a REAL programming
#   language (Python/TypeScript/Go). Running the PROGRAM registers resources and
#   produces the SAME desired-state graph a reconciler diffs and applies.
# - The engine is unchanged in spirit: diff desired vs STATE vs real world -> plan
#   (create/update/replace/delete in dependency order) -> apply. CDK synthesizes
#   CloudFormation; Pulumi has its own engine + state. You did NOT escape state,
#   drift, or locking.
# - The real language buys native LOOPS/CONDITIONALS, ABSTRACTION (wrap a pattern
#   in a component/class and reuse it), and UNIT-TESTABLE infra — dependencies are
#   captured just by passing one resource's output into another's input.
# - The cost: a Turing-complete language invites non-deterministic/side-effecting
#   code into a declarative description, and programs are harder to review than a
#   flat diff. Keep the program deterministic — same inputs must yield same graph.
# - Choose by complexity: real logic / heavy reuse / testing -> Pulumi/CDK; simple,
#   mostly-static infra -> HCL's readable flatness usually wins.
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - Pulumi Docs — How Pulumi Works: the program -> resource-graph -> engine
#   pipeline and how it reuses the desired-state model —
#   https://www.pulumi.com/docs/concepts/how-pulumi-works/
# - Pulumi Docs — Inputs & Outputs: how passing a resource's Output into
#   another's input records a dependency edge (no explicit depends_on) —
#   https://www.pulumi.com/docs/concepts/inputs-outputs/
# - AWS CDK Docs — Apps and the construct tree: how a CDK program
#   synthesizes CloudFormation for that engine to apply —
#   https://docs.aws.amazon.com/cdk/v2/guide/apps.html
# =============================================================================

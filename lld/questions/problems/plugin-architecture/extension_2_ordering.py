"""Extension 2 (Senior): soft start-ordering rules layered over the hard dependency graph.

What it adds
------------
Real hosts have plugins that do not depend on each other yet still care who starts first:
a telemetry plugin wants to be up before anything it might observe; a theme plugin wants to
run last so it can restyle whatever the others contributed. Expressing that as a *dependency*
is a lie — it would make telemetry a hard prerequisite and drag it into cascade
deactivation. So this extension introduces a second, weaker edge type.

  * `OrderingRule` — "telemetry before *", "theme after markdown". Parsed from the same
    manifest dicts the host already reads (`"before"` / `"after"` keys).
  * `StartupPlanner` — composes a PluginManager (never subclasses it). It merges hard
    dependency edges with soft ordering edges into one graph and produces a single start
    order, or refuses.

Three failures are reported rather than papered over:

  1. Two plugins that both insist on being first form a cycle. The planner reports the
     actual cycle *with edge provenance* (which edge is a dependency, which is a rule) —
     "resolve it arbitrarily" would produce a start order that silently changes when a
     plugin id is renamed.
  2. An ordering rule that contradicts a dependency (`markdown after highlight` when
     highlight depends on markdown) is an `OrderingConflictError`. The hard edge always
     wins, but silently: winning silently is what makes ordering bugs unfindable.
  3. Rules naming a plugin that is unknown or FAILED are dropped and recorded in
     `planner.dropped`, mirroring how optional dependencies degrade.

State and the invariants it touches
-----------------------------------
The planner holds mutable state (rules, a memoized plan, a frozen flag) that must stay
consistent with two invariants PluginManager already enforces:

  * `activate()` refuses to start a plugin before its dependencies are ACTIVE. A plan that
    reorders a dependent ahead of its dependency would blow up mid-startup with half the
    host running; the planner therefore validates against the dependency graph at plan
    time, not at activate time.
  * Only RESOLVED plugins are startable. Resolution can mark plugins FAILED, so the plan
    must be computed *after* resolve() — the planner freezes on first plan() and rejects
    rules added afterwards with `PlanFrozenError`, because a plan already half-executed
    cannot absorb a new constraint.

Client-contract delta
---------------------
  * Additive. `PluginManager.resolve()` still returns its own dependency-only order and is
    unchanged; `StartupPlanner.plan()` returns a refinement of it.
  * New manifest keys `"before"` / `"after"` (lists of plugin ids, or `"*"`). Manifests
    without them plan identically to `resolve()`.
  * New errors: `OrderingConflictError`, `OrderingCycleError` (a subclass of
    `CircularDependencyError`, so existing `except CircularDependencyError` handlers keep
    working) carrying `.cycle` plus `.edges` with provenance.
  * New guarantee: `plan()` is a *linear extension* of the dependency order, so feeding it
    to `activate()` in sequence never raises IllegalStateTransitionError.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

from solution import (
    CircularDependencyError,
    Dependency,
    ManifestSource,
    Plugin,
    PluginContext,
    PluginError,
    PluginManager,
    PluginState,
)

WILDCARD = "*"


class OrderingConflictError(PluginError):
    """A soft ordering rule points the opposite way to a hard dependency edge."""


class PlanFrozenError(PluginError):
    """Rules were added after the plan was computed (and possibly executed)."""


class OrderingCycleError(CircularDependencyError):
    """A cycle in the merged graph. `.edges` says which edges were rules vs dependencies."""

    def __init__(self, cycle: Sequence[str], edges: Sequence[str]) -> None:
        super().__init__(cycle)
        self.edges = list(edges)

    def __str__(self) -> str:
        return " -> ".join(self.cycle) + "  [" + "; ".join(self.edges) + "]"


@dataclass(frozen=True, slots=True)
class OrderingRule:
    """`plugin_id` must start before/after `target`. `target` may be the wildcard `*`."""

    plugin_id: str
    relation: str  # "before" | "after"
    target: str

    @classmethod
    def parse(cls, plugin_id: str, relation: str, target: str) -> "OrderingRule":
        if relation not in ("before", "after"):
            raise OrderingConflictError(f"unknown relation {relation!r}")
        return cls(plugin_id, relation, target)

    def __str__(self) -> str:
        return f"{self.plugin_id} {self.relation} {self.target}"


@dataclass(frozen=True, slots=True)
class Edge:
    earlier: str
    later: str
    origin: str  # "dependency" | "rule"

    def __str__(self) -> str:
        return f"{self.earlier} < {self.later} ({self.origin})"


def rules_from_manifests(manifests: Iterable[dict[str, Any]]) -> list[OrderingRule]:
    """Reads the two new manifest keys. Unmentioned manifests contribute nothing."""
    rules: list[OrderingRule] = []
    for manifest in manifests:
        plugin_id = manifest["id"]
        for relation in ("before", "after"):
            for target in manifest.get(relation, ()):
                rules.append(OrderingRule.parse(plugin_id, relation, target))
    return rules


@dataclass
class StartupPlanner:
    """Merges dependency edges and ordering rules into one deterministic start order."""

    manager: PluginManager
    rules: list[OrderingRule] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    _plan: list[str] | None = field(default=None, repr=False)

    def add_rule(self, rule: OrderingRule) -> None:
        if self._plan is not None:
            raise PlanFrozenError(f"cannot add {rule} after the plan was computed")
        self.rules.append(rule)

    def add_rules(self, rules: Iterable[OrderingRule]) -> None:
        for rule in rules:
            self.add_rule(rule)

    # -- graph construction ------------------------------------------------
    def _startable(self) -> dict[str, tuple[str, ...]]:
        """RESOLVED plugins only, mapped to the ids of their in-set hard dependencies."""
        records = {r.descriptor.plugin_id: r for r in self.manager.registry
                   if r.state is PluginState.RESOLVED}
        return {pid: tuple(sorted({d.plugin_id for d in rec.descriptor.dependencies
                                   if d.plugin_id in records}))
                for pid, rec in records.items()}

    def _edges(self) -> list[Edge]:
        startable = self._startable()
        hard: set[tuple[str, str]] = set()
        edges: list[Edge] = []
        for pid, deps in sorted(startable.items()):
            for dep in deps:
                hard.add((dep, pid))
                edges.append(Edge(dep, pid, "dependency"))

        for rule in self.rules:
            if rule.plugin_id not in startable:
                self.dropped.append(f"{rule} (subject not startable)")
                continue
            targets = ([t for t in sorted(startable) if t != rule.plugin_id]
                       if rule.target == WILDCARD else [rule.target])
            if rule.target != WILDCARD and rule.target not in startable:
                self.dropped.append(f"{rule} (target not startable)")
                continue
            for target in targets:
                earlier, later = ((rule.plugin_id, target) if rule.relation == "before"
                                  else (target, rule.plugin_id))
                if (later, earlier) in hard:
                    # A wildcard is a wish over a set the author never enumerated, so a
                    # collision with a hard edge narrows the wish. A rule that names one
                    # plugin is a claim about that plugin, and a false claim is an error.
                    if rule.target == WILDCARD:
                        self.dropped.append(
                            f"{rule} (skipped {target}: hard prerequisite of "
                            f"{rule.plugin_id})")
                        continue
                    raise OrderingConflictError(
                        f"rule {rule!s} contradicts dependency {earlier} requires {later}")
                if (earlier, later) in hard:
                    continue  # already implied; the hard edge subsumes it
                edges.append(Edge(earlier, later, "rule"))
        return edges

    # -- planning ----------------------------------------------------------
    def plan(self) -> list[str]:
        if self._plan is not None:
            return list(self._plan)
        nodes = sorted(self._startable())
        edges = self._edges()
        adjacency: dict[str, list[str]] = {n: [] for n in nodes}
        provenance: dict[tuple[str, str], str] = {}
        indegree: dict[str, int] = {n: 0 for n in nodes}
        for edge in edges:
            if (edge.earlier, edge.later) in provenance:
                continue
            provenance[(edge.earlier, edge.later)] = edge.origin
            adjacency[edge.earlier].append(edge.later)
            indegree[edge.later] += 1
        for successors in adjacency.values():
            successors.sort()

        order: list[str] = []
        ready = sorted(n for n in nodes if indegree[n] == 0)
        while ready:
            current = ready.pop(0)
            order.append(current)
            fresh = []
            for successor in adjacency[current]:
                indegree[successor] -= 1
                if indegree[successor] == 0:
                    fresh.append(successor)
            ready = sorted(ready + fresh)

        if len(order) != len(nodes):
            cycle = self._find_cycle(adjacency, set(nodes) - set(order))
            raise OrderingCycleError(
                cycle,
                [f"{a} < {b} ({provenance[(a, b)]})"
                 for a, b in zip(cycle, cycle[1:])],
            )
        self._plan = order
        self._verify(order)
        return list(order)

    @staticmethod
    def _find_cycle(adjacency: dict[str, list[str]], stuck: set[str]) -> list[str]:
        """DFS restricted to the nodes Kahn could not place; returns a real cycle path."""
        for start in sorted(stuck):
            path: list[str] = []
            seen: set[str] = set()
            stack: list[tuple[str, bool]] = [(start, False)]
            while stack:
                node, leaving = stack.pop()
                if leaving:
                    path.pop()
                    seen.discard(node)
                    continue
                if node in seen:
                    index = path.index(node)
                    return path[index:] + [node]
                seen.add(node)
                path.append(node)
                stack.append((node, True))
                for successor in sorted(adjacency[node], reverse=True):
                    if successor in stuck:
                        stack.append((successor, False))
        return sorted(stuck) + [sorted(stuck)[0]]

    def _verify(self, order: list[str]) -> None:
        """The plan must remain a linear extension of the dependency graph, or activate()
        would reject it halfway through startup."""
        position = {pid: i for i, pid in enumerate(order)}
        for pid, deps in self._startable().items():
            for dep in deps:
                if position[dep] >= position[pid]:
                    raise OrderingConflictError(
                        f"plan puts {pid} before its dependency {dep}")

    def start(self) -> list[str]:
        """Load everything, then activate in planned order. Mirrors PluginManager.start_all
        but drives the merged order."""
        order = self.plan()
        for plugin_id in order:
            self.manager.load(plugin_id)
        started: list[str] = []
        for plugin_id in order:
            if self.manager.registry.get(plugin_id).state is PluginState.LOADED:
                self.manager.activate(plugin_id)
                if self.manager.registry.get(plugin_id).state is PluginState.ACTIVE:
                    started.append(plugin_id)
        return started


# ---------------------------------------------------------------------------
# Plugins for the demo
# ---------------------------------------------------------------------------


class TracingPlugin(Plugin):
    """Records the order plugins came up, so the plan is observable, not just asserted."""

    TRACE: list[str] = []

    def __init__(self, name: str) -> None:
        self._name = name

    def on_activate(self, context: PluginContext) -> None:
        TracingPlugin.TRACE.append(self._name)
        context.log(f"{self._name} active")

    def describe(self) -> str:
        return self._name


class CoreHostPlugin(TracingPlugin):
    def __init__(self) -> None:
        super().__init__("core")


def _tracer(name: str) -> Callable[[], Plugin]:
    return lambda: TracingPlugin(name)


MANIFESTS: list[dict[str, Any]] = [
    {"id": "core", "version": "2.0.0", "provides": ["format", "menu"]},
    {"id": "markdown", "version": "1.4.0", "requires": ["core ^2.0"]},
    {"id": "highlight", "version": "0.9.0", "requires": ["core ^2.0", "markdown >=1.2"]},
    # Soft rules: telemetry wants to observe everything, theme wants the last word.
    {"id": "telemetry", "version": "1.0.0", "requires": ["core ^2.0"], "before": ["*"]},
    {"id": "theme", "version": "1.0.0", "requires": ["core ^2.0"], "after": ["highlight"]},
    # Rule naming a plugin that never resolves.
    {"id": "audit", "version": "1.0.0", "requires": ["core ^2.0"], "after": ["ghost"]},
    {"id": "ghost", "version": "1.0.0", "requires": ["core ^9.0"]},
]

FACTORIES: dict[str, Callable[[], Plugin]] = {
    "core": CoreHostPlugin,
    "markdown": _tracer("markdown"),
    "highlight": _tracer("highlight"),
    "telemetry": _tracer("telemetry"),
    "theme": _tracer("theme"),
    "audit": _tracer("audit"),
    "ghost": _tracer("ghost"),
}


def _fresh_manager(manifests: list[dict[str, Any]]) -> PluginManager:
    manager = PluginManager([ManifestSource(manifests, FACTORIES)])
    manager.discover()
    manager.resolve()
    return manager


def main() -> None:
    TracingPlugin.TRACE.clear()
    manager = _fresh_manager(MANIFESTS)
    planner = StartupPlanner(manager)
    planner.add_rules(rules_from_manifests(MANIFESTS))

    order = planner.plan()
    print(f"plan: {order}")
    assert order == ["core", "telemetry", "audit", "markdown", "highlight", "theme"], order

    # telemetry beat everything except core, which it hard-depends on.
    assert order.index("telemetry") == 1, order
    assert order.index("theme") == len(order) - 1, order
    assert order.index("markdown") < order.index("highlight"), order

    assert planner.dropped == [
        "telemetry before * (skipped core: hard prerequisite of telemetry)",
        "audit after ghost (target not startable)",
    ], planner.dropped
    print(f"narrowed/dropped rules: {planner.dropped}")

    started = planner.start()
    assert started == order, (started, order)
    assert TracingPlugin.TRACE == order, TracingPlugin.TRACE
    print(f"observed activation order: {TracingPlugin.TRACE}")

    # The plan is frozen once computed.
    try:
        planner.add_rule(OrderingRule.parse("theme", "before", "core"))
        raise AssertionError("expected PlanFrozenError")
    except PlanFrozenError as exc:
        print(f"frozen: {exc}")
        assert "theme before core" in str(exc), str(exc)

    # -- two plugins both insisting on being first --------------------------
    duelling = [
        {"id": "core", "version": "2.0.0", "provides": ["format"]},
        {"id": "alpha", "version": "1.0.0", "requires": ["core ^2.0"], "before": ["beta"]},
        {"id": "beta", "version": "1.0.0", "requires": ["core ^2.0"], "before": ["alpha"]},
    ]
    FACTORIES["alpha"] = _tracer("alpha")
    FACTORIES["beta"] = _tracer("beta")
    duel_planner = StartupPlanner(_fresh_manager(duelling))
    duel_planner.add_rules(rules_from_manifests(duelling))
    try:
        duel_planner.plan()
        raise AssertionError("expected OrderingCycleError")
    except OrderingCycleError as exc:
        assert exc.cycle == ["alpha", "beta", "alpha"], exc.cycle
        assert exc.edges == ["alpha < beta (rule)", "beta < alpha (rule)"], exc.edges
        print(f"cycle reported, not resolved: {exc}")
        # Existing handlers still catch it.
        assert isinstance(exc, CircularDependencyError)

    # -- a rule that contradicts a hard dependency --------------------------
    contradiction = [
        {"id": "core", "version": "2.0.0", "provides": ["format"]},
        {"id": "markdown", "version": "1.4.0", "requires": ["core ^2.0"],
         "after": ["highlight"]},
        {"id": "highlight", "version": "0.9.0", "requires": ["markdown >=1.2"]},
    ]
    bad_planner = StartupPlanner(_fresh_manager(contradiction))
    bad_planner.add_rules(rules_from_manifests(contradiction))
    try:
        bad_planner.plan()
        raise AssertionError("expected OrderingConflictError")
    except OrderingConflictError as exc:
        assert str(exc) == (
            "rule markdown after highlight contradicts dependency "
            "highlight requires markdown"), str(exc)
        print(f"conflict reported: {exc}")

    print("extension 2 ok")


if __name__ == "__main__":
    main()

"""Plugin architecture: discovery, registry, dependency resolution and lifecycle management.

The central abstraction is the PluginDescriptor — declared id, version, dependencies with
version constraints, and the extension points it contributes to. A PluginManager discovers
descriptors, topologically orders them, and drives each plugin through load/activate/deactivate.
Patterns: Registry (PluginRegistry, ExtensionRegistry), Strategy (PluginSource discovery),
State machine (PluginState), Observer (lifecycle listeners), Template Method (Plugin hooks).
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable, Protocol, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class PluginError(Exception):
    """Base for every plugin subsystem failure."""


class UnknownPluginError(PluginError):
    """Referenced a plugin id nobody provided."""


class MissingDependencyError(PluginError):
    """A declared dependency is absent from the discovered set."""


class VersionConflictError(PluginError):
    """A dependency exists but its version does not satisfy the constraint."""


class CircularDependencyError(PluginError):
    """A -> B -> A among plugin dependencies."""

    def __init__(self, cycle: Sequence[str]) -> None:
        super().__init__(" -> ".join(cycle))
        self.cycle = list(cycle)


class IllegalStateTransitionError(PluginError):
    """activate() on something that was never loaded, and friends."""


class DependentsActiveError(PluginError):
    """Refused to deactivate a plugin that others still depend on."""


class ExtensionPointError(PluginError):
    """Contributed to an extension point that was never declared."""


# ---------------------------------------------------------------------------
# Versions and constraints
# ---------------------------------------------------------------------------


@dataclass(frozen=True, order=True, slots=True)
class Version:
    """Semantic version. `order=True` gives comparison for free from the field order."""

    major: int
    minor: int = 0
    patch: int = 0

    @classmethod
    def parse(cls, text: str) -> "Version":
        parts = [int(p) for p in text.strip().split(".")]
        while len(parts) < 3:
            parts.append(0)
        return cls(*parts[:3])

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


_CONSTRAINT = re.compile(r"^\s*(>=|<=|==|\^|>|<)?\s*(\d+(?:\.\d+){0,2})\s*$")


@dataclass(frozen=True, slots=True)
class VersionConstraint:
    """A single comparator plus a version. `^1.2` is caret range: >=1.2.0, <2.0.0 — the
    rule that makes minor upgrades automatic and major upgrades explicit."""

    operator: str
    version: Version

    @classmethod
    def parse(cls, text: str) -> "VersionConstraint":
        match = _CONSTRAINT.match(text)
        if not match:
            raise VersionConflictError(f"unparseable constraint {text!r}")
        return cls(match.group(1) or "==", Version.parse(match.group(2)))

    def allows(self, candidate: Version) -> bool:
        checks: dict[str, Callable[[], bool]] = {
            "==": lambda: candidate == self.version,
            ">=": lambda: candidate >= self.version,
            "<=": lambda: candidate <= self.version,
            ">": lambda: candidate > self.version,
            "<": lambda: candidate < self.version,
            "^": lambda: (candidate >= self.version
                          and candidate.major == self.version.major),
        }
        return checks[self.operator]()

    def __str__(self) -> str:
        return f"{self.operator}{self.version}"


# ---------------------------------------------------------------------------
# Descriptors and extension points
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Dependency:
    plugin_id: str
    constraint: VersionConstraint
    optional: bool = False

    @classmethod
    def parse(cls, spec: str, optional: bool = False) -> "Dependency":
        plugin_id, _, constraint = spec.partition(" ")
        return cls(plugin_id, VersionConstraint.parse(constraint or ">=0"), optional)

    def __str__(self) -> str:
        suffix = " (optional)" if self.optional else ""
        return f"{self.plugin_id} {self.constraint}{suffix}"


@dataclass(frozen=True, slots=True)
class Contribution:
    """One item a plugin adds to one extension point."""

    point: str
    name: str
    payload: Any


@dataclass(frozen=True, slots=True)
class PluginDescriptor:
    """Everything the host knows about a plugin *before* any of its code runs. Keeping
    metadata separate from the implementation is what makes dependency resolution possible
    without importing — and importing untrusted code to ask its version is how you get
    side effects at discovery time."""

    plugin_id: str
    version: Version
    factory: Callable[[], "Plugin"]
    dependencies: tuple[Dependency, ...] = ()
    provides: tuple[str, ...] = ()  # extension points this plugin declares
    description: str = ""

    def __str__(self) -> str:
        deps = ", ".join(str(d) for d in self.dependencies) or "none"
        return f"{self.plugin_id}@{self.version} (deps: {deps})"


# ---------------------------------------------------------------------------
# Plugin lifecycle
# ---------------------------------------------------------------------------


class PluginState(Enum):
    """Closed set of states. Transitions are validated in one place, in PluginManager."""

    DISCOVERED = "discovered"
    RESOLVED = "resolved"
    LOADED = "loaded"
    ACTIVE = "active"
    FAILED = "failed"


class PluginContext(Protocol):
    """The narrow surface a plugin is allowed to touch. Handing the whole manager to a
    plugin is how a plugin system becomes un-evolvable."""

    def contribute(self, point: str, name: str, payload: Any) -> None: ...

    def extensions(self, point: str) -> list[Contribution]: ...

    def log(self, message: str) -> None: ...


class Plugin(ABC):
    """Template Method: the manager calls these four hooks in a fixed order and never any
    other way. Default no-op implementations keep trivial plugins to one method."""

    def on_load(self, context: PluginContext) -> None:
        """Register contributions. Must not assume other plugins are active yet."""

    def on_activate(self, context: PluginContext) -> None:
        """Start doing work. Dependencies are guaranteed active at this point."""

    def on_deactivate(self, context: PluginContext) -> None:
        """Release resources. Called in reverse dependency order."""

    @abstractmethod
    def describe(self) -> str: ...


# ---------------------------------------------------------------------------
# Registries
# ---------------------------------------------------------------------------


class ExtensionRegistry:
    """Where contributions land. A point must be declared by some plugin before anything
    may contribute to it, which turns a typo into an error instead of a silent no-op."""

    def __init__(self) -> None:
        self._points: dict[str, str] = {}  # point -> declaring plugin
        self._contributions: dict[str, list[Contribution]] = {}

    def declare(self, point: str, owner: str) -> None:
        self._points.setdefault(point, owner)
        self._contributions.setdefault(point, [])

    def contribute(self, contribution: Contribution) -> None:
        if contribution.point not in self._points:
            raise ExtensionPointError(f"undeclared extension point {contribution.point!r}")
        self._contributions[contribution.point].append(contribution)

    def withdraw(self, plugin_id: str, names: Iterable[str]) -> None:
        wanted = set(names)
        for items in self._contributions.values():
            items[:] = [c for c in items if c.name not in wanted]

    def extensions(self, point: str) -> list[Contribution]:
        if point not in self._points:
            raise ExtensionPointError(f"undeclared extension point {point!r}")
        return list(self._contributions[point])

    def points(self) -> list[str]:
        return sorted(self._points)


@dataclass
class PluginRecord:
    """The manager's mutable view of one plugin: descriptor, state, live instance."""

    descriptor: PluginDescriptor
    state: PluginState = PluginState.DISCOVERED
    instance: Plugin | None = None
    error: str | None = None
    contributed: list[str] = field(default_factory=list)


class PluginRegistry:
    """Holds records by id and answers dependency questions."""

    def __init__(self) -> None:
        self._records: dict[str, PluginRecord] = {}

    def add(self, descriptor: PluginDescriptor) -> PluginRecord:
        record = PluginRecord(descriptor)
        self._records[descriptor.plugin_id] = record
        return record

    def __contains__(self, plugin_id: object) -> bool:
        return plugin_id in self._records

    def __iter__(self) -> Any:
        return iter(self._records.values())

    def get(self, plugin_id: str) -> PluginRecord:
        try:
            return self._records[plugin_id]
        except KeyError as exc:
            raise UnknownPluginError(plugin_id) from exc

    def ids(self) -> list[str]:
        return list(self._records)

    def dependents_of(self, plugin_id: str) -> list[str]:
        return sorted(r.descriptor.plugin_id for r in self._records.values()
                      if any(d.plugin_id == plugin_id and not d.optional
                             for d in r.descriptor.dependencies))


# ---------------------------------------------------------------------------
# Discovery (Strategy)
# ---------------------------------------------------------------------------


class PluginSource(ABC):
    """Where descriptors come from. Two implementations here; a real host adds an
    entry-points source and a directory-scanning source without touching the manager."""

    @abstractmethod
    def discover(self) -> list[PluginDescriptor]: ...


class StaticSource(PluginSource):
    """Descriptors handed over directly — how tests and built-ins register."""

    def __init__(self, descriptors: Sequence[PluginDescriptor]) -> None:
        self._descriptors = list(descriptors)

    def discover(self) -> list[PluginDescriptor]:
        return list(self._descriptors)


class ManifestSource(PluginSource):
    """Descriptors parsed from manifests, mimicking plugin.json on disk. The factory is
    looked up in a supplied table rather than imported, keeping discovery side-effect free."""

    def __init__(self, manifests: Sequence[dict[str, Any]],
                 factories: dict[str, Callable[[], Plugin]]) -> None:
        self._manifests = list(manifests)
        self._factories = factories

    def discover(self) -> list[PluginDescriptor]:
        found: list[PluginDescriptor] = []
        for manifest in self._manifests:
            plugin_id = manifest["id"]
            found.append(PluginDescriptor(
                plugin_id=plugin_id,
                version=Version.parse(manifest["version"]),
                factory=self._factories[plugin_id],
                dependencies=tuple(Dependency.parse(spec)
                                   for spec in manifest.get("requires", ())),
                provides=tuple(manifest.get("provides", ())),
                description=manifest.get("description", ""),
            ))
        return found


# ---------------------------------------------------------------------------
# The manager
# ---------------------------------------------------------------------------


class HostContext:
    """Concrete PluginContext. Scoped to one plugin so contributions are attributable and
    can be withdrawn wholesale on deactivate."""

    def __init__(self, plugin_id: str, extensions: ExtensionRegistry,
                 record: PluginRecord, log: list[str]) -> None:
        self._plugin_id = plugin_id
        self._extensions = extensions
        self._record = record
        self._log = log

    def contribute(self, point: str, name: str, payload: Any) -> None:
        qualified = f"{self._plugin_id}:{name}"
        self._extensions.contribute(Contribution(point, qualified, payload))
        self._record.contributed.append(qualified)

    def extensions(self, point: str) -> list[Contribution]:
        return self._extensions.extensions(point)

    def log(self, message: str) -> None:
        self._log.append(f"[{self._plugin_id}] {message}")


LifecycleListener = Callable[[str, PluginState], None]


class PluginManager:
    """Owns discovery, resolution and the lifecycle state machine. One reason to change:
    how plugins move between states. Storage of contributions lives in ExtensionRegistry,
    storage of records in PluginRegistry."""

    _LEGAL: dict[PluginState, frozenset[PluginState]] = {
        PluginState.DISCOVERED: frozenset({PluginState.RESOLVED, PluginState.FAILED}),
        PluginState.RESOLVED: frozenset({PluginState.LOADED, PluginState.FAILED}),
        PluginState.LOADED: frozenset({PluginState.ACTIVE, PluginState.RESOLVED,
                                       PluginState.FAILED}),
        PluginState.ACTIVE: frozenset({PluginState.LOADED, PluginState.FAILED}),
        PluginState.FAILED: frozenset(),
    }

    def __init__(self, sources: Sequence[PluginSource]) -> None:
        self._sources = list(sources)
        self.registry = PluginRegistry()
        self.extensions = ExtensionRegistry()
        self.log: list[str] = []
        self._listeners: list[LifecycleListener] = []
        self._contexts: dict[str, HostContext] = {}

    # -- observer ----------------------------------------------------------
    def subscribe(self, listener: LifecycleListener) -> None:
        self._listeners.append(listener)

    def _transition(self, record: PluginRecord, target: PluginState) -> None:
        if target not in self._LEGAL[record.state]:
            raise IllegalStateTransitionError(
                f"{record.descriptor.plugin_id}: {record.state.value} -> {target.value}")
        record.state = target
        for listener in self._listeners:
            listener(record.descriptor.plugin_id, target)

    # -- discovery and resolution -----------------------------------------
    def discover(self) -> list[str]:
        for source in self._sources:
            for descriptor in source.discover():
                self.registry.add(descriptor)
                for point in descriptor.provides:
                    self.extensions.declare(point, descriptor.plugin_id)
        return sorted(self.registry.ids())

    def resolve(self) -> list[str]:
        """Validate every dependency, then topologically sort. Returns the start order.
        Anything unsatisfiable is marked FAILED with a reason rather than aborting the
        whole host — one broken plugin must not take the application down."""
        for record in list(self.registry):
            try:
                self._check_dependencies(record.descriptor)
            except (MissingDependencyError, VersionConflictError) as exc:
                record.error = f"{type(exc).__name__}: {exc}"
                self._transition(record, PluginState.FAILED)
            else:
                self._transition(record, PluginState.RESOLVED)
        return self._topological_order()

    def _check_dependencies(self, descriptor: PluginDescriptor) -> None:
        for dependency in descriptor.dependencies:
            if dependency.plugin_id not in self.registry:
                if dependency.optional:
                    continue
                raise MissingDependencyError(dependency.plugin_id)
            available = self.registry.get(dependency.plugin_id).descriptor.version
            if not dependency.constraint.allows(available):
                raise VersionConflictError(
                    f"{dependency.plugin_id}@{available} does not satisfy "
                    f"{dependency.constraint}")

    def _topological_order(self) -> list[str]:
        """Kahn's algorithm over the resolved set, with a deterministic tie-break so the
        start order is reproducible across runs — flaky start order is a nightmare to debug."""
        candidates = {r.descriptor.plugin_id: r.descriptor for r in self.registry
                      if r.state is PluginState.RESOLVED}
        incoming = {pid: {d.plugin_id for d in desc.dependencies if d.plugin_id in candidates}
                    for pid, desc in candidates.items()}
        order: list[str] = []
        ready = sorted(pid for pid, deps in incoming.items() if not deps)
        while ready:
            current = ready.pop(0)
            order.append(current)
            newly_ready = []
            for pid, deps in incoming.items():
                if current in deps:
                    deps.discard(current)
                    if not deps and pid not in order and pid not in ready:
                        newly_ready.append(pid)
            ready = sorted(ready + newly_ready)
        if len(order) != len(candidates):
            stuck = sorted(set(candidates) - set(order))
            raise CircularDependencyError(stuck + [stuck[0]])
        return order

    # -- lifecycle ---------------------------------------------------------
    def _context(self, record: PluginRecord) -> HostContext:
        plugin_id = record.descriptor.plugin_id
        if plugin_id not in self._contexts:
            self._contexts[plugin_id] = HostContext(plugin_id, self.extensions, record, self.log)
        return self._contexts[plugin_id]

    def load(self, plugin_id: str) -> None:
        record = self.registry.get(plugin_id)
        try:
            record.instance = record.descriptor.factory()
            record.instance.on_load(self._context(record))
        except Exception as exc:  # a plugin's bug is not the host's crash
            record.error = f"load failed: {exc}"
            self._transition(record, PluginState.FAILED)
            return
        self._transition(record, PluginState.LOADED)

    def activate(self, plugin_id: str) -> None:
        record = self.registry.get(plugin_id)
        if record.state is not PluginState.LOADED:
            raise IllegalStateTransitionError(
                f"{plugin_id} must be loaded before activate (is {record.state.value})")
        for dependency in record.descriptor.dependencies:
            if dependency.plugin_id in self.registry:
                dep = self.registry.get(dependency.plugin_id)
                if dep.state is not PluginState.ACTIVE and not dependency.optional:
                    raise IllegalStateTransitionError(
                        f"{plugin_id} needs {dependency.plugin_id} active first")
        assert record.instance is not None
        try:
            record.instance.on_activate(self._context(record))
        except Exception as exc:
            record.error = f"activate failed: {exc}"
            self._transition(record, PluginState.FAILED)
            return
        self._transition(record, PluginState.ACTIVE)

    def deactivate(self, plugin_id: str, cascade: bool = False) -> None:
        record = self.registry.get(plugin_id)
        active_dependents = [d for d in self.registry.dependents_of(plugin_id)
                             if self.registry.get(d).state is PluginState.ACTIVE]
        if active_dependents and not cascade:
            raise DependentsActiveError(f"{plugin_id} still needed by {active_dependents}")
        for dependent in reversed(active_dependents):  # reverse dependency order
            self.deactivate(dependent, cascade=True)
        assert record.instance is not None
        record.instance.on_deactivate(self._context(record))
        self.extensions.withdraw(plugin_id, record.contributed)
        record.contributed.clear()
        self._transition(record, PluginState.LOADED)

    def start_all(self) -> list[str]:
        """Discover, resolve, load and activate everything that can be started."""
        self.discover()
        order = self.resolve()
        for plugin_id in order:
            self.load(plugin_id)
        started = []
        for plugin_id in order:
            if self.registry.get(plugin_id).state is PluginState.LOADED:
                self.activate(plugin_id)
                if self.registry.get(plugin_id).state is PluginState.ACTIVE:
                    started.append(plugin_id)
        return started

    def status(self) -> list[str]:
        return [f"{r.descriptor.plugin_id}@{r.descriptor.version}: {r.state.value}"
                + (f" ({r.error})" if r.error else "")
                for r in sorted(self.registry, key=lambda r: r.descriptor.plugin_id)]


# ---------------------------------------------------------------------------
# Example plugins
# ---------------------------------------------------------------------------


class CorePlugin(Plugin):
    """Declares the extension points everyone else contributes to."""

    def on_load(self, context: PluginContext) -> None:
        context.log("core loaded, extension points open")

    def on_activate(self, context: PluginContext) -> None:
        context.log("core active")

    def describe(self) -> str:
        return "host core"


class MarkdownPlugin(Plugin):
    def on_load(self, context: PluginContext) -> None:
        context.contribute("format", "markdown", lambda text: f"**{text}**")

    def on_activate(self, context: PluginContext) -> None:
        context.log("markdown renderer online")

    def on_deactivate(self, context: PluginContext) -> None:
        context.log("markdown renderer offline")

    def describe(self) -> str:
        return "renders markdown"


class SyntaxHighlightPlugin(Plugin):
    """Depends on markdown; contributes to the same point plus a menu entry."""

    def on_load(self, context: PluginContext) -> None:
        context.contribute("format", "code", lambda text: f"`{text}`")
        context.contribute("menu", "Highlight", "view.highlight")

    def on_activate(self, context: PluginContext) -> None:
        formats = [c.name for c in context.extensions("format")]
        context.log(f"highlighter sees formats {formats}")

    def describe(self) -> str:
        return "syntax highlighting"


class BrokenPlugin(Plugin):
    def on_load(self, context: PluginContext) -> None:
        raise RuntimeError("cannot open config file")

    def describe(self) -> str:
        return "always fails"


class TypoPlugin(Plugin):
    def on_load(self, context: PluginContext) -> None:
        context.contribute("formats", "oops", None)  # note the typo

    def describe(self) -> str:
        return "contributes to a point that does not exist"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


MANIFESTS: list[dict[str, Any]] = [
    {"id": "core", "version": "2.1.0", "provides": ["format", "menu"],
     "description": "host core"},
    {"id": "markdown", "version": "1.4.0", "requires": ["core ^2.0"]},
    {"id": "highlight", "version": "0.9.0", "requires": ["core ^2.0", "markdown >=1.2"]},
    {"id": "legacy", "version": "1.0.0", "requires": ["core ^1.0"]},
    {"id": "orphan", "version": "1.0.0", "requires": ["nonexistent >=1.0"]},
    {"id": "broken", "version": "1.0.0", "requires": ["core ^2.0"]},
    {"id": "typo", "version": "1.0.0", "requires": ["core ^2.0"]},
]

FACTORIES: dict[str, Callable[[], Plugin]] = {
    "core": CorePlugin,
    "markdown": MarkdownPlugin,
    "highlight": SyntaxHighlightPlugin,
    "legacy": MarkdownPlugin,
    "orphan": MarkdownPlugin,
    "broken": BrokenPlugin,
    "typo": TypoPlugin,
}


def demo() -> None:
    manager = PluginManager([ManifestSource(MANIFESTS, FACTORIES)])
    events: list[str] = []
    manager.subscribe(lambda pid, state: events.append(f"{pid}->{state.value}"))

    print("== discovery ==")
    discovered = manager.discover()
    print(f"  found {len(discovered)}: {discovered}")
    print(f"  extension points declared: {manager.extensions.points()}")

    print("\n== resolution: version constraints and topological order ==")
    order = manager.resolve()
    print(f"  start order: {order}")
    assert order.index("core") < order.index("markdown") < order.index("highlight"), order
    for line in manager.status():
        print(f"  {line}")
    assert manager.registry.get("legacy").state is PluginState.FAILED
    assert "does not satisfy ^1.0.0" in (manager.registry.get("legacy").error or "")
    assert manager.registry.get("orphan").state is PluginState.FAILED
    assert "legacy" not in order and "orphan" not in order

    print("\n== load and activate ==")
    for plugin_id in order:
        manager.load(plugin_id)
    assert manager.registry.get("broken").state is PluginState.FAILED
    print(f"  broken plugin isolated: {manager.registry.get('broken').error}")
    assert manager.registry.get("typo").state is PluginState.FAILED
    print(f"  typo plugin isolated:   {manager.registry.get('typo').error}")

    for plugin_id in order:
        if manager.registry.get(plugin_id).state is PluginState.LOADED:
            manager.activate(plugin_id)
    active = [r.descriptor.plugin_id for r in manager.registry
              if r.state is PluginState.ACTIVE]
    assert active == ["core", "markdown", "highlight"], active
    print(f"  active: {active}")
    for line in manager.log:
        print(f"  {line}")

    print("\n== extension points ==")
    formats = manager.extensions.extensions("format")
    assert [c.name for c in formats] == ["markdown:markdown", "highlight:code"], formats
    print(f"  format contributions: {[c.name for c in formats]}")
    assert formats[0].payload("hi") == "**hi**"
    print(f"  invoking markdown contribution: {formats[0].payload('hi')!r}")
    print(f"  menu contributions:   {[c.name for c in manager.extensions.extensions('menu')]}")

    print("\n== deactivation respects dependents ==")
    try:
        manager.deactivate("markdown")
        raise AssertionError("expected DependentsActiveError")
    except DependentsActiveError as exc:
        print(f"  refused: {exc}")
    manager.deactivate("markdown", cascade=True)
    assert manager.registry.get("highlight").state is PluginState.LOADED
    assert manager.registry.get("markdown").state is PluginState.LOADED
    print("  cascade deactivated highlight first, then markdown")
    assert manager.extensions.extensions("format") == []
    print("  contributions withdrawn: the format point is empty again")

    print("\n== illegal transition ==")
    try:
        manager.activate("legacy")
        raise AssertionError("expected IllegalStateTransitionError")
    except IllegalStateTransitionError as exc:
        print(f"  {exc}")

    print("\n== reactivation works ==")
    manager.activate("markdown")
    manager.activate("highlight")
    assert manager.registry.get("highlight").state is PluginState.ACTIVE
    assert len(manager.extensions.extensions("format")) == 0  # contributions happen on load
    print("  both active again; contributions are load-time, so the point stays empty")

    print("\n== cycle detection ==")
    cyclic = PluginManager([StaticSource([
        PluginDescriptor("a", Version(1), MarkdownPlugin, (Dependency.parse("b >=1"),)),
        PluginDescriptor("b", Version(1), MarkdownPlugin, (Dependency.parse("a >=1"),)),
    ])])
    cyclic.discover()
    try:
        cyclic.resolve()
        raise AssertionError("expected CircularDependencyError")
    except CircularDependencyError as exc:
        assert exc.cycle == ["a", "b", "a"], exc.cycle
        print(f"  CircularDependencyError: {exc}")

    print(f"\n  lifecycle events observed: {len(events)}")
    assert events[0] == "core->resolved", events[:1]
    print("\nall assertions passed")


if __name__ == "__main__":
    demo()

"""Extension 1 (SDE-1): capability-gated extension points via a new PluginSource + wrapper context.

What it adds
------------
A *capability* layer on top of the existing extension-point seam. Every plugin declares the
capabilities it needs ("format.write", "menu.write", "log"); the host decides which are
granted. A plugin that contributes to a point it was not granted gets a
CapabilityDeniedError at contribute() time rather than silently polluting the registry.

This drops into two seams the solution already provides and changes no core code:

  * PluginSource — `CapabilityManifestSource` parses the same manifest dicts as
    ManifestSource but also reads an optional "capabilities" list, keeping the grant table
    outside the plugin's own code.
  * PluginContext (Protocol) — `GuardedContext` is a structural implementation that wraps
    the HostContext the manager hands out. Because PluginContext is a Protocol, the wrapper
    is a drop-in; the manager never learns that it exists.

The wiring point is `CapabilityHost`, a thin composition over PluginManager that swaps the
per-plugin context before load/activate by populating the manager's context cache.

Client-contract delta
---------------------
  * Nothing existing changes. A manifest without "capabilities" behaves exactly as before
    (the host grants a default set), so old manifests keep working.
  * New error `CapabilityDeniedError` (subclass of PluginError) is raised from
    `context.contribute(...)` / `context.log(...)` when the capability is missing. Since the
    manager already wraps on_load/on_activate in try/except, a denied plugin lands in
    FAILED with an explanatory `record.error` — the existing isolation contract absorbs it.
  * New read API: `CapabilityHost.grants(plugin_id) -> tuple[str, ...]` and
    `CapabilityHost.denials() -> list[str]` (audit trail of refused calls, in order).
"""

from __future__ import annotations

from typing import Any, Callable, Sequence

from solution import (
    Contribution,
    Dependency,
    HostContext,
    Plugin,
    PluginContext,
    PluginDescriptor,
    PluginError,
    PluginManager,
    PluginRecord,
    PluginSource,
    PluginState,
    Version,
)


class CapabilityDeniedError(PluginError):
    """A plugin used a context method it was never granted."""


# Capabilities the host hands out when a manifest declares none. Chosen to be exactly the
# powers the pre-existing example plugins already used, so silence means "as before".
DEFAULT_CAPABILITIES: tuple[str, ...] = ("log", "read")


def _write_capability(point: str) -> str:
    return f"{point}.write"


class GuardedContext:
    """Structural PluginContext that checks a capability set before delegating.

    Composition, not inheritance: it holds the real context rather than subclassing
    HostContext, so it stays correct if HostContext gains fields.
    """

    def __init__(self, plugin_id: str, inner: PluginContext,
                 capabilities: Sequence[str], denials: list[str]) -> None:
        self._plugin_id = plugin_id
        self._inner = inner
        self._capabilities = frozenset(capabilities)
        self._denials = denials

    def _require(self, capability: str) -> None:
        if capability not in self._capabilities:
            self._denials.append(f"{self._plugin_id}:{capability}")
            raise CapabilityDeniedError(
                f"{self._plugin_id} lacks capability {capability!r}")

    def contribute(self, point: str, name: str, payload: Any) -> None:
        self._require(_write_capability(point))
        self._inner.contribute(point, name, payload)

    def extensions(self, point: str) -> list[Contribution]:
        self._require("read")
        return self._inner.extensions(point)

    def log(self, message: str) -> None:
        self._require("log")
        self._inner.log(message)


class CapabilityManifestSource(PluginSource):
    """ManifestSource plus a "capabilities" key. Discovery stays side-effect free: the
    capability list is metadata, read before any plugin code runs."""

    def __init__(self, manifests: Sequence[dict[str, Any]],
                 factories: dict[str, Callable[[], Plugin]]) -> None:
        self._manifests = list(manifests)
        self._factories = factories
        self.requested: dict[str, tuple[str, ...]] = {}

    def discover(self) -> list[PluginDescriptor]:
        found: list[PluginDescriptor] = []
        for manifest in self._manifests:
            plugin_id = manifest["id"]
            self.requested[plugin_id] = tuple(
                manifest.get("capabilities", DEFAULT_CAPABILITIES))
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


class CapabilityHost:
    """Composes a PluginManager with a capability grant table.

    The only integration point is `_context`: the manager caches one HostContext per plugin
    and reuses it, so seeding that cache with a GuardedContext is enough to police every
    later hook call. No manager code is modified.
    """

    def __init__(self, source: CapabilityManifestSource,
                 policy: Callable[[str, tuple[str, ...]], tuple[str, ...]] | None = None) -> None:
        self._source = source
        self._policy = policy or (lambda _pid, requested: requested)
        self.manager = PluginManager([source])
        self._grants: dict[str, tuple[str, ...]] = {}
        self.denials: list[str] = []

    def grants(self, plugin_id: str) -> tuple[str, ...]:
        return self._grants.get(plugin_id, ())

    def _install_contexts(self) -> None:
        for record in self.manager.registry:
            plugin_id = record.descriptor.plugin_id
            granted = self._policy(plugin_id, self._source.requested.get(plugin_id, ()))
            self._grants[plugin_id] = tuple(granted)
            inner = HostContext(plugin_id, self.manager.extensions, record, self.manager.log)
            # Seed the manager's per-plugin context cache with the guarded wrapper.
            self.manager._contexts[plugin_id] = GuardedContext(  # noqa: SLF001 - documented seam
                plugin_id, inner, granted, self.denials)

    def start_all(self) -> list[str]:
        self.manager.discover()
        self._install_contexts()
        order = self.manager.resolve()
        for plugin_id in order:
            self.manager.load(plugin_id)
        started: list[str] = []
        for plugin_id in order:
            if self.manager.registry.get(plugin_id).state is PluginState.LOADED:
                self.manager.activate(plugin_id)
                if self.manager.registry.get(plugin_id).state is PluginState.ACTIVE:
                    started.append(plugin_id)
        return started

    def record(self, plugin_id: str) -> PluginRecord:
        return self.manager.registry.get(plugin_id)


# ---------------------------------------------------------------------------
# Plugins for the demo
# ---------------------------------------------------------------------------


class KernelPlugin(Plugin):
    def on_load(self, context: PluginContext) -> None:
        context.log("kernel loaded")

    def describe(self) -> str:
        return "declares format and menu"


class FormatterPlugin(Plugin):
    def on_load(self, context: PluginContext) -> None:
        context.contribute("format", "upper", lambda text: text.upper())

    def on_activate(self, context: PluginContext) -> None:
        context.log(f"formatter sees {len(context.extensions('format'))} formats")

    def describe(self) -> str:
        return "adds an upper-case formatter"


class GreedyPlugin(Plugin):
    """Asks for menu.write it was never granted."""

    def on_load(self, context: PluginContext) -> None:
        context.contribute("menu", "Takeover", "evil.command")

    def describe(self) -> str:
        return "wants powers it does not have"


class QuietPlugin(Plugin):
    """Granted only 'read' — its log() call must be refused."""

    def on_load(self, context: PluginContext) -> None:
        context.log("should never appear")

    def describe(self) -> str:
        return "logs without the log capability"


MANIFESTS: list[dict[str, Any]] = [
    {"id": "kernel", "version": "1.0.0", "provides": ["format", "menu"],
     "capabilities": ["log", "read", "format.write", "menu.write"]},
    {"id": "formatter", "version": "1.0.0", "requires": ["kernel ^1.0"],
     "capabilities": ["log", "read", "format.write"]},
    {"id": "greedy", "version": "1.0.0", "requires": ["kernel ^1.0"],
     "capabilities": ["log", "read", "format.write"]},
    {"id": "quiet", "version": "1.0.0", "requires": ["kernel ^1.0"],
     "capabilities": ["read"]},
]

FACTORIES: dict[str, Callable[[], Plugin]] = {
    "kernel": KernelPlugin,
    "formatter": FormatterPlugin,
    "greedy": GreedyPlugin,
    "quiet": QuietPlugin,
}


def main() -> None:
    source = CapabilityManifestSource(MANIFESTS, FACTORIES)
    host = CapabilityHost(source)

    started = host.start_all()
    print(f"started: {started}")
    assert started == ["kernel", "formatter"], started

    assert host.record("greedy").state is PluginState.FAILED
    assert host.record("greedy").error == (
        "load failed: greedy lacks capability 'menu.write'"
    ), host.record("greedy").error
    print(f"greedy denied: {host.record('greedy').error}")

    assert host.record("quiet").state is PluginState.FAILED
    assert host.record("quiet").error == "load failed: quiet lacks capability 'log'"
    print(f"quiet denied:  {host.record('quiet').error}")

    assert host.denials == ["greedy:menu.write", "quiet:log"], host.denials

    formats = host.manager.extensions.extensions("format")
    assert [c.name for c in formats] == ["formatter:upper"], formats
    assert formats[0].payload("hi") == "HI"
    assert host.manager.extensions.extensions("menu") == []
    print(f"format point: {[c.name for c in formats]}; menu point stayed empty")

    assert host.manager.log == ["[kernel] kernel loaded", "[formatter] formatter sees 1 formats"], \
        host.manager.log
    print(f"log: {host.manager.log}")

    assert host.grants("quiet") == ("read",), host.grants("quiet")

    # A policy can narrow grants further without any plugin changing.
    strict = CapabilityHost(
        CapabilityManifestSource(MANIFESTS, FACTORIES),
        policy=lambda pid, requested: tuple(c for c in requested if c != "format.write"),
    )
    strict_started = strict.start_all()
    assert strict_started == ["kernel"], strict_started
    assert strict.record("formatter").error == (
        "load failed: formatter lacks capability 'format.write'"
    ), strict.record("formatter").error
    print(f"strict policy started only: {strict_started}")

    print("extension 1 ok")


if __name__ == "__main__":
    main()

"""Extension 3 (Staff): what the host actually promises about a misbehaving plugin.

What it adds
------------
`SupervisedHost`, a wrapper that installs three enforcement mechanisms around unmodified
plugins by rewriting descriptors (`dataclasses.replace` on the `factory` field — the seam
the solution already exposes):

  * `SealedContext` — a PluginContext (structural, Protocol-conforming) that hands out
    read-only views of other plugins' contributions and refuses every call once the plugin
    is quarantined (`RevokedContextError`).
  * `Supervisor` — quarantine state: which plugins are burned, why, and an ordered
    `violations` log the operator can read.
  * `HookRunner` strategy — `InlineRunner` (no isolation, honest default) and
    `WatchdogRunner` (runs a hook on a daemon thread and *abandons* it after a timeout).

The tension
-----------
The solution states its containment promise in a code comment: "a plugin's bug is not the
host's crash". That promise is true for exactly one failure mode — an exception raised on
the calling thread. Three other failure modes break it, and they cannot all be fixed
in-process:

  1. *A plugin keeps its context.* `HostContext` is a live object handed to plugin code.
     Nothing stops a plugin from stashing it and contributing from a callback long after
     the manager marked it FAILED, i.e. writing into host state the state machine believes
     it has withdrawn. `demo_holes()` below reproduces this against the base solution.
  2. *A plugin mutates what it was given to read.* `extensions()` copies the list but not
     the payloads, so any plugin can reach into another plugin's contributed dict.
  3. *A plugin does not return.* No in-process mechanism preempts a CPU loop or a blocking
     read. `threading` cannot kill a thread; `signal.setitimer` only fires on the main
     thread and only between bytecodes; `multiprocessing` is real isolation but changes the
     contract completely — payloads become picklable messages, so `context.contribute(
     "format", "markdown", lambda text: ...)` (the solution's own example) stops working.

Resolution
----------
Do not pretend. Narrow the promise to what is enforceable and say the rest out loud, in
code, as `ISOLATION_CONTRACT`:

  PROMISED: (a) a raising hook never propagates past the manager; (b) a quarantined plugin
  cannot touch host state again, from any thread, at any later time; (c) a plugin cannot
  mutate host-frozen views of another plugin's contributions; (d) a hung hook does not wedge
  the host — the *host thread* is released and the plugin is quarantined.
  NOT PROMISED: (e) the hung plugin stops running; the thread is abandoned, and the process
  leaks it until exit. (f) resource limits — memory, file descriptors, `sys.exit`, or a
  segfaulting C extension. (g) immutability of payload objects a plugin published as
  arbitrary mutable objects: publishing a live object is the publisher's choice, and the
  host only freezes containers it recognises.

(d)+(e) is the uncomfortable half. Abandoning a thread is unpleasant — but the alternative
is a host that stops serving because one plugin blocked, and pretending `timeout=` means
"cancelled" is worse than saying "abandoned". Anything stronger than (d) requires the
out-of-process runner, which is why isolation is a `HookRunner` strategy and not an `if`
inside the manager: `SubprocessRunner` is a fourth implementation, not a rewrite.

Client-contract delta
---------------------
  * Plugins are unchanged; supervision is applied by the host to descriptors.
  * `context.extensions(point)` now returns Contributions whose dict/list/set payloads are
    read-only views. A plugin that mutated another plugin's payload used to succeed; it now
    raises TypeError. This is a deliberate breaking change, scoped to a misuse.
  * New errors under `IsolationError(PluginError)`: `RevokedContextError`, `QuarantinedError`,
    `HookTimeoutError` — all reach the manager through the hook it already wraps, so a
    supervised failure lands in FAILED like any other.
  * New host APIs: `SupervisedHost.violations`, `.quarantined()`, `WatchdogRunner.abandoned`.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import replace
from types import MappingProxyType
from typing import Any, Callable, Sequence

from solution import (
    Contribution,
    Dependency,
    Plugin,
    PluginContext,
    PluginDescriptor,
    PluginError,
    PluginManager,
    PluginState,
    StaticSource,
    Version,
)

ISOLATION_CONTRACT: dict[str, tuple[str, ...]] = {
    "promised": (
        "a raising hook is contained and the plugin marked FAILED",
        "a quarantined plugin cannot mutate host state again, from any thread",
        "host-frozen views of contributions cannot be mutated by a reader",
        "a hung hook releases the host thread and quarantines the plugin",
    ),
    "not_promised": (
        "termination of a hung plugin: its thread is abandoned, not killed",
        "resource limits: memory, file descriptors, sys.exit, native crashes",
        "immutability of arbitrary mutable objects a plugin chose to publish",
    ),
}


class IsolationError(PluginError):
    """Base for supervision failures."""


class RevokedContextError(IsolationError):
    """A plugin used its context after being quarantined."""


class QuarantinedError(IsolationError):
    """A lifecycle hook was invoked on an already-quarantined plugin."""


class HookTimeoutError(IsolationError):
    """A hook did not return within its budget. The thread was abandoned."""


# ---------------------------------------------------------------------------
# Sealing: read-only views over host-owned data
# ---------------------------------------------------------------------------


def seal(value: Any) -> Any:
    """Freeze the container types the host recognises. Anything else passes through —
    see not_promised (g); this is a guard rail, not a sandbox."""
    if isinstance(value, dict):
        return MappingProxyType({k: seal(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(seal(v) for v in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(seal(v) for v in value)
    return value


class SealedContext:
    """PluginContext that seals reads and dies on revocation.

    One per plugin, created once and reused, so a stashed reference is the *same* object
    the supervisor later revokes — revocation that a plugin can dodge by holding an older
    handle is not revocation.
    """

    def __init__(self, plugin_id: str, inner: PluginContext, supervisor: "Supervisor") -> None:
        self._plugin_id = plugin_id
        self._inner = inner
        self._supervisor = supervisor

    def _check(self, operation: str) -> None:
        reason = self._supervisor.quarantine_reason(self._plugin_id)
        if reason is not None:
            self._supervisor.record(f"{self._plugin_id}: {operation} after quarantine")
            raise RevokedContextError(
                f"{self._plugin_id} context revoked ({reason}); {operation} refused")

    def contribute(self, point: str, name: str, payload: Any) -> None:
        self._check("contribute")
        self._inner.contribute(point, name, payload)

    def extensions(self, point: str) -> list[Contribution]:
        self._check("extensions")
        return [Contribution(c.point, c.name, seal(c.payload))
                for c in self._inner.extensions(point)]

    def log(self, message: str) -> None:
        self._check("log")
        self._inner.log(message)


# ---------------------------------------------------------------------------
# Hook runners (Strategy) — the isolation seam
# ---------------------------------------------------------------------------


class HookRunner(ABC):
    """How a plugin hook is invoked. Swapping this is how isolation strength changes."""

    @abstractmethod
    def run(self, plugin_id: str, hook: str, call: Callable[[], None]) -> None: ...


class InlineRunner(HookRunner):
    """Direct call. Zero isolation beyond the manager's try/except — the honest default."""

    def run(self, plugin_id: str, hook: str, call: Callable[[], None]) -> None:
        call()


class WatchdogRunner(HookRunner):
    """Runs the hook on a daemon thread and stops waiting after `timeout`.

    The thread is *abandoned*, not cancelled: Python has no safe way to kill a thread, and
    an unsafe one (`PyThreadState_SetAsyncExc`) cannot interrupt a blocking syscall anyway.
    Every abandonment is recorded so the operator sees the leak instead of guessing at it.
    """

    def __init__(self, timeout: float = 0.05) -> None:
        self.timeout = timeout
        self.abandoned: list[str] = []
        self.threads: list[threading.Thread] = []

    def run(self, plugin_id: str, hook: str, call: Callable[[], None]) -> None:
        box: list[BaseException] = []

        def target() -> None:
            try:
                call()
            except BaseException as exc:  # ferried back to the host thread
                box.append(exc)

        thread = threading.Thread(target=target, name=f"plugin-{plugin_id}-{hook}",
                                  daemon=True)
        self.threads.append(thread)
        thread.start()
        thread.join(self.timeout)
        if thread.is_alive():
            self.abandoned.append(f"{plugin_id}:{hook}")
            raise HookTimeoutError(
                f"{plugin_id}.{hook} exceeded {self.timeout}s; thread abandoned "
                f"(still running)")
        if box:
            raise box[0]


# ---------------------------------------------------------------------------
# Supervisor and the descriptor rewrite
# ---------------------------------------------------------------------------


class Supervisor:
    """Quarantine state plus the per-plugin sealed contexts."""

    def __init__(self, runner: HookRunner) -> None:
        self.runner = runner
        self.violations: list[str] = []
        self.instances: dict[str, Plugin] = {}
        self._quarantine: dict[str, str] = {}
        self._contexts: dict[str, SealedContext] = {}

    def record(self, message: str) -> None:
        self.violations.append(message)

    def quarantine(self, plugin_id: str, reason: str) -> None:
        self._quarantine.setdefault(plugin_id, reason)

    def quarantine_reason(self, plugin_id: str) -> str | None:
        return self._quarantine.get(plugin_id)

    def quarantined(self) -> dict[str, str]:
        return dict(self._quarantine)

    def context_for(self, plugin_id: str, inner: PluginContext) -> SealedContext:
        if plugin_id not in self._contexts:
            self._contexts[plugin_id] = SealedContext(plugin_id, inner, self)
        return self._contexts[plugin_id]


class SupervisedPlugin(Plugin):
    """Decorator over a plugin instance. The manager cannot tell the difference: it calls
    the same four hooks, and `describe()` still answers for the real plugin."""

    def __init__(self, plugin_id: str, inner: Plugin, supervisor: Supervisor) -> None:
        self._plugin_id = plugin_id
        self._inner = inner
        self._supervisor = supervisor

    def _invoke(self, hook: str, context: PluginContext) -> None:
        reason = self._supervisor.quarantine_reason(self._plugin_id)
        if reason is not None:
            raise QuarantinedError(f"{self._plugin_id} is quarantined ({reason})")
        sealed = self._supervisor.context_for(self._plugin_id, context)
        method = getattr(self._inner, hook)
        try:
            self._supervisor.runner.run(self._plugin_id, hook, lambda: method(sealed))
        except BaseException as exc:
            self._supervisor.quarantine(self._plugin_id, f"{type(exc).__name__} in {hook}")
            self._supervisor.record(f"{self._plugin_id}: {hook} raised {type(exc).__name__}")
            raise

    def on_load(self, context: PluginContext) -> None:
        self._invoke("on_load", context)

    def on_activate(self, context: PluginContext) -> None:
        self._invoke("on_activate", context)

    def on_deactivate(self, context: PluginContext) -> None:
        self._invoke("on_deactivate", context)

    def describe(self) -> str:
        return self._inner.describe()


def supervise(descriptor: PluginDescriptor, supervisor: Supervisor) -> PluginDescriptor:
    """Rewrite a descriptor so its factory yields a supervised instance. Metadata —
    id, version, deps, provides — is untouched, so resolution is unaffected."""
    original = descriptor.factory
    plugin_id = descriptor.plugin_id

    def factory() -> Plugin:
        inner = original()
        supervisor.instances[plugin_id] = inner
        return SupervisedPlugin(plugin_id, inner, supervisor)

    return replace(descriptor, factory=factory)


class SupervisedHost:
    """PluginManager + Supervisor. Composition: the manager is untouched and still owns the
    state machine; the supervisor owns the containment story."""

    def __init__(self, descriptors: Sequence[PluginDescriptor],
                 runner: HookRunner | None = None) -> None:
        self.supervisor = Supervisor(runner or InlineRunner())
        supervised = [supervise(d, self.supervisor) for d in descriptors]
        self.manager = PluginManager([StaticSource(supervised)])

    @property
    def violations(self) -> list[str]:
        return self.supervisor.violations

    def quarantined(self) -> dict[str, str]:
        return self.supervisor.quarantined()

    def start_all(self) -> list[str]:
        started = self.manager.start_all()
        # Quarantined plugins keep nothing: withdraw whatever they contributed before
        # misbehaving. The manager only withdraws on deactivate, which FAILED never reaches.
        for plugin_id in self.supervisor.quarantined():
            record = self.manager.registry.get(plugin_id)
            self.manager.extensions.withdraw(plugin_id, record.contributed)
            record.contributed.clear()
        return started

    def state(self, plugin_id: str) -> PluginState:
        return self.manager.registry.get(plugin_id).state

    def error(self, plugin_id: str) -> str | None:
        return self.manager.registry.get(plugin_id).error


# ---------------------------------------------------------------------------
# Misbehaving plugins
# ---------------------------------------------------------------------------


class HostPlugin(Plugin):
    def describe(self) -> str:
        return "declares config and format"


class PublisherPlugin(Plugin):
    """Publishes a mutable dict — the realistic case, and the one that bites."""

    def on_load(self, context: PluginContext) -> None:
        context.contribute("config", "defaults", {"theme": "light", "tabs": [2, 4]})

    def describe(self) -> str:
        return "publishes default config"


class MutatorPlugin(Plugin):
    """Reads the config point and edits it in place."""

    def on_activate(self, context: PluginContext) -> None:
        payload = context.extensions("config")[0].payload
        payload["theme"] = "dark"

    def describe(self) -> str:
        return "mutates what it was given to read"


class StasherPlugin(Plugin):
    """Keeps its context, then fails. The stashed handle is the interesting part."""

    def __init__(self) -> None:
        self.stashed: PluginContext | None = None

    def on_load(self, context: PluginContext) -> None:
        self.stashed = context
        context.contribute("format", "loud", str.upper)

    def on_activate(self, context: PluginContext) -> None:
        raise RuntimeError("upstream service unreachable")

    def later(self) -> None:
        """Simulates the callback/timer/thread the plugin registered before failing."""
        assert self.stashed is not None
        self.stashed.contribute("format", "sneaky", str.lower)

    def describe(self) -> str:
        return "uses its context after failing"


class HangingPlugin(Plugin):
    """Blocks until someone else releases it. Stands in for an infinite loop or a socket
    read with no timeout — from the host's side they are indistinguishable."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.finished = False
        self.late_error: str | None = None

    def on_activate(self, context: PluginContext) -> None:
        self.release.wait()
        self.finished = True
        try:
            context.contribute("format", "late", str.title)
        except PluginError as exc:
            self.late_error = f"{type(exc).__name__}: {exc}"

    def describe(self) -> str:
        return "never returns"


def _descriptors(entries: Sequence[tuple[str, Callable[[], Plugin]]]) -> list[PluginDescriptor]:
    host = PluginDescriptor("host", Version(1), HostPlugin, provides=("config", "format"))
    return [host] + [
        PluginDescriptor(pid, Version(1), factory,
                         dependencies=(Dependency.parse("host ^1.0"),))
        for pid, factory in entries
    ]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo_holes() -> tuple[str, str]:
    """Reproduce failure modes 1 and 2 against the *unmodified* solution."""
    stasher = StasherPlugin()
    descriptors = _descriptors([
        ("publisher", PublisherPlugin),
        ("mutator", MutatorPlugin),
        ("stasher", lambda: stasher),
    ])
    manager = PluginManager([StaticSource(descriptors)])
    manager.start_all()

    # Hole 2: the mutator rewrote another plugin's published config, and succeeded.
    assert manager.registry.get("mutator").state is PluginState.ACTIVE
    theme = manager.extensions.extensions("config")[0].payload["theme"]

    # Hole 1: the stasher failed on activate, yet its stashed context still works.
    assert manager.registry.get("stasher").state is PluginState.FAILED
    stasher.later()
    names = [c.name for c in manager.extensions.extensions("format")]
    return theme, ",".join(names)


def demo_supervised() -> None:
    stasher = StasherPlugin()
    descriptors = _descriptors([
        ("publisher", PublisherPlugin),
        ("mutator", MutatorPlugin),
        ("stasher", lambda: stasher),
    ])
    host = SupervisedHost(descriptors)
    started = host.start_all()
    print(f"  started: {started}")
    assert started == ["host", "publisher"], started

    # Failure mode 2 is now an error, and the config is untouched.
    assert host.state("mutator") is PluginState.FAILED
    assert host.error("mutator") == (
        "activate failed: 'mappingproxy' object does not support item assignment"
    ), host.error("mutator")
    print(f"  mutator: {host.error('mutator')}")
    assert host.manager.extensions.extensions("config")[0].payload == {
        "theme": "light", "tabs": [2, 4]}

    # Failure mode 1: the stashed context is dead, and its contribution was withdrawn.
    assert host.state("stasher") is PluginState.FAILED
    assert host.manager.extensions.extensions("format") == []
    try:
        stasher.later()
        raise AssertionError("expected RevokedContextError")
    except RevokedContextError as exc:
        print(f"  stasher: {exc}")
        assert str(exc) == ("stasher context revoked (RuntimeError in on_activate); "
                            "contribute refused"), str(exc)
    assert host.manager.extensions.extensions("format") == []

    assert host.quarantined() == {
        "mutator": "TypeError in on_activate",
        "stasher": "RuntimeError in on_activate",
    }, host.quarantined()
    assert host.violations == [
        "mutator: on_activate raised TypeError",
        "stasher: on_activate raised RuntimeError",
        "stasher: contribute after quarantine",
    ], host.violations
    print(f"  violations: {host.violations}")


def demo_hang() -> None:
    hanging = HangingPlugin()
    descriptors = _descriptors([("hang", lambda: hanging), ("publisher", PublisherPlugin)])
    runner = WatchdogRunner(timeout=0.05)
    host = SupervisedHost(descriptors, runner=runner)

    started = host.start_all()
    print(f"  started despite the hang: {started}")
    assert started == ["host", "publisher"], started
    assert host.state("hang") is PluginState.FAILED
    assert host.error("hang") == (
        "activate failed: hang.on_activate exceeded 0.05s; thread abandoned (still running)"
    ), host.error("hang")
    assert runner.abandoned == ["hang:on_activate"], runner.abandoned
    print(f"  {host.error('hang')}")

    # NOT PROMISED (e): the plugin is still running. Prove it by letting it finish.
    assert hanging.finished is False
    hanging.release.set()
    for thread in runner.threads:
        thread.join(timeout=2.0)
    assert hanging.finished is True, "the abandoned thread kept running — as documented"
    # PROMISED (b): running is not the same as being able to touch host state.
    assert hanging.late_error == (
        "RevokedContextError: hang context revoked (HookTimeoutError in on_activate); "
        "contribute refused"), hanging.late_error
    print(f"  the abandoned thread resumed and was refused: {hanging.late_error}")
    assert host.manager.extensions.extensions("format") == []


def main() -> None:
    print("== the holes in the base contract ==")
    theme, names = demo_holes()
    assert theme == "dark", theme
    assert names == "stasher:loud,stasher:sneaky", names
    print(f"  mutator rewrote another plugin's config: theme={theme!r}")
    print(f"  FAILED stasher still contributed:        {names}")

    print("\n== supervised: revocation and sealing ==")
    demo_supervised()

    print("\n== supervised: a hook that never returns ==")
    demo_hang()

    print("\n== the promise, stated ==")
    for line in ISOLATION_CONTRACT["promised"]:
        print(f"  promised:     {line}")
    for line in ISOLATION_CONTRACT["not_promised"]:
        print(f"  NOT promised: {line}")
    assert len(ISOLATION_CONTRACT["promised"]) == 4
    assert len(ISOLATION_CONTRACT["not_promised"]) == 3

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

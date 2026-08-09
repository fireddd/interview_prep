# Plugin Architecture

> Let third-party code extend a host application at declared seams, with declared dependencies,
> version constraints and a lifecycle the host controls.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/plugin-architecture)

## Problem


An IDE, a browser, a CI server and a package manager all face the same design question: how do you
let code you did not write run inside your process without either (a) giving it the keys to
everything or (b) rewriting the host every time someone wants a new feature. The answer has four
parts — discovery, a registry, extension points, and a lifecycle — and candidates almost always
build the second and forget the other three.

Discovery is where descriptors come from: a directory of manifests, Python entry points, a
database, a hard-coded list in tests. The important design property is that discovery must not
execute plugin code. If you have to import a module to find out what version it is and what it
depends on, then a plugin with a bad import has already crashed your startup before you could mark
it broken.

The lifecycle is where the interesting constraints live. Plugins depend on each other, so start
order is a topological sort, not registration order. Loading and activating are two different
things: load is "register what you contribute", activate is "start doing work", and separating
them is what lets a plugin contribute to an extension point that a plugin loading after it will
read. Deactivation runs in reverse and must refuse to strand a dependent. And every one of these
steps involves running foreign code, so every one needs to fail without taking the host down —
"one broken plugin marks itself failed and the application starts anyway" is the requirement that
shapes the error handling throughout.

## Requirements


### Functional

1. Discover plugin descriptors from pluggable sources without executing plugin code.
2. Declare per-plugin metadata: id, semantic version, dependencies with version constraints, and
   the extension points it provides.
3. Validate dependencies, supporting `>=`, `<=`, `>`, `<`, `==` and caret ranges, plus optional
   dependencies.
4. Compute a deterministic start order by topological sort, detecting cycles.
5. Drive each plugin through discovered, resolved, loaded, active and failed, rejecting illegal
   transitions.
6. Let plugins contribute named items to declared extension points and read other plugins'
   contributions.
7. Deactivate in reverse dependency order, withdrawing that plugin's contributions, and refuse to
   deactivate a plugin with active dependents unless the caller asks to cascade.
8. Isolate failures: a plugin that raises during load or activate is marked failed with a reason
   and the rest of the system continues.
9. Notify listeners of every state transition.

### Non-functional

Start order must be reproducible run to run — a topological sort with an arbitrary tie-break makes
startup bugs unreproducible, so ties break on plugin id. Resolution is done once at startup, so it
may be O(V + E) without concern. The plugin-facing surface must be narrow: plugins receive a
context, not the manager, so the host can evolve its internals. State transitions are validated in
exactly one place so that no code path can invent a new edge.

### Out of scope

No sandboxing, permission model or resource limits — a plugin here runs with full host privileges,
which is a deliberate narrowing to state out loud. No dynamic reloading of changed code, no
hot-swapping a plugin's version at runtime, no dependency *solving* (choosing among multiple
available versions), no distribution, download or signature verification. Thread safety of the
manager is discussed but not implemented; startup is assumed single-threaded.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two contracts here, and keeping them apart is most of the design. The **host** drives
`PluginManager`. A **plugin** sees only `PluginContext` — never the manager — because every
manager method a plugin touches becomes public API the host can never refactor.

### `PluginManager.discover() -> list[str]`
- **Guarantees no plugin code executes.** Descriptors come from the sources as metadata, so a
  plugin with a broken import can still be named, versioned and reported. If discovery had to
  import to read a version, one syntax error would crash startup before anything could say which
  plugin caused it.

### `PluginManager.resolve() -> list[str]`
- **Guarantees a deterministic start order** — the topological sort breaks ties on plugin id, so
  the same input yields the same order on every run. A start-order bug that reproduces one run in
  five is not debuggable.
- **Guarantees** a plugin whose dependency is missing or version-incompatible is marked `FAILED`
  and **excluded from the returned order**, so it can never subsequently be started.
- **Raises** `CircularDependencyError` naming the stuck set, not merely reporting that a cycle
  exists.
- Constraints understood: `>=`, `<=`, `>`, `<`, `==` and caret ranges. `optional` dependencies do
  not fail resolution when absent.

### `PluginManager.load(plugin_id)` then `activate(plugin_id)`
Two phases, deliberately not one `start()`.
- **Guarantees** every plugin has registered its contributions during **load** before any plugin
  reads them during **activate**. That ordering is the host's promise and it removes the whole
  class of "had my dependency contributed yet" bug.
- **Guarantees** a plugin raising in `on_load` or `on_activate` is marked `FAILED` with a readable
  reason and the exception does not propagate. The host starts anyway — a policy choice that is
  right for an editor and wrong for a payment processor, and worth making a flag.
- **Raises** `IllegalStateTransitionError` for activating something that is not `LOADED`, or whose
  non-optional dependency is not yet `ACTIVE`.
- **Not clean on a failed activate.** Contributions registered during load are *not* withdrawn, so
  a plugin that fails halfway through activation leaks them. Stated because it is real, not
  because it is acceptable.

### `PluginManager.deactivate(plugin_id, cascade=False)`
- **Raises** `DependentsActiveError` listing exactly which active plugins still need it, when
  `cascade` is false. Deliberate: silent cascading means clicking "disable" on one plugin turns off
  four, which users experience as a bug. Making the caller ask lets a UI show the list first.
- With `cascade=True`, **guarantees** dependents are deactivated first, in reverse dependency
  order.
- **Guarantees** the plugin's contributions are withdrawn wholesale. The record survives — the
  plugin returns to `LOADED` and can be reactivated — but its contributions do not.

### `PluginManager.start_all() -> list[str]`
- Discover, resolve, load, activate, in that order. **Guarantees** the returned list contains only
  the ids that actually reached `ACTIVE`, so the difference between it and `status()` is your
  failure report.

### `PluginContext` — the plugin-facing surface
- `contribute(point, name, payload)` **raises** `ExtensionPointError` if the point was never
  declared. A typo becomes an immediate error instead of a contribution nobody ever reads.
- **Guarantees** contributions are attributed to the contributing plugin automatically, which is
  what makes wholesale withdrawal on deactivate possible at all.
- `extensions(point)` returns a **snapshot copy**. Do not check-then-act on it: a contribution can
  be withdrawn between your read and your use, and holding another plugin's payload across its
  deactivation leaves you with a live reference to a dead object. Look items up by name each time.
- **Guarantees nothing about isolation.** A plugin runs with full host privileges; declared
  dependencies are documentation, not enforcement, and nothing stops a plugin monkey-patching the
  host.

### Read-only views
`status()` renders id, version, state and failure reason per plugin, sorted by id;
`subscribe(listener)` delivers every state transition to an observer; `dependents_of(id)` answers
the reverse-dependency question.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```

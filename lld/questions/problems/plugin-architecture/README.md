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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Version` | Comparable semantic version triple |
| `VersionConstraint` | One comparator plus a version, including caret ranges |
| `Dependency` | A required plugin id, its constraint, and whether it is optional |
| `Contribution` | One named item a plugin adds to one extension point |
| `PluginDescriptor` | Immutable metadata known before any plugin code runs |
| `PluginState` | Closed set of lifecycle states |
| `PluginContext` | Protocol for the narrow surface a plugin may touch |
| `Plugin` | Abstract base with load/activate/deactivate hooks and `describe` |
| `ExtensionRegistry` | Declared extension points and the contributions landing in them |
| `PluginRecord` | The manager's mutable view of one plugin: state, instance, error |
| `PluginRegistry` | Records by id; answers dependency and dependent queries |
| `PluginSource` | Strategy interface for discovery |
| `StaticSource` | Discovery from a supplied list of descriptors |
| `ManifestSource` | Discovery from manifest dictionaries plus a factory table |
| `HostContext` | Concrete per-plugin context, making contributions attributable |
| `PluginManager` | Discovery, resolution, topological ordering and the state machine |
| `CorePlugin`, `MarkdownPlugin`, `SyntaxHighlightPlugin` | Working example plugins |
| `BrokenPlugin`, `TypoPlugin` | Plugins that fail on purpose, to exercise isolation |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — import a directory and start everything

Walk `plugins/`, import each module, collect anything with a `start()`, call them in the order the
directory yielded. Ten lines, and adding a feature genuinely is dropping in a file.

**What breaks.** Discovery *is* execution. One plugin with a typo in an import raises during the
walk and the host never starts — you cannot even name the culprit, because you crashed learning its
name. And directory order is not dependency order: the syntax highlighter starts before the
markdown plugin has registered its `format`, and dies on a missing key one run in three.

### V2 — descriptors first, topological order

`PluginDescriptor` carries id, `Version`, and `Dependency` list as data known before any plugin
code runs, so "declares a dependency we cannot satisfy" is a clean startup message rather than an
import traceback. Start order is a topological sort with the ready set sorted by id, because a
non-deterministic order produces bugs that reproduce one run in five.

**What breaks.** A single `start()` still conflates two different things. The highlighter does not
*depend* on markdown, so no ordering rule puts them in sequence, yet it wants to read markdown's
contribution. And a plugin that raises inside `start()` still ends the loop for everyone after it.

### V3 — load, then activate, and failures stay local

`on_load` registers contributions; `on_activate` starts doing work. Every plugin has contributed
before any plugin reads, which deletes the whole ordering-bug class. A plugin that raises is marked
`FAILED` with a reason and the application opens anyway.

**What breaks.** Containment of state, not of exceptions. Plugins hold the manager, so one can flip
another's state or read its record. Contributions are anonymous, so deactivating a plugin cannot
withdraw what it added. And deactivating `core` silently strands the four plugins built on it.

### V4 — a narrow context per plugin, a lifecycle the host owns

`HostContext` implements the `PluginContext` protocol and is scoped to one plugin, so every
contribution is attributable and withdrawn wholesale on deactivate. The `_LEGAL` table is the only
place a transition can be invented. Deactivation runs in reverse dependency order and refuses to
strand an active dependent unless the caller passes `cascade=True` — silent cascading is what users
experience as a bug.

**What this costs.** The version lives in the manifest *and* possibly in the code, and they drift
unless a build step generates one from the other. FAILED-and-continue is right for an editor and
wrong for a host whose plugins are payment processors — that should be a policy flag. And none of
this is a sandbox: a plugin runs with full host privileges, so the isolation protects against
accidents, never against malice.

## Design patterns

**Registry, twice.** `PluginRegistry` maps ids to records and answers "who depends on this";
`ExtensionRegistry` maps extension points to contributions. Keeping them separate matters because
they have different lifetimes — a plugin's record survives deactivation, its contributions do not.

**Strategy.** `PluginSource` has two implementations, and the manager consumes a list of them.
Adding entry-point discovery or a remote catalogue means one new class, and the manager's code
does not mention where plugins come from.

**State machine.** `PluginState` plus the `_LEGAL` transition table in `PluginManager` means every
transition passes one check. Illegal moves — activating something that failed, loading something
twice — raise `IllegalStateTransitionError` instead of leaving a half-initialised plugin behind.

**Template Method.** `Plugin` defines `on_load`, `on_activate` and `on_deactivate` as no-op hooks
the manager calls in a fixed order. A plugin that only contributes a renderer overrides one
method. The ordering guarantee — dependencies are loaded before you load, active before you
activate — is the host's contract, and it is expressible only because the host owns the call
sequence.

**Observer.** `PluginManager.subscribe` takes lifecycle listeners that see every transition. This
is how a UI shows a plugin list live, and how a diagnostic tool records a startup timeline,
without either of them being wired into the manager.

**Facade with a narrowed interface.** `HostContext` implements the `PluginContext` protocol and is
scoped to a single plugin, so a contribution is automatically namespaced by plugin id and can be
withdrawn wholesale on deactivate. Passing the `PluginManager` itself would let a plugin mutate
another plugin's state and would freeze the host's internals as public API forever.

## Key decisions and trade-offs

I chose descriptor-first discovery — manifest metadata separate from the implementation, with the
factory looked up rather than imported — over asking each module to introspect itself. It means
resolution can run on a set of plugins none of whose code has executed, which is what allows "this
plugin declares a dependency we cannot satisfy" to be a clean startup message instead of an import
error stack. The cost is duplication: the version appears in the manifest and possibly in the
code, and they can drift. I would generate one from the other in a build step rather than give up
the property.

I chose to split load from activate rather than having a single `start()`. Two phases mean every
plugin has registered its contributions before any plugin reads them, which removes an entire
class of ordering bug — the demo's highlighter reads the format point during activate and sees
markdown's contribution. The cost is that plugin authors must understand which phase they are in,
and the most common plugin bug is doing work in `on_load` that assumes a dependency is running.

I chose to mark a failing plugin `FAILED` and continue, rather than aborting startup. For an
editor or a CI server this is obviously right: one bad extension should not prevent the
application from opening. For a system where plugins implement required functionality — payment
processors, say — the opposite is right, and I would make it a policy flag on the manager rather
than hard-code either.

I chose caret ranges as the default expressive constraint over exact pinning. Pinning makes the
dependency graph unsatisfiable the moment two plugins want different patch versions of the same
host API; caret encodes the actual contract, which is that a major version bump is where breakage
is allowed. This only works if the host is disciplined about semver, and if it is not, pinning is
the honest response.

I chose to refuse deactivation when active dependents exist, with an explicit `cascade=True`
opt-in, rather than always cascading. Silent cascading means clicking "disable" on one plugin
turns off four, which users experience as a bug. Making the caller ask means the UI can show a
confirmation listing exactly what else will stop.

I chose a deterministic tie-break in the topological sort — the ready set is sorted by id — over
whatever order the dictionary yields. Non-deterministic start order produces bugs that reproduce
one run in five, and the fix costs one `sorted()`.

## Concurrency and failure modes

Startup is single-threaded here and the manager holds no locks, which is the right default:
discovery, resolution and activation happen once, in order, before the application serves traffic.
The moment plugins can be enabled and disabled at runtime — which is the whole point of a plugin
system in a long-running host — that changes. The contended state is `ExtensionRegistry`, because
a request thread iterating `extensions("format")` while an admin thread deactivates a plugin will
see the list mutate under it. `extensions()` already returns a copy, which makes the read safe;
`withdraw` mutating the underlying list in place still needs a lock, and copy-on-write publication
of the whole contribution list would let readers stay lock-free.

Failure isolation is explicit at three points. A dependency that is missing or version-incompatible
fails the plugin at resolve time with a typed error recorded on the record, and the plugin is
excluded from the topological order — so it can never be started. An exception in `on_load` or
`on_activate` is caught, recorded, and transitions the plugin to `FAILED` — the demo's
`BrokenPlugin` raises on load and `TypoPlugin` contributes to a misspelled point, and both are
isolated with readable reasons. A cycle among dependencies raises `CircularDependencyError` naming
the stuck set.

What still breaks. A plugin that fails during `on_activate` may already have registered
contributions in `on_load` and started a thread; the manager withdraws contributions only on
deactivate, so a failed activation can leak. The honest fix is to run the same withdrawal path on
activation failure. A plugin that blocks in `on_activate` blocks startup entirely, since there is
no timeout. A plugin that keeps a reference to another plugin's object across a deactivate holds a
dead object — this is why real systems hand out service references through the registry and
invalidate them, rather than letting plugins pass each other bare objects. And nothing stops a
plugin from monkey-patching the host; without a sandbox, dependency declarations are documentation,
not enforcement.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two plugins that depend on each other, and one plugin that raises inside
> `on_load`. The cycle must surface at resolve time as a named set rather than a stack overflow or
> a plugin quietly never starting; the raising plugin must mark itself `FAILED` and let the other
> six start anyway.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Plugins are described by metadata and driven through a lifecycle the host owns, rather than
  registering themselves as a side effect of being imported.
- Extension points are named, and contributions land in a registry instead of on the host object.

### Senior — expected
- Start order is a topological sort with a deterministic tie-break, not registration order.
- Load and activate are separate phases, so every contribution exists before anything reads one.
- Every call into plugin code is wrapped: one plugin's exception marks that plugin failed with a
  reason and touches nothing else.
- Deactivation withdraws that plugin's contributions and refuses to strand active dependents
  unless the caller explicitly opts into cascading.

### Staff — differentiators
- Insists discovery must not execute plugin code, and can explain the consequence: importing to
  read a version means a syntax error kills startup before you can name the culprit.
- Says that handing a plugin the manager freezes the host's internals as public API forever, and
  hands out a narrowed, per-plugin context instead.
- States what the design does *not* provide — no sandbox, no resource limits, no timeout on
  `on_activate` — rather than implying an isolation guarantee it cannot make.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Discovering by importing. It feels simplest and it means a plugin with a syntax error takes down
the host before the plugin system can report which plugin it was.

Starting in registration order. It works with two plugins and breaks the first time someone adds a
dependency, usually in production, usually with an error message about a `None` attribute.

Collapsing load and activate. Then whether a plugin can see another's contribution depends on
start order, and every plugin defensively re-checks the extension point in a timer.

Letting a plugin hold the manager. Every internal method of the manager becomes public API the day
a plugin calls it, and the host can never refactor.

Deactivating without withdrawing contributions. The plugin stops, and its menu items are still
there, invoking a dead object. The `contributed` list on `PluginRecord` exists exactly so that
withdrawal is complete and automatic.

Treating extension point names as free-form strings with no declaration. A typo becomes a
contribution nobody ever reads, and the plugin author spends an afternoon on it. Requiring a point
to be declared before it can be contributed to turns that into an immediate error, which the demo
shows.

Letting one plugin's exception propagate out of the manager. Every call into foreign code needs a
`try` around it, and the reason needs to be stored somewhere a user can see.

## Follow-up questions

1. **How would you support hot reload?** Deactivate the plugin (cascading to dependents), drop the
   instance and its module, re-discover the descriptor, and re-run load and activate. The hard
   part is not the lifecycle but the references other plugins captured; a service-registry
   indirection, where you look up by name each time, is what makes reload survivable.
2. **How would you sandbox a plugin?** Process isolation with an IPC boundary is the only answer
   that actually works in Python; in-process schemes based on restricted globals have all been
   broken. The lifecycle and descriptor model survive unchanged — `factory()` returns a proxy to
   an out-of-process plugin.
3. **What if two plugins contribute conflicting items to the same point?** Add a priority to
   `Contribution` and let the point declare whether it is single-valued (highest priority wins,
   log the shadowed one) or multi-valued (all run). Silently taking the first is the bug.
4. **How do you handle a plugin that needs a newer host than you are running?** Model the host as a
   plugin with an id and version — it already is, in the demo, as `core` — so host compatibility
   uses the same constraint machinery rather than a special case.
5. **How would you support optional dependencies properly?** `Dependency.optional` exists and is
   honoured during resolution; the missing half is telling the plugin at activate time whether the
   optional dependency is present, which belongs on `PluginContext` as a `has(plugin_id)` query.
6. **How would you make startup faster with many plugins?** Lazy activation: load everything (cheap,
   metadata only) but activate a plugin the first time one of its contributions is actually
   invoked. That turns `Contribution.payload` into a thunk and the extension registry into the
   trigger point.
7. **What does resolution look like when multiple versions of a plugin are available?** It becomes
   a real solver — pick an assignment satisfying all constraints, backtracking on conflict. That
   is a genuinely different problem (SAT-ish) and is why this design assumes one version per id.
8. **How would you test a plugin in isolation?** `StaticSource` plus a `PluginManager` with only
   that plugin and stub descriptors for its dependencies. That the discovery strategy is an
   interface is what makes this a two-line test fixture.

## Complexity

Discovery is O(P) over descriptors. Dependency validation is O(E) constraint checks for E
dependency edges. The topological sort as written is O(V x E) because each removal rescans the
incoming map; a proper adjacency list with in-degree counters makes it O(V + E), which matters
above a few hundred plugins and not before. `dependents_of` is O(V + E) per call — fine at
deactivation time, and worth precomputing as a reverse index if deactivation became hot. Extension
lookup is O(1) plus O(contributions) to copy the list; withdrawal is O(total contributions).
Space is O(P + E) for the graph plus O(contributions).

## Run it

```bash
python3 problems/plugin-architecture/solution.py
```

The demo discovers seven plugins from manifests, resolves their version constraints — rejecting
one that wants host `^1.0` when the host is `2.1.0` and one that depends on a plugin nobody
provides — and computes a deterministic start order. It then loads and activates, isolating a
plugin that raises during load and another that contributes to a misspelled extension point, and
shows the highlighter reading markdown's contribution during activation. It finishes with
deactivation refusing to strand a dependent, cascading correctly in reverse order, withdrawing the
contributions, rejecting an illegal state transition, and detecting a two-plugin dependency cycle.

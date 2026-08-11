# Extensions — Plugin Architecture

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Metadata is separate from
code** — `PluginDescriptor` carries id, version, dependencies and `provides`, and a plugin's own
code does not run until the host decides it may, which is what makes resolution possible without
importing anything. And **a plugin only ever sees `PluginContext`**, a three-method Protocol, never
the manager. Almost everything below is built by moving those two boundaries rather than by editing
the manager.

## Extension 1 — Capabilities: what a plugin is allowed to ask the host for *(SDE-1)*

**Ask.** A plugin declaring `provides: ["menu"]` is declaring an extension point. Nothing stops a
*different* plugin from contributing to it — `TypoPlugin` in the demo fails only because it
misspelled the point, not because it lacked the right to write there. Give the host a say: each
manifest declares the capabilities it needs (`"format.write"`, `"log"`, `"read"`), and the host
grants, narrows, or refuses.

**Requirements.**
1. A denied `contribute()` must fail loudly at the call site, not silently no-op.
2. A manifest with no `capabilities` key behaves exactly as it does today.
3. Zero changes to `PluginManager`, `HostContext`, or any plugin class.
4. The grant decision must be a host policy, not a plugin's self-assessment — the same manifests
   must be startable under a stricter host and produce fewer active plugins.

**Contract delta.** Purely additive. New optional manifest key `"capabilities"`; new
`CapabilityDeniedError(PluginError)` raised from context methods; new read APIs
`CapabilityHost.grants(plugin_id)` and `.denials()`. Because the manager already wraps `on_load` /
`on_activate` in try/except, a denied plugin lands in `FAILED` with a reason and the host keeps
starting — the existing isolation behaviour absorbs the new error for free.

**Why this tier.** Both halves drop into seams the solution advertises. `PluginSource` is an ABC, so
`CapabilityManifestSource` is one subclass that reads one extra key. `PluginContext` is a
`Protocol`, not a base class, so `GuardedContext` can wrap the real `HostContext` structurally and
the manager never learns it exists — composition over inheritance, and it stays correct if
`HostContext` grows fields.

The one thing worth pausing on is *where* the wrapper gets installed. `PluginManager._context`
memoizes one context per plugin and reuses it for every later hook, so seeding that cache before
`load()` is enough to police the plugin's entire lifetime. That is the seam behaving as designed —
a single interception point rather than a hook-by-hook wrapper — and it is exactly the mechanism
extension 3 needs when the question stops being "may you write?" and becomes "may you still write?"

Solution: [`extension_1_capabilities.py`](extension_1_capabilities.py)

## Extension 2 — Start order when two plugins both want to be first *(Senior)*

**Ask.** Telemetry wants to be up before anything it might observe. A theme plugin wants the last
word, after everyone has contributed. Neither is a *dependency* — telemetry is not a prerequisite of
markdown, and declaring it as one would make it undeactivatable without a cascade. Add soft ordering
rules (`"before"` / `"after"` in the manifest, `"*"` allowed) that constrain start order without
constraining the dependency graph.

**Requirements.**
1. Two plugins that both insist on being first must be **reported as a cycle**, with the actual
   cycle path and which edges came from rules versus dependencies — not resolved by some tie-break.
2. A rule that points the opposite way to a hard dependency is an error, not a silent loss.
3. Rules naming an unknown or `FAILED` plugin degrade the way optional dependencies do.
4. The resulting order must be a linear extension of the dependency order, so feeding it to
   `activate()` never trips the manager's "dependencies must be ACTIVE first" check.

**Contract delta.** Additive. `resolve()` is untouched and still returns the dependency-only order;
`StartupPlanner.plan()` returns a refinement of it. New manifest keys `"before"` / `"after"`; new
`OrderingConflictError` and `PlanFrozenError`; `OrderingCycleError` subclasses
`CircularDependencyError` so existing handlers keep catching it, and adds `.edges` with provenance.
Manifests using neither key plan identically to `resolve()`.

**Why this tier.** This is new mutable state — rules, a memoized plan, a frozen flag — that has to
stay consistent with invariants the manager already enforces, and the interactions are the whole
problem.

*Ordering versus activation.* `activate()` refuses to start a plugin before its dependencies are
ACTIVE. A plan that reorders a dependent ahead of its dependency would not fail at plan time; it
would fail halfway through startup, with part of the host already running. So the planner validates
its output against the dependency graph before returning it (`_verify`), turning a runtime
half-start into a plan-time refusal.

*Ordering versus resolution.* Resolution marks plugins `FAILED`, so the set of startable plugins is
not known until `resolve()` has run — a plan computed earlier would reference plugins that will
never start. And a plan that has already been *executed* cannot absorb a new constraint, so `plan()`
freezes the planner and later `add_rule` calls raise `PlanFrozenError`.

The interesting judgement call is the wildcard. `telemetry before *` collides with `telemetry`'s own
hard dependency on `core`. Treating that as an error would make wildcards unusable; treating a
*named* contradiction as an error is the point of naming it. So the two are split deliberately: a
wildcard is a wish over a set the author never enumerated, and collisions narrow it (recorded in
`planner.dropped`); a rule naming one plugin is a claim about that plugin, and a false claim raises.
Silence in either direction is what makes ordering bugs unfindable six months later.

Solution: [`extension_2_ordering.py`](extension_2_ordering.py)

## Extension 3 — What does the host actually promise about a bad plugin? *(Staff)*

**Ask.** `PluginManager.load` carries a comment: *"a plugin's bug is not the host's crash"*. Decide
precisely what that sentence covers, prove the parts it does not cover with running code, and
either enforce them or state plainly that they are not promised.

**Requirements.**
1. Demonstrate the gaps against the **unmodified** solution, not against a strawman.
2. Enforce what is enforceable, without editing the manager or any plugin.
3. State the non-promises as executable data, not prose in a docstring nobody reads.
4. Stay deterministic: the hang demo must have the same outcome on every run.

**The tension.** The comment is true for exactly one failure mode — an exception raised on the
calling thread. Three others break it, and `demo_holes()` reproduces two of them against the base
solution in a dozen lines:

1. *A plugin keeps its context.* `HostContext` is a live object handed to plugin code. `StasherPlugin`
   saves it in `on_load`, fails in `on_activate`, gets marked `FAILED` — and then contributes
   anyway, from the callback it registered before dying. The state machine believes that plugin is
   over; the extension registry disagrees.
2. *A plugin mutates what it was given to read.* `extensions()` copies the list but not the
   payloads, so `MutatorPlugin` reaches into another plugin's published config dict and rewrites it.
   The manager sees a clean, successful activation.
3. *A plugin does not return.* Nothing in-process preempts a CPU loop or a blocking socket read.
   `threading` cannot kill a thread; `signal.setitimer` fires only on the main thread and only
   between bytecodes; `multiprocessing` is real isolation but rewrites the contract, because
   payloads become picklable messages and the solution's own example —
   `context.contribute("format", "markdown", lambda text: f"**{text}**")` — stops working.

That third one is why this is not a bug-fix exercise. There is no in-process patch. The choice is
between promising containment the host cannot deliver, and renegotiating the promise.

**The resolution.** Split it into what is enforceable and what is not, and put both in code as
`ISOLATION_CONTRACT`. **Promised:** a raising hook never escapes the manager; a quarantined plugin
cannot touch host state again *from any thread at any later time*; host-frozen views of another
plugin's contributions cannot be mutated by a reader; a hung hook releases the host thread.
**Not promised:** that the hung plugin *stops* — its thread is abandoned and leaks until process
exit; resource limits of any kind; and immutability of arbitrary objects a plugin chose to publish,
since `seal()` freezes only the container types the host recognises.

The uncomfortable half is deliberate. Abandoning a thread is unpleasant, but the alternative is a
host that stops serving because one plugin blocked, and naming the parameter `timeout=` while
meaning "cancelled" is worse than saying "abandoned" and recording every instance in
`WatchdogRunner.abandoned`. The demo proves the distinction rather than asserting it: the hung
plugin is released after the host has given up, and `hanging.finished` becomes `True` — it was never
stopped — while its late `contribute()` is refused with `RevokedContextError`. Still running, still
harmless. That pair of assertions *is* the contract.

Two structural consequences follow. Isolation strength is a `HookRunner` **strategy**
(`InlineRunner`, `WatchdogRunner`, and `SubprocessRunner` as a fourth implementation nobody has to
rewrite the manager for), not an `if` inside `PluginManager`. And revocation is enforced on a
context object created **once per plugin and reused**, because revocation a plugin can dodge by
holding an older handle is not revocation — the same memoization seam extension 1 used for grants,
now used for taking them away. Supervision itself is applied by rewriting the descriptor's
`factory` with `dataclasses.replace`: id, version and dependencies are untouched, so resolution
cannot tell the difference, and no plugin class changes.

Solution: [`extension_3_isolation.py`](extension_3_isolation.py)

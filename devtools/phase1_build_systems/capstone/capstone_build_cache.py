"""
=============================================================================
CAPSTONE — Content-Addressed Incremental Build Engine (the whole phase, welded)
=============================================================================

Probed at: Google (Blaze/Bazel), Meta (Buck2), Uber, Stripe, Databricks — any
shop whose CI would otherwise rebuild the world on every commit. This capstone
takes the phase's ONE big idea — CONTENT-ADDRESSED CACHING — and builds a real,
working incremental build engine around it that you could defend end to end.

The interview scenario it answers: "CI rebuilds everything in 40 minutes; make a
one-line change rebuild in seconds, CORRECTLY, and never serve a stale artifact."

What is REAL vs SIMULATED:
  - REAL logic: a build graph of ACTIONS in a DAG, a content-addressed cache
    keyed by SHA-256 of (command + input CONTENT + each dep's OUTPUT digest), a
    topological build that SKIPS cache hits and RE-RUNS an action plus everything
    DOWNSTREAM when an input changes. Every "did we skip or run it?" claim is
    asserted, so incrementality is observable, not asserted by faith.
  - SIMULATED: there is no compiler, no sandbox, no disk. An "action" doesn't
    shell out; running it just derives an output digest from its cache key and
    records that it ran. That's enough to prove the mechanism exactly.

Days it welds together:
  - Day 01 (Bazel): the ACTION GRAPH + CONTENT DIGEST + HERMETICITY model — the
    cache key hashes input content + the command + deps' output digests, so a
    change RIPPLES downstream and unaffected siblings hit the cache. Hermetic +
    deterministic => the digest fully describes the output => caching is safe.
  - Day 02 (Make/Gradle/Buck): why CONTENT (not mtime) is the right key — this
    engine keys on bytes, so restoring an old file, touching a file, or changing
    the command are all handled correctly, unlike Make's timestamp proxy.

-----------------------------------------------------------------------------
THE FIVE PROPERTIES THIS ENGINE PROVES
-----------------------------------------------------------------------------
  1. Clean build runs all      a cold build with an empty cache runs every action
                               exactly once, in dependency order.
  2. No-op rebuild runs zero   rebuilding with nothing changed does NO work — every
                               action is a cache hit (the headline incrementality win).
  3. Change ripples downstream  editing one leaf input re-runs exactly that action
                               and its TRANSITIVE dependents — never a sibling.
  4. Command is part of the key changing an action's command (a compiler flag)
                               re-runs it even though no input file changed — Make
                               misses this; content addressing catches it.
  5. Hermetic / deterministic  the cache key is a pure function of declared inputs;
                               the same graph built twice yields identical digests,
                               and a shared cache lets a second workspace skip work.

-----------------------------------------------------------------------------
THE CACHE KEY (self-describing, content-addressed, hermetic)
-----------------------------------------------------------------------------
    key(action) = SHA256( command
                          + for each input file: name + CONTENT
                          + for each dep: name + dep's OUTPUT digest )

Because the key folds in each dep's OUTPUT digest, a change to a leaf bumps that
leaf's output, which bumps the key of everything transitively above it — the
RIPPLE. Nothing outside the declared inputs enters the key (hermeticity), so the
key is a COMPLETE description of the output and the cache is trustworthy and
shareable across workspaces/CI.
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional


# --- The build graph: actions in a DAG --------------------------------------
# An Action is a node: named inputs (name -> content bytes), a command, and the
# names of the actions it depends on. Its output is a pure function of its cache
# key, so an unchanged key means an unchanged output => safe to skip.

@dataclass
class Action:
    name: str
    inputs: Dict[str, str]          # filename -> content (the bytes that matter)
    deps: List[str] = field(default_factory=list)   # names of upstream actions
    command: str = "build"          # the recipe; part of the cache key (Day 02)


class BuildEngine:
    """A content-addressed incremental build engine.

    Holds a graph of actions and a cache mapping each action's content KEY to its
    OUTPUT digest. build() walks deps-first (topological), skips any action whose
    key is already cached (a HIT), and runs the rest (a MISS), recording which is
    which so incrementality is observable and testable.
    """

    def __init__(self) -> None:
        self.actions: Dict[str, Action] = {}
        self.cache: Dict[str, str] = {}        # cache key -> output digest
        self.ran: List[str] = []               # actions whose recipe actually ran
        self.hit: List[str] = []               # actions served from the cache

    def add(self, action: Action) -> "BuildEngine":
        self.actions[action.name] = action
        return self

    # -- the cache key: command + input CONTENT + deps' OUTPUT digests --------

    def cache_key(self, name: str, out_digests: Dict[str, str]) -> str:
        """Hash everything that can affect this action's output into one digest.

        Content-addressed and hermetic: only DECLARED inputs (command, input file
        content, and each dep's already-computed output digest) enter the hash.
        Nothing else — no mtime, no clock, no path — so the key fully describes
        the output.
        """
        a = self.actions[name]
        h = hashlib.sha256()
        h.update(b"cmd\x00")
        h.update(a.command.encode())
        for fn in sorted(a.inputs):                    # input CONTENT, order-stable
            h.update(b"\x00in\x00")
            h.update(fn.encode())
            h.update(b"\x00")
            h.update(a.inputs[fn].encode())
        for dep in sorted(a.deps):                     # deps' OUTPUT digests (ripple)
            h.update(b"\x00dep\x00")
            h.update(dep.encode())
            h.update(b"\x00")
            h.update(out_digests[dep].encode())
        return h.hexdigest()

    def build(self, name: str, _out: Optional[Dict[str, str]] = None) -> str:
        """Build an action (deps first), using the cache. Return its output digest.

        deps-first recursion = topological order. A key already in the cache is a
        HIT -> the recipe is skipped and the cached output reused. A miss RUNS the
        recipe (output = a pure function of the key) and populates the cache.
        """
        out = {} if _out is None else _out
        if name in out:                                # already resolved this run
            return out[name]
        a = self.actions[name]
        for dep in a.deps:                             # build upstream first
            self.build(dep, out)
        key = self.cache_key(name, out)
        if key in self.cache:                          # CACHE HIT -> skip the work
            self.hit.append(name)
            out[name] = self.cache[key]
            return out[name]
        # CACHE MISS -> "run the recipe": output is a deterministic function of key.
        output = hashlib.sha256(("output\x00" + key).encode()).hexdigest()
        self.cache[key] = output
        self.ran.append(name)
        out[name] = output
        return output

    def build_all(self, root: str) -> Dict[str, str]:
        """Build a root target, returning name -> output digest for the whole run."""
        out: Dict[str, str] = {}
        self.build(root, out)
        return out

    def reset_run(self) -> None:
        """Clear the per-run bookkeeping (NOT the cache) before a fresh build()."""
        self.ran = []
        self.hit = []


def sample_graph() -> BuildEngine:
    """A small diamond-ish DAG:

        base ── auth ─┐
          └── util ───┼── app        (app depends on auth AND util;
                                       auth depends on base; util depends on base)

    'base' is a shared leaf; 'auth' and 'util' are siblings; 'app' is the root.
    """
    eng = BuildEngine()
    eng.add(Action("base", {"base.c": "v1"}, deps=[]))
    eng.add(Action("auth", {"auth.c": "v1"}, deps=["base"]))
    eng.add(Action("util", {"util.c": "v1"}, deps=["base"]))
    eng.add(Action("app", {"app.c": "v1"}, deps=["auth", "util"]))
    return eng


# --- Demos ------------------------------------------------------------------

def demo_clean_build_runs_all() -> None:
    print("Demo 1: a clean build (empty cache) runs every action once, deps-first")
    eng = sample_graph()
    eng.build_all("app")
    assert sorted(eng.ran) == ["app", "auth", "base", "util"]
    assert eng.hit == []
    # deps-first ordering: base before its dependents; app last.
    assert eng.ran.index("base") < eng.ran.index("auth")
    assert eng.ran.index("base") < eng.ran.index("util")
    assert eng.ran.index("app") == len(eng.ran) - 1
    print(f"  cold build ran (in order): {eng.ran}")
    print("  [ok] all 4 actions ran, zero cache hits, topological order")


def demo_noop_rebuild_runs_zero() -> None:
    print("\nDemo 2: a no-op rebuild does ZERO work — everything is a cache hit")
    eng = sample_graph()
    eng.build_all("app")                               # warm the cache
    eng.reset_run()
    eng.build_all("app")                               # nothing changed
    assert eng.ran == []
    assert sorted(eng.hit) == ["app", "auth", "base", "util"]
    print(f"  rebuild ran={eng.ran}, cache_hits={sorted(eng.hit)}")
    print("  [ok] content-addressed cache => no work when nothing changed")


def demo_change_ripples_downstream_only() -> None:
    print("\nDemo 3: editing one leaf re-runs it + its transitive dependents ONLY")
    eng = sample_graph()
    eng.build_all("app")                               # warm the cache
    eng.reset_run()
    # Edit auth.c. 'auth' changes -> its output digest changes -> 'app' (which
    # depends on auth) changes too. 'util' and 'base' are untouched -> cache hits.
    eng.actions["auth"].inputs["auth.c"] = "v2"
    eng.build_all("app")
    assert sorted(eng.ran) == ["app", "auth"]          # exactly the affected chain
    assert sorted(eng.hit) == ["base", "util"]         # sibling + shared leaf reused
    print(f"  edited 'auth' -> re-ran {sorted(eng.ran)}; reused {sorted(eng.hit)}")

    # Now edit the SHARED leaf 'base' -> ripples up BOTH branches to the root.
    eng.reset_run()
    eng.actions["base"].inputs["base.c"] = "v2"
    eng.build_all("app")
    assert sorted(eng.ran) == ["app", "auth", "base", "util"]   # everything downstream
    assert eng.hit == []
    print(f"  edited shared 'base' -> re-ran {sorted(eng.ran)} (whole downstream cone)")
    print("  [ok] the change ripples DOWNSTREAM only; unaffected nodes are reused")


def demo_command_is_part_of_the_key() -> None:
    print("\nDemo 4: changing an action's COMMAND re-runs it (Make would miss this)")
    eng = sample_graph()
    eng.build_all("app")                               # warm the cache
    eng.reset_run()
    # No input file changed, but the recipe/flags change (-O0 -> -O2). Content
    # addressing folds the command into the key, so the key changes -> re-run.
    eng.actions["util"].command = "build -O2"
    eng.build_all("app")
    assert "util" in eng.ran                            # command change caught
    assert "app" in eng.ran                             # ripples to its dependent
    assert sorted(eng.hit) == ["auth", "base"]          # unaffected -> reused
    print(f"  changed util's flags -> re-ran {sorted(eng.ran)}; reused {sorted(eng.hit)}")
    print("  [ok] the COMMAND is in the cache key; a flag change never yields stale output")


def demo_hermetic_deterministic_and_shareable() -> None:
    print("\nDemo 5: keys are hermetic+deterministic, so a cache is shareable")
    # Determinism: the SAME graph built twice from scratch yields identical digests.
    a = sample_graph().build_all("app")
    b = sample_graph().build_all("app")
    assert a == b, "same declared inputs must give identical digests (determinism)"

    # Shareability (remote cache): CI builds it; a fresh workspace with the same
    # sources imports CI's cache and skips ALL work — because keys are content
    # digests, not machine-local paths/timestamps.
    ci = sample_graph()
    ci.build_all("app")
    dev = sample_graph()
    dev.cache = dict(ci.cache)                           # the shared remote cache
    dev.build_all("app")
    assert dev.ran == []
    assert sorted(dev.hit) == ["app", "auth", "base", "util"]
    print(f"  deterministic digests match across workspaces; dev reused {len(dev.hit)}/4")
    print("  [ok] hermetic content keys make the cache reproducible AND shareable")


def main() -> None:
    demo_clean_build_runs_all()
    demo_noop_rebuild_runs_zero()
    demo_change_ripples_downstream_only()
    demo_command_is_part_of_the_key()
    demo_hermetic_deterministic_and_shareable()
    print("\nCapstone passed: content-addressed cache, deps-first build, zero-work "
          "no-op rebuild, downstream-only ripple, command-aware keys, and a "
          "hermetic/shareable cache.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A build engine is an ACTION GRAPH (DAG) plus a CONTENT-ADDRESSED CACHE: each
#   action's key = SHA-256 of (command + input file CONTENT + each dep's OUTPUT
#   digest). Same key -> reuse the cached output; changed key -> re-run.
# - Incrementality is a RIPPLE, not a scan: a changed leaf bumps its output
#   digest, which bumps the key of everything transitively DOWNSTREAM; unaffected
#   siblings keep their key and hit the cache. That's how a 1-line change rebuilds
#   in seconds while a clean build touches everything.
# - The COMMAND belongs in the key (Day 02): a flag change with no file edit still
#   re-runs the action — Make's mtime model misses this and serves a stale binary.
# - HERMETICITY + DETERMINISM make the key a COMPLETE description of the output:
#   only declared inputs enter the hash, so the same graph builds identically
#   everywhere and the cache is safely SHAREABLE across workspaces/CI (remote cache).
# - Observability = which actions RAN vs HIT the cache per build. A clean build is
#   all-run; a no-op rebuild is all-hit; a one-line change is a thin run set. A
#   sudden drop in hit rate means a determinism/hermeticity regression.
# =============================================================================

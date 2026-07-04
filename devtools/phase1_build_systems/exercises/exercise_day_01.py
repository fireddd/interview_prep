"""
Exercise — Day 01: Bazel — content digests and the incremental ripple

Asked (in various forms) at: Google, Uber, Stripe, Two Sigma.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two pieces of Bazel's incrementality:
  1. build_digest(command, sources, dep_digests) -> a stable content hash of an
     action (command + input CONTENT + deps' output digests).
  2. affected(graph, changed) -> the set of targets that must rebuild after
     `changed` edits: the changed targets PLUS every transitive DEPENDENT.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What goes into a Bazel action's cache key?
Q2. Why does a change "ripple" and in which direction (deps or dependents)?
Q3. What is hermeticity and why is it the precondition for correct caching?
Q4. Why can the cache be shared across machines/CI?
Q5. Bazel vs Make in one line.

--- ANSWERS ---
A1. A hash of the input file CONTENT + the command/flags + toolchain + the deps'
    OUTPUT digests. Same digest -> reuse; changed digest -> rebuild.
A2. A changed file bumps its target's digest, which is an input to every target
    that DEPENDS ON it, so the new digest ripples to transitive DEPENDENTS.
A3. An action may read only declared inputs and must be deterministic; that makes
    the digest a COMPLETE description of the output, so caching is correct.
A4. Keys are content digests (not paths/timestamps), so a digest built anywhere is
    valid everywhere — CI's output can be downloaded locally.
A5. Make triggers on file TIMESTAMPS; Bazel triggers on CONTENT digests in a sandbox.

=============================================================================
YOUR TASK
=============================================================================
1. build_digest(command, sources, dep_digests): stable hex hash of command +
   sorted (filename, content) + sorted (dep, digest). (Same inputs -> same hash.)
2. affected(graph, changed): graph maps target -> list of its DEPS. Return the set
   of targets that rebuild = `changed` plus everything that transitively depends
   on any changed target.
"""

from __future__ import annotations

import hashlib


def build_digest(command: str, sources: dict, dep_digests: dict) -> str:
    # TODO(you)
    raise NotImplementedError


def affected(graph: dict, changed: set) -> set:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_digest(command, sources, dep_digests):
    h = hashlib.sha256()
    h.update(command.encode())
    for fn in sorted(sources):
        h.update(fn.encode()); h.update(str(sources[fn]).encode())
    for dep in sorted(dep_digests):
        h.update(dep.encode()); h.update(dep_digests[dep].encode())
    return h.hexdigest()


def _ref_affected(graph, changed):
    # Build reverse edges: dep -> targets that depend on it.
    dependents: dict = {t: set() for t in graph}
    for target, deps in graph.items():
        for d in deps:
            dependents.setdefault(d, set()).add(target)
    out, stack = set(changed), list(changed)
    while stack:
        cur = stack.pop()
        for dep_of in dependents.get(cur, ()):
            if dep_of not in out:
                out.add(dep_of); stack.append(dep_of)
    return out


# =============================================================================
# TESTS
# =============================================================================

def _run(digest_fn, affected_fn) -> None:
    # Same inputs -> same digest; a changed source -> different digest.
    d1 = digest_fn("compile", {"a.py": "v1"}, {"lib": "xx"})
    d2 = digest_fn("compile", {"a.py": "v1"}, {"lib": "xx"})
    d3 = digest_fn("compile", {"a.py": "v2"}, {"lib": "xx"})
    assert d1 == d2 and d1 != d3

    # graph: server->{auth,util}; auth->{base}. Editing base rebuilds base, auth, server.
    graph = {"server": ["auth", "util"], "auth": ["base"], "util": [], "base": []}
    assert affected_fn(graph, {"base"}) == {"base", "auth", "server"}
    # Editing util rebuilds only util + server (auth untouched).
    assert affected_fn(graph, {"util"}) == {"util", "server"}


def tests() -> None:
    _run(_ref_build_digest, _ref_affected)
    try:
        _run(build_digest, affected)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

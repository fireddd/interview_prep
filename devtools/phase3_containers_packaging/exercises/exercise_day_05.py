"""
Exercise — Day 05: Docker — layer cache invalidation and instruction order

Asked (in various forms) at: Docker, backend/platform loops.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the layer cache rule that makes instruction ORDER matter:
  1. rebuilt_layers(old, new) -> the indices that rebuild when a Dockerfile
     changes from `old` to `new`. The rule: find the FIRST index where the
     instruction differs; that index AND every index above it rebuild (their
     parent changed). Unchanged prefix is cached.
  2. cache_hits(old, new) -> the indices that stay cached (the unchanged prefix).
Each instruction is a (op, arg, context) tuple. Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is a layer, physically?
Q2. State the cache rule: a change to layer N invalidates what?
Q3. Why put `COPY requirements.txt` + install BEFORE `COPY . .`?
Q4. How does a multi-stage build shrink the final image?
Q5. Do containers isolate like VMs?

--- ANSWERS ---
A1. A read-only filesystem DIFF; images stack layers via an overlay/union FS, and a
    running container adds a thin writable copy-on-write layer on top.
A2. Layer N AND every layer ABOVE it (they depend on N's digest as their parent).
A3. Deps rarely change; app source changes every commit. Deps-first keeps the
    expensive install layer cached; only the top (app) layer rebuilds per commit.
A4. Build in a heavy stage, then COPY --from only the artifact into a tiny runtime
    base; the build stage's layers are discarded from the final image.
A5. No — they share the host KERNEL (namespaces+cgroups isolate view/resources).

=============================================================================
YOUR TASK
=============================================================================
1. rebuilt_layers(old, new): the first differing index i (comparing element-wise;
   if lengths differ, the first extra/missing index counts) and all indices >= i,
   up to len(new)-1. If identical, return [].
2. cache_hits(old, new): indices [0, i) that are unchanged (the cached prefix).
"""

from __future__ import annotations


def _first_diff(old: list, new: list) -> int:
    # index of the first position where old and new differ (or the shorter length)
    i = 0
    while i < len(old) and i < len(new) and old[i] == new[i]:
        i += 1
    return i


def rebuilt_layers(old: list, new: list) -> list:
    # TODO(you)
    raise NotImplementedError


def cache_hits(old: list, new: list) -> list:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_rebuilt_layers(old, new):
    i = _first_diff(old, new)
    if i == len(new) and len(old) == len(new):
        return []                          # identical
    return list(range(i, len(new)))


def _ref_cache_hits(old, new):
    return list(range(_first_diff(old, new)))


# =============================================================================
# TESTS
# =============================================================================

def _run(rebuilt_fn, hits_fn) -> None:
    good_v1 = [("FROM", "python", ""), ("COPY", "requirements.txt", "reqs"),
               ("RUN", "pip install", "reqs"), ("COPY", ". .", "app-v1")]
    good_v2 = [("FROM", "python", ""), ("COPY", "requirements.txt", "reqs"),
               ("RUN", "pip install", "reqs"), ("COPY", ". .", "app-v2")]
    # Only the last layer (app source) changed -> only index 3 rebuilds.
    assert rebuilt_fn(good_v1, good_v2) == [3]
    assert hits_fn(good_v1, good_v2) == [0, 1, 2]

    bad_v1 = [("FROM", "python", ""), ("COPY", ". .", "app-v1"),
              ("RUN", "pip install", "reqs")]
    bad_v2 = [("FROM", "python", ""), ("COPY", ". .", "app-v2"),
              ("RUN", "pip install", "reqs")]
    # App source is BEFORE install -> index 1 changes -> pip (index 2) rebuilds too.
    assert rebuilt_fn(bad_v1, bad_v2) == [1, 2]
    assert hits_fn(bad_v1, bad_v2) == [0]

    # No change -> nothing rebuilds.
    assert rebuilt_fn(good_v1, good_v1) == []
    assert hits_fn(good_v1, good_v1) == [0, 1, 2, 3]


def tests() -> None:
    _run(_ref_rebuilt_layers, _ref_cache_hits)
    try:
        _run(rebuilt_layers, cache_hits)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

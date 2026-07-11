"""
=============================================================================
CAPSTONE — Layered OCI-Style Image Builder (content-addressed layer cache)
=============================================================================

Probed at: Docker, every backend/platform loop, and any CI-build question —
"why did a one-line change rebuild my whole image, and how do I fix it?"

This capstone welds Phase 3 (Containers & Packaging) into ONE thing you could
defend in an interview: a `ImageBuilder` that turns an ordered list of build
steps (a tiny Dockerfile) into a stack of CONTENT-ADDRESSED LAYERS, backed by a
layer cache — the exact mechanism Docker/BuildKit use, made concrete and
testable.

What is REAL vs SIMULATED:
  - REAL content addressing: each layer's digest is a real `hashlib.sha256` over
    (parent digest + step op + step arg + step inputs). Change any input and the
    digest changes; identical inputs reproduce the identical digest.
  - REAL cache semantics: the cache is a set of known layer digests. A rebuild
    reuses a layer iff its digest is known AND no earlier layer has missed.
  - SIMULATED everything else: no kernel, no overlayfs, no registry, no real
    `docker build`. A layer is a node, not a filesystem diff. The point is to
    make cache invalidation and layer ordering provable, not to ship containers.

The phase concept this proves — CONTENT-ADDRESSED LAYER CACHING:
  An image is a STACK OF LAYERS. Each build step produces one layer whose
  identity is a hash of its inputs AND its parent's digest. Because every layer
  chains off its parent, changing step N changes layer N's digest, which changes
  layer N+1's parent, and so on — a change INVALIDATES the changed layer PLUS
  EVERY LAYER AFTER IT. Cache invalidation cascades DOWNWARD (toward the top of
  the stack), never upward. So step ORDER is a performance decision: put the
  expensive, rarely-changing steps EARLY (they stay cached) and the volatile app
  source LAST (only it and its followers rebuild).

-----------------------------------------------------------------------------
THE FIVE PROPERTIES THIS BUILDER PROVES
-----------------------------------------------------------------------------
  1. Cold build          a first build with an empty cache materializes EVERY
                         layer (all steps run, 0 cached).
  2. Warm no-op          rebuilding the identical Dockerfile is FULLY cached
                         (0 layers rebuilt) — content addressing => deterministic
                         digests => total cache hit.
  3. Early change busts  changing an EARLY step invalidates that layer AND every
     the tail            layer after it (its digest, and all downstream parents,
                         changed) — the cascade is downward.
  4. Late change is      changing only the LAST step rebuilds exactly one layer;
     cheap               everything before it stays cached.
  5. Ordering wins       moving the volatile step LAST instead of FIRST turns a
                         near-total rebuild into a single-layer rebuild — the same
                         steps, reordered, maximize cache hits.

-----------------------------------------------------------------------------
LAYER DIGEST FORMAT (content-addressed, chained)
-----------------------------------------------------------------------------
    digest(layer_N) = sha256( digest(layer_N-1) || op || arg || inputs )[:12]
                      [   parent chains the whole history below this layer   ]

Chaining the parent digest in is what makes the cascade automatic: an early
change ripples through every descendant's digest with no special-case logic.
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set


# --- A build step and its resulting layer -----------------------------------

@dataclass
class Step:
    """One Dockerfile instruction. `inputs` is the CONTENT it reads (e.g. the
    files a COPY brings in, or a pinned deps manifest) — the thing that, when it
    changes, must bust this layer."""
    op: str                     # FROM / RUN / COPY
    arg: str
    inputs: str = ""            # the content this step depends on (version tag)


@dataclass
class BuildResult:
    layers: List[str]           # layer digests, bottom-up (base first)
    built: List[int]            # step indices that actually ran (cache miss)
    cached: List[int]           # step indices served from the cache

    @property
    def rebuilt_count(self) -> int:
        return len(self.built)


# --- The content-addressed layer cache & builder ----------------------------

_SCRATCH = "scratch"            # the empty parent below the base layer


def _layer_digest(parent: str, step: Step) -> str:
    """A layer's identity = sha256(parent digest + op + arg + inputs).

    The parent digest chains in the ENTIRE history below this layer, so any
    change beneath it changes this digest too — that is the cascade, for free.
    """
    h = hashlib.sha256()
    h.update(parent.encode())
    h.update(step.op.encode())
    h.update(step.arg.encode())
    h.update(step.inputs.encode())
    return h.hexdigest()[:12]


class ImageBuilder:
    """Builds a stack of content-addressed layers, reusing a shared layer cache.

    The cache is a set of known layer digests (as a real registry/BuildKit keeps
    layers by digest). A build walks the steps bottom-up; a step is a cache HIT
    iff its digest is already known AND the cache chain hasn't broken yet. Once
    ONE layer misses, every layer after it is rebuilt too, because its parent
    digest changed even if the step itself did not.
    """

    def __init__(self) -> None:
        self._cache: Set[str] = set()

    def build(self, steps: List[Step]) -> BuildResult:
        parent = _SCRATCH
        layers: List[str] = []
        built: List[int] = []
        cached: List[int] = []
        chain_broken = False        # has an earlier layer missed the cache?
        for i, step in enumerate(steps):
            digest = _layer_digest(parent, step)
            if not chain_broken and digest in self._cache:
                cached.append(i)                    # reuse the cached layer
            else:
                chain_broken = True                 # miss here => tail all misses
                built.append(i)
                self._cache.add(digest)             # materialize + remember it
            layers.append(digest)
            parent = digest                         # chain the next layer off this
        return BuildResult(layers, built, cached)


# --- Demos ------------------------------------------------------------------

def _dockerfile(app_ver: str = "app-v1", reqs_ver: str = "reqs-v1") -> List[Step]:
    """A well-ordered Dockerfile: expensive stable deps early, app source last."""
    return [
        Step("FROM", "python:3.12"),                                # base
        Step("COPY", "requirements.txt", inputs=reqs_ver),          # deps manifest
        Step("RUN", "pip install -r requirements.txt", inputs=reqs_ver),  # expensive
        Step("COPY", ". .", inputs=app_ver),                        # volatile: LAST
    ]


def demo_cold_build_materializes_all() -> None:
    print("Demo 1: cold build (empty cache) materializes every layer")
    b = ImageBuilder()
    res = b.build(_dockerfile())
    print(f"  built steps {res.built}, cached {res.cached}")
    assert res.built == [0, 1, 2, 3] and res.cached == []
    assert len(res.layers) == 4 and len(set(res.layers)) == 4      # 4 distinct
    print("  [ok] nothing cached yet => all 4 layers built, 0 reused")


def demo_warm_noop_is_fully_cached() -> None:
    print("\nDemo 2: unchanged rebuild is FULLY cached (0 rebuilt)")
    b = ImageBuilder()
    first = b.build(_dockerfile())
    second = b.build(_dockerfile())                                # identical steps
    print(f"  rebuild: built={second.built}, cached={second.cached}")
    assert second.rebuilt_count == 0
    assert second.cached == [0, 1, 2, 3]
    assert second.layers == first.layers                          # same digests
    print("  [ok] identical inputs => identical digests => total cache hit")


def demo_early_change_busts_the_tail() -> None:
    print("\nDemo 3: changing an EARLY step busts it + every layer after it")
    b = ImageBuilder()
    b.build(_dockerfile())                                         # warm the cache
    # Bump the deps manifest (step 1) -> its layer, the pip layer (2), and the
    # app-source layer (3) all get new parent digests and rebuild.
    res = b.build(_dockerfile(reqs_ver="reqs-v2"))
    print(f"  deps change -> rebuilt {res.built}, cached {res.cached}")
    assert res.built == [1, 2, 3]                                  # cascade downward
    assert res.cached == [0]                                       # only FROM survives
    print("  [ok] invalidation cascades DOWN: change step N => N and all after rebuild")


def demo_late_change_rebuilds_one_layer() -> None:
    print("\nDemo 4: changing a LATE step rebuilds only that layer")
    b = ImageBuilder()
    b.build(_dockerfile())                                         # warm the cache
    # Change only the app source (the LAST step). Base + deps + pip stay cached.
    res = b.build(_dockerfile(app_ver="app-v2"))
    print(f"  app change -> rebuilt {res.built}, cached {res.cached}")
    assert res.built == [3]
    assert res.cached == [0, 1, 2]                                 # pip stays cached
    print("  [ok] a code change rebuilds one top layer; expensive deps stay cached")


def demo_ordering_maximizes_cache_hits() -> None:
    print("\nDemo 5: ordering — put the volatile step LAST to maximize cache hits")

    def bad_order(app_ver: str) -> List[Step]:
        # Volatile app source FIRST, expensive pip install AFTER it (anti-pattern).
        return [
            Step("FROM", "python:3.12"),
            Step("COPY", ". .", inputs=app_ver),                   # volatile: FIRST
            Step("RUN", "pip install -r requirements.txt", inputs="reqs-v1"),
        ]

    def good_order(app_ver: str) -> List[Step]:
        # Expensive pip install FIRST, volatile app source LAST.
        return [
            Step("FROM", "python:3.12"),
            Step("RUN", "pip install -r requirements.txt", inputs="reqs-v1"),
            Step("COPY", ". .", inputs=app_ver),                   # volatile: LAST
        ]

    bad = ImageBuilder()
    bad.build(bad_order("app-v1"))
    bad_res = bad.build(bad_order("app-v2"))                       # one code change

    good = ImageBuilder()
    good.build(good_order("app-v1"))
    good_res = good.build(good_order("app-v2"))                    # same code change

    print(f"  BAD  order (source first): rebuilt {bad_res.built} "
          f"=> {bad_res.rebuilt_count} layers (pip re-runs!)")
    print(f"  GOOD order (source last):  rebuilt {good_res.built} "
          f"=> {good_res.rebuilt_count} layer")
    # Bad order: app change at step 1 cascades into the pip layer (step 2).
    assert bad_res.built == [1, 2] and bad_res.rebuilt_count == 2
    # Good order: only the trailing app-source layer rebuilds.
    assert good_res.built == [2] and good_res.rebuilt_count == 1
    assert good_res.rebuilt_count < bad_res.rebuilt_count
    print("  [ok] same steps, reordered: 2 rebuilds -> 1 by putting volatile last")


def main() -> None:
    demo_cold_build_materializes_all()
    demo_warm_noop_is_fully_cached()
    demo_early_change_busts_the_tail()
    demo_late_change_rebuilds_one_layer()
    demo_ordering_maximizes_cache_hits()
    print("\nCapstone passed: content-addressed layers, full-cache no-op rebuild, "
          "downward cache-invalidation cascade, and cache-optimal step ordering.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An image is a STACK OF LAYERS; each build step produces one layer whose
#   identity is a hash of (parent digest + step + step inputs). Content
#   addressing means identical inputs reproduce identical digests -> cache hits.
# - Cache invalidation CASCADES DOWNWARD: changing step N changes layer N's
#   digest, which changes N+1's parent, and so on — so N and EVERY layer after it
#   rebuild. A change never invalidates a layer BELOW it. Chaining the parent
#   digest into each layer makes the cascade automatic, no special-case logic.
# - A cold build (empty cache) materializes all layers; an unchanged rebuild is
#   fully cached (0 rebuilt); a change to a LATE step rebuilds only that layer.
# - Step ORDER is a performance decision: put expensive, rarely-changing steps
#   EARLY (deps manifest + install) so they stay cached, and volatile app source
#   LAST. The SAME steps reordered turn a multi-layer rebuild into one.
# - This models real BuildKit/registry behavior: layers are stored by digest and
#   reused across builds — but it's an in-process model (no overlayfs, no kernel,
#   no registry). The security/isolation story lives with the runtime, not here.
# =============================================================================

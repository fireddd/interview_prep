"""
=============================================================================
Day 05 — Docker & OCI: Layers, the Build Cache, and Multi-Stage Builds
=============================================================================

Probed at: Docker, every backend/platform loop, and any "how does a container
image work" question. The interview idea: "why is my image 1.8GB and why did a
one-line change re-download everything — and how do I fix both?" The answers are
LAYERS + CONTENT-ADDRESSED CACHING (same idea as Bazel, Day 01) + MULTI-STAGE.

This file SIMULATES image layering in one Python process. No real Docker, no
kernel, no registry. A layer is a content-addressed node; a build is an ordered
list of instructions producing stacked layers. The point is to make layer cache
invalidation and multi-stage size reduction concrete and testable.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
An IMAGE is a stack of read-only LAYERS plus a bit of metadata. Each instruction
in a Dockerfile (FROM/RUN/COPY/…) produces ONE layer — a filesystem DIFF on top of
the previous layer. At run time a thin WRITABLE layer is added on top; the layers
below are shared (COPY-ON-WRITE union filesystem, e.g. overlayfs).

Each layer is CONTENT-ADDRESSED by a digest. A layer's cache identity is a hash of
(parent layer digest + the instruction + the build context it reads, e.g. the
files a COPY brings in). Building reuses a cached layer iff that identity matches.

THE CACHE RULE THAT DECIDES EVERYTHING: layers are ORDERED, and a change to layer
N INVALIDATES layer N AND EVERY LAYER ABOVE IT (they depend on the parent digest).
So instruction ORDER is a performance decision:

    BAD:  COPY . .            <- app source (changes every commit)
          RUN pip install ... <- deps (rarely change) -> rebuilt every commit!

    GOOD: COPY requirements   <- deps manifest (rarely changes)
          RUN pip install ...  <- cached across commits
          COPY . .            <- app source last -> only this layer rebuilds

Put the LEAST-frequently-changing, most-expensive steps EARLY so they stay cached;
put volatile app source LAST.

REGISTRIES & OCI: images are pushed to a registry as layers addressed by digest.
Pulling an image only downloads layers you don't already have — shared base layers
are downloaded once. "OCI image" is the open standard Docker images conform to;
containerd/podman/buildah all speak it.

-----------------------------------------------------------------------------
MULTI-STAGE BUILDS (the size fix)
-----------------------------------------------------------------------------
A single-stage build ships your compiler, build tools, and intermediate junk in
the final image. A MULTI-STAGE build uses one stage to BUILD and a second, clean
stage that COPIES ONLY the built artifact:

    FROM golang AS build          # heavy: compiler + source
    RUN go build -o /app ...
    FROM gcr.io/distroless AS run # tiny base
    COPY --from=build /app /app   # copy ONLY the binary

The final image contains only the runtime base + the artifact — the build stage's
layers are DISCARDED. This is how a 1GB build shrinks to a ~20MB image.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Packaging an app + its runtime deps into one portable, immutable artifact that
  runs the same on a laptop, CI, and prod.
- Reproducible environments and fast, cache-friendly CI builds.
- The unit of deployment for orchestration (Kubernetes, ECS) — schedule containers.
- Isolating dependencies so two services with conflicting libs coexist.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- Strong SECURITY isolation / multi-tenant untrusted code: containers share the
  host KERNEL. Use a VM / gVisor / Firecracker / Kata for a real trust boundary.
- Heavy stateful data systems where you'd fight storage/networking — sometimes a
  managed service or VM is simpler (containers CAN run stateful, but weigh it).
- Tiny scripts/CLI tools where an image is overkill vs a static binary.
- GUI/desktop or hard-realtime workloads that don't fit the model well.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- IMAGE SIZE and layer count: bloat slows pulls, cold starts, and autoscaling.
  Watch for build tools leaking into runtime images (fix: multi-stage).
- BUILD CACHE HIT RATE: a drop usually means a volatile instruction moved early
  (e.g. COPY . . before dependency install) invalidating expensive layers.
- Vulnerability scan results per layer (a base image CVE affects every child).
- Registry pull latency / bandwidth; how many layers a deploy must fetch.
- Container restart/OOMKill counts at runtime (image/runtime config health).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why did a one-line app change rebuild my whole image?"
A: Layers are ordered and content-addressed; changing a layer invalidates it and
   everything above it. If COPY . . (app source) sits BEFORE RUN pip install, every
   commit invalidates the dependency layer. Reorder: deps manifest + install first,
   app source last.

Q: "How do I make my image small?"
A: Multi-stage build: build in a heavy stage, then COPY --from only the artifact
   into a tiny runtime base (distroless/alpine). The build stage's layers are
   dropped from the final image.

Q: "What is a layer, physically?"
A: A read-only filesystem DIFF. Images stack layers via a union/overlay filesystem;
   the running container adds a thin writable copy-on-write layer on top.

Q: "Do containers isolate like VMs?"
A: No — they share the host KERNEL (namespaces + cgroups isolate process view and
   resources, not the kernel). For untrusted multi-tenant code use a VM or a
   sandboxed runtime (gVisor/Firecracker/Kata).

Q: "What does a registry store and what does a pull download?"
A: Layers addressed by digest + a manifest. A pull fetches only the layers you
   don't already have locally, so shared base layers download once.
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Docker)
# =============================================================================
# An instruction is (op, arg, context) where context is the CONTENT it reads
# (e.g. the files a COPY brings in). A layer's digest = hash(parent + instruction
# + context). Building walks instructions top-down; a layer is a cache HIT iff its
# digest is already known — but once one layer misses, all layers above miss too.


@dataclass
class Instruction:
    op: str                 # FROM / RUN / COPY
    arg: str
    context: str = ""       # the content this instruction depends on (e.g. files)


@dataclass
class BuildResult:
    layers: list            # digests, bottom-up
    built: list             # instruction indices that actually ran (cache miss)
    cached: list            # instruction indices served from cache


def _layer_digest(parent: str, ins: Instruction) -> str:
    h = hashlib.sha256()
    h.update(parent.encode())
    h.update(ins.op.encode())
    h.update(ins.arg.encode())
    h.update(ins.context.encode())
    return h.hexdigest()[:12]


def build(instructions: list, cache: set) -> BuildResult:
    """Build an image from an ordered instruction list, using `cache` (a set of
    known layer digests). Returns layers + which instructions ran vs cached.

    THE RULE: once a layer is a cache MISS, every layer above it is rebuilt too
    (its parent digest changed), even if that instruction itself is unchanged."""
    parent = "scratch"
    layers, built, cached = [], [], []
    broken = False                          # has the cache chain broken yet?
    for i, ins in enumerate(instructions):
        digest = _layer_digest(parent, ins)
        if not broken and digest in cache:
            cached.append(i)                # cache HIT — reuse the layer
        else:
            broken = True                   # miss here -> everything above misses
            built.append(i)
            cache.add(digest)
        layers.append(digest)
        parent = digest
    return BuildResult(layers, built, cached)


def image_size(instructions: list, layer_cost: dict) -> int:
    """Sum the 'size' each instruction contributes — a stand-in for layer bytes."""
    return sum(layer_cost.get(ins.op, 1) for ins in instructions)


# --- Demos ------------------------------------------------------------------

def demo_layer_cache_reuse() -> None:
    print("Demo 1: rebuild with no changes -> every layer is a cache hit")
    dockerfile = [
        Instruction("FROM", "python:3.12"),
        Instruction("COPY", "requirements.txt", context="reqs-v1"),
        Instruction("RUN", "pip install -r requirements.txt", context="reqs-v1"),
        Instruction("COPY", ". .", context="app-v1"),
    ]
    cache: set = set()
    first = build(dockerfile, cache)
    assert first.built == [0, 1, 2, 3] and not first.cached      # cold: all built
    second = build(dockerfile, cache)
    print(f"  cold build ran instructions {first.built}")
    print(f"  no-change rebuild: built={second.built}, cached={second.cached}")
    assert second.built == [] and second.cached == [0, 1, 2, 3]
    print("  [ok] content-addressed layers => full cache hit when nothing changed")


def demo_order_matters_bad() -> None:
    print("\nDemo 2: BAD order — app source before deps invalidates the pip layer")
    def bad(app_ver: str) -> list:
        return [
            Instruction("FROM", "python:3.12"),
            Instruction("COPY", ". .", context=app_ver),          # volatile FIRST
            Instruction("RUN", "pip install -r requirements.txt", context="reqs-v1"),
        ]
    cache: set = set()
    build(bad("app-v1"), cache)
    # A one-line APP change -> layer 1 misses -> the expensive pip layer above
    # ALSO rebuilds, even though requirements didn't change.
    res = build(bad("app-v2"), cache)
    print(f"  app change -> rebuilt instructions {res.built} (includes pip install!)")
    assert 1 in res.built and 2 in res.built
    print("  [ok] volatile COPY early poisons every expensive layer above it")


def demo_order_matters_good() -> None:
    print("\nDemo 3: GOOD order — deps before app source keeps pip cached")
    def good(app_ver: str) -> list:
        return [
            Instruction("FROM", "python:3.12"),
            Instruction("COPY", "requirements.txt", context="reqs-v1"),
            Instruction("RUN", "pip install -r requirements.txt", context="reqs-v1"),
            Instruction("COPY", ". .", context=app_ver),          # volatile LAST
        ]
    cache: set = set()
    build(good("app-v1"), cache)
    res = build(good("app-v2"), cache)
    print(f"  app change -> rebuilt only {res.built}, cached {res.cached}")
    assert res.built == [3] and res.cached == [0, 1, 2]           # pip stays cached
    print("  [ok] put expensive, stable steps first; volatile app source last")


def demo_multistage_size() -> None:
    print("\nDemo 4: multi-stage — final image ships only the artifact, not the toolchain")
    layer_cost = {"FROM": 300, "RUN": 700, "COPY": 5}            # 'MB' stand-ins
    single_stage = [
        Instruction("FROM", "golang:1.22"),          # 300: heavy base w/ compiler
        Instruction("COPY", ". .", context="src"),   # 5
        Instruction("RUN", "go build -o app", context="src"),    # 700: build junk
    ]
    # Multi-stage FINAL image = tiny base + just the copied binary.
    final_stage = [
        Instruction("FROM", "distroless"),           # small base (still 300 here,
        Instruction("COPY", "--from=build app", context="artifact"),  # but no RUN)
    ]
    big = image_size(single_stage, layer_cost)
    small = image_size(final_stage, layer_cost)
    print(f"  single-stage image size ~{big} 'MB' (ships compiler + build layer)")
    print(f"  multi-stage final size ~{small} 'MB' (base + binary only)")
    assert small < big
    print("  [ok] build in a heavy stage; COPY --from only the artifact into a clean base")


def main() -> None:
    demo_layer_cache_reuse()
    demo_order_matters_bad()
    demo_order_matters_good()
    demo_multistage_size()
    print("\nAll demos passed (in-process layering model — not real Docker).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An image is a STACK OF READ-ONLY LAYERS (filesystem diffs) unioned by an
#   overlay filesystem; a running container adds a thin writable copy-on-write
#   layer on top. Each Dockerfile instruction produces one layer.
# - Layers are CONTENT-ADDRESSED: a layer's identity = hash(parent digest +
#   instruction + build context). A change to layer N invalidates N AND EVERY
#   LAYER ABOVE IT — so instruction ORDER is a performance decision.
# - Put expensive, rarely-changing steps EARLY (COPY requirements + install) and
#   volatile app source LAST, so a code change rebuilds only the top layer and the
#   dependency layer stays cached.
# - MULTI-STAGE builds slash image size: build in a heavy stage, then COPY --from
#   only the artifact into a tiny runtime base (distroless/alpine); the build
#   stage's layers are discarded.
# - Registries store layers by digest; a pull fetches only layers you lack, so
#   shared base layers download once. OCI is the open image standard.
# - Containers share the host KERNEL (namespaces+cgroups isolate view/resources,
#   not the kernel) — for untrusted multi-tenant code use a VM or gVisor/Firecracker.
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - OCI Image Spec: the open standard Docker images conform to — layers,
#   digests, and the manifest a registry stores —
#   https://github.com/opencontainers/image-spec/blob/main/spec.md
# - Docker Docs — Storage Drivers: how read-only layers stack into a union/
#   overlay filesystem with a writable copy-on-write layer on top —
#   https://docs.docker.com/storage/storagedriver/
# - Docker Docs — Build Cache: why a changed layer invalidates every layer
#   above it, and how to order instructions for cache hits —
#   https://docs.docker.com/build/cache/
# - man7 — namespaces(7): the kernel primitive (with cgroups) that isolates
#   a container's process view without a separate kernel —
#   https://man7.org/linux/man-pages/man7/namespaces.7.html
# =============================================================================

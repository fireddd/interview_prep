# Recall — Phase 3: Containers & Packaging

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track devtools/phase3_containers_packaging`.

## Day 05 — Docker / OCI
- Q: What is an image physically, what is a layer, and how do the layers become
     one filesystem?
  A: An image is a STACK OF READ-ONLY LAYERS plus metadata. Each Dockerfile
     instruction produces ONE layer — a filesystem DIFF on top of the previous
     one. A union / overlay filesystem (overlayfs) merges the stack so the
     container sees a single filesystem, upper layers shadowing lower ones.
- Q: What does a running container add on top, and why are the lower layers
     shareable?
  A: A thin WRITABLE layer on top; reads fall through to the read-only layers and
     only a modified file is copied up (COPY-ON-WRITE). Because nothing mutates the
     read-only layers in place, they're shared across many containers/images.
- Q: What is a layer's cache identity, and what does content-addressing buy?
  A: A hash of (parent layer digest + the instruction + the build context it reads,
     e.g. the files a COPY brings in). Content-addressed => identical inputs
     reproduce the identical digest, so a rebuild REUSES a cached layer whenever
     nothing it depends on changed — deterministic, no timestamps.
- Q: State the cache rule that decides everything, and which direction the cascade
     runs.
  A: Layers are ORDERED and each chains off its parent's digest, so changing layer
     N invalidates N AND EVERY LAYER AFTER/ABOVE IT — even unchanged instructions —
     because they inherit the changed parent digest. The cascade runs DOWNWARD
     toward the top of the stack, never backward to layers below the change.
- Q: Deps rarely change, app source changes every commit — what's the correct
     instruction order and why?
  A: Expensive stable steps EARLY, volatile app source LAST: COPY requirements ->
     RUN install -> COPY . .. A code change then rebuilds only the top COPY layer
     while the install stays cached. The BAD order (COPY . . before install)
     invalidates the expensive install on every commit.
- Q: Why did a one-line app change re-run an expensive install layer, and what's
     the fix?
  A: The volatile COPY . . sat BEFORE the RUN install, so a code change busts the
     source layer and the cascade rebuilds every layer above it, including install.
     Fix: copy the dependency manifest + run install FIRST, copy app source LAST, so
     the install layer stays a cache hit.
- Q: What do multi-stage builds solve, and by what mechanism does the image shrink?
  A: IMAGE SIZE / attack surface. A single stage ships the compiler + build junk; a
     multi-stage build builds in a heavy stage, then a clean tiny base does
     COPY --from=build of ONLY the artifact. The build stage's layers are discarded,
     so a ~1GB build collapses to a ~20MB runtime image.
- Q: What is OCI, and what does a registry store vs what a pull downloads?
  A: OCI (Open Container Initiative) is the open STANDARD Docker images/runtimes
     conform to — the image spec (layers, digests, manifest) that
     containerd/podman/buildah speak. A registry stores LAYERS by digest + a
     manifest; a pull fetches only layers you lack, so shared base layers download
     once.
- Q: Do containers isolate like VMs? What provides isolation, and where does it
     fail?
  A: No — they share the host KERNEL. NAMESPACES isolate what a process can SEE
     (PIDs, mounts, network); CGROUPS limit what it can USE (CPU, memory) — but
     there's no separate kernel, so a kernel exploit crosses the boundary. For
     untrusted/multi-tenant code use a VM or a sandboxed runtime (gVisor /
     Firecracker / Kata).

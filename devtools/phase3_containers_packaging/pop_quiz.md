# Pop Quiz — DevTools, Phase 3: Containers & Packaging

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech docker_oci`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Docker / OCI — `day_05_docker.py`
1. What is an image, physically — what is a layer, and how do the layers become one filesystem a container sees?
2. What does a running container add on top of the image's layers, and what property makes the layers below shareable?
3. What is a layer's cache identity a hash of, and what does "content-addressed" buy you?
4. State the cache rule that decides everything: when you change the instruction that produces layer N, which layers are invalidated, and in which direction does the cascade run?
5. Given deps that rarely change and app source that changes every commit, what is the correct instruction ORDER and why?
6. Why did a one-line app change re-run an expensive `pip install` / `npm install` layer, and what is the fix?
7. What problem do multi-stage builds solve, and by what mechanism does the final image end up small?
8. What is "OCI," and what does a registry store versus what a `docker pull` actually downloads?
9. Do containers isolate like VMs? What actually provides the isolation, and where does that boundary fail?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Docker / OCI
1. An IMAGE is a stack of read-only LAYERS plus a little metadata. Each Dockerfile
   instruction (FROM/RUN/COPY/…) produces ONE layer, which is a filesystem DIFF on
   top of the previous layer. A union / overlay filesystem (e.g. overlayfs) stacks
   the layers so the container sees a single merged filesystem — upper layers shadow
   files from lower ones.
2. At run time a thin WRITABLE layer is added on top; all reads fall through to the
   read-only layers below and only a modified file is copied up. That COPY-ON-WRITE
   union is exactly why the read-only layers can be SHARED across many containers and
   images — nobody mutates them in place.
3. A layer's cache identity is a hash of (PARENT layer digest + the instruction
   itself + the build context it reads, e.g. the files a COPY brings in). Because it's
   content-addressed, identical inputs reproduce the identical digest, so a rebuild
   REUSES the cached layer whenever nothing it depends on changed — deterministic,
   no timestamps involved.
4. THE RULE: layers are ORDERED and each chains off its parent's digest, so changing
   layer N invalidates layer N AND EVERY LAYER ABOVE/AFTER IT (they inherit the
   changed parent digest), even if those later instructions are themselves unchanged.
   The cascade runs DOWNWARD toward the top of the stack — never backward to layers
   below the change.
5. Put the LEAST-frequently-changing, most-expensive steps EARLY and the volatile app
   source LAST:
   `COPY requirements.txt` -> `RUN pip install` -> `COPY . .`.
   Then a code change invalidates only the top `COPY . .` layer while the expensive
   dependency-install layer stays cached. The BAD order (`COPY . .` before the
   install) invalidates the install on every commit.
6. Because the volatile `COPY . .` (app source) sat BEFORE the `RUN pip/npm install`
   layer: a one-line change busts the source layer, and the cascade rebuilds every
   layer above it — including the expensive install. Fix: copy the dependency
   manifest and run the install FIRST, then copy the app source LAST, so the install
   layer stays a cache hit.
7. Multi-stage builds solve IMAGE SIZE / attack surface: a single-stage build ships
   the compiler, build tools, and intermediate junk in the final image. A multi-stage
   build uses a heavy stage to BUILD, then a clean tiny base stage that does
   `COPY --from=build` of ONLY the finished artifact. The build stage's layers are
   DISCARDED, so a ~1GB build collapses to a ~20MB runtime image.
8. OCI (Open Container Initiative) is the open STANDARD that Docker images and
   runtimes conform to — the image spec (layers, digests, manifest) that
   containerd / podman / buildah all speak. A registry stores LAYERS addressed by
   digest plus a manifest; a `docker pull` downloads only the layers you don't
   already have locally, so shared base layers are fetched once.
9. No — containers do NOT isolate like VMs: they share the host KERNEL. NAMESPACES
   isolate what a process can SEE (PIDs, mounts, network) and CGROUPS limit what it
   can USE (CPU, memory), but there's no separate kernel. So a kernel exploit crosses
   the boundary — for untrusted / multi-tenant code use a VM or a sandboxed runtime
   (gVisor / Firecracker / Kata).

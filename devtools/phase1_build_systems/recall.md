# Recall — Phase 1: Build Systems

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track devtools/phase1_build_systems`.

## Day 01 — Bazel
- Q: Your CI rebuilds everything on every commit and takes 40 minutes. What three
     ideas make a one-line change rebuild in seconds — correctly?
  A: A BUILD GRAPH (a DAG of actions), CONTENT-ADDRESSED CACHING (cache each action
     under a hash of everything affecting its output), and HERMETICITY (actions
     read only declared inputs and are deterministic). Together they rebuild only
     the affected part of the graph, fast and correctly.
- Q: What exactly goes into an action's cache key, and why is it "content"
     addressing?
  A: A digest of the CONTENT of every input file + the command line + the
     toolchain/flags + each dependency's OUTPUT digest. It's content addressing
     because the BYTES decide the key, not a timestamp — same digest reuse, changed
     digest rebuild. (Contrast Make, which keys on mtime.)
- Q: Walk the "ripple": you edit `lib/auth.py`. What rebuilds and what doesn't, and
     why?
  A: `//lib:auth`'s input content changed, so its output digest changes. Because
     `//app:server`'s key folds in its deps' output digests, that bumps
     `//app:server`'s key too — both rebuild. `//lib:util` is untouched, its digest
     is stable, its key is unchanged -> cache hit. The change ripples DOWNSTREAM
     only; siblings are reused.
- Q: What is hermeticity, and why is it the precondition for a trustworthy cache?
  A: An action may read ONLY its declared inputs (sandboxed) and must be
     DETERMINISTIC — same inputs, same output. That makes the cache key a COMPLETE
     description of the output, so reusing a cached result (locally or remotely) is
     always correct. Nothing outside the key can change the result.
- Q: Give a non-hermetic action and the exact bug it causes.
  A: An action that reads the system clock (or network / undeclared file): its
     output changes with the clock, but its cache key does not. The key looks
     unchanged, so a real change is served a STALE cache hit — a shared cache hands
     out Monday's bytes on Tuesday. A wrong incremental build.
- Q: Why is a Bazel cache shareable across the team/CI, and what does remote
     EXECUTION add?
  A: Keys are content digests, not machine-local paths/timestamps, so if CI already
     built target X at digest D, your build at the same D downloads the output
     instead of recompiling (remote CACHING). Remote EXECUTION goes further: ship
     the actions to a worker farm and run thousands in parallel.
- Q: What are the two headline health signals, and what does a hit-rate drop
     usually mean?
  A: CACHE HIT RATE (local + remote) and BUILD TIME / CRITICAL-PATH length (the
     longest dep chain caps achievable speed). A sudden hit-rate drop usually means
     a determinism/hermeticity regression — a non-hermetic action or a volatile
     input baked into outputs — so CI slows even though code barely changed.
- Q: When would you NOT reach for Bazel?
  A: A small single-language project — `go build` / `cargo` / a Makefile is far
     less overhead. Bazel's hermeticity + BUILD-file + remote-cache machinery is a
     tax you only recoup at monorepo scale; and if your builds can't be made
     hermetic, its guarantees evaporate.

## Day 02 — Make / Gradle / Buck
- Q: How does Make decide what to rebuild, in one sentence?
  A: It rebuilds a target iff a prerequisite's MODIFICATION TIME (mtime) is NEWER
     than the target's, walking the dependency DAG bottom-up. The whole model is a
     timestamp comparison.
- Q: mtime is only a PROXY for "content changed" — name the ways it leaks.
  A: Restore an OLDER file (old mtime) whose content differs -> Make thinks it's up
     to date -> STALE build. `touch` with no content change -> needless rebuild.
     Clock skew across machines/NFS -> mtime comparisons lie. And Make tracks
     NEITHER content NOR the command/flags, so a flag change keeps a stale binary.
- Q: Where does Gradle sit between Make and Bazel?
  A: In between: it models a TASK GRAPH (DAG of tasks with inputs/outputs), uses
     UP-TO-DATE checks on input/output HASHES (not just mtime), and has a BUILD
     CACHE keyed by those hashes so outputs are reused across builds/machines. A
     daemon avoids JVM startup. Rich but heavier; dominant in the JVM world.
- Q: Where do Buck/Buck2 sit, and whose model do they share?
  A: At the content-addressed end with Bazel: a DAG of targets, hashed inputs,
     hermetic actions, remote cache/execution. Same philosophy as Bazel, different
     ecosystem (Meta's).
- Q: State the full spectrum and which way correctness vs simplicity move.
  A: Make (mtime, no command tracking) < Gradle (task graph + hashes + build cache)
     < Bazel/Buck (content digests + hermetic sandbox + remote cache). Moving
     right, CORRECTNESS and CACHEABILITY rise; SIMPLICITY falls.
- Q: What audit reveals a lying incrementality model, and what habit signals
     distrust of it?
  A: A "clean build == incremental build" audit — if a from-scratch build differs
     from an incremental one, the staleness model is wrong (the classic Make
     symptom). Frequent `make clean` is the team-habit proxy: people nuke the cache
     because it's been wrong.
- Q: Pick the tool by scale — one line each.
  A: Make for small/medium single-language work and command orchestration (zero
     install, everyone reads it); Gradle in the JVM ecosystem (Android/Kotlin/Java,
     multi-module, plugin + cache payoff); Bazel/Buck when a wrong incremental
     build at monorepo scale is expensive enough to justify the hermetic,
     remotely-cached machinery.

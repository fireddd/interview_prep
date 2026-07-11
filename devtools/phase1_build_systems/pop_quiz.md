# Pop Quiz — Developer Tooling, Phase 1: Build Systems

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech build_systems`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Bazel — `day_01_bazel.py`
1. What three ideas let a build system rebuild a one-line change in seconds instead of rebuilding everything?
2. What exactly goes into a Bazel action's cache key, and why is it called "content addressing" (contrast with Make)?
3. Explain how a one-line edit to `lib/auth.py` "ripples" through the graph, and why an untouched sibling like `lib/util` is a cache hit.
4. What is hermeticity, what two rules does it impose on an action, and why is it the precondition for a trustworthy cache?
5. Give a concrete example of a NON-hermetic action and the exact wrong outcome it causes.
6. Why can a Bazel cache be shared across the whole team and CI, and what does remote EXECUTION add on top of remote caching?
7. What are the two headline health signals for a build system, and what does a sudden drop in cache hit rate usually mean?
8. When would you NOT introduce Bazel, and why?

## Make / Gradle / Buck — `day_02_make_gradle_buck.py`
1. How does Make decide whether to rebuild a target? State the whole model in one sentence.
2. Give a concrete case where Make builds the WRONG thing, and one where it does needless work.
3. Make tracks neither of two things that affect a build's output — name them and give the failure each causes.
4. Where does Gradle sit between Make and Bazel — what does it key staleness on, and what does its build cache buy?
5. Where does Buck/Buck2 sit on the spectrum, and whose philosophy does it share?
6. Order Make, Gradle, and Bazel/Buck on the correctness-vs-simplicity spectrum, and say which way each axis moves.
7. What audit tells you your incremental-build model is lying, and what team habit is a proxy for distrust of incrementality?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Bazel
1. A BUILD GRAPH (a DAG of actions/targets), CONTENT-ADDRESSED CACHING (each
   action cached under a hash of everything affecting its output), and
   HERMETICITY (actions read only declared inputs and are deterministic).
   Together they let an incremental change rebuild only what's affected, in
   seconds, CORRECTLY.
2. The key is a SHA digest of everything that can change the output: the CONTENT
   of every input file, the command line, the toolchain/flags, and each dep's
   OUTPUT digest. It's "content addressing" because it's the BYTES that matter,
   not a timestamp — contrast Make, which triggers on file mtime. Same digest ->
   reuse; changed digest -> rebuild.
3. Editing `lib/auth.py` changes `//lib:auth`'s input content, so its output
   digest changes; because `//app:server`'s key folds in its deps' output
   digests, the changed `//lib:auth` digest bumps `//app:server`'s key too — both
   rebuild. `//lib:util` was untouched, so its digest is stable and its key is
   unchanged -> cache hit, skipped. The change ripples DOWNSTREAM only.
4. Hermeticity means an action may read ONLY its declared inputs (Bazel sandboxes
   it) and must be DETERMINISTIC (same inputs -> same output). That makes the
   cache key a COMPLETE description of the output, which is exactly what makes
   caching (and remote caching) correct — nothing outside the key can change the
   result.
5. An action that secretly reads the system clock (or the network, or an
   undeclared file): its output changes with the clock but its cache key does
   NOT. So the key looks unchanged, a real change is served a STALE cache hit,
   and you get a wrong incremental build — a shared cache would hand out Monday's
   bytes on Tuesday.
6. Because cache keys are CONTENT digests, not machine-local paths or timestamps:
   if CI (or a teammate) already built target X at digest D, your local build at
   the same D downloads the output instead of recompiling. Remote EXECUTION goes
   further — it ships the actions themselves to a worker farm to run thousands in
   parallel.
7. CACHE HIT RATE (local + remote) and BUILD TIME / CRITICAL-PATH length (the
   longest dependency chain caps how fast any build can go). A sudden hit-rate
   drop usually means a determinism/hermeticity regression (a non-hermetic action
   or a volatile input like a timestamp baked into outputs), so CI slows even
   though code barely changed.
8. A small single-language project — `go build` / `cargo` / a Makefile is far
   less overhead. Bazel's power (hermeticity, BUILD files for everything, remote
   cache) is a tax you only recoup at MONOREPO scale; also avoid it if your builds
   aren't hermetic and can't be made so, since the guarantees then evaporate.

## Make / Gradle / Buck
1. Make rebuilds a target iff a prerequisite's MODIFICATION TIME (mtime) is NEWER
   than the target's mtime, walking the dependency DAG bottom-up. That's the whole
   model: compare timestamps.
2. WRONG build: restore an OLDER source file (old mtime) whose CONTENT differs
   over a newer target — Make sees the prereq as older, thinks it's up to date,
   and keeps a stale binary. NEEDLESS work: `touch` a file (bumps mtime, no
   content change) and Make rebuilds for nothing.
3. Make tracks neither the CONTENT (only mtime, a proxy for "changed") nor the
   COMMAND/flags. Content: restoring an old file or clock skew across machines/NFS
   makes mtime comparisons lie -> stale or spurious rebuilds. Command: change a
   compiler flag (-O0 -> -O2) with no file edit and Make does nothing -> a binary
   built with the wrong flags.
4. In between: Gradle models a TASK GRAPH (DAG of tasks with inputs/outputs) and
   uses UP-TO-DATE checks based on input/output HASHES (not just mtime), plus a
   BUILD CACHE keyed by those hashes. The cache lets it reuse task outputs across
   builds and machines — closer to Bazel — with a daemon to avoid JVM startup.
5. Buck/Buck2 (Meta) sits with Bazel at the content-addressed end: a DAG of
   targets, hashed inputs, hermetic actions, remote cache/execution — same
   philosophy as Bazel, different ecosystem.
6. Make (mtime, no command tracking) < Gradle (task graph + input/output hashes +
   build cache) < Bazel/Buck (content digests + hermetic sandbox + remote cache).
   As you move right, CORRECTNESS and CACHEABILITY go UP and SIMPLICITY goes DOWN.
7. A "clean build == incremental build" audit: if a from-scratch build differs
   from an incremental one, your staleness model is lying (the classic Make
   symptom). The team-habit proxy is frequent `make clean` — people nuke the cache
   because they've been burned by wrong incremental builds.

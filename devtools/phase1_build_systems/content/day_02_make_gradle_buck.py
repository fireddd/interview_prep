"""
=============================================================================
Day 02 — Make, Gradle, Buck: Timestamps vs Content, and the Task Graph
=============================================================================

Probed at: any backend/infra loop that asks "how does an incremental build decide
what's stale?" Make is the tool everyone has used and the one whose model is worth
understanding precisely — because its TIMESTAMP-based staleness has famous failure
modes that content-addressed systems (Bazel/Buck, Day 01) exist to fix. Gradle
sits in between with a task graph + a content cache.

This file SIMULATES the staleness decision in one Python process. No real make/
gradle. The point is to make the TIMESTAMP-vs-CONTENT difference concrete and to
show the exact bug timestamps produce — then how content hashing fixes it.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
MAKE: you write RULES — `target: prerequisites` + a recipe. Make rebuilds a target
iff any prerequisite's MODIFICATION TIME (mtime) is NEWER than the target's mtime.
That's the whole model: compare timestamps, walk the dependency DAG bottom-up.
  app: main.o util.o        # if main.o or util.o is newer than app, relink
  main.o: main.c            # if main.c is newer than main.o, recompile

It's brilliant in its simplicity and it's everywhere. But mtime is a PROXY for
"did the content change", and the proxy leaks:
  - RESTORE AN OLD VERSION: `git checkout` an older main.c whose mtime is now NEW
    -> Make sees new mtime, rebuilds correctly. But copy a file preserving an OLD
    mtime over a newer target and Make thinks it's up to date -> STALE build.
  - TOUCH without changing content -> needless rebuild (false positive).
  - CLOCK SKEW across machines/NFS -> mtime comparisons lie -> wrong staleness.
  - Doesn't track the COMMAND or FLAGS: change a compiler flag, mtimes unchanged,
    Make does nothing -> stale binary built with old flags.

GRADLE: models the build as a TASK GRAPH (a DAG of tasks with inputs/outputs).
It uses UP-TO-DATE checks based on input/output HASHES (not just mtime) and a
BUILD CACHE keyed by those hashes — closer to Bazel. Incremental, cacheable, with
a daemon to avoid JVM startup. Rich but heavier; dominant in the JVM world.

BUCK / BUCK2 (Meta): content-addressed like Bazel — a DAG of targets, hashed
inputs, remote cache/execution. Same philosophy as Day 01; different ecosystem.

The spectrum:
  Make (mtime, no command tracking)  <  Gradle (input/output hashes + cache)
     <  Bazel/Buck (content digests + hermetic sandbox + remote cache)
Correctness and cacheability go UP; simplicity goes DOWN.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- MAKE: small/medium single-language projects, C/C++ glue, "run these commands in
  dependency order" orchestration, Makefiles as a task runner. Ubiquitous, zero
  install, everyone can read it.
- GRADLE: JVM projects (Android, Kotlin, Java) where its plugin ecosystem, task
  graph, and build cache pay off; multi-module builds.
- BUCK/BAZEL: large polyglot monorepos needing hermetic, remotely-cached builds.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- Don't trust MAKE for correctness-critical incremental builds across machines or
  when flags/toolchains change — it tracks neither content nor the command. Use a
  content-addressed system if a wrong incremental build is expensive.
- Don't reach for GRADLE/BAZEL on a tiny script project — the daemon/BUILD-file
  overhead isn't worth it; a Makefile or the native tool is simpler.
- Don't hand-roll your own build DAG when a mature tool exists — you'll reinvent
  staleness bugs the tools already solved.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- Incremental build correctness: "clean build == incremental build" audits. If a
  from-scratch build differs from an incremental one, your staleness model is
  lying (the classic Make symptom).
- Cache hit rate (Gradle build cache / Bazel) and unnecessary-rebuild rate.
- Build time distribution and the critical path (same as Day 01).
- Frequency of "make clean" in the team's habits — a proxy for distrust of
  incrementality (people nuke the cache because it's been wrong).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How does Make decide what to rebuild?"
A: Timestamp comparison: rebuild a target iff a prerequisite's mtime is newer than
   the target's, walking the dependency DAG. Simple, but mtime only proxies for
   "content changed".

Q: "Give me a case where Make builds the WRONG thing."
A: Restore an older source file with an older mtime over a newer object, or change
   a compiler flag (mtimes unchanged) — Make sees nothing stale and keeps a
   binary that doesn't match the sources/flags.

Q: "How do Bazel/Gradle fix that?"
A: They key staleness/caching on CONTENT hashes of inputs AND the command/flags,
   not mtime — so a real change is always detected and an unchanged file never
   triggers a rebuild, even across machines.

Q: "Make vs Gradle vs Bazel in one line each?"
A: Make = mtime rules, simplest. Gradle = task graph + hash-based up-to-date +
   build cache, JVM-centric. Bazel/Buck = hermetic, content-addressed, remotely
   cacheable at monorepo scale.
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real make/gradle)
# =============================================================================
# A file has (content, mtime). Two staleness strategies decide "rebuild?":
#   make_is_stale:    target rebuilds iff a prereq mtime > target mtime.
#   content_is_stale: target rebuilds iff the hash of (prereq contents + command)
#                     differs from what was recorded at the last build.


@dataclass
class File:
    content: str
    mtime: int          # logical clock tick, not wall time


def make_is_stale(target_mtime: int, prereq_mtimes: list[int]) -> bool:
    """Make's rule: stale iff any prerequisite is NEWER than the target."""
    return any(p > target_mtime for p in prereq_mtimes)


def content_key(prereq_contents: list[str], command: str) -> str:
    """Bazel/Gradle-style key: hash of input CONTENT plus the command/flags."""
    h = hashlib.sha256()
    h.update(command.encode())
    for c in prereq_contents:
        h.update(b"\x00")
        h.update(c.encode())
    return h.hexdigest()


def content_is_stale(recorded_key: str | None, prereq_contents: list[str],
                     command: str) -> bool:
    """Content model: stale iff the current key differs from the recorded one."""
    return recorded_key != content_key(prereq_contents, command)


# --- Demos ------------------------------------------------------------------

def demo_make_normal_case() -> None:
    print("Demo 1: Make's happy path — newer prerequisite triggers a rebuild")
    # target 'app.o' built at t=5 from 'app.c'.
    target_mtime = 5
    # Edit app.c at t=7 -> newer than target -> stale -> rebuild. Correct.
    assert make_is_stale(target_mtime, prereq_mtimes=[7]) is True
    # No edit (app.c mtime 3, older) -> up to date -> skip. Correct.
    assert make_is_stale(target_mtime, prereq_mtimes=[3]) is False
    print("  edit newer than target -> rebuild; older -> skip (correct here)")
    print("  [ok] timestamps work in the common forward-editing case")


def demo_make_stale_bug() -> None:
    print("\nDemo 2: Make's FAMOUS bug — restore an old file, get a stale build")
    # target 'app.o' built at t=10 from app.c. Now we restore an OLDER app.c
    # (e.g. checkout/copy that preserves an old mtime = 4) whose CONTENT differs.
    target_mtime = 10
    restored_old = File(content="old-but-different", mtime=4)
    # Make: prereq mtime 4 < target 10 -> "up to date" -> does NOT rebuild.
    stale_by_make = make_is_stale(target_mtime, [restored_old.mtime])
    assert stale_by_make is False                      # Make wrongly skips!
    # Content model: the recorded key was for the NEW content; old content differs
    # -> detected as stale -> rebuild. Correct.
    recorded = content_key(["new-content"], "cc")
    stale_by_content = content_is_stale(recorded, [restored_old.content], "cc")
    assert stale_by_content is True
    print(f"  Make says stale? {stale_by_make}  (WRONG — keeps a stale binary)")
    print(f"  content model says stale? {stale_by_content}  (correct — rebuilds)")
    print("  [ok] mtime only proxies for 'changed'; content hashing is exact")


def demo_flag_change() -> None:
    print("\nDemo 3: change a compiler FLAG — Make misses it, content catches it")
    # Same sources, but the command/flags change (-O0 -> -O2). No file mtime moved.
    recorded = content_key(["src"], "cc -O0")
    # Make tracks no command at all -> sees no newer prereq -> skips (stale binary).
    make_rebuilds = make_is_stale(target_mtime=10, prereq_mtimes=[3])
    assert make_rebuilds is False
    # Content key includes the command -> different -> rebuild.
    content_rebuilds = content_is_stale(recorded, ["src"], "cc -O2")
    assert content_rebuilds is True
    print(f"  flag -O0 -> -O2: Make rebuilds? {make_rebuilds} (misses it); "
          f"content? {content_rebuilds}")
    print("  [ok] the COMMAND is part of the content key; Make ignores it entirely")


def demo_no_false_rebuild() -> None:
    print("\nDemo 4: `touch` with no content change — content model skips correctly")
    # touch bumps mtime without changing bytes. Make would rebuild (false positive).
    make_rebuilds = make_is_stale(target_mtime=5, prereq_mtimes=[9])   # touched
    assert make_rebuilds is True                        # needless rebuild
    # Content model: same bytes + same command -> same key -> skip. No wasted work.
    recorded = content_key(["same"], "cc")
    content_rebuilds = content_is_stale(recorded, ["same"], "cc")
    assert content_rebuilds is False
    print(f"  after touch: Make rebuilds? {make_rebuilds} (wasteful); "
          f"content? {content_rebuilds} (skips)")
    print("  [ok] content addressing avoids BOTH stale builds and needless rebuilds")


def main() -> None:
    demo_make_normal_case()
    demo_make_stale_bug()
    demo_flag_change()
    demo_no_false_rebuild()
    print("\nAll demos passed (in-process staleness model — not real make/gradle).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - MAKE decides staleness by TIMESTAMP: rebuild a target iff a prerequisite's
#   mtime is newer, walking the dependency DAG. Simple and universal.
# - mtime is only a PROXY for "content changed", and it leaks: restoring an older
#   file (old mtime) hides a real change -> STALE build; `touch` forces a needless
#   rebuild; clock skew across machines/NFS lies; and Make tracks NEITHER content
#   NOR the command/flags, so a flag change silently keeps a stale binary.
# - CONTENT-ADDRESSED systems (Bazel/Buck) and hash-based up-to-date checks
#   (Gradle) key staleness/caching on hashes of input CONTENT + the command, so a
#   real change is always caught and an unchanged file never rebuilds — even across
#   machines (which is why the cache is shareable).
# - The spectrum: Make (mtime, simplest) < Gradle (task graph + hashes + build
#   cache, JVM) < Bazel/Buck (hermetic, content-addressed, remote cache, monorepo).
#   Correctness/cacheability rise; simplicity falls.
# - Pick by scale: a Makefile for small single-language work; Gradle in the JVM
#   ecosystem; Bazel/Buck when a wrong incremental build at monorepo scale is
#   expensive enough to justify the overhead.
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - GNU Make Manual — "How make Works": the mtime staleness rule, walked
#   bottom-up over the prerequisite DAG —
#   https://www.gnu.org/software/make/manual/html_node/How-Make-Works.html
# - Gradle Docs — Incremental Build & Up-to-date Checks: hashing task
#   inputs/outputs instead of trusting timestamps —
#   https://docs.gradle.org/current/userguide/incremental_build.html
# - Gradle Docs — Build Cache: reusing task outputs keyed by input hashes
#   across builds and machines —
#   https://docs.gradle.org/current/userguide/build_cache.html
# - Buck2 Docs — "Why Buck2": Meta's content-addressed, remotely-executed
#   successor to Buck and how it compares —
#   https://buck2.build/docs/about/why/
# =============================================================================

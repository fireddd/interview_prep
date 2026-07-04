"""
Exercise — Day 02: Make vs content — the staleness decision (and its bug)

Asked (in various forms) at: any backend/infra loop on incremental builds.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement both staleness models and the bug that separates them:
  1. make_stale(target_mtime, prereq_mtimes) -> True if any prereq is NEWER.
  2. content_stale(recorded_key, contents, command) -> True if the content key
     differs from the recorded one.
  3. content_key(contents, command) -> stable hash of input content + command.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is Make's staleness rule?
Q2. Give a case where Make keeps a STALE build.
Q3. Why does a compiler-flag change fool Make but not a content model?
Q4. Why does `touch` cause a needless Make rebuild but not a content rebuild?
Q5. Where do Gradle and Bazel sit on the timestamp->content spectrum?

--- ANSWERS ---
A1. Rebuild a target iff any prerequisite's mtime is newer than the target's.
A2. Restore an OLDER source file (old mtime) whose content differs — Make sees an
    older prereq, thinks it's up to date, and skips the rebuild.
A3. Make tracks neither content nor the command; a flag change moves no mtime. A
    content key includes the command, so it changes and forces a rebuild.
A4. touch bumps mtime with no content change -> Make rebuilds; a content key is
    unchanged -> content model skips.
A5. Gradle uses input/output hashes + a build cache; Bazel uses content digests +
    a hermetic sandbox — both content-based, unlike Make's mtime.

=============================================================================
YOUR TASK
=============================================================================
1. content_key(contents, command): stable hash of the command + each content.
2. make_stale(target_mtime, prereq_mtimes): any prereq mtime > target mtime.
3. content_stale(recorded_key, contents, command): recorded_key != content_key(...).
"""

from __future__ import annotations

import hashlib


def content_key(contents: list, command: str) -> str:
    # TODO(you)
    raise NotImplementedError


def make_stale(target_mtime: int, prereq_mtimes: list) -> bool:
    # TODO(you)
    raise NotImplementedError


def content_stale(recorded_key, contents: list, command: str) -> bool:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_content_key(contents, command):
    h = hashlib.sha256()
    h.update(command.encode())
    for c in contents:
        h.update(b"\x00"); h.update(str(c).encode())
    return h.hexdigest()


def _ref_make_stale(target_mtime, prereq_mtimes):
    return any(p > target_mtime for p in prereq_mtimes)


def _ref_content_stale(recorded_key, contents, command):
    return recorded_key != _ref_content_key(contents, command)


# =============================================================================
# TESTS
# =============================================================================

def _run(key_fn, make_fn, content_fn) -> None:
    # Normal case: newer prereq -> both agree it's stale.
    assert make_fn(5, [7]) is True
    assert make_fn(5, [3]) is False

    # The stale-build bug: restored older file (mtime 4 < target 10) with NEW content.
    recorded = key_fn(["new"], "cc")
    assert make_fn(10, [4]) is False              # Make WRONGLY skips
    assert content_fn(recorded, ["old-different"], "cc") is True   # content catches it

    # Flag change: mtimes unmoved, but command differs.
    rec = key_fn(["src"], "cc -O0")
    assert make_fn(10, [3]) is False              # Make misses it
    assert content_fn(rec, ["src"], "cc -O2") is True

    # touch: newer mtime, identical content+command.
    assert make_fn(5, [9]) is True                # needless rebuild
    rec2 = key_fn(["same"], "cc")
    assert content_fn(rec2, ["same"], "cc") is False


def tests() -> None:
    _run(_ref_content_key, _ref_make_stale, _ref_content_stale)
    try:
        _run(content_key, make_stale, content_stale)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

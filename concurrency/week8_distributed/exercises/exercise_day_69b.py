"""
Exercise -- Day 69b: Raft AppendEntries and Log Repair

Day 69b covered the internals of Raft's log replication. The single most
probed piece in DE Shaw / Five Rings style interviews is the AppendEntries
CONSISTENCY CHECK: a follower must reject entries that don't extend a prefix
it already agrees with, and the leader must back off nextIndex until the logs
match, truncating the follower's divergent tail.

Here you implement that machinery yourself. Everything is deterministic --
no threads, no timing -- so the asserts pin down exact behavior.

A log is a list of LogEntry(term, command). Index 0 is the first entry;
prev_log_index == -1 means "before the start of the log" (always matches).
"""

from typing import NamedTuple, Optional


class LogEntry(NamedTuple):
    term: int
    command: str


# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

QUIZ_ANSWERS: dict[int, str] = {}

# Q1: A follower receives AppendEntries with prevLogIndex=4, prevLogTerm=3,
#     but its own log has length 3. What does it do?
#   a) Append the entries anyway to catch up
#   b) Reject -- it has no entry at index 4 to match against
#   c) Reject and delete its whole log
#   d) Accept but ignore the prevLogTerm field
QUIZ_ANSWERS[1] = "b"

# Q2: A follower's log entry at prevLogIndex has a DIFFERENT term than
#     prevLogTerm. The leader's correct response is to:
#   a) Increment nextIndex and retry
#   b) Decrement nextIndex for that follower and retry
#   c) Crash the follower
#   d) Commit the entry immediately
QUIZ_ANSWERS[2] = "b"

# Q3: An incoming entry conflicts with an existing follower entry (same index,
#     different term). The follower must:
#   a) Keep the existing entry, drop the incoming one
#   b) Delete the existing entry and everything after it, then append
#   c) Append the incoming entry at the end of the log
#   d) Reject the whole RPC
QUIZ_ANSWERS[3] = "b"

# Q4: When may a leader advance commitIndex to N?
#   a) As soon as it appends entry N to its own log
#   b) When N is stored on a majority AND log[N] is from the current term
#   c) When any single follower acknowledges N
#   d) When N is from any term and stored on a majority
QUIZ_ANSWERS[4] = "b"

# Q5: Why does the current-term restriction on commitIndex exist?
#   a) To make commits faster
#   b) An earlier-term entry on a majority can still be overwritten; only a
#      current-term entry on a majority is safe to commit (Raft Figure 8)
#   c) To reduce network traffic
#   d) It does not exist; any majority-replicated entry is committable
QUIZ_ANSWERS[5] = "b"


# ---------------------------------------------------------------------------
# Exercise 1 -- Follower side: AppendEntries consistency check
# ---------------------------------------------------------------------------
# Implement the follower's handling of an AppendEntries RPC.
#
# Steps (Raft Section 5.3):
#   1. If prev_log_index >= 0: the follower's log MUST contain an entry at
#      prev_log_index whose term == prev_log_term. If not (log too short OR
#      term mismatch), return (False, log) unchanged -- REJECT.
#   2. Splice `entries` in starting at prev_log_index + 1. For each incoming
#      entry: if an existing entry occupies that slot with a DIFFERENT term,
#      delete it and everything after, then append. If it's identical, leave
#      it (idempotent). Otherwise append.
#   3. Return (True, new_log).
#
# Return a NEW list; do not mutate the input `log`.

def append_entries(log: list[LogEntry],
                   prev_log_index: int,
                   prev_log_term: int,
                   entries: list[LogEntry]) -> tuple[bool, list[LogEntry]]:
    """Return (success, resulting_log). success=False leaves the log unchanged."""

    # ╔═══════════════════════════════════════════════════════════════════╗
    # ║                    STOP — SOLUTIONS BELOW                          ║
    # ║   Try all exercises above before scrolling past this point.        ║
    # ╚═══════════════════════════════════════════════════════════════════╝

    # -- SOLUTION START --
    # (1) Consistency check.
    if prev_log_index >= 0:
        if prev_log_index >= len(log):
            return False, log            # our log is too short
        if log[prev_log_index].term != prev_log_term:
            return False, log            # term mismatch at the join point

    # (2) Splice, truncating on the first real conflict.
    new_log = list(log)
    insert_at = prev_log_index + 1
    for offset, entry in enumerate(entries):
        pos = insert_at + offset
        if pos < len(new_log):
            if new_log[pos].term != entry.term:
                del new_log[pos:]        # conflict -> drop this slot and the rest
                new_log.append(entry)
            # else identical -> already present, skip (idempotent)
        else:
            new_log.append(entry)
    return True, new_log
    # -- SOLUTION END --


# ---------------------------------------------------------------------------
# Exercise 2 -- Leader side: replicate with nextIndex backoff
# ---------------------------------------------------------------------------
# Given the leader's full log, a follower's (possibly divergent) log, and the
# leader's current guess for next_index (start it at len(leader_log)), drive
# AppendEntries repeatedly:
#   - Compute prev_log_index = next_index - 1 and the matching prev_log_term
#     from the LEADER's log (term 0 if prev_log_index < 0).
#   - Call append_entries on the follower with entries = leader_log[next_index:].
#   - On success: return (repaired_follower_log, attempts).
#   - On failure: decrement next_index (floor at 0) and retry.
# next_index reaches 0 -> prev_log_index -1 -> always matches -> terminates.

def replicate_until_matched(leader_log: list[LogEntry],
                            follower_log: list[LogEntry],
                            next_index: int) -> tuple[list[LogEntry], int]:
    """Return (repaired_follower_log, num_attempts)."""

    # -- SOLUTION START --
    attempts = 0
    current = follower_log
    while True:
        attempts += 1
        prev_index = next_index - 1
        prev_term = leader_log[prev_index].term if prev_index >= 0 else 0
        entries = leader_log[next_index:]
        ok, current = append_entries(current, prev_index, prev_term, entries)
        if ok:
            return current, attempts
        next_index = max(0, next_index - 1)
    # -- SOLUTION END --


# ---------------------------------------------------------------------------
# Exercise 3 -- Commit index advancement (majority + current term)
# ---------------------------------------------------------------------------
# match_index[i] is the highest log index known replicated on follower i.
# The leader itself holds every entry. Return the highest index N such that:
#   (a) log[N].term == current_term, AND
#   (b) a MAJORITY of the cluster has match_index >= N (count the leader).
# Return -1 if no such N exists. cluster_size counts ALL nodes incl. leader.

def advance_commit_index(leader_log: list[LogEntry],
                         match_index: list[int],
                         current_term: int,
                         cluster_size: int) -> int:
    """Return the new commitIndex (highest safely committable index), or -1."""

    # -- SOLUTION START --
    for n in range(len(leader_log) - 1, -1, -1):
        if leader_log[n].term != current_term:
            continue                     # only current-term entries directly
        count = 1                        # the leader stores every entry
        for m in match_index:
            if m >= n:
                count += 1
        if count > cluster_size // 2:
            return n
    return -1
    # -- SOLUTION END --


# ---------------------------------------------------------------------------
# Solutions summary
# ---------------------------------------------------------------------------
# Ex 1: Reject unless the follower has a matching entry at prevLogIndex. Then
#   splice new entries, truncating only on a genuine term conflict so a stale
#   or duplicate RPC can never erase committed entries.
# Ex 2: Optimistically start nextIndex at the leader's log end; each rejection
#   walks it back one slot until the prefixes agree, then the divergent tail
#   is shipped in one accepting round.
# Ex 3: A leader commits index N only when N is on a majority AND log[N] is
#   from the current term; earlier-term entries commit indirectly beneath it.

if __name__ == "__main__":
    print("=" * 60)
    print("Day 69b -- Raft AppendEntries and Log Repair")
    print("=" * 60)

    print("\nQUIZ ANSWERS:")
    for q, a in sorted(QUIZ_ANSWERS.items()):
        print(f"  Q{q}: {a}")

    print("\n--- Exercise 1: AppendEntries consistency check ---")
    base = [LogEntry(1, "a"), LogEntry(1, "b")]
    # Reject: log too short at prevLogIndex.
    ok, out = append_entries(base, prev_log_index=4, prev_log_term=1,
                             entries=[LogEntry(2, "c")])
    assert ok is False and out == base, "must reject when log is too short"
    # Reject: term mismatch at prevLogIndex.
    ok, out = append_entries(base, prev_log_index=1, prev_log_term=2,
                             entries=[LogEntry(2, "c")])
    assert ok is False and out == base, "must reject on prevLogTerm mismatch"
    # Accept + truncate a conflicting tail.
    diverged = [LogEntry(1, "a"), LogEntry(1, "b"),
                LogEntry(2, "x"), LogEntry(2, "y")]
    ok, out = append_entries(diverged, prev_log_index=1, prev_log_term=1,
                             entries=[LogEntry(3, "c"), LogEntry(3, "d")])
    assert ok is True, "must accept when prevLog matches"
    assert out == [LogEntry(1, "a"), LogEntry(1, "b"),
                   LogEntry(3, "c"), LogEntry(3, "d")], "conflicting tail must be replaced"
    # Idempotent: re-applying identical entries is a no-op.
    ok, out2 = append_entries(out, prev_log_index=1, prev_log_term=1,
                              entries=[LogEntry(3, "c"), LogEntry(3, "d")])
    assert ok is True and out2 == out, "identical re-apply must be idempotent"
    print("  PASSED")

    print("\n--- Exercise 2: Leader backoff repairs a divergent follower ---")
    leader_log = [LogEntry(1, "x=1"), LogEntry(1, "y=2"), LogEntry(2, "x=3"),
                  LogEntry(3, "z=4"), LogEntry(3, "y=9")]
    follower_log = [LogEntry(1, "x=1"), LogEntry(1, "y=2"),
                    LogEntry(1, "w=7"), LogEntry(1, "w=8")]  # stale term-1 tail
    print(f"  BEFORE follower: {[ (e.term, e.command) for e in follower_log ]}")
    repaired, attempts = replicate_until_matched(
        leader_log, follower_log, next_index=len(leader_log))
    print(f"  AFTER  follower: {[ (e.term, e.command) for e in repaired ]}")
    print(f"  AppendEntries attempts (backoff): {attempts}")
    assert repaired == leader_log, "follower must be repaired to equal leader"
    assert attempts == 4, f"expected 4 attempts (3 decrements), got {attempts}"
    print("  PASSED")

    print("\n--- Exercise 3: Commit index (majority + current term) ---")
    # 5-node cluster, current term 3. Leader + 2 followers have the full log.
    ci = advance_commit_index(leader_log, match_index=[4, 4, -1, -1],
                              current_term=3, cluster_size=5)
    assert ci == 4, f"top current-term entry on majority commits; got {ci}"
    # Only the leader has the current-term entries -> nothing new commits.
    ci = advance_commit_index(leader_log, match_index=[1, 1, -1, -1],
                              current_term=3, cluster_size=5)
    assert ci == -1, f"no current-term entry on a majority yet; got {ci}"
    # A term-2 entry on a majority is NOT directly committable at term 3.
    ci = advance_commit_index(leader_log[:3], match_index=[2, 2, -1, -1],
                              current_term=3, cluster_size=5)
    assert ci == -1, f"earlier-term entry must not commit directly; got {ci}"
    print("  PASSED")

    print("\nAll exercises completed.")

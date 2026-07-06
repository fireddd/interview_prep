"""
Exercise — Day 40: Delta Internals — log folding, commit conflicts, Z-order,
file skipping

Asked (in various forms) at: Databricks (the deep round), Netflix, Uber.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the four mechanisms under a Delta table:
  1. fold_log(commits, version) — table state at a version = fold of actions.
  2. conflict(my_op, my_read_files, winner) — the loser's reconcile decision.
  3. interleave_bits(x, y, bits) — the Z-order curve.
  4. prune_files(file_stats, col, lo, hi) — data skipping off add-action stats.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What single primitive makes a Delta commit atomic, and what breaks on a
    store that lacks it?
Q2. Two writers both prepare version N+1. Walk the loser's exact steps for
    (a) a blind append, (b) a DELETE whose files the winner compacted.
Q3. Why does OPTIMIZE mark its adds/removes dataChange=false, and who cares?
Q4. Why can a table linearly sorted on x not prune files for a filter on y —
    and how does interleaving bits fix it?
Q5. Time travel to version V: what do you replay, and what caps the replay cost?

--- ANSWERS ---
A1. Atomic create-if-absent of _delta_log/N+1.json. Without it (pre-2024 S3),
    two writers can both think they created N+1 — you need an external
    coordinator (e.g. DynamoDB LogStore) to serialize commits.
A2. (a) put_if_absent fails; read winner's actions; append read nothing, so no
    conflict -> retry the same actions at N+2. (b) winner's removes intersect
    the DELETE's read files -> ConcurrentDelete -> abort loudly (a retry would
    delete from files that no longer exist / double-apply).
A3. It rewrote the SAME rows (rearrangement, not new data). Streaming readers
    of the change feed skip dataChange=false commits — otherwise compaction
    would replay the whole table into every downstream consumer.
A4. Files hold contiguous x-ranges, so each file spans ~the full y range:
    every file's y-[min,max] overlaps every y-predicate. Interleaving x and y
    bits makes file boundaries tile BOTH dimensions, so min/max prunes on each.
A5. Fold actions from the newest checkpoint <= V through V's commit. The
    checkpoint (every ~10 commits) caps replay at O(tail), not O(history).

=============================================================================
YOUR TASK
=============================================================================
1. fold_log(commits, version): commits[v] is a list of actions, each
   {"add": path} or {"remove": path}. Return the live set of paths after
   folding commits 0..version inclusive.
2. conflict(my_op, my_read_files, winner): winner is a list of actions with
   {"remove": path} / {"add": (path, data_change)}. Return one of:
   "retry"              — safe to re-attempt at the next version
   "concurrent_delete"  — a file in my_read_files was removed by the winner
   "concurrent_append"  — my_op == "delete" and winner added data_change files
   Rules: "append" always retries; check delete-conflict before append-conflict.
3. interleave_bits(x, y, bits): bit i of x -> bit 2i, bit i of y -> bit 2i+1.
4. prune_files(file_stats, col, lo, hi): file_stats maps path ->
   {"min": {...}, "max": {...}}; return (read_paths_sorted, skipped_count)
   for lo <= col <= hi.
"""

from __future__ import annotations


def fold_log(commits: list[list[dict]], version: int) -> set:
    # TODO(you)
    raise NotImplementedError


def conflict(my_op: str, my_read_files: set, winner: list[dict]) -> str:
    # TODO(you)
    raise NotImplementedError


def interleave_bits(x: int, y: int, bits: int = 16) -> int:
    # TODO(you)
    raise NotImplementedError


def prune_files(file_stats: dict, col: str, lo, hi) -> tuple[list, int]:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_fold_log(commits, version):
    live: set = set()
    for actions in commits[:version + 1]:
        for a in actions:
            if "add" in a:
                live.add(a["add"])
            elif "remove" in a:
                live.discard(a["remove"])
    return live


def _ref_conflict(my_op, my_read_files, winner):
    if my_op == "append":
        return "retry"                      # blind append read nothing
    removed = {a["remove"] for a in winner if "remove" in a}
    if my_read_files & removed:
        return "concurrent_delete"
    added_data = any("add" in a and a["add"][1] for a in winner)
    if my_op == "delete" and added_data:
        return "concurrent_append"
    return "retry"


def _ref_interleave_bits(x, y, bits=16):
    z = 0
    for i in range(bits):
        z |= ((x >> i) & 1) << (2 * i)
        z |= ((y >> i) & 1) << (2 * i + 1)
    return z


def _ref_prune_files(file_stats, col, lo, hi):
    read, skipped = [], 0
    for path in sorted(file_stats):
        s = file_stats[path]
        if s["max"][col] < lo or s["min"][col] > hi:
            skipped += 1
        else:
            read.append(path)
    return read, skipped


# =============================================================================
# TESTS
# =============================================================================

def _run(fold_fn, conflict_fn, z_fn, prune_fn) -> None:
    commits = [
        [{"add": "f1"}, {"add": "f2"}],           # v0
        [{"add": "f3"}],                          # v1
        [{"remove": "f1"}, {"add": "f4"}],        # v2  (delete rewrote f1)
        [{"remove": "f2"}, {"remove": "f3"}, {"remove": "f4"}, {"add": "f5"}],  # v3 OPTIMIZE
    ]
    assert fold_fn(commits, 0) == {"f1", "f2"}
    assert fold_fn(commits, 1) == {"f1", "f2", "f3"}          # time travel
    assert fold_fn(commits, 2) == {"f2", "f3", "f4"}
    assert fold_fn(commits, 3) == {"f5"}

    optimize_won = [{"remove": "f2"}, {"add": ("f9", False)}]
    append_won = [{"add": ("f8", True)}]
    assert conflict_fn("append", set(), optimize_won) == "retry"
    assert conflict_fn("delete", {"f2"}, optimize_won) == "concurrent_delete"
    assert conflict_fn("delete", {"f7"}, append_won) == "concurrent_append"
    assert conflict_fn("optimize", {"f7"}, append_won) == "retry"  # compaction vs append: fine
    assert conflict_fn("optimize", {"f2"}, optimize_won) == "concurrent_delete"

    assert z_fn(0b11, 0b00, bits=2) == 0b0101       # x bits land in even slots
    assert z_fn(0b00, 0b11, bits=2) == 0b1010       # y bits land in odd slots
    assert z_fn(3, 5, bits=4) == 0b100111
    # locality: the four cells of the (0,0) 2x2 tile precede any cell with x,y >= 2
    tile = [z_fn(x, y, 4) for x in (0, 1) for y in (0, 1)]
    assert max(tile) < z_fn(2, 2, 4)

    stats = {
        "a": {"min": {"x": 0, "y": 0}, "max": {"x": 15, "y": 15}},
        "b": {"min": {"x": 16, "y": 0}, "max": {"x": 31, "y": 15}},
        "c": {"min": {"x": 0, "y": 16}, "max": {"x": 15, "y": 31}},
    }
    assert prune_fn(stats, "x", 0, 7) == (["a", "c"], 1)
    assert prune_fn(stats, "y", 0, 7) == (["a", "b"], 1)
    assert prune_fn(stats, "x", 100, 200) == ([], 3)


def tests() -> None:
    _run(_ref_fold_log, _ref_conflict, _ref_interleave_bits, _ref_prune_files)
    try:
        _run(fold_log, conflict, interleave_bits, prune_files)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()

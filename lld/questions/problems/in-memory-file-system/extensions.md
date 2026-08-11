# Extensions — In-Memory File System

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Symlink audit *(SDE-1)*

**Ask.** A dangling symlink is a legal, permitted state here — that is a design decision written
into the contract, not a bug. Which is exactly why an operator needs to ask "which of my links are
broken right now, and are any of them cycles?" before a deploy finds out for them.

**Requirements.**
1. Report every dangling link and every link that participates in a cycle.
2. Classify the two conditions separately — a loop is not the same failure as a missing target.
3. Do not follow links while walking; the walk is over the tree, and resolution is what is being
   audited.

**Contract delta.** None. `ls`, `stat` and `read` behave exactly as before.

**Why this tier.** `FSVisitor` is already the seam — a new traversal is a new visitor, and `File`,
`Directory` and `SymLink` are not touched, exactly as `DiskUsageVisitor` and `TreeVisitor` were
not allowed to touch them.

Solution: [`extension_1_symlink_audit.py`](extension_1_symlink_audit.py)

## Extension 2 — Atomic move *(Senior)*

**Ask.** `move` removes from the source directory and then adds to the destination. Both steps sit
inside one critical section, so no *reader* ever sees the gap — the original design got that right
and says so. The failure mode is not concurrency, it is failure:

```python
fs.write("/keep.txt", "payload")
fs.write("/taken.txt", "other")
fs.move("/keep.txt", "/taken.txt")   # FsExistsError from add()
```

The remove already happened. The caller catches the error and carries on believing nothing
changed — and `/keep.txt` is gone from the tree, its bytes hanging off a detached node.

**Requirements.**
1. Validate everything that can be validated *before* mutating anything.
2. A failed `move` leaves the tree byte-identical to before the call.
3. Add an atomic swap of two paths, which the base cannot express at all.

**Contract delta.** `move` gains an all-or-nothing guarantee it never had; error types are unchanged.

**Why this tier.** Failure atomicity is a different property from mutual exclusion, and conflating
the two is the mistake the base implementation makes.

Solution: [`extension_2_atomic_move.py`](extension_2_atomic_move.py)

## Extension 3 — Per-user disk quotas *(Staff)*

**Ask.** Every user gets a home under `/home/<user>` and a byte budget. Writes and links that would
exceed it are refused. Ten lines of bookkeeping — except for one thing:

```python
fs.write("/home/alice/data.bin", "x" * 40)
fs.link("/home/alice/data.bin", "/home/bob/shared.bin")
```

One inode. One set of 40 bytes. Two names, in two users' trees. Whose quota pays?

**Requirements.**
1. Refuse writes and links that would exceed a budget, naming who is over.
2. State what `disk_usage` now means.
3. Be order-independent: charges depend on the tree's shape, not on the sequence of operations.

**The tension.** There is no simply-correct answer, and all three candidates break something:

- **Charge both in full** — per-user usage now sums to more than the disk holds, so sizing a
  volume by adding quotas over-provisions.
- **Charge the creator** — Bob links Alice's file, pays nothing, and pins her bytes. When Alice
  unlinks her name the charge either evaporates (a two-command recipe for free storage) or
  silently transfers to Bob, who is now over quota for an operation he never performed.
- **Split by `size / nlink`** — quota stops being integral, everyone's usage shifts when an
  unrelated user links, and a chain of unlinks charges differently depending on its order.

The resolution taken is **charge every holder in full**: a quota bounds what you may *hold*, not
what you cost. That buys `usage(u) == disk_usage("/home/u")` exactly (quota accounting *is* `du`,
so the two can never disagree), no free-riding and no unbilled bytes, and order-independence.

The price is stated rather than hidden: a write through *Alice's* name can be refused because
*Bob* is near his limit — so the error names Bob, making the failure diagnosable. And
`disk_usage` is no longer additive across sibling subtrees; summing per-user `du` for a fleet
total now yields an upper bound, and callers must be told.

Solution: [`extension_3_disk_quotas.py`](extension_3_disk_quotas.py)

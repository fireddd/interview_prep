# In-Memory File System

> Build a file system that lives entirely in RAM: a tree of directories and files, path
> resolution with `.` and `..`, glob search, hard links and symlinks.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/in-memory-file-system)

## Problem

Model a POSIX-shaped file system with no disk behind it. Callers create directories, write and
read files, list, move, remove, and search with shell-style patterns. The tree is the obvious
part — directories contain other nodes, files are leaves — and it is the part candidates finish in
five minutes. The interesting parts are all in the details that make a file system a file system
rather than a nested dictionary.

The first is path resolution. A path is a string, and turning it into a node means splitting on
separators, handling absolute versus relative, collapsing `.`, walking `..` back up, and failing
with the *right* error when a component in the middle turns out to be a file rather than a
directory. It is worth a class of its own, because every operation goes through it and because
symlinks make it recursive.

The second is the distinction between a name and a file. On a real system, a directory entry
points at an inode, and the inode owns the bytes. Two entries can point at the same inode — that
is a hard link, and it is why deleting a file is called `unlink`: you remove one name, and the
content survives until the last name is gone. Model files as content-owning nodes and hard links
are impossible; model an inode with a reference count and they fall out for free, along with the
subtlety that `du` must count a shared inode once even though it appears twice in the listing.
Symlinks are the opposite: they store a path string, they can dangle, and two of them can point
at each other, so resolution needs a hop budget or it hangs.

## Requirements

### Functional

1. `mkdir` with an optional `parents` flag, `ls`, and `rmdir` with an optional `recursive` flag.
2. `write` (truncate or append) and `read`, creating the file if it does not exist.
3. Path resolution handles absolute paths, `.`, `..`, and reports specific errors per failure.
4. `link` creates a hard link: a second name for one inode, with a live link count.
5. `unlink` removes one name and only destroys content when the last link goes.
6. `symlink` creates a soft link that resolves lazily, may dangle, and cannot loop forever.
7. `move` renames or relocates any node, including a whole subtree.
8. `glob` supports `?`, `*` (within one segment) and `**` (spanning directories).
9. `stat` returns size, kind, link count and timestamps, with `follow=False` for `lstat`.
10. Traversals like disk usage and tree rendering are added without modifying node classes.

### Non-functional

Path resolution is O(depth) with one dict lookup per component. Directory listings are stable in
insertion order, which matters for reproducible tests. Timestamps come from an injected clock.
The tree is safe under concurrent mutation: a reader must never see a half-completed `move`.
Errors are specific types, never a bare `ValueError` or a `None` return that the caller forgets
to check.

### Out of scope

Permissions, ownership and access control — a real design would put a mode bitmask on the inode
and check it in the resolver, and that is a follow-up. Journaling, durability and fsync
semantics. File descriptors, open modes, seeking and partial reads. Mount points and multiple
volumes. Extended attributes and sparse files.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `FileSystem` | Public API facade; owns the root, the resolver and the lock |
| `FSNode` | Abstract tree node: name, parent, self-rendered path, `accept`, `stat` |
| `Directory` | Composite node holding an ordered map of children |
| `File` | A directory entry bound to an inode; several may share one |
| `SymLink` | A node whose content is a path string, resolved lazily |
| `Inode` | The bytes plus timestamps and the link reference count |
| `Stat` | Immutable metadata snapshot returned to callers |
| `PathResolver` | String path to node, with `..`, `.` and a symlink hop budget |
| `Glob` | Pattern matching over the tree, including `**` |
| `FSVisitor` | Abstract traversal: one method per node kind |
| `DiskUsageVisitor` | Byte total, counting each inode exactly once |
| `TreeVisitor` | Indented rendering of a subtree |
| `ExtensionCountVisitor` | Counts files by extension; proof the seam is real |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `mkdir(path, *, parents=False) -> Directory`
- **Raises** `NotADirectoryFsError` when a path component is a file. With `parents=True`, missing
  intermediates are created; without, they must exist.

### `ls(path='/') -> list[str]` — names only. A dangling symlink still lists.

### `rmdir(path, *, recursive=False) -> None`
- **Raises** `DirectoryNotEmptyError` unless `recursive=True`; `NotADirectoryFsError`;
  `InvalidPathError`.

### `write(path, content, *, append=False) -> File` / `read(path) -> str`
- **Raises** `IsADirectoryFsError`. `write` creates the file if absent.

### `link(source, target) -> File`
Hard link — **a second name for the same inode**, not a copy. Writing through one name is visible
through the other. **Raises** `IsADirectoryFsError`.

### `symlink(target_path, link_path) -> SymLink`
Soft link — stores a path string, resolved lazily. **Guarantees** creation succeeds even if the
target does not exist; dangling is legal.

### `unlink(path) -> int`
Removes **one name**. Returns the inode's remaining link count.
- **Guarantees** content survives while any name remains. Only at `0` is it destroyed.

### `move(source, destination) -> FSNode`
Renames a name; the inode is unchanged. **Raises** `InvalidPathError`.

### `stat(path, *, follow=True) -> Stat`
With `follow=False` describes the link itself, not its target — the only way to inspect a dangling
symlink.

### `glob(pattern)` / `tree(path)` / `disk_usage(path)` / `visit(visitor, path)`
Reads. `disk_usage` counts each inode **once** regardless of how many hard links point at it.

## Design evolution

### V1 — nested dicts keyed by name

`{"src": {"app": {"main.py": "print(1)"}}}`. `mkdir` walks the segments creating dicts, `write`
assigns a string, `ls` returns the keys. It passes a surprising number of tests.

**What breaks.** There is nowhere to put anything that is not content. Size, timestamps and link
count have no home, a file is distinguished from a directory only by `isinstance(value, str)`, and
the segment walk — including `.`, `..` and "component was a file" — is copy-pasted into every
operation.

### V2 — Composite nodes plus a resolver

`FSNode` with `Directory` and `File` subclasses, and `PathResolver` owning the walk so `..`, `.`
and `NotADirectoryFsError` are written once. `move` splices a leaf and a subtree identically.

**What breaks.** `link("/src/app/main.py", "/backup/main.py")`. Copy the `File` and a write through
one name is invisible through the other. Alias the same `File` into two directories and it has one
`parent` and one `name`, so `path` lies for one of them and `unlink` on either destroys content the
other still needs.

### V3 — `Inode` under the entry, symlinks resolved lazily

Bytes, timestamps and `links` move to `Inode`; a `File` is an entry pointing at one, and `unlink`
frees only at zero. `SymLink` stores a path *string* resolved at use, so dangling is legal and a
16-hop budget stops `a -> b -> a`.

**What breaks.** Traversals. `du` must count each inode once — two hard links are not two files —
while the tree renderer must not follow symlinks at all. Hanging each new question on the node
classes means editing all three of them every time, for policies that are not properties of a node.

### V4 — Visitor over the Composite

`accept` double-dispatches, so `DiskUsageVisitor` keeps its own `_seen` set of inode ids and
`ExtensionCountVisitor` was added without touching a node class.

**What it costs.** A new *node kind* now means editing every visitor — acceptable only because
POSIX fixes that set. The facade's coarse `RLock` (needed because `move` edits two directories)
serialises writes in unrelated subtrees, and moving a directory into its own subtree is unguarded.

## Design patterns

**Composite** is the tree. `Directory` holds `FSNode` children and is itself an `FSNode`, so a
subtree and a leaf are interchangeable to every caller — `move` relocates a file and a
thousand-file directory with the same three lines, and `stat` works on both.

**Visitor** is the extensibility seam, and it is the natural companion to Composite. Adding `du`
meant writing `DiskUsageVisitor`; adding a rendering meant writing `TreeVisitor`; adding an
extension histogram meant writing `ExtensionCountVisitor` — and none of the three required
touching `File`, `Directory` or `SymLink`. `accept` is double dispatch: the node knows its own
kind, so no visitor ever contains an `isinstance` chain. The trade-off is the usual one: adding a
new *node kind* now means editing every visitor, which is fine here because node kinds are a
closed set fixed by POSIX and traversals are open-ended.

**Value Object** is `Stat`, frozen and slotted. Returning a snapshot rather than the live node
stops callers from mutating the tree through a metadata query.

**Facade** is `FileSystem`. The resolver, the glob engine and the node classes are all usable on
their own, but callers get one object with shell-shaped verbs and one lock.

**Dependency injection** for the clock, so file timestamps in the demo are reproducible rather
than whatever `time.time()` returned during the test run.

## Key decisions and trade-offs

I chose to separate `Inode` from `File` even though the demo could pass every other test without
it. Without that split, a hard link has to be a copy (wrong: writes do not propagate) or an alias
object (wrong: link counts and `du` misbehave). With it, hard links are three lines and the
reference-counting semantics of `unlink` are obvious. The cost is one more indirection on every
read, and a slightly surprising API where two nodes with different paths have identical content
because they *are* the same file.

I chose to make `PathResolver` a class rather than a method on `FileSystem`. Resolution is
recursive because of symlinks, it has its own failure modes, and it is the single most
error-prone piece of the problem. Isolating it means it can be tested against a tree directly and
means `FileSystem` reads as a list of operations rather than a list of string manipulations.

I chose a hop budget over cycle detection by visited-set for symlink loops. Sixteen hops is what
Linux uses, it is O(1) in memory, and it catches both true cycles and pathological chains. A
visited set would distinguish "cycle" from "too deep", which is nicer diagnostically and rarely
worth the allocation on the hot path.

I chose not to follow symlinks in `DiskUsageVisitor`. Following them would double-count in the
best case and hang on a cycle in the worst, and it matches what real `du` does by default. It is
also a good example of a decision that belongs in the visitor rather than the tree: a different
traversal is free to make the opposite choice.

I chose one coarse `RLock` over per-directory locks. Every mutation is a multi-step edit —
resolve the parent, check for a conflicting name, splice the node — and `move` touches two
directories at once, which with fine-grained locks is a lock-ordering problem and a deadlock
waiting to happen. A global lock makes the file system a bottleneck under write load, and the
escape hatch is per-subtree locks with a documented acquisition order (always parent before
child, always lexicographically ordered for two-directory operations).

## Concurrency and failure modes

The race that matters is create-versus-create on the same name. Two threads that both resolve a
parent, both see the name is free, and both insert will produce one lost node or a corrupted
child map. Holding the lock across the whole check-then-insert closes it, which is why `add`
raises `FsExistsError` from inside the locked section rather than the caller checking first.

`move` is the other one. It removes from the source directory and adds to the destination; a
reader that observes the tree between those two steps would see the node vanish. Both steps are
inside the same critical section. The genuinely hard version of this — moving a directory into
its own subtree, which would detach a cycle from the tree — is not guarded here and should be:
the check is walking up from the destination looking for the source.

Link counting is a failure mode worth naming. `unlink` decrements, and recursive `rmdir` walks
the subtree decrementing as it goes, because otherwise a file removed as part of a directory
would leave its inode with a phantom reference and a surviving hard link elsewhere would report
the wrong count. In a language with manual memory management this is the difference between a
leak and a use-after-free; in Python the garbage collector saves us and the count is still wrong,
which is worse because it is silent.

What still breaks: there is no protection against a caller holding a node reference across a
delete and mutating it afterwards, which is the in-memory equivalent of writing to a deleted file
descriptor. Concurrent `write` calls to the same file interleave at the `bytearray` level rather
than being atomic per call. And a dangling symlink is a normal, permitted state — a design
decision, not a bug — so callers must handle `FsNotFoundError` from a path that resolved fine
five seconds ago.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A symlink loop — a → b → a — which must be detected and reported rather than recursing forever. And a hard link's inode surviving `unlink` of one of its names.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Directories and files form a tree; paths resolve segment by segment.
- mkdir/ls/read/write work and reject obviously invalid paths.

### Senior — expected
- Hard links share an inode with a link count; `unlink` removes a **name**, and content dies only at zero.
- Symlinks store a path resolved lazily, and are permitted to dangle without breaking `ls`.
- `stat(follow=)` distinguishes the link from its target.
- Errors are specific — not-a-directory, is-a-directory, directory-not-empty are different conditions and different exceptions.

### Staff — differentiators
- Detects symlink cycles with a resolution depth limit rather than crashing.
- Knows `move` across directories is a rename of a name, not a copy, and keeps inodes intact.
- Can say why hard links to directories are forbidden.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing content on the file node. It works right up until the interviewer asks for hard links,
and then the model has to be rebuilt.

Treating a symlink as a resolved pointer at creation time. Symlinks store a *string*, they can be
created before their target exists, and they follow the target if it is later replaced. Resolving
eagerly turns them into hard links with extra steps.

Forgetting `..` at the root. `cd /..` must stay at the root, not fall off the tree or produce a
`None` parent dereference.

Translating a whole glob pattern into one regex. `*` must not cross a `/`, which is why matching
is done segment by segment here; a single-regex translation quietly makes `/src/*/x.py` match
`/src/a/b/x.py`.

Double-counting hard links in `du`. The naive sum is printed next to the correct one in the demo
because it is the mistake this problem is built to expose.

Recursing into symlinks during traversal. One cycle and the walk never terminates.

Using the built-in `FileNotFoundError` and `NotADirectoryError`. They are `OSError` subclasses
with `errno` semantics, and reusing them makes it ambiguous whether an error came from the model
or from the host OS. Custom types with a shared base are clearer.

## Follow-up questions

1. **Add permissions.** A mode bitmask and an owner on the inode, checked in `PathResolver` on
   every component (execute bit for directories, read or write on the final node). The resolver
   is already the choke point, which is why it was worth extracting.
2. **Support file handles and seeking.** An `OpenFile` object holding an inode reference and an
   offset; `read(n)` and `write` advance it. This also gives you a place to hang append-only
   semantics and per-handle buffering.
3. **How would you snapshot the file system?** Copy-on-write: mark inodes immutable, and have a
   write allocate a new inode and rebuild the path from the changed node to the root. Snapshots
   become cheap and the tree becomes persistent in the functional sense.
4. **Make `glob` lazy.** Return an iterator that yields matches as it walks, so a pattern that
   matches a million files does not build a million-element list before the caller sees the first
   one. The recursion becomes a generator with `yield from`.
5. **Support a working directory per session.** `PathResolver` already takes a `cwd`; the missing
   piece is a `Session` object holding it, so relative paths resolve per user without a global.
6. **How do you avoid the global lock?** Lock per directory with a strict parent-to-child
   acquisition order, and take the two locks for `move` in a canonical order to avoid deadlock.
   Reads can then use a read-write lock, since resolution is the common path and it is read-only.
7. **What breaks if a directory is moved into its own subtree?** The moved subtree detaches from
   the root and forms a cycle: unreachable, un-listable, and it leaks. Guard by walking up from
   the destination to the root looking for the source node before splicing.
8. **How would you persist this?** Serialise inodes separately from the directory tree so hard
   links survive the round trip, then write the tree as a list of (path, inode id) pairs. Doing
   it as a naive recursive JSON dump silently converts every hard link into a copy.

## Complexity

Path resolution is O(d) where d is the number of path components, one dict lookup each, times up
to `MAX_HOPS` if symlinks are involved. `mkdir`, `write`, `read`, `link`, `unlink` and `stat` are
all O(d). `move` is O(d) regardless of subtree size, because it re-parents a single node — that
is Composite paying off. `rmdir(recursive=True)` is O(n) in the subtree because link counts must
be decremented. `glob` is O(n) in the worst case and much better in practice, since a literal
segment prunes the branch immediately; `**` forces a full subtree walk. Visitor traversals are
O(n). Space is O(total nodes) plus O(total bytes stored), with shared inodes counted once.

## Run it

```bash
python3 problems/in-memory-file-system/solution.py
```

The demo builds a small project tree, resolves paths with `.` and `..`, contrasts `*` with `**`
in glob, then edits a file through a hard link to show both names changing and `du` refusing to
double-count it, catches a dangling symlink and a symlink cycle, walks the guard rails on
`rmdir` and `mkdir`, and finishes with six threads building disjoint subtrees.

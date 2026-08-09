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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```

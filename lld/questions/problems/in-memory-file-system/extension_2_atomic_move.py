"""Extension 2 (Senior) — Atomic move: validate first, splice second, plus swap.

`FileSystem.move` removes the node from its source directory and then adds it to the destination.
Both steps are inside one critical section, so no *reader* ever sees the gap — that much the
original design got right and says so. The failure mode is not concurrency. It is failure:

    fs.write("/keep.txt", "payload")
    fs.write("/taken.txt", "other")
    fs.move("/keep.txt", "/taken.txt")   # FsExistsError from add()

The remove already happened. The exception propagates, the caller catches it and carries on
believing nothing changed, and `/keep.txt` is gone from the tree with its bytes still hanging off
a detached node. A failed operation left the tree in a state neither the caller nor the file
system asked for. The demo below runs exactly this against a deliberately-regressed subclass and shows the file
missing, because the mistake is much more convincing than the description.

The second bug is the one the README's follow-up #7 names: `move("/src", "/src/app/src")`
succeeds today. The subtree is spliced under a node that is inside itself, detaching a cycle from
the root — unreachable, un-listable, and it leaks. Every check that would have caught it is
cheap; none of them are performed.

This extension adds a `move` that does all of its checking before it touches a single child map,
so there is no rollback path to get wrong: after the last validation nothing left can raise. It
also adds `swap`, an atomic exchange of two paths (`renameat2(RENAME_EXCHANGE)`), because the
shell workaround — `mv a tmp; mv b a; mv tmp b` — needs a temporary name that might collide and
leaves the tree in two intermediate states that a concurrent reader can observe.

Client contract delta:
  * `move(source, destination, *, overwrite=False)` — new keyword. Default `False` **raises**
    `FsExistsError` where the detach-then-attach ordering silently corrupted the tree.
  * `move` **raises** `InvalidPathError` when the destination is inside the source, instead of
    detaching a cycle.
  * `move` with `overwrite=True` replaces a file or an empty directory, decrementing the
    clobbered inode's link count exactly as `unlink` would. Refuses to replace a non-empty
    directory, and refuses to replace a directory with a file or vice versa, matching POSIX
    `rename(2)`.
  * **New guarantee:** if `move` or `swap` raises, the tree is exactly as it was.
  * New: `swap(path_a, path_b)`.

    python3 problems/in-memory-file-system/extension_2_atomic_move.py
"""
from __future__ import annotations

import threading

from solution import (
    Directory,
    DirectoryNotEmptyError,
    FakeClock,
    File,
    FileSystem,
    FSNode,
    FsExistsError,
    InvalidPathError,
    NotADirectoryFsError,
)


class AtomicFileSystem(FileSystem):
    """`FileSystem` with a `move` that either happens completely or not at all.

    Subclasses rather than wraps, for one reason worth saying out loud: a wrapper cannot make
    this safe. The unsafe window is *inside* `move`, between `remove` and `add`, and no amount of
    try/except around the call can undo a splice it cannot see. The fix has to replace the
    method, which is the honest signal that pre-flight validation belonged in the original.
    """

    # -- move ----------------------------------------------------------------------------
    def move(self, source: str, destination: str, *, overwrite: bool = False) -> FSNode:
        with self._lock:
            node = self._resolver.resolve(source, follow=False)
            if node.parent is None:
                raise InvalidPathError("cannot move the root")

            # parent_of raises if the destination's parent is missing or is a file, before
            # anything has been touched.
            dest_parent, name = self._resolver.parent_of(destination)

            if dest_parent is node.parent and name == node.name:
                return node  # rename onto itself: a no-op, not a delete-then-fail

            if isinstance(node, Directory) and self._within(node, dest_parent):
                raise InvalidPathError(
                    f"cannot move {source} into its own subtree ({destination})"
                )

            existing = dest_parent.children.get(name)
            if existing is not None:
                self._check_replaceable(node, existing, destination, overwrite)

            # ---- every check has passed; from here nothing below can raise ----
            if existing is not None:
                self._discard(dest_parent, name)
            node.parent.remove(node.name)
            node.name = name
            return dest_parent.add(node)

    def swap(self, path_a: str, path_b: str) -> None:
        """Exchange two names atomically. Needs no temporary, so nothing can collide."""
        with self._lock:
            node_a = self._resolver.resolve(path_a, follow=False)
            node_b = self._resolver.resolve(path_b, follow=False)
            if node_a is node_b:
                return
            if node_a.parent is None or node_b.parent is None:
                raise InvalidPathError("cannot swap the root")
            if self._within(node_a, node_b) or self._within(node_b, node_a):
                raise InvalidPathError(f"cannot swap {path_a} with its own descendant {path_b}")

            parent_a, name_a = node_a.parent, node_a.name
            parent_b, name_b = node_b.parent, node_b.name
            parent_a.remove(name_a)
            parent_b.remove(name_b)
            node_a.name, node_b.name = name_b, name_a
            parent_b.add(node_a)
            parent_a.add(node_b)

    # -- helpers -------------------------------------------------------------------------
    @staticmethod
    def _within(ancestor: FSNode, candidate: FSNode) -> bool:
        """True if `candidate` is `ancestor` or lives somewhere beneath it. O(depth)."""
        node: FSNode | None = candidate
        while node is not None:
            if node is ancestor:
                return True
            node = node.parent
        return False

    @staticmethod
    def _check_replaceable(
        node: FSNode, existing: FSNode, destination: str, overwrite: bool
    ) -> None:
        if not overwrite:
            raise FsExistsError(f"{destination} already exists; pass overwrite=True to replace")
        if isinstance(existing, Directory) != isinstance(node, Directory):
            raise NotADirectoryFsError(
                f"cannot replace {'a directory' if isinstance(existing, Directory) else 'a file'}"
                f" at {destination} with {'a directory' if isinstance(node, Directory) else 'a file'}"
            )
        if isinstance(existing, Directory) and existing.children:
            raise DirectoryNotEmptyError(f"{destination} is not empty")

    @staticmethod
    def _discard(parent: Directory, name: str) -> None:
        """Drop a clobbered node, keeping link counts honest — this is `unlink`'s job too."""
        victim = parent.remove(name)
        if isinstance(victim, File):
            victim.inode.links -= 1


def _fresh(cls: type[FileSystem]) -> FileSystem:
    fs = cls(clock=FakeClock())
    fs.mkdir("/src/app", parents=True)
    fs.mkdir("/docs")
    fs.write("/src/app/main.py", "print('hello')\n")
    fs.write("/docs/readme.md", "# Docs\n")
    fs.write("/keep.txt", "payload")
    fs.write("/taken.txt", "other")
    return fs


class RemoveThenAddFileSystem(FileSystem):
    """`move` written the way it looks natural: detach the source, then attach it.

    This is deliberately wrong, and it is here because the shipped `FileSystem.move`
    is correct — it validates before it mutates. Without a broken version to compare
    against, the cost of that ordering is invisible. Do not copy this class.
    """

    def move(self, source: str, destination: str):  # type: ignore[override]
        with self._lock:
            node = self._resolver.resolve(source, follow=False)
            parent, name = self._resolver.parent_of(destination)
            node.parent.remove(node.name)   # <-- mutation before the collision check
            node.name = name
            return parent.add(node)         # <-- raises, and the source is already gone


def main() -> None:
    print("== Detach-then-attach loses the file on a failed move ==")
    broken = _fresh(RemoveThenAddFileSystem)
    try:
        broken.move("/keep.txt", "/taken.txt")
        raise AssertionError("expected FsExistsError")
    except FsExistsError as exc:
        print(f"  FsExistsError: {exc}")
    assert "keep.txt" not in broken.ls("/"), "the broken ordering is supposed to lose it"
    print("  /keep.txt is gone — the call reported failure and destroyed the source")

    print("\n== The shipped FileSystem validates first, so the source survives ==")
    safe = _fresh(FileSystem)
    try:
        safe.move("/keep.txt", "/taken.txt")
        raise AssertionError("expected FsExistsError")
    except FsExistsError as exc:
        print(f"  FsExistsError: {exc}")
    assert "keep.txt" in safe.ls("/"), "a failed move must leave the source alone"
    assert safe.read("/keep.txt") == "payload"
    print("  /keep.txt still readable:", safe.read("/keep.txt"))
    assert broken.ls("/") == ["src", "docs", "taken.txt"], broken.ls("/")
    print(f"  broken ordering left ls('/') = {broken.ls('/')}  <- /keep.txt is gone")

    print("== The atomic version refuses and changes nothing ==")
    fs = AtomicFileSystem(clock=FakeClock())
    fs.mkdir("/src/app", parents=True)
    fs.mkdir("/docs")
    fs.write("/src/app/main.py", "print('hello')\n")
    fs.write("/docs/readme.md", "# Docs\n")
    fs.write("/keep.txt", "payload")
    fs.write("/taken.txt", "other")
    before, before_du = fs.tree(), fs.disk_usage("/")
    try:
        fs.move("/keep.txt", "/taken.txt")
        raise AssertionError("expected FsExistsError")
    except FsExistsError as exc:
        print(f"  FsExistsError: {exc}")
    assert fs.tree() == before, "a failed move must leave the tree byte-identical"
    assert fs.read("/keep.txt") == "payload" and fs.read("/taken.txt") == "other"
    assert fs.disk_usage("/") == before_du
    print(f"  ls('/') = {fs.ls('/')}  <- both files still there")

    print("== A directory cannot be moved into its own subtree ==")
    try:
        fs.move("/src", "/src/app/src")
        raise AssertionError("expected InvalidPathError")
    except InvalidPathError as exc:
        print(f"  InvalidPathError: {exc}")
    assert fs.tree() == before, "the cycle guard must not have touched anything"
    assert fs.read("/src/app/main.py") == "print('hello')\n", "subtree still reachable from root"

    print("== overwrite=True replaces, and keeps the clobbered inode's link count honest ==")
    fs.link("/taken.txt", "/docs/taken-alias.txt")
    assert fs.stat("/taken.txt").links == 2
    fs.move("/keep.txt", "/taken.txt", overwrite=True)
    assert fs.read("/taken.txt") == "payload", fs.read("/taken.txt")
    assert "keep.txt" not in fs.ls("/")
    assert fs.read("/docs/taken-alias.txt") == "other", "the other name still holds the old bytes"
    assert fs.stat("/docs/taken-alias.txt").links == 1, fs.stat("/docs/taken-alias.txt").links
    assert fs.stat("/taken.txt").links == 1
    print("  /taken.txt now holds 'payload'; the clobbered inode survives at /docs/taken-alias.txt"
          f" with links={fs.stat('/docs/taken-alias.txt').links}")

    print("== The POSIX kind rules, and a non-empty directory is never clobbered ==")
    fs.mkdir("/docs/empty")
    fs.mkdir("/archive")
    refused: list[str] = []
    for call, expected in (
        (lambda: fs.move("/src", "/docs/readme.md", overwrite=True), NotADirectoryFsError),
        (lambda: fs.move("/taken.txt", "/docs/empty", overwrite=True), NotADirectoryFsError),
        (lambda: fs.move("/archive", "/src", overwrite=True), DirectoryNotEmptyError),
        (lambda: fs.move("/", "/archive"), InvalidPathError),
        (lambda: fs.move("/taken.txt", "/nope/x.txt"), Exception),
    ):
        try:
            call()
            raise AssertionError(f"expected {expected.__name__}")
        except Exception as exc:
            assert isinstance(exc, expected), f"wrong error: {exc!r}"
            refused.append(type(exc).__name__)
    print(f"  refused: {', '.join(refused)}")
    assert fs.move("/archive", "/archive") is not None, "renaming onto itself is a no-op"
    assert "archive" in fs.ls("/"), "and it certainly must not delete anything"

    print("== A real move keeps the inode: a rename is not a copy ==")
    fs.mkdir("/src/lib")
    fs.link("/src/app/main.py", "/src/lib/main-hard.py")
    fs.move("/src/app", "/archive/app")
    assert fs.read("/archive/app/main.py") == "print('hello')\n"
    assert fs.stat("/archive/app/main.py").links == 2, "still the same inode as /src/lib"
    fs.write("/src/lib/main-hard.py", "print('edited')\n")
    assert fs.read("/archive/app/main.py") == "print('edited')\n", "hard link still shared"
    print("  moved /src/app -> /archive/app; the hard link at /src/lib still shares the inode")

    print("== swap exchanges two subtrees with no temporary name ==")
    fs.write("/archive/app/models.py", "class User: ...\n")
    du_before = fs.disk_usage("/")
    docs_before, archive_before = fs.ls("/docs"), fs.ls("/archive/app")
    fs.swap("/docs", "/archive/app")
    assert fs.ls("/docs") == archive_before, (fs.ls("/docs"), archive_before)
    assert fs.ls("/archive/app") == docs_before, (fs.ls("/archive/app"), docs_before)
    assert fs.read("/docs/models.py") == "class User: ...\n"
    assert fs.read("/archive/app/readme.md") == "# Docs\n"
    assert fs.disk_usage("/") == du_before, "a swap moves names, never bytes"
    print(f"  /docs now lists {fs.ls('/docs')}, /archive/app now lists {fs.ls('/archive/app')}")

    try:
        fs.swap("/archive", "/archive/app")
        raise AssertionError("expected InvalidPathError")
    except InvalidPathError as exc:
        print(f"  InvalidPathError: {exc}")

    print("== 8 threads swapping the same pair 50 times each ==")
    settled = fs.tree()
    errors: list[BaseException] = []

    def churn() -> None:
        try:
            for _ in range(50):
                fs.swap("/docs", "/archive/app")
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=churn) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    # 400 swaps of the same pair is an even number of exchanges: the tree must be back exactly
    # where it started, with nothing detached, duplicated or renamed along the way.
    assert fs.tree() == settled, "400 concurrent swaps did not compose"
    assert fs.disk_usage("/") == du_before
    print(f"  400 swaps later the tree is identical, du={fs.disk_usage('/')}B")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()

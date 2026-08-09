"""In-Memory File System: a Composite tree of directories, files and symlinks.

Central abstraction: `FSNode` with `Directory`, `File` and `SymLink` leaves, plus an
`Inode` holding the bytes so several directory entries can be *hard links* to one file.
`PathResolver` turns a string path into a node, following symlinks with a hop budget.
Patterns: Composite (the tree), Visitor (`du`, `tree`, `find` without touching node
classes), Value Object (`Stat`), and an injected clock for deterministic timestamps.
"""

from __future__ import annotations

import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


# --------------------------------------------------------------------------------------
# Errors: named so callers never have to parse a message
# --------------------------------------------------------------------------------------
class FileSystemError(Exception):
    """Base class for every failure this module raises."""


class FsNotFoundError(FileSystemError):
    """No such file or directory."""


class FsExistsError(FileSystemError):
    """A node already exists at that path."""


class NotADirectoryFsError(FileSystemError):
    """A path component that must be a directory is not one."""


class IsADirectoryFsError(FileSystemError):
    """A directory was used where a file was required."""


class DirectoryNotEmptyError(FileSystemError):
    """Refusing to remove a non-empty directory without recursion."""


class SymlinkLoopError(FileSystemError):
    """Too many symlink hops; the path almost certainly contains a cycle."""


class InvalidPathError(FileSystemError):
    """Malformed path: empty, or a name containing a separator."""


# --------------------------------------------------------------------------------------
# Inode: content, shared by every hard link that points at it
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class Inode:
    """The file itself. Directory entries are *names for* an inode, not the file.

    `links` is the reference count: `unlink` removes a name and only frees the content
    when the last name is gone. This is the whole reason hard links work.
    """

    data: bytearray = field(default_factory=bytearray)
    created_at: float = 0.0
    modified_at: float = 0.0
    links: int = 0

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass(frozen=True, slots=True)
class Stat:
    """Immutable snapshot of a node's metadata, the way `stat(2)` returns a struct."""

    path: str
    kind: str
    size: int
    links: int
    created_at: float
    modified_at: float


# --------------------------------------------------------------------------------------
# Composite: the node hierarchy
# --------------------------------------------------------------------------------------
class FSNode(ABC):
    """A named entry in the tree. Knows its parent so it can render its own path."""

    __slots__ = ("name", "parent")

    def __init__(self, name: str) -> None:
        if "/" in name:
            raise InvalidPathError(f"node name may not contain '/': {name!r}")
        self.name = name
        self.parent: Directory | None = None

    @property
    def path(self) -> str:
        parts: list[str] = []
        node: FSNode | None = self
        while node is not None and node.parent is not None:
            parts.append(node.name)
            node = node.parent
        return "/" + "/".join(reversed(parts))

    @abstractmethod
    def accept(self, visitor: "FSVisitor[T]") -> T:
        """Double dispatch: the node picks the visitor method, not an isinstance chain."""

    @abstractmethod
    def stat(self) -> Stat: ...


class File(FSNode):
    """A directory entry bound to an inode. Two Files may share one inode."""

    __slots__ = ("inode",)

    def __init__(self, name: str, inode: Inode) -> None:
        super().__init__(name)
        self.inode = inode
        inode.links += 1

    def accept(self, visitor: "FSVisitor[T]") -> T:
        return visitor.visit_file(self)

    def stat(self) -> Stat:
        return Stat(
            self.path, "file", self.inode.size, self.inode.links,
            self.inode.created_at, self.inode.modified_at,
        )


class SymLink(FSNode):
    """A name whose content is another path. Resolution follows it; `lstat` does not."""

    __slots__ = ("target", "created_at")

    def __init__(self, name: str, target: str, created_at: float) -> None:
        super().__init__(name)
        self.target = target
        self.created_at = created_at

    def accept(self, visitor: "FSVisitor[T]") -> T:
        return visitor.visit_symlink(self)

    def stat(self) -> Stat:
        return Stat(self.path, "symlink", len(self.target), 1, self.created_at, self.created_at)


class Directory(FSNode):
    """The composite. Children are ordered by insertion, which makes listings stable."""

    __slots__ = ("children", "created_at")

    def __init__(self, name: str, created_at: float = 0.0) -> None:
        super().__init__(name)
        self.children: dict[str, FSNode] = {}
        self.created_at = created_at

    def add(self, node: FSNode) -> FSNode:
        if node.name in self.children:
            raise FsExistsError(f"{self.path.rstrip('/')}/{node.name} already exists")
        self.children[node.name] = node
        node.parent = self
        return node

    def remove(self, name: str) -> FSNode:
        node = self.children.pop(name, None)
        if node is None:
            raise FsNotFoundError(f"{self.path.rstrip('/')}/{name}")
        node.parent = None
        return node

    def accept(self, visitor: "FSVisitor[T]") -> T:
        return visitor.visit_directory(self)

    def stat(self) -> Stat:
        return Stat(self.path, "dir", len(self.children), 1, self.created_at, self.created_at)


# --------------------------------------------------------------------------------------
# Visitor seam: new traversals without editing the node classes
# --------------------------------------------------------------------------------------
class FSVisitor(ABC, Generic[T]):
    """One method per node kind. Recursion lives in the visitor, so order is its choice."""

    @abstractmethod
    def visit_file(self, node: File) -> T: ...

    @abstractmethod
    def visit_directory(self, node: Directory) -> T: ...

    @abstractmethod
    def visit_symlink(self, node: SymLink) -> T: ...


class DiskUsageVisitor(FSVisitor[int]):
    """Total bytes, counting each inode once no matter how many names point at it.

    That is what `du` does, and getting it wrong is the classic hard-link bug: a naive
    sum reports a 4 KB file twice because it has two names.
    """

    def __init__(self) -> None:
        self._seen: set[int] = set()

    def visit_file(self, node: File) -> int:
        key = id(node.inode)
        if key in self._seen:
            return 0
        self._seen.add(key)
        return node.inode.size

    def visit_directory(self, node: Directory) -> int:
        return sum(child.accept(self) for child in node.children.values())

    def visit_symlink(self, node: SymLink) -> int:
        return 0  # a symlink costs its own name only; do not follow, or cycles hang


class TreeVisitor(FSVisitor[list[str]]):
    """Renders an indented listing. Pure presentation, and it never touches a node class."""

    def __init__(self, depth: int = 0) -> None:
        self._depth = depth

    def _indent(self) -> str:
        return "  " * self._depth

    def visit_file(self, node: File) -> list[str]:
        shared = f" (nlink={node.inode.links})" if node.inode.links > 1 else ""
        return [f"{self._indent()}{node.name}  {node.inode.size}B{shared}"]

    def visit_symlink(self, node: SymLink) -> list[str]:
        return [f"{self._indent()}{node.name} -> {node.target}"]

    def visit_directory(self, node: Directory) -> list[str]:
        lines = [f"{self._indent()}{node.name}/"]
        deeper = TreeVisitor(self._depth + 1)
        for child in node.children.values():
            lines.extend(child.accept(deeper))
        return lines


class ExtensionCountVisitor(FSVisitor[dict[str, int]]):
    """Third implementation, added without editing a single node class. That is the point."""

    def visit_file(self, node: File) -> dict[str, int]:
        _, _, ext = node.name.rpartition(".")
        return {ext if ext and ext != node.name else "<none>": 1}

    def visit_symlink(self, node: SymLink) -> dict[str, int]:
        return {}

    def visit_directory(self, node: Directory) -> dict[str, int]:
        totals: dict[str, int] = {}
        for child in node.children.values():
            for ext, count in child.accept(self).items():
                totals[ext] = totals.get(ext, 0) + count
        return totals


# --------------------------------------------------------------------------------------
# Path resolution
# --------------------------------------------------------------------------------------
class PathResolver:
    """Turns a path string into a node. Split out because it is the subtle part.

    Handles absolute and relative paths, `.` and `..`, and symlinks with a hop budget
    so a link cycle raises `SymlinkLoopError` instead of recursing forever.
    """

    MAX_HOPS = 16

    def __init__(self, root: Directory) -> None:
        self._root = root

    @staticmethod
    def split(path: str) -> list[str]:
        if not path:
            raise InvalidPathError("empty path")
        return [part for part in path.split("/") if part not in ("", ".")]

    def resolve(self, path: str, *, cwd: Directory | None = None, follow: bool = True) -> FSNode:
        node = self._walk(path, cwd=cwd, hops=0)
        if isinstance(node, SymLink) and follow:
            return self._follow(node, 1)
        return node

    def resolve_dir(self, path: str, *, cwd: Directory | None = None) -> Directory:
        node = self.resolve(path, cwd=cwd)
        if not isinstance(node, Directory):
            raise NotADirectoryFsError(path)
        return node

    def parent_of(self, path: str, *, cwd: Directory | None = None) -> tuple[Directory, str]:
        """Returns the containing directory and the final component, for create/remove."""
        parts = self.split(path)
        if not parts:
            raise InvalidPathError("cannot take the parent of the root")
        head = "/".join(parts[:-1])
        base = "/" if path.startswith("/") else ""
        parent = self.resolve_dir(base + head if head else (base or "."), cwd=cwd)
        return parent, parts[-1]

    def _walk(self, path: str, *, cwd: Directory | None, hops: int) -> FSNode:
        node: FSNode = self._root if path.startswith("/") or cwd is None else cwd
        for part in self.split(path):
            if part == "..":
                node = node.parent or self._root
                continue
            if isinstance(node, SymLink):
                node = self._follow(node, hops + 1)
            if not isinstance(node, Directory):
                raise NotADirectoryFsError(f"{node.path} is not a directory")
            child = node.children.get(part)
            if child is None:
                raise FsNotFoundError(path)
            node = child
        return node

    def _follow(self, link: SymLink, hops: int) -> FSNode:
        if hops > self.MAX_HOPS:
            raise SymlinkLoopError(f"too many symlink hops resolving {link.path}")
        target = self._walk(link.target, cwd=link.parent, hops=hops)
        if isinstance(target, SymLink):
            return self._follow(target, hops + 1)
        return target


# --------------------------------------------------------------------------------------
# Glob matching
# --------------------------------------------------------------------------------------
def _segment_pattern(segment: str) -> re.Pattern[str]:
    """Translate one glob segment. `*` and `?` never cross a `/`, which is why this is
    done per segment instead of by translating the whole pattern at once."""
    out = ["^"]
    for char in segment:
        if char == "*":
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(char))
    out.append("$")
    return re.compile("".join(out))


class Glob:
    """Matches a pattern against the tree. `**` spans any number of directories."""

    def __init__(self, pattern: str) -> None:
        self.pattern = pattern
        self._segments = PathResolver.split(pattern)

    def match(self, start: Directory) -> list[str]:
        results: list[str] = []
        self._descend(start, 0, results)
        return sorted(results)

    def _descend(self, node: FSNode, index: int, out: list[str]) -> None:
        if index == len(self._segments):
            out.append(node.path)
            return
        segment = self._segments[index]
        if not isinstance(node, Directory):
            return
        if segment == "**":
            self._descend(node, index + 1, out)  # `**` may match zero directories
            for child in node.children.values():
                if isinstance(child, Directory):
                    self._descend(child, index, out)
            return
        matcher = _segment_pattern(segment)
        for name, child in node.children.items():
            if matcher.match(name):
                self._descend(child, index + 1, out)


# --------------------------------------------------------------------------------------
# The file system facade
# --------------------------------------------------------------------------------------
class FileSystem:
    """Public API. Thread safety: one `RLock`, because every mutation is a multi-step
    tree edit (resolve parent, check existence, splice) and a reader walking the tree
    must not see a half-applied `mv`. The lock is reentrant since `mv` calls `link`."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self.root = Directory("", created_at=clock())
        self._resolver = PathResolver(self.root)
        self._lock = threading.RLock()

    # -- directories --------------------------------------------------------------------
    def mkdir(self, path: str, *, parents: bool = False) -> Directory:
        with self._lock:
            if not parents:
                parent, name = self._resolver.parent_of(path)
                return parent.add(Directory(name, self._clock()))  # type: ignore[return-value]
            node: Directory = self.root
            for part in PathResolver.split(path):
                child = node.children.get(part)
                if child is None:
                    child = node.add(Directory(part, self._clock()))
                if not isinstance(child, Directory):
                    raise NotADirectoryFsError(child.path)
                node = child
            return node

    def ls(self, path: str = "/") -> list[str]:
        with self._lock:
            node = self._resolver.resolve(path)
            if isinstance(node, Directory):
                return list(node.children)
            return [node.name]

    def rmdir(self, path: str, *, recursive: bool = False) -> None:
        with self._lock:
            node = self._resolver.resolve(path, follow=False)
            if not isinstance(node, Directory):
                raise NotADirectoryFsError(path)
            if node.children and not recursive:
                raise DirectoryNotEmptyError(f"{path} is not empty")
            if node.parent is None:
                raise InvalidPathError("cannot remove the root")
            self._release(node)
            node.parent.remove(node.name)

    # -- files ---------------------------------------------------------------------------
    def write(self, path: str, content: str, *, append: bool = False) -> File:
        with self._lock:
            try:
                node = self._resolver.resolve(path)
            except FsNotFoundError:
                parent, name = self._resolver.parent_of(path)
                now = self._clock()
                node = parent.add(File(name, Inode(created_at=now, modified_at=now)))
            if isinstance(node, Directory):
                raise IsADirectoryFsError(path)
            assert isinstance(node, File)
            if not append:
                node.inode.data.clear()
            node.inode.data.extend(content.encode())
            node.inode.modified_at = self._clock()
            return node

    def read(self, path: str) -> str:
        with self._lock:
            node = self._resolver.resolve(path)
            if isinstance(node, Directory):
                raise IsADirectoryFsError(path)
            assert isinstance(node, File)
            return node.inode.data.decode()

    def link(self, source: str, target: str) -> File:
        """Hard link: a second name for the same inode. Not a copy, not a pointer."""
        with self._lock:
            node = self._resolver.resolve(source)
            if not isinstance(node, File):
                raise IsADirectoryFsError("hard links to directories are not allowed")
            parent, name = self._resolver.parent_of(target)
            return parent.add(File(name, node.inode))  # type: ignore[return-value]

    def symlink(self, target_path: str, link_path: str) -> SymLink:
        """Soft link: stores a path string, resolved lazily and allowed to dangle."""
        with self._lock:
            parent, name = self._resolver.parent_of(link_path)
            return parent.add(SymLink(name, target_path, self._clock()))  # type: ignore[return-value]

    def unlink(self, path: str) -> int:
        """Remove one name. Returns the inode's remaining link count."""
        with self._lock:
            node = self._resolver.resolve(path, follow=False)
            if isinstance(node, Directory):
                raise IsADirectoryFsError(f"{path} is a directory; use rmdir")
            assert node.parent is not None
            node.parent.remove(node.name)
            if isinstance(node, File):
                node.inode.links -= 1
                return node.inode.links
            return 0

    def move(self, source: str, destination: str) -> FSNode:
        """Rename a name. The inode is unchanged.

        Every check happens before the first mutation. Detaching the source and
        *then* discovering the destination is taken would destroy the source on a
        call that reports failure — the caller sees an exception and their file is
        gone. Validate, then splice.
        """
        with self._lock:
            node = self._resolver.resolve(source, follow=False)
            if node.parent is None:
                raise InvalidPathError("cannot move the root")
            parent, name = self._resolver.parent_of(destination)

            if name in parent.children:
                raise FsExistsError(f"{destination} already exists")

            # A directory cannot move inside its own subtree: the moved node would
            # become its own ancestor, detaching the whole subtree from the root
            # with no path back to it.
            ancestor: FSNode | None = parent
            while ancestor is not None:
                if ancestor is node:
                    raise InvalidPathError(f"cannot move {source} inside itself")
                ancestor = ancestor.parent

            node.parent.remove(node.name)
            node.name = name
            return parent.add(node)

    # -- queries -------------------------------------------------------------------------
    def stat(self, path: str, *, follow: bool = True) -> Stat:
        with self._lock:
            return self._resolver.resolve(path, follow=follow).stat()

    def glob(self, pattern: str) -> list[str]:
        with self._lock:
            return Glob(pattern).match(self.root)

    def visit(self, visitor: FSVisitor[T], path: str = "/") -> T:
        with self._lock:
            return self._resolver.resolve(path).accept(visitor)

    def tree(self, path: str = "/") -> str:
        return "\n".join(self.visit(TreeVisitor(), path))

    def disk_usage(self, path: str = "/") -> int:
        return self.visit(DiskUsageVisitor(), path)

    def _release(self, node: Directory) -> None:
        """Decrement link counts for everything under a recursively removed directory."""
        for child in node.children.values():
            if isinstance(child, File):
                child.inode.links -= 1
            elif isinstance(child, Directory):
                self._release(child)


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
class FakeClock:
    __slots__ = ("now",)

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def demo() -> None:
    fs = FileSystem(clock=FakeClock())
    print("== Build a tree ==")
    fs.mkdir("/src/app/models", parents=True)
    fs.mkdir("/src/tests", parents=True)
    fs.mkdir("/docs", parents=True)
    fs.write("/src/app/main.py", "print('hello')\n")
    fs.write("/src/app/models/user.py", "class User: ...\n")
    fs.write("/src/tests/test_main.py", "assert True\n")
    fs.write("/docs/readme.md", "# Docs\n")
    print(fs.tree())
    assert sorted(fs.ls("/")) == ["docs", "src"], "root listing"

    print("== Path resolution handles . and .., and writes truncate or append ==")
    assert fs.read("/src/app/../app/./main.py") == "print('hello')\n", "dot segments"
    assert fs.stat("/src/app/main.py").kind == "file"
    fs.write("/docs/readme.md", "Second line\n", append=True)
    fs.write("/src/tests/test_main.py", "assert 1 == 1\n")
    print(f"  /src/app/../app/main.py -> {fs.stat('/src/app/../app/main.py').path}, "
          f"readme={fs.read('/docs/readme.md')!r}")
    assert fs.read("/docs/readme.md").count("\n") == 2, "append keeps the old content"
    assert fs.read("/src/tests/test_main.py") == "assert 1 == 1\n", "write truncates"

    print("== Glob: * stays inside a segment, ** spans directories ==")
    top = fs.glob("/src/*/*.py")
    deep = fs.glob("/src/**/*.py")
    print(f"  /src/*/*.py  -> {top}")
    print(f"  /src/**/*.py -> {deep}")
    assert "/src/app/models/user.py" not in top, "* must not cross a separator"
    assert len(deep) == 3, "** finds every python file in the subtree"
    assert fs.glob("/docs/?eadme.md") == ["/docs/readme.md"], "? matches one character"

    print("== Hard links: two names, one inode ==")
    fs.mkdir("/backup")
    fs.link("/src/app/main.py", "/backup/main.py")
    fs.write("/backup/main.py", "print('edited through the second name')\n")
    print(f"  original now reads: {fs.read('/src/app/main.py')!r}")
    assert fs.read("/src/app/main.py") == fs.read("/backup/main.py"), "same inode, same bytes"
    assert fs.stat("/src/app/main.py").links == 2, "link count is 2"
    remaining = fs.unlink("/src/app/main.py")
    print(f"  after unlinking the original: links={remaining}, backup still readable")
    assert remaining == 1 and fs.read("/backup/main.py").startswith("print("), "data survives"

    print("== du counts a shared inode once ==")
    fs.link("/backup/main.py", "/backup/main-copy.py")
    naive = sum(fs.stat(p).size for p in fs.glob("/backup/*"))
    actual = fs.disk_usage("/backup")
    print(f"  naive sum={naive}B  du={actual}B (two names, one 40B inode)")
    assert actual * 2 == naive, "du must not double-count a hard link"

    print("== Symlinks resolve lazily and can dangle ==")
    fs.symlink("/backup/main.py", "/docs/main-link.py")
    assert fs.read("/docs/main-link.py") == fs.read("/backup/main.py"), "follows the target"
    assert fs.stat("/docs/main-link.py", follow=False).kind == "symlink", "lstat sees the link"
    fs.symlink("/nowhere/at/all", "/docs/dangling")
    try:
        fs.read("/docs/dangling")
    except FsNotFoundError as exc:
        print(f"  FsNotFoundError: dangling symlink -> {exc}")

    print("== Symlink cycles are caught, not hung on ==")
    fs.symlink("/docs/loop-b", "/docs/loop-a")
    fs.symlink("/docs/loop-a", "/docs/loop-b")
    try:
        fs.read("/docs/loop-a")
    except SymlinkLoopError as exc:
        print(f"  SymlinkLoopError: {exc}")

    print("== Move, remove and the guard rails ==")
    fs.move("/docs/readme.md", "/docs/README.md")
    assert "README.md" in fs.ls("/docs") and "readme.md" not in fs.ls("/docs"), "rename"
    refused: list[str] = []
    for call, expected in (
        (lambda: fs.rmdir("/src"), DirectoryNotEmptyError),
        (lambda: fs.mkdir("/docs"), FsExistsError),
        (lambda: fs.read("/docs/README.md/nested"), NotADirectoryFsError),
    ):
        try:
            call()
            raise AssertionError(f"expected {expected.__name__}")
        except FileSystemError as exc:
            assert isinstance(exc, expected), f"wrong error: {exc!r}"
            refused.append(type(exc).__name__)
    print(f"  refused: {', '.join(refused)}")
    fs.rmdir("/src", recursive=True)
    assert "src" not in fs.ls("/"), "recursive remove"

    print("== A third visitor, added without touching a node class ==")
    counts = fs.visit(ExtensionCountVisitor())
    print(f"  extensions={counts}")
    assert counts.get("py", 0) == 2, "two python files remain under /backup"

    print("== Concurrency: 6 threads creating disjoint subtrees ==")
    conc = FileSystem(clock=FakeClock())
    conc.mkdir("/work")
    errors: list[BaseException] = []

    def worker(index: int) -> None:
        try:
            conc.mkdir(f"/work/w{index}")
            for i in range(40):
                conc.write(f"/work/w{index}/f{i}.txt", "x" * i)
            assert len(conc.ls(f"/work/w{index}")) == 40
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert len(conc.glob("/work/**/*.txt")) == 240, "all files present, none lost"
    print(f"  files={len(conc.glob('/work/**/*.txt'))} bytes={conc.disk_usage('/work')}")
    print("all assertions passed")


if __name__ == "__main__":
    demo()

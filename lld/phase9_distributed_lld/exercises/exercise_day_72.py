"""
Machine Coding Exercise — Day 72: In-Memory File System
Time limit: 90 minutes

Asked (in various forms) at: Dropbox, Google, Meta, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build an in-memory file system: a tree of directories and files rooted at "/".
Absolute paths ("/a/b/c") are resolved through the tree. Model it with the
Composite pattern (a shared node abstraction for files and directories) and
keep path parsing in its own class.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. mkdir(path, parents=False). parents=True is `mkdir -p` (create every missing
   intermediate). Without it, a missing parent errors and an existing target
   errors.
2. write(path, content) create-or-overwrite; append(path, content); read(path).
   write requires the parent directory to already exist.
3. ls(path): immediate children of a directory, SORTED by name; ls of a file
   returns that file's name.
4. rm(path, recursive=False): remove a file; remove a directory only when
   recursive=True, deleting the whole subtree.
5. mv(src, dst): if dst is an existing directory, move src INTO it keeping its
   name; otherwise dst is the new path (rename).
6. find(start, pattern): absolute paths of nodes under start whose NAME matches
   a glob (use fnmatch).
7. du(path): total bytes of file content in the subtree (len(content) bytes).
Raise a clear error for missing paths, "not a directory", and "already exists".

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic (ls sorted), no input(),
no real disk I/O.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add a readonly flag: chmod(path, readonly=True) makes a file reject write and
append but still allow read. Do it WITHOUT changing the tree walk, the path
parser, or the resolver — prove the Composite/SRP seams hold.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (PathParser vs nodes vs FileSystem) |
extensibility & OCP (readonly = flag on File, no resolver edits) | correctness
& edge cases (mkdir without -p, already-exists, not-a-directory, rm non-empty
without recursive, mv into dir vs rename) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Which GoF pattern lets du(), find(), and rm() treat a file and a directory
    the same way, and what does each node type contribute?
Q2. Why isolate path splitting in a PathParser class instead of calling
    path.split("/") inside FileSystem methods?
Q3. mv("/a/x", "/b") behaves two different ways depending on what "/b" is.
    Describe both and what decides between them.
Q4. Why does the resolver need two variants — one returning the node at a path
    and one returning that path's parent directory?
Q5. Where does the readonly rule live so the extension needs no resolver or
    tree-walk changes, and why is that the right home for it?

--- ANSWERS ---
A1. Composite. File is the leaf (its size() is len(content)); Directory is the
    composite (its size() sums children). A shared FileSystemNode.size() lets
    callers recurse uniformly without type checks in the traversal.
A2. SRP + testability: path syntax (leading slash rule, empty segments from
    "//" or trailing "/") lives in ONE place. Supporting a cwd / relative
    paths later becomes a localized change instead of edits scattered through
    every operation.
A3. If "/b" is an existing directory, move "/a/x" INTO it as "/b/x" (keep the
    source name). Otherwise treat "/b" as the new full path — a rename to name
    "b" under "/". The type of the existing dst node decides.
A4. create/rm/mv mutate the PARENT's child map (add/remove by name), while
    read/ls/du need the target node itself. Resolving the parent separately
    avoids re-walking and gives the container to mutate.
A5. On File: write()/append() guard on a self.readonly flag, and chmod() flips
    it. Writeability is a property of the file, so the leaf is the right owner;
    FileSystem and the resolver stay untouched (OCP).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import fnmatch
from abc import ABC, abstractmethod
from typing import Dict, List, Optional


class FSError(Exception):
    pass


class PathParser:
    @staticmethod
    def split(path: str) -> List[str]:
        # TODO(you): require absolute path, return non-empty segments
        raise NotImplementedError

    @staticmethod
    def basename(path: str) -> str:
        # TODO(you): last segment, error on root
        raise NotImplementedError


class FileSystemNode(ABC):
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def size(self) -> int:
        raise NotImplementedError


class File(FileSystemNode):
    # TODO(you): content + write/append/read; leave room for a readonly flag
    def size(self) -> int:
        raise NotImplementedError


class Directory(FileSystemNode):
    # TODO(you): children map, size() sums children, add/remove/get, sorted names
    def size(self) -> int:
        raise NotImplementedError


class FileSystem:
    def __init__(self):
        # TODO(you): create the root directory
        raise NotImplementedError

    def mkdir(self, path: str, parents: bool = False) -> None:
        raise NotImplementedError

    def write(self, path: str, content: str) -> None:
        raise NotImplementedError

    def append(self, path: str, content: str) -> None:
        raise NotImplementedError

    def read(self, path: str) -> str:
        raise NotImplementedError

    def ls(self, path: str) -> List[str]:
        raise NotImplementedError

    def rm(self, path: str, recursive: bool = False) -> None:
        raise NotImplementedError

    def mv(self, src: str, dst: str) -> None:
        raise NotImplementedError

    def find(self, start: str, pattern: str) -> List[str]:
        raise NotImplementedError

    def du(self, path: str) -> int:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefParser:
    @staticmethod
    def split(path: str) -> List[str]:
        if not path.startswith("/"):
            raise FSError(f"path must be absolute: {path!r}")
        return [p for p in path.split("/") if p]

    @staticmethod
    def basename(path: str) -> str:
        parts = _RefParser.split(path)
        if not parts:
            raise FSError("cannot take basename of root")
        return parts[-1]


class _RefNode(ABC):
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def size(self) -> int: ...


class _RefFile(_RefNode):
    def __init__(self, name: str, content: str = ""):
        super().__init__(name)
        self.content = content
        self.readonly = False

    def write(self, content: str) -> None:
        self._guard()
        self.content = content

    def append(self, content: str) -> None:
        self._guard()
        self.content += content

    def read(self) -> str:
        return self.content

    def size(self) -> int:
        return len(self.content.encode("utf-8"))

    def _guard(self) -> None:
        if self.readonly:
            raise FSError(f"{self.name}: read-only file")


class _RefDir(_RefNode):
    def __init__(self, name: str):
        super().__init__(name)
        self.children: Dict[str, _RefNode] = {}

    def size(self) -> int:
        return sum(c.size() for c in self.children.values())

    def get(self, name: str) -> Optional[_RefNode]:
        return self.children.get(name)

    def add(self, node: _RefNode) -> None:
        self.children[node.name] = node

    def remove(self, name: str) -> None:
        del self.children[name]

    def names_sorted(self) -> List[str]:
        return sorted(self.children.keys())


class _RefFS:
    def __init__(self):
        self._root = _RefDir("")

    def _resolve(self, path: str) -> _RefNode:
        node: _RefNode = self._root
        for part in _RefParser.split(path):
            if not isinstance(node, _RefDir):
                raise FSError(f"not a directory: {node.name!r}")
            child = node.get(part)
            if child is None:
                raise FSError(f"no such path: {path!r}")
            node = child
        return node

    def _resolve_parent(self, path: str) -> _RefDir:
        parts = _RefParser.split(path)
        if not parts:
            raise FSError("root has no parent")
        parent = self._resolve("/" + "/".join(parts[:-1]))
        if not isinstance(parent, _RefDir):
            raise FSError(f"not a directory: {parent.name!r}")
        return parent

    def mkdir(self, path: str, parents: bool = False) -> None:
        parts = _RefParser.split(path)
        if not parts:
            raise FSError("cannot mkdir root")
        node: _RefNode = self._root
        for i, part in enumerate(parts):
            if not isinstance(node, _RefDir):
                raise FSError(f"not a directory: {node.name!r}")
            child = node.get(part)
            last = i == len(parts) - 1
            if child is None:
                if not last and not parents:
                    raise FSError(f"missing intermediate directory: {part!r}")
                d = _RefDir(part)
                node.add(d)
                node = d
            else:
                if last and not parents:
                    raise FSError(f"already exists: {path!r}")
                node = child

    def write(self, path: str, content: str) -> None:
        parent = self._resolve_parent(path)
        name = _RefParser.basename(path)
        existing = parent.get(name)
        if isinstance(existing, _RefDir):
            raise FSError(f"is a directory: {path!r}")
        if isinstance(existing, _RefFile):
            existing.write(content)
        else:
            parent.add(_RefFile(name, content))

    def append(self, path: str, content: str) -> None:
        node = self._resolve(path)
        if not isinstance(node, _RefFile):
            raise FSError(f"not a file: {path!r}")
        node.append(content)

    def read(self, path: str) -> str:
        node = self._resolve(path)
        if not isinstance(node, _RefFile):
            raise FSError(f"not a file: {path!r}")
        return node.read()

    def ls(self, path: str) -> List[str]:
        node = self._resolve(path)
        if isinstance(node, _RefDir):
            return node.names_sorted()
        return [node.name]

    def rm(self, path: str, recursive: bool = False) -> None:
        node = self._resolve(path)
        if isinstance(node, _RefDir) and node.children and not recursive:
            raise FSError(f"directory not empty: {path!r} (use recursive)")
        parent = self._resolve_parent(path)
        parent.remove(node.name)

    def mv(self, src: str, dst: str) -> None:
        node = self._resolve(src)
        src_parent = self._resolve_parent(src)
        try:
            dst_node = self._resolve(dst)
        except FSError:
            dst_node = None
        if isinstance(dst_node, _RefDir):
            target_dir, new_name = dst_node, node.name
        else:
            target_dir = self._resolve_parent(dst)
            new_name = _RefParser.basename(dst)
            if new_name in target_dir.children:
                raise FSError(f"already exists: {dst!r}")
        src_parent.remove(node.name)
        node.name = new_name
        target_dir.add(node)

    def find(self, start: str, pattern: str) -> List[str]:
        root_node = self._resolve(start)
        base = "" if start == "/" else start.rstrip("/")
        out: List[str] = []
        self._walk(root_node, base, pattern, out)
        return sorted(out)

    def _walk(self, node, path, pattern, out) -> None:
        if fnmatch.fnmatch(node.name, pattern) and path:
            out.append(path)
        if isinstance(node, _RefDir):
            for child in node.children.values():
                self._walk(child, f"{path}/{child.name}", pattern, out)

    def du(self, path: str) -> int:
        return self._resolve(path).size()

    def chmod(self, path: str, readonly: bool) -> None:
        node = self._resolve(path)
        if not isinstance(node, _RefFile):
            raise FSError(f"not a file: {path!r}")
        node.readonly = readonly


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    fs = _RefFS()

    # mkdir -p
    fs.mkdir("/home/alice/projects", parents=True)
    assert fs.ls("/") == ["home"]
    assert fs.ls("/home/alice") == ["projects"]

    # mkdir errors
    try:
        fs.mkdir("/no/such/dir")
        assert False
    except FSError:
        pass
    try:
        fs.mkdir("/home")
        assert False
    except FSError:
        pass

    # write/read/append/overwrite
    fs.write("/home/alice/notes.txt", "hello")
    assert fs.read("/home/alice/notes.txt") == "hello"
    fs.append("/home/alice/notes.txt", " world")
    assert fs.read("/home/alice/notes.txt") == "hello world"
    fs.write("/home/alice/notes.txt", "reset")
    assert fs.read("/home/alice/notes.txt") == "reset"

    # write needs existing parent
    try:
        fs.write("/home/bob/x.txt", "nope")
        assert False
    except FSError:
        pass

    # ls sorted + du
    fs.write("/home/alice/zeta.txt", "z")
    fs.write("/home/alice/alpha.txt", "a")
    assert fs.ls("/home/alice") == ["alpha.txt", "notes.txt", "projects",
                                    "zeta.txt"]
    assert fs.du("/home/alice") == 7  # 5 + 1 + 1
    assert fs.du("/") == 7

    # find glob
    assert fs.find("/", "*.txt") == [
        "/home/alice/alpha.txt",
        "/home/alice/notes.txt",
        "/home/alice/zeta.txt",
    ]
    assert fs.find("/", "nomatch") == []

    # mv rename
    fs.mv("/home/alice/zeta.txt", "/home/alice/omega.txt")
    assert fs.read("/home/alice/omega.txt") == "z"
    assert "zeta.txt" not in fs.ls("/home/alice")

    # mv into directory
    fs.mkdir("/archive")
    fs.mv("/home/alice/omega.txt", "/archive")
    assert fs.read("/archive/omega.txt") == "z"

    # rm file + recursive; non-empty without recursive errors
    fs.rm("/archive/omega.txt")
    assert fs.ls("/archive") == []
    try:
        fs.rm("/home/alice")
        assert False
    except FSError:
        pass
    fs.rm("/home/alice", recursive=True)
    assert fs.ls("/home") == []

    # not-a-directory
    fs.write("/f.txt", "data")
    try:
        fs.ls("/f.txt/inside")
        assert False
    except FSError:
        pass

    # EXTENSION: readonly
    fs.write("/locked.txt", "secret")
    fs.chmod("/locked.txt", True)
    try:
        fs.write("/locked.txt", "hacked")
        assert False
    except FSError:
        pass
    try:
        fs.append("/locked.txt", "x")
        assert False
    except FSError:
        pass
    assert fs.read("/locked.txt") == "secret"
    fs.chmod("/locked.txt", False)
    fs.write("/locked.txt", "unlocked")
    assert fs.read("/locked.txt") == "unlocked"


if __name__ == "__main__":
    tests()
    print("All tests passed.")

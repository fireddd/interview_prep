"""
=============================================================================
Day 72 — In-Memory File System (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Dropbox, Google, Meta, Amazon.

This is a 90-minute "machine coding" round: you build a working, tested
program end-to-end with no interviewer hand-holding. Marks are for a running
demo, clean SRP-respecting classes, and the ability to bolt on the mid-round
"live extension" without rewriting the tree engine.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build an in-memory file system: a tree of directories and files rooted at "/".
It supports the operations a shell exposes — mkdir, create/write/append/read
file content, ls, rm (file or recursive dir), mv/rename, find by name or glob,
and du (recursive byte size). Absolute paths ("/a/b/c") are resolved through
the tree, with clear errors for missing paths, "not a directory", and
"already exists".

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. mkdir(path, parents=False). With parents=True this is `mkdir -p`: create
   every missing intermediate directory. Without it, a missing parent is an
   error, and an existing target is an error.
2. Files: create/write(path, content) overwrites; append(path, content) adds;
   read(path) returns the stored text. Writing creates the file if absent
   (parent must exist).
3. ls(path): list the immediate children of a directory SORTED by name. ls of
   a file returns just that file's name.
4. rm(path, recursive=False): remove a file; remove a directory only when
   recursive=True (else error), deleting its whole subtree.
5. mv(src, dst): move or rename a node. If dst is an existing directory, move
   src INTO it keeping src's name; otherwise dst is the new path/name.
6. find(start, pattern): return absolute paths of all nodes under `start`
   whose name matches a glob pattern (fnmatch: *, ?, [seq]).
7. du(path): total bytes of file content in the subtree (a file's size is
   len(content) in bytes; directories add up their children).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services, no
  real disk I/O.
- Deterministic and unattended: no input(), no wall-clock dependence in
  assertions. ls sorts so output is stable.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Are paths always absolute, or is there a working directory / cwd? (Absolute
  only here; cwd + relative paths are a clean extension.)
- Does write() create missing parent directories? (No — parent must exist;
  only mkdir -p creates intermediates. Matches real `touch`.)
- Is du measured in bytes or blocks? (Bytes = len(content.encode()).)
- Does mv into an existing directory keep the source name or error on clash?
  (Keeps source name; clashing an existing child name raises.)
- Is find's pattern matched against the node NAME or the full path? (Name,
  via fnmatch, like `find . -name`.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Persistence to real disk, serialization, mmap.
- Working directory / relative paths / "." and "..".
- Permissions/ownership beyond the live-extension readonly flag.
- Concurrency / locking (single-threaded model).
- Hard links, inodes, file handles/streaming.

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add a readonly flag so protected files reject writes." Enabled because File
  owns its own write/append; we gate them on a flag and add chmod(). No tree,
  path-parser, or FileSystem method changes.
- (Others they might throw:) symbolic links (a SymLink node the resolver
  follows), a working directory + relative paths, a size cap per directory.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: PathParser parses, nodes model the tree, FileSystem
  orchestrates — each owns one concern.
- Extensibility & OCP: Composite lets a new node type (symlink) or a File flag
  (readonly) slot in without touching the resolver.
- Correctness & edge cases: mkdir without -p on a missing parent, already
  exists, not-a-directory, rm of a non-empty dir without recursive, mv into a
  directory vs rename, du of an empty tree.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  FileSystemNode (abstract)   — shared name + size() contract. COMPOSITE root.
  File(FileSystemNode)        — leaf: holds content, owns write/append/read.
  Directory(FileSystemNode)   — composite: name -> child node map.
  PathParser                  — splits "/a/b/c" into ["a","b","c"] (SRP: the
                                only place that knows path syntax).
  FileSystem                  — facade: resolves paths and runs operations.
  FSError                     — one error type with clear messages.

Patterns & why:
  Composite  — File and Directory share FileSystemNode; size()/traversal
               recurse uniformly, so du/find/rm treat leaves and dirs alike.
  Facade     — FileSystem is the single public surface; callers never poke a
               Directory's child dict directly.
  SRP        — PathParser isolates path syntax; nodes isolate content/children;
               FileSystem isolates resolution + operation orchestration.

TIME BUDGET (90 min):
  10 read/clarify + sketch node hierarchy
  15 FileSystemNode / File / Directory + size() (Composite)
  10 PathParser + resolver (_resolve, _resolve_parent)
  25 mkdir(-p) / write / append / read / ls
  15 rm(recursive) / mv (rename vs into-dir) / find / du
  15 main() demo + asserts + readonly live extension
=============================================================================
"""

from __future__ import annotations

import fnmatch
from abc import ABC, abstractmethod
from typing import Dict, List, Optional


# --- Errors -----------------------------------------------------------------

class FSError(Exception):
    """Every failed operation raises this with a shell-like message."""


# --- Path parsing (SRP: the only place that knows path syntax) --------------

class PathParser:
    """Turns an absolute path string into a list of names. Nothing else here
    understands slashes — keeps path syntax in one testable place."""

    @staticmethod
    def split(path: str) -> List[str]:
        if not path.startswith("/"):
            raise FSError(f"path must be absolute: {path!r}")
        # "/" -> [], "/a/b" -> ["a","b"]; drop empties from // or trailing /
        return [p for p in path.split("/") if p]

    @staticmethod
    def basename(path: str) -> str:
        parts = PathParser.split(path)
        if not parts:
            raise FSError("cannot take basename of root")
        return parts[-1]


# --- Composite: nodes -------------------------------------------------------

class FileSystemNode(ABC):
    """Composite root. A node knows its own name and can report its size."""

    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def size(self) -> int:
        """Total bytes of file content in (and under) this node."""


class File(FileSystemNode):
    """Leaf node. Owns its content and the rules for mutating it (so a
    readonly flag lives here, not in FileSystem)."""

    def __init__(self, name: str, content: str = ""):
        super().__init__(name)
        self.content = content
        self.readonly = False  # live-extension hook; core never sets it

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


class Directory(FileSystemNode):
    """Composite node. Maps child name -> node and recurses for size()."""

    def __init__(self, name: str):
        super().__init__(name)
        self.children: Dict[str, FileSystemNode] = {}

    def size(self) -> int:
        return sum(child.size() for child in self.children.values())

    def get(self, name: str) -> Optional[FileSystemNode]:
        return self.children.get(name)

    def add(self, node: FileSystemNode) -> None:
        self.children[node.name] = node

    def remove(self, name: str) -> None:
        del self.children[name]

    def names_sorted(self) -> List[str]:
        return sorted(self.children.keys())


# --- Facade: the file system ------------------------------------------------

class FileSystem:
    """Resolves absolute paths through the tree and runs operations. Callers
    never touch nodes directly — this is the whole public surface."""

    def __init__(self):
        self._root = Directory("")  # root's name is empty; path is "/"

    # -- resolution ---------------------------------------------------------

    def _resolve(self, path: str) -> FileSystemNode:
        """Return the node at path, or raise if any component is missing or a
        non-final component is not a directory."""
        node: FileSystemNode = self._root
        for part in PathParser.split(path):
            if not isinstance(node, Directory):
                raise FSError(f"not a directory: {node.name!r}")
            child = node.get(part)
            if child is None:
                raise FSError(f"no such path: {path!r}")
            node = child
        return node

    def _resolve_parent(self, path: str) -> Directory:
        """Return the directory that should contain the basename of path."""
        parts = PathParser.split(path)
        if not parts:
            raise FSError("root has no parent")
        parent = self._resolve("/" + "/".join(parts[:-1]))
        if not isinstance(parent, Directory):
            raise FSError(f"not a directory: {parent.name!r}")
        return parent

    # -- directories --------------------------------------------------------

    def mkdir(self, path: str, parents: bool = False) -> None:
        parts = PathParser.split(path)
        if not parts:
            raise FSError("cannot mkdir root")
        node: FileSystemNode = self._root
        for i, part in enumerate(parts):
            if not isinstance(node, Directory):
                raise FSError(f"not a directory: {node.name!r}")
            child = node.get(part)
            last = i == len(parts) - 1
            if child is None:
                if not last and not parents:
                    raise FSError(f"missing intermediate directory: {part!r}")
                new_dir = Directory(part)
                node.add(new_dir)
                node = new_dir
            else:
                if last and not parents:
                    raise FSError(f"already exists: {path!r}")
                node = child

    # -- files --------------------------------------------------------------

    def write(self, path: str, content: str) -> None:
        """Create-or-overwrite. Parent must exist; target must not be a dir."""
        parent = self._resolve_parent(path)
        name = PathParser.basename(path)
        existing = parent.get(name)
        if isinstance(existing, Directory):
            raise FSError(f"is a directory: {path!r}")
        if isinstance(existing, File):
            existing.write(content)
        else:
            parent.add(File(name, content))

    def append(self, path: str, content: str) -> None:
        node = self._resolve(path)
        if not isinstance(node, File):
            raise FSError(f"not a file: {path!r}")
        node.append(content)

    def read(self, path: str) -> str:
        node = self._resolve(path)
        if not isinstance(node, File):
            raise FSError(f"not a file: {path!r}")
        return node.read()

    # -- listing ------------------------------------------------------------

    def ls(self, path: str) -> List[str]:
        node = self._resolve(path)
        if isinstance(node, Directory):
            return node.names_sorted()
        return [node.name]  # ls of a file names just that file

    # -- removal ------------------------------------------------------------

    def rm(self, path: str, recursive: bool = False) -> None:
        node = self._resolve(path)
        if isinstance(node, Directory) and node.children and not recursive:
            raise FSError(f"directory not empty: {path!r} (use recursive)")
        parent = self._resolve_parent(path)
        parent.remove(node.name)

    # -- move / rename ------------------------------------------------------

    def mv(self, src: str, dst: str) -> None:
        node = self._resolve(src)
        src_parent = self._resolve_parent(src)

        # If dst is an existing directory, move src INTO it, keeping its name.
        try:
            dst_node = self._resolve(dst)
        except FSError:
            dst_node = None

        if isinstance(dst_node, Directory):
            target_dir, new_name = dst_node, node.name
        else:
            target_dir = self._resolve_parent(dst)
            new_name = PathParser.basename(dst)
            if new_name in target_dir.children:
                raise FSError(f"already exists: {dst!r}")

        src_parent.remove(node.name)
        node.name = new_name
        target_dir.add(node)

    # -- search -------------------------------------------------------------

    def find(self, start: str, pattern: str) -> List[str]:
        """Absolute paths of nodes under `start` whose NAME matches the glob."""
        root_node = self._resolve(start)
        base = "" if start == "/" else start.rstrip("/")
        matches: List[str] = []
        self._walk(root_node, base, pattern, matches)
        return sorted(matches)

    def _walk(self, node: FileSystemNode, path: str,
              pattern: str, out: List[str]) -> None:
        if fnmatch.fnmatch(node.name, pattern) and path:
            out.append(path)
        if isinstance(node, Directory):
            for child in node.children.values():
                self._walk(child, f"{path}/{child.name}", pattern, out)

    # -- size ---------------------------------------------------------------

    def du(self, path: str) -> int:
        return self._resolve(path).size()

    # -- live-extension helper ----------------------------------------------

    def chmod(self, path: str, readonly: bool) -> None:
        node = self._resolve(path)
        if not isinstance(node, File):
            raise FSError(f"not a file: {path!r}")
        node.readonly = readonly


# --- Demo -------------------------------------------------------------------

def main() -> None:
    fs = FileSystem()

    # ---- mkdir -p creates intermediates ---------------------------------
    fs.mkdir("/home/alice/projects", parents=True)
    assert fs.ls("/") == ["home"]
    assert fs.ls("/home") == ["alice"]
    assert fs.ls("/home/alice") == ["projects"]
    print("[ok] mkdir -p")

    # ---- mkdir without -p: missing parent + already-exists are errors ---
    try:
        fs.mkdir("/no/such/dir")  # parent missing, no -p
        assert False, "expected error"
    except FSError:
        pass
    try:
        fs.mkdir("/home")  # already exists
        assert False, "expected error"
    except FSError:
        pass
    print("[ok] mkdir errors (missing parent, already exists)")

    # ---- write / read / append ------------------------------------------
    fs.write("/home/alice/notes.txt", "hello")
    assert fs.read("/home/alice/notes.txt") == "hello"
    fs.append("/home/alice/notes.txt", " world")
    assert fs.read("/home/alice/notes.txt") == "hello world"
    fs.write("/home/alice/notes.txt", "reset")  # overwrite
    assert fs.read("/home/alice/notes.txt") == "reset"
    print("[ok] write/read/append")

    # ---- write into a missing directory errors --------------------------
    try:
        fs.write("/home/bob/x.txt", "nope")  # /home/bob missing
        assert False, "expected error"
    except FSError:
        pass
    print("[ok] write requires existing parent")

    # ---- ls sorted -------------------------------------------------------
    fs.write("/home/alice/zeta.txt", "z")
    fs.write("/home/alice/alpha.txt", "a")
    assert fs.ls("/home/alice") == ["alpha.txt", "notes.txt", "projects",
                                    "zeta.txt"]
    print("[ok] ls sorted")

    # ---- du: recursive byte total ---------------------------------------
    # notes.txt=5, zeta.txt=1, alpha.txt=1 -> 7 under /home/alice
    assert fs.du("/home/alice") == 7
    assert fs.du("/") == 7
    fs.append("/home/alice/notes.txt", "!!")  # +2 bytes
    assert fs.du("/home/alice") == 9
    print("[ok] du recursive")

    # ---- find by name / glob --------------------------------------------
    assert fs.find("/", "*.txt") == [
        "/home/alice/alpha.txt",
        "/home/alice/notes.txt",
        "/home/alice/zeta.txt",
    ]
    assert fs.find("/home/alice", "alpha.*") == ["/home/alice/alpha.txt"]
    assert fs.find("/", "nomatch") == []
    print("[ok] find glob")

    # ---- mv: rename (dst not existing) ----------------------------------
    fs.mv("/home/alice/zeta.txt", "/home/alice/omega.txt")
    assert fs.read("/home/alice/omega.txt") == "z"
    assert "zeta.txt" not in fs.ls("/home/alice")
    print("[ok] mv rename")

    # ---- mv: into an existing directory keeps the name ------------------
    fs.mkdir("/archive")
    fs.mv("/home/alice/omega.txt", "/archive")  # dst is a dir -> move into it
    assert fs.read("/archive/omega.txt") == "z"
    assert "omega.txt" not in fs.ls("/home/alice")
    print("[ok] mv into directory")

    # ---- rm: file, and recursive dir ------------------------------------
    fs.rm("/archive/omega.txt")
    assert fs.ls("/archive") == []
    try:
        fs.rm("/home/alice")  # non-empty, no recursive
        assert False, "expected error"
    except FSError:
        pass
    fs.rm("/home/alice", recursive=True)
    assert fs.ls("/home") == []
    print("[ok] rm file + recursive dir")

    # ---- not-a-directory error ------------------------------------------
    fs.write("/f.txt", "data")
    try:
        fs.ls("/f.txt/inside")  # treating a file as a directory
        assert False, "expected error"
    except FSError:
        pass
    print("[ok] not-a-directory error")

    # ---- LIVE EXTENSION: readonly flag, zero tree/resolver change -------
    fs.write("/locked.txt", "secret")
    fs.chmod("/locked.txt", readonly=True)
    try:
        fs.write("/locked.txt", "hacked")
        assert False, "expected read-only error"
    except FSError:
        pass
    try:
        fs.append("/locked.txt", "x")
        assert False, "expected read-only error"
    except FSError:
        pass
    assert fs.read("/locked.txt") == "secret"  # reads still work
    fs.chmod("/locked.txt", readonly=False)
    fs.write("/locked.txt", "unlocked")
    assert fs.read("/locked.txt") == "unlocked"
    print("[ok] readonly live extension")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Composite is the backbone: File (leaf) and Directory (composite) share
#   FileSystemNode, so size()/find/rm recurse uniformly and du is a one-line
#   sum over children. Adding a symlink node type slots into the same resolver.
# - Keep path syntax in ONE place. PathParser is the only code that knows about
#   slashes; the resolver walks a list of names. This is the SRP seam that
#   makes cwd/relative-path support a localized change later.
# - The resolver has two flavors: _resolve (the node itself) and
#   _resolve_parent (its container), which is exactly what create/rm/mv need —
#   they mutate the parent's child map, never a global structure.
# - mv encodes a real shell rule: dst-is-a-directory means "move into it,"
#   otherwise "rename to it." Deciding that in one method keeps callers simple.
# - The live extension proves OCP: writeability rules live on File (write/
#   append guard on a flag), so a readonly feature is a flag + chmod() with no
#   edit to the tree walk, the resolver, or any FileSystem operation.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru: Composite pattern — treating files and directories
#   uniformly as a tree — the core model here —
#   https://refactoring.guru/design-patterns/composite
# - Wikipedia: Trie — the prefix-tree structure that also underlies path
#   lookup by segment —
#   https://en.wikipedia.org/wiki/Trie
# =============================================================================

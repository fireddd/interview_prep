"""Extension 1 (SDE-1) — Symlink audit: an fsck pass for dangling and looping links.

A dangling symlink is a legal, permitted state in this file system — that is a design decision,
written down in the contract, not a bug. Which is exactly why an operator needs a way to ask
"which of my links are currently broken, and are any of them cycles?" before a deploy discovers
it for them.

The whole point of this extension is that it costs you *nothing* in the tree. `FSVisitor` is
already the seam: a new traversal is a new visitor, and `File`, `Directory` and `SymLink` are not
touched, exactly as `DiskUsageVisitor` and `TreeVisitor` were not allowed to touch them.

Two file-system-specific details do the real work here:

  * The visitor **does not follow symlinks**. It walks the tree; `visit_symlink` classifies the
    link and returns. A traversal that recursed into link targets would never terminate on the
    `/mnt/root-link -> /` in the demo, and `DiskUsageVisitor` declines to follow for the same
    reason. Classification is done by asking the resolver, which is the only component that
    knows how to follow anything.
  * The three failure modes are three different exceptions, and the audit reports them
    separately: `FsNotFoundError` is a target that does not exist, `NotADirectoryFsError` is a
    target path that runs *through* a file, and `SymlinkLoopError` is the hop budget firing on a
    cycle. Collapsing them into "broken" throws away the only diagnosis anyone wants.

Client contract delta: none. This is a read, added through the existing `visit(visitor, path)`
entry point, and it changes nothing a caller may already rely on.

    python3 problems/in-memory-file-system/extension_1_symlink_audit.py
"""
from __future__ import annotations

from solution import (
    Directory,
    FakeClock,
    File,
    FileSystem,
    FSVisitor,
    FsNotFoundError,
    NotADirectoryFsError,
    SymLink,
    SymlinkLoopError,
)


class SymlinkAudit(FSVisitor[int]):
    """Classifies every symlink in a subtree. Returns how many links were examined.

    Holds a reference to the file system because resolution is the file system's job, not the
    visitor's — reimplementing the walk here would mean reimplementing `..`, the hop budget and
    the error taxonomy, and getting one of them subtly wrong.
    """

    def __init__(self, fs: FileSystem) -> None:
        self._fs = fs
        self.healthy: list[tuple[str, str]] = []
        self.dangling: list[str] = []
        self.through_a_file: list[str] = []
        self.loops: list[str] = []
        self.nodes_visited = 0

    # -- the traversal -------------------------------------------------------------------
    def visit_file(self, node: File) -> int:
        self.nodes_visited += 1
        return 0

    def visit_directory(self, node: Directory) -> int:
        self.nodes_visited += 1
        return sum(child.accept(self) for child in node.children.values())

    def visit_symlink(self, node: SymLink) -> int:
        self.nodes_visited += 1
        path = node.path
        try:
            target = self._fs.stat(path)  # follow=True: this is where the hop budget lives
        except SymlinkLoopError:
            self.loops.append(path)
        except NotADirectoryFsError:
            self.through_a_file.append(path)
        except FsNotFoundError:
            self.dangling.append(path)
        else:
            self.healthy.append((path, target.path))
        return 1  # and pointedly does not recurse into the target

    # -- reporting -----------------------------------------------------------------------
    @property
    def broken(self) -> list[str]:
        return sorted(self.dangling + self.through_a_file + self.loops)

    def report(self) -> list[str]:
        lines = [f"{len(self.healthy)} healthy, {len(self.broken)} broken"]
        for path in sorted(self.dangling):
            lines.append(f"  dangling        {path}")
        for path in sorted(self.through_a_file):
            lines.append(f"  not-a-directory {path}")
        for path in sorted(self.loops):
            lines.append(f"  symlink loop    {path}")
        return lines


def build() -> FileSystem:
    fs = FileSystem(clock=FakeClock())
    fs.mkdir("/src/app", parents=True)
    fs.mkdir("/docs")
    fs.mkdir("/mnt")
    fs.write("/src/app/main.py", "print('hello')\n")
    fs.write("/docs/readme.md", "# Docs\n")

    fs.symlink("/src/app/main.py", "/docs/main.py")            # healthy, points at a file
    fs.symlink("/src/app", "/docs/app")                        # healthy, points at a directory
    fs.symlink("/docs/main.py", "/docs/main-alias.py")         # healthy, link to a link
    fs.symlink("/", "/mnt/root-link")                          # healthy, and a traversal trap
    fs.symlink("/src/generated/out.js", "/docs/build.js")      # dangling: nothing there
    fs.symlink("/docs/readme.md/section", "/docs/section")     # target runs through a file
    fs.symlink("/docs/loop-b", "/docs/loop-a")                 # cycle, half one
    fs.symlink("/docs/loop-a", "/docs/loop-b")                 # cycle, half two
    return fs


def main() -> None:
    fs = build()
    print("== The tree ==")
    print(fs.tree())

    audit = SymlinkAudit(fs)
    examined = fs.visit(audit)
    print("== Audit ==")
    print("\n".join(f"  {line}" for line in audit.report()))

    assert examined == 8, examined
    assert audit.dangling == ["/docs/build.js"], audit.dangling
    assert audit.through_a_file == ["/docs/section"], audit.through_a_file
    assert sorted(audit.loops) == ["/docs/loop-a", "/docs/loop-b"], audit.loops
    assert audit.broken == [
        "/docs/build.js", "/docs/loop-a", "/docs/loop-b", "/docs/section",
    ], audit.broken

    # A healthy link reports what it actually resolved to, which is the useful half.
    resolved = dict(audit.healthy)
    assert resolved["/docs/main.py"] == "/src/app/main.py", resolved
    assert resolved["/docs/main-alias.py"] == "/src/app/main.py", resolved  # two hops
    assert resolved["/docs/app"] == "/src/app", resolved
    assert resolved["/mnt/root-link"] == "/", resolved
    print(f"  /docs/main-alias.py resolved through two hops to {resolved['/docs/main-alias.py']}")

    # The proof the walk is a *tree* walk: /mnt/root-link points at the root, so a traversal
    # that followed symlinks would still be running. 15 nodes exist, 15 nodes were visited.
    assert audit.nodes_visited == 15, audit.nodes_visited
    print(f"  visited {audit.nodes_visited} nodes exactly once despite /mnt/root-link -> /")

    print("== Same visitor, narrowed to a subtree ==")
    scoped = SymlinkAudit(fs)
    assert fs.visit(scoped, "/src") == 0, "no symlinks under /src"
    assert scoped.broken == [] and scoped.nodes_visited == 3, scoped.nodes_visited

    print("== Fixing a broken link is visible on the next pass ==")
    fs.mkdir("/src/generated")
    fs.write("/src/generated/out.js", "console.log(1)\n")
    after = SymlinkAudit(fs)
    fs.visit(after)
    assert after.dangling == [], after.dangling
    assert len(after.healthy) == 5, len(after.healthy)
    assert after.broken == ["/docs/loop-a", "/docs/loop-b", "/docs/section"], after.broken
    print(f"  after creating the missing target: {len(after.healthy)} healthy, "
          f"{len(after.broken)} broken (the cycle and the bad path remain)")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

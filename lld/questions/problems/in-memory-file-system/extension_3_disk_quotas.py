"""Extension 3 (Staff) — Per-user disk quotas, and what a hard link does to them.

Every user gets a home under `/home/<user>` and a byte budget. Writes and links that would
exceed it are refused. Ten lines of bookkeeping, except for one thing:

    fs.write("/home/alice/data.bin", "x" * 40)
    fs.link("/home/alice/data.bin", "/home/bob/shared.bin")

One inode. One set of 40 bytes. Two names, in two different users' trees. Whose quota does it
come out of? There is no answer that is simply correct, and the three candidates each break
something a caller was relying on:

  * **Charge both, in full.** Alice is charged 40, Bob is charged 40, and the disk holds 40.
    The sum of per-user usage now exceeds the physical total, so an operator who sizes the
    volume by adding up quotas over-provisions.
  * **Charge the creator.** Bob links the file, is charged nothing, and Alice cannot get her
    bytes back — Bob has pinned them. Worse, when Alice unlinks *her* name the charge has to go
    somewhere: either it evaporates and 40 live bytes are billed to nobody (a two-command recipe
    for free storage), or it silently transfers to Bob, who is now over quota because of an
    operation he did not perform.
  * **Split it, size / nlink.** 20 each. Quota stops being integral, every user's usage changes
    when an unrelated user links or unlinks, and a chain of unlinks charges different amounts
    depending on the order it happens in.

**The resolution here: charge every holder, in full.** A quota is a bound on what you may
*hold*, not an invoice for physical bytes. Concretely that buys three properties:

  1. `usage(u) == disk_usage("/home/u")`, exactly, always. Quota accounting *is* `du` on the
     home directory. Under any other scheme `du` and `quota` disagree, and that discrepancy is
     the single thing operators file tickets about.
  2. No free-riding and no unbilled bytes: while an inode has a name in any home, at least one
     user is charged its full size. You can never reduce your bill by handing a link to someone
     else, and bytes never become nobody's problem.
  3. Order-independence: charges depend only on the current shape of the tree, never on who
     created what first or on the sequence of unlinks.

**What `disk_usage` now means.** Unchanged, per path: the bytes of the distinct inodes reachable
under it, each counted once. What changes is a property callers assumed without noticing — it is
**no longer additive across sibling subtrees**. `sum(disk_usage(home) for every home)` is `>=`
`disk_usage("/home")`, equal only when no inode has names in two homes. Anyone summing per-user
`du` to get a fleet total is now computing an upper bound, and must be told so.

**The sharp edge, stated rather than hidden.** Because both holders are charged in full, a write
through *Alice's* name can be refused because *Bob* is near his limit — the error names Bob, so
the failure is at least diagnosable. That is the price of property 2, and it is a real one: Bob
can degrade Alice by linking her file and then filling his own home. The mitigation is not in the
accounting layer, it is the one real systems reached for after the same discovery — refusing
cross-user hard links unless the linker can also write the source (`fs.protected_hardlinks`),
which needs the ownership model this problem lists as out of scope.

Two deliberate exclusions: directories are free (they hold no bytes, matching `DiskUsageVisitor`),
and symlinks are free (`visit_symlink` returns 0). A symlink's target string is real memory, so
this is a small, knowing loophole kept for consistency with `du` rather than for correctness.

Client contract delta:
  * New: `set_quota(user, limit)`, `usage(user)`, `report()`.
  * `write` and `link` **raise** `QuotaExceededError` (a `FileSystemError`) — a new failure mode
    on operations that could previously fail only for structural reasons.
  * `write` may fail because of **another user's** quota, when the target inode is hard-linked
    into that user's home.
  * `move` **raises** `QuotaExceededError` when relocating a subtree across a home boundary
    would put the receiving user over. The tree is untouched when it does.
  * **New guarantee:** `usage(u) == disk_usage(home_of(u))` after every operation, including
    every failed one.
  * **Weakened guarantee:** per-subtree `disk_usage` is no longer additive across homes.

    python3 problems/in-memory-file-system/extension_3_disk_quotas.py
"""
from __future__ import annotations

import threading
import time
from collections.abc import Iterable
from typing import Callable

from solution import (
    Directory,
    FakeClock,
    File,
    FileSystem,
    FileSystemError,
    FSNode,
    FsNotFoundError,
    Inode,
)


class QuotaExceededError(FileSystemError):
    """The operation would put some user over their byte budget. Nothing was changed."""


Ledger = tuple[dict[str, int], dict[int, dict[str, int]]]


class QuotaFileSystem(FileSystem):
    """`FileSystem` with per-home byte budgets, charged to every holder of an inode.

    Subclasses rather than wraps, and the reason is the same one extension 2 ran into: the
    quota check is a *precondition on a mutation*, and the base class exposes no hook between
    "resolve the parent" and "splice the node". A wrapper could only check before calling and
    hope nothing changed in between — which under a shared lock is exactly the race the base
    class was careful to close.

    The ledger is two maps: `_charged[user]` is the running total, and `_holders[id(inode)]` is
    how many names each user has for that inode. The second one is what makes a *second* name
    in the same home free while a first name in a different home is not.
    """

    def __init__(self, clock: Callable[[], float] = time.time, *, home_root: str = "/home") -> None:
        super().__init__(clock=clock)
        self._home = [part for part in home_root.split("/") if part]
        self._quota: dict[str, int] = {}
        self._charged: dict[str, int] = {}
        self._holders: dict[int, dict[str, int]] = {}

    # -- administration ------------------------------------------------------------------
    def set_quota(self, user: str, limit: int) -> str:
        """Register a user, create their home, and set their budget in bytes."""
        with self._lock:
            self._quota[user] = limit
            self._charged.setdefault(user, 0)
            home = self.home_of(user)
            self.mkdir(home, parents=True)
            return home

    def home_of(self, user: str) -> str:
        return "/" + "/".join([*self._home, user])

    def usage(self, user: str) -> int:
        with self._lock:
            return self._charged.get(user, 0)

    def remaining(self, user: str) -> int:
        with self._lock:
            return self._quota[user] - self._charged.get(user, 0)

    def report(self) -> list[str]:
        with self._lock:
            return [
                f"{user:<6} {self._charged.get(user, 0):>4}/{limit}B"
                for user, limit in sorted(self._quota.items())
            ]

    # -- mutations, each of which must keep the ledger true -------------------------------
    def write(self, path: str, content: str, *, append: bool = False) -> File:
        with self._lock:
            added = len(content.encode())
            try:
                node: FSNode | None = self._resolver.resolve(path)
            except FsNotFoundError:
                node = None

            if isinstance(node, File):
                # An existing inode: everyone holding a name for it pays for the growth. This
                # is where another user's quota can refuse your write.
                delta = added if append else added - node.inode.size
                holders = list(self._holders.get(id(node.inode), {}))
                self._require(holders, delta)
                result = super().write(path, content, append=append)
                for user in holders:
                    self._charged[user] = self._charged.get(user, 0) + delta
                return result

            if node is not None:
                return super().write(path, content, append=append)  # a directory: base raises

            parent, _ = self._resolver.parent_of(path)
            user = self._user_of(parent)
            self._require([user], added)
            created = super().write(path, content)
            self._hold(user, created.inode)
            return created

    def link(self, source: str, target: str) -> File:
        with self._lock:
            node = self._resolver.resolve(source)
            if not isinstance(node, File):
                return super().link(source, target)  # base raises IsADirectoryFsError
            parent, _ = self._resolver.parent_of(target)
            user = self._user_of(parent)
            # A second name in a home you already have a name in is free; the bytes are already
            # reachable from your tree and `du` would not count them twice either.
            cost = 0 if self._holds(user, node.inode) else node.inode.size
            self._require([user], cost)
            created = super().link(source, target)
            self._hold(user, node.inode)
            return created

    def unlink(self, path: str) -> int:
        with self._lock:
            node = self._resolver.resolve(path, follow=False)
            owned = self._owned_inodes(node) if isinstance(node, File) else []
            remaining = super().unlink(path)
            for user, inode in owned:
                self._drop(user, inode)
            return remaining

    def rmdir(self, path: str, *, recursive: bool = False) -> None:
        with self._lock:
            node = self._resolver.resolve(path, follow=False)
            owned = self._owned_inodes(node) if isinstance(node, Directory) else []
            super().rmdir(path, recursive=recursive)  # raises before the ledger is touched
            for user, inode in owned:
                self._drop(user, inode)

    def move(self, source: str, destination: str) -> FSNode:
        """Relocating a subtree across a home boundary transfers the charge for every file in it.

        The ledger is applied *first* and the tree second, so there is never a tree change to
        undo: if the projected charge breaks a quota, or if the splice itself fails, the ledger
        is restored from a snapshot and the tree was never touched. Snapshotting is honest here
        because the ledger is small — one int per user, one small dict per inode — and copying
        it is far cheaper than reasoning about a half-applied transfer.
        """
        with self._lock:
            node = self._resolver.resolve(source, follow=False)
            dest_parent, _ = self._resolver.parent_of(destination)
            target_user = self._user_of(dest_parent)
            owned = self._owned_inodes(node)  # while still attached: paths name the old owner

            saved = self._snapshot()
            try:
                for user, inode in owned:
                    self._drop(user, inode)
                for _, inode in owned:
                    self._hold(target_user, inode)
                self._check_all()
                return super().move(source, destination)
            except Exception:
                self._restore(saved)
                raise

    # -- the ledger ------------------------------------------------------------------------
    def _user_of(self, directory: Directory | None) -> str | None:
        """Which home a directory lives in, or None for anything outside `/home`."""
        if directory is None:
            return None
        parts = [part for part in directory.path.split("/") if part]
        depth = len(self._home)
        if len(parts) > depth and parts[:depth] == self._home:
            return parts[depth]
        return None

    def _owned_inodes(self, node: FSNode) -> list[tuple[str | None, Inode]]:
        """Every (owner, inode) pair for the file *names* in a subtree. Repeats are meaningful."""
        if isinstance(node, File):
            return [(self._user_of(node.parent), node.inode)]
        if isinstance(node, Directory):
            pairs: list[tuple[str | None, Inode]] = []
            for child in node.children.values():
                pairs.extend(self._owned_inodes(child))
            return pairs
        return []  # a symlink holds no bytes, exactly as DiskUsageVisitor decided

    def _holds(self, user: str | None, inode: Inode) -> bool:
        return user is not None and self._holders.get(id(inode), {}).get(user, 0) > 0

    def _hold(self, user: str | None, inode: Inode) -> None:
        """Record one more name for `user`. Charges only for the *first* name they hold."""
        if user is None:
            return
        held = self._holders.setdefault(id(inode), {})
        if held.get(user, 0) == 0:
            self._charged[user] = self._charged.get(user, 0) + inode.size
        held[user] = held.get(user, 0) + 1

    def _drop(self, user: str | None, inode: Inode) -> None:
        """Remove one name. Refunds only when the user's *last* name for the inode goes."""
        if user is None:
            return
        held = self._holders.get(id(inode))
        if not held or held.get(user, 0) == 0:
            return
        held[user] -= 1
        if held[user] == 0:
            del held[user]
            self._charged[user] = self._charged.get(user, 0) - inode.size
            if not held:
                del self._holders[id(inode)]

    def _require(self, users: Iterable[str | None], delta: int) -> None:
        if delta <= 0:
            return
        for user in users:
            if user is None or user not in self._quota:
                continue  # outside every home, or unregistered: unlimited, and uncharged
            projected = self._charged.get(user, 0) + delta
            if projected > self._quota[user]:
                raise QuotaExceededError(
                    f"{user} would hold {projected}B against a {self._quota[user]}B quota"
                )

    def _check_all(self) -> None:
        for user, limit in self._quota.items():
            used = self._charged.get(user, 0)
            if used > limit:
                raise QuotaExceededError(f"{user} would hold {used}B against a {limit}B quota")

    def _snapshot(self) -> Ledger:
        return dict(self._charged), {k: dict(v) for k, v in self._holders.items()}

    def _restore(self, saved: Ledger) -> None:
        self._charged, self._holders = saved


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
def invariant(fs: QuotaFileSystem, *users: str) -> None:
    """The guarantee the whole scheme was chosen for: quota accounting *is* `du` on the home."""
    for user in users:
        home = fs.home_of(user)
        assert fs.usage(user) == fs.disk_usage(home), (user, fs.usage(user), fs.disk_usage(home))


def refuse(call: Callable[[], object]) -> QuotaExceededError:
    try:
        call()
    except QuotaExceededError as exc:
        return exc
    raise AssertionError("expected QuotaExceededError")


def main() -> None:
    fs = QuotaFileSystem(clock=FakeClock())
    fs.set_quota("alice", 100)
    fs.set_quota("bob", 60)

    print("== One inode, two homes: both holders are charged in full ==")
    fs.write("/home/alice/data.bin", "x" * 40)
    assert fs.usage("alice") == 40 and fs.usage("bob") == 0
    fs.link("/home/alice/data.bin", "/home/bob/shared.bin")
    assert fs.usage("alice") == 40, fs.usage("alice")
    assert fs.usage("bob") == 40, fs.usage("bob")
    assert fs.stat("/home/alice/data.bin").links == 2
    # The headline consequence, asserted rather than described: per-user usage no longer sums
    # to the physical total. 80B of quota consumed, 40B of bytes in existence.
    assert fs.usage("alice") + fs.usage("bob") == 80
    assert fs.disk_usage("/home") == 40, fs.disk_usage("/home")
    print(f"  charged alice={fs.usage('alice')}B bob={fs.usage('bob')}B, "
          f"du(/home)={fs.disk_usage('/home')}B  <- 80 charged, 40 on disk")
    invariant(fs, "alice", "bob")

    print("== A second name in your own home is free ==")
    fs.link("/home/bob/shared.bin", "/home/bob/shared-alias.bin")
    assert fs.usage("bob") == 40, fs.usage("bob")
    assert fs.stat("/home/bob/shared.bin").links == 3
    print(f"  bob now holds two names for it and is still charged {fs.usage('bob')}B")
    invariant(fs, "alice", "bob")

    print("== Alice's write is refused because Bob is near his limit ==")
    exc = refuse(lambda: fs.write("/home/alice/data.bin", "y" * 30, append=True))
    print(f"  QuotaExceededError: {exc}")
    assert "bob" in str(exc), "the error must name the user who is actually constrained"
    assert len(fs.read("/home/alice/data.bin")) == 40, "a refused write changes nothing"
    assert fs.usage("alice") == 40 and fs.usage("bob") == 40
    invariant(fs, "alice", "bob")

    fs.write("/home/alice/data.bin", "y" * 15, append=True)
    assert fs.usage("alice") == 55 and fs.usage("bob") == 55, fs.report()
    print(f"  a 15B append fits: {' | '.join(fs.report())}")
    invariant(fs, "alice", "bob")

    print("== Bytes are never unbilled: Alice drops her name, Bob keeps the charge ==")
    remaining = fs.unlink("/home/alice/data.bin")
    assert remaining == 2, remaining
    assert fs.usage("alice") == 0, fs.usage("alice")
    assert fs.usage("bob") == 55, fs.usage("bob")
    assert fs.disk_usage("/home") == 55, "the bytes are still there, and still billed"
    print(f"  alice={fs.usage('alice')}B bob={fs.usage('bob')}B, du(/home)="
          f"{fs.disk_usage('/home')}B  <- creator-pays would have billed nobody here")
    invariant(fs, "alice", "bob")

    print("== Symlinks are free, deliberately ==")
    fs.symlink("/home/bob/shared.bin", "/home/alice/bobs-file")
    assert fs.read("/home/alice/bobs-file") == "x" * 40 + "y" * 15
    assert fs.usage("alice") == 0, "a symlink costs its holder nothing, matching du"
    invariant(fs, "alice", "bob")

    print("== Moving a subtree across a home boundary transfers the charge ==")
    fs.mkdir("/home/alice/proj")
    fs.write("/home/alice/proj/a.txt", "a" * 20)
    fs.write("/home/alice/proj/b.txt", "b" * 10)
    assert fs.usage("alice") == 30, fs.usage("alice")
    exc = refuse(lambda: fs.move("/home/alice/proj", "/home/bob/proj"))
    print(f"  QuotaExceededError: {exc}  (bob is at {fs.usage('bob')}/60)")
    assert "proj" in fs.ls("/home/alice"), "a refused move leaves the tree exactly as it was"
    assert fs.usage("alice") == 30 and fs.usage("bob") == 55, fs.report()
    invariant(fs, "alice", "bob")

    fs.unlink("/home/bob/shared.bin")
    assert fs.usage("bob") == 55, "bob still has his second name for that inode"
    assert fs.unlink("/home/bob/shared-alias.bin") == 0, "and that was the last name anywhere"
    assert fs.usage("bob") == 0, fs.usage("bob")
    try:
        fs.read("/home/alice/bobs-file")  # the symlink outlived its target, which is legal
        raise AssertionError("expected FsNotFoundError")
    except FsNotFoundError:
        pass
    fs.move("/home/alice/proj", "/home/bob/proj")
    assert fs.usage("alice") == 0 and fs.usage("bob") == 30, fs.report()
    assert fs.read("/home/bob/proj/a.txt") == "a" * 20
    print(f"  after the move: {' | '.join(fs.report())}")
    invariant(fs, "alice", "bob")

    print("== Removing a subtree refunds every file in it ==")
    fs.rmdir("/home/bob/proj", recursive=True)
    assert fs.usage("bob") == 0, fs.usage("bob")
    assert fs.disk_usage("/home") == 0, fs.disk_usage("/home")
    invariant(fs, "alice", "bob")
    print(f"  {' | '.join(fs.report())}")

    print("== 8 threads racing a 500B quota, 10B per file, 320 attempts ==")
    fs.set_quota("carol", 500)
    granted: list[int] = []
    errors: list[BaseException] = []

    def worker(index: int) -> None:
        wins = 0
        try:
            for i in range(40):
                try:
                    fs.write(f"/home/carol/t{index}-{i}.txt", "z" * 10)
                    wins += 1
                except QuotaExceededError:
                    pass
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)
        granted.append(wins)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    # Check-and-charge is inside the same critical section as the splice, so the quota is a hard
    # ceiling: exactly 50 ten-byte files fit in 500B, no matter how the 320 attempts interleave.
    assert sum(granted) == 50, granted
    assert fs.usage("carol") == 500, fs.usage("carol")
    assert len(fs.ls("/home/carol")) == 50, len(fs.ls("/home/carol"))
    invariant(fs, "alice", "bob", "carol")
    print(f"  {sum(granted)}/320 writes granted, carol at {fs.usage('carol')}/500B, "
          f"{len(fs.ls('/home/carol'))} files, ledger still equals du")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

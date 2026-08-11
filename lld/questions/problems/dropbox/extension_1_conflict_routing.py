"""Extension 1 (SDE-1) — Conflict policy by file type.

One account holds photos, JSON config and an append-only log, and the right answer to "two
clients edited this from the same base version" is different for each: fork a photo, reject a
stale config write, let the log take the last writer. This extension adds a `ConflictPolicy`
that routes to a child policy by file extension, plus a decorator that makes conflicted-copy
paths unique — the collision the README's failure-modes section names, where two devices on the
same account conflict simultaneously and both mint the identical `(conflicted copy from alice)`
path, so the second one silently appends a version to the first one's fork instead of forking.

The point of this tier is that it costs nothing in the service. `ConflictPolicy` is already the
product-axis seam and a router *is* a policy, so nothing in `FileStorageService.upload`, in the
version append, or in the refcounting changes. If you found yourself adding an
`if path.endswith('.json')` anywhere in the core, the Strategy seam was not being used.

Client contract delta: none. `upload` still raises `StaleWriteError` or forks to a conflicted
copy; which one it does is now a function of the path, and the fork path is guaranteed unique
per conflict rather than per (path, author).

    python3 problems/dropbox/extension_1_conflict_routing.py
"""
from __future__ import annotations

import threading
from typing import Mapping

from solution import (
    Conflict,
    ConflictPolicy,
    ContentDefinedChunker,
    FileStorageService,
    KeepBothCopies,
    LastWriterWins,
    RejectStaleWrite,
    Resolution,
    StaleWriteError,
)


class FakeClock:
    """The service takes `clock=` but exports no fake, so here is one."""

    __slots__ = ("now",)

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class ConflictPolicyByFileType(ConflictPolicy):
    """A policy that dispatches to other policies on the file's extension.

    Composite-over-Strategy: the router implements the same one-method interface it consumes,
    so it can be nested, and the service cannot tell the difference.
    """

    name = "by-file-type"

    def __init__(self, default: ConflictPolicy, routes: Mapping[str, ConflictPolicy]) -> None:
        self._default = default
        self._routes = {ext.lower().lstrip("."): policy for ext, policy in routes.items()}

    def policy_for(self, path: str) -> ConflictPolicy:
        head, dot, extension = path.rpartition(".")
        if not dot or "/" in extension:  # "/no-extension" or "/a.dir/file"
            return self._default
        return self._routes.get(extension.lower(), self._default)

    def resolve(self, conflict: Conflict) -> Resolution:
        return self.policy_for(conflict.path).resolve(conflict)


class UniqueConflictedCopy(ConflictPolicy):
    """Decorator: guarantees each conflict gets its own fork path.

    `KeepBothCopies` derives the target from (path, author), so two devices signed in as the
    same user, conflicting against the same head at the same moment, both compute the same
    target — and the second upload lands as v2 of the first device's conflicted copy, which is
    exactly the silent merge the fork was supposed to prevent. A counter per minted target
    fixes it without the policy needing to see the repository.

    The counter has its own lock: today every call is inside the service lock, but a policy is a
    plain object a caller may share between two services, and a Strategy that is only safe
    because of where it happens to be called is a trap.
    """

    name = "unique-conflicted-copy"

    def __init__(self, inner: ConflictPolicy) -> None:
        self._inner = inner
        self._minted: dict[str, int] = {}
        self._lock = threading.Lock()

    def resolve(self, conflict: Conflict) -> Resolution:
        base = self._inner.resolve(conflict)
        if base.reject or base.target_path == conflict.path:
            return base  # a rejection or an in-place overwrite cannot collide
        with self._lock:
            count = self._minted.get(base.target_path, 0) + 1
            self._minted[base.target_path] = count
        if count == 1:
            return base
        stem, dot, extension = base.target_path.rpartition(".")
        target = f"{stem} ({count}){dot}{extension}" if dot else f"{base.target_path} ({count})"
        return Resolution(target, note=f"{base.note}; disambiguated as copy #{count}")


def main() -> None:
    clock = FakeClock()
    router = ConflictPolicyByFileType(
        default=UniqueConflictedCopy(KeepBothCopies()),
        routes={
            "json": RejectStaleWrite(),  # structured data: a conflicted copy is meaningless
            "log": LastWriterWins(),  # append-only: whoever is last has a superset
        },
    )
    svc = FileStorageService(
        chunker=ContentDefinedChunker(), conflict_policy=router, clock=clock
    )

    print("== photos: fork, and each conflict gets its own path ==")
    svc.upload("/photos/img.jpg", "original pixels\n", author="alice")
    svc.upload("/photos/img.jpg", "alice's crop\n", author="alice", base_version=1)
    laptop = svc.upload("/photos/img.jpg", "laptop edit\n", author="alice", base_version=1)
    phone = svc.upload("/photos/img.jpg", "phone edit\n", author="alice", base_version=1)

    assert laptop.path == "/photos/img (conflicted copy from alice).jpg", laptop.path
    assert phone.path == "/photos/img (conflicted copy from alice) (2).jpg", phone.path
    assert laptop.conflicted and phone.conflicted
    # The whole point: two simultaneous conflicts from one account are two forks, not a fork
    # plus a silent second version inside it.
    assert len(svc.history(laptop.path)) == 1, svc.history(laptop.path)
    assert len(svc.history(phone.path)) == 1, svc.history(phone.path)
    assert svc.download("/photos/img.jpg") == "alice's crop\n"
    assert svc.download(laptop.path) == "laptop edit\n"
    assert svc.download(phone.path) == "phone edit\n"
    print(f"  head kept {svc.download('/photos/img.jpg')!r}")
    print(f"  fork 1 -> {laptop.path}")
    print(f"  fork 2 -> {phone.path}")

    print("== config: a stale write is refused, head untouched ==")
    svc.upload("/config.json", '{"a":1}\n', author="alice")
    svc.upload("/config.json", '{"a":2}\n', author="alice", base_version=1)
    try:
        svc.upload("/config.json", '{"b":9}\n', author="bob", base_version=1)
        raise AssertionError("a stale .json write must be rejected")
    except StaleWriteError as exc:
        print(f"  StaleWriteError: {exc}")
    assert svc.head_version("/config.json") == 2, "nothing was written"
    assert svc.download("/config.json") == '{"a":2}\n'

    print("== logs: last writer wins, in place ==")
    svc.upload("/logs/app.log", "line 1\n", author="alice")
    svc.upload("/logs/app.log", "line 1\nline 2\n", author="alice", base_version=1)
    tail = svc.upload("/logs/app.log", "line 1\nline 2\nline 3\n", author="bob", base_version=1)
    assert tail.path == "/logs/app.log" and not tail.conflicted
    assert svc.head_version("/logs/app.log") == 3
    assert svc.download("/logs/app.log") == "line 1\nline 2\nline 3\n"
    print(f"  head is v{svc.head_version('/logs/app.log')} from bob, no fork")

    print("== routing table ==")
    for path in ("/photos/img.jpg", "/config.json", "/logs/app.log", "/notes"):
        print(f"  {path:<20} -> {router.policy_for(path).name}")
    assert router.policy_for("/notes").name == "unique-conflicted-copy", "extensionless default"
    assert router.policy_for("/a.dir/file").name == "unique-conflicted-copy", "dot in a directory"

    assert svc.paths() == [
        "/config.json",
        "/logs/app.log",
        "/photos/img (conflicted copy from alice) (2).jpg",
        "/photos/img (conflicted copy from alice).jpg",
        "/photos/img.jpg",
    ], svc.paths()

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

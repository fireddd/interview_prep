"""Extension 3 (Staff) — Version retention and bounded reclamation.

Append-only history is the design's best idea and its unbounded liability: a config file saved
every ten seconds by an editor's autosave accumulates versions forever, and the README's own
Staff bar says so. This extension adds a `RetentionPolicy` seam (`KeepLastN`, `KeepNewerThan`,
and a union of the two) plus `prune(path)`, which drops versions the policy does not keep and
releases their chunk references — and a grace-aware `ContentStore` that decides when those
blobs actually die.

THE TENSION. Two promises in the client contract point in opposite directions once retention
exists.

1. *"`download(path, version)` guarantees any historical version remains byte-identical."* A
   retention policy exists precisely to make some of those versions stop existing. There is no
   version of this feature that keeps the promise.
2. *"Blobs are reclaimed later, not synchronously — do not treat `delete` as a space
   guarantee."* That sentence is what makes `collect()` optional: correctness never depended on
   it, so a sweeper that falls a day behind costs money and nothing else. But retention is
   *sold* as a space guarantee. The moment a customer's quota depends on pruning, `collect()`
   stops being a maintenance nicety and becomes the mechanism enforcing a promise — the
   "guarantees nothing" note is now load-bearing.

THE RESOLUTION, and why.

On (1) I renegotiate rather than weaken. The old promise becomes: *a version disappears from
`history()` before it becomes unreadable, and `download(path, v)` for a pruned version raises
`VersionNotFoundError` — it never returns different bytes, and it never silently resolves to a
neighbour.* Byte-identity was never really the promise worth keeping; **no silent substitution**
was. History stays append-only in the sense that matters (a `FileVersion` is still never
mutated, so concurrent readers are still safe without copying); what is truncated is the list,
under the same lock as `upload`. And the head is never prunable whatever the policy returns,
because a retention rule that can empty a file is a delete with extra steps.

On (2) I keep the release/collect split and pay for it with an explicit bound instead of
pretending pruning frees space. New promise: *space is reclaimed no sooner than `grace_seconds`
after a chunk's last reference drops, and no later than the first sweep after that.* Eager
freeing inside `release` is the tempting alternative and it is wrong twice over — it reopens the
put-versus-collect race the README names (a chunk resurrected by a concurrent upload of
identical content would be handed to the new uploader and then deleted), and it would break the
delta-sync leases in extension 2, which are refcounts held by an in-flight session rather than
by any manifest. So `GraceContentStore` timestamps the moment a refcount hits zero, `put` clears
that mark on resurrection, and `collect` skips anything that died recently. The cost, stated
plainly: the quota number a user sees lags reality by up to `grace + sweep interval`, and the
sweeper now needs an alert on it, because it is no longer optional.

Implementation note: this subclasses `FileStorageService` rather than wrapping it. Pruning has
to mutate a `FileRecord`'s version list inside the service's own lock, and there is no seam for
that — which is itself the finding. `RetentionPolicy` is the seam I would add to the core; the
subclass is what you can do without touching it.

    python3 problems/dropbox/extension_3_retention.py
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Sequence

from solution import (
    ContentDefinedChunker,
    ContentStore,
    FileStorageService,
    FileVersion,
    VersionNotFoundError,
)


class FakeClock:
    __slots__ = ("now",)

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# --------------------------------------------------------------------------------------
# Retention seam
# --------------------------------------------------------------------------------------
class RetentionPolicy(ABC):
    """Which version numbers survive a prune. The service adds the head unconditionally."""

    name: str = "retention"

    @abstractmethod
    def keep(self, versions: Sequence[FileVersion], now: float) -> set[int]: ...


class KeepLastN(RetentionPolicy):
    """Bound the count. What an autosaving editor needs."""

    name = "last-n"

    def __init__(self, n: int) -> None:
        if n < 1:
            raise ValueError("keep at least one version")
        self.n = n

    def keep(self, versions: Sequence[FileVersion], now: float) -> set[int]:
        return {v.number for v in versions[-self.n :]}


class KeepNewerThan(RetentionPolicy):
    """Bound the age. What a compliance window needs. Uses the version's own timestamp,
    which came from the service clock — never a client clock, which is unsynchronised."""

    name = "newer-than"

    def __init__(self, seconds: float) -> None:
        if seconds <= 0:
            raise ValueError("window must be positive")
        self.seconds = seconds

    def keep(self, versions: Sequence[FileVersion], now: float) -> set[int]:
        return {v.number for v in versions if now - v.created_at < self.seconds}


class KeepUnion(RetentionPolicy):
    """Composite: a version survives if any policy wants it. 'Last 3 or anything from
    today' is one object, not a boolean matrix inside prune()."""

    name = "union"

    def __init__(self, policies: Sequence[RetentionPolicy]) -> None:
        if not policies:
            raise ValueError("union needs at least one policy")
        self.policies = list(policies)

    def keep(self, versions: Sequence[FileVersion], now: float) -> set[int]:
        kept: set[int] = set()
        for policy in self.policies:
            kept |= policy.keep(versions, now)
        return kept


@dataclass(frozen=True, slots=True)
class PruneReport:
    path: str
    dropped: tuple[int, ...]
    kept: tuple[int, ...]
    released_refs: int


# --------------------------------------------------------------------------------------
# Grace-aware store
# --------------------------------------------------------------------------------------
class GraceContentStore(ContentStore):
    """A blob is collectable only once it has been unreferenced for `grace` seconds.

    Without the grace window, `collect()` racing an in-flight reader, an in-flight delta-sync
    lease, or an upload of identical content frees a blob somebody is about to use. With it,
    the window is a number you can reason about and alert on.
    """

    def __init__(self, clock: Callable[[], float], grace_seconds: float) -> None:
        super().__init__()
        self._clock = clock
        self.grace_seconds = grace_seconds
        self._died_at: dict[str, float] = {}

    def put(self, data: bytes) -> tuple[str, bool]:
        key, is_new = super().put(data)
        self._died_at.pop(key, None)  # resurrection cancels the death mark
        return key, is_new

    def release(self, key: str) -> None:
        super().release(key)
        blob = self._blobs.get(key)
        if blob is not None and blob.refcount <= 0:
            self._died_at.setdefault(key, self._clock())

    def unreferenced(self) -> int:
        return sum(1 for blob in self._blobs.values() if blob.refcount <= 0)

    def reclaimable(self) -> int:
        now = self._clock()
        return sum(
            1
            for key, blob in self._blobs.items()
            if blob.refcount <= 0 and now - self._died_at.get(key, now) >= self.grace_seconds
        )

    def collect(self) -> int:
        now = self._clock()
        dead = [
            key
            for key, blob in self._blobs.items()
            if blob.refcount <= 0 and now - self._died_at.get(key, now) >= self.grace_seconds
        ]
        for key in dead:
            del self._blobs[key]
            self._died_at.pop(key, None)
        return len(dead)


# --------------------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------------------
class RetainedFileStorage(FileStorageService):
    """`FileStorageService` plus `prune`. Everything else behaves identically."""

    def __init__(
        self,
        *,
        retention: RetentionPolicy,
        grace_seconds: float,
        clock: Callable[[], float],
        **kwargs: object,
    ) -> None:
        super().__init__(clock=clock, **kwargs)  # type: ignore[arg-type]
        self.retention = retention
        # Swapped before anything is stored: `store` is a public collaborator, so this is a
        # substitution, not surgery.
        self.store = GraceContentStore(clock, grace_seconds)

    def prune(self, path: str) -> PruneReport:
        """Drop versions the policy does not keep. Same lock as `upload`, so a prune can
        never interleave with the read-head / check-base / append-version sequence."""
        with self._lock:
            record = self._require(path)
            versions = list(record.versions)
            kept = set(self.retention.keep(versions, self._clock()))
            kept.add(record.head.number)  # never prune the head, whatever the policy says
            dropped = [v for v in versions if v.number not in kept]
            released = 0
            for version in dropped:
                for address in version.chunks:
                    self.store.release(address)
                    released += 1
            # Rebinding the list, never mutating a FileVersion: readers that already hold a
            # manifest keep reading valid bytes until their chunks are collected.
            record.versions = [v for v in versions if v.number in kept]
            return PruneReport(
                path=path,
                dropped=tuple(v.number for v in dropped),
                kept=tuple(v.number for v in record.versions),
                released_refs=released,
            )

    def prune_all(self) -> list[PruneReport]:
        with self._lock:
            return [self.prune(p) for p in self.paths()]


def main() -> None:
    clock = FakeClock()
    svc = RetainedFileStorage(
        retention=KeepLastN(2),
        grace_seconds=600,
        clock=clock,
        chunker=ContentDefinedChunker(),
    )

    print("== six autosaves, then prune to the last two ==")
    body = "\n".join(f"line {i:02d}: the quick brown fox" for i in range(12))
    for i in range(1, 7):
        clock.advance(10)
        svc.upload("/notes.txt", f"{body}\nrevision {i}\n", author="alice", base_version=i - 1 or None)
    assert svc.head_version("/notes.txt") == 6
    head_text = svc.download("/notes.txt")

    report = svc.prune("/notes.txt")
    print(f"  dropped {report.dropped}, kept {report.kept}, released {report.released_refs} refs")
    assert report.dropped == (1, 2, 3, 4), report.dropped
    assert report.kept == (5, 6), report.kept
    assert [v.number for v in svc.history("/notes.txt")] == [5, 6]
    assert svc.head_version("/notes.txt") == 6, "the head is never prunable"
    assert svc.download("/notes.txt") == head_text, "surviving versions are byte-identical"
    assert svc.download("/notes.txt", version=5) == f"{body}\nrevision 5\n"

    print("== a pruned version is absent, never silently substituted ==")
    try:
        svc.download("/notes.txt", version=2)
        raise AssertionError("a pruned version must not resolve")
    except VersionNotFoundError as exc:
        print(f"  VersionNotFoundError: {exc}")
    try:
        svc.restore("/notes.txt", version=2)
        raise AssertionError("a pruned version must not be restorable")
    except VersionNotFoundError:
        print("  restore of a pruned version: VersionNotFoundError")

    print("== space is reclaimed on a bound, not at prune time ==")
    orphaned = svc.store.unreferenced()
    print(f"  {orphaned} blobs unreferenced, reclaimable now: {svc.store.reclaimable()}")
    assert orphaned > 0, "pruning released real chunks"
    assert svc.store.reclaimable() == 0, "inside the grace window nothing is collectable"
    assert svc.store.collect() == 0, "a sweep during grace must be a no-op"
    blobs_before = len(svc.store)
    clock.advance(601)
    assert svc.store.reclaimable() == orphaned, svc.store.reclaimable()
    reclaimed = svc.store.collect()
    assert reclaimed == orphaned, (reclaimed, orphaned)
    assert len(svc.store) == blobs_before - orphaned
    print(f"  after grace: collected {reclaimed}, blobs {blobs_before} -> {len(svc.store)}")
    assert svc.download("/notes.txt") == head_text, "chunks shared with a live version survived"
    assert svc.download("/notes.txt", version=5) == f"{body}\nrevision 5\n"

    print("== resurrection beats the sweep: the grace window is what makes it safe ==")
    clock2 = FakeClock()
    svc2 = RetainedFileStorage(
        retention=KeepLastN(1), grace_seconds=300, clock=clock2, chunker=ContentDefinedChunker()
    )
    old = "the original document, entirely different bytes\n" * 6
    new = "a total rewrite sharing nothing with the first\n" * 6
    svc2.upload("/doc.txt", old, author="alice")
    svc2.upload("/doc.txt", new, author="alice", base_version=1)
    dropped = svc2.prune("/doc.txt")
    assert dropped.dropped == (1,) and svc2.store.unreferenced() > 0
    clock2.advance(100)  # still inside the grace window
    svc2.upload("/copy.txt", old, author="bob")  # identical content: the blobs come back
    assert svc2.store.unreferenced() == 0, "put() cleared every death mark"
    clock2.advance(1_000)
    assert svc2.store.collect() == 0, "resurrected blobs must not be swept"
    assert svc2.download("/copy.txt") == old, "the resurrected file reads back intact"
    assert svc2.download("/doc.txt") == new
    print("  chunk released, resurrected inside grace, survived the sweep")

    print("== policies compose: keep the last one, plus anything from the last minute ==")
    clock3 = FakeClock()
    svc3 = RetainedFileStorage(
        retention=KeepUnion([KeepLastN(1), KeepNewerThan(60)]),
        grace_seconds=0,
        clock=clock3,
        chunker=ContentDefinedChunker(),
    )
    for i in range(1, 6):
        svc3.upload("/log.txt", f"entry {i}\n", author="bot")
        clock3.advance(25)  # v1@1000 v2@1025 v3@1050 v4@1075 v5@1100, now=1125
    kept = svc3.prune("/log.txt").kept
    assert kept == (4, 5), kept  # v4 and v5 are inside 60s; v5 would survive on count alone
    print(f"  kept {kept} of 5 (age window and count window overlap)")
    assert svc3.download("/log.txt") == "entry 5\n"

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

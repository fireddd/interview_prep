"""Extension 2 (Senior) — Delta sync: offer, send, commit.

`upload(path, content)` hands the server the whole file and lets it discover that 97 percent of
the chunks were already there. A real sync client never sends those bytes at all: it chunks
locally, offers the hash list, the server replies with the subset it is missing, the client
sends only those, and then commits the manifest. This extension adds that three-step session on
top of the existing service — one round trip, and `wire_bytes` becomes the number the design is
actually optimising, rather than `uploaded_bytes` measured after the fact.

Two things make it a Senior problem rather than a plumbing exercise.

*Where the base-version check goes.* The session spans real time — the client is uploading
megabytes between `offer` and `commit`. Checking the base version at `offer` would be checking
it against a head that has moved by the time the manifest lands, so the check must happen at
`commit`, inside the same critical section as the version append. `offer` promises nothing about
who wins.

*What "the server already has this chunk" means for the next thirty seconds.* The answer is only
true while somebody holds a reference. Between `offer` and `commit`, another client can delete
the file those chunks came from and a sweep can collect them, and the commit then assembles a
manifest pointing at blobs that no longer exist. So `offer` takes a **lease**: it re-`put`s each
chunk it reported as present, which is a refcount bump and zero bytes moved, and `commit` or
`abort` releases them. `DeltaSyncSession(svc, lease=False)` below reproduces the corruption so
the lease is not taken on faith.

Client contract delta: `upload` is unchanged. The session adds a partial-upload lifecycle the
base API did not have, and it promises **nothing** about a file between `offer` and `commit` —
no version exists, no path appears in `paths()`, and an abandoned session leaks only refcounts
until it is aborted. It still raises `StaleWriteError` from `commit`, with the same
all-or-nothing meaning.

    python3 problems/dropbox/extension_2_delta_sync.py
"""
from __future__ import annotations

from dataclasses import dataclass

from solution import (
    ChunkMissingError,
    ContentDefinedChunker,
    ContentStore,
    FileStorageService,
    RejectStaleWrite,
    StaleWriteError,
    StorageError,
    UploadReceipt,
)


class DeltaSyncError(StorageError):
    """The session was driven out of order, or a sent chunk did not match its address."""


class FakeClock:
    __slots__ = ("now",)

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass(frozen=True, slots=True)
class SyncPlan:
    """What the handshake settled: the manifest, and the short list the client still owes."""

    path: str
    addresses: tuple[str, ...]
    missing: tuple[str, ...]
    total_bytes: int
    wire_bytes: int

    @property
    def savings(self) -> float:
        return 0.0 if self.total_bytes == 0 else 1 - self.wire_bytes / self.total_bytes


class DeltaSyncSession:
    """One upload, split into offer / send / commit.

    Composition, not a subclass: the session drives the public service plus the public
    `ContentStore`, and the only thing it borrows is the service's lock — probe-and-lease has to
    be a single critical section, or a concurrent `collect()` frees the blob between the `get`
    that proves it exists and the `put` that pins it. If I owned `ContentStore` I would put a
    `lease(addresses)` method on it and this line would go away; borrowing the lock is the
    zero-core-change version of the same thing.
    """

    def __init__(self, service: FileStorageService, *, lease: bool = True) -> None:
        self._svc = service
        self._lease = lease
        self._guard = service._lock
        self._plan: SyncPlan | None = None
        self._order: tuple[str, ...] = ()
        self._staged: dict[str, bytes] = {}
        self._leased: list[str] = []

    # -- step 1: what do you already have? ---------------------------------------------
    def offer(self, path: str, content: str) -> SyncPlan:
        if self._plan is not None:
            raise DeltaSyncError("session already offered; commit or abort it first")
        payload = content.encode()
        chunks = list(self._svc.chunker.split(payload))  # chunking is client-side and pure
        order = [ContentStore.address(chunk) for chunk in chunks]
        missing: list[str] = []
        seen: set[str] = set()
        with self._guard:
            for address, chunk in zip(order, chunks):
                if address in seen:
                    continue
                seen.add(address)
                try:
                    held = self._svc.store.get(address)
                except ChunkMissingError:
                    missing.append(address)
                    continue
                if self._lease:
                    self._svc.store.put(held)  # refcount +1, zero bytes written
                    self._leased.append(address)
        by_address = dict(zip(order, chunks))  # a repeated chunk travels once
        self._order = tuple(order)
        self._plan = SyncPlan(
            path=path,
            addresses=tuple(order),
            missing=tuple(missing),
            total_bytes=len(payload),
            wire_bytes=sum(len(by_address[a]) for a in missing),
        )
        return self._plan

    # -- step 2: send only what was asked for ------------------------------------------
    def send(self, address: str, data: bytes) -> None:
        if self._plan is None:
            raise DeltaSyncError("nothing offered yet")
        if address not in self._plan.missing:
            raise DeltaSyncError(f"{address} was not requested")
        if ContentStore.address(data) != address:
            # Content addressing is self-verifying; refusing here is free integrity checking.
            raise DeltaSyncError(f"payload hashes to {ContentStore.address(data)}, not {address}")
        self._staged[address] = data

    # -- step 3: commit the manifest ----------------------------------------------------
    def commit(self, *, author: str = "system", base_version: int | None = None) -> UploadReceipt:
        if self._plan is None:
            raise DeltaSyncError("nothing offered yet")
        owed = [a for a in self._plan.missing if a not in self._staged]
        if owed:
            raise DeltaSyncError(f"{len(owed)} requested chunks never arrived")
        with self._guard:
            try:
                payload = b"".join(
                    self._staged[a] if a in self._staged else self._svc.store.get(a)
                    for a in self._order
                )
                return self._svc.upload(
                    self._plan.path,
                    payload.decode(),
                    author=author,
                    base_version=base_version,
                )
            finally:
                # After the upload, never before: the service has taken its own references.
                self._release()

    def abort(self) -> None:
        with self._guard:
            self._release()

    def _release(self) -> None:
        for address in self._leased:
            self._svc.store.release(address)
        self._leased.clear()
        self._staged.clear()
        self._plan = None


def _build(clock: FakeClock) -> FileStorageService:
    return FileStorageService(
        chunker=ContentDefinedChunker(),
        conflict_policy=RejectStaleWrite(),
        clock=clock,
    )


def _drive(
    svc: FileStorageService, session: DeltaSyncSession, plan: SyncPlan, content: str
) -> None:
    """The client half: chunk locally and put only the requested bytes on the wire."""
    by_address = {ContentStore.address(c): c for c in svc.chunker.split(content.encode())}
    for address in plan.missing:
        session.send(address, by_address[address])


def main() -> None:
    clock = FakeClock()
    svc = _build(clock)
    body = "\n".join(f"line {i:02d}: the quick brown fox jumps over the lazy dog" for i in range(20))
    v1 = body + "\n"
    v2 = v1.replace("line 19:", "line 19: EDITED")

    print("== first upload: the server has nothing, everything is on the wire ==")
    s1 = DeltaSyncSession(svc)
    p1 = s1.offer("/notes.txt", v1)
    _drive(svc, s1, p1, v1)
    r1 = s1.commit(author="alice")
    print(f"  offered {len(p1.addresses)} chunks, missing {len(p1.missing)}, wire {p1.wire_bytes}B")
    assert p1.wire_bytes == p1.total_bytes, "a cold server needs every byte"
    assert r1.version == 1 and svc.download("/notes.txt") == v1

    print("== edit one line: the handshake asks for two chunks, not the file ==")
    s2 = DeltaSyncSession(svc)
    p2 = s2.offer("/notes.txt", v2)
    _drive(svc, s2, p2, v2)
    r2 = s2.commit(author="alice", base_version=1)
    print(
        f"  wire {p2.wire_bytes}B of {p2.total_bytes}B ({p2.savings:.0%} saved), "
        f"{len(p2.missing)} of {len(p2.addresses)} chunks requested"
    )
    assert p2.wire_bytes < p2.total_bytes // 8, p2.wire_bytes
    assert r2.version == 2 and svc.download("/notes.txt") == v2

    print("== a file the server already holds costs zero bytes ==")
    s3 = DeltaSyncSession(svc)
    p3 = s3.offer("/backup/notes.txt", v2)
    assert p3.missing == () and p3.wire_bytes == 0, p3
    r3 = s3.commit(author="bob")
    assert r3.uploaded_bytes == 0 and svc.download("/backup/notes.txt") == v2
    print(f"  {p3.path}: 0 chunks requested, {r3.reused_chunks} reused")

    print("== a chunk that does not hash to its address is refused ==")
    s4 = DeltaSyncSession(svc)
    p4 = s4.offer("/tamper.txt", "brand new content that shares nothing at all\n")
    try:
        s4.send(p4.missing[0], b"not the promised bytes")
        raise AssertionError("a mismatched chunk must be rejected")
    except DeltaSyncError as exc:
        print(f"  DeltaSyncError: {exc}")
    s4.abort()

    print("== the base-version check happens at commit, not at offer ==")
    s5 = DeltaSyncSession(svc)
    p5 = s5.offer("/notes.txt", v1 + "late edit\n")  # offer succeeds: it promises nothing
    _drive(svc, s5, p5, v1 + "late edit\n")
    svc.upload("/notes.txt", v2 + "someone else got there first\n", author="carol", base_version=2)
    assert svc.head_version("/notes.txt") == 3
    try:
        s5.commit(author="alice", base_version=2)
        raise AssertionError("committing against a stale base must fail")
    except StaleWriteError as exc:
        print(f"  StaleWriteError: {exc}")
    assert svc.head_version("/notes.txt") == 3, "the failed commit wrote nothing"
    assert svc.download("/notes.txt").endswith("someone else got there first\n")

    print("== the lease: a delete plus a sweep mid-session must not corrupt the commit ==")
    shared = "shared payload " * 40 + "\n"
    for leasing in (False, True):
        trial = _build(FakeClock())
        trial.upload("/source.txt", shared, author="alice")
        session = DeltaSyncSession(trial, lease=leasing)
        plan = session.offer("/copy.txt", shared)
        assert plan.missing == (), "every chunk is already on the server"
        trial.delete("/source.txt")  # another client, mid-session
        collected = trial.store.collect()
        if leasing:
            assert collected == 0, "leased chunks are not collectable"
            receipt = session.commit(author="bob")
            assert trial.download("/copy.txt") == shared
            print(f"  lease=True : collect took {collected}, commit landed v{receipt.version}")
        else:
            assert collected == len(set(plan.addresses)), collected
            try:
                session.commit(author="bob")
                raise AssertionError("unleased chunks must not survive a sweep")
            except ChunkMissingError as exc:
                print(f"  lease=False: collect took {collected}, commit -> ChunkMissingError {exc}")

    print("== abort releases the lease ==")
    trial = _build(FakeClock())
    trial.upload("/only.txt", shared, author="alice")
    session = DeltaSyncSession(trial)
    plan = session.offer("/never.txt", shared)
    trial.delete("/only.txt")
    assert trial.store.collect() == 0, "the session's lease is the last reference"
    session.abort()
    reclaimed = trial.store.collect()
    assert reclaimed == len(set(plan.addresses)), (reclaimed, len(set(plan.addresses)))
    assert trial.paths() == [], "an aborted session leaves no path behind"
    print(f"  abort released {reclaimed} chunks, {len(trial.store)} blobs left")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()

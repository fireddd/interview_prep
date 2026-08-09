"""File Storage (Dropbox): content-addressed chunks, dedup, versions and sync conflicts.

Central abstraction: a file is not bytes, it is an ordered list of chunk hashes. The
`ContentStore` is a content-addressed, reference-counted blob store, so identical chunks
across versions and across users are stored once. `Chunker` is the strategy seam (fixed
size versus content-defined, which is what makes an insert at the front cheap), and
`ConflictPolicy` decides what happens when two clients edit the same base version.
Patterns: Strategy (chunking, conflict resolution), Value Object (versions, receipts),
Repository (`ContentStore`), and an injected clock for deterministic timestamps.
"""

from __future__ import annotations

import hashlib
import random
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Iterator, Sequence


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class StorageError(Exception):
    """Base class for storage failures."""


class FileNotFoundInRepoError(StorageError):
    """No such path in the repository."""


class VersionNotFoundError(StorageError):
    """The requested version does not exist for that path."""


class ChunkMissingError(StorageError):
    """A manifest references a chunk the store does not have: corruption or bad GC."""


class StaleWriteError(StorageError):
    """The client's base version is behind head and the policy refuses to merge."""


# --------------------------------------------------------------------------------------
# Chunking seam
# --------------------------------------------------------------------------------------
class Chunker(ABC):
    """Splits a byte stream into chunks. Where the boundaries fall decides dedup quality."""

    name: str = "chunker"

    @abstractmethod
    def split(self, data: bytes) -> Iterator[bytes]: ...


class FixedSizeChunker(Chunker):
    """Cut every N bytes. Trivial, fast, and catastrophic for inserts.

    Prepending one byte shifts every subsequent boundary, so every chunk hash changes and
    the whole file is re-uploaded. Fine for append-only logs and immutable media.
    """

    name = "fixed"

    def __init__(self, size: int = 64) -> None:
        if size <= 0:
            raise StorageError("chunk size must be positive")
        self.size = size

    def split(self, data: bytes) -> Iterator[bytes]:
        for offset in range(0, len(data), self.size):
            yield data[offset : offset + self.size]


class ContentDefinedChunker(Chunker):
    """Boundaries chosen by the content itself (a FastCDC-style gear hash).

    A rolling hash over the last few bytes decides where to cut, so an edit only disturbs
    the chunks it actually touches — the boundary re-synchronises within one chunk. This
    is the single most important idea in a sync product: it turns "re-upload the file"
    into "upload the delta" without either side computing a diff.
    """

    name = "content-defined"

    def __init__(
        self, avg_size: int = 32, min_size: int = 16, max_size: int = 128, seed: int = 42
    ) -> None:
        if not (0 < min_size < avg_size < max_size):
            raise StorageError("need 0 < min < avg < max chunk size")
        rng = random.Random(seed)  # seeded: the same file must chunk identically everywhere
        self._gear = [rng.getrandbits(32) for _ in range(256)]
        self._mask = (1 << (avg_size.bit_length() - 1)) - 1
        self.min_size, self.max_size = min_size, max_size

    def split(self, data: bytes) -> Iterator[bytes]:
        start = 0
        digest = 0
        for index, byte in enumerate(data):
            digest = ((digest << 1) + self._gear[byte]) & 0xFFFFFFFF
            length = index - start + 1
            at_boundary = length >= self.min_size and (digest & self._mask) == 0
            if at_boundary or length >= self.max_size:
                yield data[start : index + 1]
                start, digest = index + 1, 0
        if start < len(data):
            yield data[start:]


# --------------------------------------------------------------------------------------
# Content-addressed store
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class _Blob:
    data: bytes
    refcount: int = 0


class ContentStore:
    """Blobs keyed by their own hash. Writing the same bytes twice stores them once.

    Content addressing gives dedup, integrity checking and immutability for free: a hash
    that resolves is provably the right bytes, and nothing can ever be updated in place.
    Reference counting is what makes deletion possible at all — a chunk may belong to
    fifty versions of ten files owned by three users.
    """

    def __init__(self) -> None:
        self._blobs: dict[str, _Blob] = {}
        self.bytes_written = 0
        self.bytes_deduplicated = 0

    @staticmethod
    def address(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()[:16]

    def put(self, data: bytes) -> tuple[str, bool]:
        """Store a chunk, returning its address and whether it was newly written."""
        key = self.address(data)
        blob = self._blobs.get(key)
        if blob is None:
            self._blobs[key] = _Blob(data, refcount=1)
            self.bytes_written += len(data)
            return key, True
        blob.refcount += 1
        self.bytes_deduplicated += len(data)
        return key, False

    def get(self, key: str) -> bytes:
        blob = self._blobs.get(key)
        if blob is None:
            raise ChunkMissingError(key)
        return blob.data

    def release(self, key: str) -> None:
        blob = self._blobs.get(key)
        if blob is None:
            return
        blob.refcount -= 1

    def collect(self) -> int:
        """Drop unreferenced blobs. Deliberately separate from `release` so a failed
        upload cannot delete chunks a concurrent reader is still resolving."""
        dead = [key for key, blob in self._blobs.items() if blob.refcount <= 0]
        for key in dead:
            del self._blobs[key]
        return len(dead)

    def __len__(self) -> int:
        return len(self._blobs)

    @property
    def stored_bytes(self) -> int:
        return sum(len(b.data) for b in self._blobs.values())


# --------------------------------------------------------------------------------------
# Versions
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class FileVersion:
    """An immutable manifest: which chunks, in which order, written by whom.

    Versions are never mutated. A new upload appends a version; restoring an old one
    appends *another* version pointing at the old chunk list, so history is append-only
    and a restore is itself undoable.
    """

    number: int
    chunks: tuple[str, ...]
    size: int
    author: str
    created_at: float
    parent: int | None

    def summary(self) -> str:
        return f"v{self.number} {self.size}B by {self.author} ({len(self.chunks)} chunks)"


@dataclass(slots=True)
class FileRecord:
    path: str
    versions: list[FileVersion] = field(default_factory=list)
    deleted: bool = False

    @property
    def head(self) -> FileVersion:
        if not self.versions:
            raise VersionNotFoundError(f"{self.path} has no versions")
        return self.versions[-1]


@dataclass(frozen=True, slots=True)
class UploadReceipt:
    """What the client learns from an upload: enough to show a real sync progress bar."""

    path: str
    version: int
    total_bytes: int
    uploaded_bytes: int
    new_chunks: int
    reused_chunks: int
    conflicted: bool = False

    @property
    def savings(self) -> float:
        return 0.0 if self.total_bytes == 0 else 1 - self.uploaded_bytes / self.total_bytes


# --------------------------------------------------------------------------------------
# Conflict resolution seam
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Conflict:
    path: str
    base_version: int
    head_version: int
    author: str


@dataclass(frozen=True, slots=True)
class Resolution:
    target_path: str
    reject: bool = False
    note: str = ""


class ConflictPolicy(ABC):
    """Called when a client uploads against a base version that is no longer head."""

    name: str = "policy"

    @abstractmethod
    def resolve(self, conflict: Conflict) -> Resolution: ...


class LastWriterWins(ConflictPolicy):
    """Simplest, and it silently destroys the other client's work. Say that out loud."""

    name = "last-writer-wins"

    def resolve(self, conflict: Conflict) -> Resolution:
        return Resolution(conflict.path, note="overwrote head; the loser's edit is gone")


class KeepBothCopies(ConflictPolicy):
    """What Dropbox actually does: write a conflicted copy and let a human decide."""

    name = "keep-both"

    def resolve(self, conflict: Conflict) -> Resolution:
        stem, _, extension = conflict.path.rpartition(".")
        suffix = f" (conflicted copy from {conflict.author})"
        target = f"{stem}{suffix}.{extension}" if stem else f"{conflict.path}{suffix}"
        return Resolution(target, note=f"forked from v{conflict.head_version}")


class RejectStaleWrite(ConflictPolicy):
    """Optimistic concurrency control: the client must re-read and retry. Right for
    structured data where a conflicted copy is meaningless."""

    name = "reject-stale"

    def resolve(self, conflict: Conflict) -> Resolution:
        return Resolution(
            conflict.path,
            reject=True,
            note=f"base v{conflict.base_version} is behind head v{conflict.head_version}",
        )


# --------------------------------------------------------------------------------------
# The service
# --------------------------------------------------------------------------------------
class FileStorageService:
    """Upload, download, version and sync.

    Thread safety: one `RLock` around the manifest map and the content store. The
    contended resource is the per-path version list — two clients uploading the same path
    must serialise so that the base-version check and the version append are atomic;
    otherwise both read head as v2 and both append v3. Chunk hashing happens before the
    lock is taken in a production build, since it is the expensive part and it is pure.
    """

    def __init__(
        self,
        *,
        chunker: Chunker | None = None,
        conflict_policy: ConflictPolicy | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.chunker = chunker or FixedSizeChunker()
        self.conflict_policy = conflict_policy or KeepBothCopies()
        self.store = ContentStore()
        self._files: dict[str, FileRecord] = {}
        self._lock = threading.RLock()
        self._tick = 0.0
        self._clock = clock or self._monotonic_tick

    def _monotonic_tick(self) -> float:
        self._tick += 1.0
        return self._tick

    # -- write path --------------------------------------------------------------------
    def upload(
        self, path: str, content: str, *, author: str = "system", base_version: int | None = None
    ) -> UploadReceipt:
        """Chunk, dedup, and append a version. `base_version` is the client's optimistic
        token: pass the version it edited, and a conflict is detected rather than lost."""
        payload = content.encode()
        chunks = list(self.chunker.split(payload))
        with self._lock:
            record = self._files.get(path)
            conflicted = False
            if record is not None and record.versions and base_version is not None:
                head = record.head.number
                if base_version != head:
                    conflict = Conflict(path, base_version, head, author)
                    resolution = self.conflict_policy.resolve(conflict)
                    if resolution.reject:
                        raise StaleWriteError(f"{path}: {resolution.note}")
                    conflicted = resolution.target_path != path
                    path = resolution.target_path
                    record = self._files.get(path)
            addresses: list[str] = []
            new_chunks = uploaded = 0
            for chunk in chunks:
                key, is_new = self.store.put(chunk)
                addresses.append(key)
                if is_new:
                    new_chunks += 1
                    uploaded += len(chunk)
            record = self._files.setdefault(path, FileRecord(path))
            parent = record.versions[-1].number if record.versions else None
            version = FileVersion(
                number=len(record.versions) + 1,
                chunks=tuple(addresses),
                size=len(payload),
                author=author,
                created_at=self._clock(),
                parent=parent,
            )
            record.versions.append(version)
            record.deleted = False
            return UploadReceipt(
                path=path,
                version=version.number,
                total_bytes=len(payload),
                uploaded_bytes=uploaded,
                new_chunks=new_chunks,
                reused_chunks=len(chunks) - new_chunks,
                conflicted=conflicted,
            )

    def restore(self, path: str, version: int, *, author: str = "system") -> UploadReceipt:
        """Restore by appending, never by rewinding. History stays append-only."""
        with self._lock:
            old = self._version(path, version)
            for key in old.chunks:
                self.store.put(self.store.get(key))  # bumps the refcount, writes nothing
            record = self._files[path]
            restored = FileVersion(
                number=len(record.versions) + 1,
                chunks=old.chunks,
                size=old.size,
                author=author,
                created_at=self._clock(),
                parent=record.head.number,
            )
            record.versions.append(restored)
            return UploadReceipt(path, restored.number, old.size, 0, 0, len(old.chunks))

    def delete(self, path: str) -> None:
        """Tombstone the path and drop chunk references; blobs die at the next `collect`."""
        with self._lock:
            record = self._require(path)
            for version in record.versions:
                for key in version.chunks:
                    self.store.release(key)
            record.versions.clear()
            record.deleted = True

    # -- read path ---------------------------------------------------------------------
    def download(self, path: str, version: int | None = None) -> str:
        with self._lock:
            target = self._version(path, version)
            return b"".join(self.store.get(key) for key in target.chunks).decode()

    def history(self, path: str) -> list[FileVersion]:
        with self._lock:
            return list(self._require(path).versions)

    def head_version(self, path: str) -> int:
        with self._lock:
            return self._require(path).head.number

    def paths(self) -> list[str]:
        with self._lock:
            return sorted(p for p, r in self._files.items() if not r.deleted)

    # -- internals ---------------------------------------------------------------------
    def _require(self, path: str) -> FileRecord:
        record = self._files.get(path)
        if record is None or record.deleted:
            raise FileNotFoundInRepoError(path)
        return record

    def _version(self, path: str, version: int | None) -> FileVersion:
        record = self._require(path)
        if version is None:
            return record.head
        for candidate in record.versions:
            if candidate.number == version:
                return candidate
        raise VersionNotFoundError(f"{path} has no v{version}")


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
def _document(lines: Sequence[str]) -> str:
    return "\n".join(lines) + "\n"


def demo() -> None:
    body = [f"line {i:02d}: the quick brown fox jumps over the lazy dog" for i in range(20)]

    print("== Upload, then edit the tail: only changed chunks travel ==")
    svc = FileStorageService(chunker=ContentDefinedChunker())
    first = svc.upload("/notes.txt", _document(body), author="alice")
    print(f"  v1: {first.total_bytes}B in {first.new_chunks} chunks, uploaded {first.uploaded_bytes}B")
    edited = list(body)
    edited[-1] = "line 19: EDITED"
    second = svc.upload("/notes.txt", _document(edited), author="alice", base_version=1)
    print(
        f"  v2: uploaded {second.uploaded_bytes}B of {second.total_bytes}B "
        f"({second.reused_chunks} chunks reused, {second.savings:.0%} saved)"
    )
    assert second.reused_chunks > second.new_chunks, "a tail edit must reuse most chunks"
    assert svc.download("/notes.txt").endswith("EDITED\n"), "head reflects the edit"

    print("== Dedup across files: the same content costs nothing twice ==")
    before = svc.store.stored_bytes
    copy = svc.upload("/shared/notes-copy.txt", _document(edited), author="bob")
    print(f"  copy uploaded {copy.uploaded_bytes}B, store grew {svc.store.stored_bytes - before}B")
    assert copy.new_chunks == 0 and copy.uploaded_bytes == 0, "identical content dedups fully"
    assert svc.download("/shared/notes-copy.txt") == svc.download("/notes.txt")

    print("== Chunker matters: prepend one line, compare the two strategies ==")
    prepended = _document(["line 00: INSERTED AT THE TOP", *body])
    for chunker in (FixedSizeChunker(64), ContentDefinedChunker()):
        trial = FileStorageService(chunker=chunker)
        trial.upload("/doc.txt", _document(body), author="alice")
        after = trial.upload("/doc.txt", prepended, author="alice", base_version=1)
        print(
            f"  {chunker.name:>16}: re-uploaded {after.uploaded_bytes:>4}B of "
            f"{after.total_bytes}B, reused {after.reused_chunks}/{after.reused_chunks + after.new_chunks} chunks"
        )
        if chunker.name == "content-defined":
            assert after.reused_chunks > 0, "boundaries must re-synchronise after an insert"
        else:
            assert after.reused_chunks == 0, "fixed boundaries all shift; nothing is reusable"

    print("== Version history and restore ==")
    for version in svc.history("/notes.txt"):
        print(f"  {version.summary()} parent={version.parent}")
    restored = svc.restore("/notes.txt", version=1, author="alice")
    print(f"  restore v1 -> v{restored.version} (uploaded {restored.uploaded_bytes}B)")
    assert svc.download("/notes.txt") == _document(body), "content matches v1"
    assert svc.head_version("/notes.txt") == 3, "restore appends, it does not rewind"
    try:
        svc.download("/notes.txt", version=99)
    except VersionNotFoundError as exc:
        print(f"  VersionNotFoundError: {exc}")

    print("== Sync conflict: two clients edit the same base version ==")
    keep_both = FileStorageService(chunker=ContentDefinedChunker(), conflict_policy=KeepBothCopies())
    keep_both.upload("/report.txt", "original\n", author="alice")
    keep_both.upload("/report.txt", "alice's edit\n", author="alice", base_version=1)
    bob = keep_both.upload("/report.txt", "bob's edit\n", author="bob", base_version=1)
    print(f"  bob's stale write landed at {bob.path!r} (conflicted={bob.conflicted})")
    assert bob.conflicted and bob.path != "/report.txt", "a fork, not an overwrite"
    assert keep_both.download("/report.txt") == "alice's edit\n", "alice's work is intact"
    assert keep_both.download(bob.path) == "bob's edit\n", "bob's work is intact"

    lww = FileStorageService(conflict_policy=LastWriterWins())
    lww.upload("/report.txt", "original\n", author="alice")
    lww.upload("/report.txt", "alice's edit\n", author="alice", base_version=1)
    lww.upload("/report.txt", "bob's edit\n", author="bob", base_version=1)
    assert lww.download("/report.txt") == "bob's edit\n", "last writer wins, alice's edit lost"
    print(f"  last-writer-wins left {lww.download('/report.txt')!r} and lost the other edit")

    strict = FileStorageService(conflict_policy=RejectStaleWrite())
    strict.upload("/config.json", "{}\n", author="alice")
    strict.upload("/config.json", '{"a":1}\n', author="alice", base_version=1)
    try:
        strict.upload("/config.json", '{"b":2}\n', author="bob", base_version=1)
    except StaleWriteError as exc:
        print(f"  StaleWriteError: {exc}")
    fresh = strict.head_version("/config.json")
    strict.upload("/config.json", '{"b":2}\n', author="bob", base_version=fresh)
    assert strict.head_version("/config.json") == 3, "bob succeeds after re-reading head"

    print("== Delete and garbage collect ==")
    gc_svc = FileStorageService(chunker=ContentDefinedChunker())
    gc_svc.upload("/temp.bin", "x" * 400, author="alice")
    gc_svc.upload("/keep.bin", "y" * 400, author="alice")
    blobs_before = len(gc_svc.store)
    gc_svc.delete("/temp.bin")
    reclaimed = gc_svc.store.collect()
    print(f"  blobs {blobs_before} -> {len(gc_svc.store)} after deleting one file ({reclaimed} collected)")
    assert reclaimed > 0 and gc_svc.download("/keep.bin") == "y" * 400, "the other file survives"
    try:
        gc_svc.download("/temp.bin")
    except FileNotFoundInRepoError as exc:
        print(f"  FileNotFoundInRepoError: {exc}")

    print("== Concurrency: 6 clients uploading the same content to different paths ==")
    conc = FileStorageService(chunker=ContentDefinedChunker())
    errors: list[BaseException] = []

    def client(index: int) -> None:
        try:
            for i in range(15):
                conc.upload(f"/u{index}/f{i}.txt", _document(body), author=f"user{index}")
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=client, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"clients raised: {errors}"
    assert len(conc.paths()) == 90, f"expected 90 files, got {len(conc.paths())}"
    logical = 90 * len(_document(body).encode())
    print(
        f"  90 identical files: {logical}B logical, {conc.store.stored_bytes}B stored "
        f"({1 - conc.store.stored_bytes / logical:.1%} saved by dedup)"
    )
    assert conc.store.stored_bytes < logical // 10, "identical files must collapse to one copy"
    print("all assertions passed")


if __name__ == "__main__":
    demo()

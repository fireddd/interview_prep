"""
=============================================================================
PHASE 3 CAPSTONE: Structural Media Library — In-Memory Virtual Filesystem
=============================================================================

A single, coherent system that integrates the structural patterns from this
phase into an in-memory virtual filesystem / media library. Files and folders
form a tree, media bytes flow through stackable transform layers, heavy blobs
load lazily, a foreign cloud API is bridged in, shared file-type metadata is
pooled, and one facade ties it all together.

Which pattern does which job (Days 17-23):

  - Composite (Day 19): FileNode (leaf) and Directory (composite) share one
    interface; a directory's size is the recursive sum of its children.

  - Decorator (Day 20): a byte Stream is wrapped by CompressionLayer and
    EncryptionLayer. Layers stack, each adds one transform on write and the
    inverse on read, and order is reversible.

  - Proxy (Day 23): a LazyMediaProxy stands in for a heavy media blob. The
    real object is only materialized on first access, then cached.

  - Adapter (Day 17): LegacyCloudBlob has a foreign API (fetch_bytes/
    put_bytes). CloudStorageAdapter makes it satisfy the Storage interface
    the filesystem expects (read/write).

  - Flyweight (Day 22): FileKind (icon + mime + description) is intrinsic,
    shared state. Thousands of files reference a handful of pooled FileKind
    objects instead of each storing their own copy.

  - Facade (Day 21): MediaLibrary is the one simple entry point. add_file /
    tree / total_size / open_stream hide the subsystem wiring.

Interview framing: "Model a filesystem where you can treat files and folders
uniformly, layer compression + encryption on a stream, defer loading big
blobs, plug in a foreign storage backend, and not blow memory on repeated
metadata." Each clause is one structural pattern.

Usage:
    python capstone_structural_filesystem.py

Dependencies: Python stdlib only (abc, zlib, base64).
"""

from __future__ import annotations

import base64
import zlib
from abc import ABC, abstractmethod


# =============================================================================
# FLYWEIGHT (Day 22) — shared, immutable file-type metadata
# =============================================================================

class FileKind:
    """Flyweight: intrinsic state shared by every file of this kind.

    Icon, mime type and description never vary per file, so they are stored
    once and shared. Extrinsic state (the file's name, size, bytes) lives on
    the FileNode instead.
    """

    __slots__ = ("extension", "icon", "mime", "description")

    def __init__(self, extension: str, icon: str, mime: str, description: str):
        self.extension = extension
        self.icon = icon
        self.mime = mime
        self.description = description


class FileKindFactory:
    """Flyweight factory: returns a shared FileKind per extension."""

    _pool: dict[str, FileKind] = {}
    _catalog = {
        "mp3": ("[audio]", "audio/mpeg", "MP3 audio"),
        "mp4": ("[video]", "video/mp4", "MP4 video"),
        "jpg": ("[image]", "image/jpeg", "JPEG image"),
        "txt": ("[text]", "text/plain", "Plain text"),
    }

    @classmethod
    def get(cls, extension: str) -> FileKind:
        extension = extension.lower()
        if extension not in cls._pool:
            icon, mime, desc = cls._catalog.get(
                extension, ("[file]", "application/octet-stream", "Unknown"))
            cls._pool[extension] = FileKind(extension, icon, mime, desc)
        return cls._pool[extension]

    @classmethod
    def distinct_kinds(cls) -> int:
        return len(cls._pool)


# =============================================================================
# COMPOSITE (Day 19) — files and directories in a uniform tree
# =============================================================================

class FSNode(ABC):
    """Component: common interface for leaves (files) and composites (dirs)."""

    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def size(self) -> int: ...

    @abstractmethod
    def render(self, indent: int = 0) -> str: ...


class FileNode(FSNode):
    """Leaf. Extrinsic state here; intrinsic metadata via the Flyweight."""

    def __init__(self, name: str, content: bytes):
        super().__init__(name)
        self.content = content
        ext = name.rsplit(".", 1)[-1] if "." in name else ""
        self.kind = FileKindFactory.get(ext)   # shared flyweight

    def size(self) -> int:
        return len(self.content)

    def render(self, indent: int = 0) -> str:
        pad = "  " * indent
        return f"{pad}{self.kind.icon} {self.name} ({self.size()}B, {self.kind.mime})"


class Directory(FSNode):
    """Composite. size() recurses over children uniformly."""

    def __init__(self, name: str):
        super().__init__(name)
        self.children: list[FSNode] = []

    def add(self, node: FSNode) -> "Directory":
        self.children.append(node)
        return self

    def size(self) -> int:
        return sum(child.size() for child in self.children)

    def render(self, indent: int = 0) -> str:
        pad = "  " * indent
        lines = [f"{pad}[dir] {self.name}/ ({self.size()}B total)"]
        for child in self.children:
            lines.append(child.render(indent + 1))
        return "\n".join(lines)


# =============================================================================
# DECORATOR (Day 20) — stackable byte-transform layers over a stream
# =============================================================================

class Stream(ABC):
    """Component: a bytes sink/source."""

    @abstractmethod
    def write(self, data: bytes) -> bytes:
        """Transform and return what was stored (for inspection)."""

    @abstractmethod
    def read(self) -> bytes: ...


class MemoryStream(Stream):
    """Concrete component: stores bytes in memory."""

    def __init__(self):
        self._buf = b""

    def write(self, data: bytes) -> bytes:
        self._buf = data
        return data

    def read(self) -> bytes:
        return self._buf


class StreamDecorator(Stream):
    """Base decorator: wraps a Stream and delegates."""

    def __init__(self, wrapped: Stream):
        self._wrapped = wrapped

    def write(self, data: bytes) -> bytes:
        return self._wrapped.write(data)

    def read(self) -> bytes:
        return self._wrapped.read()


class CompressionLayer(StreamDecorator):
    """Compress on write, decompress on read (real zlib)."""

    def write(self, data: bytes) -> bytes:
        return self._wrapped.write(zlib.compress(data))

    def read(self) -> bytes:
        return zlib.decompress(self._wrapped.read())


class EncryptionLayer(StreamDecorator):
    """XOR + base64 'encryption' on write, inverse on read."""

    def __init__(self, wrapped: Stream, key: int = 0x5A):
        super().__init__(wrapped)
        self._key = key

    def _xor(self, data: bytes) -> bytes:
        return bytes(b ^ self._key for b in data)

    def write(self, data: bytes) -> bytes:
        return self._wrapped.write(base64.b64encode(self._xor(data)))

    def read(self) -> bytes:
        return self._xor(base64.b64decode(self._wrapped.read()))


# =============================================================================
# ADAPTER (Day 17) — bridge a foreign cloud API to the Storage interface
# =============================================================================

class Storage(ABC):
    """Target interface the filesystem expects."""

    @abstractmethod
    def write(self, key: str, data: bytes) -> None: ...

    @abstractmethod
    def read(self, key: str) -> bytes: ...


class LegacyCloudBlob:
    """Adaptee: a third-party blob store with an incompatible API we can't edit."""

    def __init__(self):
        self._store: dict[str, str] = {}

    def put_bytes(self, path: str, payload_b64: str) -> None:
        self._store[path] = payload_b64

    def fetch_bytes(self, path: str) -> str:
        return self._store[path]


class CloudStorageAdapter(Storage):
    """Adapter: makes LegacyCloudBlob satisfy Storage (translates names + types)."""

    def __init__(self, legacy: LegacyCloudBlob):
        self._legacy = legacy

    def write(self, key: str, data: bytes) -> None:
        self._legacy.put_bytes(key, base64.b64encode(data).decode("ascii"))

    def read(self, key: str) -> bytes:
        return base64.b64decode(self._legacy.fetch_bytes(key))


# =============================================================================
# PROXY (Day 23) — lazy-loading stand-in for a heavy media blob
# =============================================================================

class Media(ABC):
    @abstractmethod
    def data(self) -> bytes: ...


class RealMedia(Media):
    """Expensive subject: pretend materializing it is costly."""

    def __init__(self, name: str, payload: bytes):
        self.name = name
        self._payload = payload
        print(f"    [RealMedia] LOADED {name} ({len(payload)}B) -- expensive!")

    def data(self) -> bytes:
        return self._payload


class LazyMediaProxy(Media):
    """Virtual proxy: defers RealMedia creation until first data() call, caches."""

    def __init__(self, name: str, payload: bytes):
        self._name = name
        self._payload = payload
        self._real: RealMedia | None = None

    @property
    def loaded(self) -> bool:
        return self._real is not None

    def data(self) -> bytes:
        if self._real is None:
            self._real = RealMedia(self._name, self._payload)
        return self._real.data()


# =============================================================================
# FACADE (Day 21) — one simple entry point over the whole subsystem
# =============================================================================

class MediaLibrary:
    """Facade: hides Composite/Decorator/Proxy/Adapter/Flyweight wiring behind
    a handful of simple methods."""

    def __init__(self, root_name: str = "library"):
        self._root = Directory(root_name)
        self._by_path: dict[str, FileNode] = {}
        self._proxies: dict[str, LazyMediaProxy] = {}

    def add_file(self, directory: Directory, name: str, content: bytes) -> FileNode:
        node = FileNode(name, content)
        directory.add(node)
        self._by_path[name] = node
        self._proxies[name] = LazyMediaProxy(name, content)
        return node

    def new_dir(self, name: str, parent: Directory | None = None) -> Directory:
        d = Directory(name)
        (parent or self._root).add(d)
        return d

    @property
    def root(self) -> Directory:
        return self._root

    def tree(self) -> str:
        return self._root.render()

    def total_size(self) -> int:
        return self._root.size()

    def open_stream(self, compress: bool = True, encrypt: bool = True) -> Stream:
        """Return a stream stacked with the requested transform layers."""
        stream: Stream = MemoryStream()
        if compress:
            stream = CompressionLayer(stream)
        if encrypt:
            stream = EncryptionLayer(stream)
        return stream

    def load_media(self, name: str) -> bytes:
        """Access a file's bytes through its lazy proxy."""
        return self._proxies[name].data()

    def is_loaded(self, name: str) -> bool:
        return self._proxies[name].loaded

    def archive_to(self, storage: Storage, name: str) -> None:
        storage.write(name, self._by_path[name].content)


# =============================================================================
# main — demonstrate every pattern with output + asserts
# =============================================================================

def main() -> None:
    print("=" * 68)
    print("  PHASE 3 CAPSTONE: STRUCTURAL MEDIA LIBRARY")
    print("=" * 68)

    lib = MediaLibrary("media")

    # --- Composite (Day 19) + Flyweight (Day 22) + Facade (Day 21) ---
    print("\n[1] Composite + Flyweight via the Facade")
    music = lib.new_dir("music")
    videos = lib.new_dir("videos")
    lib.add_file(music, "song1.mp3", b"A" * 300)
    lib.add_file(music, "song2.mp3", b"B" * 500)
    lib.add_file(videos, "clip.mp4", b"C" * 1000)
    lib.add_file(lib.root, "readme.txt", b"hello world")
    print(lib.tree())
    total = lib.total_size()
    print(f"  facade total_size(): {total}B")
    assert total == 300 + 500 + 1000 + 11
    # Flyweight: two .mp3 files share ONE FileKind object
    assert music.children[0].kind is music.children[1].kind
    # 3 distinct extensions used -> 3 pooled flyweights (mp3, mp4, txt)
    assert FileKindFactory.distinct_kinds() == 3
    print(f"  distinct FileKind flyweights pooled: {FileKindFactory.distinct_kinds()}")

    # --- Decorator (Day 20) ---
    print("\n[2] Decorator — stack compression + encryption on a stream")
    payload = b"market data snapshot: AAPL 189.52 x 189.53" * 4
    stream = lib.open_stream(compress=True, encrypt=True)
    stored = stream.write(payload)
    print(f"  original {len(payload)}B -> stored {len(stored)}B (compressed+encrypted)")
    roundtrip = stream.read()
    assert roundtrip == payload            # inverse layers unwrap cleanly
    # order-reversal: encrypt(compress(x)) round-trips regardless
    plain_stream = lib.open_stream(compress=False, encrypt=False)
    plain_stream.write(payload)
    assert plain_stream.read() == payload
    print(f"  round-trip through decorator stack: OK")

    # --- Proxy (Day 23) ---
    print("\n[3] Proxy — lazy media loading (RealMedia built on first access)")
    assert not lib.is_loaded("clip.mp4")   # proxy created, real object not yet
    print(f"  before access, clip.mp4 loaded: {lib.is_loaded('clip.mp4')}")
    data = lib.load_media("clip.mp4")      # triggers expensive load
    assert lib.is_loaded("clip.mp4")
    assert len(data) == 1000
    lib.load_media("clip.mp4")             # cached -- no second [RealMedia] print
    print(f"  after access, clip.mp4 loaded: {lib.is_loaded('clip.mp4')}")

    # --- Adapter (Day 17) ---
    print("\n[4] Adapter — archive to a foreign cloud blob via Storage interface")
    legacy = LegacyCloudBlob()
    storage: Storage = CloudStorageAdapter(legacy)
    lib.archive_to(storage, "song1.mp3")
    restored = storage.read("song1.mp3")
    print(f"  wrote via Storage.write, legacy stored b64 len={len(legacy.fetch_bytes('song1.mp3'))}")
    assert restored == b"A" * 300
    print(f"  read back through adapter matches original: {restored[:10]!r}...")

    print("\n" + "=" * 68)
    print("  KEY TAKEAWAYS")
    print("=" * 68)
    print("  1. Composite: directory.size() recurses; leaves + dirs share an API.")
    print("  2. Flyweight: files of one kind share a single FileKind object.")
    print("  3. Decorator: compression + encryption layers stack and reverse.")
    print("  4. Proxy: heavy media loads lazily, then caches.")
    print("  5. Adapter: a foreign cloud API satisfies our Storage interface.")
    print("  6. Facade: one MediaLibrary hides all of the above.")
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()

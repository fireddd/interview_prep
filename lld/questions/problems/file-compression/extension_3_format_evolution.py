"""Extension 3 — versioning the container so v2 can still read v1 *(Staff)*.

What this adds: an on-disk framing for `Archive` (v1), a second version of that framing (v2) that
adds a checksum and a better run-length codec, and a reader that decodes both. Until now an
`Archive` was a Python object handed straight back to the process that made it. The moment it
becomes bytes on a disk, the decoder stops being the encoder's contemporary: it is reading bytes
written months ago by code that no longer exists, and it may not assume anything it was not told.

Layouts, big-endian:

    v1:  b"FZ" u8=1  u8 id_len  id  u32 original_size  payload
    v2:  b"FZ" u8=2  u8 flags   u8 id_len  id  u32 original_size  u32 adler32  payload

`flags` splits the way PNG splits chunks: the low nibble is *critical* (a reader that does not
understand a set bit must refuse the archive) and the high nibble is *ancillary* (a reader that
does not understand a set bit ignores it and says so). That single byte is what lets v3 exist
without another version bump for every additive change.

Two rules make the whole thing work, and both are rules about what the decoder is forbidden to
assume:

* **A codec id is bound to a decoder forever.** v2 ships a 16-bit-count run-length codec that is
  strictly better than v1's, and it is registered as ``"rle2"`` rather than replacing ``"rle"``.
  Rebinding ``"rle"`` would silently reinterpret every v1 archive in existence. The demo decodes a
  v1 ``"rle"`` payload with the v2 codec to show what "silently" would have meant.
* **The read set is larger than the write set.** v2 *writes* raw/rle2/huff and *reads* those plus
  ``"rle"``. Retiring a codec means removing it from the writer, never from the reader.

Client-contract delta: `decode(encode(x)) == x` is unchanged per codec, but the container's promise
is renegotiated. `ContainerReader.read` no longer returns bytes; it returns a `DecodeResult`
carrying `version`, `verified` and `derived` alongside the data, because "these bytes are intact"
is a claim the reader can only make about v2 archives and must not fake for v1 ones. Callers who
need the old unconditional behaviour pass `strict=False` (the default) and read `verified`; callers
who cannot tolerate unverifiable input pass `strict=True` and get an exception instead.

**The tension.** v2 exists to make corruption detectable, and the whole point of a checksum is to
be mandatory — an integrity check you may skip is an integrity check an attacker skips for you. But
the container's founding promise is that an archive outlives the container that wrote it: "decoding
is driven entirely by the archive", so a blob written by a 3-codec container decodes in a
differently configured one years later. Every v1 archive ever written lacks a checksum. Mandatory
verification and indefinite readability cannot both hold on the same corpus.

Refusing v1 archives makes the guarantee honest and bricks the archive. Reading them silently makes
the archive readable and makes `verified` a lie — worse, it makes the *stronger-sounding* new API
weaker in practice, because callers will assume a successful read was a checked read.

The resolution is to make the missing guarantee visible rather than to pick a side. Verification
becomes a *reported property of the result*, not a property of the reader: v1 reads succeed with
`verified=False`, v2 reads with `verified=True`, and `strict=True` turns the former into an error
for the callers that need it. And the reader never upgrades on read. Silently re-framing a v1 blob
as v2 would compute a checksum over bytes nobody ever verified and stamp it as trustworthy —
laundering unknown provenance into a signed-looking artifact, which is strictly worse than having
no checksum at all. Migration is therefore explicit, and a migrated archive carries a `derived`
flag saying its checksum was computed at migration time and proves only that nothing has rotted
*since*. **A checksum you computed yourself is a statement about your disk, not about the sender.**
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass

from solution import (
    Archive,
    Codec,
    CodecError,
    Compressor,
    CorruptArchiveError,
    HuffmanCodec,
    RunLengthCodec,
    StoreCodec,
    TryAllSelector,
)

MAGIC = b"FZ"
VERSION_1 = 1
VERSION_2 = 2

FLAG_CHECKSUM = 0x01   # critical: the u32 after original_size is an adler32 of the payload
FLAG_DERIVED = 0x02    # critical: that checksum was computed at migration, not at original write
CRITICAL_MASK = 0x0F
ANCILLARY_MASK = 0xF0
KNOWN_CRITICAL = FLAG_CHECKSUM | FLAG_DERIVED


class ArchiveFormatError(CodecError):
    """The bytes are not a container this reader can parse."""


class UnsupportedVersionError(ArchiveFormatError):
    """Written by a version this reader predates."""


class UnknownFeatureError(ArchiveFormatError):
    """A critical flag bit this reader does not understand is set."""


class ChecksumMismatchError(CorruptArchiveError):
    """The payload does not match the checksum recorded beside it."""


# ---------------------------------------------------------------------------
# The codec v2 adds — a new id, never a rebinding of an old one
# ---------------------------------------------------------------------------


class RunLength16Codec(Codec):
    """Run-length with 16-bit counts: `u32 original length`, then `(u8 symbol, u16 count)` triples.

    Strictly better than `RunLengthCodec` on long runs — 70,000 identical bytes cost two triples
    instead of 275 pairs — and strictly worse on short ones, since every run now pays three bytes
    instead of two. It would have been tempting to ship this *as* `"rle"`, because it is the same
    idea done properly and the container already routes by id. That temptation is the bug this
    extension exists to refuse: the id is not a name for an idea, it is a name for a byte layout.
    """

    id = "rle2"

    def encode(self, data: bytes) -> bytes:
        out = bytearray(len(data).to_bytes(4, "big"))
        index = 0
        size = len(data)
        while index < size:
            symbol = data[index]
            run = 1
            while index + run < size and data[index + run] == symbol and run < 65535:
                run += 1
            out.append(symbol)
            out.extend(run.to_bytes(2, "big"))
            index += run
        return bytes(out)

    def decode(self, blob: bytes) -> bytes:
        if len(blob) < 4:
            raise CorruptArchiveError("archive too short to hold a header")
        expected = int.from_bytes(blob[:4], "big")
        body = blob[4:]
        if len(body) % 3:
            raise CorruptArchiveError("run-length-16 body is not a whole number of triples")
        out = bytearray()
        for offset in range(0, len(body), 3):
            out.extend(bytes([body[offset]]) * int.from_bytes(body[offset + 1:offset + 3], "big"))
        if len(out) != expected:
            raise CorruptArchiveError(f"expected {expected} bytes, decoded {len(out)}")
        return bytes(out)


# ---------------------------------------------------------------------------
# The framings
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StoredArchive:
    """A parsed container: everything the framing said, before any codec has run."""

    version: int
    codec_id: str
    original_size: int
    payload: bytes
    checksum: int | None = None
    flags: int = 0

    @property
    def derived_checksum(self) -> bool:
        return bool(self.flags & FLAG_DERIVED)

    @property
    def ancillary_flags(self) -> int:
        return self.flags & ANCILLARY_MASK


@dataclass(frozen=True, slots=True)
class DecodeResult:
    """The plaintext plus the provenance the caller is not allowed to assume.

    `verified is False` does not mean "suspect"; it means "this framing carried no way to tell",
    which is a different claim and the only honest one for a v1 archive.
    """

    data: bytes
    version: int
    verified: bool
    derived: bool = False
    ignored_flags: int = 0


def serialize_v1(archive: Archive) -> bytes:
    """The framing as it shipped. Frozen: this function may never change again."""
    identifier = archive.codec_id.encode("ascii")
    return (MAGIC + bytes([VERSION_1, len(identifier)]) + identifier
            + archive.original_size.to_bytes(4, "big") + archive.payload)


def serialize_v2(archive: Archive, *, derived: bool = False, ancillary: int = 0) -> bytes:
    """The current framing: a flags byte and an adler32 of the payload."""
    identifier = archive.codec_id.encode("ascii")
    flags = FLAG_CHECKSUM | (FLAG_DERIVED if derived else 0) | (ancillary & ANCILLARY_MASK)
    return (MAGIC + bytes([VERSION_2, flags, len(identifier)]) + identifier
            + archive.original_size.to_bytes(4, "big")
            + zlib.adler32(archive.payload).to_bytes(4, "big") + archive.payload)


def parse_v1_only(blob: bytes) -> StoredArchive:
    """The parser that shipped with v1 — kept here to prove how it behaves on a v2 blob.

    It checks the version *before* it reads anything else. A parser that skips this check does not
    fail on future data, it succeeds on it, incorrectly, which is the failure mode that makes a
    format unevolvable.
    """
    if len(blob) < 4 or blob[:2] != MAGIC:
        raise ArchiveFormatError("not a container: bad magic")
    version = blob[2]
    if version != VERSION_1:
        raise UnsupportedVersionError(
            f"container version {version} is newer than this reader (supports 1)")
    id_len = blob[3]
    cursor = 4 + id_len
    identifier = blob[4:cursor].decode("ascii")
    original_size = int.from_bytes(blob[cursor:cursor + 4], "big")
    return StoredArchive(VERSION_1, identifier, original_size, blob[cursor + 4:])


class ContainerReader:
    """Parses either framing, decodes through a pinned registry, and reports what it could prove.

    The registry is append-only by policy: `"rle"` stays bound to `RunLengthCodec` forever, even
    though nothing this reader's process writes will ever choose it again.
    """

    #: id -> decoder. Entries are added, never rebound, never removed.
    REGISTRY: dict[str, Codec] = {
        "raw": StoreCodec(),
        "rle": RunLengthCodec(),      # v1 only; unwritable since v2, but readable forever
        "huff": HuffmanCodec(),
        "rle2": RunLength16Codec(),   # added in v2
    }

    def parse(self, blob: bytes) -> StoredArchive:
        if len(blob) < 3 or blob[:2] != MAGIC:
            raise ArchiveFormatError("not a container: bad magic")
        version = blob[2]
        if version == VERSION_1:
            return parse_v1_only(blob)
        if version != VERSION_2:
            raise UnsupportedVersionError(
                f"container version {version} is newer than this reader (supports 1 and 2)")
        flags = blob[3]
        unknown = flags & CRITICAL_MASK & ~KNOWN_CRITICAL
        if unknown:
            raise UnknownFeatureError(
                f"critical flag bits {unknown:#04x} are not understood by this reader")
        id_len = blob[4]
        cursor = 5 + id_len
        identifier = blob[5:cursor].decode("ascii")
        original_size = int.from_bytes(blob[cursor:cursor + 4], "big")
        checksum = int.from_bytes(blob[cursor + 4:cursor + 8], "big")
        return StoredArchive(VERSION_2, identifier, original_size, blob[cursor + 8:],
                             checksum, flags)

    def read(self, blob: bytes, *, strict: bool = False) -> DecodeResult:
        stored = self.parse(blob)
        if stored.checksum is not None:
            actual = zlib.adler32(stored.payload)
            if actual != stored.checksum:
                raise ChecksumMismatchError(
                    f"payload checksum {actual:#010x} != recorded {stored.checksum:#010x}")
        elif strict:
            raise ChecksumMismatchError(
                f"version {stored.version} archive carries no checksum and strict=True")
        codec = self.REGISTRY.get(stored.codec_id)
        if codec is None:
            raise ArchiveFormatError(f"no codec registered for {stored.codec_id!r}")
        data = codec.decode(stored.payload)
        if len(data) != stored.original_size:
            raise CorruptArchiveError(
                f"{stored.codec_id}: header says {stored.original_size} bytes, "
                f"decoded {len(data)}")
        return DecodeResult(data, stored.version, stored.checksum is not None,
                            stored.derived_checksum, stored.ancillary_flags)

    def migrate_to_v2(self, blob: bytes) -> bytes:
        """Explicit, never automatic. The payload is re-framed byte for byte, not recompressed:
        migration must not change what the archive decodes to, only how it is wrapped."""
        stored = self.parse(blob)
        if stored.version == VERSION_2:
            return blob
        self.read(blob)  # refuse to migrate something that does not decode
        return serialize_v2(Archive(stored.codec_id, stored.original_size, stored.payload),
                            derived=True)


def v1_writer() -> Compressor:
    """The container as it shipped: three codecs, `rle` among them."""
    return Compressor([StoreCodec(), RunLengthCodec(), HuffmanCodec()], TryAllSelector())


def v2_writer() -> Compressor:
    """Today's container. `rle` is gone from the write set and `rle2` has taken its place."""
    return Compressor([StoreCodec(), RunLength16Codec(), HuffmanCodec()], TryAllSelector())


# A v1 archive of b"y" * 2000, captured as bytes rather than regenerated. The point of the literal
# is that nothing in this file can quietly redefine what v1 meant: if the v1 framing or the `rle`
# codec ever drifts, this constant stops decoding and says so.
GOLDEN_V1_RLE = bytes.fromhex(
    "465a01"          # magic, version 1
    "03726c65"        # id length 3, "rle"
    "000007d0"        # original size 2000
    "000007d0"        # the rle codec's own u32 length header, inside the payload
    "79ff79ff79ff79ff79ff79ff79ff79d7")   # seven (y, 255) pairs and one (y, 215)


def main() -> None:
    reader = ContainerReader()
    old, new = v1_writer(), v2_writer()
    run = b"y" * 2000

    # --- 1. the golden v1 archive still decodes, byte for byte -------------
    fresh_v1 = serialize_v1(old.compress(run))
    assert fresh_v1 == GOLDEN_V1_RLE, fresh_v1.hex()
    result = reader.read(GOLDEN_V1_RLE)
    assert result.data == run and result.version == 1, result.version
    assert result.verified is False and result.derived is False
    print(f"v1 archive from the frozen corpus: {len(GOLDEN_V1_RLE)} bytes, codec 'rle', decodes to "
          f"{len(result.data)} bytes under a v2 reader — verified={result.verified}, because the "
          f"v1 framing had nowhere to put a checksum")

    # --- 2. the v1 reader refuses v2 rather than misparsing it -------------
    fresh_v2 = serialize_v2(new.compress(run))
    assert reader.parse(fresh_v2).codec_id == "rle2", reader.parse(fresh_v2)
    try:
        parse_v1_only(fresh_v2)
        raise AssertionError("a v1 parser must refuse a v2 blob")
    except UnsupportedVersionError as exc:
        assert "version 2 is newer" in str(exc), exc
        print(f"old code, new bytes: the shipped v1 parser stops at the version byte — {exc}")

    # --- 3. the id is a byte layout, not an idea ---------------------------
    v1_payload = reader.parse(GOLDEN_V1_RLE).payload
    assert len(v1_payload) == 4 + 2 * 8, len(v1_payload)   # 8 runs of <=255
    try:
        RunLength16Codec().decode(v1_payload)
        raise AssertionError("rle2 must not silently accept an rle payload")
    except CorruptArchiveError as exc:
        print(f"why 'rle2' is not 'rle': feeding a v1 rle payload to the 16-bit decoder — {exc}. "
              f"Had v2 rebound the id, every archive in the corpus would have decoded to garbage "
              f"with no error at all.")
    assert reader.REGISTRY["rle"].id == "rle", reader.REGISTRY["rle"].id
    assert type(reader.REGISTRY["rle"]) is RunLengthCodec

    # --- 4. read set vs write set ------------------------------------------
    write_ids = {codec.id for codec in new.codecs}
    read_ids = set(reader.REGISTRY)
    assert write_ids == {"raw", "rle2", "huff"}, write_ids
    assert read_ids == {"raw", "rle", "rle2", "huff"}, read_ids
    assert read_ids > write_ids and read_ids - write_ids == {"rle"}, read_ids - write_ids
    print(f"write set {sorted(write_ids)} is a strict subset of read set {sorted(read_ids)}: "
          f"'rle' is retired from the encoder and immortal in the decoder")

    # --- 5. what v2 bought: the checksum, and it is not decorative ---------
    verified = reader.read(fresh_v2)
    assert verified.data == run and verified.version == 2
    assert verified.verified is True and verified.derived is False
    damaged = bytearray(fresh_v2)
    damaged[-1] ^= 0x01            # flip one bit of the last run count
    try:
        reader.read(bytes(damaged))
        raise AssertionError("a corrupted v2 payload must raise")
    except ChecksumMismatchError as exc:
        print(f"v2 integrity: one flipped bit is caught before any codec runs — {exc}")
    damaged_v1 = bytearray(GOLDEN_V1_RLE)
    damaged_v1[15] ^= 0x01         # a *symbol* byte, so every length check still agrees
    corrupt_result = reader.read(bytes(damaged_v1))
    assert corrupt_result.data != run and len(corrupt_result.data) == 2000, len(
        corrupt_result.data)
    assert corrupt_result.verified is False
    print(f"  the same flip in the v1 archive decodes to {len(corrupt_result.data)} plausible "
          f"bytes that are not the input — the framing had no way to notice, and the reader says "
          f"so with verified=False rather than pretending")

    # --- 6. strict mode is the caller's call, not the reader's -------------
    try:
        reader.read(GOLDEN_V1_RLE, strict=True)
        raise AssertionError("strict mode must refuse an unverifiable archive")
    except ChecksumMismatchError as exc:
        assert "no checksum" in str(exc), exc
        print(f"strict=True: {exc} — the same bytes, a different caller, a different answer")
    assert reader.read(fresh_v2, strict=True).verified is True

    # --- 7. migration is explicit, and admits what it proves ---------------
    migrated = reader.migrate_to_v2(GOLDEN_V1_RLE)
    migrated_result = reader.read(migrated, strict=True)
    assert migrated_result.data == run
    assert migrated_result.version == 2
    assert migrated_result.verified is True and migrated_result.derived is True
    assert reader.parse(migrated).codec_id == "rle", reader.parse(migrated).codec_id
    assert reader.migrate_to_v2(migrated) == migrated  # idempotent, and not a re-checksum
    print(f"migration: the v1 archive re-framed as v2 keeps codec id 'rle' — an id today's writer "
          f"would never emit — and carries derived=True, so a reader can tell a checksum computed "
          f"at write time from one computed years later over already-suspect bytes")
    # The reason `derived` exists, demonstrated: migration cannot detect corruption that predates
    # it, so a migrated archive is a *verified* container around bytes nobody ever verified.
    laundered = reader.migrate_to_v2(bytes(damaged_v1))
    laundered_result = reader.read(laundered, strict=True)
    assert laundered_result.verified is True and laundered_result.derived is True
    assert laundered_result.data != run and len(laundered_result.data) == 2000
    assert laundered_result.data[:255] == b"x" * 255, laundered_result.data[:4]
    print(f"  and the flipped-symbol archive migrates 'cleanly' to a checksummed v2 container of "
          f"the wrong 2000 bytes — verified={laundered_result.verified}, "
          f"derived={laundered_result.derived}. Only the derived flag separates that from a "
          f"genuine end-to-end check, which is why the reader refuses to migrate on its own.")

    # --- 8. forward compatibility: critical vs ancillary flags -------------
    hinted = serialize_v2(new.compress(run), ancillary=0x10)   # a v3 hint v2 need not understand
    hinted_result = reader.read(hinted)
    assert hinted_result.data == run and hinted_result.ignored_flags == 0x10, hinted_result
    print(f"a v3 ancillary flag ({hinted_result.ignored_flags:#04x}) is ignored and reported, so "
          f"additive changes need no version bump")
    future = bytearray(fresh_v2)
    future[3] |= 0x04              # an unallocated *critical* bit
    try:
        reader.read(bytes(future))
        raise AssertionError("an unknown critical flag must raise")
    except UnknownFeatureError as exc:
        print(f"  but an unknown critical flag stops the read cold — {exc}")

    # --- 9. and the whole matrix round-trips -------------------------------
    corpus = [b"", b"Z", run, b"the quick brown fox jumps over the lazy dog. " * 20,
              bytes(range(256)), b"z" * 70000]
    table: list[tuple[str, int, int, str, int]] = []
    for data in corpus:
        v1_blob = serialize_v1(old.compress(data))
        v2_blob = serialize_v2(new.compress(data))
        v1_read, v2_read = reader.read(v1_blob), reader.read(v2_blob, strict=True)
        assert v1_read.data == data and v2_read.data == data
        assert (v1_read.verified, v2_read.verified) == (False, True)
        assert reader.read(reader.migrate_to_v2(v1_blob), strict=True).data == data
        table.append((reader.parse(v1_blob).codec_id, len(v1_blob),
                      len(v2_blob), reader.parse(v2_blob).codec_id, len(data)))
    long_run = table[-1]
    assert long_run[0] == "rle" and long_run[3] == "rle2", long_run
    # v1: 11 bytes of framing + the codec's u32 + 275 pairs, because 70000/255 rounds up to 275.
    assert long_run[1] == 11 + 4 + 275 * 2 == 565, long_run
    # v2: 17 bytes of framing (flags + checksum + the longer id) + the codec's u32 + 2 triples.
    assert long_run[2] == 17 + 4 + 2 * 3 == 27, long_run
    print(f"{'input bytes':>12}{'v1 codec':>10}{'v1 file':>9}{'v2 codec':>10}{'v2 file':>9}")
    for v1_id, v1_size, v2_size, v2_id, size in table:
        print(f"{size:>12}{v1_id:>10}{v1_size:>9}{v2_id:>10}{v2_size:>9}")
    print(f"70000 identical bytes: {long_run[1]} bytes under v1, {long_run[2]} under v2 — the "
          f"upgrade that motivated the whole exercise, bought without orphaning a single v1 file")
    print("extension 3 ok")


if __name__ == "__main__":
    main()

"""Extension 2 — block-streaming compression *(Senior)*.

What this adds: `BlockStreamEncoder` / `BlockStreamDecoder`, a pair that compresses an input the
encoder never sees whole. Bytes arrive in arbitrarily sized chunks, and once enough have
accumulated the encoder emits a `Frame` and *forgets* them. Nothing later in the stream can change
a frame already handed out — that is the entire difference from `Compressor.compress`, which is
allowed to look at every byte before it writes one.

The state this introduces is small and every field of it is a commitment: a pending buffer, the
index of the next frame, whether the stream has been finalised, and running byte counters. It
interacts with three invariants that solution.py already relies on:

1. **Every codec's blob is self-describing.** Still true, and now load-bearing in a new way: each
   frame is an independent `Archive`, so the decoder needs no state carried between frames beyond
   the sequence number. That is what makes streaming decode possible at all.
2. **The selector sees the data it is choosing for.** Still true, but the data it sees is now one
   block rather than the file. Per-block selection is strictly *more* adaptive than whole-file
   selection — a log that is half prose and half padding gets Huffman for one half and RLE for the
   other, which one-shot compression cannot express — and strictly *less* informed, because
   Huffman's frequency table and LZSS's window are rebuilt from nothing at every boundary.
3. **`Archive.original_size` describes what a single blob decodes to.** Unchanged per frame; the
   stream's total is the sum, checked by the decoder at `finish()` rather than by any one frame.

Client-contract delta: **one new promise and one new obligation.** The promise: a frame returned by
`feed`/`flush`/`finish` is final and immutable — the encoder will never revise it, so a caller may
write it to a socket immediately. The obligation: the stream is only complete once `finish()` has
been called and its final frame delivered, so a decoder that stops at end-of-input without seeing
`final=True` must treat the stream as truncated. `Compressor` itself is untouched; the encoder
composes one rather than replacing it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from solution import (
    Archive,
    Compressor,
    CorruptArchiveError,
    HuffmanCodec,
    RunLengthCodec,
    StoreCodec,
    TryAllSelector,
)


class StreamStateError(CorruptArchiveError):
    """The stream was used out of order — fed after finish, or decoded out of sequence."""


@dataclass(frozen=True, slots=True)
class Frame:
    """One independently compressed block, plus what the decoder needs to place it.

    Frozen for the same reason `Archive` is: a frame is already on the wire by the time anyone
    would want to mutate it. `index` exists because a stream may be reassembled from a transport
    that does not preserve order, and `final` because end-of-stream must be a statement in the
    data, not an absence of data — absence is indistinguishable from a dropped connection.
    """

    index: int
    codec_id: str
    original_size: int
    payload: bytes
    final: bool = False

    @property
    def archive(self) -> Archive:
        """The frame as the container already understands it — no new decode path."""
        return Archive(self.codec_id, self.original_size, self.payload)

    @property
    def stored_size(self) -> int:
        return len(self.payload)


class BlockStreamEncoder:
    """Buffers up to `block_size` bytes, then compresses and emits — never looking further ahead.

    The block size is the whole design. Small blocks mean low latency and fast adaptation to
    changing content, but every block repays the per-codec header (5 + 2n bytes for Huffman) and
    every block starts Huffman's frequency table and LZSS's window from empty. Large blocks
    amortise the header and model, and make the caller wait. Real formats expose exactly this knob;
    the demo below prices it.
    """

    def __init__(self, compressor: Compressor | None = None, block_size: int = 1024) -> None:
        if block_size <= 0:
            raise ValueError("block_size must be positive")
        self._compressor = compressor or Compressor(
            [StoreCodec(), RunLengthCodec(), HuffmanCodec()], TryAllSelector())
        self._block_size = block_size
        self._pending = bytearray()
        self._next_index = 0
        self._finished = False
        self._bytes_in = 0
        self._bytes_out = 0
        self._codec_usage: Counter[str] = Counter()

    @property
    def block_size(self) -> int:
        return self._block_size

    @property
    def pending_bytes(self) -> int:
        """Bytes accepted but not yet emitted — the encoder's entire memory of the past."""
        return len(self._pending)

    def feed(self, chunk: bytes) -> list[Frame]:
        """Accept bytes; return every frame that became complete because of them.

        Returns an empty list far more often than not. A caller that treats "no frames" as an error
        has misunderstood streaming — the encoder is allowed to hold up to `block_size - 1` bytes.
        """
        if self._finished:
            raise StreamStateError("cannot feed a finished stream")
        self._pending.extend(chunk)
        frames: list[Frame] = []
        while len(self._pending) >= self._block_size:
            frames.append(self._emit(self._block_size, final=False))
        return frames

    def flush(self) -> list[Frame]:
        """Emit a short block now. The latency escape hatch, and it costs ratio — see the demo."""
        if self._finished:
            raise StreamStateError("cannot flush a finished stream")
        if not self._pending:
            return []
        return [self._emit(len(self._pending), final=False)]

    def finish(self) -> list[Frame]:
        """Emit whatever is left, marked final. Always emits at least one frame, even for an empty
        stream, so that end-of-stream is a positive statement rather than a silence."""
        if self._finished:
            raise StreamStateError("stream already finished")
        frame = self._emit(len(self._pending), final=True)
        self._finished = True
        return [frame]

    def _emit(self, size: int, final: bool) -> Frame:
        block = bytes(self._pending[:size])
        del self._pending[:size]
        archive = self._compressor.compress(block)  # per-block selection, on this block alone
        frame = Frame(self._next_index, archive.codec_id, archive.original_size,
                      archive.payload, final)
        self._next_index += 1
        self._bytes_in += archive.original_size
        self._bytes_out += frame.stored_size
        self._codec_usage[archive.codec_id] += 1
        return frame

    def stats(self) -> dict[str, object]:
        return {"frames": self._next_index, "bytes_in": self._bytes_in,
                "bytes_out": self._bytes_out, "codecs": dict(self._codec_usage)}


class BlockStreamDecoder:
    """Consumes frames in order and yields plaintext as each one lands.

    Decoding delegates to `Compressor.decompress`, so every check the container already performs —
    unknown codec, size disagreement, truncated payload — applies unchanged to a frame. The decoder
    adds exactly two rules of its own, both about the stream rather than any blob: frames must
    arrive in index order, and nothing may follow the final frame.
    """

    def __init__(self, compressor: Compressor | None = None) -> None:
        self._compressor = compressor or Compressor(
            [StoreCodec(), RunLengthCodec(), HuffmanCodec()], TryAllSelector())
        self._expected_index = 0
        self._seen_final = False
        self._bytes_out = 0

    @property
    def bytes_out(self) -> int:
        return self._bytes_out

    @property
    def complete(self) -> bool:
        return self._seen_final

    def push(self, frame: Frame) -> bytes:
        if self._seen_final:
            raise StreamStateError(f"frame {frame.index} arrived after the final frame")
        if frame.index != self._expected_index:
            raise StreamStateError(
                f"expected frame {self._expected_index}, got {frame.index}")
        data = self._compressor.decompress(frame.archive)
        self._expected_index += 1
        self._bytes_out += len(data)
        self._seen_final = frame.final
        return data

    def finish(self) -> None:
        if not self._seen_final:
            raise StreamStateError(
                f"stream ended after {self._expected_index} frames without a final frame")


def stream_roundtrip(data: bytes, chunk_size: int, block_size: int) -> tuple[bytes, list[Frame]]:
    """Feed `data` in `chunk_size` pieces; return the decoded output and every frame produced."""
    encoder = BlockStreamEncoder(block_size=block_size)
    decoder = BlockStreamDecoder()
    frames: list[Frame] = []
    out = bytearray()
    for start in range(0, len(data), chunk_size) or [0]:
        for frame in encoder.feed(data[start:start + chunk_size]):
            frames.append(frame)
            out.extend(decoder.push(frame))
    for frame in encoder.finish():
        frames.append(frame)
        out.extend(decoder.push(frame))
    decoder.finish()
    return bytes(out), frames


def heterogeneous_log() -> bytes:
    """Prose, then a padded region, then prose again — the input whole-file selection cannot win."""
    prose = b"the quick brown fox jumps over the lazy dog. " * 30   # 1350 bytes
    padding = b"\x00" * 1400
    return prose + padding + prose


def main() -> None:
    # --- 1. the same bytes out, whatever the chunking ----------------------
    payload = heterogeneous_log()
    baseline, _ = stream_roundtrip(payload, chunk_size=len(payload), block_size=1024)
    assert baseline == payload
    for chunk_size in (1, 7, 100, 1024, 5000):
        decoded, _ = stream_roundtrip(payload, chunk_size, block_size=1024)
        assert decoded == payload, chunk_size
    assert stream_roundtrip(b"", 1, 1024)[0] == b""
    print(f"round trip: {len(payload)} bytes fed in chunks of 1, 7, 100, 1024 and 5000 all decode "
          f"identically; an empty stream still produces exactly one (final) frame")

    # --- 2. the streaming property itself ----------------------------------
    encoder = BlockStreamEncoder(block_size=256)
    early = encoder.feed(payload[:600])
    assert len(early) == 2, len(early)
    held = encoder.pending_bytes
    assert held == 600 - 2 * 256 == 88, held
    snapshot = [(f.index, f.codec_id, f.payload) for f in early]
    later = encoder.feed(payload[600:])
    tail = encoder.finish()
    assert [(f.index, f.codec_id, f.payload) for f in early] == snapshot
    assert [f.index for f in early + later + tail] == list(range(len(early + later + tail)))
    assert tail[0].final is True and all(not f.final for f in early + later)
    print(f"irrevocability: after 600 of {len(payload)} bytes the encoder had already emitted "
          f"{len(early)} frames and held {held} bytes in hand; feeding the remaining "
          f"{len(payload) - 600} bytes changed none of the {len(early)} already emitted")

    # --- 3. what streaming buys: per-block codec selection -----------------
    one_shot = Compressor([StoreCodec(), RunLengthCodec(), HuffmanCodec()], TryAllSelector())
    whole = one_shot.compress(payload)
    _, frames = stream_roundtrip(payload, chunk_size=512, block_size=512)
    streamed_size = sum(f.stored_size for f in frames)
    used = Counter(f.codec_id for f in frames)
    assert dict(sorted(used.items())) == {"huff": 6, "raw": 1, "rle": 2}, used
    assert whole.codec_id == "huff" and whole.stored_size == 2048, whole
    # The padded region is pure runs; whole-file Huffman had to spend real codes on it, and
    # per-block selection hands it to RLE instead. Adaptation more than pays for 9 headers here.
    assert streamed_size == 2024 < whole.stored_size, (streamed_size, whole.stored_size)
    print(f"adaptivity: one-shot picks {whole.codec_id!r} for the whole {len(payload)}-byte input "
          f"({whole.stored_size} bytes). Streaming at 512-byte blocks picks per block: "
          f"{dict(sorted(used.items()))} for {streamed_size} bytes total — 9 headers paid for and "
          f"still ahead, because the padded region is not the same kind of data as the prose")

    # --- 4. and what it costs: the block-size curve ------------------------
    prose = b"the quick brown fox jumps over the lazy dog. " * 30
    curve: dict[int, int] = {}
    for block_size in (64, 256, 1024, 4096):
        _, prose_frames = stream_roundtrip(prose, chunk_size=len(prose), block_size=block_size)
        curve[block_size] = sum(f.stored_size for f in prose_frames)
    whole_prose = one_shot.compress(prose).stored_size
    assert curve == {64: 1350, 256: 1090, 1024: 876, 4096: 815}, curve
    assert curve[4096] == whole_prose == 815, (curve, whole_prose)
    # 64-byte blocks land at exactly 1350 = the input size: every block chose `raw`, because a
    # Huffman table for ~25 distinct symbols costs more than 64 bytes of payload can save.
    assert curve[64] == len(prose), (curve[64], len(prose))
    print(f"the block-size knob on {len(prose)} bytes of prose: "
          + ", ".join(f"{size}B blocks -> {total}" for size, total in curve.items())
          + f", one-shot -> {whole_prose}. Every block rebuilds a Huffman table from scratch.")

    # --- 5. flush is the latency/ratio trade, priced -----------------------
    lines = [b"2026-08-08T00:00:%02dZ INFO request served in %dms\n" % (i, 10 + i)
             for i in range(20)]
    batched = BlockStreamEncoder(block_size=4096)
    for line in lines:
        batched.feed(line)
    batched_frames = batched.finish()
    batched_size = sum(f.stored_size for f in batched_frames)

    per_line = BlockStreamEncoder(block_size=4096)
    per_line_frames: list[Frame] = []
    for line in lines:
        per_line.feed(line)
        per_line_frames.extend(per_line.flush())   # a real logger's line-buffered mode
    per_line_frames.extend(per_line.finish())
    per_line_size = sum(f.stored_size for f in per_line_frames)
    assert len(batched_frames) == 1 and len(per_line_frames) == 21, (
        len(batched_frames), len(per_line_frames))
    assert (batched_size, per_line_size) == (618, 980), (batched_size, per_line_size)
    print(f"flush: 20 log lines batched into 1 frame cost {batched_size} bytes; flushed per line "
          f"into {len(per_line_frames)} frames they cost {per_line_size} — "
          f"{per_line_size / batched_size:.1f}x, all of it per-frame header and lost context")

    # --- 6. the stream rules, enforced -------------------------------------
    frames_for_errors = stream_roundtrip(prose, 4096, 512)[1]
    decoder = BlockStreamDecoder()
    decoder.push(frames_for_errors[0])
    try:
        decoder.push(frames_for_errors[2])
        raise AssertionError("an out-of-order frame must raise")
    except StreamStateError as exc:
        assert "expected frame 1, got 2" in str(exc), exc
        print(f"ordering: a dropped frame is caught by sequence number, not by garbled output "
              f"— {exc}")

    partial = BlockStreamDecoder()
    for frame in frames_for_errors[:-1]:
        partial.push(frame)
    assert partial.complete is False
    try:
        partial.finish()
        raise AssertionError("a stream missing its final frame must raise")
    except StreamStateError as exc:
        assert "without a final frame" in str(exc), exc
        print(f"truncation: end-of-input is not end-of-stream — {exc}")

    done = BlockStreamEncoder(block_size=16)
    done.finish()
    for method, arg in (("feed", b"x"), ("flush", None), ("finish", None)):
        try:
            getattr(done, method)() if arg is None else getattr(done, method)(arg)
            raise AssertionError(f"{method} after finish must raise")
        except StreamStateError:
            pass
    print("finality: feed, flush and finish all raise once the stream is finished")

    # --- 7. every container check still applies, per frame -----------------
    corrupt = frames_for_errors[0]
    damaged = Frame(corrupt.index, corrupt.codec_id, corrupt.original_size,
                    corrupt.payload[:8], corrupt.final)
    try:
        BlockStreamDecoder().push(damaged)
        raise AssertionError("a damaged frame payload must raise")
    except CorruptArchiveError as exc:
        print(f"per-frame integrity comes free from Compressor.decompress — {exc}")

    encoder_stats = BlockStreamEncoder(block_size=512)
    encoder_stats.feed(payload)
    encoder_stats.finish()
    stats = encoder_stats.stats()
    assert stats["bytes_in"] == len(payload), stats
    assert stats["frames"] == -(-len(payload) // 512), stats
    print(f"stats: {stats}")
    print("extension 2 ok")


if __name__ == "__main__":
    main()

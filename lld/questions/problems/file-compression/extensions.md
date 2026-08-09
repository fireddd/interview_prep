# Extensions — File Compression

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — An LZSS codec *(SDE-1)*

**Ask.** Huffman models one byte at a time, and RLE only sees repeats that are adjacent. Neither
can notice that a 51-byte JSON record appears twenty-five times, or that a sentence recurs every
few lines of prose — the redundancy is at a *distance*, and both existing codecs are blind to it.
Add a sliding-window matcher that emits `(distance, length)` back-references for anything it has
already written, and plug it into the container.

**Requirements.**
1. `LZSSCodec` implements `Codec` and round-trips every input, including empty, one byte, two bytes
   (too short for any match) and 2000 identical bytes.
2. The blob is self-describing: distance, length and literal framing all live in the payload.
3. A match may be longer than its own distance — that is how LZSS expresses a run — so the decoder
   copies byte at a time and reads bytes it just wrote.
4. Corruption is loud: a truncated token stream, and a back-reference pointing before the start of
   the output, both raise `CorruptArchiveError` rather than returning something shorter or wrapped.
5. `Compressor`, `Archive`, `TryAllSelector` and the error types are used, not modified.

**Contract delta.** None. `LZSSCodec` carries an `id` and implements `encode`/`decode`, and that is
the entire integration: the container takes it in its codec tuple, `TryAllSelector` compares it like
any other, `Archive` records `"lzss"`, and a container that has never heard of it raises
`UnknownCodecError` exactly as the contract already promises.

**Why this tier.** The `Codec` ABC is the seam, and it was built for precisely this. The tell that
you have used it correctly is that solution.py is untouched and the only new file-level concept is
a byte layout. The extension also names the seam it *doesn't* fill: `HeuristicSelector`'s rules
enumerate three codec ids, so a fourth codec is never chosen by the fast selector — plugging the
`Codec` seam does not plug the `CodecSelector` seam, and the demo asserts that gap rather than
papering over it.

Solution: [`extension_1_lzss.py`](extension_1_lzss.py)

## Extension 2 — Block streaming *(Senior)*

**Ask.** `Compressor.compress` is allowed to look at every byte before it writes one. A log shipper
is not: bytes arrive in arbitrary chunks and compressed output has to leave for the socket long
before the input ends. Build an encoder that emits compressed frames as it goes and forgets what it
emitted, and a decoder that yields plaintext as each frame lands.

**Requirements.**
1. `feed(chunk)` returns whatever frames became complete — usually none. Frames already returned are
   final; nothing fed later may change them.
2. `flush()` forces a short block for latency, and the ratio cost of doing so is measured, not
   assumed.
3. `finish()` always emits a final frame, even for an empty stream: end-of-stream is a statement in
   the data, never an absence of data.
4. The decoder consumes frames in index order, rejects a gap by sequence number, rejects anything
   after the final frame, and rejects a stream that ends without one.
5. Per-frame integrity comes from `Compressor.decompress` — no second decode path.
6. Both the win (per-block codec selection on heterogeneous input) and the loss (every block rebuilds
   Huffman's table from nothing) are demonstrated with real sizes across a block-size sweep.

**Contract delta.** One new promise and one new obligation. The promise: a returned frame is
immutable and may go on the wire immediately. The obligation: a stream is complete only once
`finish()`'s frame has been delivered, so end-of-input without `final=True` is a truncated stream,
not a finished one. `Compressor` itself is untouched — the encoder composes one.

**Why this tier.** It introduces a lifecycle with real state — pending buffer, next index, finished
flag — and every field is a commitment that the existing invariants have to be re-read against. The
interesting result is not that it works but what the numbers say: at 64-byte blocks the encoder is
*worse than storing the file* because the Huffman header costs more than the payload saves, and on
a half-prose half-padding input per-block selection beats whole-file selection outright. Block size
is the knob real formats expose, and this extension prices it rather than picking one.

Solution: [`extension_2_streaming.py`](extension_2_streaming.py)

## Extension 3 — Format evolution *(Staff)*

**Ask.** An `Archive` has so far been a Python object handed back to the process that made it. Put
it on a disk and the decoder stops being the encoder's contemporary: it is reading bytes written a
year ago by code that no longer exists. Define an on-disk framing (v1), then evolve it — v2 adds a
payload checksum and a run-length codec with 16-bit counts, which turns 70,000 identical bytes from
565 bytes into 27. Every v1 file ever written must still decode.

**Requirements.**
1. A v1 archive captured as a frozen byte literal still decodes under the v2 reader, and the v1
   serializer still produces exactly those bytes.
2. The parser that shipped with v1 refuses a v2 blob at the version byte rather than misparsing it.
3. A codec id is bound to a byte layout permanently: the better run-length codec ships as `"rle2"`,
   never as a rebinding of `"rle"`, and the demo shows what rebinding would have meant.
4. The read set is a strict superset of the write set — retiring a codec removes it from the
   encoder only.
5. A flags byte splits critical from ancillary: an unknown ancillary bit is ignored and reported,
   an unknown critical bit stops the read cold.
6. The reader never upgrades on read; migration is an explicit call and marks what it produced.

**Contract delta.** `read` no longer returns bytes. It returns a `DecodeResult` carrying `version`,
`verified` and `derived` alongside the data, because "these bytes are intact" is a claim the reader
can make about a v2 archive and must not fake for a v1 one. Callers who need the old unconditional
behaviour pass the default `strict=False` and read `verified`; callers who cannot tolerate
unverifiable input pass `strict=True` and get an exception. Per-codec `decode(encode(x)) == x` is
unchanged.

**The tension.** v2 exists to make corruption detectable, and the point of a checksum is that it is
mandatory — an integrity check you may skip is one an attacker skips for you. But the container's
founding promise is that an archive outlives the container that wrote it: decoding is driven
entirely by the archive, so a blob written by one configuration decodes in a different one years
later. Every v1 archive lacks a checksum. Mandatory verification and indefinite readability cannot
both hold over the same corpus.

Refusing v1 archives makes the guarantee honest and bricks the archive. Reading them silently keeps
the archive readable and makes the new API *weaker* than the old one in practice, because a
stronger-sounding call will be assumed to have checked something it did not.

The resolution is to make the missing guarantee visible instead of picking a side. Verification
becomes a reported property of the *result*, not a property of the reader: v1 reads succeed with
`verified=False`, v2 reads with `verified=True`, and `strict=True` converts the former into an error
for the callers that need it — the same bytes, a different caller, a different answer. And the
reader never upgrades on read, because silently re-framing a v1 blob as v2 would compute a checksum
over bytes nobody ever verified and stamp it as trustworthy. The demo does exactly that on purpose:
a v1 archive with one flipped symbol byte migrates "cleanly" into a checksummed v2 container of the
wrong 2000 bytes. Only the `derived` flag distinguishes it from a genuine end-to-end check.
**A checksum you computed yourself is a statement about your disk, not about the sender.**

Solution: [`extension_3_format_evolution.py`](extension_3_format_evolution.py)

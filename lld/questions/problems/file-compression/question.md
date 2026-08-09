# File Compression System

> Huffman coding written out properly — frequency table, tree, canonical codes, bitstream — with a
> second codec beside it to prove the interface is real.

**Archetype:** Workflow / State Machine · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/file-compression)

## Problem


You are building the compression layer of a storage system. Bytes go in, a smaller blob comes out,
and some time later — possibly in a different process, possibly after the encoder has been
reconfigured twice — those exact bytes have to come back. Nothing about that is negotiable:
compression that is lossy by accident is data loss, and a format that only its own encoder can
read is a liability.

The algorithmic core is Huffman coding, and it is worth writing out rather than importing, because
every step has a decision in it. You count byte frequencies. You merge the two lightest nodes
repeatedly to build a tree — and immediately hit the question of what happens when weights tie,
which is not a detail, because the tie-break determines the code lengths and therefore whether two
machines produce the same archive. You turn the tree into codes, and discover that shipping the
tree in the header is silly when canonical coding lets the decoder rebuild the identical table from
one byte of code length per symbol. Then you write the codes out, and find that everything above
was the easy part, because now you are packing bits into bytes and the last byte is padded with
zeros that must not decode into a spurious symbol.

The design question sitting on top is different in kind. Huffman is the wrong choice for a file of
a million identical bytes, where run-length encoding gets three orders of magnitude and Huffman
gets eight-to-one. Run-length encoding is the wrong choice for anything without runs, where it
*doubles* the file. Neither is right for already-compressed data, where the only sane move is to
store it verbatim. So the real deliverable is not an algorithm, it is a `Codec` interface with
several implementations, a container that picks one per input and records which it used, and a
selection policy that is itself swappable — because "try all three and keep the smallest" and
"sample four kilobytes and guess" are both correct answers to different questions.

## Requirements


### Functional

1. Implement Huffman end to end: frequency table, tree construction, canonical code assignment,
   bit-level encode and bit-level decode.
2. Make the tree a deterministic function of the frequency table, so encoding is reproducible
   across processes and Python versions.
3. Serialise everything the decoder needs into the blob itself, in a header whose size is a
   function of the alphabet and not of the tree's shape.
4. Guarantee `decode(encode(x)) == x` for every input, including the empty input, a single byte, a
   single symbol repeated, and data using all 256 byte values.
5. Provide run-length encoding as a second `Codec` behind the identical interface, plus a store
   codec as the incompressible-data floor.
6. Provide a container that chooses a codec per input, records the choice in the archive, and can
   decompress an archive it did not produce.
7. Make codec selection a strategy: exhaustive (compress with all, keep the smallest) and
   heuristic (one sampling pass, one encode).
8. Fail loudly on a truncated or inconsistent blob rather than returning plausible garbage.
9. Report per-codec sizes so the compression ratio can be compared across inputs.

### Non-functional

Encoding is a single pass to count plus a single pass to emit, so the whole thing is O(n) in the
size of the input with a small constant; decoding is O(bits) with a dictionary probe per bit
consumed. Memory must not scale with the input — the frequency table is 256 entries and the code
table is at most 256 codes, regardless of whether the file is a kilobyte or a gigabyte. Codecs hold
no mutable state, so any number of threads may compress at once without coordination. Archives must
be forward-readable: a container configured with a different codec set must still decode anything
whose codec it has, and say clearly when it does not.

### Out of scope

Streaming and chunking. Everything here takes and returns `bytes`; a real implementation works on
chunks with a shared header so a 10 GB file never lands in memory, and the interface would grow
`encode_stream(reader, writer)`. Dictionary methods — LZ77, LZ78, LZW, and therefore DEFLATE and
zstd, which is what you would actually ship. Arithmetic and range coding, which beat Huffman's
whole-bit-per-symbol floor. Adaptive Huffman, where the tree evolves as the stream is read.
Integrity: no checksum, no CRC, no encryption. Filesystem concerns — paths, archives with several
members, directory metadata.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`Compressor` is the only class an application touches. `Archive` crosses the boundary as a value.
A `Codec` crosses it only if you are supplying one. How a codec represents its header, and whether
a tree exists at all, is behind the line.

### `compress(data: bytes) -> Archive`
- **Guarantees the round trip**: `decompress(compress(x)) == x` for every input, including the
  empty input, one byte, one symbol repeated a million times, and data using all 256 byte values.
  This is not a best-effort claim — compression that is lossy by accident is data loss.
- **Guarantees the archive never exceeds the input by more than a small constant**, because a
  verbatim-store codec is always a candidate. A compressor that hands back something bigger than it
  was given is the one outcome users never forgive.
- **Guarantees the archive records which codec produced it.** That id, not the compressor's current
  configuration, is what drives decoding later.
- **Guarantees determinism**: the same bytes produce the same archive on any machine, any process,
  any Python version. Weight ties in the tree are broken on a key that is total, so the output is a
  pure function of the input — which is what makes deduplicating or verifying archives by hash
  possible at all.
- **Guarantees** the expensive encoding runs **without holding any lock**, so any number of threads
  may compress concurrently through one compressor. Only the usage histogram is serialised.
- **Raises** `CodeLengthOverflowError` if a symbol's code would exceed the length the header field
  can express. Unreachable for real data — you need Fibonacci-weighted frequencies — but a format
  constraint that holds only by accident is a bug waiting for a fuzzer.

### `decompress(archive: Archive) -> bytes`
- **Guarantees decoding is driven entirely by the archive**, never by the currently configured
  selector or codec order. A container built with a different codec set still reads anything whose
  codec it has — which is the ordinary case once a format has been in production for a year.
- **Guarantees it fails loudly rather than returning plausible garbage.** A truncated payload
  raises at the point the reader runs off the end instead of quietly reading zeros; a payload whose
  decoded length disagrees with the header raises. Those are two independent claims and both are
  checked.
- **Raises** `UnknownCodecError` if the archive names a codec this container does not have. It
  deliberately does **not** fall back to storing or guessing, which would silently produce garbage.
  `CorruptArchiveError` for a truncated or inconsistent blob.
- **Guarantees no integrity checking beyond length.** There is **no checksum**. A bit flip inside a
  Huffman payload usually decodes into a different but structurally valid byte string of exactly
  the right length, and nothing here will notice. Say this out loud rather than implying the round
  trip detects corruption — it detects truncation, not mutation.

### `Archive`
Immutable: codec id, original size, payload, with `ratio` and `saved_percent` **derived** rather
than stored, so a header can never drift from its payload. Note the 4-byte length field caps a
member at 4 GB.

### Codec selection
- **Guarantees** the selector chooses **per input**, not once at construction, and that the choice
  is recorded.
- Exhaustive selection is exact and costs the sum of every codec's encode time — and its memory
  high-water mark is the sum of **all** candidate outputs, not just the winner's. Heuristic
  selection costs one sampling pass and one encode, gets the obvious cases right, and loses on
  ambiguous inputs. Both are correct answers to different questions; neither is free.

### Read-only views
`codecs`, `report(data)`, `usage()`, `overall_ratio()`. `report` encodes the input under **every**
codec and returns the sizes — a diagnostic, not a cheap call.

### What is not offered
Everything takes and returns `bytes`. **There is no streaming**: compressing a file means holding
the file and its output in memory at the same time, and a real implementation grows a
reader/writer form of the interface plus a shared header across chunks.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```

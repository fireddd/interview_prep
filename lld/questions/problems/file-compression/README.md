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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `BitWriter` | Packs bits MSB-first into a bytearray and pads the final byte. |
| `BitReader` | Reads bits back, raising `CorruptArchiveError` past the end. |
| `Codec` | The interface: `encode(bytes) -> bytes`, `decode(bytes) -> bytes`, plus a stable `id`. |
| `HuffmanCodec` | Frequency table, canonical codes, length-prefixed self-describing blob. |
| `RunLengthCodec` | `(symbol, count)` pairs; wins on runs, doubles data without them. |
| `StoreCodec` | Identity codec — the floor that keeps the container from ever expanding a file. |
| `_Node` | Huffman tree node, carrying `min_symbol` as the deterministic tie-break key. |
| `build_frequency_table` | Bytes to counts, sorted so nothing downstream depends on insertion order. |
| `build_tree` | Two-smallest merge keyed on `(weight, min_symbol)`. |
| `code_lengths` | Depth per symbol, with the single-symbol case forced to one bit. |
| `canonical_codes` | Lengths to consecutive codes, sorted by `(length, symbol)`. |
| `shannon_entropy` | Zero-order entropy, the floor Huffman is measured against. |
| `Archive` | Immutable record of codec id, original size and payload, with `ratio`. |
| `CodecSelector` | Strategy for choosing a codec; `TryAllSelector` and `HeuristicSelector`. |
| `Compressor` | Container facade: compress, decompress, per-codec report, usage histogram. |
| `CodecError` | Base exception; `CorruptArchiveError`, `UnknownCodecError` and `CodeLengthOverflowError` specialise it. |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — Huffman that hands back the tree

Count frequencies, merge the two smallest nodes, walk the tree for a code per symbol, pack the
bits. `encode` returns the packed bytes and the tree; `decode` takes both.

**What breaks.** Write those bytes to a file and the tree stays in a variable that dies with the
process — the file is undecodable tomorrow. And the last byte is zero-padded, so a decoder walking
the tree until the bits run out emits one spurious symbol on most inputs.

### V2 — a self-describing blob

The header carries a u32 original length and one `(symbol, code length)` pair per symbol; canonical
coding rebuilds the identical table from lengths alone, so it is `2n + 5` bytes whatever the tree's
shape. Stopping on the count means the pad bits decode into nothing. Ties merge on
`(weight, min_symbol)`, making the archive a pure function of the input.

**What breaks.** Huffman is not always the answer. A million repeats of one byte costs a run-length
encoder about six bytes and Huffman about 125 KB. Feed it JPEG bytes, already near-random, and the
header alone makes the output *larger* than the input.

### V3 — several codecs behind one interface

`Codec` becomes the seam, with `StoreCodec` as the floor that keeps output from ever growing by
more than a constant, and a `CodecSelector` choosing per input — exhaustive or heuristic — rather
than once at construction.

**What breaks.** Selection is not decoding. An archive written a year ago by a three-codec build is
opened by today's two-codec build, whose selector reasons about the payload afresh, picks a
different codec, and returns plausible garbage. Nothing in the payload says what wrote it.

### V4 — the archive names its own codec

Shipped: `Archive` stores `codec_id` and `decompress` dispatches through `_by_id` on *that* id,
never on the current configuration. An unknown id raises `UnknownCodecError` rather than guessing,
and `BitReader` raises the moment it runs off the end.

**What it costs.** Truncation is detected; mutation is not. There is no checksum, and a flipped bit
inside a Huffman payload usually decodes into a different byte string of exactly the right length.
`TryAllSelector`'s memory high-water mark is every candidate output, not the winner's.
`CodeLengthOverflowError` asserts the one-byte length field rather than truncating it; the real
fix, a length-limited package-merge Huffman capped at 15 bits, is named and not built.

## Design patterns

**Strategy** is the spine, and it appears twice at two different levels. `Codec` is the algorithm
seam: `HuffmanCodec`, `RunLengthCodec` and `StoreCodec` are interchangeable, and the container's
compress/decompress path contains no `if codec is huffman` anywhere. `CodecSelector` is the policy
seam above it: `TryAllSelector` compresses with everything and keeps the smallest, while
`HeuristicSelector` looks at mean run length and entropy over a sample and guesses. The demo runs
the same corpus through both and reports where they disagree, which is the concrete statement of
what the second strategy costs you.

**Facade.** `Compressor` is the only class an application touches. It owns the codec registry,
delegates the choice to a selector, wraps the result in an `Archive`, and routes decompression by
the archive's recorded codec id rather than by its current configuration. That last point is the
whole reason the id is in the archive: the reader is usually a different, later, differently
configured process than the writer.

**Value object.** `Archive` is a frozen dataclass holding codec id, original size and payload, with
`ratio` and `saved_percent` derived rather than stored. An archive whose header drifts from its
payload is the one unrecoverable bug in this problem, so the type makes drift impossible.

**Null object,** loosely: `StoreCodec` is the identity codec. It exists so the selector always has
a well-defined answer and so the container can never expand a file — the two things a compression
system is most embarrassed by.

There is deliberately no Visitor and no Composite here. The tree is walked once, iteratively, in
`code_lengths`, and it is thrown away immediately afterwards because canonical coding means the
decoder never needs it.

## Key decisions and trade-offs

I chose canonical Huffman codes over serialising the tree. The naive header writes the tree
structure — one bit per node plus a byte per leaf, or worse, a pickled object — and its size
depends on the tree's shape. Canonical coding sorts symbols by `(length, symbol)` and hands out
consecutive integers, which means the code table is fully determined by the lengths, so the header
is exactly two bytes per distinct symbol: the symbol and its length. For a 256-symbol alphabet that
is 517 bytes flat, and it is also the representation that makes table-driven decoding possible,
because codes of equal length are numerically consecutive. The cost is one non-obvious function
that a reader has to be walked through; I would still take it every time, and every real format
(DEFLATE, JPEG) does.

I chose to break weight ties on the smallest symbol in the subtree rather than on insertion order
or a counter. A heap of `(weight, node)` either crashes when weights tie — because `_Node` is not
orderable — or, if you make it orderable, sorts by whatever field happens to come first, which
means the tree depends on dictionary ordering. A monotonic counter fixes the crash and gives
determinism only for a fixed insertion order. Keying on `(weight, min_symbol)` is total, because no
two live subtrees share a symbol, and it makes the tree a pure function of the frequency table:
the same input gives the same archive on any machine. That property is worth real money the first
time you want to deduplicate or verify archives by hash.

I chose a 4-byte length prefix over a pseudo-EOF symbol. Both solve the padding problem — the
final byte is zero-padded and those bits must not decode into a symbol. A pseudo-EOF costs one
extra symbol in the alphabet, which lengthens some real codes and adds a header entry; the length
prefix costs four fixed bytes and gives the decoder a hard stopping condition it does not have to
trust the stream for. Below a few hundred bytes the pseudo-EOF wins on size, which is why the demo
shows a 1-byte input encoding to 8 bytes. I would flip for a streaming codec, where you do not know
the length until you have finished writing it, and that is exactly why gzip puts its length in a
*trailer*.

I chose to keep run-length encoding even though it loses on most real inputs, and to keep
`StoreCodec` even though it does nothing. RLE is the second implementation that proves the `Codec`
interface is not shaped around Huffman, and its worst case — exactly two bytes out per byte in,
for data with no runs — is precisely the argument for having a container that chooses. `StoreCodec`
is the floor: without it a compressor can hand back something larger than it was given, which is
the one outcome users never forgive.

I chose to make selection a strategy rather than hard-coding "try them all". Exhaustive selection
is exact and costs the sum of every codec's encode time, which for three codecs is roughly three
times the CPU for a few percent of size. Real archivers expose this as a speed setting, and the
heuristic version here — mean run length for RLE, zero-order entropy for Huffman, otherwise store —
gets the obvious cases right and loses on ambiguous ones. Naming which inputs it gets wrong is more
useful than pretending the heuristic is free.

I chose to bound Huffman code lengths at 255 and raise rather than silently truncating the header
field. The bound is unreachable for any input that fits on a disk — you need Fibonacci-weighted
frequencies to build a 255-deep tree — but the header says one byte, and a format constraint that
is only true by accident is a bug waiting for a fuzzer. The production answer is length-limited
Huffman via package-merge, capped at 15 bits, which is what DEFLATE does and what makes fast
table-driven decoders possible.

## Concurrency and failure modes

There is almost no shared mutable state here, and the design says so rather than sprinkling locks.
`HuffmanCodec`, `RunLengthCodec` and `StoreCodec` hold no instance state at all — every intermediate
lives in a local — so any number of threads may call `encode` and `decode` concurrently on the same
instance. `BitWriter` and `BitReader` are per-call objects and are deliberately not thread-safe;
sharing one would be a bug in the caller. The only contended state in the whole file is the
`Compressor` usage histogram and byte counters, which get one small lock held for three increments.
Note where that lock is *not*: `compress` runs the encode outside it, because serialising the
expensive part in order to keep a counter accurate would be exactly backwards.

The failure modes are all about the boundary between a blob and its interpretation. A truncated
payload is caught because `BitReader.read_bit` raises at the end of the buffer instead of returning
zeros — the difference between an exception and a subtly wrong file. A blob whose declared length
disagrees with the decoded byte count is caught twice: `RunLengthCodec.decode` checks it, and
`Compressor.decompress` checks it again against the archive header, because those are two different
claims and either can be wrong. An archive naming a codec the container was not built with raises
`UnknownCodecError` rather than falling back to store, which would silently produce garbage.

What still breaks. There is no checksum, so a bit flip inside a Huffman payload usually decodes
into a different but structurally valid byte string of exactly the right length, and nothing here
will notice — that is what CRC32 in the gzip trailer is for, and it is the first thing I would add.
The 4-byte length caps a member at 4 GB. Nothing is streamed, so compressing a file means holding
it and its output in memory at once. And the container's `TryAllSelector` encodes the input once
per codec, so the memory high-water mark during selection is the sum of all candidate outputs
rather than just the winner's.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The final byte of a Huffman payload is padded with zeros, and those padding
> bits are a perfectly valid prefix of some symbol's code — so a decoder that reads until the
> buffer runs out emits one or two spurious bytes and reports success. The neighbouring case is a
> file of one repeated byte, where the tree has a single leaf at depth zero and the natural code
> length is *nothing at all*.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Huffman runs end to end: frequencies, tree, codes, and a decode that returns the original bytes
  for ordinary input.
- The archive carries whatever the decoder needs rather than relying on the encoder still being
  configured the same way.

### Senior — expected
- The tree is a deterministic function of the frequency table, with a total tie-break, so the same
  input produces the same archive on any machine — the property that makes archives hashable and
  deduplicable.
- Padding is solved explicitly, by a length field or a pseudo-EOF symbol, and the choice is
  defended rather than stumbled into.
- Codecs sit behind an interface with a second implementation that is genuinely different in
  shape, and a store codec as the floor, so the container can never expand a file.
- Decompression routes on the archive's recorded codec id, never on the container's current
  configuration.

### Staff — differentiators
- Chooses canonical codes over serialising the tree, and can explain that a header of one length
  byte per symbol is both smaller and what makes table-driven decoding possible.
- States that the round trip detects truncation but **not** mutation — a bit flip decodes into a
  valid string of the right length — and names CRC in a trailer as the first thing to add.
- Names the memory shape as a real constraint: nothing streams, and exhaustive selection holds
  every candidate's output at once rather than only the winner's.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing the tree in the header when canonical codes need only the lengths. It works, it is bigger,
and it makes the header size depend on the tree's shape rather than the alphabet's size.

Ignoring ties in the tree build. The code runs, the tests pass, and then two machines produce
different archives for the same input, or the same machine does after a Python upgrade changes
dictionary iteration. It is not a correctness bug — both trees are optimal — but it destroys
reproducibility, and reproducibility is what deduplication and archive verification depend on.

Forgetting that the last byte is padded. Zero-padding decodes as a real code unless the decoder is
told when to stop, so the archive needs either a length or a pseudo-EOF symbol. Getting this wrong
produces one or two extra bytes at the end of every decoded file, which is invisible in a print
statement and catastrophic in a binary.

Not handling the single-symbol input. The tree is one leaf at depth zero, so the code is zero bits
long, so encoding a million identical bytes produces nothing at all and the decoder hangs or
returns empty. The fix is one line — force the length to 1 — and the fact that it needs a line is
why this is the standard interview follow-up.

Not handling the empty input, which produces an empty frequency table, no tree, and a `max()` over
an empty sequence.

Concatenating Python strings of `"0"` and `"1"` and calling that the encoded output. It is eight
times larger than the input, so the compressor expands everything; bit packing is not an
optimisation here, it is the point.

Trusting run-length encoding to compress. Applied blindly it doubles the size of anything without
runs, which is most real data. RLE is a bet on structure, and something has to decide whether the
bet is on.

Assuming Huffman always beats not compressing. For 256 distinct symbols the header alone is 517
bytes, and for high-entropy data the codes average eight bits, so the output is strictly larger.
That is why the container has a store codec and a selector rather than a favourite.

Comparing ratios on one input. Every codec here wins on some input and loses badly on another;
the comparison table in the demo exists so that is visible rather than asserted.

## Follow-up questions

1. **How would you compress a 10 GB file that does not fit in memory?** Two passes: one to build
   the frequency table, one to encode, with the header written between them. Or chunk it into
   blocks with a header per block, which costs a little ratio and buys parallelism and random
   access. `Codec` grows `encode_stream(reader, writer)` and the byte-oriented methods become
   wrappers.
2. **Adaptive Huffman — why, and what does it cost?** The tree updates as symbols are seen, so
   there is no header and no first pass, which is what you want for a network stream. The costs are
   that encoder and decoder must stay in lockstep (a lost byte is unrecoverable) and that tree
   updates are per symbol rather than once per file.
3. **Where does Huffman lose, and to what?** It codes each symbol into a whole number of bits, so
   with a symbol at probability 0.9 it spends one bit where the entropy is 0.15 — arithmetic or
   range coding fixes exactly that. And it models symbols as independent, so it cannot exploit
   "the same 40 bytes appeared 200 lines ago", which is what LZ77 is for. DEFLATE is LZ77 followed
   by Huffman precisely because the two failures are complementary.
4. **How would you add LZ77 to this design?** As another `Codec` with its own `id`, no change
   anywhere else, which is the argument for the interface. Then make it composable — codec
   pipelines, where `Deflate = LZ77 |> Huffman` — which means `Codec` needs to be closed under
   composition, and that is a small class.
5. **How do you detect a corrupted archive?** A CRC32 of the original bytes in the header or
   trailer, verified after decode. Structural validation catches truncation but not bit flips,
   because a Huffman stream is dense: almost any bit pattern decodes into *something*.
6. **Why canonical codes specifically?** The header shrinks to one byte per symbol, and codes of
   the same length become consecutive integers, which lets the decoder use a small table of
   first-code-per-length instead of walking a tree bit by bit. That is a large constant-factor win
   on the hot path, and it is why every deployed format uses them.
7. **What if the code lengths exceed what the header can express?** Length-limited Huffman via the
   package-merge algorithm, capped at 15 bits like DEFLATE. It gives up a fraction of a percent of
   ratio in exchange for a bounded, table-decodable format. The code here raises instead, which is
   honest but is not a production answer.
8. **How would you parallelise compression?** Split into independent blocks, compress them on a
   pool, concatenate with a small index. Ratio drops slightly because each block pays its own
   header and cannot see the others' statistics; this is exactly the trade pigz and zstd's
   multithreaded mode make.
9. **Should the container ever compress twice — RLE then Huffman?** Often yes: RLE turns runs into
   short pair sequences and Huffman then codes the resulting skew. That is a pipeline codec, and
   the fact that it needs no change to `Compressor` is the test of whether the interface was drawn
   in the right place.

## Complexity

Let `n` be the input size in bytes and `k` the number of distinct symbols, so `k <= 256`.

Building the frequency table is O(n) time and O(k) space. Tree construction is O(k log k) — `k`
heap pushes and `k - 1` merges — and canonical assignment is O(k log k) for the sort. Since `k` is
bounded by 256, all of that is constant work in practice; the input-dependent cost is entirely in
the passes over the data.

`HuffmanCodec.encode` is O(n) table lookups plus O(total output bits) for the bit packing, so O(n)
overall with a constant of roughly one loop iteration per output bit. `decode` is O(output bits)
with one dictionary probe per bit consumed; a first-code-per-length table would cut that to one
probe per *symbol*, which is the standard optimisation and the reason canonical coding is worth
the trouble.

`RunLengthCodec` is O(n) both ways and O(1) auxiliary space. `StoreCodec` is O(n) for the copy.

`TryAllSelector` is the sum of every codec's encode cost — three passes here — and holds every
candidate output at once, so O(n) time with a constant of three and O(n) peak memory across
candidates. `HeuristicSelector` is O(sample) for the statistics plus one encode, which is the whole
reason it exists.

Space for Huffman is O(k) for the tables plus O(n) for the output, and critically not O(n) for any
intermediate structure — no list of per-symbol code strings, which is the naive implementation's
hidden 8x memory cost.

## Run it

```bash
python3 problems/file-compression/solution.py
```

The demo round-trips ten inputs through all three codecs — including the empty input, a single
byte, 2000 copies of one symbol, and data using all 256 byte values — then shows the canonical code
table for `abracadabra` and verifies pairwise that no code prefixes another and that codes of equal
length are consecutive. It measures Huffman against the zero-order entropy of English prose and
asserts the within-one-bit-per-symbol bound, shows that four equal-frequency symbols produce the
same tree regardless of how the frequency table was built, and prints a ratio table across the
whole corpus with the codec the container chose for each input. It finishes by decoding an archive
in a container that knows only Huffman, refusing one that knows neither, and raising on a truncated
payload and a malformed run-length body.

"""Extension 1 — an LZSS codec dropped into the existing `Codec` seam *(SDE-1)*.

What this adds: a third real algorithm, `LZSSCodec`, that exploits *repetition at a distance*
rather than symbol frequency. Huffman models one byte at a time and cannot see that a 50-byte JSON
record appears 25 times; RLE only sees repeats that are adjacent. LZSS emits a (distance, length)
back-reference for anything it has already written, so it is the codec that wins on structured
text, and it wins there by a lot.

Blob layout — byte aligned, so no `BitWriter` is needed at all:

    u32  original length in bytes
    ...  groups of: u8 flag byte, then 8 tokens, MSB-first
         flag bit 0 -> u8 literal
         flag bit 1 -> u16 match: 12 bits of (distance - 1), 4 bits of (length - 3)

A match token costs 2 bytes and covers 3..18 input bytes, so the minimum match length is 3: at 2
bytes a match must beat the literals it replaces, and two literals cost 2 bytes plus 2 flag bits.
The 12-bit distance field fixes the window at 4096 bytes, which is also the memory the decoder
needs — it only ever looks back into what it has already produced.

Client-contract delta: **none.** `LZSSCodec` implements `encode`/`decode` and carries an `id`, and
that is the whole integration: `Compressor([...])` takes it in its codec tuple, `TryAllSelector`
compares it like any other, `Archive` records `"lzss"`, and a container that has never heard of
LZSS raises `UnknownCodecError` exactly as the contract already promises. Nothing in solution.py
changes. `HeuristicSelector` keeps its three hard-coded rules and will simply never pick LZSS —
that is a selector-policy gap, demonstrated below, not a codec problem.
"""

from __future__ import annotations

from solution import (
    Archive,
    Codec,
    Compressor,
    CorruptArchiveError,
    HeuristicSelector,
    HuffmanCodec,
    RunLengthCodec,
    StoreCodec,
    TryAllSelector,
    UnknownCodecError,
)

WINDOW = 4096          # 12-bit distance field
MIN_MATCH = 3          # below this a 2-byte match token does not pay for itself
MAX_MATCH = 18         # 4-bit length field, biased by MIN_MATCH
MAX_CHAIN = 64         # candidates examined per position; bounded work, still deterministic


class LZSSCodec(Codec):
    """Sliding-window match coding: literals and (distance, length) back-references.

    The encoder is greedy — take the longest match at each position and move on. Greedy is not
    optimal (a "lazy" encoder checks whether taking a literal now buys a longer match next
    position, which is what DEFLATE does) but it is one pass, and the format does not care: the
    decoder is identical either way. That asymmetry is the point of LZSS. Every choice the encoder
    makes is a choice about *size*, never about *correctness*, so encoder and decoder can evolve on
    completely different schedules.
    """

    id = "lzss"

    def encode(self, data: bytes) -> bytes:
        out = bytearray(len(data).to_bytes(4, "big"))
        # Hash chain: the last few positions where each 3-byte prefix was seen, newest last.
        chains: dict[bytes, list[int]] = {}
        flags = 0
        flag_bits = 0
        group = bytearray()
        size = len(data)
        index = 0

        def flush() -> None:
            nonlocal flags, flag_bits
            if flag_bits:
                out.append(flags << (8 - flag_bits))
                out.extend(group)
                group.clear()
                flags = 0
                flag_bits = 0

        while index < size:
            best_distance = 0
            best_length = 0
            if index + MIN_MATCH <= size:
                key = data[index:index + MIN_MATCH]
                candidates = chains.get(key)
                if candidates:
                    limit = index - WINDOW
                    # Newest first: among equal-length matches the nearest wins, which keeps the
                    # distance field small and matches what every real LZ encoder does.
                    for candidate in reversed(candidates[-MAX_CHAIN:]):
                        if candidate < limit:
                            break
                        length = 0
                        cap = min(MAX_MATCH, size - index)
                        while (length < cap
                               and data[candidate + length] == data[index + length]):
                            length += 1
                        if length > best_length:
                            best_length, best_distance = length, index - candidate
                            if best_length == MAX_MATCH:
                                break

            if best_length >= MIN_MATCH:
                token_length = best_length
                flags = (flags << 1) | 1
                packed = ((best_distance - 1) << 4) | (token_length - MIN_MATCH)
                group.append((packed >> 8) & 0xFF)
                group.append(packed & 0xFF)
            else:
                token_length = 1
                flags = flags << 1
                group.append(data[index])
            flag_bits += 1
            if flag_bits == 8:
                flush()

            # Index every position the token covered, including those inside a match, or the next
            # match cannot start mid-phrase and the ratio collapses on nested repeats.
            for offset in range(token_length):
                position = index + offset
                if position + MIN_MATCH <= size:
                    bucket = chains.setdefault(data[position:position + MIN_MATCH], [])
                    bucket.append(position)
                    if len(bucket) > MAX_CHAIN:
                        del bucket[:-MAX_CHAIN]
            index += token_length

        flush()
        return bytes(out)

    def decode(self, blob: bytes) -> bytes:
        if len(blob) < 4:
            raise CorruptArchiveError("archive too short to hold a header")
        expected = int.from_bytes(blob[:4], "big")
        position = 4
        out = bytearray()
        while len(out) < expected:
            if position >= len(blob):
                raise CorruptArchiveError("token stream exhausted before the declared length")
            flags = blob[position]
            position += 1
            for bit in range(8):
                if len(out) >= expected:
                    break
                if flags & (0x80 >> bit):
                    if position + 2 > len(blob):
                        raise CorruptArchiveError("truncated match token")
                    packed = (blob[position] << 8) | blob[position + 1]
                    position += 2
                    distance = (packed >> 4) + 1
                    length = (packed & 0x0F) + MIN_MATCH
                    if distance > len(out):
                        raise CorruptArchiveError(
                            f"match distance {distance} points before the start of the output")
                    start = len(out) - distance
                    # Byte-at-a-time on purpose: a distance shorter than the length is legal and
                    # is how LZSS expresses a run — the copy reads bytes it just wrote.
                    for step in range(length):
                        out.append(out[start + step])
                    if len(out) > expected:
                        raise CorruptArchiveError("match overruns the declared length")
                else:
                    if position >= len(blob):
                        raise CorruptArchiveError("truncated literal token")
                    out.append(blob[position])
                    position += 1
        return bytes(out)

    # -- diagnostics, not part of the codec contract ------------------------
    def token_counts(self, data: bytes) -> tuple[int, int]:
        """(literals, matches) for a given input — how the ratio was actually earned."""
        blob = self.encode(data)
        literals = matches = 0
        position = 4
        produced = 0
        expected = int.from_bytes(blob[:4], "big")
        while produced < expected:
            flags = blob[position]
            position += 1
            for bit in range(8):
                if produced >= expected:
                    break
                if flags & (0x80 >> bit):
                    packed = (blob[position] << 8) | blob[position + 1]
                    position += 2
                    produced += (packed & 0x0F) + MIN_MATCH
                    matches += 1
                else:
                    position += 1
                    produced += 1
                    literals += 1
        return literals, matches


def corpus() -> list[tuple[str, bytes]]:
    """Inputs chosen to separate the three modelling assumptions: adjacency, frequency, distance."""
    record = b'{"id":1,"name":"widget","tags":["a","b"],"ok":true}'
    return [
        ("empty", b""),
        ("one byte", b"Z"),
        ("two bytes", b"ab"),
        ("single symbol x2000", b"y" * 2000),
        ("alternating ababab...", b"ab" * 500),
        ("english prose", b"the quick brown fox jumps over the lazy dog. " * 40),
        ("json records x25", record * 25),
        ("all 256 bytes once", bytes(range(256))),
        ("nested repeat", (b"abcabcabc" * 10) + (b"xyz" * 30)),
        ("near-window repeat", bytes(range(256)) * 8 + b"tail"),
    ]


def main() -> None:
    lzss, huff, rle, store = LZSSCodec(), HuffmanCodec(), RunLengthCodec(), StoreCodec()

    # --- 1. the contract the seam demands, on every input ------------------
    inputs = corpus()
    for label, data in inputs:
        assert lzss.decode(lzss.encode(data)) == data, f"lzss broke on {label!r}"
    print(f"round trip: decode(encode(x)) == x on {len(inputs)} inputs, "
          f"including empty, 2 bytes (too short for any match) and 2000 identical bytes")

    # --- 2. the format's edges, spelled out with real numbers --------------
    assert lzss.encode(b"") == b"\x00\x00\x00\x00", lzss.encode(b"")
    assert lzss.encode(b"ab") == b"\x00\x00\x00\x02\x00ab", lzss.encode(b"ab")
    #                             ^ length      ^ flag byte: two literals, six unused bits
    assert lzss.decode(b"\x00\x00\x00\x02\x00ab") == b"ab"
    run = b"y" * 2000
    literals, matches = lzss.token_counts(run)
    assert (literals, matches) == (2, 111), (literals, matches)
    # One literal 'y' to seed the window, 111 max-length matches of 18 at distance 1, and a final
    # literal for the byte that does not reach MIN_MATCH.
    assert 1 + 111 * MAX_MATCH + 1 == 2000
    # 4 header + 15 flag bytes (113 tokens) + 2 literal bytes + 111 two-byte matches.
    assert len(lzss.encode(run)) == 4 + 15 + 2 + 111 * 2, len(lzss.encode(run))
    print(f"self-referential matches: 2000 identical bytes become {literals} literals + {matches} "
          f"matches at distance 1 ({len(lzss.encode(run))} bytes) — beating Huffman's "
          f"{len(huff.encode(run))} but losing to RLE's {len(rle.encode(run))}, because a 4-bit "
          f"length field cannot say 'two thousand'")

    # --- 3. where LZSS beats a zero-order model ----------------------------
    json_data = dict(inputs)["json records x25"]
    sizes = {"raw": len(store.encode(json_data)), "rle": len(rle.encode(json_data)),
             "huff": len(huff.encode(json_data)), "lzss": len(lzss.encode(json_data))}
    assert sizes["lzss"] < sizes["huff"] < sizes["raw"] < sizes["rle"], sizes
    assert sizes["raw"] == 51 * 25, sizes                # 25 copies of a 51-byte record
    assert sizes["rle"] == 4 + 2 * 1275, sizes           # no two adjacent bytes are equal at all
    json_literals, json_matches = lzss.token_counts(json_data)
    # Format identity: u32 header + one flag byte per 8 tokens + 1 byte per literal + 2 per match.
    derived = 4 + -(-(json_literals + json_matches) // 8) + json_literals + 2 * json_matches
    assert sizes["lzss"] == derived == 205, (sizes, derived, json_literals, json_matches)
    assert sizes["lzss"] < sizes["huff"] // 3, sizes
    print(f"json records x25: raw {sizes['raw']}, rle {sizes['rle']}, huff {sizes['huff']}, "
          f"lzss {sizes['lzss']} ({json_literals} literals + {json_matches} matches) — the 51-byte "
          f"record repeats, which only LZSS can see")

    # --- 4. and where it loses --------------------------------------------
    unique = dict(inputs)["all 256 bytes once"]
    assert len(lzss.encode(unique)) == 4 + 256 + 32, len(lzss.encode(unique))
    assert lzss.token_counts(unique) == (256, 0), lzss.token_counts(unique)
    print(f"no repeats at all: 256 distinct bytes cost {len(lzss.encode(unique))} bytes — 256 "
          f"literals plus 32 flag bytes, a 12.5% overhead, which is why `store` still exists")

    # --- 5. the drop-in: the container needs no changes --------------------
    container = Compressor([store, rle, huff, lzss], TryAllSelector())
    chosen: dict[str, str] = {}
    print(f"{'input':<24}{'bytes':>7}{'raw':>7}{'rle':>7}{'huff':>7}{'lzss':>7}   "
          f"{'chosen':<6}{'saved':>7}")
    for label, data in inputs:
        report = container.report(data)
        archive = container.compress(data)
        chosen[label] = archive.codec_id
        assert container.decompress(archive) == data, label
        print(f"{label:<24}{len(data):>7}{report['raw']:>7}{report['rle']:>7}"
              f"{report['huff']:>7}{report['lzss']:>7}   "
              f"{archive.codec_id:<6}{archive.saved_percent:>6.1f}%")
    assert chosen["json records x25"] == "lzss", chosen
    assert chosen["english prose"] == "lzss", chosen
    assert chosen["single symbol x2000"] == "rle", chosen
    assert chosen["all 256 bytes once"] == "raw", chosen
    usage = container.usage()
    assert usage == {"raw": 4, "rle": 1, "lzss": 5}, usage
    print(f"selection: {usage} — LZSS takes the prose and the records off Huffman, RLE keeps the "
          f"one input its 8-bit counter beats a 4-bit one on, and store holds the floor")

    # --- 6. the codec is portable, as the Codec contract requires ----------
    json_archive = container.compress(json_data)
    assert json_archive.codec_id == "lzss"
    reader_side = Compressor([LZSSCodec()], HeuristicSelector())
    assert reader_side.decompress(json_archive) == json_data
    try:
        Compressor([StoreCodec(), HuffmanCodec()]).decompress(json_archive)
        raise AssertionError("a container without lzss must not decode an lzss archive")
    except UnknownCodecError as exc:
        assert "'lzss'" in str(exc), exc
        print("portability: an 'lzss' archive decodes in a container that knows only LZSS, and a "
              f"container without it says so — {exc}")

    # --- 7. corruption stays loud -----------------------------------------
    truncated = Archive("lzss", json_archive.original_size, json_archive.payload[:12])
    try:
        container.decompress(truncated)
        raise AssertionError("a truncated lzss payload must raise")
    except CorruptArchiveError as exc:
        assert "exhausted" in str(exc) or "truncated" in str(exc), exc
        print(f"corruption: a truncated payload raises rather than returning a short string "
              f"— {exc}")
    try:
        lzss.decode(b"\x00\x00\x00\x08\x80\x00\x05")  # match at distance 1 with nothing behind it
        raise AssertionError("a match pointing before the output start must raise")
    except CorruptArchiveError as exc:
        assert "points before the start" in str(exc), exc
        print(f"  and a back-reference with nothing behind it is rejected, not wrapped "
              f"around — {exc}")

    # --- 8. the seam the extension does NOT fill --------------------------
    fast = Compressor([store, rle, huff, lzss], HeuristicSelector())
    fast_choices = {label: fast.compress(data).codec_id for label, data in inputs}
    assert fast_choices["json records x25"] == "huff", fast_choices
    assert all(choice != "lzss" for choice in fast_choices.values()), fast_choices
    agree = sum(fast_choices[label] == chosen[label] for label, _ in inputs)
    print(f"heuristic selector never picks LZSS ({agree}/{len(inputs)} agreement with exhaustive): "
          f"its rules name three codec ids, so adding a codec behind the Codec seam does not add "
          f"it behind the CodecSelector seam. Both are pluggable; only one was plugged.")

    print("extension 1 ok")


if __name__ == "__main__":
    main()

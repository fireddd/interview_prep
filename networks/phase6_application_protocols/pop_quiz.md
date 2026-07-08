# Pop Quiz — Computer Networks, Phase 6: Application Protocols

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech dns`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## DNS — `day_40_dns.py`
1. Describe the DNS hierarchy and how zone delegation works.
2. Recursive vs iterative resolution — who does the work in each?
3. Name the common record types. Why do HFT firms avoid CNAME?
4. What's in the 12-byte DNS header, and what does the TC bit trigger?
5. What's the max UDP DNS response size without EDNS0, and what does EDNS0 do?
6. How do caching and TTL work, and where does the TTL for negative caching come from?
7. Why does DNS use UDP by default, and when must it fall back to TCP?
8. How do HFT firms handle DNS in production?
9. What does DNSSEC provide — and what does it NOT provide?

## HTTP/1.1 & HTTP/2 — `day_41_http.py`
1. What's the per-request cost of HTTP/1.0, and what did HTTP/1.1 add?
2. What is head-of-line blocking in HTTP/1.1 pipelining, and why did pipelining fail in practice?
3. What is HTTP/2 multiplexing, and what does its 9-byte frame header contain?
4. What is HPACK, its three techniques, and its typical compression ratio?
5. HTTP/1.1 Keep-Alive vs HTTP/2 — what's the real difference?
6. Where is HTTP used in HFT infrastructure, and why not for trading itself?
7. Why is status code 429 critical for HFT?
8. What is chunked transfer encoding, and does HTTP/2 use it?

## QUIC & HTTP/3 — `day_42_quic.py`
1. What three problems with TCP+TLS does QUIC solve?
2. What is QUIC built from, and how many handshake RTTs for a new vs resumed connection?
3. How does QUIC achieve 0-RTT, and why is 0-RTT data unsafe for order submission?
4. How does connection migration work via Connection IDs, and why is it the most compelling QUIC feature for HFT?
5. Explain how QUIC eliminates head-of-line blocking.
6. Why are QUIC packet numbers strictly increasing and never reused?
7. What is HTTP/3?
8. Would you use QUIC for direct exchange connectivity today, and what's the biggest obstacle?

## WebSockets — `day_43_websockets.py`
1. Why did WebSocket emerge over HTTP polling, and why not just use raw TCP from the browser?
2. Walk the upgrade handshake (101, Sec-WebSocket-Key/Accept). Is it a security mechanism?
3. What's the WebSocket frame overhead vs HTTP, and why must the client mask frames?
4. What are the control frames, and why are ping/pong heartbeats better than TCP keepalive?
5. WebSocket has no flow control of its own — how do you handle backpressure in an HFT client?
6. What is permessage-deflate, and what's the trade-off in HFT?
7. Who uses WebSocket vs proprietary binary protocols, and what's the latency difference?
8. When is fragmentation relevant in HFT WebSocket use?

## FIX Protocol — `day_44_fix_protocol.py`
1. Describe the FIX message structure and the three mandatory header tags.
2. Why is FIX text-based, and why is that a liability for HFT?
3. How does FIX handle message loss and ordering?
4. How is the FIX checksum (tag 10) calculated?
5. Distinguish session-layer from application-layer messages, with examples.
6. What is FAST encoding, and why do most HFT firms avoid it for market data?
7. How much slower is FIX parsing than binary parsing, and why?

## ITCH & OUCH — `day_45_itch_ouch.py`
1. What is ITCH and what are its key properties?
2. What is OUCH, and how does it differ from ITCH in direction and purpose?
3. What is SoupBinTCP and what problem does it solve?
4. What is MoldUDP64, and how does gap detection work?
5. Why does NASDAQ use separate protocols (ITCH + OUCH) instead of one bidirectional one?
6. How much faster is ITCH parsing than FIX, and why?
7. Why is fixed-point pricing used instead of floating point?
8. How does an ITCH consumer build a limit order book?

## Binary Serialization (SBE & FlatBuffers) — `day_46_sbe_flatbuffers.py`
1. Why do HFT systems prefer binary encoding over JSON or FIX — name the three costs of text formats.
2. What does "zero-copy" mean in serialization?
3. What is SBE, what's in its message header, and how does it handle schema evolution?
4. What is a FlatBuffers vtable, why is it needed, and how does it compare to SBE?
5. Why is Protocol Buffers NOT zero-copy, and how does varint encoding work?
6. Give the rough encode+decode latency of JSON vs FIX vs Protobuf vs SBE.
7. Who uses SBE in production?

## Protocol Design — `day_47_protocol_design.py`
1. Name the three framing strategies. Why does length-prefix win in HFT?
2. You're designing an internal protocol between two x86 Linux boxes — what endianness, and why?
3. Why does byte alignment matter, and what's the rule?
4. How do you version a protocol for both backward and forward compatibility?
5. Why is idempotency critical for order entry, and how do you achieve it?
6. Why implement application-level heartbeats instead of relying on TCP keepalive?
7. Name the main message patterns and how HFT uses each.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## DNS
1. Three delegation levels: root (`.`) → TLD (`.com`, `.org`, …) → authoritative servers for a domain. Each zone is authoritative for its own records and holds NS records pointing to the servers for delegated sub-zones (root delegates `.com` to Verisign, `.com` delegates `example.com` to its nameservers, etc.).
2. Recursive: the client sends ONE query to its local resolver, which does all the iterative work (walking root → TLD → authoritative) and returns the final answer. Iterative: each server either answers (if authoritative) or returns a referral to the next server, and the querier follows the chain itself. Stub resolvers use recursive; authoritative servers respond iteratively.
3. A (IPv4), AAAA (IPv6), CNAME (alias), MX (mail), NS (nameserver), SOA (zone metadata + negative-cache TTL), TXT (arbitrary text/SPF/DKIM), SRV (service location), PTR (reverse). Avoid CNAME because each CNAME hop forces a second lookup (another round-trip), multiplying resolution latency — and a CNAME can't coexist with other records at a zone apex.
4. 12 bytes: ID (transaction ID to match query↔response), flags (QR, OPCODE, AA, TC, RD, RA, Z, RCODE), and four counts (QDCOUNT, ANCOUNT, NSCOUNT, ARCOUNT). The TC (truncation) bit means the UDP response exceeded the limit, so the client must retry over TCP.
5. 512 bytes (RFC 1035) without EDNS0 — beyond that the TC bit is set and the client retries via TCP. EDNS0 (RFC 6891) adds an OPT pseudo-record in the additional section that advertises a larger UDP payload (typically 4096 bytes) and carries the DNSSEC DO bit, avoiding costly TCP fallback.
6. Every record has a TTL in seconds; a resolver caches the answer and serves it until the TTL expires, then re-resolves. Negative caching (RFC 2308) caches NXDOMAIN/NODATA results so non-existent names don't hammer authoritative servers — the negative-cache TTL comes from the SOA record's MINIMUM field.
7. UDP is connectionless — a query/response is a single round-trip (~1 RTT) with no handshake, whereas TCP adds a minimum of ~2 extra RTTs. DNS must use TCP when: the response is truncated (TC bit), for zone transfers (AXFR/IXFR), when the response exceeds the EDNS0 advertised size, or when policy mandates it.
8. Resolve everything at startup and hardcode critical IPs in config or `/etc/hosts` (exchange gateways). Run local resolvers (Unbound) with prefetching (re-query at ~90% TTL) and serve-stale to keep the cache warm. Restrict DNS to non-latency-critical paths (monitoring, CI/CD), and keep connection pools alive so DNS never touches the hot trading path.
9. DNSSEC provides authentication and integrity via a chain of trust (RRSIG signatures, DNSKEY public keys, DS records in the parent, NSEC/NSEC3 for authenticated denial). It does NOT provide encryption — that's DNS-over-TLS / DNS-over-HTTPS. It also adds latency (larger responses, crypto validation), so HFT hot paths avoid it.

## HTTP/1.1 & HTTP/2
1. HTTP/1.0 opens a new TCP connection per request — ~2 RTTs each (handshake + request/response), 20 RTTs for 10 resources. HTTP/1.1 added persistent (Keep-Alive) connections, pipelining, the mandatory Host header (virtual hosting), chunked transfer encoding, content negotiation, and cache control (ETag/If-Modified-Since).
2. Even with pipelining, HTTP/1.1 responses must return in request order — so a slow first response blocks all the fast ones queued behind it. That's why pipelining failed in practice; browsers instead open 6–8 parallel TCP connections.
3. HTTP/2 interleaves multiple request/response streams over a single TCP connection; each stream has a unique ID and frames from different streams arrive in any order, eliminating application-layer HOL blocking. Its 9-byte frame header carries a 24-bit length, 8-bit type, 8-bit flags, and a 31-bit stream identifier.
4. HPACK (RFC 7541) compresses HTTP/2 headers three ways: a 61-entry static table of common headers, a per-connection dynamic table that learns new headers (indexed from 62), and Huffman coding of literal strings. Typical compression is 85–95% on API traffic (e.g., ~120 bytes → ~12 bytes on a repeat request).
5. Keep-Alive reuses the TCP connection but still processes requests sequentially (or with in-order pipelining). HTTP/2 achieves true parallelism via multiplexed streams — multiple requests and responses fly concurrently on one connection with no ordering constraint between streams.
6. Non-latency-critical paths: risk/PnL dashboards, order-management admin UIs, config/deployment APIs, monitoring (Prometheus metrics), and post-trade reporting. Not for trading itself because HTTP adds text parsing, header processing, and a synchronous request/response model — trading needs sub-microsecond async messaging via custom binary protocols (ITCH, OUCH, FIX/FAST) over raw TCP/UDP.
7. 429 (Too Many Requests) is the exchange rate-limit signal. Trading systems must handle it gracefully — read the Retry-After header, back off, and ideally pre-throttle to ~80% of the limit — rather than breaching limits and getting throttled or disconnected.
8. Chunked transfer encoding lets the server start sending a response body before knowing its total length: the body is sent in size-prefixed chunks terminated by a zero-length chunk — essential for streaming (log tailing, large reports). HTTP/2 does NOT use it; DATA frames stream natively via the END_STREAM flag.

## QUIC & HTTP/3
1. (1) Handshake latency — TCP (1 RTT) + TLS 1.3 (1 RTT) = 2 RTTs before any data. (2) Head-of-line blocking — TCP's in-order byte-stream stalls all multiplexed streams when one packet is lost. (3) Ossification — middleboxes inspect/mangle TCP options, blocking protocol evolution; QUIC encrypts nearly everything.
2. QUIC = UDP + TLS 1.3 (fused in, not layered) + multiplexed streams, running in userspace. New connection: 1 RTT. Resumed connection: 0 RTT. (vs TCP+TLS 2 RTTs new, 1 RTT resumed.)
3. On reconnect the client caches a Pre-Shared Key and transport params from the prior session, encrypts early data with the PSK, and sends it alongside the ClientHello so the server can process it immediately. It's unsafe for orders because 0-RTT data is replayable — an attacker could resend "BUY 1000 AAPL" and cause a duplicate order; it's also not forward-secret. Safe only for idempotent operations (market-data subscribe, heartbeat, read-only queries).
4. TCP connections are identified by the 4-tuple, so any IP/port change (NAT rebind, NIC failover) kills them. QUIC uses Connection IDs independent of IP/port, so a path change keeps the same CID and the connection survives — the server just validates the new path with PATH_CHALLENGE/PATH_RESPONSE. It's the most compelling HFT feature because firms run redundant network paths and QUIC migrates on failover without re-handshaking, re-authenticating, or re-subscribing — cutting failover from seconds to near-zero.
5. QUIC gives each stream its own independent byte-stream ordering and sequence space, so a lost packet blocks only the stream(s) whose data it carried; other streams keep delivering. In TCP a single lost segment blocks ALL data behind it regardless of which stream it belongs to. Concretely, a lost market-data packet won't stall order acks or heartbeats on the same connection.
6. Because TCP reuses the same sequence number for a retransmission, creating "retransmission ambiguity" — an ACK could be for the original or the retransmit, muddying RTT/loss estimates. QUIC gives each transmission (including retransmits) a new, monotonically increasing packet number, so an ACK unambiguously identifies which packet arrived — enabling precise RTT measurement and faster loss detection.
7. HTTP/3 (RFC 9114) is HTTP semantics mapped onto QUIC streams: each request/response pair gets its own bidirectional stream, header compression uses QPACK over dedicated unidirectional streams, and it inherits QUIC's 0-RTT, migration, and no-HOL-blocking.
8. Not for direct exchange connectivity today — exchanges offer TCP-based FIX/OUCH/ITCH and kernel bypass (DPDK, ef_vi) already minimizes TCP overhead. QUIC is viable for inter-datacenter links, REST broker APIs, and DR scenarios. The biggest obstacle is operational: UDP is often blocked by enterprise firewalls; technically, QUIC's userspace processing adds overhead vs kernel-bypass TCP.

## WebSockets
1. HTTP is request-response, so real-time data forces wasteful polling (repeated ~800-byte headers, latency = polling interval, server load). WebSocket gives a single full-duplex TCP connection with 2–14 byte framing. Browsers can't open raw TCP for security (same-origin policy), so WebSocket piggybacks on HTTP (port 80/443) to traverse firewalls/proxies, then upgrades — and gets TLS for free via `wss://`.
2. The client sends a normal HTTP GET with `Upgrade: websocket`, `Connection: Upgrade`, a random base64 `Sec-WebSocket-Key`, and version 13. The server replies `101 Switching Protocols` with `Sec-WebSocket-Accept` = base64(SHA-1(key + magic GUID `258EAFA5-…`)). It is NOT security — it only proves the server understands WebSocket (not a confused HTTP proxy); real security comes from TLS.
3. WebSocket framing is 2–14 bytes vs ~800 bytes of HTTP headers per message (at 100K msg/s that's ~0.6 MB/s vs ~80 MB/s of overhead). The client MUST mask frames (XOR each payload byte with a 4-byte key) to prevent cache-poisoning attacks on intermediary proxies — the XOR has no security value, it just makes the byte stream unpredictable to confused proxies. Server frames are unmasked (the attack vector is client→proxy only).
4. Ping (0x9), Pong (0xA), and Close (0x8). The receiver of a Ping MUST reply with a Pong echoing the payload. Application-level ping/pong detects dead connections far faster than TCP keepalive, which defaults to ~2 hours; HFT systems ping every 5–10 s and track pong-latency histograms to spot network degradation. Control frames can be injected between data fragments and must be ≤125 bytes, unfragmented.
5. WebSocket relies entirely on TCP flow control (when the receive window fills, `send()` blocks or returns EAGAIN). For HFT: use conflation — keep a latest-price map per symbol and overwrite, so the strategy always reads current prices even if it skips intermediate ticks; or bounded ring buffers. For sequential L2 order-book updates you CANNOT conflate — you must process in order or request a snapshot reset.
6. permessage-deflate (RFC 7692) compresses payloads with DEFLATE (60–80% savings on JSON, RSV1 bit set on compressed frames). The trade-off is 5–50 µs of CPU per message — most latency-sensitive HFT systems disable it, spending those cycles on trading logic. Bandwidth is cheap; latency isn't.
7. Every major crypto exchange (Binance, Coinbase, Kraken) uses WebSocket for real-time market data and order updates; traditional exchanges (CME, NYSE) use proprietary binary protocols (ITCH, FAST) for lowest latency. WebSocket adds ~1–10 ms vs sub-millisecond for colocated raw TCP, but is the standard for crypto/retail API access.
8. Rare, because HFT messages are small. But an initial full L2 order-book snapshot (e.g., Binance depth stream, 100 KB+) can arrive fragmented across frames — your parser must reassemble it correctly or you miss the initial book state.

## FIX Protocol
1. FIX is text, using `tag=value` pairs separated by SOH (ASCII 0x01). Three mandatory header tags in order: tag 8 BeginString (e.g., FIX.4.2), tag 9 BodyLength (bytes from tag 35 to the delimiter before tag 10), and the trailer tag 10 CheckSum (3-digit zero-padded).
2. It was designed in 1992 when human readability/debuggability mattered — you could telnet in and read messages. For HFT it's a liability: parsing "44=150.25" as text and converting to a double is far slower than reading 8 bytes directly, and delimiter scanning adds overhead. This is what motivated binary protocols (ITCH, OUCH, SBE).
3. Every message carries a MsgSeqNum (tag 34); both sides track expected sequence numbers. On a detected gap, the receiver sends a ResendRequest (35=2) for the range, and the sender either retransmits or sends a SequenceReset (35=4) with GapFillFlag — giving exactly-once, ordered application-layer delivery independent of TCP.
4. Sum all bytes (including SOH delimiters) from the start of tag 8 up to and including the SOH before tag 10, take it mod 256, and format as a 3-digit zero-padded string (e.g., byte sum 384 → 384 % 256 = 128 → "128"). It's an error check, not a cryptographic hash.
5. Session messages manage the connection: Logon (A), Heartbeat (0), Logout (5), TestRequest (1), ResendRequest (2), SequenceReset (4). Application messages carry business content: NewOrderSingle (D), ExecutionReport (8), OrderCancelRequest (F), OrderCancelReject (9), OrderCancelReplace (G). FIX 5.0/FIXT separated these into independently versioned transport and application layers.
6. FAST (FIX Adapted for STreaming) compresses FIX market data with a presence-map bitmap, delta encoding (send only changes), stop-bit variable-length integers, and templates — cutting bandwidth 50–90%. Most HFT firms avoid it for market data because encode/decode adds latency; they prefer raw binary feeds (ITCH) where every nanosecond of processing counts.
7. FIX parsing is ~2–5 µs per message (SOH scanning ~200 ns, tag `atoi` ~50 ns × ~15 tags, value `atof` ~100 ns per numeric field). A binary protocol (ITCH/SBE) reads fields at known offsets in ~10–50 ns — roughly 50–100× faster. Firms often use FIX for order entry (network-bound anyway) but binary feeds for market data.

## ITCH & OUCH
1. ITCH is NASDAQ's TotalView-ITCH market-data feed: pure binary, one-way broadcast (exchange → participants), full depth of book. Every message starts with a 1-byte type; fields are fixed-length, packed, big-endian, with no delimiters or tag-value pairs and no request/response. Delivered via MoldUDP64 multicast (or SoupBinTCP for TCP replay).
2. OUCH is NASDAQ's order-entry protocol — bidirectional (participant ↔ exchange): the participant sends Enter/Replace/Cancel orders and the exchange returns Accepted/Executed/Canceled/Rejected. Same fixed-field binary philosophy as ITCH, but it rides on SoupBinTCP over TCP instead of one-way multicast.
3. SoupBinTCP is the session/framing layer carrying OUCH (and ITCH replay) over TCP. It solves TCP's stream-boundary problem with a 2-byte big-endian length prefix (+ 1-byte packet type), so the receiver reads the length, then exactly that many bytes — zero scanning. It also adds login, heartbeat, and sequencing.
4. MoldUDP64 delivers ITCH over UDP multicast, adding sequencing on top of raw UDP: each packet has a session ID, the sequence number of its first message, a message count, and length-prefixed messages. Gap detection: if the received sequence number doesn't match the expected one, messages were lost and the receiver requests retransmission from a TCP rewind/recovery service.
5. Separation of concerns matching the transport: market data is one-to-many (optimized for UDP multicast via MoldUDP64) while order entry is one-to-one (optimized for reliable TCP via SoupBinTCP). It also means market-data consumers who don't trade never establish a TCP session.
6. ITCH parses in ~20 ns vs FIX's ~200–500 ns — roughly 5–20× faster. The gains come from direct fixed-offset field access (no delimiter scanning) and integer/fixed-point fields (no `atoi`/`atof` string conversion). ITCH messages are also much smaller (19–50 bytes vs 100–500+).
7. IEEE 754 float can't exactly represent many decimals (0.1 → 0.10000…01), which is unacceptable for prices. ITCH uses 4-decimal fixed-point integers (e.g., $150.2500 stored as 1502500): exact, faster to compare than float, and trivial to unpack from binary.
8. Process messages in strict sequence: 'A'/'F' (Add Order) inserts an order at a price level, 'E'/'C' (Execute) reduces shares, 'X' (Cancel) reduces shares, 'D' (Delete) removes the order, 'U' (Replace) is delete + add. Any sequence gap invalidates the book until recovered.

## Binary Serialization (SBE & FlatBuffers)
1. (1) Parsing overhead — JSON tokenizes/allocates, FIX scans delimiters and converts strings; binary reads directly at a known offset. (2) Size overhead — "12345" is 5 ASCII bytes vs a 4-byte uint32; tags/braces/quotes waste bandwidth. (3) Allocation overhead — JSON/FIX malloc strings and parse trees; binary reads in place. In HFT those extra hundreds of ns/message are unaffordable at millions of messages/sec.
2. Reading field values directly from the received network buffer at computed offsets, with no intermediate object, no malloc, and no memcpy — the wire format IS the access format (in C/C++, literally `*(uint64_t*)(buf + offset)`).
3. SBE (Simple Binary Encoding, the official FIX binary encoding) is schema-driven with fixed offsets and zero-copy access. Its 8-byte header holds blockLength, templateId (message type), schemaId, and version. Schema evolution is append-only: new fields go after existing ones (blockLength grows), old readers use their known blockLength to skip unknown trailing fields, and the version tells new readers which fields are present — fields are never removed or reordered.
4. A vtable is a small per-object table mapping field indices to byte offsets within the object. It enables schema evolution: new fields get new vtable entries that old readers simply don't look up, and an absent field has a vtable entry of 0 (reader uses a default). Vs SBE it supports richer/nested data but adds one indirection per field access, so SBE's direct offsets are faster.
5. Protobuf requires full deserialization from wire bytes into generated in-memory objects (allocation + copy) before you can access fields — so it's not zero-copy. Varint encoding uses 7 data bits per byte with the MSB as a continuation flag (1 = more bytes follow); small values fit in one byte but decoding needs per-byte branching, slower than a fixed-width read.
6. Approximate encode+decode: JSON ~2000 ns (~120 B), FIX tag-value ~800 ns (~80 B), Protocol Buffers ~300 ns (~30 B), SBE zero-copy ~20–50 ns (~32 B), FlatBuffers ~30–80 ns (~40 B).
7. SBE is the exchange standard — CME Group, London Metal Exchange, Eurex, and MOEX use FIX/SBE for market data and order entry. Its fixed-layout, schema-driven design gives the lowest encoding overhead with no vtable indirection.

## Protocol Design
1. Length-prefix (write length, then payload), delimiter-based (message ends at a delimiter byte like FIX's SOH), and fixed-size messages (always N bytes). Length-prefix wins in HFT because it lets the receiver pre-allocate the exact buffer, requires no per-byte delimiter scanning, works with binary data without escaping, and eliminates branch mispredictions in the parse hot path (2-byte header for internal ≤64 KB, 4-byte for general use).
2. Little-endian. Both endpoints are x86 (natively little-endian), so network byte order (big-endian) would waste `htonl`/`ntohl` cycles on every field. Since you control both ends, document little-endian as the wire format. (For exchange-facing protocols, follow the spec — usually big-endian.)
3. CPUs read memory in aligned 4/8-byte chunks and cache lines are 64 bytes, so a misaligned field can straddle a cache line and cost two reads (or fault on some architectures like older ARM) — an extra 4–10 ns that compounds across millions of messages/sec. Rule: place each N-byte field at an offset divisible by N (pad as needed).
4. Include a version field and a body-length field in the header. Backward compat (new reader, old message): check the version and supply defaults for fields the old message lacks. Forward compat (old reader, new message): use the length to skip unknown trailing bytes. Rules: never remove a required field, never change a field's offset (append only), new fields at the end, and bump the version only when semantics change.
5. Network failures can lose an ACK, so the client can't tell "accepted but ACK lost" from "never received" — a blind retry sends a duplicate order (catastrophic). Achieve idempotency with a client-assigned unique ID (ClOrdID): the server maintains a dedup set of recently seen IDs and, on a duplicate, returns the cached response without re-executing.
6. TCP keepalive is OS-level and coarse (default ~2 hours). Application-level heartbeats fire far more often (100 ms–1 s for HFT), can carry app state (sequence numbers, timestamps), and detect dead connections quickly — HFT systems always implement them and don't rely on TCP keepalive.
7. Request-Response (client sends, waits — latency = round-trip; used for order entry where you need confirmation), Streaming/server-push (continuous updates after one subscribe — used for market data, low latency), and Pub-Sub (publisher → topic → many subscribers, decoupled — used for internal signal distribution).

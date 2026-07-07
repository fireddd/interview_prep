# Recall — Phase 6: Application Protocols

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase6_application_protocols`.

## Day 40 — DNS
- Q: Walk the resolution chain for a cold cache, and why does it hurt HFT?
  A: A recursive resolver walks the hierarchy: Root → TLD (.com) →
     authoritative nameserver, each hop a round-trip possibly across
     continents, adding 50–200ms to the first connection. That's catastrophic
     on any latency path, so HFT firms pre-resolve at startup, hardcode IPs
     (or /etc/hosts) for critical endpoints, and keep DNS off the hot path.

- Q: Why avoid CNAME chains and what does EDNS0 buy you?
  A: Each CNAME hop is an alias that forces another full resolution round-trip,
     multiplying latency. EDNS0 raises the DNS-over-UDP response limit from 512
     bytes to ~4096, avoiding costly TCP fallback (a TCP handshake adds 2+ RTTs)
     for larger responses like DNSSEC-signed or many-record answers.

- Q: How do caching, TTL, and negative caching keep DNS latency down?
  A: Answers are cached for their TTL so repeat lookups are ~0.1–5ms instead
     of 50–200ms; negative caching stores NXDOMAIN/NODATA to stop hammering for
     non-existent names. HFT resolvers prefetch (re-query at ~90% TTL) and
     serve-stale so the cache is always warm and never blocks on a miss.

## Day 41 — HTTP
- Q: What is head-of-line blocking in HTTP/1.1, and why did pipelining fail?
  A: Even with pipelined requests on one connection, responses must return in
     request order — a slow first response blocks fast ones already computed.
     That HOL blocking made pipelining unusable in practice; browsers instead
     opened 6–8 parallel TCP connections. Admin panels polling many endpoints
     hit the same wall.

- Q: How does HTTP/2 eliminate application-layer HOL blocking, and what remains?
  A: HTTP/2 is binary, framing requests/responses into streams multiplexed over
     one TCP connection; frames from different streams interleave freely, so a
     slow response no longer blocks others. Each frame has a 9-byte header
     (stream id, type, flags, length). What remains is TCP-level HOL blocking:
     one lost packet still stalls all streams (which QUIC fixes).

- Q: Where does HTTP fit in an HFT stack, and which status code is critical?
  A: HTTP is for non-latency-critical paths — risk dashboards, position/PnL
     reporting, config, monitoring (Prometheus) — while trading uses binary
     protocols (ITCH/OUCH/FIX-SBE) over raw TCP or UDP multicast. 429 (Too Many
     Requests) matters for exchange rate limiting: pre-throttle to stay under
     limits, and never blindly retry non-idempotent POSTs on 5xx.

## Day 42 — QUIC
- Q: What three TCP+TLS problems does QUIC set out to solve?
  A: (1) Handshake latency — TCP's 1 RTT plus TLS 1.3's 1 RTT = 2 RTTs before
     data; QUIC fuses TLS in and supports 0-RTT resumption. (2) Head-of-line
     blocking — TCP's in-order byte stream stalls all multiplexed streams on one
     loss; QUIC gives independent per-stream delivery. (3) Ossification —
     middleboxes mangle TCP options; QUIC encrypts nearly everything.

- Q: How does connection migration work, and why is it QUIC's most compelling HFT feature?
  A: QUIC identifies a connection by a Connection ID, not the 4-tuple, so it
     survives a change of NIC, IP, or path without re-handshaking. For HFT,
     which maintains redundant network paths and needs sub-millisecond failover,
     this means seamless path switchover with no reconnection cost.

- Q: If QUIC runs over UDP, how does it stay reliable, and why isn't it used for exchange connectivity yet?
  A: QUIC implements its own reliability, per-stream ordering, congestion
     control, and flow control on top of UDP — UDP is just the substrate to
     escape the kernel TCP stack. It's not used for direct exchange links
     because exchanges offer TCP protocols (FIX/OUCH/ITCH) that kernel bypass
     already makes fast, UDP is often firewall-blocked, and userspace QUIC adds
     CPU overhead.

## Day 43 — WebSockets
- Q: How does the WebSocket upgrade handshake work, and is Sec-WebSocket-Accept a security feature?
  A: The client sends an HTTP GET with Upgrade: websocket and a random base64
     Sec-WebSocket-Key; the server replies 101 Switching Protocols with
     Sec-WebSocket-Accept = base64(SHA-1(key + magic GUID)). This proves the
     server understood the WebSocket handshake and prevents proxy/cache
     confusion — it is NOT security; wss:// (TLS) provides that.

- Q: Why must client frames be masked, and how does WebSocket overhead compare to HTTP?
  A: Client-to-server frames XOR their payload with a random 4-byte mask to
     prevent cache-poisoning attacks on intermediary proxies that might
     misinterpret attacker-controlled bytes as a request. Frame overhead is
     just 2–14 bytes vs ~800 bytes of HTTP headers — at 100K msg/s that's
     ~0.6 MB/s instead of ~80 MB/s.

- Q: How does WebSocket handle backpressure and dead-connection detection?
  A: Backpressure rides entirely on TCP flow control: a slow consumer fills the
     TCP buffer and send() blocks or returns EAGAIN. Apps cope via conflation
     (keep latest price per symbol), bounded ring buffers, or snapshot resets
     when too far behind. Ping/Pong control frames detect dead peers far faster
     than TCP keepalive's 2-hour default — HFT pings every 5–10s.

## Day 44 — FIX Protocol
- Q: Why is FIX's tag=value|SOH text format a liability for HFT?
  A: FIX was designed in 1992 for human readability — you could telnet in and
     read messages. But parsing "44=150.25" means scanning for the SOH
     delimiter, splitting the tag, and converting a string to a double —
     ~2–5 us/message vs 50–100ns for binary reading 8 bytes directly. That 50x
     gap loses races, which is why HFT uses binary feeds for market data.

- Q: What are the three mandatory structural FIX tags and their roles?
  A: 8=BeginString (protocol version, always first), 9=BodyLength (byte count
     of the body, so the receiver knows where the message ends), and
     10=CheckSum (sum of all bytes mod 256, zero-padded to 3 digits, always
     last). Together they frame and integrity-check each message.

- Q: What does the FIX session layer guarantee, and how?
  A: Ordered, exactly-once delivery via MsgSeqNum. Session messages —
     Logon, Heartbeat, TestRequest (dead-connection detection), ResendRequest
     (retransmit missed messages), SequenceReset — manage the connection
     independently of the application layer (orders, executions), so business
     messages ride on a reliable, gap-detecting transport.

## Day 45 — ITCH & OUCH
- Q: What design choices make ITCH so fast to parse compared to FIX?
  A: ITCH is pure binary, one-way broadcast: every message starts with a 1-byte
     type, then fixed-length big-endian fields at compile-time-known offsets —
     no delimiters, no tag lookups, no string conversion. Parsing is a plain
     struct.unpack / direct memory read at an offset, saving 100–500ns per
     message vs FIX, multiplied across millions of messages/second.

- Q: What do SoupBinTCP and MoldUDP64 each provide around ITCH/OUCH?
  A: SoupBinTCP frames messages over TCP with a 2-byte big-endian length prefix
     (solving the stream-boundary problem with zero scanning) plus login,
     heartbeat, and sequencing — used for reliable order entry (OUCH) and TCP
     replay. MoldUDP64 delivers ITCH over UDP multicast with sequence numbers
     for simultaneous fan-out delivery and gap detection.

- Q: Why do binary feeds use fixed-point integer prices?
  A: A price like $150.2500 is stored as the integer 1502500 (implied 4
     decimals). This eliminates floating-point representation error and
     comparison ambiguity, is exact, and unpacks trivially and fast from the
     binary buffer — critical when the book must stay exactly correct.

## Day 46 — Binary Serialization (SBE, FlatBuffers)
- Q: What does "zero-copy" mean in SBE, and why is it faster than JSON or FIX?
  A: There is no deserialization step — you read field values directly from the
     receive buffer at compile-time-known offsets (in C, literally
     *(uint64_t*)(buf+offset)), with no tokenizing, delimiter scanning,
     string-to-number conversion, or allocation. That cuts encode+decode from
     ~2000ns (JSON) / ~800ns (FIX) to ~20–50ns.

- Q: What does the 8-byte SBE message header carry, and how does it enable schema evolution?
  A: blockLength (size of the fixed fields block), templateId (which message
     type), schemaId (which schema package), and version. SBE appends new
     fields and uses version + blockLength so old readers skip past unknown
     trailing fields and new readers detect absent ones — backward and forward
     compatible, allowing rolling upgrades with no downtime.

- Q: Why is Protobuf unsuitable for the HFT hot path, and where does FlatBuffers sit?
  A: Protobuf is not zero-copy — it fully deserializes into generated objects
     before field access, and its varint encoding adds per-byte branching; fine
     for logging/config/control plane, not the latency-critical path.
     FlatBuffers is zero-copy but adds one vtable indirection per field access,
     buying richer schema flexibility (absent/nested fields) — good for internal
     systems where flexibility beats absolute minimum latency.

## Day 47 — Protocol Design
- Q: Why is length-prefix framing preferred over delimiters or fixed-size in HFT?
  A: TCP is a byte stream, so the receiver must find message boundaries. A
     length prefix (2 bytes for internal ≤64KB, 4 bytes general) lets it read
     the length then exactly that many bytes — no scanning, no escaping, works
     with binary payloads, and enables pre-allocated buffers. Delimiters require
     escaping and byte-by-byte scanning; fixed-size wastes bandwidth on padding.
     Avoid varint — its conditional loop is measurable at nanosecond scale.

- Q: How do you choose endianness for an internal protocol, and why does alignment matter?
  A: If both endpoints are always x86, use little-endian to avoid byte-swap
     overhead; when crossing architectures or talking to an exchange, follow the
     spec (usually big-endian / network order) — and document it. Alignment
     matters because CPUs read in aligned chunks and cache lines are 64 bytes;
     a misaligned N-byte field can straddle a cache line, doubling the read.
     Rule: place N-byte fields at offsets divisible by N.

- Q: How do you version a binary protocol safely, and why is idempotency non-negotiable for order entry?
  A: Use a version field plus append-only fields and a body-length field so old
     and new readers stay compatible; deploy new readers before new writers
     (expand-then-contract), and never remove or reorder fields. Idempotency via
     client-assigned IDs (ClOrdID) is essential because network failures cause
     retries — without server-side dedup returning the cached response, a retry
     enters a duplicate order.

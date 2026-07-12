# Interview Questions — phase6_application_protocols

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Parse this binary protocol from a UDP socket." — HRT (ITCH/OUCH/SBE)
- "Implement a binary message parser with length-prefix framing." — HRT (Day 47)
- "Explain the FIX protocol session layer: logon, heartbeats, sequence numbers." — DRW (Day 44)
- "Compare ITCH and SBE for market data encoding. What are the tradeoffs in parsing speed, flexibility, and schema evolution?" — HRT (Day 45-46)
- "How do you handle message framing on a TCP stream? Compare length-prefix, delimiter, and fixed-size approaches." — Jump Trading (Day 47)
- "What are the key FIX message types for order entry? Walk through a NewOrderSingle to ExecutionReport flow." — Virtu (Day 44)
- "Why do crypto exchanges use WebSocket feeds while traditional exchanges use binary protocols over UDP?" — Two Sigma (Day 43)
- "DNS resolution adds latency on first connection. What strategies do HFT firms use to eliminate DNS lookup time?" — Jane Street (Day 40)
- "Design a binary protocol for internal communication between a strategy engine and an order gateway. What fields do you need?" — Citadel (Day 47)
- "What is QUIC's 0-RTT connection establishment? How does it compare to TCP Fast Open + TLS 1.3?" — Tower Research (Day 42)
- "How does FIX handle sequence number gaps during a reconnect? What's the difference between a gap fill and a resend?" — DRW (Day 44)
- "Implement a zero-copy parser for NASDAQ ITCH 5.0 Add Order messages given the binary spec." — HRT (Day 45)
- "NSE uses a binary protocol for market data similar to ITCH. Given this message spec, implement a zero-copy parser that extracts order book updates without any heap allocations." — Graviton (Day 45-46)
- "Explain the FIX protocol session layer. How do you handle sequence number gaps on reconnect to an exchange? Walk through a resend request flow." — Alphagrep (Day 44)
- "Design a binary protocol for communication between a market data handler and a strategy engine. What fields do you include, how do you handle versioning, and why length-prefix over delimiter framing?" — Quantbox (Day 47)
- "Compare the binary feed protocols used by NSE, BSE, and SGX. What are the common patterns and how do you build a normalized parser that handles all three?" — Quadeye (Day 45-46)
- "Parse a binary market data message from BSE given the spec: 2-byte message type, 4-byte sequence number, 8-byte timestamp, variable-length payload. Implement it handling partial reads from a UDP socket." — NK Securities (Day 45, 47)
- "Design a REST API for querying historical market data with sub-second response times. How do you handle pagination, rate limiting, and caching for 10 million records?" — WorldQuant (Day 41, 47)
- "How would you design a binary protocol parser that handles both OPRA and ITCH message formats with a common interface? What abstraction layer do you use?" — SIG (Day 45-46)
- "Compare the design tradeoffs of length-prefixed vs self-describing binary protocols for a high-throughput data pipeline. When does schema evolution matter and how do you handle it?" — DE Shaw (Day 46-47)
- "How do you design a market data normalization layer that ingests FIX, ITCH, and proprietary exchange protocols into a uniform internal format with minimal per-message overhead?" — Point72 (Day 44-46)
- "Compare gRPC, Thrift, and custom binary protocols for inter-service RPC in a distributed storage system. What are the latency, throughput, and developer productivity tradeoffs?" — Rubrik (Day 46-47)
- "Parse a CME MDP3 market data message from raw bytes. How do you handle template-based SBE decoding and maintain an order book from incremental updates?" — Akuna Capital (Day 45-46)
- "Design a binary protocol from scratch for communicating between a strategy engine and an order gateway. Justify every field, byte-alignment decision, and endianness choice from first principles." — Five Rings Capital (Day 47)
- "Design an internal API protocol for distributing strategy signals from a cloud research environment to co-lo execution engines. What format, framing, and versioning strategy do you use when latency requirements differ across the path?" — Squarepoint Capital (Day 47)
- "Design a binary protocol for an FPGA-based order gateway that communicates with a software strategy engine. What constraints does FPGA parsing impose on message format, alignment, and field ordering?" — Headlands Technologies (Day 45-47)
- "Compare the FIX dialect variations across Euronext, Eurex, and LSE. What session-level and application-level differences must your FIX engine handle, and how do you design a gateway that supports all three?" — Flow Traders (Day 44)
- "Design a REST/gRPC API for a market data query service serving quantitative researchers. How do you handle large result sets, streaming updates, and API versioning for backward compatibility?" — AQR Capital Management (Day 41, 47)
- "How do you build a normalized binary protocol parser that handles feed formats from Euronext, Eurex, SGX, and TSE with a common interface? What abstraction layer minimizes per-message overhead?" — QRT (Day 45-46)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point._

- "For pushing live driver/rider location and messages to phones, compare WebSocket vs HTTP long-poll vs SSE. Which do you pick and why?" — Uber (Day 43)
  - ↳ Twist: long-poll wastes a request/connection per update and adds a poll-interval of latency at 1M concurrent rides; SSE is one-way server→client and cheap on mobile SDKs; WebSocket is full-duplex but costs a persistent connection per user — Uber's real answer evolved SSE → gRPC streaming for acks and efficiency, so justify the tradeoff, don't just name the "fastest".
- "Why do crypto exchanges expose WebSocket feeds while traditional exchanges publish binary over UDP multicast?" — Two Sigma (Day 43)
  - ↳ Twist: WebSocket rides TCP over the public internet (ordered, firewall/proxy-friendly, per-client) which fits retail fan-in; UDP multicast is a co-lo LAN primitive optimized for one-to-many low-latency fan-out where the subscriber handles loss/recovery itself.

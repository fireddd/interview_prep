# Recall — Phase 8: Security and TLS

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase8_security_tls`.

## Day 57 — Cryptographic Fundamentals
- Q: Why do real protocols pair symmetric and asymmetric crypto instead of picking one?
  A: Symmetric (AES-GCM) is fast — hardware-accelerated, ~ns/byte — but needs a
     shared key both sides already have. Asymmetric (RSA/ECDH) solves the
     bootstrap: it lets two parties agree a key over an open channel, but it's
     orders of magnitude slower. So you do a slow asymmetric key exchange ONCE,
     then encrypt the bulk data with the fast symmetric key.
- Q: Why does a raw SHA-256 hash not authenticate a message, and what does HMAC add?
  A: A bare hash proves integrity only if the attacker can't also recompute it —
     but anyone can hash a forged message. HMAC mixes a secret key into the hash
     (in a nested construction), so only a holder of the key can produce a valid
     tag: it gives integrity AND authentication (the sender knew the key).
- Q: PBKDF2 vs HKDF — why not use one for both jobs?
  A: PBKDF2 is deliberately SLOW (many iterations) to derive a key from a
     low-entropy password and resist brute force. HKDF is FAST, meant to expand
     an already-high-entropy secret (like a TLS shared secret) into multiple
     keys. Using PBKDF2 in the handshake would waste time; using HKDF on a
     password would make cracking trivial.
- Q: What is forward secrecy and which primitive provides it?
  A: Forward secrecy means compromising the server's long-term private key later
     cannot decrypt PAST sessions. Ephemeral Diffie-Hellman (ECDHE) provides it:
     each connection generates a throwaway key pair, so the session key is never
     derivable from the long-term key and vanishes when the connection ends.

## Day 58 — TLS Handshake
- Q: Why is a TLS 1.2 full handshake 2-RTT, and how does TLS 1.3 cut it to 1-RTT?
  A: TLS 1.2 needs a round trip for ClientHello/ServerHello (agree version,
     cipher, randoms, send cert) and a second for ClientKeyExchange +
     ChangeCipherSpec + Finished before app data. TLS 1.3 has the client guess
     the key-share and send it in ClientHello, so the server replies with its
     share, cert, and Finished in one round trip — app data flows after 1-RTT.
- Q: What does 0-RTT early data give you, and why is it dangerous for order flow?
  A: On resumption the client can send app data in the very first flight (zero
     round trips) using a pre-shared key — instant reconnection. But that early
     data has no freshness guarantee, so an attacker can capture and REPLAY it.
     Safe only for idempotent operations; a replayed order could double-trade.
- Q: What does session resumption (tickets/PSK) save, and why does HFT care?
  A: It reuses a secret from a prior session so the expensive asymmetric key
     exchange and cert verification are skipped — the reconnect handshake is
     cheap. HFT cares because after a failover or drop you must re-establish an
     exchange gateway connection in microseconds, not eat a full handshake.
- Q: What does ALPN negotiate, and what round trip does it save?
  A: ALPN carries the application protocol (e.g. HTTP/2, a FIX variant) as an
     extension inside the TLS handshake itself, so the protocol is agreed by the
     time the handshake finishes. Without it you'd need a separate negotiation
     round trip after the connection is up.

## Day 59 — Digital Certificates and PKI
- Q: Why sign end-entity certs with intermediate CAs instead of the root directly?
  A: If the root's private key ever leaks, the whole PKI collapses and every
     cert must be reissued. So roots are self-signed, kept offline in HSMs, and
     only sign intermediates. Intermediates do the day-to-day issuing and, if
     compromised, can be revoked without destroying the root's trust anchor.
- Q: How does chain verification actually establish trust in a leaf certificate?
  A: The client walks from the leaf upward: each cert's signature is checked
     against the next cert's public key (leaf signed by intermediate,
     intermediate by root), until it reaches a root already in the client's
     pre-installed trust store. It also checks validity dates and that the name
     matches (SANs). Trust bottoms out at the pre-trusted root.
- Q: What latency problem does OCSP stapling solve versus classic OCSP?
  A: Classic OCSP has the client make a separate network call to the CA to ask
     "is this cert revoked?" during the handshake — extra RTT and a dependency
     on CA uptime. Stapling has the SERVER fetch a signed, time-stamped OCSP
     response periodically and attach it in the handshake, so the client gets
     revocation status with zero extra round trips.
- Q: Why prefer ECDSA certs over RSA, and what's the operational failure to always guard against?
  A: ECDSA (P-256/Ed25519) keys and signatures are much smaller and verify
     3-5x faster than RSA-2048, which matters when cert-verify CPU dominates
     datacenter handshake latency. The operational trap: an EXPIRED cert causes
     a hard outage regardless of algorithm, so monitor expiry relentlessly.

## Day 60 — TLS Performance Optimization
- Q: In a sub-100us-RTT datacenter, what actually dominates TLS handshake latency?
  A: Not the network — the asymmetric crypto CPU cost. RSA-2048 signature
     verification is ~0.5ms, roughly 5-10x the datacenter RTT. That's why the
     handshake bottleneck is compute, and why firms switch to ECDSA certs and
     lean on session resumption to skip the asymmetric step entirely.
- Q: How do AES-NI and kTLS each reduce the per-record encryption cost?
  A: AES-NI is a CPU instruction set that does AES rounds in hardware, making
     symmetric encryption nearly free (~25ns/message) so bulk crypto isn't the
     bottleneck. kTLS pushes encryption into the kernel (or NIC), eliminating
     userspace-to-kernel copies and syscalls on the data path.
- Q: Why does TLS record size need to match message size for latency-sensitive feeds?
  A: TLS encrypts and authenticates a whole record before any of it can be
     decrypted. If records are large and buffer many messages, a single small
     message waits for the record to fill (or must be flushed as a padded
     record). Sizing records to the message avoids that head-of-line delay.
- Q: What does connection coalescing save, and what new risk does it introduce?
  A: Coalescing routes multiple logical streams over one TLS connection, so the
     costly handshake is amortized across all of them. The risk is
     head-of-line (HOL) blocking: a stall or lost segment on the shared
     connection delays every stream riding on it.

## Day 61 — Network Attacks
- Q: How does a SYN flood exhaust a server, and how do SYN cookies defend without state?
  A: The attacker sends floods of SYNs but never the final ACK; each half-open
     connection makes the server allocate a TCB and fills the small backlog
     (~128), so real clients get dropped. SYN cookies allocate NO state: the
     server encodes the connection info into the SYN-ACK's initial sequence
     number and only builds a TCB when a valid ACK (ISN+1) returns.
- Q: Why is ARP spoofing trivial on a LAN, and what defends a trading VLAN?
  A: ARP has no authentication — any host can reply "that IP is at my MAC,"
     poisoning caches to become a man-in-the-middle at L2. Defenses are static
     ARP entries for known hosts and Dynamic ARP Inspection (DAI), which
     validates ARP against a trusted DHCP-snooping binding table.
- Q: What makes UDP amplification attacks so potent, and what's the network-layer fix?
  A: The attacker spoofs the victim's source IP and sends small queries to open
     UDP services that reply with much larger responses (memcached up to
     ~51,000x), so a trickle becomes a flood aimed at the victim. Fix: never
     expose UDP services to untrusted networks and deploy BCP38 source-address
     filtering so spoofed packets can't leave the origin network.
- Q: How does BGP hijacking work, and what is the primary defense?
  A: BGP has no built-in origin authentication and prefers more-specific
     prefixes, so announcing a longer (more-specific) prefix for someone else's
     range pulls their traffic to you. RPKI with Route Origin Validation lets
     routers cryptographically check that an AS is authorized to announce a
     prefix and reject invalid routes.

## Day 62 — Firewalls
- Q: Stateless packet filtering vs stateful inspection — cost and security tradeoff?
  A: Stateless filters judge each packet in isolation against a rule table —
     fast but blind to connections, so a crafted ACK can slip past and return
     traffic must be explicitly allowed. Stateful inspection tracks connections
     (conntrack), so it auto-allows established return traffic and blocks
     out-of-state packets, at ~1-5us per packet. HFT uses stateful on management
     paths, minimal/no filtering on the trading path.
- Q: Why does NAT hurt on a trading path beyond raw latency?
  A: NAT adds ~2-5us per packet for the translation-table lookup and header
     rewrite, and — critically — it breaks multicast, which market-data
     distribution depends on. So trading paths use direct routed connectivity
     instead of NAT.
- Q: Why is rule ordering a performance issue, and what's the hardware answer?
  A: Rules are scanned linearly top-to-bottom with first-match-wins, so it's
     O(N) — put high-traffic rules first to cut average scan depth. For HFT,
     TCAM-based hardware firewalls match all rules in parallel for effectively
     O(1), sub-10ns lookups.
- Q: Why keep L7 (deep-packet-inspection) firewalls off the trading critical path?
  A: L7 DPI parses application payloads, adding 10-100+us of latency —
     unacceptable on the order path. Instead you enforce protection with
     application-level pre-trade risk checks that live in the trading code, not
     an inline inspection appliance. And always default-DENY, whitelisting only
     trading, market-data, and management flows.

## Day 63 — Secure Network Design
- Q: What is defense in depth and what's the core invariant each layer must hold?
  A: Multiple independent controls stacked across physical, network, host,
     application, and policy layers, so no single failure compromises the
     system. The invariant: each layer must operate INDEPENDENTLY — breaching
     one (say the perimeter firewall) must not grant access to what deeper
     layers protect.
- Q: What does network segmentation buy, and how is it applied in an HFT shop?
  A: It isolates trading, market-data, management, and corporate traffic onto
     separate VLANs/subnets with strict inter-VLAN routing, limiting blast
     radius (a corporate breach can't reach the order gateway) and simplifying
     monitoring. Microsegmentation goes per-workload so even inside the trading
     VLAN the order gateway isn't reachable from research.
- Q: What is the zero-trust principle, and how is the mTLS latency cost made acceptable?
  A: Zero trust never grants access based on network location — every service
     authenticates every request. It's implemented with mTLS between services,
     short-lived certs (SPIFFE), and per-request authorization. The mTLS
     handshake cost is paid once and amortized over long-lived trading
     connections, so steady-state latency is unaffected.
- Q: Why is IPS forbidden on trading paths while IDS is fine, and where do VPN/MPLS fit?
  A: IDS is passive — it observes a copy of traffic and alerts, adding no path
     latency. IPS is inline and can add delay or drop legitimate packets, so it
     never sits on the order path (use app-level risk checks there). For links:
     VPN (IPsec/WireGuard) secures management over untrusted nets but its
     10-100us crypto keeps it off trading paths; MPLS is preferred cross-DC for
     deterministic latency, path control, and ~50ms fast reroute.

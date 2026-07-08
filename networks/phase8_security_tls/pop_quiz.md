# Pop Quiz — Computer Networks, Phase 8: Security & TLS

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech tls`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Cryptographic Fundamentals (Symmetric vs Asymmetric) — `day_57_crypto_fundamentals.py`
1. Symmetric vs asymmetric encryption — the core difference and the relative speed?
2. AES-CBC vs AES-GCM vs AES-CTR — the key differences, and why does TLS 1.3 mandate GCM?
3. What is AEAD, and what two guarantees does it give in a single pass?
4. How does Diffie-Hellman produce a shared secret over a public channel, and what is it vulnerable to without authentication?
5. ECDH vs RSA for key exchange — why do HFT firms prefer ECDH?
6. What is forward secrecy, and which mechanism provides it?
7. What is HMAC, and what attack does it prevent that raw SHA-256 does not?
8. Encrypt-then-MAC vs MAC-then-Encrypt — which is correct and why, and where does AEAD fit?

## The TLS Handshake (1.2 vs 1.3) — `day_58_tls_handshake.py`
1. Why does a TLS 1.2 full handshake take 2 round trips?
2. How does TLS 1.3 achieve a 1-RTT handshake?
3. What was removed in TLS 1.3 and why (name several)?
4. What is 0-RTT / early data, what is its replay risk, and what data is safe to send with it?
5. What does a cipher suite specify, and how does the TLS 1.2 name format differ from the 1.3 format?
6. How many cipher suites does TLS 1.3 define, and which is mandatory?
7. TLS 1.2 session resumption — session IDs vs session tickets, and the trade-offs?
8. How does TLS 1.3 session resumption work (PSK / NewSessionTicket)?

## Certificates, PKI & Chain of Trust — `day_59_certificates.py`
1. What is the chain of trust, and why use intermediate CAs instead of signing directly with the root?
2. What happens if a server sends only its end-entity cert (not the full chain)?
3. Walk the certificate verification steps a client performs during the handshake.
4. What are SANs and why did they replace CN for hostname matching?
5. CRL vs OCSP vs OCSP stapling — and why is stapling critical for HFT?
6. What is certificate pinning, the three pin types, and why do HFT firms pin exchange certs?
7. Self-signed vs CA-signed certs — what actually differs?
8. Would you use Let's Encrypt for internal HFT infrastructure? Why or why not?

## TLS Performance & Optimization — `day_60_tls_performance.py`
1. In a datacenter with sub-100us RTT, what dominates TLS handshake latency, and what cert type mitigates it?
2. Symmetric cipher throughput — why can ChaCha20-Poly1305 beat AES-GCM on some hardware?
3. What is kTLS, and how does it reduce latency?
4. Session resumption levels — full vs PSK vs 0-RTT — and the round-trip cost of each?
5. TLS record size — the small vs large trade-off, and what's optimal for market data?
6. What is AES-NI, how much does it speed up AES, and why is it "non-negotiable" hardware for HFT TLS?
7. How would you design session caching for exchange reconnects?

## Network Attacks (MITM, Replay, DDoS) — `day_61_network_attacks.py`
1. How does a SYN flood work, and how do SYN cookies defend without allocating state?
2. What is ARP spoofing, why is it possible, and why is it especially dangerous on a trading VLAN?
3. What is DNS cache poisoning (Kaminsky), how does DNSSEC prevent it, and what does DNSSEC NOT do?
4. What is an amplification / reflection attack, and what makes memcached so dangerous?
5. What is a MITM attack — describe SSL stripping and its defense.
6. What is a replay attack, where does it show up in TLS, and how do you defend?
7. Give the DDoS taxonomy by layer (L3/L4, L4, L7) with an example and mitigation for each.
8. What is BGP hijacking, and how does RPKI defend?

## Firewalls, Stateful Inspection & NAT — `day_62_firewalls.py`
1. Stateless packet filter vs stateful inspection — what does each track?
2. Why do stateless firewalls struggle with FTP?
3. Name the conntrack connection states (NEW / ESTABLISHED / RELATED / INVALID).
4. What is the conntrack table exhaustion attack, how does it hurt HFT, and the defenses?
5. Why would an HFT firm use the iptables `raw` table (NOTRACK)?
6. SNAT vs DNAT vs Masquerade — what does each do?
7. Why is NAT problematic for HFT, and especially for multicast market data?
8. Token bucket vs leaky bucket — which for order throttling and why?

## Secure Network Design (Defense in Depth, Zero Trust, mTLS) — `day_63_secure_design.py`
1. What is defense in depth, and what is its core principle?
2. Why segment market-data and trading onto different VLANs?
3. What is zero trust, and how does it differ from the perimeter model?
4. How would you implement zero trust for a trading infrastructure, and what role does mTLS play?
5. What is mTLS, how does it differ from ordinary TLS, and its latency cost?
6. IPsec tunnel mode vs transport mode — the difference?
7. Why do HFT firms prefer dedicated circuits / MPLS over VPN for cross-DC connectivity?
8. What does MPLS do, and why is it preferred for HFT cross-DC (deterministic latency, fast reroute)?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Cryptographic Fundamentals (Symmetric vs Asymmetric)
1. Symmetric uses a SINGLE shared key for both encrypt and decrypt (AES) — fast, but the two parties must first agree on the key. Asymmetric uses a public/private key pair (RSA, ECDH) — solves key distribution and enables signatures, but is ~1000x slower than AES. TLS uses asymmetric crypto to exchange a symmetric session key, then symmetric crypto for bulk data.
2. AES-CBC chains each block to the previous ciphertext, needs a random IV, is sequential (can't parallelize encryption), and is vulnerable to padding-oracle attacks (BEAST, POODLE) without a separate MAC. AES-CTR turns the block cipher into a parallelizable stream cipher but provides no authentication. AES-GCM is AEAD — confidentiality AND integrity in one pass, parallelizable, fast with AES-NI. TLS 1.3 mandates GCM because it eliminates padding-oracle attacks and the separate encrypt-then-MAC step CBC required.
3. AEAD = Authenticated Encryption with Associated Data. In one pass it provides confidentiality (the data is encrypted) AND integrity/authenticity (a 128-bit tag proves the ciphertext, plus any associated header data, wasn't tampered with).
4. Both sides agree on public params (p, g), each picks a private random (a, b) and sends g^a and g^b; each then computes the other's value to its own power, arriving at the same g^(ab) mod p — a shared secret an eavesdropper can't derive from the public values. Without authentication it's vulnerable to MITM: an attacker does a separate DH with each side and relays.
5. Equivalent security at far smaller keys and much faster operations: 256-bit ECDH ≈ RSA-3072 security but key exchange is ~10-20x faster (ECDH-256 ~0.5ms vs RSA-2048 ~10ms). Faster key exchange = faster TLS handshakes = lower time-to-first-trade on reconnection to exchanges. (Curve25519 is the preferred, constant-time, side-channel-resistant curve.)
6. Forward secrecy means compromising the server's long-term private key later does NOT let an attacker decrypt previously recorded sessions. It's provided by EPHEMERAL key exchange (DHE/ECDHE) — a fresh key pair per session, discarded afterward, so there's no long-term key that unlocks past traffic.
7. HMAC is a keyed hash — HMAC-SHA256(key, msg) = H(opad‖H(ipad‖msg)) — proving both integrity and authenticity (only a key-holder could produce it). It prevents length-extension attacks: given raw H(msg) and len(msg), an attacker can compute H(msg‖padding‖extension); HMAC's nested inner/outer keying makes that impossible without the key.
8. Encrypt-then-MAC is correct: the MAC covers the ciphertext, so the receiver verifies it BEFORE decrypting — a tampered/forged message is rejected without ever running the decryption (no padding oracle). MAC-then-Encrypt forces you to decrypt before verifying, exposing padding-oracle attacks. AEAD (GCM) is best — it fuses encryption and authentication into a single correct operation.

## The TLS Handshake (1.2 vs 1.3)
1. Key exchange and cipher activation happen in separate flights: the client can't send encrypted data until it has received the server's Finished. ClientHello/ServerHello+Certificate+KeyExchange is one round trip, then ClientKeyExchange/ChangeCipherSpec/Finished and the server's Finished is a second — 2-RTT before application data flows.
2. The client speculatively puts its key_share (ECDHE public value) for its preferred DH groups in the very first message (ClientHello). If the server supports one, it derives the shared secret immediately and encrypts everything after ServerHello (EncryptedExtensions, Certificate, Finished) in the same flight. The whole handshake completes in 1 round trip.
3. RSA key transport (no forward secrecy), static DH cipher suites, ChangeCipherSpec (encryption now starts implicitly), TLS-level compression (CRIME-attack mitigation), and renegotiation. The result is a simpler, faster, forward-secret-by-default protocol.
4. 0-RTT / early data lets a resuming client send encrypted application data alongside the ClientHello using a pre-shared key (PSK) from a prior session — zero round trips for the first payload. Its replay risk: early data uses only the PSK with no fresh server contribution, so an attacker can capture and resend the ClientHello + early data. Only send idempotent requests (e.g. market-data subscriptions), never non-idempotent ones like order submissions; servers add single-use tickets / strike registers.
5. A cipher suite specifies the key exchange, authentication (signature) algorithm, bulk (AEAD) cipher, and hash/PRF. TLS 1.2 names all four, e.g. `TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256`. TLS 1.3 negotiates key exchange and auth via extensions, so the suite name lists only the AEAD cipher and hash, e.g. `TLS_AES_128_GCM_SHA256`.
6. Exactly 5: TLS_AES_128_GCM_SHA256 (mandatory), TLS_AES_256_GCM_SHA384, TLS_CHACHA20_POLY1305_SHA256, TLS_AES_128_CCM_SHA256, and TLS_AES_128_CCM_8_SHA256.
7. Session IDs: the server caches session state and hands the client an ID; on reconnect the client presents it and the server skips Certificate/KeyExchange (1-RTT) — but this needs server-side storage per session. Session tickets (RFC 5077): the server encrypts the session state into an opaque ticket the CLIENT stores and presents on reconnect — no server-side storage, but the server must manage the ticket-encryption key.
8. After a successful handshake the server sends a NewSessionTicket; the client stores it and presents it as a Pre-Shared Key (PSK) in later ClientHellos. This skips certificate exchange and key-exchange crypto (1-RTT), and combined with 0-RTT enables near-zero-latency reconnection.

## Certificates, PKI & Chain of Trust
1. The chain of trust is the sequence of certificates from the server's end-entity cert up through one or more intermediate CAs to a root CA the client already trusts. Intermediates are used because the root CA's private key is catastrophic if compromised (the whole PKI collapses), so roots are kept offline in HSMs while intermediates do day-to-day signing and can be revoked without destroying the root.
2. Verification fails unless the client happens to already have the intermediate CA cached. The server MUST send the full chain (its cert + intermediates), everything except the root — the client supplies the trusted root itself.
3. (1) Verify the CA signature on the cert using the CA's public key; (2) walk the chain up to a trusted root; (3) check validity dates (now within notBefore/notAfter); (4) match the hostname to a SAN (or CN); (5) check revocation via OCSP/CRL; (6) check constraints (key usage, basic constraints, path length); (7) check any policies (e.g. EV).
4. Subject Alternative Names let one certificate cover multiple hostnames/IPs. Per RFC 6125, CN (Common Name) is deprecated for hostname matching — modern clients check SANs first and many ignore CN entirely.
5. CRL: the CA publishes a signed list of revoked serial numbers that clients download and cache (lists grow large, data goes stale). OCSP: the client queries a responder for a single cert's status (adds a round-trip and leaks browsing to the CA). OCSP stapling: the server pre-fetches its own signed OCSP response and attaches it to the handshake, so the client gets fresh proof with no extra round-trip. Critical for HFT because an inline OCSP lookup adds 50-200ms — catastrophic when microseconds matter; stapling moves that cost off the connection path.
6. Pinning restricts which certs a client accepts for a host, beyond normal chain validation. Types: pin the leaf cert (most restrictive, breaks on rotation), pin the intermediate CA (balance), or pin the public key/SPKI (survives cert renewal if the key is reused). HFT firms pin exchange certs so that even a compromised or rogue CA issuing a valid-looking cert for the exchange domain is rejected — defense-in-depth for order flow worth millions.
7. Only the trust model differs; the cryptography is identical. CA-signed certs inherit trust from a pre-installed root in the client's trust store. Self-signed certs (issuer = subject) are untrusted by default and require explicit out-of-band trust (manually adding them to the trust store).
8. For public-facing services (dashboards, APIs), yes. For internal trading infrastructure, no — HFT firms run their own internal PKI with longer-lived certs, hardware-backed (HSM) keys, and full control of the certificate lifecycle. This avoids dependence on an external CA and the renewal-automation failure risk on latency-critical paths.

## TLS Performance & Optimization
1. In a sub-100us-RTT datacenter the CPU cost of asymmetric crypto dominates, not the network. RSA-2048 signature verification (~0.5ms) is 5-10x the network RTT. ECDSA certificates (P-256 or Ed25519) verify 3-5x faster, so HFT firms prefer them.
2. AES-GCM depends on hardware AES-NI instructions; on CPUs without AES-NI (some ARM, older x86) AES falls back to slow, cache-timing-vulnerable table lookups. ChaCha20-Poly1305 uses only standard ALU ops, so it can be 3-5x faster there. (On AES-NI hardware — all HFT servers — AES-GCM wins.)
3. Kernel TLS moves record encryption/decryption into the kernel. Instead of encrypting in userspace (OpenSSL) then copying via a syscall into the kernel TCP stack, the app writes plaintext with a normal syscall and the kernel encrypts inline — saving one memory copy and context switch (~1-3us), enabling sendfile() zero-copy, and allowing NIC hardware TLS offload. (The handshake still runs in userspace; only record crypto is offloaded.)
4. Full handshake: 1-RTT (TLS 1.3) or 2-RTT (TLS 1.2). Session resumption via PSK: 1-RTT, and it skips certificate exchange and key-exchange crypto (~0.5ms saved). 0-RTT early data: 0-RTT for the first payload — but replay-unsafe, so idempotent requests only.
5. TLS wraps data in records (up to 16KB) with ~21-29 bytes of overhead each. Small records: worse overhead ratio but lower latency (the receiver can decrypt as soon as a record arrives). Large records: better throughput but higher latency (the receiver must wait for the whole record before decrypting). For latency-critical market data (100-500 byte messages), set record size = message size so each message is one record/one TCP segment, and pair it with TCP_NODELAY.
6. AES-NI is a set of x86 instructions (AESENC/AESDEC, AESKEYGENASSIST, PCLMULQDQ for GCM) that do AES in hardware: ~1-2 cycles/byte vs ~15-20 without (≈10x), plus it avoids cache-timing side channels. For a 200-byte message, ~25ns with AES-NI vs ~500ns without — at 10M msg/s that's the difference between 0.25s and 5s of CPU per second, making TLS overhead negligible. Its absence is a disqualifying hardware deficiency for HFT.
7. Maintain persistent connections but plan for reconnects (blips, exchange resets): (1) cache session tickets per exchange endpoint in memory; (2) pre-compute PSK binders during idle time; (3) on disconnect, immediately attempt PSK resumption (~0.5ms saved); (4) NEVER use 0-RTT for order flow (replay risk); (5) warm up connections during pre-market with dummy heartbeats.

## Network Attacks (MITM, Replay, DDoS)
1. The attacker floods SYNs and never sends the final ACK, so the server allocates a half-open TCB (~280-700 bytes) per SYN until the backlog fills and legitimate clients are dropped. SYN cookies defend by encoding the connection state into the SYN-ACK's initial sequence number (a hash of the 4-tuple + secret + timestamp) instead of allocating a TCB — state is reconstructed only when a valid ACK (ISN+1) returns. Trade-off: loses TCP options like window scaling and SACK.
2. ARP maps IP→MAC on a local segment and has NO authentication — any host can claim any IP. An attacker sends gratuitous ARP replies to both victim and gateway, poisoning their caches so all traffic flows through the attacker (MITM). Especially dangerous on a trading VLAN: orders can be redirected or market data intercepted/delayed, and even microseconds of MITM forwarding latency hits P&L — static ARP entries and Dynamic ARP Inspection (DAI) are mandatory.
3. The attacker triggers a resolver query for an uncached name, then floods forged responses spoofing the authoritative NS with guessed 16-bit transaction IDs and a malicious AUTHORITY/glue record; a match before the real reply poisons the cache. DNSSEC adds RRSIG cryptographic signatures over record sets, validated up a chain of trust from the root, so forged responses (lacking valid signatures) are rejected. DNSSEC does NOT encrypt queries — it provides only authentication and integrity (use DoH/DoT for confidentiality).
4. The attacker sends a small request to a reflector with the source IP spoofed as the victim; the reflector's much larger response floods the victim. Memcached is the worst: a ~15-byte request can yield a 750KB+ response (10,000-51,000x amplification) — the vector behind the 1.7 Tbps GitHub DDoS (2018). Defenses: BCP38 ingress filtering (stop spoofing), rate-limit/disable open UDP services.
5. MITM intercepts communication between two parties who think they're talking directly. SSL stripping: the attacker sits between client and server, speaking plain HTTP to the client while maintaining real HTTPS to the server, so the victim never gets an encrypted (or lock-icon) connection. Defense: HSTS (Strict-Transport-Security) forcing HTTPS, plus browser preloaded HSTS lists.
6. A replay attack captures a valid message and resends it to trigger a duplicate action. In TLS it shows up in 1.3 0-RTT early data, which lacks the full handshake's anti-replay guarantee (PSK only, no fresh server randomness). Defend by making 0-RTT data idempotent, using single-use session tickets / strike registers, and never sending non-idempotent operations (like orders) via 0-RTT.
7. L3/L4 volumetric (UDP flood, ICMP flood, amplification) → scrubbing, blackhole routing, rate limiting. L4 protocol (SYN flood, ACK flood, fragmentation) → SYN cookies, connection limits, stateful firewalls. L7 application (HTTP flood, Slowloris, DNS query flood) → WAF, CAPTCHA, behavioral analysis. (Slowloris holds many connections open with slow partial headers to exhaust the concurrent-connection limit.)
8. BGP has no authentication for route announcements, so any AS can announce any prefix. In a hijack, a rogue AS announces a more-specific sub-prefix (always preferred by longest-prefix match), pulling the victim's traffic to itself to intercept or drop. RPKI defends by cryptographically validating prefix-to-AS origin via signed ROAs (Route Origin Authorizations), so routers can reject invalid announcements.

## Firewalls, Stateful Inspection & NAT
1. A stateless packet filter examines each packet in isolation against a rule table (src/dst IP, ports, protocol, TCP flags) with no memory of connections — first match wins. A stateful firewall maintains a connection table (conntrack) tracking each connection's state, so it can associate return traffic with outgoing requests and fast-path established flows.
2. FTP uses a control channel (port 21) plus dynamically negotiated data-channel ports. A stateless filter can't predict those ports, forcing overly broad rules. A stateful firewall parses the PORT/PASV commands and opens the data-channel port dynamically as a RELATED connection.
3. NEW (first packet of a connection, e.g. TCP SYN), ESTABLISHED (part of an already-established connection), RELATED (tied to an existing one, e.g. an ICMP error or FTP data channel), and INVALID (matches no known connection — usually dropped).
4. Each tracked connection consumes ~300 bytes in the conntrack table (default max often ~65536 entries). An attacker sending packets from many src:port combinations fills the table, so legitimate new connections are dropped — for HFT that kills market-data feeds and order connections. Defenses: raise `nf_conntrack_max`, use the `raw` table to bypass conntrack for trusted trading traffic, or use hardware firewalls.
5. The `raw` table's NOTRACK target bypasses connection tracking entirely. For high-throughput market-data feeds (millions of packets/sec), conntrack adds measurable per-packet latency and risks table exhaustion; marking trusted exchange traffic NOTRACK cuts per-packet processing by ~1-3us.
6. SNAT (source NAT / masquerade) rewrites the source address/port of outbound packets so internal hosts share a public IP. DNAT (destination NAT / port forwarding) rewrites the destination to redirect inbound traffic to an internal host. Masquerade is SNAT that automatically uses the outgoing interface's (possibly dynamic/DHCP) IP.
7. NAT adds per-packet latency (table lookup + header rewrite, ~2-5us software), risks port exhaustion (65535 ports/IP), and breaks the end-to-end principle some trading protocols rely on — so HFT avoids it on trading paths. For multicast it's worse: multicast group addresses (224.0.0.0/4) have no NAT state, so most NAT devices simply drop multicast (unless configured with IGMP proxy/PIM), breaking market-data distribution. HFT uses routed multicast on flat, non-NAT networks.
8. Token bucket, for order throttling. Tokens accrue at a set rate and each order consumes one, so it permits bursts up to the bucket size (e.g. fire 10 orders when an opportunity appears) while capping the average rate — matching HFT's bursty order flow. Leaky bucket enforces a constant output rate (no bursts), which is for traffic shaping, not order submission. Exchanges typically use token bucket (e.g. 50 orders/s sustained, burst 200).

## Secure Network Design (Defense in Depth, Zero Trust, mTLS)
1. Defense in depth layers multiple independent security controls (physical, perimeter/DMZ, network segmentation, host hardening, data encryption, application checks, policy) so that failure or compromise of any one layer does not grant access to what the other layers protect. Core principle: each layer operates independently — no single failure is fatal.
2. (1) Fault isolation — a market-data storm can't flood the trading network; (2) security — a compromised feed handler can't directly reach the order gateway; (3) QoS — market data is high-bandwidth multicast while trading is low-latency unicast, different profiles; (4) easier per-segment monitoring/anomaly detection; (5) simpler regulatory audit trails per segment.
3. Zero trust eliminates implicit trust based on network location — every request is authenticated, authorized, and encrypted regardless of origin. The perimeter model trusts everything "inside" the firewall (flat, open internal network, unrestricted lateral movement); zero trust verifies identity, device health, and context on every per-session access request with least privilege.
4. (1) mTLS between all services — even on the same VLAN; (2) short-lived workload-identity certs (SPIFFE/SPIRE); (3) per-service authorization policies (OPA/Envoy); (4) no VPN, so no implicit trust from network location; (5) device attestation (TPM-based) for trading servers; (6) continuous monitoring of all service-to-service traffic. mTLS is the enforcement mechanism that authenticates BOTH ends of every connection; its ~50-100us handshake cost is amortized over the long-lived connections trading uses.
5. Mutual TLS authenticates BOTH parties: ordinary TLS only verifies the server via its certificate, while mTLS also requires the CLIENT to present a certificate the server validates. It's the basis of workload-to-workload zero trust. Latency cost is ~50-100us for the extra handshake, but amortized to near-zero over persistent trading connections.
6. Tunnel mode encapsulates the entire original IP packet inside a new outer IP header (used for site-to-site VPNs; ~50-70 bytes overhead; encapsulation helps NAT traversal). Transport mode keeps the original IP header and encrypts only the payload (used host-to-host; ~30-40 bytes overhead; problematic through NAT).
7. VPN adds encryption/decryption latency (~10-100us per packet depending on implementation), which is unacceptable on the critical path where strategies compete at microsecond granularity. Dedicated dark fiber or MPLS circuits give deterministic latency with no encryption overhead; VPN is reserved for management and non-latency-sensitive traffic.
8. MPLS forwards packets by short fixed 20-bit labels (push at ingress, swap at transit LSRs, pop at egress) instead of longest-prefix IP lookups, enabling traffic engineering. It's preferred for HFT cross-DC because it gives explicit path control and deterministic, low-variance latency (vs IP routing's re-convergence), plus Fast Reroute (~50ms failover) and per-LSP QoS/bandwidth guarantees.

# What happens in a TLS handshake?

## What the handshake is for

Three jobs, all before a single byte of application data moves:

1. **Authentication** — prove the server is who the name says it is. The server presents a certificate chain and signs something fresh with the matching private key. Client auth (mTLS) is optional and symmetric in mechanism.
2. **Key agreement** — derive a shared symmetric key over a channel a passive attacker is reading. Modern TLS does this with ephemeral Diffie-Hellman on an elliptic curve (ECDHE).
3. **Negotiation** — agree on protocol version, cipher suite, signature algorithms, and the application protocol (ALPN: `h2`, `http/1.1`).

The framing that matters: asymmetric crypto is expensive and runs **once**, at connection setup. After the handshake everything switches to a symmetric AEAD (AES-GCM or ChaCha20-Poly1305) that runs at hardware speed. So TLS cost is dominated by *handshakes per second*, not bytes per second — which is why connection reuse and resumption are the entire performance story.

## TLS 1.3 handshake, step by step

TLS 1.3 is the current default and the cleaner story, so lead with it.

**ClientHello.** Client sends: supported versions, an ordered cipher suite list (1.3 has only five), supported groups, signature algorithms, a 32-byte random, ALPN, SNI — and critically, a **key share**: an ephemeral ECDHE public key for the group it *guesses* the server will pick, almost always X25519. That guess is what removes a round trip. If the server wants a different group it responds `HelloRetryRequest` and you're back to 2-RTT.

SNI is the server hostname and it is sent **in the clear** — the client hasn't got a key yet. That's the entire motivation for ECH (Encrypted Client Hello), which encrypts the inner ClientHello under a key published in DNS.

**ServerHello.** Server picks the suite, sends its own key share and random. At this instant both sides can compute the ECDHE shared secret and run the key schedule. Everything after this point is encrypted.

**Server flight (encrypted).**
- `EncryptedExtensions` — ALPN result and other non-secret negotiation, now hidden from the wire.
- `Certificate` — the chain (leaf first, intermediates after; root omitted).
- `CertificateVerify` — a signature over the **handshake transcript hash** using the certificate's private key. This is the actual proof of possession. A stolen certificate without the key is useless.
- `Finished` — HMAC over the full transcript with a derived key. Proves nothing in the handshake was tampered with, including the version and cipher suite negotiation (downgrade protection).

**Client Finished**, and the client can send application data. **1-RTT.**

```
  Client                                        Server
    |------------- ClientHello ------------------->|   key_share, SNI, ALPN
    |                                              |
    |<------------ ServerHello --------------------|   key_share
    |<-- {EncryptedExtensions, Certificate,        |
    |     CertificateVerify, Finished} ------------|
    |                                              |
=== 1 RTT boundary — client may now send data ======
    |------------- {Finished} -------------------->|
    |------------- {Application Data} ------------>|
    |<------------ {Application Data} -------------|

  {} = encrypted
```

**0-RTT resumption.** On a later connection, the client can send a pre-shared key identity (from a `NewSessionTicket`) plus **early data** in the very first flight — zero round trips. The tradeoffs are real and interviewers push on them: early data is **not forward-secret** (it's encrypted under a key derived from the PSK, not a fresh ECDHE exchange) and it is **replayable**. Be precise about why: RFC 8446 §8 *requires* a server accepting early data to implement an anti-replay defense — single-use tickets, ClientHello recording, or `obfuscated_ticket_age` freshness checks — so it is not that no defense exists. It is that every one of those is per-terminator and very hard to make sound across a distributed fleet of edge nodes, so protection is best-effort. Hence the rule: only idempotent requests in 0-RTT, `GET` never `POST`. Cloudflare allows 0-RTT for GET/HEAD/OPTIONS with no query string, and the protocol-level tools are the `Early-Data: 1` request header and a `425 Too Early` response.

**Key schedule.** TLS 1.3 uses HKDF: `Extract` folds in the PSK and the ECDHE output, `Expand-Label` derives each key from the current secret plus a label plus the transcript hash. You get separate traffic secrets per direction (`client_application_traffic_secret`, `server_application_traffic_secret`), separate handshake and application secrets, and a resumption secret. Because the input is an *ephemeral* DH key that both sides discard, compromising the server's long-term private key later does not decrypt recorded sessions. That's **forward secrecy**, and in 1.3 it's not optional.

## How TLS 1.2 differed, and why 1.3 changed it

- **2-RTT.** ClientHello → ServerHello/Certificate/ServerKeyExchange/Done → ClientKeyExchange/ChangeCipherSpec/Finished → Finished. Only then data.
- **Static RSA key exchange.** The client encrypted the premaster secret to the server's RSA public key. No forward secrecy: an attacker who records traffic today and steals the private key in three years decrypts all of it retroactively. Removed in 1.3.
- **Cipher suite bloat.** Hundreds of suites, many with CBC, RC4, export-grade or NULL crypto, and the suite string bundled key exchange + auth + cipher + MAC. 1.3 has five AEAD-only suites and negotiates key exchange separately.
- **MAC-then-encrypt** with CBC, which produced a decade of padding-oracle and timing attacks: BEAST (CBC IV predictability), Lucky13 (MAC timing on padding), POODLE (SSLv3 padding, plus the downgrade dance). CRIME and BREACH exploited TLS/HTTP compression — 1.3 removed TLS-level compression entirely.
- **Renegotiation**, which had an authentication gap (CVE-2009-3555) and a DoS amplification angle. 1.3 removed it; key update is a dedicated one-way `KeyUpdate` message.
- **Cleartext handshake.** Certificate was visible on the wire in 1.2; in 1.3 it's encrypted, so a passive observer learns much less about who you're talking to (SNI aside).

## Certificate validation

This is the part candidates skip and interviewers care about. Getting a shared key is useless if you got it with an impostor.

- **Chain building** — leaf → intermediate(s) → a root in the local trust store. Chain building is a *search*, not a walk: there can be multiple valid paths (the Let's Encrypt DST Root expiry in 2021 broke clients that couldn't handle alternate paths).
- **Signature verification** at each link, plus the CA `basicConstraints: CA:TRUE` and `pathLen`.
- **Validity dates** on every cert in the chain, checked against local clock.
- **Hostname match** against the SAN extension. CN fallback is deprecated and removed in modern clients — a cert with only CN fails in Chrome and Go.
- **Key usage / EKU** — leaf must have `serverAuth`.
- **Revocation** — CRLs are large and stale; OCSP is a live lookup that leaks browsing history to the CA and adds latency, and clients soft-fail it (so an attacker who blocks OCSP wins). **OCSP stapling** won: the server fetches its own signed OCSP response and staples it into the handshake. No extra RTT, no privacy leak. Chrome largely gave up on OCSP entirely in favor of pushed CRL sets.
- **Certificate Transparency** — CAs log every issued cert to public append-only logs; browsers require SCTs. This is how mis-issuance gets caught after the fact, and it's what killed Symantec's CA business.
- **Name constraints** — lets a root restrict a subordinate CA to specific domains. Used for corporate/private CAs.

**Pinning** (HPKP, or app-level pinning) hardcodes an expected key. Mostly discouraged now: HPKP was withdrawn because a bad pin bricks your domain with no recovery. Mobile apps still pin, but with backup pins and a kill switch.

## Performance and operations

- **Session resumption**: 1.2 had session IDs (server-side cache, doesn't scale across a fleet without shared state) and session tickets (server encrypts state into a blob the client stores — needs synchronized ticket keys across all terminators, and rotated keys, or you lose forward secrecy). 1.3 unifies these as PSK.
- **TLS False Start** (1.2) let the client send app data with its Finished, saving an RTT — largely obsolete since 1.3 is 1-RTT natively.
- **Connection reuse** is the biggest lever. HTTP/2 multiplexes everything over one connection per origin; HTTP/1.1 keep-alive matters just as much. TLS cost is **per-origin**, so sharding assets across `img1/img2/img3.example.com` — a 1.1 optimization — actively hurts under 1.2/1.3.
- **Where latency shows up**: cold connections, high-RTT paths (mobile, cross-region), and short-lived clients — CLI tools, Lambda cold starts, health checkers. On a 200ms RTT link, a 1-RTT handshake plus TCP's own RTT is ~400ms before your request leaves.
- **Hardware/CPU**: AES-NI makes the bulk cipher near-free; the signature and ECDHE ops are the cost. Modern practice is terminating TLS at a proxy (nginx/Envoy/an LB) rather than dedicated offload cards.
- 0-RTT buys another RTT on resumption, at the replay/forward-secrecy cost above.

## Debugging it

```bash
# Full handshake dump. On OpenSSL 1.1.1+ SNI is sent automatically from the
# -connect host when it looks like a DNS name (-noservername suppresses it), so
# -servername is only REQUIRED when you connect by IP, or when you want to
# request a name different from the host you are connecting to. Keep the habit:
openssl s_client -connect example.com:443 -servername example.com </dev/null

# the case where it genuinely matters -- test one backend behind a vhost:
openssl s_client -connect 10.0.0.5:443 -servername www.example.com </dev/null

# See the chain the server actually sends (catches missing intermediates)
openssl s_client -connect example.com:443 -servername example.com -showcerts </dev/null

# Inspect a cert: dates, SANs, issuer, EKU
openssl x509 -in cert.pem -noout -text
openssl x509 -in cert.pem -noout -dates -subject -issuer

# Force a version to test old-client compatibility
openssl s_client -connect example.com:443 -servername example.com -tls1_2 </dev/null

# Check stapling
openssl s_client -connect example.com:443 -servername example.com -status </dev/null

curl -vI https://example.com                 # quick verdict + version + ALPN
nmap --script ssl-enum-ciphers -p 443 example.com   # what the server will actually accept
sudo tcpdump -i any -nn 'port 443' -w tls.pcap      # ClientHello/SNI only; rest is encrypted
```

On the capture: you can read the ClientHello, SNI, and (in 1.2) the certificate. In 1.3 everything after ServerHello is opaque — to decrypt in Wireshark you need the client to write `SSLKEYLOGFILE`.

Real failures, roughly in order of how often they bite:

- **Expired cert.** `openssl x509 -noout -dates`. Usually a dead renewal cron.
- **Missing intermediate.** The classic. Browsers cache intermediates from previous sites and fetch via AIA, so it "works in Chrome" — while `curl`, Java, Go, and Python fail. Always confirm with `-showcerts`, never with a browser.
- **SNI mismatch** — wrong `-servername`, or a client library that doesn't send SNI, landing you on the default vhost.
- **Clock skew** in a container or VM: a valid cert reads as not-yet-valid or expired.
- **Protocol/cipher mismatch** — old client (Java 7, ancient OpenSSL) against a TLS 1.2+ / modern-cipher-only server. `nmap --script ssl-enum-ciphers` shows the actual intersection.
- **Self-signed / unknown CA in a container** — the slim base image has no `ca-certificates` package. `x509: certificate signed by unknown authority` from a Go binary in Alpine is almost always this.

## What the interviewer is actually testing

- Do you understand **why** the handshake has the shape it has — that the key share in ClientHello is a latency optimization, that CertificateVerify (not the certificate itself) is the proof of identity, that forward secrecy comes from the ephemeral key being thrown away.
- Can you reason about **tradeoffs under pressure** — 0-RTT replay, pinning vs. availability, stapling vs. OCSP privacy — rather than reciting message names.
- Have you actually **operated** this: do you reach for `openssl s_client -showcerts` when someone says "it works in my browser but curl fails," and do you know why that specific asymmetry exists.
- Do you know where TLS cost really lives — handshakes per second, per-origin, cold connections — so you'd fix a latency problem with connection reuse and resumption rather than by turning down security.

# URL to Pixels, and DNS

## What happens when you type a URL into a browser and hit enter?

The honest framing to open with: this is a question about how many layers you can name and how deep you can go in each. Walk it in order, flag the branch points, and let the interviewer stop you where they care.

### 1. The omnibox decides what you even typed

Before anything network-related, the browser decides whether the string is a URL or a search query. `example.com/foo` is a navigation; `example com foo` goes to the default search engine. A bare single-label host like `wiki` is ambiguous — the browser may try DNS and fall back to search, which is why corporate intranet single-label hosts behave inconsistently.

Then it parses per the WHATWG URL spec into scheme, host, port, path, query, fragment:

```
https://user@example.com:8443/a/b?q=1&lang=en#section-3
scheme  userinfo  host     port path   query        fragment
```

Normalization happens here: lowercase the scheme and host, resolve `.`/`..` in the path, percent-encode illegal characters, drop the default port. **The fragment never leaves the browser** — it's client-side only, used for anchor scrolling and SPA routing. Never put anything server-relevant after `#`. It also isn't sent in the `Referer`.

Non-ASCII hosts get IDN/Punycode encoded: `münchen.de` → `xn--mnchen-3ya.de`. DNS is ASCII-only. The browser also applies homograph protection here — mixed-script labels that could spoof a known domain get displayed in raw Punycode.

### 2. HSTS — the upgrade that happens before any packet

If the host is on the HSTS preload list (compiled into the browser binary) or has a cached `Strict-Transport-Security` header from a prior visit, `http://` is rewritten to `https://` **in-process, before a single byte hits the wire**. That's the whole point: it kills the plaintext first request that SSLStrip-style attacks target. Mention this — most candidates go straight to DNS and skip it.

### 3. DNS resolution

Browser cache → OS cache → hosts file → recursive resolver → the iterative walk. Full detail in the next section; in a real interview I'd say "resolves to an IP, I can go deep on DNS if you want" and keep moving.

Note the browser may skip system DNS entirely if DoH is enabled (Chrome/Firefox will use the resolver's DoH endpoint), which is a real operational surprise when someone's `/etc/hosts` override doesn't take effect in the browser.

### 4. Transport connection

Classic path is TCP: SYN → SYN/ACK → ACK, one RTT before you can send anything. On a dual-stack host the browser runs **Happy Eyeballs** (RFC 8305): fire the AAAA connect first, start the A connect ~250ms later, take whichever completes first, cancel the other. This is why a broken IPv6 path degrades to "slightly slow" instead of "site is down."

If the origin advertised HTTP/3 (via `Alt-Svc` on a prior response, or an HTTPS/SVCB DNS record), the browser races QUIC over UDP/443 against TCP. QUIC folds the transport and crypto handshakes together: 1-RTT for a new server, **0-RTT** when resuming with a cached ticket — request bytes ride along with the first flight. QUIC also fixes TCP head-of-line blocking, since each stream is independently ordered.

### 5. TLS handshake

ClientHello with supported ciphers, key share, SNI (so the server knows which cert to present on a shared IP), and the **ALPN** list — typically `h2, http/1.1`. Server responds with its chosen suite, cert chain, and the negotiated protocol; TLS 1.3 completes in one round trip, or zero on resumption. The browser validates the chain to a trusted root, checks hostname, validity, and revocation (OCSP stapling / CRLite). ALPN is the mechanism that picks HTTP/2 — there's no in-band upgrade dance over TLS. Deeper TLS detail lives in the sibling file.

### 6. The HTTP request

```
GET /a/b?q=1 HTTP/1.1
Host: example.com
Accept-Encoding: gzip, br, zstd
Cookie: session=...
```

`Host` is mandatory in HTTP/1.1 because virtual hosting means one IP serves many sites — the server has no other way to know which one you want. In HTTP/2 it's the `:authority` pseudo-header. Cookies are attached per the domain/path/`SameSite`/`Secure` rules. `Accept-Encoding` sets up compression negotiation.

Connection reuse matters more than the request itself. HTTP/1.1 keep-alive reuses a socket serially and browsers open ~6 parallel connections per origin. HTTP/2 multiplexes all streams over one connection with HPACK header compression and per-stream flow control — so the 6-connection limit and domain sharding both become obsolete (and sharding becomes actively harmful, since each extra origin costs a fresh DNS + TCP + TLS round trip).

### 7. Server side

The IP you connected to is almost never the app. Typical chain: CDN/anycast edge → load balancer → reverse proxy (nginx/Envoy) → app server → cache (Redis) → database. TLS usually terminates at the edge or LB; the internal hop is plaintext HTTP or a separate mTLS session. If the CDN has a fresh cached object, it's served at the edge and the origin never hears about it. Otherwise: cache miss → origin fetch (possibly with request coalescing so a thundering herd becomes one origin request) → app handler → DB query → render/serialize.

### 8. The response

Status line, headers, body. The pieces worth naming:

- `Cache-Control: max-age`, `s-maxage`, `no-cache` vs `no-store`, `immutable`, `stale-while-revalidate`
- `ETag` / `Last-Modified`; the browser revalidates with `If-None-Match` / `If-Modified-Since` and a match returns **304 Not Modified** with no body
- `Content-Encoding: br`/`gzip` — compression negotiated from `Accept-Encoding`
- Security headers: `Strict-Transport-Security`, `Content-Security-Policy`, `X-Content-Type-Options`
- Redirects (301/302/307/308) restart from step 3 if the host changed

### 9. Rendering

The pipeline: **HTML parse → DOM**, **CSS parse → CSSOM**, combine into the **render tree** (only visible nodes), then **layout/reflow** (geometry), **paint** (fill layers), **composite** (GPU-assemble layers to a frame).

The performance-relevant facts:

- **CSS is render-blocking.** You can't paint without CSSOM, or you'd flash unstyled content.
- **A synchronous `<script>` blocks the parser** — it may `document.write`, so parsing halts until the script downloads and executes. `defer` downloads in parallel and executes in order after parse; `async` executes whenever it lands, out of order. `type="module"` is deferred by default.
- The **preload scanner** is a second, lightweight parser that races ahead of the blocked main parser to spot `<img>`, `<link>`, `<script>` URLs and start those fetches early. This is why hiding resources inside JS-injected tags is slower than putting them in markup.
- Every subresource — CSS, JS, fonts, images, XHR — repeats the whole cycle from DNS onward (minus DNS/TCP/TLS if the origin is already connected).

### 10. Script execution and load events

JS runs, frameworks hydrate the server-rendered HTML by attaching event listeners to existing DOM. `DOMContentLoaded` fires when HTML is parsed and deferred scripts have run — no waiting on images. `load` fires when every subresource is done. Modern perf work targets neither; it targets LCP, CLS, and INP.

### What to add unprompted

- DNS + TCP + TLS is a **one-time per-origin** cost — roughly 3 RTTs before the first byte of application data. On a 150ms mobile RTT that's half a second of nothing. Connection pooling and `preconnect` are how you claw it back.
- Every additional origin re-pays it. Third-party tags are usually the real LCP problem.
- p99 latency is almost never the app handler. It's DNS timeouts falling back after 5s, TLS session cache misses, TCP retransmits from packet loss, or a cold CDN edge. Say where you'd look and name the tool: `curl -w` timing breakdown, Chrome DevTools' network waterfall phases, server-side traces.

## How does DNS resolution happen?

### The lookup order before any packet leaves

1. **Browser's own DNS cache** — Chrome keeps one (`chrome://net-internals/#dns`), separate from the OS, with its own TTL handling.
2. **OS resolver cache** — `systemd-resolved`, `nscd`, or macOS `mDNSResponder`.
3. **`/etc/hosts`** — static overrides.
4. **`/etc/nsswitch.conf`** decides the order of all of the above: `hosts: files mdns4_minimal dns`. This file is why `hosts` entries win, and why mDNS/`.local` can intercept.
5. **Stub resolver** in libc (`getaddrinfo`) sends one query to the configured recursive resolver from `/etc/resolv.conf`.

### Recursive vs iterative — say this explicitly

Your machine's stub resolver asks **one** question and expects a **final answer**: "what is the A record for example.com?" It does no walking. The **recursive resolver** (8.8.8.8, 1.1.1.1, your ISP's, your VPC resolver) is the one that performs the **iterative** walk on your behalf. Candidates constantly describe their laptop querying the root servers — it doesn't. Getting this right is the single clearest signal on this question.

### The iterative walk

Assume a cold cache for `www.example.com`:

1. Resolver asks a **root server**. There are 13 root server *identities* (`a.root-servers.net` … `m`), not 13 machines — each is anycast to hundreds of physical instances worldwide. Root returns a **referral**: NS records for `.com` plus **glue** A/AAAA records for those nameservers (needed to avoid a chicken-and-egg lookup).
2. Resolver asks a **`.com` TLD server**. Another referral: the NS records for `example.com`.
3. Resolver asks the **authoritative nameserver** for `example.com`. This one returns the actual A/AAAA record with the `AA` (authoritative answer) bit set.
4. Resolver caches every step and returns the answer to your stub.

Key point: steps 1 and 2 return referrals, not answers. Only the authoritative server answers.

### Caching and TTL

Every layer caches, keyed on TTL from the record owner. Root and TLD referrals are cached for days, so in practice the walk starts at step 3 or is skipped entirely. **Negative caching** is real too: NXDOMAIN and NODATA responses are cached for the minimum of the SOA `minimum` field and the SOA record's TTL (RFC 2308). This is why a typo'd hostname stays broken for a bit even after you fix the zone — and why lowering TTL *before* a planned migration is the standard playbook.

### Record types worth naming

- **A** / **AAAA** — IPv4 / IPv6 address
- **CNAME** — alias to another name. Can't coexist with other records at the same name, which means **it can't sit at a zone apex** (the apex must have SOA and NS). Providers work around this with non-standard **ALIAS/ANAME** records or CNAME flattening.
- **MX** — mail exchangers with priority
- **TXT** — SPF/DKIM/DMARC, domain-ownership verification
- **NS** — delegation; **SOA** — zone authority and negative-cache timing
- **SRV** — service/port discovery (SIP, XMPP, Kubernetes)
- **CAA** — which CAs may issue certs for this domain
- **HTTPS/SVCB** — modern; advertises HTTP/3 support and ECH before the first connection

### Transport

Classic DNS is UDP/53 with a 512-byte payload limit. **EDNS0** (RFC 6891) advertises a larger buffer, typically 1232 bytes to stay under common MTUs and avoid IP fragmentation. If a response still won't fit, the server sets the **TC (truncated) bit** and the resolver retries over **TCP/53**. Zone transfers (AXFR/IXFR) always use TCP. Encrypted variants: **DoT** on TCP/853, **DoH** over HTTPS/443 (indistinguishable from web traffic, which is exactly the argument both for and against it), and DoQ over QUIC.

### Security

DNS is unauthenticated UDP, so off-path spoofing is the classic attack. The **Kaminsky attack** (2008) let an attacker poison a resolver's cache by flooding forged responses for random subdomains, racing the real answer — the forged referral in the authority section poisons the whole zone. The mitigation was **source-port randomization** plus 0x20 query-name case randomization, which raised the entropy from 16 bits to ~32. **DNSSEC** signs records so resolvers can validate a chain of trust from the root. Adoption is partial because it's operationally brittle (key rollovers break zones), adds response size and thus fragmentation/TCP fallback, and DoT/DoH addressed the more common client-side threat model with far less pain.

### Operational commands

```bash
dig +trace example.com          # watch the full iterative walk, root -> TLD -> authoritative
dig @8.8.8.8 example.com        # bypass local config, ask a specific resolver
dig +short example.com A        # just the answer
dig example.com MX +noall +answer
dig -x 93.184.216.34            # reverse lookup via in-addr.arpa
host example.com                # quick -- but a BIND tool, so it bypasses NSS exactly like dig
getent hosts example.com        # THIS is the NSS path: /etc/hosts + nsswitch.conf
nslookup example.com            # legacy but universally present
resolvectl status               # systemd-resolved: per-link resolvers, DNSSEC state
resolvectl query example.com    # goes through the NSS/stub path
```

Run `dig +trace` once against a real domain — seeing the referral chain print out is worth more than any diagram.

Important gotcha to volunteer: **`ping` uses the NSS path** (`/etc/hosts`, `nsswitch.conf`, systemd-resolved), while **`dig` talks to the resolver directly over the wire**. That's why `ping` and `dig` can disagree — hosts-file overrides, `/etc/nsswitch.conf` ordering, split-horizon per-link DNS, or a `.local` mDNS intercept will show up in one and not the other. When a hostname "resolves for the app but not for dig," this is nearly always why.

### How does this scale

- **Anycast**: the same IP announced from many locations via BGP; packets go to the topologically nearest instance. Roots, TLDs, and every large CDN use it.
- **GeoDNS**: the authoritative server returns different A records depending on the resolver's source IP or **EDNS Client Subnet**, steering users to a nearby region. It's coarse — you're locating the resolver, not the user, which is why public DNS can send you to the wrong region without ECS.
- **Low-TTL load balancing**: 30–60s TTLs let you shift traffic or drain a region by editing DNS. It's a blunt instrument — clients and Java's default JVM caching ignore TTLs — so treat it as a slow control plane, not a failover mechanism. Real failover is anycast withdrawal or LB health checks.

## What the interviewer is actually testing

- **This is a breadth probe, not a depth probe — until it becomes one.** The winning move is to walk all ten stages briskly while dropping a concrete, specific detail at each layer (Happy Eyeballs, ALPN, the preload scanner, the TC bit). That signals you can go deeper anywhere, and lets the interviewer pick the branch they actually want. Don't rabbit-hole on TLS unprompted and run out of clock before you reach rendering.
- **Whether you know the boundaries between layers.** Fragment never leaves the browser. Stub asks one question, resolver walks iteratively. `Host` header exists because of virtual hosting. These are the details that separate "read a blog post" from "debugged this in production."
- **Whether you think in round trips and caches.** A senior answer converts every stage into "how many RTTs, what's cached, what's the cost on a cold connection." That's the framing that makes you useful on a latency incident.
- **Whether you can name the tool for each layer.** `dig +trace`, `curl -w`, `resolvectl status`, DevTools waterfall, `ss -tn`. Interviewers read tool fluency as proof you've done this rather than memorized it.

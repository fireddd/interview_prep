# Interview Questions — phase8_security_tls

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "What happens when your conntrack table fills up? How do you avoid it?" — Citadel (Day 62)
- "Walk through the TLS 1.3 handshake step by step. How many round trips does it take vs TLS 1.2?" — Jane Street (Day 58)
- "When would you use TLS on trading connections vs relying on physical network isolation in a co-lo?" — HRT (Day 63)
- "What is kernel TLS (kTLS) and how does it reduce encryption overhead compared to userspace TLS?" — Jump Trading (Day 60)
- "How does a SYN flood attack work and what defenses can you deploy without adding latency to legitimate connections?" — Citadel (Day 61)
- "Explain certificate pinning. Why might an exchange gateway use it and what operational challenges does it create?" — Tower Research (Day 59)
- "What's the performance difference between AES-GCM and ChaCha20-Poly1305? When would you choose each?" — Two Sigma (Day 57)
- "Design network segmentation for a trading firm's co-lo rack. What traffic should be isolated and how?" — Citadel (Day 63)
- "How does ARP spoofing work? In a shared co-lo environment, what prevents another tenant from intercepting your traffic?" — Optiver/IMC (Day 61)
- "What is IPsec and when would you use it for exchange connectivity vs private MPLS circuits?" — DRW (Day 63)
- "In an NSE co-lo environment, all servers are on the same private Layer 2 network. Do you still need TLS for order entry? What attack vectors exist even on a private co-lo network?" — Graviton (Day 60, 63)
- "How do you secure FIX connections to an exchange that requires TLS? What's the handshake latency overhead and how do you minimize it with session resumption?" — Alphagrep (Day 58, 60)
- "What is the performance cost of iptables/nftables on the fast path? How do you implement packet filtering without kernel firewall overhead?" — Quantbox (Day 62)
- "Compare TLS 1.3 handshake latency with TCP Fast Open + TLS session resumption. What's the minimum number of round trips to establish a secure connection?" — Quadeye (Day 58, 60)
- "Design network segmentation for a co-lo rack where you need strict isolation between market data ingestion, strategy computation, and order submission. What firewall rules, VLANs, and ACLs do you use?" — NK Securities (Day 62-63)
- "In a co-located environment receiving OPRA feeds, what network security threats exist even on a private network? How do you protect options market data without adding latency?" — SIG (Day 61, 63)
- "How do you design encrypted inter-datacenter links that minimize latency overhead? Compare TLS, IPsec, and MACsec for a high-throughput research data pipeline." — DE Shaw (Day 58, 63)
- "Design a zero-trust network architecture for a trading firm with both cloud and co-lo components. How do you handle authentication and authorization at each network boundary?" — Point72 (Day 63)
- "How do you implement encryption at rest and in transit for a distributed storage system without significantly impacting replication throughput? What's the CPU cost of AES-NI?" — Rubrik (Day 57, 60)
- "Calculate the exact byte overhead and latency TLS 1.3 adds to a 100-byte order message round trip. Break it down into handshake cost, record layer framing, and symmetric encryption time." — Five Rings Capital (Day 58, 60)
- "How do you secure the network boundary between cloud research infrastructure and co-lo execution? Compare VPN, direct connect with MACsec, and application-level TLS for different traffic classes." — Squarepoint Capital (Day 63)
- "In a shared co-lo facility, what Layer 2 and Layer 3 security measures protect your exchange connectivity from other tenants? What threat model do you consider beyond standard network isolation?" — Headlands Technologies (Day 61, 63)
- "How do you design certificate management and TLS rotation for FIX connections to 6 European exchanges, each with different TLS requirements and certificate authorities, without causing connection drops?" — Flow Traders (Day 59-60)
- "Design a network security architecture for a research infrastructure where hundreds of researchers need access to market data and computing resources. How do you balance security with usability at scale?" — AQR Capital Management (Day 63)
- "How do you design a unified security policy for exchange connections spanning European and Asian jurisdictions with different regulatory requirements for data encryption and network isolation?" — QRT (Day 63)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point. Items with a ↳ Src link trace to a specific Medium interview write-up._

- "These merchants are giving us arbitrary URLs to send POST requests to. Some of them might be malicious. How do you prevent a merchant from using our webhook system to scan our internal network?" — Stripe (verbatim, SD onsite)
  - ↳ Twist: identify it as SSRF — resolve the hostname and reject any answer in a private/reserved range (10.0.0.0/8, 172.16-31, 192.168, 127.0.0.0/8, 169.254.0.0/16, ::1, etc.); allow only public routable addresses.
  - ↳ Twist (verbatim DNS-rebinding follow-up): "What if they give us a domain that initially resolves to a public IP, but has a very short DNS time-to-live? Our validator checks it and sees a public IP. Then our worker goes to make the HTTP request a second later, the DNS resolves again, and this time it returns an internal IP address?" — that's a TOCTOU / DNS-rebinding hole.
  - ↳ Lesson: resolve the IP once at validation time, force the HTTP client to connect to that exact validated IP, and pass the original domain only in the `Host` header — never re-resolve between check and connect. The candidate who couldn't name DNS rebinding was rejected.
  - ↳ Src: [Every Question I was asked in Stripe's System Design Interview](https://medium.com/@emilyhustlenyc/every-question-i-was-asked-in-stripes-system-design-interview-f6f19c2e62d6)
- "Walk through the TLS 1.3 handshake, then explain session resumption and mTLS. Where in a payments/control-plane path does each matter?" — Stripe / Databricks (Day 58-60)
  - ↳ Twist: TLS 1.3 is 1-RTT (vs 2 for 1.2); resumption via PSK / 0-RTT drops it toward 0-RTT on reconnect but 0-RTT is replayable so it's unsafe for non-idempotent requests; mTLS (both sides present certs) is how a data-plane node proves its identity to the control plane — discuss cert rotation without dropping live connections.

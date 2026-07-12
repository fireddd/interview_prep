# Interview Questions — phase4_tcp

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Explain TCP congestion control end to end. Draw the cwnd graph." — Jane Street (Day 27-28)
- "What is the Nagle/delayed-ACK interaction problem? How do you fix it?" — Jane Street (Day 29)
- "Why is TIME_WAIT necessary? What problems does it cause at scale?" — Jane Street (Day 25)
- "Explain the TCP state machine. What happens during simultaneous close?" — Two Sigma (Day 25)
- "How do you tune TCP for a high-throughput, low-latency connection?" — Two Sigma (Day 31)
- "What does TCP_NODELAY do?" — Common across firms (Day 29)
- "Explain the 3-way handshake." — Common across firms (Day 24)
- "Compare TCP and UDP for order flow vs market data. Why the split?" — Tower Research (Day 23-32 + Phase 5)
- "What's the difference between SO_SNDBUF and TCP_WMEM? When would you tune each?" — HRT (Day 31)
- "A trader reports that order acknowledgements are arriving in bursts. What TCP mechanism might cause this and how do you fix it?" — Jump Trading (Day 29)
- "Explain TCP SACK and DSACK. Why are they important for retransmission performance?" — Two Sigma (Day 32)
- "What is TCP_QUICKACK and when would you use it in a trading system?" — HRT (Day 31)
- "How does TCP Fast Open save latency on reconnects? What are the security implications?" — Citadel (Day 32)
- "You notice a TCP connection to an exchange is only using half the available bandwidth. Walk through your debugging process." — Jane Street (Day 26-31)
- "What's the difference between TCP_CORK and TCP_NODELAY? Can you use both on the same socket?" — Tower Research (Day 31)
- "Explain SYN cookies. Why might an exchange gateway use them under load?" — DRW (Day 24)
- "How does the RTO (retransmission timeout) affect trading during packet loss? How is RTO calculated?" — Virtu (Day 30)
- "You're building the TCP order entry path to NSE. List every socket option you'd set and every sysctl you'd tune. Explain why each one matters for latency." — Graviton (Day 29, 31)
- "A trader complains that the first few orders after a reconnect to the exchange are slow. Explain the TCP mechanism causing this and how you'd mitigate it." — Alphagrep (Day 27)
- "Implement a non-blocking TCP client that connects to an exchange, sends an order, and handles partial sends/receives correctly." — Quantbox (Day 23-31)
- "Explain the interaction between Nagle's algorithm and delayed ACKs. You see 40ms spikes on an order path — walk through your diagnosis." — Quadeye (Day 29)
- "How do you measure TCP round-trip time for a connection to the exchange? What's the difference between smoothed RTT and RTT variance, and how do they affect RTO?" — NK Securities (Day 30)
- "Design a TCP connection management layer for a system that maintains persistent connections to 20 exchange gateways across multiple regions. How do you handle reconnection, health checking, and failover?" — WorldQuant (Day 25, 30, 31)
- "Explain the TCP/UDP tradeoff for options market data vs order entry. Under what circumstances would you choose TCP for a market data feed?" — SIG (Day 23-32)
- "Describe how TCP's congestion control interacts with high-throughput data pipelines. How would you tune TCP for a bulk transfer of historical market data between data centers?" — DE Shaw (Day 27-28, 31)
- "A monitoring system reports intermittent TCP retransmissions on an exchange connection. Walk through your complete diagnostic process from packet capture to root cause." — Point72 (Day 30)
- "How do you tune TCP for large-scale data replication across wide-area networks? What's the impact of bandwidth-delay product on throughput and how do you calculate optimal buffer sizes?" — Rubrik (Day 26, 31)
- "You're building the TCP order entry path to CME. List the exact sequence of setsockopt calls you'd make, in order, and explain why each one matters for latency." — Akuna Capital (Day 29, 31)
- "Draw the complete TCP state machine from memory. What happens if a FIN is lost during teardown? Walk through every timer involved in connection close, including TIME_WAIT." — Five Rings Capital (Day 25, 30)
- "How do you tune TCP for replicating strategy signals and position data between a co-lo in NY and a cloud research environment in another region? What's the impact of bandwidth-delay product on window sizing?" — Squarepoint Capital (Day 26, 31)
- "For an ultra-low-latency order entry path to an exchange, list every TCP socket option and sysctl parameter you'd set. How does TCP_NODELAY interact with your application's message batching strategy?" — Headlands Technologies (Day 29, 31)
- "You maintain persistent TCP/FIX connections to 6 European exchanges. Design your TCP keepalive and timeout strategy to detect stale connections within 100ms without generating false positives across venues with different response characteristics." — Flow Traders (Day 30)
- "How do you tune TCP for maximum throughput on a high-bandwidth data pipeline transferring terabytes of market data daily between data centers? Compare Cubic vs BBR for this use case." — AQR Capital Management (Day 27-28, 31)
- "How does TCP tuning differ for exchange connections with varying RTT profiles — e.g., 50μs within a London co-lo vs 2ms to a Singapore exchange? What parameters must change and why?" — QRT (Day 26, 31)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point. Items with a ↳ Src link trace to a specific Medium interview write-up._

- "You're on the order-entry hot path. Why disable Nagle's algorithm, and what goes wrong if the peer still has delayed ACK enabled?" — HFT (Optiver / IMC / HRT) (Day 29)
  - ↳ Twist: name the Nagle × delayed-ACK deadlock (a small write is held until an ACK returns, the ACK is held waiting to piggyback on a response → ~40ms stall); set TCP_NODELAY on the send side and TCP_QUICKACK on the receive side; contrast with TCP_CORK for deliberately batching non-latency-sensitive writes.
- "For a webhook/order dispatcher that opens many short-lived outbound connections, walk through connection reuse, TCP_NODELAY, and TLS session resumption. Where does per-request latency actually go?" — Stripe (Day 29, 31)
  - ↳ Twist: keep-alive / connection pooling to amortize the handshake, TCP_NODELAY so small POST bodies aren't held, and slow-start restart on idle connections — the handshake + slow-start cost dominates on cold connections, so reuse beats micro-tuning.
- "Merchant B's server accepts the connection and then just hangs — it takes 30 seconds for the request to time out. If they generate thousands of events, what happens to healthy Merchant C who is just waiting on a single password-reset webhook?" — Stripe (verbatim, SD onsite)
  - ↳ Twist: a fixed worker pool gets saturated by slow 30-second timeouts → head-of-line blocking starves healthy tenants. Fixes: aggressive connect/read timeouts (the candidate proposed 2s but couldn't articulate the full fix), per-merchant circuit breakers, tenant isolation, and dedicated slow/delayed queues (backpressure) so one dead endpoint can't consume every delivery worker.
  - ↳ Src: [Every Question I was asked in Stripe's System Design Interview](https://medium.com/@emilyhustlenyc/every-question-i-was-asked-in-stripes-system-design-interview-f6f19c2e62d6)

# Interview Questions — phase7_socket_programming

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Explain how epoll works internally. Edge-triggered vs level-triggered?" — Jane Street (Day 53)
- "How does epoll work?" — Common across firms (Day 53)
- "Implement an epoll-based TCP server." — Citadel (Day 53)
- "What socket options do you set on a UDP multicast receiver in a low-latency system?" — HRT (Day 54)
- "Build a zero-copy file transfer using sendfile." — Tower Research (Day 55)
- "How do you set up a UDP multicast receiver? Walk through the socket calls." — DRW (Day 50)
- "What's the difference between blocking and non-blocking connect()? How do you handle EINPROGRESS?" — Jump Trading (Day 51)
- "Explain scatter-gather I/O (readv/writev). Why is it useful for sending protocol headers + payload without copying?" — HRT (Day 55)
- "How do you implement a non-blocking TCP connect with timeout using epoll?" — Citadel (Day 51-53)
- "What is SO_TIMESTAMP and how do you retrieve kernel receive timestamps from ancillary data (cmsg)?" — HRT (Day 54-55)
- "Compare select, poll, and epoll. At what connection count does each approach break down and why?" — Two Sigma (Day 52-53)
- "How would you design a connection pool that pre-connects to 5 exchanges and handles reconnection with exponential backoff?" — Virtu (Day 56)
- "What is SO_REUSEPORT and how can it be used to load-balance incoming connections across multiple receiver processes?" — Jump Trading (Day 54)
- "You call send() and it returns fewer bytes than you passed. What happened and how do you handle it correctly?" — Jane Street (Day 49)
- "Write a raw socket program that receives UDP multicast packets, timestamps them with SO_TIMESTAMPING, and parses a binary market data protocol — all without any blocking calls." — Graviton (Day 50, 54-55)
- "How do you set up a non-blocking TCP connection to an exchange with a custom timeout? Walk through the socket calls, including handling EINPROGRESS with epoll." — Alphagrep (Day 51, 53)
- "Implement an event-driven server using epoll that handles both TCP order connections and UDP multicast market data on the same event loop. How do you prioritize market data over order acknowledgements?" — Quantbox (Day 52-53)
- "What is SO_BUSY_POLL and how does it interact with epoll? When would you use busy polling on a market data socket vs relying on interrupt-driven epoll?" — Quadeye (Day 53-54)
- "Explain the difference between SO_TIMESTAMP, SO_TIMESTAMPNS, and hardware timestamps via SO_TIMESTAMPING. Implement a receiver that extracts kernel receive timestamps from cmsg." — NK Securities (Day 54-55)
- "Design a connection pooling and health-check system for a distributed application that connects to 50 backend services. How do you handle stale connections, reconnection storms, and load balancing?" — WorldQuant (Day 56)
- "How would you implement a UDP multicast receiver for all 48 OPRA channels that processes them on a single event loop without blocking? What's your strategy for prioritizing channels?" — SIG (Day 50, 52-53)
- "Design a connection management system that maintains persistent TCP connections to 10 exchanges with automatic failover, health checking, and load-balanced reconnection." — DE Shaw (Day 56)
- "How do you implement health-check probes for exchange connections that detect issues within 100ms without adding overhead to the trading path?" — Point72 (Day 56)
- "Implement a non-blocking RPC client that handles request pipelining, timeouts, and backpressure. How do you manage send and receive buffers to avoid head-of-line blocking?" — Rubrik (Day 49, 51, 53)
- "Write a socket program that joins CME multicast groups, sets all necessary socket options for low-latency reception, and processes market data with SO_BUSY_POLL. Show every setsockopt call." — Akuna Capital (Day 50, 54)
- "What is the exact sequence of system calls from socket creation to receiving the first UDP multicast packet? What can go wrong at each step and how do you handle each failure mode?" — Five Rings Capital (Day 48-50)
- "Design a connection management system for a hybrid cloud-colo architecture where research processes in the cloud need low-overhead access to market data in co-lo. What socket options and connection strategies do you use at the boundary?" — Squarepoint Capital (Day 56)
- "What is the difference between SO_BUSY_POLL and busy-waiting in userspace on a raw socket? For an ultra-low-latency market data path, when would you choose each approach and what are the CPU tradeoffs?" — Headlands Technologies (Day 54)
- "Implement an event loop that manages TCP/FIX connections to 6 European exchanges and UDP multicast receivers for their market data feeds simultaneously. How do you prioritize events when multiple exchanges fire at once?" — Flow Traders (Day 52-53)
- "Design a socket-level monitoring framework that tracks connection health, throughput, and error rates across thousands of connections in a distributed research infrastructure without impacting application performance." — AQR Capital Management (Day 56)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point._

- "You need to hold ~1M persistent connections for real-time location updates. How do you scale that across a fleet of gateway servers, and how does a backend service find the right server to push to a given user?" — Uber (Day 52-53, 56)
  - ↳ Twist: an epoll/event-loop per gateway box holds tens of thousands of sockets, but the hard part is the routing layer — a connection-manager registry maps user → gateway instance so a dispatch event reaches the one box that owns that socket; handle reconnect churn (a dropped phone re-registers on a different box) and thundering-herd reconnect storms.
- "A single gateway process must service both order-entry TCP sockets and market-data UDP sockets on one event loop. How do you keep a burst of order acks from delaying market data?" — HFT (Day 52-53)
  - ↳ Twist: prioritize readiness handling (drain the market-data fd first each loop iteration), or isolate the hot feed onto a busy-polled socket / dedicated core so it never queues behind the TCP path.

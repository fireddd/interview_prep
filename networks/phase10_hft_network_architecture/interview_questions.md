# Interview Questions — phase10_hft_network_architecture

_Networks curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "Design a network architecture for a multi-strategy firm with 5 exchange connections." — Citadel (Day 73-78)
- "Design exchange connectivity with sub-second failover and no duplicate orders." — Jump Trading (Day 77)
- "How do you design rack layout in a co-location facility to minimize cable length to the exchange matching engine?" — HRT (Day 74)
- "Explain A/B feed connectivity. Why do exchanges provide redundant feeds and how do you arbitrate between them?" — Virtu (Day 73)
- "What is smart order routing? How do you select the best venue for an order based on latency, fees, and liquidity?" — Two Sigma (Day 76)
- "Design a feed handler architecture that normalizes market data from 5 different exchanges into a common internal format." — Virtu (Day 75)
- "What are the latency characteristics of microwave vs millimeter wave vs fiber for cross-exchange links? When is each used?" — Jump Trading (Day 78)
- "How do you implement gateway failover without sending duplicate orders? Walk through sequence number management." — Jane Street (Day 77)
- "What is a drop copy and why is it important for risk management and reconciliation?" — DRW (Day 76)
- "Compare active-active vs active-passive failover for exchange connections. What are the tradeoffs in complexity and failover time?" — Tower Research (Day 77)
- "Design the monitoring and alerting system for a co-located trading infrastructure. What metrics do you track and what latency budget can the monitoring consume?" — Citadel (Day 73-78)
- "Design the complete network architecture for a co-lo setup at NSE: rack layout, switch topology, NIC selection, cable lengths, multicast feed ingestion via DPDK, and TCP order entry. How do you minimize the total tick-to-trade latency?" — Graviton (Day 73-78)
- "You're setting up exchange connectivity to both NSE and BSE from the same co-lo facility. Design the A/B feed architecture, failover mechanism, and order routing topology." — Alphagrep (Day 73, 75, 77)
- "Design a feed handler that normalizes binary market data from NSE, BSE, and SGX into a common internal format. What protocol do you use for internal distribution and why?" — Quantbox (Day 75-76)
- "How do you design rack layout to minimize cable length to the exchange cross-connect? What's the latency difference between a 1m and 5m cable at 10G?" — Quadeye (Day 74)
- "Design a market data system that receives feeds from 3 Indian exchanges (NSE, BSE, MCX), detects arbitrage opportunities across them, and routes orders back. What are the latency constraints at each hop?" — NK Securities (Day 73-78)
- "Design the network architecture for a globally distributed research platform that collects market data from 20 exchanges, processes it in a central data center, and serves results via API to researchers in 5 offices." — WorldQuant (Day 73-78)
- "Design the network architecture for receiving all 48 OPRA channels at a co-lo facility. How do you handle the aggregate bandwidth and processing requirements of the full US options market data feed?" — SIG (Day 73-75)
- "Design a globally distributed trading infrastructure where research runs in one location and execution in another. How do you architect the network to minimize the impact of geographic distance on strategy signals?" — DE Shaw (Day 73-78)
- "Design a hybrid cloud-colo architecture where quantitative research runs in the cloud but execution happens in co-lo. What are the networking challenges at the boundary and how do you solve them?" — Point72 (Day 73-78)
- "How does network partition handling differ between consensus-based (Raft/Paxos) and eventual-consistency storage systems? Design the partition detection and recovery mechanism for a geo-distributed cluster." — Rubrik (Day 77)
- "Design co-lo connectivity to CME and CBOE from a single Chicago facility. How do you handle A/B feeds, cross-exchange failover, and latency measurement for options market data?" — Akuna Capital (Day 73-75, 77)
- "Design a latency measurement framework that can pinpoint exactly where microseconds are lost in a tick-to-trade path spanning NIC, feed handler, strategy engine, and order gateway. What instrumentation do you add at each hop?" — Five Rings Capital (Day 73-78)
- "Design the network architecture for a multi-strategy fund with research in the cloud, execution in co-lo at 3 exchanges, and a central risk system. How do you architect the network boundaries between these environments?" — Squarepoint Capital (Day 73-78)
- "Design the complete co-lo network architecture for a US options market maker with presence at CME (Chicago) and NASDAQ/NYSE (NJ). How do you minimize tick-to-trade latency for options and equities simultaneously across both sites?" — Headlands Technologies (Day 73-78)
- "Design exchange connectivity for a European ETF market maker connected to Euronext, Eurex, LSE, Borsa Italiana, and SIX simultaneously. How do you architect redundancy and failover across 5 venues from an Amsterdam hub?" — Flow Traders (Day 73, 77)
- "Design the network architecture for a quantitative research platform that ingests market data from 30 global exchanges, stores it in a distributed data lake, and serves it to 500 researchers. What are the throughput bottlenecks?" — AQR Capital Management (Day 73-78)
- "Design the network architecture for a systematic trading firm with execution in London, Paris, and Singapore. How do you architect cross-region connectivity for signal distribution while maintaining independent local execution?" — QRT (Day 73-78)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / HackerPrep. The HFT firms probe low-latency networking hardest; the follow-up "twist" is the point. Items with a ↳ Src link trace to a specific Medium interview write-up._

- "Design a trading system for BMW stock on the Frankfurt Stock Exchange." — Optiver (Day 73-78)
  - ↳ Twist: only core buy/sell is required, but you're graded on the network architecture — colocate at the exchange (and justify how distance costs you latency), split market data (UDP) from order flow (TCP), decompose the modules (feed handler → strategy → order manager → risk → gateway), and add fault tolerance via active-standby with minimized switchover time. Real Optiver detail: when picking fibre routes they minimize overlap with existing paths so one cut can't take out Frankfurt.
  - ↳ Src / Medium variant: candidates report the prompt framed as "Design a system for the Frankfurt exchange for a trading company based in Amsterdam" — documented follow-up axes were hardware requirements, decision rationale, system configuration, network latency, bandwidth, cost, and UI (interviewer's stated focus: Computer Networks + DBMS). One candidate's whole answer was "a Frankfurt database + two APIs" and the interviewer was satisfied. [My CDC intern story, a sLow prep event](https://medium.com/@priydarshiroopak/my-cdc-intern-story-a-slow-prep-event-3a7482da0cb5)
  - ↳ Lesson: Optiver's Medium-documented SD depth stops at these trade-off axes (latency/bandwidth/cost/hardware) — the deeper kernel-bypass / lock-free / cache-line latency material is NOT documented on Medium; don't expect a quoted micro-optimization question here.
- "How would you optimize the system if the data volume doubles?" / "What modifications would you make if the latency requirement drops from seconds to milliseconds?" — Optiver (verbatim, 2026 SDE project deep-dive)
  - ↳ Twist: the documented answers stay at the application tier — vectorization, cutting unnecessary DataFrame copies, moving hot functions into C++ extensions, parallel processing of historical data; the "seconds → milliseconds" ask probes where you'd re-architect, not NIC/kernel tuning.
  - ↳ Src: [Optiver SDE Interview Experience 2026 | 3 Rounds](https://medium.com/@yourhome1106/optiver-sde-interview-experience-2026-3-rounds-6c3b6f85976c)
- "Design a system to route network packets between one hub and multiple node servers." — HRT (Day 73-78)
  - ↳ Twist: it reads generic but they want a real topology answer — hub↔node fan-out, how you address/forward to each node, failover when a node or link dies (redundant paths, health checks), and how you keep the added hop's latency deterministic; be ready to push it toward a market-data distribution / order-routing framing.

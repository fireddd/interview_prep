# Interview Questions — week2_numa_and_affinity

_Low-latency systems curriculum (C++). Firm-attributed questions on NUMA,
memory placement, and thread affinity. Days 04–05 build everything referenced
here: first-touch, libnuma/numactl, the pointer-chase latency harness, Linux
pinning with verification, Darwin QoS honesty, and the cache-line ping-pong
measurement._

## NUMA & memory placement (Day 04)

- "`malloc(8GB)` returned instantly. Where is the memory, and when does the answer change?" — Jane Street (Day 04; virtual only — demand paging; physical pages materialize per-page at first WRITE, on the writing CPU's node)
- "Your app scaled perfectly to 16 cores on one socket, then got SLOWER on a 2-socket 32-core box. Debug it." — Citadel (Day 04; startup thread first-touched shared state onto node 0 → half the workers remote; also cross-socket false sharing and UPI saturation; fix: pin + per-worker first-touch or membind)
- "Write the code to measure local vs remote DRAM latency, and tell me the numbers you'd expect." — HRT (Day 04; numa_alloc_onnode + numa_run_on_node + Sattolo pointer chase; ~80–100ns local, ~130–200ns remote, 1.4–2x)
- "Why does a pointer-chase benchmark need a SINGLE-cycle permutation, and what goes wrong with an ordinary shuffle?" — Optiver (Day 04; Fisher–Yates can create tiny sub-cycles that live in L1 — you'd measure cache latency and call it DRAM; Sattolo's `% i` guarantees one n-cycle)
- "When is `numactl --interleave=all` the right call?" — Two Sigma (Day 04; big shared read-mostly structures accessed from all nodes — trade best-case latency for aggregate bandwidth and no hotspot node)
- "Your feed handler is pinned to socket 0 but its arena was warmed by an init thread. What do you do at 2am before market open?" — Jump Trading (Day 04; move_pages()/numa_migrate_pages to relocate, or re-touch after fork of the arena; verify with /proc/<pid>/numa_maps)

## Thread affinity & scheduling (Day 05)

- "Pin a thread to core 3 and prove to me it's pinned." — Optiver (Day 05; cpu_set_t + pthread_setaffinity_np, read back with pthread_getaffinity_np, assert sched_getcpu() == 3)
- "Pinning alone didn't fix your tail latency. What are the other three knobs on a production trading box?" — Headlands Technologies (Day 05; isolcpus [scheduler off the core], nohz_full [tick off], IRQ affinity [interrupts off]; plus SMT sibling policy)
- "Why does pinning shrink p99 more than p50?" — DRW (Day 05; migrations cause occasional cold-cache/TLB refills and scheduler-quantum delays — rare events that live in the tail, not the median)
- "You develop on an M-series MacBook. What placement control do you actually have, and what do you tell your team about parity with the Linux prod box?" — Five Rings Capital (Day 05; none — no affinity API on arm64 Darwin; QoS classes arbitrate under contention (measured 10–100x) but pin nothing; performance work must be validated on Linux)
- "Two pinned threads exchange a message through one cache line. What does each exchange cost, same-socket vs cross-socket, and what does that imply for your queue's max rate?" — HRT (Day 05; ping-pong measurement: tens of ns same-die, 2–4x across UPI; throughput ceiling ≈ 1/handoff-cost — placement is a queue-design parameter)
- "What is false sharing ACROSS SOCKETS and why is it so much worse than within one?" — Quadeye (Day 05; same line-invalidation dance but each transfer crosses the inter-socket link at remote-latency cost and burns shared link bandwidth; alignas(destructive_interference_size) and per-node sharding fix it)

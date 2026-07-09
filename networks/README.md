# Computer Networks — From Zero to HFT Interview Ready

A hands-on curriculum that takes a working engineer to **interview-ready on
computer networks** — the layered models, Ethernet and switching, IP and
routing, TCP in depth, UDP and multicast, the application-layer and HFT wire
protocols, socket programming, TLS and security, low-latency networking, and the
end-to-end network architecture of a trading firm. It is the
protocol-programming-and-architecture view of the wire; the companion `os/` track
covers networking from the **kernel and syscall** side (socket internals,
zero-copy, the network stack). The two are built to complement each other — study
the same topic from both angles and it sticks.

Every content file is a **standalone program with its own `main()`** — read the
docstring, then run it and watch the protocol work. The teaching is in Python
using **stdlib only** (`socket`, `struct`, `select`, `ssl`, `http`), so packets
are parsed and framed with real byte-level code — no external packages, no
servers to install.

## Every content file is built the same way

For each day (`content/day_NN_topic.py`):

1. **Theory** in the top docstring, with ASCII diagrams (frame layouts, the TCP
   state machine, the three-way handshake, the TLS 1.3 flight).
2. **Runnable demos** that make the protocol observable — a hand-built Ethernet/
   IP/TCP header decoder, a `connect()` that you watch trigger a SYN, an epoll
   loop, a multicast market-data feed.
3. **Interview Q&A** woven through, attributed to the firm that asks it.
4. **Key takeaways** at the bottom.

Each `exercise_day_NN.py` adds a quiz plus hands-on tasks (implement, decode,
debug) with solutions below a "don't peek" line. Each phase closes with a
`capstone/` — a fully runnable, stdlib-only build (a protocol analyzer, a virtual
switch, an IP router, a TCP stack simulator, a market-data feed system, a FIX
engine, an event-driven network framework, a TLS proxy, an ultra-low-latency
receiver, a trading-network simulator).

## Layout

Layout is phase-first; each `phaseN_*` folder has `content/`, `exercises/`,
`capstone/`, `interview_questions.md`, `pop_quiz.md`, and `recall.md`:

```
networks/
  phase1_fundamentals/              # Days 1-7   — OSI/TCP-IP, PDUs, physical layer, bandwidth/latency, topologies, addressing, Wireshark
  phase2_ethernet_switching/        # Days 8-14  — Ethernet frames, MAC learning, VLANs, STP, jumbo frames, switch arch, link aggregation
  phase3_ip_routing/                # Days 15-22 — IPv4, subnetting/CIDR, ARP, ICMP, fragmentation, routing, OSPF/BGP, IPv6
  phase4_tcp/                       # Days 23-32 — segment, handshake, state machine, flow/congestion control, Nagle/delayed-ACK, keepalive, tuning, TFO
  phase5_udp_multicast/             # Days 33-39 — UDP, multicast, IGMP, multicast routing, reliable multicast, market-data feeds, UDP perf
  phase6_application_protocols/     # Days 40-47 — DNS, HTTP/1.1-2-3/QUIC, WebSockets, FIX, ITCH/OUCH, SBE/FlatBuffers, protocol design (2 capstones)
  phase7_socket_programming/        # Days 48-56 — socket API, TCP/UDP client-server, non-blocking I/O, select/poll, epoll/kqueue, options, conn pooling
  phase8_security_tls/              # Days 57-63 — crypto, TLS 1.3 handshake, certificates, TLS perf, attacks/defenses, firewalls, secure design
  phase9_low_latency_networking/    # Days 64-72 — latency anatomy, NIC arch, DPDK, AF_XDP, RDMA, PTP timestamps, tuning, multicast opt, monitoring
  phase10_hft_network_architecture/ # Days 73-78 — exchange connectivity, colocation, market-data arch, order routing, redundancy/failover, microwave
  interview_prep/                   # Day 79     — rapid-fire, deep dive, packet analysis, system design (content/ only)
  supplementary/                    # BFD, BGP path selection, CME MDP3, vendor kernel bypass (content/ + pop_quiz.md)
  tests/                            # pytest harness (phase-grouped + an "exercises run" smoke test)
  SCHEDULE.md  PROGRESS.md
```

`interview_prep/` and `supplementary/` are extras, not full phases:
`interview_prep/` is content only; `supplementary/` has `content/` and a
`pop_quiz.md` but no recall deck. Phase 6 carries a second, bonus capstone (an
ITCH 5.0 feed handler) alongside the FIX engine.

## How to use it

```
Weekend rhythm:
  Saturday  → Read content/day_NN_*.py, run all demos, take notes.
  Sunday    → Do exercises/exercise_day_NN.py, take the quiz, compare solutions.
  Capstone  → Build the phase project (1-2 weekends).
  Buffer    → Review weak spots, capture packets, read the relevant RFCs.
```

Run anything directly, and run the test harness:

```bash
cd networks/phase7_socket_programming/content && python3 day_53_epoll_kqueue.py
cd networks/tests && python3 -m pytest -q
```

## Reading order (high-yield first)

The phases are laid out pedagogically, not by interview ROI, and `SCHEDULE.md`
gives a fast-track reordering. The linear path front-loads the least-asked
material (physical layer, STP, VLAN trunking, OSPF/BGP, IPv6) and back-loads the
highest-yield. The ⭐ high-yield blocks are **TCP core** (Ph4 — handshake,
congestion control, `TCP_NODELAY`; ~30% of questions), **UDP & multicast** (Ph5 —
"why multicast for market data?" is near-guaranteed), **Sockets & epoll** (Ph7 —
"how does epoll work?", level vs edge triggered), and **Low-latency & kernel
bypass** (Ph9 — DPDK, AF_XDP, RDMA, PTP — the HFT differentiator).

## Verbal rehearsal

Every `phaseN_*` folder ships a `pop_quiz.md` and a `recall.md`; `supplementary/`
has a `pop_quiz.md` only. Drive them with the cross-curriculum runners:

```bash
python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --track networks/phase4_tcp
python cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase4_tcp
```

## Why networks for trading-firm loops

This track targets the HFT loop directly — HRT, Jane Street, Jump Trading,
Citadel, Tower Research, Two Sigma, Optiver, IMC, plus general strong-tech loops
(SIG, DE Shaw, Point72). Those loops turn networking into concrete questions:
"walk through what happens at each layer when A sends a packet to B on a different
subnet," "propagation vs transmission vs queuing delay — which dominates in a
co-lo?", "why microwave links between exchanges instead of fiber?", "how does
epoll work and what's edge- vs level-triggered?", "what's kernel bypass and why?".
Each phase's `interview_questions.md` carries these attributed to the firm that
asks them.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day weekend plan and fast-track
order, and [`PROGRESS.md`](PROGRESS.md) to track completion.

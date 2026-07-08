# Pop Quiz — Computer Networks, Supplementary

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech bfd`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## BFD (Bidirectional Forwarding Detection) — `supp_01_bfd.py`
1. What is BFD in one sentence, and what problem does it solve that routing-protocol timers alone don't?
2. Why are routing-protocol hello/keepalive timers so slow — and what are the default OSPF dead interval and BGP hold timer?
3. How do the two sides negotiate the actual timer interval (Desired Min TX vs Required Min RX)?
4. Give the detection-time formula and the typical HFT numbers.
5. Walk the BFD state machine — the states and how a session comes up.
6. Once BFD detects a failure, what does it actually do? What's its relationship to BGP/OSPF?
7. What transport/ports does BFD use, and why does running "in the data plane / hardware" matter?
8. Dual-homed exchange link: walk the end-to-end failover timeline with BFD, and contrast the without-BFD case.

## BGP Path Selection — `supp_02_bgp_path_selection.py`
1. What's the core structure of the BGP best-path algorithm — how are ties broken?
2. List the main tiebreaker order (the high-signal steps an interviewer wants).
3. What is LOCAL_PREF — who sets it, which traffic direction does it control, and how do you use it for primary/backup exchange links?
4. What is MED — which direction does it influence, and what's the key constraint on when two MEDs are even compared?
5. What is AS path prepending, how does it work, and how does its scope differ from MED?
6. What are BGP communities — name the well-known ones and give an HFT use.
7. LOCAL_PREF vs AS_PATH length — which wins, and why does the ordering matter?
8. BGP convergence after a failure: default vs with BFD — the rough numbers and why it matters for HFT.

## CME MDP3 (Market Data Platform 3.0) — `supp_03_cme_mdp3.py`
1. What is CME MDP3 — encoding, transport, and what it delivers?
2. What is the A/B feed model — same or different sequence numbers, and why two feeds?
3. Describe the MDP3 packet and message structure (packet header + SBE message header).
4. What are the channel/feed types — incremental vs snapshot vs instrument definition?
5. How does A/B feed arbitration work (first-wins, duplicate handling)?
6. You detect a sequence gap — walk the recovery options in order, with rough latencies.
7. What is a ChannelReset (template 46), and what's the correct vs wrong way to handle it?
8. How does MDP3 relate to other exchange feeds (ITCH, XDP, EOBI) — what patterns are common to all?

## Vendor-Specific Kernel Bypass — `supp_04_vendor_kernel_bypass.py`
1. Generic vs vendor-specific kernel bypass — name the generic frameworks and why vendor stacks exist at all.
2. How does OpenOnload achieve kernel bypass with ZERO code changes?
3. Onload (socket) vs ef_vi (raw Ethernet) — the two API levels and the latency difference.
4. DPDK vs OpenOnload — the core trade-off, and when do you pick each?
5. Under kernel bypass, what's the data-path vs control-path split — what still goes through the kernel?
6. Name the main vendor stacks and the NICs they require.
7. What does RDMA (ConnectX + VMA/XLIO) buy you that socket-level bypass doesn't?
8. What makes ExaLINK Fusion special, and roughly its latency vs a normal switch?
9. Which bypass would you choose for: a greenfield feed handler, a legacy app you can't modify, inter-server co-lo comms, and absolute lowest NIC-to-app latency?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## BFD (Bidirectional Forwarding Detection)
1. BFD (RFC 5880) is a lightweight, protocol-independent failure detector that spots a dead link/path in milliseconds and notifies the control plane. Routing protocols detect failure only via their own coarse hello/keepalive timers (seconds to minutes); BFD decouples fast detection from those slow timers.
2. Routing protocols are tuned for STABILITY, not speed — aggressive timers cause flapping, so defaults are deliberately coarse: OSPF dead interval = 40s (default), BGP hold timer = 90s (some stacks 180s). So a link can be dead for up to ~90s before BGP notices on its own.
3. Each side advertises its Desired Min TX (how often it wants to send) and Required Min RX (fastest it can receive). The actual TX interval used is `max(local Desired Min TX, remote Required Min RX)` — so neither side sends faster than the peer can handle.
4. `Detection time = Detect Multiplier × (negotiated TX interval)`. Typical HFT: 10ms interval × 3 multiplier = 30ms detection.
5. States: AdminDown, Down, Init, Up. Bring-up: both start in Down sending Down → A receives Down from B, moves to Init sending Init → B receives Init, moves to Up sending Up → A receives Up, moves to Up. Both are now operational and monitoring. If no packet arrives within the detection time, Up → Down.
6. BFD is NOT a routing protocol and does not reroute. On failure it transitions Up → Down and NOTIFIES its registered clients (BGP, OSPF, IS-IS, static routes), which then withdraw the route and reconverge onto the backup path. Fast detector + slow-but-smart routing.
7. UDP — port 3784 for single-hop, 4784 for multi-hop; a minimal 24-byte BFD header on top of UDP/IP. Running in the data plane (often hardware/firmware-assisted) keeps detection fast and reliable even when the control-plane CPU is busy.
8. With BFD (10ms×3): link fails at t=0 → BFD detects at ~30ms → notifies BGP → BGP withdraws primary and installs backup route → traffic on backup by ~40–50ms. Without BFD you wait for the BGP hold timer (~90s) before failover even begins — catastrophic loss of exchange connectivity.

## BGP Path Selection
1. It's a strict ordered tiebreaker: given multiple routes to the same prefix, the FIRST criterion that breaks the tie wins and later criteria are never evaluated.
2. Highest Weight (Cisco-only, local) → Highest LOCAL_PREF → locally originated → Shortest AS_PATH → Lowest ORIGIN (IGP<EGP<incomplete) → Lowest MED → eBGP over iBGP → Lowest IGP metric to next-hop → oldest eBGP route → Lowest Router ID → lowest neighbor IP. In practice LOCAL_PREF / AS_PATH / MED resolve ~90% of decisions.
3. LOCAL_PREF is set by the LOCAL router (not learned from peers) and controls OUTBOUND path selection within your AS; higher wins. HFT use: set 200 on the primary exchange link and 100 on the backup, so all outbound traffic takes primary until it fails, then the backup (LP=100) becomes best.
4. MED (Multi-Exit Discriminator) influences INBOUND traffic — it hints to a neighboring AS which of several entry points to use; LOWER MED is preferred. Constraint: MED is only compared between routes learned from the SAME neighbor AS, and it's advisory (the peer can ignore it).
5. Prepending adds your own AS number to the AS_PATH multiple times to make a route look LONGER (more hops), so BGP's shortest-AS_PATH rule de-prefers it — used on backup links. Scope difference: prepending is a blunt instrument affecting ALL remote routers globally, whereas MED only influences your direct peer.
6. Communities are tags attached to routes to signal policy. Well-known: NO_EXPORT (don't advertise outside the local AS), NO_ADVERTISE (don't advertise to any peer), NO_EXPORT_SUBCONFED. HFT use: custom tags like 65001:100 "primary" / 65001:200 "backup" / 65001:666 "blackhole" — one policy rule (e.g. "tag 100 → LOCAL_PREF 200") handles all matching links.
7. LOCAL_PREF wins — it's evaluated before AS_PATH length. Ordering matters because the first differing criterion decides: a higher LOCAL_PREF beats a shorter AS_PATH, so you can force traffic onto a primary link even if it's an AS-hop longer.
8. Default (no BFD): failure detection ~90s (hold timer) dominates, total convergence ~92s. With BFD: detection ~30ms, total ~2s. Some firms pre-program both paths and do application-level failover in <1ms, using BFD only as the trigger. For HFT, even 2s of lost market data is thousands of missed updates.

## CME MDP3 (Market Data Platform 3.0)
1. CME's binary market-data protocol for Globex. Encoding: SBE (Simple Binary Encoding). Transport: UDP multicast (incremental + snapshot feeds). It delivers order-book updates (top-of-book and full depth), trades, instrument definitions, and market status — sequence-numbered for gap detection, with A/B feed redundancy.
2. Two multicast feeds (A and B) carry IDENTICAL content with the SAME sequence numbers on different multicast groups. If you miss seq 100 on Feed A, Feed B likely has it — the redundancy exists for gap filling and resilience.
3. Each UDP packet = a 12-byte packet header (msg_seq_num uint32 + sending_time uint64 nanosecond timestamp) followed by one or more SBE messages. Each message = 2-byte msg_size prefix + 8-byte SBE header (block_length, template_id, schema_id, version) + variable body (fixed fields then optional repeating groups). template_id identifies the message type.
4. Incremental: real-time book changes and trades. Snapshot (cyclic): full book state, continuously cycling for recovery/late joiners. Instrument Definition: contract specs (tick size, expiry), sent at startup. Each channel carries a set of instruments across these feeds.
5. First-wins: listen on both A and B; for each packet check its sequence number. If seq == expected → process it and advance; if seq < expected → duplicate (already processed from the other feed), discard; if seq > expected → gap, buffer it and flag the gap. Whichever feed delivers a given sequence first wins.
6. In order of preference: (1) Cross-feed recovery — check the other A/B feed, ~0 latency, works if only one feed dropped it. (2) TCP replay — request the missing sequence range from CME's replay server, ~milliseconds. (3) Snapshot recovery — join the cyclic snapshot feed, wait for full book state (seconds), then re-apply incrementals from the snapshot's lastMsgSeqNumProcessed. Snapshot is last resort because it costs seconds.
7. ChannelReset (template_id 46) means "all previous book state for this channel is INVALID — discard your books and rebuild from incrementals." Correct handling: clear all order books for the channel and keep processing incrementals; do NOT trigger snapshot recovery. Wrong: ignoring it (stale/phantom orders) or kicking off snapshot recovery (needless seconds of delay).
8. All major exchange feeds (CME MDP3, NASDAQ ITCH, NYSE Arca XDP, ICE iMpact, OPRA, Eurex EOBI) share the same patterns: binary (not text FIX) encoding, UDP multicast delivery, sequence-numbered packets, A/B feed redundancy, a snapshot + incremental model, and nanosecond exchange timestamps. Learn one and the rest are variations.

## Vendor-Specific Kernel Bypass
1. Generic frameworks work on any NIC: DPDK (poll-mode, raw packet API, max control) and AF_XDP (XDP + userspace, eBPF filtering). Vendor stacks (OpenOnload/ef_vi on Xilinx, VMA/XLIO on Mellanox, ExaSock/exanic on Exablaze) exist because tighter NIC integration often yields lower latency and, crucially, socket compatibility — you accelerate existing code without a rewrite.
2. It uses LD_PRELOAD (`LD_PRELOAD=libonload.so`) to intercept libc socket calls before they reach the kernel. Intercepted calls are served by a userspace TCP/UDP/IP stack that talks directly to the NIC via ef_vi (memory-mapped ring buffers, zero-copy DMA). The kernel is never in the data path — so unmodified socket code gets bypass for free.
3. Onload (socket-compatible via LD_PRELOAD, app code unchanged): ~2–5 μs UDP recv vs ~10–20 μs for the kernel. ef_vi (raw Ethernet API, app builds/parses frames, direct ring-buffer access): ~0.7–1.5 μs — maximum control, similar to DPDK but Xilinx-specific.
4. DPDK = maximum control over packet processing, works on any NIC, but requires rewriting the app to its raw packet API (no socket calls). OpenOnload = socket-compatible via LD_PRELOAD, zero code changes, but less control and requires Solarflare/Xilinx NICs. Pick DPDK for a greenfield system built for lowest latency; pick OpenOnload to accelerate an existing socket app fast.
5. Data-path operations (send/recv, TCP state machine, UDP multicast) run entirely in userspace against the NIC and never touch the kernel. Control-path operations — interface configuration, routing tables, IGMP/interface setup — still go through the kernel.
6. OpenOnload / ef_vi → Solarflare / AMD Xilinx NICs (SFC9220, X2522, X3522). VMA / XLIO → Mellanox/NVIDIA ConnectX (ConnectX-5/6/7). ExaSock / exanic → Exablaze/Cisco ExaNIC (X10/X25, V5P) and ExaLINK Fusion.
7. RDMA (RoCE or InfiniBand on ConnectX) does one-sided read/write that bypasses BOTH the kernel AND the remote CPU — the remote host isn't involved in servicing the transfer — at ~1–2 μs. Socket-level bypass only removes the local kernel; the remote CPU still processes the request.
8. ExaLINK Fusion is a Layer-1 switch: it forwards bits without buffering, so its hop latency is ~84 nanoseconds vs ~1–5 microseconds for a typical store-and-forward switch — roughly two orders of magnitude faster. Used between co-located servers and exchange cross-connects.
9. Greenfield feed handler → DPDK (max control, custom zero-copy parsing). Legacy app you can't modify → OpenOnload (LD_PRELOAD, no code changes, immediate 3–5x improvement). Inter-server co-lo comms → Mellanox ConnectX + RDMA (bypasses remote CPU, ~1μs). Absolute lowest NIC-to-app latency → Exablaze ExaNIC with the raw exanic/ef_vi-style API (~700ns wire-to-app).

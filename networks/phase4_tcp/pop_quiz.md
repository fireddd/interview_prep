# Pop Quiz — Computer Networks, Phase 4: TCP

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech tcp_handshake`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## TCP Segment Format — `day_23_tcp_segment_format.py`
1. What are the minimum and maximum TCP header sizes, which field encodes it, and why is a "40-byte SYN" the common real-world case?
2. Name the main TCP flags and the common combinations for setup, data, teardown, and abort.
3. What do the Sequence and Acknowledgment numbers count?
4. Which options are negotiated during the handshake, and what does each affect?
5. What three parts does the TCP checksum cover, and why does it include a pseudo-header from the IP layer?
6. What is window scaling, and what's the maximum window it enables?
7. PSH vs URG — what's the difference?
8. Why does the 32-bit sequence number wrapping matter on fast links, and what protects against it?

## The TCP Three-Way Handshake — `day_24_three_way_handshake.py`
1. Walk through SYN → SYN-ACK → ACK and each packet's role.
2. Why does TCP need three packets instead of two?
3. What is the ISN, why must it be unpredictable, and how is it generated in modern stacks?
4. Does the SYN consume a sequence number?
5. What is a SYN flood, and how do SYN cookies defend against it (with what trade-off)?
6. What's the connection-setup latency cost, and why do HFT systems pre-connect before market open?
7. What is TCP Fast Open and how does it help?
8. What happens during a simultaneous open?

## TCP State Machine, Teardown & TIME_WAIT — `day_25_tcp_state_machine.py`
1. What are the state sequences for an active close vs a passive close?
2. Why does TIME_WAIT exist (two reasons), and what's its duration?
3. You see 20,000 CLOSE_WAIT sockets on a gateway — what's wrong?
4. How do you mitigate TIME_WAIT accumulation on a rapidly-reconnecting system?
5. What packets flow in a normal four-way teardown?
6. What is a half-close, and how is it triggered?
7. What is a simultaneous close, and which state only appears then?
8. What's the common misconception about `tcp_fin_timeout` and TIME_WAIT?

## Flow Control & Sliding Window — `day_26_flow_control.py`
1. What is the receive window (rwnd) and how is it advertised?
2. cwnd vs rwnd — what's the effective send window?
3. How does the sliding window advance, and what does SND.UNA mark?
4. What is a zero window, and how does the persist timer prevent deadlock?
5. What is Silly Window Syndrome, and how is it prevented on each side?
6. What is the bandwidth-delay product, and why does a 64KB unscaled window starve a 10Gbps/100µs link?
7. Why must window scaling be negotiated in the SYN, and what if only one side offers it?
8. What does a zero window from an exchange feed signify ("backpressure")?

## Congestion Control (Slow Start & AIMD) — `day_27_congestion_control.py`
1. What is cwnd and slow start, and why is growth exponential despite the name?
2. What is ssthresh, and what phase does TCP enter when cwnd reaches it?
3. Timeout vs three-duplicate-ACK loss — how does each update cwnd and ssthresh?
4. What is AIMD, and why not AIAD or MIMD?
5. How does fast retransmit improve latency versus waiting for a timeout?
6. What is the initial window in modern TCP (RFC 6928), and why does slow start hurt HFT after a reconnect?
7. What is the classic "sawtooth" pattern?
8. How does ECN affect cwnd?

## Congestion Control Algorithms (Reno / NewReno / CUBIC / BBR) — `day_28_congestion_algorithms.py`
1. What is Reno's weakness when multiple packets are lost in one window?
2. How does NewReno fix it?
3. What is CUBIC's cwnd growth a function of, and why (RTT-fairness)? What's its decrease factor?
4. What is the Linux default congestion control, and how do you check it?
5. How does BBR's approach fundamentally differ from loss-based algorithms?
6. What is BBR's target operating point, and the downside of its ProbeRTT phase?
7. When does CUBIC vs BBR matter — and where does it not?
8. On a lossless co-located fabric with sub-microsecond RTT, does the algorithm matter?

## Nagle, Delayed ACK & the 200ms Trap — `day_29_nagle_delayed_ack.py`
1. What is Nagle's algorithm, and what problem did it solve?
2. What is delayed ACK, and its default timing?
3. What is the "200ms trap," and how do Nagle and delayed ACK interact to cause it?
4. Why is TCP_NODELAY the single most important socket option in HFT?
5. Name the ways to prevent the 200ms trap.
6. TCP_NODELAY vs TCP_CORK — the difference?
7. Why is TCP_QUICKACK "not sticky," and what's the implication?
8. What's the ideal HFT write pattern, and why avoid multiple small write() calls?

## Keepalive, RTO & Retransmission — `day_30_tcp_keepalive.py`
1. What does TCP keepalive solve, which four options control it, and the default detection time?
2. How would you tune keepalive for HFT?
3. How is RTO calculated (Jacobson/Karels)?
4. What is exponential backoff and why does it exist?
5. What is Karn's algorithm and why is it necessary?
6. How does TCP_USER_TIMEOUT differ from SO_KEEPALIVE?
7. Why is the 2-hour default keepalive idle time a problem for HFT?
8. What's the impact of even a single retransmission on a trading system?

## TCP Socket Tuning — `day_31_tcp_tuning.py`
1. Why does the kernel double the SO_SNDBUF / SO_RCVBUF value you request?
2. What is auto-tuning (tcp_rmem / tcp_wmem), and what's the setsockopt pitfall?
3. How does the BDP drive buffer sizing?
4. TCP_CORK vs TCP_NODELAY — the use cases?
5. Why is TCP_QUICKACK non-persistent, and how do HFT systems handle it?
6. Why do some HFT firms disable TCP timestamps and SACK?
7. What do tcp_tw_reuse and tcp_fin_timeout control?
8. What happens if SO_RCVBUF is too small for the incoming data rate?

## TCP Extensions (TFO / Timestamps / SACK / ECN) — `day_32_tcp_extensions.py`
1. How does TCP Fast Open save a full RTT, and what's the cookie's security purpose?
2. What are the two purposes of TCP timestamps, and their overhead?
3. What problem does SACK solve versus cumulative ACKs?
4. What is DSACK, and why does it matter for congestion control?
5. How does ECN signal congestion without dropping packets?
6. What does window scaling buy you, and where is it negotiated?
7. Why might an HFT firm disable timestamps on internal links?
8. How does SACK speed recovery during a burst of packet loss?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## TCP Segment Format
1. Minimum 20 bytes (Data Offset = 5, i.e. 5×32-bit words), maximum 60 bytes (Data Offset = 15), leaving up to 40 bytes for options. Data Offset encodes it. A typical Linux SYN carries MSS + SACK-Permitted + Timestamps + NOP + Window Scale ≈ 20 option bytes → a 40-byte header (Data Offset = 10), so the "40-byte SYN" is the common case.
2. SYN (0x02) initiate, SYN+ACK (0x12) accept, ACK (0x10) acknowledge/handshake-complete, PSH+ACK (0x18) data transfer, FIN+ACK (0x11) teardown, RST (0x04) abrupt reset. (Plus ECN's CWR/ECE.)
3. They count BYTES, not segments. The sequence number is the byte offset of the first data byte in the segment; the ACK number is the next byte the sender expects to receive.
4. MSS (max payload per segment — misconfig causes fragmentation), Window Scale (multiplies the 16-bit window, essential for high-BDP paths), SACK Permitted (efficient loss recovery), and Timestamps (RTT measurement + PAWS). All are negotiated in SYN/SYN-ACK and can't change mid-connection.
5. A 12-byte pseudo-header (src/dst IP, protocol, TCP length), the TCP header (with options), and the payload. The pseudo-header binds the segment to its IP context so a misdelivered/misrouted segment fails the checksum instead of being accepted — a deliberate layering violation for reliability.
6. A TCP option (Kind=3) negotiated in the SYN that multiplies the 16-bit window field by 2^shift (max shift 14). Without it the window caps at 65,535 bytes; with shift=14 it reaches ~1 GB.
7. PSH tells the receiving stack to deliver buffered data to the application immediately (common on data segments; matters for latency). URG marks urgent out-of-band data via the Urgent Pointer — rarely used and inconsistently implemented.
8. Sequence numbers count bytes and the 32-bit space wraps at ~4.3 GB — on a 10 Gbps link that's ~3.4 seconds, so an old delayed segment could be mistaken for current data. PAWS (using TCP timestamps) disambiguates by rejecting segments with older timestamps.

## The TCP Three-Way Handshake
1. (1) Client → SYN with its ISN ("connect; my sequence starts at X"). (2) Server → SYN-ACK with its own ISN and ack = X+1 ("got your X; mine starts at Y"). (3) Client → ACK with ack = Y+1 ("got your Y; synchronized"). After packet 3 both sides are ESTABLISHED. The handshake exchanges both ISNs and confirms both directions work.
2. Two packets would leave the server unable to confirm the client received its ISN. Old duplicate SYNs could then create phantom half-open connections. The third packet (ACK) proves the client is live and acknowledges the server's ISN, preventing half-open buildup from stale/replayed SYNs.
3. The Initial Sequence Number each side chooses and sends in its SYN; all data bytes are numbered relative to it. It must be unpredictable to prevent TCP session hijacking (an attacker guessing the ISN can inject valid packets blind). Modern stacks (RFC 6528) use ISN = hash(4-tuple, secret) + timer.
4. Yes — the SYN consumes one sequence number, so after a SYN with seq=X the first data byte is seq=X+1 (same for the server).
5. A SYN flood sends huge volumes of SYNs with spoofed source IPs; the server allocates a TCB per SYN and fills its backlog with half-open connections that never complete. SYN cookies eliminate per-SYN state by encoding connection parameters into the SYN-ACK's ISN; when the ACK returns the server recomputes and validates the cookie, then allocates the TCB. Trade-off: TCP options (window scale, SACK, timestamps) can't be carried and are lost.
6. The handshake costs exactly 1 full RTT before any data can flow. To an exchange ~100 µs away that's 100 µs before the first order — unacceptable — so HFT firms pre-establish connections before open and keep them warm with heartbeats.
7. TCP Fast Open (RFC 7413) lets the client send data in the SYN on repeat connections, using a server-issued cookie, saving 1 RTT. Useful for reconnection, but persistent connections remain the primary HFT strategy.
8. Both sides send SYN at nearly the same instant; each receives the other's SYN and replies with SYN-ACK, transitioning SYN_SENT → SYN_RECEIVED → ESTABLISHED. It uses 4 packets instead of 3 and is valid but vanishingly rare (HFT always uses client-server, so it never happens).

## TCP State Machine, Teardown & TIME_WAIT
1. Active close: ESTABLISHED → FIN_WAIT_1 → FIN_WAIT_2 → TIME_WAIT → CLOSED. Passive close: ESTABLISHED → CLOSE_WAIT → LAST_ACK → CLOSED.
2. (1) Reliable termination — the final ACK may be lost, so the closer must stay around to re-ACK a retransmitted FIN. (2) Old-duplicate protection — ensures all old segments from this 4-tuple expire before a new connection reuses it. Duration is 2×MSL per RFC 793; Linux hardcodes it to 60 seconds (not tunable).
3. CLOSE_WAIT means the remote side sent FIN but the local application never called close() on those sockets — an application bug (socket leak). Unlike TIME_WAIT it doesn't self-resolve; fix the code so every read() returning 0 triggers a close().
4. Use SO_REUSEADDR before bind(); enable net.ipv4.tcp_tw_reuse=1 (safe with TCP timestamps); use connection pooling / persistent connections; widen the ephemeral port range. You cannot shorten TIME_WAIT on Linux — it's fixed at 60s.
5. Active closer sends FIN; passive closer ACKs it (now in CLOSE_WAIT); when the passive app closes it sends its own FIN; the active closer ACKs that final FIN and enters TIME_WAIT. Four segments: FIN, ACK, FIN, ACK.
6. TCP is full-duplex and each direction closes independently. Calling shutdown(SHUT_WR) sends a FIN (done sending) but the socket can still receive data. Some exchange protocols use it to signal "done sending orders, still want fills."
7. Both sides call close() at the same time and their FINs cross. Each goes ESTABLISHED → FIN_WAIT_1 → CLOSING → TIME_WAIT → CLOSED. The CLOSING state (sent FIN, received FIN, awaiting ACK of our FIN) only appears during simultaneous close.
8. net.ipv4.tcp_fin_timeout does NOT control TIME_WAIT — it governs how long an orphaned socket stays in FIN_WAIT_2. TIME_WAIT and FIN_WAIT_2 are different states; lowering tcp_fin_timeout won't shorten TIME_WAIT.

## Flow Control & Sliding Window
1. rwnd is the receiver's available buffer space, advertised in the 16-bit Window Size field of every ACK. It prevents a fast sender from overrunning a slow receiver's buffer.
2. cwnd (congestion window) is the sender's network-based limit; rwnd is the receiver's buffer-based limit. Effective send window = min(cwnd, rwnd). In uncongested co-lo, rwnd is usually the binding constraint (especially if the app is slow to consume).
3. The window slides right as ACKs arrive. SND.UNA marks the oldest unacknowledged byte; the usable/sendable window runs from SND.UNA up to SND.UNA + SND.WND. Bytes below SND.UNA are ACKed and can be freed.
4. When its buffer is full the receiver advertises rwnd=0 and the sender must stop. The sender starts a persist timer and periodically sends a 1-byte window probe. Without it, a lost window-update ACK would deadlock — sender waiting for a window, receiver waiting for data; the probe breaks the deadlock.
5. SWS is when tiny window updates cause tiny inefficient segments (huge header overhead). Prevention is two-sided: receiver (Clark's solution) doesn't advertise a window update until it grows by at least min(MSS, buffer/2); sender (Nagle's algorithm) won't send small segments while unacked data is outstanding.
6. BDP = bandwidth × RTT — the data that must be in flight to keep the pipe full. For 10 Gbps × 100 µs, BDP = 125,000 bytes, but an unscaled 65,535-byte window fills only ~52% of the pipe. Window scaling raises the ceiling so the window ≥ BDP.
7. Window scaling is a TCP option (Kind=3) that can only be set in the SYN/SYN-ACK, before data flows, because both ends and middleboxes must know the scale factor. If either side omits it, no scaling is used for the entire connection (max 64KB window).
8. It means the trading application isn't consuming market data fast enough — the exchange throttles you (exchange backpressure). This is catastrophic: stale data means stale pricing and adverse fills. Monitor for zero-window events.

## Congestion Control (Slow Start & AIMD)
1. cwnd is the sender's limit on unacknowledged data in flight. Slow start begins at 1 MSS (or up to 10 per RFC 6928) and adds 1 MSS per ACK, so cwnd DOUBLES every RTT — exponential. It's "slow" only relative to TCP's original behavior of dumping the whole window at once.
2. The slow-start threshold. When cwnd ≥ ssthresh, TCP switches from slow start to congestion avoidance (linear additive increase, +1 MSS per RTT).
3. Timeout (severe): ssthresh = cwnd/2, cwnd = 1 MSS, re-enter slow start. Three dup ACKs (mild — network is still delivering): fast retransmit the lost segment, ssthresh = cwnd/2, cwnd = ssthresh (halved), enter congestion avoidance (fast recovery, not slow start).
4. Additive Increase, Multiplicative Decrease — grow linearly, halve on loss. AIMD is the only one of these that provably converges to fair bandwidth sharing. AIAD oscillates without converging; MIMD preserves existing unfairness (a flow with 2× bandwidth keeps 2×).
5. A retransmission timeout is at least ~200 ms (often 1 s initially). Fast retransmit fires after just 3 duplicate ACKs, which can arrive within a few RTTs (microseconds on a colo net) — roughly 200 ms vs ~15 µs. On HFT that difference is the gap between filled and missed orders.
6. RFC 6928 raised the initial window to 10 MSS (~14,600 bytes). After a reconnect cwnd resets to the initial window, so the first burst of orders can only send a few segments before waiting for ACKs — adding RTTs of delay. Firms pre-warm connections with heartbeats to grow cwnd before it's needed.
7. The repeating rise-and-halve of cwnd under AIMD: linear increase until a loss halves it, then linear increase again — a sawtooth. It's the signature of loss-based congestion control.
8. On an ECN CE (Congestion Experienced) mark, TCP reacts like a 3-dup-ACK event — ssthresh = cwnd/2, cwnd = cwnd/2 — but with no retransmission since no packet was dropped, avoiding the latency of loss.

## Congestion Control Algorithms (Reno / NewReno / CUBIC / BBR)
1. With multiple losses in one window, Reno fast-retransmits the first lost segment on 3 dup ACKs, then exits fast recovery when that's ACKed — only to discover the second loss with no more dup ACKs coming, forcing a timeout (cwnd → 1, slow start). Catastrophic.
2. NewReno tracks a "recover" sequence number (highest seq sent when entering fast recovery) and stays in fast recovery on "partial ACKs" until ALL data up to that point is acknowledged, retransmitting each newly-discovered loss one per RTT — avoiding the timeout.
3. CUBIC's cwnd growth is a cubic function of the TIME elapsed since the last loss, not of RTT count. This makes it RTT-fair: connections with different RTTs sharing a bottleneck converge to the same throughput. Its multiplicative decrease factor is 0.7 (keeps more than Reno's 0.5).
4. CUBIC (default since kernel 2.6.19). Check with `sysctl net.ipv4.tcp_congestion_control`, or per-socket with `ss -ti`.
5. BBR builds a MODEL of the path instead of reacting to loss: it continuously estimates the bottleneck bandwidth (BtlBw) and round-trip propagation delay (RTprop) and paces packets to the delivery rate — rather than "lost a packet → slow down." It keeps queues low and tolerates ~20% loss vs Cubic's ~0.1%.
6. Target inflight = BtlBw × RTprop (the BDP), keeping the pipe full without filling buffers. Downside: the periodic ProbeRTT phase (~every 10s) drops inflight to re-measure min RTT, causing brief throughput dips that can hurt latency-sensitive flows (BBRv2 reduces this).
7. It matters on high-BDP WAN links (e.g. Chicago↔NJ ~14 ms RTT): Cubic under-utilizes and recovers slowly after loss, while BBR saturates faster and keeps latency low. On sub-microsecond, lossless co-lo fabrics it barely matters.
8. Practically no. The connection enters slow start, cwnd doubles each (tiny) RTT and never sees loss, so the loss-response logic never triggers — cwnd just stabilizes at the socket-buffer limit. This is why co-lo HFT focuses on kernel bypass (DPDK/ef_vi/OpenOnload) rather than TCP tuning.

## Nagle, Delayed ACK & the 200ms Trap
1. Nagle's algorithm (RFC 896) buffers small writes while there's unacknowledged data outstanding, flushing when all outstanding data is ACKed OR a full MSS has accumulated. It solved "tinygram" congestion collapse from 1-byte payloads in 41-byte packets on slow links.
2. Delayed ACK (RFC 1122): the receiver waits up to ~200 ms (Linux 40 ms min) before sending a standalone ACK, hoping to piggyback it on return data or coalesce two segments — halving pure-ACK traffic.
3. The classic latency trap: a sender does two small writes with Nagle on and the receiver has no return data. Nagle holds the second write waiting for an ACK of the first; delayed ACK holds that ACK waiting to piggyback — a deadlock broken only when the delayed-ACK timer fires ~200 ms later. Result: ~200 ms of added latency for nothing.
4. TCP_NODELAY disables Nagle so every write() goes out immediately as its own segment. In HFT ~200 ms of Nagle+delayed-ACK latency is an eternity — enough for competitors to act on the same signal — so every socket sets TCP_NODELAY, always.
5. Any one of: TCP_NODELAY on the sender (disable Nagle), TCP_QUICKACK on the receiver (disable delayed ACK), a single write() call, writev()/scatter-gather, or TCP_CORK + uncork.
6. TCP_NODELAY disables Nagle — send everything immediately (latency-critical, HFT orders). TCP_CORK is the opposite — hold ALL data until a full segment forms or you explicitly uncork (throughput/batching, e.g. HTTP header+body). They shouldn't be combined.
7. The kernel resets TCP_QUICKACK after processing each segment — it's a one-shot hint, not a persistent flag. To keep delayed ACK off you must re-set it after every recv(), which makes it impractical; sender-side TCP_NODELAY is the preferred fix.
8. TCP_NODELAY plus a single pre-assembled write buffer (or writev()/sendmsg() for multiple buffers in one syscall). Multiple small write() calls on the hot path pay extra syscall overhead and risk Nagle buffering — never do them on a latency-critical path.

## Keepalive, RTO & Retransmission
1. TCP never actively checks if an idle peer is alive; keepalive probes it. Options: SO_KEEPALIVE (enable), TCP_KEEPIDLE (idle before first probe, default 7200s), TCP_KEEPINTVL (interval between probes, 75s), TCP_KEEPCNT (probes before declaring dead, 9). Default detection = 7200 + 75×9 = 7875 s (~2h11m).
2. Aggressively: TCP_KEEPIDLE = 1–5s, TCP_KEEPINTVL = 1s, TCP_KEEPCNT = 2–3 → detection in ~4s. Many firms also (or instead) use application-level heartbeats for sub-second detection.
3. Jacobson/Karels (RFC 6298): keep a smoothed RTT (SRTT) and RTT variance (RTTVAR), updated per sample with α=1/8, β=1/4; RTO = SRTT + max(G, 4×RTTVAR), clamped to a minimum (~1s per RFC, though Linux allows lower) and a max (~120s).
4. On each retransmission timeout TCP doubles the RTO for the next attempt. It exists to prevent retransmission storms making congestion worse — if the network is overloaded, backing off avoids collapse. Downside for HFT: waits grow fast (0.2s, 0.4s, 0.8s, …).
5. Karn's algorithm: don't take RTT samples from retransmitted segments (an ACK is ambiguous — original or retransmission?), and keep the backed-off RTO until a fresh, non-retransmitted segment is cleanly acknowledged. This prevents corrupting the SRTT estimate.
6. SO_KEEPALIVE only probes IDLE connections (fires after TCP_KEEPIDLE of silence). TCP_USER_TIMEOUT sets a hard cap on how long ANY transmitted data may stay unacknowledged before the connection aborts — it fires even while actively sending, at millisecond granularity. Best practice: use both.
7. RFC 1122 recommends ≥2 hours to avoid WAN traffic, but a dead exchange connection must be detected in single-digit seconds. Two hours means you keep trying to trade over a zombie connection — so HFT tunes it way down or uses app heartbeats.
8. Even one retransmission at RTO ~200 ms can blow a trading window; by the ~5th retry (~6s) entire arbitrage opportunities have vanished. HFT networks are engineered for near-zero loss and detect/react to the FIRST retransmission.

## TCP Socket Tuning
1. The kernel allocates roughly double the requested payload space for internal bookkeeping — sk_buff structures, headers, alignment padding, metadata — so usable payload ≈ what you asked for. getsockopt() returns the doubled value.
2. Linux auto-tuning grows/shrinks buffers within net.ipv4.tcp_rmem / tcp_wmem (min, default, max). Pitfall: calling setsockopt(SO_RCVBUF/SO_SNDBUF) DISABLES auto-tuning for that socket — the kernel won't grow it — so it's often better to just raise the max and let auto-tuning work.
3. BDP = bandwidth × RTT is the max in-flight data; buffers must be ≥ BDP for full throughput. Intra-DC HFT (~100 µs RTT) has a small BDP (tens of KB on 10G), so moderate buffers suffice; cross-DC links (tens of ms) need much larger buffers. Over-sizing wastes memory and adds queuing latency.
4. TCP_NODELAY disables Nagle to send every write immediately — low latency (HFT orders). TCP_CORK holds data until a full segment or explicit uncork — batching multi-part messages (e.g. FIX header + body, HTTP responses). On Linux TCP_CORK takes precedence while corked.
5. The kernel treats TCP_QUICKACK as a hint for the next ACK and re-enables delayed ACK afterward as part of its heuristics. HFT systems re-set it after every recv() (often via a wrapper) to keep ACKs immediate.
6. Timestamps add ~12 bytes per segment (10 option + 2 NOP padding) — ~20–30% overhead on tiny order messages — and the PAWS risk is negligible on short, low-BDP colo links, so disabling saves wire and processing. SACK adds overhead but is rarely triggered on near-lossless DC fabrics, so the cost isn't justified there.
7. tcp_tw_reuse lets outbound connections reuse TIME_WAIT sockets (safe with timestamps) — critical for rapid reconnects. tcp_fin_timeout controls how long a socket stays in FIN_WAIT_2 (default 60s, too long for HFT) — NOT TIME_WAIT.
8. The receive buffer fills, the receiver advertises a zero window, and the sender enters zero-window probing (stops, sends 1-byte probes) — big latency spikes. On a market-data feed that means missed ticks and stale quotes. Size buffers for burst, not average, throughput.

## TCP Extensions (TFO / Timestamps / SACK / ECN)
1. On reconnect, TCP Fast Open lets the client include application data in the SYN, so the server processes the request immediately instead of waiting for the third handshake packet — saving exactly 1 RTT. Security: on the first connection the server issues a TFO cookie (an encrypted token tied to the client's IP); on reconnect the client presents it and the server validates it before delivering SYN data, preventing SYN-flood-with-data amplification.
2. (a) RTTM — accurate round-trip measurement, since every ACK echoes the sender's TSval in TSecr. (b) PAWS — rejects old duplicate segments whose timestamp is older than the latest, protecting against sequence wrap. Overhead: 10 bytes (Kind + Len + 4B TSval + 4B TSecr) plus 2B NOP padding = 12 bytes per segment.
3. Cumulative ACKs only report the highest contiguous byte, so if seg 3 is lost but 4 and 5 arrive, the sender can only ACK up to 2 and may retransmit everything from 3 onward. SACK lets the receiver report the non-contiguous blocks it DOES have, so the sender retransmits only the actual holes.
4. Duplicate SACK (RFC 2883): the receiver reports an already-received (duplicate) range as the first SACK block, below the cumulative ACK point, telling the sender its retransmission was spurious. It matters because it lets the sender detect reordering-mistaken-for-loss and undo an unnecessary cwnd halving (F-RTO/Eifel), preserving throughput.
5. Routers mark ECN-capable packets with CE (Congestion Experienced) in the IP header instead of dropping them; the receiver echoes ECE in its ACK; the sender reduces cwnd gently and sets CWR. No packet loss, no retransmission — avoiding the ~1 RTO latency spike of loss-based signaling.
6. Window scaling multiplies the 16-bit window by 2^shift (up to shift=14 → ~1 GB), needed to fill high-BDP paths where 65,535 bytes is far too small. It's negotiated in the SYN/SYN-ACK only, and the shift applies to that side's advertised window.
7. Timestamps add ~12 bytes per segment (~30% on a 40-byte order). On internal colo links RTT is stable and hardware-timestamped so RTTM adds no value, and PAWS is unnecessary when BDP is small enough that sequence numbers won't wrap — so disabling saves bandwidth and serialization delay.
8. Without SACK a burst of non-contiguous losses forces the sender to retransmit from the first lost byte onward (go-back-N, O(window)). With SACK the receiver reports exactly which ranges it has, so the sender retransmits only the lost segments — cutting recovery bandwidth from O(window) to O(lost) and recovery time to roughly 1 RTT (all retransmissions sent together).

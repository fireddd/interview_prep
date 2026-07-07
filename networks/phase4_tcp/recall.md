# Recall — Phase 4: TCP

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track networks/phase4_tcp`.

## Day 23 — TCP Segment Format
- Q: What is the min and max TCP header size, and what field controls it?
  A: Min 20 bytes, max 60 bytes. The 4-bit Data Offset field gives the
     header length in 32-bit words: 5 (20 bytes, no options) up to 15
     (60 bytes, 40 bytes of options). A real Linux SYN carries MSS +
     SACK-perm + timestamps + wscale + NOPs = ~20 option bytes -> 40-byte
     header, the common "40-byte SYN".

- Q: Why does the TCP checksum cover a pseudo-header built from IP fields?
  A: The pseudo-header (src IP, dst IP, protocol, TCP length) binds the
     segment to its IP context. Without it, a segment misrouted to the
     wrong host could still pass its checksum. Including the IP addresses
     is a deliberate layering violation that catches misdelivery. With
     kernel bypass you must build it correctly or the receiver drops silently.

- Q: Sequence numbers count bytes, not segments — why does that matter on fast links?
  A: The 32-bit sequence space wraps at ~4.3 GB, which on a 10 Gbps link
     is ~3.4 seconds. Old delayed segments could be mistaken for current
     data after a wrap. PAWS (via TCP timestamps) disambiguates by
     rejecting segments whose timestamp is older than the latest seen.

- Q: What's the difference between PSH and URG, and why does PSH matter in HFT?
  A: PSH tells the receiving stack to deliver buffered data to the app
     immediately instead of waiting for a fuller buffer; URG marks
     out-of-band urgent data via the Urgent Pointer (rarely used, handled
     inconsistently). PSH matters because buffered delivery adds latency
     to market-data processing — feed segments typically carry PSH.

## Day 24 — TCP Three-Way Handshake
- Q: Why does connection setup need three packets, not two?
  A: Two packets (SYN, SYN-ACK) leave the server unable to confirm the
     client received its ISN. Old duplicate SYNs could make the server
     allocate resources for phantom connections. The third packet (ACK)
     proves the client is live and acknowledges the server's ISN — it's
     the two-generals confirmation that disambiguates stale from new SYNs.

- Q: Why must ISNs be unpredictable, and how are they generated today?
  A: Predictable ISNs enable blind TCP session hijacking — an attacker who
     guesses the server's ISN can forge in-sequence packets and inject data
     without seeing return traffic (the Mitnick attack). RFC 6528 uses
     ISN = Hash(4-tuple, secret_key) + timer, cryptographically
     unpredictable to outsiders while still increasing over time.

- Q: How do SYN cookies defend against a SYN flood, and what's the trade-off?
  A: Instead of allocating a TCB per SYN (which a flood of spoofed SYNs
     exhausts), the server encodes connection parameters into the SYN-ACK's
     ISN via a hash. When the ACK returns, it recomputes the hash from
     ack-1 to validate, then allocates state — zero state per SYN. Trade-off:
     TCP options (window scale, SACK, timestamps) can't be preserved in the ISN.

- Q: Why do HFT firms pre-establish connections before market open?
  A: The handshake costs a full RTT before the first data byte. At ~100 us
     RTT to an exchange, that's 100 us of setup latency you can't afford
     when reacting in single-digit microseconds. Pre-connecting eliminates
     it; heartbeats keep connections warm to prevent idle timeout and
     detect path failure early. TFO helps only on reconnects.

## Day 25 — TCP State Machine
- Q: Why does TIME_WAIT exist, and how long does it last on Linux?
  A: Two reasons: (1) to re-ACK a retransmitted FIN if the final ACK was
     lost — the active closer needs a TCB to respond; (2) to let old
     duplicate segments expire before a new connection reuses the same
     4-tuple. RFC says 2*MSL; Linux hardcodes it to 60s (TCP_TIMEWAIT_LEN),
     NOT tunable. tcp_fin_timeout controls FIN_WAIT_2, not TIME_WAIT.

- Q: You see 20,000 CLOSE_WAIT sockets on a gateway — what's wrong?
  A: CLOSE_WAIT means the remote sent FIN (exchange disconnected) and you
     ACKed it, but your application never called close(). That's an
     application socket leak — a bug, not normal. Unlike TIME_WAIT (self-
     resolving), CLOSE_WAIT only clears when the app closes the socket or
     the process exits. Fix: close() on every read() returning 0.

- Q: How does TIME_WAIT cause port exhaustion on a rapid-reconnect HFT system?
  A: Each active close to the same destination holds an ephemeral port in
     TIME_WAIT for 60s. With ~28,000 ephemeral ports, sustained reconnect
     rate maxes at ~470 conn/s before exhaustion. Mitigations: SO_REUSEADDR,
     tcp_tw_reuse (safe with timestamps), connection pooling, persistent
     connections, wider port range — you cannot shorten the 60s on Linux.

- Q: What is TIME_WAIT assassination and why is it dangerous?
  A: If a RST arrives for a connection in TIME_WAIT, some stacks destroy
     the TCB immediately. This defeats both purposes: the final ACK can no
     longer be retransmitted, and old duplicates could corrupt a new
     connection on the same 4-tuple. RFC 1337 says ignore RSTs in
     TIME_WAIT; Linux complies.

## Day 26 — TCP Flow Control
- Q: What is the difference between cwnd and rwnd, and which binds in colo HFT?
  A: cwnd (congestion window) is sender-side, protecting the network; rwnd
     (receive window) is receiver-advertised, protecting its buffer. The
     effective window is min(cwnd, rwnd). In co-located HFT the network is
     rarely congested, so rwnd usually binds — especially when a slow
     consumer app can't drain the socket buffer fast enough.

- Q: Why must window scaling be negotiated in the SYN, and what does it fix?
  A: The 16-bit Window field caps the window at 65535 bytes; scaling
     (RFC 7323, Kind=3) left-shifts it by 0–14 for up to ~1 GB. It's a SYN-
     only option — both sides must include it in SYN/SYN-ACK or the whole
     connection runs unscaled. Middleboxes and the peer need the scale factor
     before data flows, so it can't change mid-connection.

- Q: What is a zero window, and what breaks the deadlock it could cause?
  A: When the receiver's buffer fills it advertises rwnd=0 and the sender
     must stop. If the later window-update ACK is lost, both sides would
     wait forever. The persist timer breaks this: the sender periodically
     sends a 1-byte window probe; the receiver's ACK carries the current
     window, resuming flow once space opens.

- Q: Why do HFT systems disable Nagle but keep Clark's solution?
  A: Nagle (sender-side) coalesces small writes while data is unacked,
     adding latency waiting for an ACK before sending a partial segment —
     fatal for small order messages that must ship immediately, so
     TCP_NODELAY is mandatory. Clark's solution (receiver-side) just avoids
     advertising tiny windows; it prevents silly-window syndrome without
     adding send latency, so it stays on.

## Day 27 — TCP Congestion Control
- Q: Why is "slow start" actually fast, and why does it still hurt after a reconnect?
  A: In slow start cwnd += 1 MSS per ACK, so it doubles every RTT —
     exponential, not slow (named relative to TCP's original dump-the-whole-
     window behavior). It hurts because after a reset cwnd restarts at 1 MSS,
     so the first order can send only ~1460 bytes before waiting an RTT.
     HFT firms pre-warm connections with heartbeats to grow cwnd first.

- Q: How does the response to a timeout differ from three duplicate ACKs?
  A: Timeout = severe: ssthresh = cwnd/2, cwnd = 1 MSS, re-enter slow start.
     Three dup ACKs = mild (network still delivering, one loss): fast
     retransmit the lost segment immediately, ssthresh = cwnd/2, cwnd =
     ssthresh (fast recovery), stay in congestion avoidance. Fast recovery
     keeps near operational throughput; timeout collapses to near zero.

- Q: Why does TCP use AIMD instead of AIAD or MIMD?
  A: AIMD (additive increase, multiplicative decrease) is the only one that
     provably converges to fairness across flows sharing a bottleneck. AIAD
     oscillates without converging; MIMD preserves existing unfairness — a
     flow with 2x bandwidth keeps 2x after a decrease. AIMD's asymmetry
     (slow linear rise, sharp halving) is the key to convergence.

## Day 28 — Congestion Control Algorithms
- Q: How does NewReno fix Reno's weakness with multiple losses in one window?
  A: Reno exits fast recovery after the first retransmit is ACKed, then
     discovers the next loss with no more dup ACKs and must timeout —
     collapsing cwnd to 1. NewReno tracks the "recover" high-water sequence
     and treats a partial ACK as a signal to stay in fast recovery,
     retransmitting each newly-revealed loss one per RTT — no timeout.

- Q: Why is Cubic's growth a function of elapsed time rather than RTT count?
  A: RTT-based growth is unfair — a low-RTT flow grows cwnd faster than a
     high-RTT flow on the same bottleneck. Cubic uses a cubic polynomial of
     wall-clock time since the last loss, so two flows with different RTTs
     converge to the same cwnd (RTT-fair). It also keeps 70% on loss (vs
     50% for Reno) and ramps back to W_max fast via its concave-convex curve.

- Q: How is BBR fundamentally different from loss-based algorithms, and when does it win?
  A: BBR builds a model of the path — estimating bottleneck bandwidth
     (max delivery rate) and RTprop (min RTT) — then paces packets to keep
     inflight near BDP, ignoring loss as a congestion signal. It avoids
     bufferbloat, tolerates ~20% loss, and saturates high-BDP WAN links
     (e.g. Chicago–NJ) faster than Cubic. Trade-off: periodic ProbeRTT dips.

## Day 29 — Nagle, Delayed ACK, and the 200ms Trap
- Q: Walk through the 200ms trap — how do Nagle and delayed ACK deadlock?
  A: App does two small writes. The first goes out; Nagle buffers the second
     because the first is unacked. The receiver holds its ACK (delayed ACK,
     up to ~200ms) hoping to piggyback on return data — but it has none.
     So the sender waits for the ACK, the receiver waits to piggyback: ~200ms
     of dead time until the delayed-ACK timer fires and releases the second write.

- Q: Why is TCP_NODELAY the single most important socket option in HFT?
  A: It disables Nagle so every write() ships immediately as its own segment,
     eliminating the coalescing wait for an ACK and the 200ms trap. 200ms =
     200,000 us is an eternity when you react in microseconds; a single
     Nagle-delayed order can miss the market. Set it on every socket, always.

- Q: How does TCP_CORK differ from TCP_NODELAY, and can they combine?
  A: TCP_NODELAY sends everything ASAP; TCP_CORK does the opposite — holds
     all data until a full segment forms or you uncork (or 200ms fires) — for
     batching multi-part messages (e.g. header+body). On Linux you can set
     both: cork takes precedence while active, and on uncork NODELAY flushes
     immediately without Nagle. Never rely on both for the same intent.

- Q: Why is TCP_QUICKACK not a reliable fix, unlike TCP_NODELAY?
  A: TCP_QUICKACK disables delayed ACK on the receiver, but it's not sticky —
     the kernel resets it after processing, treating it as a one-shot hint.
     You'd have to re-set it after every recv(), which is impractical. So the
     preferred fix is TCP_NODELAY on the sender, which is persistent.

## Day 30 — TCP Keepalive, RTO, and Dead Peer Detection
- Q: Why is default TCP keepalive useless for HFT, and how is it tuned?
  A: Defaults: TCP_KEEPIDLE 7200s, TCP_KEEPINTVL 75s, TCP_KEEPCNT 9 →
     ~7875s (~2h11m) to declare a peer dead. HFT needs single-digit-second
     detection, so tune KEEPIDLE 1–5s, KEEPINTVL 1s, KEEPCNT 2–3 → ~4s.
     Many firms also use application-level heartbeats for sub-second detection.

- Q: What is Karn's algorithm and why is it necessary?
  A: When an ACK arrives for a retransmitted segment, you can't tell if it
     acknowledges the original or the retransmission — using it would corrupt
     SRTT/RTTVAR. Karn's rule: don't sample RTT from retransmitted segments,
     and keep the backed-off RTO until a fresh (non-retransmitted) segment is
     cleanly ACKed. So RTO stays elevated through a loss event.

- Q: How does TCP_USER_TIMEOUT complement keepalive?
  A: Keepalive only probes idle connections. TCP_USER_TIMEOUT caps how long
     transmitted data may stay unacknowledged (in ms) before the connection
     is forcibly aborted — it's active-path aware and fires even during data
     transfer (e.g. a feed that suddenly stalls). Best practice: use both,
     keepalive for idle death, USER_TIMEOUT for active-send failures.

## Day 31 — TCP Socket Tuning
- Q: Why does the kernel double the SO_SNDBUF/SO_RCVBUF you request?
  A: The extra half is kernel bookkeeping overhead — sk_buff structures,
     headers, alignment, metadata — so usable payload space roughly matches
     what you asked for. getsockopt() returns the doubled value. This is
     Linux-specific behavior.

- Q: What's the downside of calling setsockopt(SO_RCVBUF) manually?
  A: It disables TCP auto-tuning for that socket — the kernel won't grow the
     buffer dynamically anymore. Often it's better to raise net.core.rmem_max
     and tcp_rmem's max and let auto-tuning work. Set fixed buffers only when
     you've measured the BDP and want deterministic sizing.

- Q: Why might an HFT firm disable TCP timestamps and SACK on internal links?
  A: Timestamps add ~12 bytes/segment (option + NOP padding) — significant
     on tiny order messages — and on stable, known-RTT colo links RTTM adds
     no value and PAWS risk is negligible. SACK helps only under loss; on
     ultra-low-loss DC fabrics it's rarely triggered, so its overhead isn't
     justified. Trade-off: lose PAWS protection and fast selective recovery.

## Day 32 — TCP Extensions
- Q: How does TCP Fast Open save an RTT, and what stops it being abused?
  A: On a repeat connection the client sends application data inside the SYN
     along with a TFO cookie the server issued earlier; the server validates
     the cookie and delivers the data before the handshake finishes — saving
     1 RTT. The cookie (an encrypted hash of the client) prevents SYN-flood-
     with-data amplification from spoofed sources.

- Q: How does SACK change loss recovery, and why is it critical for feeds?
  A: Plain cumulative ACKs only report the highest contiguous byte, so one
     lost segment forces retransmitting everything after it (go-back-N). SACK
     lets the receiver report the non-contiguous blocks it holds; the sender's
     scoreboard shows exactly the holes and retransmits only those. On a busy
     feed this turns recovery from O(window) to O(lost segments).

- Q: What is DSACK, and why does it matter on ECMP data-center fabrics?
  A: DSACK reports a duplicate segment as the first SACK block, falling below
     the cumulative ACK — telling the sender its retransmission was spurious
     (the packet was reordered, not lost). This lets algorithms like Eifel/
     F-RTO undo an unnecessary cwnd halving. On ECMP/LAG paths where
     reordering is common, DSACK prevents false congestion signals.

- Q: How does ECN avoid the latency spike that packet-drop congestion causes?
  A: Without ECN a full switch buffer drops packets; the sender learns via
     3 dup ACKs (~1 RTT) or RTO (~200ms), a latency spike for those bytes.
     With ECN the switch marks CE in the IP header instead of dropping; the
     receiver echoes ECE, the sender gently reduces cwnd and sets CWR. No
     loss, no retransmission — a smooth reduction instead of a data gap.

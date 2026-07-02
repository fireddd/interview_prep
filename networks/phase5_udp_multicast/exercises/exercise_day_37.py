"""
Day 37: Reliable Multicast

Reliable multicast solves a fundamental problem: UDP multicast is inherently
unreliable, but many applications (market data feeds, replicated state machines,
distributed caches) need every receiver to get every message. The challenge is
achieving reliability without the O(N) feedback implosion that would occur if
every receiver sent ACKs.

Key concepts:
- PGM (Pragmatic General Multicast, RFC 3208): a NACK-based reliable multicast
  protocol. Receivers detect gaps via sequence numbers and send NACKs only for
  missing data, shifting the burden from "confirm everything received" to
  "complain only about what is missing."
- Transmit window: the sender maintains a window of recently sent packets so it
  can retransmit on NACK. The window advances when all receivers have caught up.
- NAK suppression: if multiple receivers miss the same packet, only one NAK
  should reach the sender. Receivers set a random back-off timer and cancel
  their NAK if they hear another receiver's NAK for the same sequence.
- FEC (Forward Error Correction): proactively send redundant data so receivers
  can reconstruct missing packets without any feedback at all.

In HFT, market data feeds (e.g., CME MDP 3.0, Nasdaq ITCH via multicast) use
sequence numbers so that gaps are detected immediately. Recovery is typically
done via a TCP retransmission server or a secondary multicast channel, but the
gap detection and NACK logic is identical in principle.

QUIZ
----

Q1: In PGM (Pragmatic General Multicast), what mechanism do receivers use to
    request retransmission of lost data?
    A) They send ACKs for every received packet
    B) They send NACKs (negative acknowledgements) for missing packets
    C) They poll the sender periodically for updates
    D) They request the full stream to be replayed from the beginning

Q2: Why is NACK-based reliability preferred over ACK-based reliability in
    one-to-many multicast?
    A) NACKs are smaller packets than ACKs
    B) NACKs avoid O(N) feedback implosion since only receivers with loss respond
    C) NACKs are encrypted while ACKs are not
    D) NACKs use TCP while ACKs use UDP

Q3: A receiver has seen sequence numbers [1, 2, 3, 7, 8, 9]. What is the gap?
    A) Sequences 4-6 are missing
    B) Sequences 0 and 10 are missing
    C) Sequence 7 is duplicated
    D) No gap exists; the stream is complete

Q4: What is the purpose of the transmit window in a reliable multicast sender?
    A) To limit the rate at which new data is sent
    B) To buffer sent packets so they can be retransmitted upon NACK
    C) To encrypt data before transmission
    D) To compress multiple packets into a single frame

Q5: What is NAK suppression and why is it important?
    A) It drops all NAKs to reduce network traffic
    B) It lets receivers back off randomly and cancel their NAK if another
       receiver already sent one for the same gap, preventing NAK implosion
    C) It converts NAKs into ACKs for efficiency
    D) It prioritizes NAKs from receivers closest to the sender


QUIZ ANSWERS
------------

Q1: B) They send NACKs (negative acknowledgements) for missing packets.
    PGM is NACK-based. Receivers track sequence numbers and only send feedback
    when they detect a gap, keeping the feedback volume proportional to the
    loss rate rather than the receiver count.

Q2: B) NACKs avoid O(N) feedback implosion since only receivers with loss respond.
    With ACK-based reliability, every receiver must confirm every packet, producing
    O(N) messages per data packet. With NACKs, only receivers that experienced
    loss respond, and NAK suppression further reduces traffic.

Q3: A) Sequences 4-6 are missing.
    The receiver saw 1-3 and then 7-9, so sequences 4, 5, and 6 were lost in
    transit and need to be retransmitted.

Q4: B) To buffer sent packets so they can be retransmitted upon NACK.
    The sender cannot discard a packet until all receivers have it. The transmit
    window holds recent packets; once the trailing edge advances past a sequence
    number, that packet can no longer be retransmitted.

Q5: B) It lets receivers back off randomly and cancel their NAK if another
       receiver already sent one for the same gap, preventing NAK implosion.
    Without suppression, if 1000 receivers all miss the same packet, all 1000
    would send a NAK. With suppression, each receiver waits a random interval
    and listens for NAKs from others; if it hears one, it cancels its own.
"""

import time
import random
import struct
import socket
import collections

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISES
# ---------------------------------------------------------------------------


def exercise_1():
    """
    Exercise 1: Gap Detector

    Given a list of received sequence numbers (possibly out of order, possibly
    with duplicates), identify all gaps -- contiguous ranges of missing sequence
    numbers between the minimum and maximum received.

    TODO:
    - Write a function detect_gaps(received_seqs) that returns a list of
      (start, end) tuples representing inclusive ranges of missing sequences.
    - Example: received = [1, 2, 3, 7, 8, 12]
      Expected gaps: [(4, 6), (9, 11)]
    - Handle edge cases: empty input, no gaps, single element, duplicates.
    - In HFT, this runs on every incoming packet to detect loss immediately.
    """
    pass


def exercise_2():
    """
    Exercise 2: NACK Generator

    Given a list of detected gaps (as produced by Exercise 1), generate NACK
    messages. Each NACK message is a dictionary containing:
      - 'type': 'NACK'
      - 'gap_start': first missing sequence number
      - 'gap_end': last missing sequence number (inclusive)
      - 'timestamp': time the NACK was generated (use time.time())
      - 'receiver_id': an identifier for this receiver

    TODO:
    - Write a function generate_nacks(gaps, receiver_id) that returns a list
      of NACK message dicts.
    - Write a function encode_nack(nack_dict) that serializes a NACK to bytes
      using struct.pack (for wire format). Use format: 1 byte type (0x01 for
      NACK), 4 bytes gap_start, 4 bytes gap_end, 8 bytes timestamp (double),
      4 bytes receiver_id.
    - Write a function decode_nack(data) that deserializes bytes back to a dict.
    - This is exactly how a PGM receiver would build its retransmission request.
    """
    pass


def exercise_3():
    """
    Exercise 3: Transmit Window Manager

    Implement a sliding transmit window for a reliable multicast sender.

    TODO:
    - Create a class TransmitWindow with:
        - __init__(self, max_size): initialize with a maximum window size
        - send(self, seq_num, data) -> bool: add a packet to the window.
          Returns False if the window is full.
        - get_for_retransmit(self, seq_num) -> data or None: retrieve a packet
          by sequence number for retransmission.
        - ack(self, seq_num): mark a sequence as acknowledged; advance the
          window's trailing edge past all contiguous acknowledged sequences.
        - get_window_bounds(self) -> (trailing_edge, leading_edge): return the
          current window boundaries.
        - pending_count(self) -> int: return count of unacknowledged packets.
    - The window should be memory-efficient: once a packet is ACKed and the
      trailing edge advances past it, the data should be freed.
    - In HFT, the transmit window size directly impacts recovery latency vs
      memory usage.
    """
    pass


def exercise_4():
    """
    Exercise 4: NAK Suppression

    Implement timer-based NAK suppression. When a receiver detects a gap, it
    does not immediately send a NAK. Instead, it starts a random back-off timer.
    If it hears another receiver's NAK for the same gap before the timer fires,
    it suppresses (cancels) its own NAK.

    TODO:
    - Create a class NakSuppressor with:
        - __init__(self, receiver_id, max_backoff_ms=50): initialize with this
          receiver's ID and the maximum random back-off in milliseconds.
        - schedule_nak(self, gap_start, gap_end) -> float: schedule a NAK for
          the given gap. Returns the back-off delay chosen (in seconds).
          Store the scheduled NAK with its fire time.
        - on_nak_heard(self, gap_start, gap_end, sender_id): called when a NAK
          from another receiver is heard. If it covers the same gap (any
          overlap), suppress (remove) the pending NAK.
        - get_ready_naks(self) -> list: return and remove all NAKs whose timers
          have expired (i.e., fire_time <= current time). These should be sent.
        - pending_count(self) -> int: number of NAKs still waiting.
    - Simulate a scenario with 5 receivers all missing the same packet. Show
      that only 1-2 NAKs are actually sent.
    """
    pass


def exercise_5():
    """
    Exercise 5: Reliability Comparison

    Compare three reliable multicast approaches under simulated loss:
      1. ACK-based: every receiver ACKs every packet. Sender retransmits if
         no ACK received within timeout.
      2. NACK-based: receivers only send NACKs on detected gaps. Sender
         retransmits on NACK.
      3. FEC-based: sender sends N data packets + K parity packets. Receivers
         can reconstruct any K missing packets from the remaining N packets
         (simplified XOR-based FEC for this exercise).

    TODO:
    - Write a function simulate_multicast(num_packets, num_receivers, loss_rate,
      method) that returns a dict with:
        - 'packets_sent': total packets sent (including retransmissions/FEC)
        - 'feedback_messages': total feedback messages (ACKs or NACKs)
        - 'recovery_rounds': number of retransmission rounds needed
        - 'all_receivers_complete': bool, did everyone get everything?
    - For FEC, implement simple XOR parity: for every group of 4 data packets,
      send 1 parity packet (XOR of the 4). A receiver missing 1 of the 5 can
      recover.
    - Run all three methods with the same loss scenario and print a comparison
      table.
    - This directly illustrates why HFT feeds use NACK-based recovery with
      FEC as a supplement.
    """
    pass


# ---------------------------------------------------------------------------
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ---------------------------------------------------------------------------


def solution_1():
    """Solution: Gap Detector"""

    def detect_gaps(received_seqs):
        if not received_seqs:
            return []
        unique = sorted(set(received_seqs))
        if len(unique) < 2:
            return []
        gaps = []
        for i in range(1, len(unique)):
            if unique[i] - unique[i - 1] > 1:
                gap_start = unique[i - 1] + 1
                gap_end = unique[i] - 1
                gaps.append((gap_start, gap_end))
        return gaps

    # Test cases
    print("=== Solution 1: Gap Detector ===")

    test_cases = [
        ([1, 2, 3, 7, 8, 12], [(4, 6), (9, 11)]),
        ([1, 2, 3, 4, 5], []),
        ([1, 5], [(2, 4)]),
        ([], []),
        ([10], []),
        ([3, 1, 1, 7, 3, 2, 10], [(4, 6), (8, 9)]),  # duplicates, unordered
        ([1, 100], [(2, 99)]),
    ]

    for received, expected in test_cases:
        result = detect_gaps(received)
        status = "PASS" if result == expected else "FAIL"
        print(f"  [{status}] detect_gaps({received}) = {result}")
        if result != expected:
            print(f"         expected: {expected}")

    # HFT scenario: continuous market data feed
    feed = list(range(1, 10001))
    # Simulate 0.1% loss
    random.seed(42)
    lost = set(random.sample(feed, 10))
    received = [s for s in feed if s not in lost]
    gaps = detect_gaps(received)
    print(f"\n  HFT scenario: 10000 packets, {len(lost)} lost, {len(gaps)} gaps detected")
    for g in gaps:
        print(f"    Gap: seq {g[0]}-{g[1]} ({g[1] - g[0] + 1} packets)")
    print()


def solution_2():
    """Solution: NACK Generator"""

    NACK_TYPE = 0x01
    NACK_FORMAT = "!B I I d I"  # type, gap_start, gap_end, timestamp, receiver_id
    NACK_SIZE = struct.calcsize(NACK_FORMAT)

    def generate_nacks(gaps, receiver_id):
        nacks = []
        for gap_start, gap_end in gaps:
            nacks.append({
                "type": "NACK",
                "gap_start": gap_start,
                "gap_end": gap_end,
                "timestamp": time.time(),
                "receiver_id": receiver_id,
            })
        return nacks

    def encode_nack(nack_dict):
        return struct.pack(
            NACK_FORMAT,
            NACK_TYPE,
            nack_dict["gap_start"],
            nack_dict["gap_end"],
            nack_dict["timestamp"],
            nack_dict["receiver_id"],
        )

    def decode_nack(data):
        msg_type, gap_start, gap_end, timestamp, receiver_id = struct.unpack(
            NACK_FORMAT, data
        )
        return {
            "type": "NACK" if msg_type == NACK_TYPE else "UNKNOWN",
            "gap_start": gap_start,
            "gap_end": gap_end,
            "timestamp": timestamp,
            "receiver_id": receiver_id,
        }

    print("=== Solution 2: NACK Generator ===")

    gaps = [(4, 6), (9, 11), (15, 15)]
    receiver_id = 1001

    nacks = generate_nacks(gaps, receiver_id)
    print(f"  Generated {len(nacks)} NACKs for {len(gaps)} gaps:")
    for nack in nacks:
        print(f"    NACK: seq {nack['gap_start']}-{nack['gap_end']}, "
              f"receiver={nack['receiver_id']}")

        # Round-trip encode/decode
        encoded = encode_nack(nack)
        decoded = decode_nack(encoded)
        match = (decoded["gap_start"] == nack["gap_start"] and
                 decoded["gap_end"] == nack["gap_end"] and
                 decoded["receiver_id"] == nack["receiver_id"])
        print(f"      Wire format: {len(encoded)} bytes, round-trip: "
              f"{'PASS' if match else 'FAIL'}")

    print(f"\n  NACK wire size: {NACK_SIZE} bytes (compact enough for "
          f"low-latency recovery)")
    print()


def solution_3():
    """Solution: Transmit Window Manager"""

    class TransmitWindow:
        def __init__(self, max_size):
            self.max_size = max_size
            self.buffer = collections.OrderedDict()
            self.acked = set()
            self.trailing_edge = 0  # lowest unacknowledged seq
            self.leading_edge = 0   # highest seq + 1

        def send(self, seq_num, data):
            if len(self.buffer) >= self.max_size:
                return False
            self.buffer[seq_num] = data
            if seq_num >= self.leading_edge:
                self.leading_edge = seq_num + 1
            if self.trailing_edge == 0 or seq_num < self.trailing_edge:
                self.trailing_edge = seq_num
            return True

        def get_for_retransmit(self, seq_num):
            return self.buffer.get(seq_num, None)

        def ack(self, seq_num):
            self.acked.add(seq_num)
            # Advance trailing edge past contiguous acked range
            while self.trailing_edge in self.acked:
                if self.trailing_edge in self.buffer:
                    del self.buffer[self.trailing_edge]
                self.acked.discard(self.trailing_edge)
                self.trailing_edge += 1

        def get_window_bounds(self):
            return (self.trailing_edge, self.leading_edge)

        def pending_count(self):
            return len(self.buffer)

    print("=== Solution 3: Transmit Window Manager ===")

    window = TransmitWindow(max_size=8)

    # Send 8 packets
    for i in range(1, 9):
        result = window.send(i, f"market_data_seq_{i}".encode())
        print(f"  send(seq={i}): {'ok' if result else 'window full'}")

    # Window should be full
    result = window.send(9, b"overflow")
    print(f"  send(seq=9): {'ok' if result else 'window full (expected)'}")

    print(f"  Window bounds: {window.get_window_bounds()}, "
          f"pending: {window.pending_count()}")

    # Simulate retransmission request for seq 3
    retransmit_data = window.get_for_retransmit(3)
    print(f"  Retransmit seq 3: {retransmit_data}")

    # ACK packets 1-4 (simulating all receivers caught up through seq 4)
    for seq in [1, 2, 3, 4]:
        window.ack(seq)
    print(f"  After ACK 1-4: bounds={window.get_window_bounds()}, "
          f"pending={window.pending_count()}")

    # Now we can send more
    for i in range(9, 13):
        result = window.send(i, f"market_data_seq_{i}".encode())
        print(f"  send(seq={i}): {'ok' if result else 'window full'}")

    print(f"  Final bounds: {window.get_window_bounds()}, "
          f"pending={window.pending_count()}")

    # ACK out of order to show trailing edge logic
    window.ack(6)
    window.ack(5)
    print(f"  After ACK 5,6: bounds={window.get_window_bounds()}, "
          f"pending={window.pending_count()}")
    window.ack(7)
    window.ack(8)
    print(f"  After ACK 7,8: bounds={window.get_window_bounds()}, "
          f"pending={window.pending_count()}")
    print()


def solution_4():
    """Solution: NAK Suppression"""

    class NakSuppressor:
        def __init__(self, receiver_id, max_backoff_ms=50):
            self.receiver_id = receiver_id
            self.max_backoff_ms = max_backoff_ms
            # key: (gap_start, gap_end), value: fire_time
            self.pending = {}

        def schedule_nak(self, gap_start, gap_end):
            backoff_s = random.uniform(0, self.max_backoff_ms / 1000.0)
            fire_time = time.time() + backoff_s
            self.pending[(gap_start, gap_end)] = fire_time
            return backoff_s

        def on_nak_heard(self, gap_start, gap_end, sender_id):
            if sender_id == self.receiver_id:
                return  # ignore our own NAKs
            # Suppress any pending NAK that overlaps with the heard NAK
            to_remove = []
            for (gs, ge) in self.pending:
                # Check for overlap: two ranges [gs, ge] and [gap_start, gap_end]
                if gs <= gap_end and ge >= gap_start:
                    to_remove.append((gs, ge))
            for key in to_remove:
                del self.pending[key]

        def get_ready_naks(self):
            now = time.time()
            ready = []
            remaining = {}
            for key, fire_time in self.pending.items():
                if fire_time <= now:
                    ready.append({
                        "type": "NACK",
                        "gap_start": key[0],
                        "gap_end": key[1],
                        "receiver_id": self.receiver_id,
                    })
                else:
                    remaining[key] = fire_time
            self.pending = remaining
            return ready

        def pending_count(self):
            return len(self.pending)

    print("=== Solution 4: NAK Suppression ===")

    random.seed(42)
    num_receivers = 5
    gap = (100, 105)  # All receivers miss the same range

    suppressors = [NakSuppressor(receiver_id=i, max_backoff_ms=50)
                   for i in range(num_receivers)]

    # All receivers detect the same gap and schedule NAKs
    backoffs = []
    for s in suppressors:
        delay = s.schedule_nak(gap[0], gap[1])
        backoffs.append((s.receiver_id, delay))
        print(f"  Receiver {s.receiver_id} scheduled NAK with "
              f"backoff {delay*1000:.1f} ms")

    # Sort by backoff to simulate time progression
    backoffs.sort(key=lambda x: x[1])
    first_id = backoffs[0][0]
    print(f"\n  Receiver {first_id} fires first (shortest backoff)")

    # The first receiver's NAK is heard by all others
    naks_sent = []
    first_nak = suppressors[first_id].get_ready_naks()
    # Force the first one to fire by manipulating time (for demo)
    suppressors[first_id].pending[(gap[0], gap[1])] = 0
    first_nak = suppressors[first_id].get_ready_naks()
    if first_nak:
        naks_sent.append(first_nak[0])
        print(f"  Receiver {first_id} sends NAK for seq {gap[0]}-{gap[1]}")

        # All other receivers hear the NAK and suppress theirs
        for s in suppressors:
            if s.receiver_id != first_id:
                s.on_nak_heard(gap[0], gap[1], first_id)

    # Check how many are still pending
    still_pending = sum(s.pending_count() for s in suppressors)
    total_naks = len(naks_sent)
    print(f"\n  Results:")
    print(f"    Receivers that missed data: {num_receivers}")
    print(f"    NAKs actually sent:         {total_naks}")
    print(f"    NAKs suppressed:            {num_receivers - total_naks}")
    print(f"    Still pending:              {still_pending}")
    print(f"    Reduction:                  {(1 - total_naks/num_receivers)*100:.0f}%")
    print()


def solution_5():
    """Solution: Reliability Comparison"""

    def simulate_multicast(num_packets, num_receivers, loss_rate, method,
                           rng=None):
        if rng is None:
            rng = random.Random(99)

        total_sent = 0
        feedback_msgs = 0
        rounds = 0

        # Each receiver tracks which packets it has
        receivers = [set() for _ in range(num_receivers)]

        if method == "ack":
            # Round 1: send all packets
            total_sent += num_packets
            for r in receivers:
                for seq in range(num_packets):
                    if rng.random() > loss_rate:
                        r.add(seq)

            # Each receiver ACKs every received packet
            for r in receivers:
                feedback_msgs += len(r)

            # Retransmission rounds until complete
            max_rounds = 20
            while rounds < max_rounds:
                missing_any = False
                for r in receivers:
                    missing = set(range(num_packets)) - r
                    if missing:
                        missing_any = True
                        # Sender retransmits missing packets (detected by lack of ACK)
                        total_sent += len(missing)
                        for seq in missing:
                            if rng.random() > loss_rate:
                                r.add(seq)
                        # Receiver sends ACKs for newly received
                        feedback_msgs += len(r)
                if not missing_any:
                    break
                rounds += 1

        elif method == "nack":
            # Round 1: send all packets
            total_sent += num_packets
            for r in receivers:
                for seq in range(num_packets):
                    if rng.random() > loss_rate:
                        r.add(seq)

            # Only receivers with loss send NACKs
            max_rounds = 20
            while rounds < max_rounds:
                nack_seqs = set()
                any_missing = False
                for r in receivers:
                    missing = set(range(num_packets)) - r
                    if missing:
                        any_missing = True
                        # Receiver sends one NACK per gap (simplified: per seq)
                        # With NAK suppression, count unique missing seqs only once
                        new_nacks = missing - nack_seqs
                        feedback_msgs += len(new_nacks)
                        nack_seqs |= missing
                if not any_missing:
                    break
                # Sender retransmits NACKed sequences
                total_sent += len(nack_seqs)
                for r in receivers:
                    for seq in nack_seqs:
                        if seq not in r and rng.random() > loss_rate:
                            r.add(seq)
                rounds += 1

        elif method == "fec":
            # Send data packets plus FEC parity (1 parity per 4 data packets)
            group_size = 4
            num_groups = (num_packets + group_size - 1) // group_size
            fec_packets = num_groups  # one parity per group
            total_sent += num_packets + fec_packets

            for r in receivers:
                for seq in range(num_packets):
                    if rng.random() > loss_rate:
                        r.add(seq)

                # FEC recovery: for each group, if exactly 1 packet is missing
                # and the parity packet was received, recover it
                for g in range(num_groups):
                    group_start = g * group_size
                    group_end = min(group_start + group_size, num_packets)
                    group_seqs = set(range(group_start, group_end))
                    received_in_group = group_seqs & r
                    missing_in_group = group_seqs - r

                    parity_received = rng.random() > loss_rate
                    if parity_received and len(missing_in_group) == 1:
                        r |= missing_in_group  # recover via XOR

            # Check if any still missing, do NACK-based fallback
            max_rounds = 20
            while rounds < max_rounds:
                nack_seqs = set()
                any_missing = False
                for r in receivers:
                    missing = set(range(num_packets)) - r
                    if missing:
                        any_missing = True
                        new_nacks = missing - nack_seqs
                        feedback_msgs += len(new_nacks)
                        nack_seqs |= missing
                if not any_missing:
                    break
                total_sent += len(nack_seqs)
                for r in receivers:
                    for seq in nack_seqs:
                        if seq not in r and rng.random() > loss_rate:
                            r.add(seq)
                rounds += 1

        all_complete = all(len(r) == num_packets for r in receivers)

        return {
            "packets_sent": total_sent,
            "feedback_messages": feedback_msgs,
            "recovery_rounds": rounds,
            "all_receivers_complete": all_complete,
        }

    print("=== Solution 5: Reliability Comparison ===")

    num_packets = 1000
    num_receivers = 50
    loss_rates = [0.01, 0.05, 0.10]

    for loss_rate in loss_rates:
        print(f"\n  Loss rate: {loss_rate*100:.0f}% | "
              f"{num_packets} packets | {num_receivers} receivers")
        print(f"  {'Method':<12} {'Pkts Sent':>10} {'Feedback':>10} "
              f"{'Rounds':>8} {'Complete':>10}")
        print(f"  {'-'*12} {'-'*10} {'-'*10} {'-'*8} {'-'*10}")

        for method in ["ack", "nack", "fec"]:
            result = simulate_multicast(
                num_packets, num_receivers, loss_rate, method,
                rng=random.Random(42)
            )
            print(f"  {method.upper():<12} {result['packets_sent']:>10} "
                  f"{result['feedback_messages']:>10} "
                  f"{result['recovery_rounds']:>8} "
                  f"{'yes' if result['all_receivers_complete'] else 'NO':>10}")

    print("\n  Key takeaways:")
    print("  - ACK-based: highest feedback volume (O(N * packets))")
    print("  - NACK-based: feedback proportional to loss, not receiver count")
    print("  - FEC: fewest rounds, small overhead, but cannot handle burst loss")
    print("  - HFT feeds typically combine NACK + FEC for minimal latency")
    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Day 37: Reliable Multicast\n")
    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()
    print("All solutions complete.")

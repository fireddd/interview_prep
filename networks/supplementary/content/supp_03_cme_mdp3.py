"""
===============================================================================
SUPPLEMENTARY 3 — CME MDP3 (MARKET DATA PLATFORM 3.0)
===============================================================================

Gap filled: Phase 6 Day 45 (ITCH & OUCH — generic exchange protocols)
Asked at: Jump Trading, HRT

The main curriculum covers NASDAQ ITCH/OUCH and generic FIX. Jump Trading
specifically asks about CME Globex protocols because they trade heavily
on CME futures. MDP3 is CME's binary market data protocol, replacing the
older FIX/FAST encoding.

=============================================================================
SECTION 1: CME MDP3 OVERVIEW
=============================================================================

CME MDP3 (Market Data Platform 3.0) delivers CME Globex market data:
  - Real-time order book updates (top-of-book and full depth)
  - Trade messages
  - Instrument definitions (contract specs, tick sizes, expiries)
  - Market status (open, close, halt)

Key design choices:
  - Binary encoding using SBE (Simple Binary Encoding)
  - UDP multicast transport (incremental + snapshot feeds)
  - Multiple messages per UDP packet
  - Sequence numbered for gap detection
  - A/B feed redundancy (identical data on two multicast groups)

    CME Matching Engine
    +-----------------------+
    |  Globex               |
    |  Matching Engine      |
    +-----------+-----------+
                |
         +------+------+
         |             |
    +----v----+   +----v----+
    | Feed A  |   | Feed B  |   ← Identical content, different multicast
    | 224.0.31|   | 224.0.32|     groups. Subscribers use both for
    | .x:port |   | .x:port |     redundancy and gap filling.
    +---------+   +---------+
         |             |
         +------+------+
                |
    +-----------v-----------+
    |  Your Feed Handler    |
    |  - A/B arbitration    |
    |  - Gap detection      |
    |  - Book building      |
    +-----------------------+

INTERVIEW: "What is CME MDP3?"
    CME's binary market data protocol for Globex. It uses SBE encoding
    over UDP multicast. Data arrives on redundant A/B feeds. The feed
    handler must arbitrate between feeds, detect sequence gaps, and
    maintain order books from incremental updates.

=============================================================================
SECTION 2: TRANSPORT — UDP MULTICAST CHANNELS
=============================================================================

MDP3 organizes data into CHANNELS, each carrying a set of instruments.

    Channel types:
    +-------------------+--------------------------------------------+
    | Feed              | Purpose                                    |
    +-------------------+--------------------------------------------+
    | Incremental       | Real-time updates (book changes, trades)   |
    | Snapshot (cyclic)  | Full book state, cycles continuously       |
    | Instrument Def    | Contract specifications, sent at startup   |
    +-------------------+--------------------------------------------+

    Multicast groups (example):
      Channel 310 (ES, NQ futures):
        Incremental A: 224.0.31.1:14310
        Incremental B: 224.0.32.1:15310
        Snapshot A:    224.0.31.1:14311
        Snapshot B:    224.0.32.1:15311

    Each UDP packet has a SEQUENCE NUMBER. Packets on Feed A and Feed B
    carry the SAME sequence numbers. If you miss seq 100 on Feed A,
    check Feed B — it likely has it.

=============================================================================
SECTION 3: PACKET AND MESSAGE STRUCTURE
=============================================================================

Each UDP packet contains:
  1. Binary Packet Header (12 bytes)
  2. One or more SBE messages (variable length)

    +--------------------------------------------------+
    | UDP Packet                                        |
    +--------------------------------------------------+
    | Packet Header (12 bytes)                          |
    |   - msg_seq_num (uint32): packet sequence number  |
    |   - sending_time (uint64): nanosecond timestamp   |
    +--------------------------------------------------+
    | Message 1                                         |
    |   - msg_size (uint16)                             |
    |   - SBE Header (8 bytes)                          |
    |     - block_length (uint16)                       |
    |     - template_id (uint16)                        |
    |     - schema_id (uint16)                          |
    |     - version (uint16)                            |
    |   - Message body (variable)                       |
    +--------------------------------------------------+
    | Message 2                                         |
    |   ...                                             |
    +--------------------------------------------------+

    Important template IDs:
      32 — MDIncrementalRefreshBook46     (book updates)
      36 — MDIncrementalRefreshTradeSummary48  (trades)
      38 — SnapshotFullRefresh52          (snapshot)
      41 — SecurityDefinition            (instrument def)
      46 — ChannelReset                   (reset sequence)

INTERVIEW: "How are CME MDP3 messages structured?"
    Each UDP packet has a 12-byte header (sequence number + nanosecond
    timestamp), followed by one or more SBE-encoded messages. Each
    message has a 2-byte size prefix and an 8-byte SBE header containing
    template_id (identifies message type) and block_length (fixed body
    size). The message body contains fixed fields followed by optional
    repeating groups.

=============================================================================
SECTION 4: A/B FEED ARBITRATION
=============================================================================

Both Feed A and Feed B carry identical messages with the same sequence
numbers. The feed handler must arbitrate:

    Strategy: "First wins"
    1. Listen on both A and B multicast groups
    2. For each incoming packet, check its sequence number
    3. If seq > expected: GAP detected (handle separately)
    4. If seq == expected: PROCESS it, advance expected
    5. If seq < expected: DUPLICATE, discard (already processed from other feed)

    Feed A:  [100] [101] [---] [103] [104]     ← missed 102
    Feed B:  [100] [101] [102] [103] [104]

    Arbitrator output:
      100 from A (first)
      101 from A (first)
      102 from B (A missed it)
      103 from A (first)
      104 from A (first)

INTERVIEW: "How does A/B feed arbitration work?"
    Both feeds carry identical sequence-numbered messages. The handler
    processes whichever feed delivers each sequence number first and
    discards duplicates from the other. If one feed has a gap, the other
    likely fills it. If both miss the same sequence, fall back to the
    TCP replay channel or snapshot recovery.

=============================================================================
SECTION 5: GAP DETECTION AND RECOVERY
=============================================================================

    Gap recovery options (in order of preference):

    1. Cross-feed recovery: Check the other A/B feed
       - Latency: ~0 (packet may already be buffered)
       - Best case: gap exists on only one feed

    2. TCP Replay: Request specific messages by sequence range
       - Latency: milliseconds (TCP connection + request/response)
       - CME provides replay servers for each channel

    3. Snapshot recovery: Join the snapshot feed
       - The snapshot feed continuously cycles full book state
       - Wait for the snapshot cycle to reach your instruments
       - Then re-apply incrementals from snapshot's lastMsgSeqNumProcessed
       - Latency: seconds (must wait for full snapshot cycle)

    Gap handling state machine:
      NORMAL → (gap detected) → RECOVERING
      RECOVERING → (gap filled via cross-feed/replay) → NORMAL
      RECOVERING → (timeout) → SNAPSHOT_RECOVERY
      SNAPSHOT_RECOVERY → (snapshot received) → NORMAL

INTERVIEW: "What happens when you detect a sequence gap in CME market data?"
    First check the other A/B feed. If both are missing it, request a
    TCP replay for the missing range. If replay fails or the gap is too
    large, switch to snapshot recovery: join the snapshot feed, wait for
    the full book state, then resume incrementals from the snapshot's
    last processed sequence number. During recovery, you must queue
    incoming incrementals and apply them after the snapshot.

=============================================================================
SECTION 6: OTHER EXCHANGE PROTOCOLS (COMPARISON)
=============================================================================

    Protocol        | Exchange    | Encoding | Transport
    ----------------|-------------|----------|-------------------
    CME MDP3        | CME Globex  | SBE      | UDP multicast
    NASDAQ ITCH 5.0 | NASDAQ      | Binary   | UDP multicast
    NYSE Arca XDP   | NYSE Arca   | Binary   | UDP multicast
    ICE iMpact      | ICE         | Binary   | UDP multicast + TCP
    OPRA            | US Options  | Binary   | UDP multicast
    Eurex EOBI      | Eurex       | Binary   | UDP multicast

    Common patterns across all:
    - Binary encoding (not text-based FIX)
    - UDP multicast delivery
    - Sequence-numbered packets
    - A/B feed redundancy
    - Snapshot + incremental model
    - Nanosecond timestamps from exchange
"""

import struct
import time
import collections

# =============================================================================
# Demo 1: MDP3 Packet Parser
# =============================================================================

# Packet header: msg_seq_num(u32) + sending_time(u64)
PACKET_HEADER_FMT = "<IQ"
PACKET_HEADER_SIZE = struct.calcsize(PACKET_HEADER_FMT)  # 12 bytes

# Message size prefix
MSG_SIZE_FMT = "<H"
MSG_SIZE_SIZE = 2

# SBE header: block_length(u16) + template_id(u16) + schema_id(u16) + version(u16)
SBE_HEADER_FMT = "<HHHH"
SBE_HEADER_SIZE = 8

TEMPLATE_NAMES = {
    32: "MDIncrementalRefreshBook46",
    36: "MDIncrementalRefreshTradeSummary48",
    38: "SnapshotFullRefresh52",
    41: "SecurityDefinition",
    46: "ChannelReset",
}

# Simplified book update entry
BOOK_ENTRY_FMT = "<qiIBB"  # price(i64), qty(i32), security_id(u32), action(u8), side(u8)
BOOK_ENTRY_SIZE = struct.calcsize(BOOK_ENTRY_FMT)

ENTRY_ACTIONS = {0: "New", 1: "Change", 2: "Delete", 3: "DeleteThru", 4: "DeleteFrom"}
ENTRY_SIDES = {0: "Buy", 1: "Sell"}


def build_mdp3_packet(seq_num, messages):
    """Build a simulated MDP3 UDP packet.

    Args:
        seq_num: Packet sequence number
        messages: List of (template_id, body_bytes) tuples
    Returns:
        bytes
    """
    sending_time = int(time.time() * 1_000_000_000)  # nanoseconds
    packet = struct.pack(PACKET_HEADER_FMT, seq_num, sending_time)

    for template_id, body in messages:
        sbe_header = struct.pack(SBE_HEADER_FMT,
                                 len(body), template_id, 1, 12)
        msg_size = MSG_SIZE_SIZE + SBE_HEADER_SIZE + len(body)
        packet += struct.pack(MSG_SIZE_FMT, msg_size)
        packet += sbe_header
        packet += body

    return packet


def parse_mdp3_packet(data):
    """Parse an MDP3 UDP packet into header + messages."""
    if len(data) < PACKET_HEADER_SIZE:
        raise ValueError("Packet too short for header")

    seq_num, sending_time = struct.unpack_from(PACKET_HEADER_FMT, data, 0)
    offset = PACKET_HEADER_SIZE
    messages = []

    while offset < len(data):
        if offset + MSG_SIZE_SIZE > len(data):
            break
        msg_size, = struct.unpack_from(MSG_SIZE_FMT, data, offset)
        if msg_size < MSG_SIZE_SIZE + SBE_HEADER_SIZE:
            break

        sbe_offset = offset + MSG_SIZE_SIZE
        block_length, template_id, schema_id, version = struct.unpack_from(
            SBE_HEADER_FMT, data, sbe_offset)

        body_offset = sbe_offset + SBE_HEADER_SIZE
        body = data[body_offset:offset + msg_size]

        messages.append({
            "template_id": template_id,
            "template_name": TEMPLATE_NAMES.get(template_id, f"Unknown({template_id})"),
            "block_length": block_length,
            "schema_id": schema_id,
            "version": version,
            "body": body,
            "body_size": len(body),
        })
        offset += msg_size

    return {
        "seq_num": seq_num,
        "sending_time_ns": sending_time,
        "message_count": len(messages),
        "messages": messages,
        "packet_size": len(data),
    }


def build_book_update(price_mantissa, qty, security_id, action, side):
    """Build a simplified book update entry."""
    return struct.pack(BOOK_ENTRY_FMT, price_mantissa, qty,
                       security_id, action, side)


def demo_packet_parsing():
    """Demo: Build and parse MDP3 packets."""
    print("=" * 60)
    print("Demo 1: CME MDP3 Packet Parsing")
    print("=" * 60)

    # Build a packet with 2 book update messages
    entry1 = build_book_update(4525050, 10, 1001, 0, 0)  # New Buy
    entry2 = build_book_update(4525075, 5, 1001, 0, 1)   # New Sell

    packet = build_mdp3_packet(12345, [
        (32, entry1),  # MDIncrementalRefreshBook46
        (32, entry2),
    ])

    parsed = parse_mdp3_packet(packet)
    print(f"\n  Packet size: {parsed['packet_size']} bytes")
    print(f"  Sequence:    {parsed['seq_num']}")
    print(f"  Messages:    {parsed['message_count']}")

    for i, msg in enumerate(parsed["messages"]):
        print(f"\n  Message {i+1}:")
        print(f"    Template: {msg['template_name']} ({msg['template_id']})")
        print(f"    Body size: {msg['body_size']} bytes")

        if msg["template_id"] == 32 and len(msg["body"]) >= BOOK_ENTRY_SIZE:
            price, qty, sec_id, action, side = struct.unpack_from(
                BOOK_ENTRY_FMT, msg["body"])
            print(f"    Price:     {price / 100:.2f}")
            print(f"    Quantity:  {qty}")
            print(f"    Security:  {sec_id}")
            print(f"    Action:    {ENTRY_ACTIONS.get(action, action)}")
            print(f"    Side:      {ENTRY_SIDES.get(side, side)}")


# =============================================================================
# Demo 2: A/B Feed Arbitrator with Gap Detection
# =============================================================================

class ABFeedArbitrator:
    """Arbitrate between two redundant market data feeds."""

    def __init__(self):
        self.expected_seq = 1
        self.processed = set()
        self.stats = {
            "from_a": 0, "from_b": 0,
            "duplicates": 0, "gaps_detected": 0, "gaps_filled": 0,
        }
        self.gap_buffer = {}  # seq -> (feed, data) for out-of-order
        self.output = []

    def receive(self, feed, seq_num, data=""):
        """Process a packet from feed A or B.

        Returns:
            list of (seq, feed, data) tuples that were processed in order
        """
        results = []

        if seq_num in self.processed:
            self.stats["duplicates"] += 1
            return results

        if seq_num == self.expected_seq:
            self.processed.add(seq_num)
            self.stats[f"from_{feed.lower()}"] += 1
            results.append((seq_num, feed, data))
            self.expected_seq += 1

            # Drain gap buffer
            while self.expected_seq in self.gap_buffer:
                buffered_feed, buffered_data = self.gap_buffer.pop(self.expected_seq)
                self.processed.add(self.expected_seq)
                self.stats[f"from_{buffered_feed.lower()}"] += 1
                self.stats["gaps_filled"] += 1
                results.append((self.expected_seq, buffered_feed, buffered_data))
                self.expected_seq += 1

        elif seq_num > self.expected_seq:
            if self.expected_seq not in self.gap_buffer:
                self.stats["gaps_detected"] += 1
            self.gap_buffer[seq_num] = (feed, data)

        self.output.extend(results)
        return results


def demo_ab_arbitration():
    """Demo: A/B feed arbitration with simulated packet loss."""
    print("\n" + "=" * 60)
    print("Demo 2: A/B Feed Arbitration")
    print("=" * 60)

    arb = ABFeedArbitrator()

    # Simulate interleaved arrivals with Feed A missing seq 3
    arrivals = [
        ("A", 1), ("B", 1),   # Both get 1, A wins
        ("A", 2), ("B", 2),   # Both get 2, A wins
        # Feed A misses 3
        ("B", 3),             # Only B has 3
        ("A", 4), ("B", 4),   # Both get 4
        ("A", 5),             # A gets 5 first
        ("B", 5), ("B", 6),   # B gets 5 (dup) and 6
        ("A", 6),             # A gets 6 (dup)
        ("A", 7), ("B", 7),
    ]

    print(f"\n  Simulating arrivals (Feed A misses seq 3):\n")
    for feed, seq in arrivals:
        results = arb.receive(feed, seq)
        for rseq, rfeed, _ in results:
            print(f"    Processed seq {rseq} from Feed {rfeed}")

    print(f"\n  Arbitration stats:")
    for key, val in arb.stats.items():
        print(f"    {key}: {val}")
    print(f"    Total processed: {len(arb.processed)}")
    print(f"    Expected next: {arb.expected_seq}")


# =============================================================================
# Demo 3: Channel Reset Handling
# =============================================================================

def demo_channel_reset():
    """Explain and simulate channel reset handling."""
    print("\n" + "=" * 60)
    print("Demo 3: Channel Reset Handling")
    print("=" * 60)

    print("""
  A ChannelReset message (template_id=46) tells the feed handler:
    "All previous book state for this channel is INVALID.
     Discard your order books and rebuild from scratch."

  This happens when:
    - CME's matching engine restarts
    - A trading session transitions (e.g., pre-open → open)
    - CME detects an internal inconsistency

  Correct handling:
    1. Receive ChannelReset (template_id=46)
    2. Clear all order books for affected security IDs
    3. Snapshot recovery is NOT needed — new incrementals will
       rebuild the book from empty
    4. Continue processing incrementals normally

  WRONG handling (common bug):
    - Ignoring the reset → stale prices, phantom orders
    - Triggering full snapshot recovery → unnecessary delay

  INTERVIEW: "What do you do when you receive a ChannelReset?"
    Clear all book state for that channel and continue processing
    incrementals. The book will rebuild naturally. Do NOT trigger
    snapshot recovery — that adds seconds of unnecessary delay.
    """)


# =============================================================================
# Key Takeaways
# =============================================================================

KEY_TAKEAWAYS = """
KEY TAKEAWAYS
=============

1. CME MDP3 uses SBE binary encoding over UDP multicast — same zero-copy
   principles as ITCH but with CME-specific message templates.

2. Packet structure: 12-byte header (seq + timestamp) + N messages,
   each with 2-byte size + 8-byte SBE header + variable body.

3. A/B feed arbitration: process whichever feed delivers each sequence
   number first; discard duplicates from the other feed.

4. Gap recovery order: cross-feed → TCP replay → snapshot feed.
   Snapshot is the last resort because it takes seconds.

5. ChannelReset means "clear books, continue processing" — NOT
   "start snapshot recovery."

6. All major exchanges (CME, NASDAQ, NYSE, ICE, Eurex) use similar
   patterns: binary encoding, UDP multicast, sequence numbers, A/B
   redundancy, snapshot + incremental model.

7. In Jump Trading interviews, expect questions about CME-specific
   details: channel structure, MDP3 template IDs, SBE encoding,
   and the gap recovery state machine.
"""


if __name__ == "__main__":
    demo_packet_parsing()
    demo_ab_arbitration()
    demo_channel_reset()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - CME Client Systems Wiki — MDP 3.0 Market Data (packet/SBE message
#   layout, UDP multicast channels, A/B feeds, sequence-gap recovery) —
#   https://www.cmegroup.com/confluence/display/EPICSANDBOX/MDP+3.0
# - FIX Trading — Simple Binary Encoding (SBE) standard, the wire
#   encoding MDP 3.0 uses (block layout, templates, repeating groups) —
#   https://www.fixtrading.org/standards/sbe/
# =============================================================================

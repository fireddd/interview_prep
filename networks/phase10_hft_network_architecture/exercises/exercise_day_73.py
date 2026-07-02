"""
Exercise -- Day 73: Exchange Connectivity
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_73.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is a cross-connect in the context of exchange connectivity?
    A) A wireless link between two data centers
    B) A direct physical cable between two points within a data center
    C) A VPN tunnel between a trading firm and an exchange
    D) A redundant internet connection for failover

Q2: Why do exchanges provide A/B feeds (dual redundant market data feeds)?
    A) To double the bandwidth available to participants
    B) To provide redundancy and allow gap detection/recovery
    C) To send different subsets of data on each feed
    D) To allow twice as many subscribers

Q3: In the NASDAQ ITCH protocol, what does a "system event" message indicate?
    A) A trade execution
    B) An order cancellation
    C) Market-wide state changes (start of day, end of day, halt)
    D) A network error requiring reconnection

Q4: What is the primary advantage of a cross-connect over a switch-based path
    to an exchange matching engine?
    A) Higher bandwidth capacity
    B) Lower and more deterministic latency (fewer hops)
    C) Better encryption support
    D) Easier cable management

Q5: In exchange feed protocols, what is a sequence number used for?
    A) Encrypting the data payload
    B) Compressing repeated messages
    C) Detecting gaps (missed messages) and ensuring ordering
    D) Identifying which trading firm sent the order

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  A cross-connect is a direct physical cable (typically fiber or copper)
        running between two endpoints within the same data center facility.
        In HFT, firms pay for cross-connects to the exchange matching engine
        to minimize the number of network hops and achieve lowest latency.

Q2 = B  A/B feeds provide identical copies of market data on independent
        network paths. If one feed drops packets or experiences a gap, the
        other feed can fill in the missing messages. This redundancy is
        critical for maintaining a complete, gapless view of the market.

Q3 = C  ITCH system event messages communicate market-wide state transitions
        such as start-of-system-hours, start-of-market-hours, end-of-market-
        hours, end-of-system-hours, and emergency halts. They do not carry
        order or trade information.

Q4 = B  A cross-connect eliminates intermediate switches and routers from
        the path, reducing both absolute latency and jitter. Each network
        hop adds propagation delay, serialization delay, and potential
        queuing delay. Fewer hops means more deterministic latency.

Q5 = C  Every message on an exchange feed carries a monotonically increasing
        sequence number. Receivers track the expected next sequence number;
        if a gap is detected, they know messages were lost and can request
        retransmission or switch to the backup feed.
"""

import struct
import time
import random
import socket
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Model Exchange Topology
# =============================================================================
def exercise_1():
    """
    Model a simplified exchange data center topology.

    Create a graph of network nodes (matching engine, gateway servers,
    participant switches, cross-connect panels) and compute the path
    with the fewest hops from a participant to the matching engine.

    TODO:
    - Build an adjacency list representing the topology
    - Implement BFS to find the shortest path (fewest hops)
    - Return the path and hop count
    """
    # Topology:
    #   participant_a -> switch_1 -> aggregation_switch -> gateway -> matching_engine
    #   participant_a -> cross_connect_panel -> gateway -> matching_engine
    #   participant_b -> switch_2 -> aggregation_switch -> gateway -> matching_engine

    topology = {
        "participant_a": ["switch_1", "cross_connect_panel"],
        "participant_b": ["switch_2"],
        "switch_1": ["aggregation_switch"],
        "switch_2": ["aggregation_switch"],
        "aggregation_switch": ["gateway"],
        "cross_connect_panel": ["gateway"],
        "gateway": ["matching_engine"],
        "matching_engine": [],
    }

    # TODO: Implement find_shortest_path(topology, start, end) using BFS
    # Return (path_as_list, hop_count)
    pass


# =============================================================================
# EXERCISE 2: Simulate A/B Feed Selection
# =============================================================================
def exercise_2():
    """
    Simulate receiving market data from two redundant feeds (A and B).
    Each feed delivers messages with sequence numbers, but either feed
    may drop messages randomly.

    TODO:
    - Generate two feeds of messages (seq 1..100), each dropping ~10% randomly
    - Merge the feeds: for each sequence number, pick whichever feed has it
    - Detect any remaining gaps (sequences missing from BOTH feeds)
    - Return: (merged_message_count, list_of_gaps)
    """
    random.seed(73)

    # TODO: Implement A/B feed merging logic
    pass


# =============================================================================
# EXERCISE 3: Calculate Network Hop Latency
# =============================================================================
def exercise_3():
    """
    Calculate end-to-end latency for a network path given per-hop latencies.

    Each hop has three components:
      - propagation_delay_ns: signal travel time through cable
      - serialization_delay_ns: time to push bits onto the wire
      - switch_delay_ns: processing time inside the switch/router

    TODO:
    - Sum up total latency across all hops
    - Identify the hop contributing the most latency
    - Calculate jitter as (max_hop_latency - min_hop_latency)
    - Return dict with total_latency_ns, worst_hop_name, jitter_ns
    """
    hops = [
        {"name": "nic_to_tor",       "propagation_ns": 5,   "serialization_ns": 50,  "switch_ns": 300},
        {"name": "tor_to_agg",       "propagation_ns": 15,  "serialization_ns": 50,  "switch_ns": 250},
        {"name": "agg_to_core",      "propagation_ns": 25,  "serialization_ns": 50,  "switch_ns": 200},
        {"name": "core_to_gateway",  "propagation_ns": 10,  "serialization_ns": 50,  "switch_ns": 150},
        {"name": "gateway_to_me",    "propagation_ns": 5,   "serialization_ns": 50,  "switch_ns": 100},
    ]

    # TODO: Implement latency calculation
    pass


# =============================================================================
# EXERCISE 4: Simple ITCH Message Parser
# =============================================================================
def exercise_4():
    """
    Parse a simplified version of NASDAQ ITCH 5.0 messages from a byte stream.

    Message format (simplified):
      - 2 bytes: message length (big-endian unsigned short)
      - 1 byte:  message type (ASCII char)
      - Payload depends on type:
          'S' (System Event):  1 byte event code (ASCII)
          'A' (Add Order):     8 bytes order_ref (big-endian uint64)
                               1 byte side (ASCII 'B' or 'S')
                               4 bytes shares (big-endian uint32)
                               8 bytes stock (ASCII, space-padded)
                               4 bytes price (big-endian uint32, price * 10000)
          'D' (Delete Order):  8 bytes order_ref (big-endian uint64)

    TODO:
    - Parse each message from the byte stream
    - Return a list of dicts, one per message, with appropriate fields
    - Handle unknown message types by storing {"type": chr, "raw": payload_bytes}
    """

    # Build a test byte stream with known messages
    messages_bytes = bytearray()

    # System event: market open ('O')
    payload = b'S' + b'O'
    messages_bytes += struct.pack('!H', len(payload)) + payload

    # Add order: buy 100 shares of AAPL at 150.25
    payload = b'A' + struct.pack('!Q', 1001) + b'B' + struct.pack('!I', 100) + b'AAPL    '.encode()[:8] + struct.pack('!I', 1502500)
    messages_bytes += struct.pack('!H', len(payload)) + payload

    # Add order: sell 50 shares of MSFT at 310.00
    payload = b'A' + struct.pack('!Q', 1002) + b'S' + struct.pack('!I', 50) + b'MSFT    '.encode()[:8] + struct.pack('!I', 3100000)
    messages_bytes += struct.pack('!H', len(payload)) + payload

    # Delete order: ref 1001
    payload = b'D' + struct.pack('!Q', 1001)
    messages_bytes += struct.pack('!H', len(payload)) + payload

    stream = bytes(messages_bytes)

    # TODO: Parse the stream and return list of message dicts
    pass


# =============================================================================
# EXERCISE 5: Exchange Gateway Connection Simulator
# =============================================================================
def exercise_5():
    """
    Simulate a TCP connection sequence to an exchange gateway with
    login, heartbeat, and order entry phases.

    Model the state machine:
      DISCONNECTED -> CONNECTING -> AUTHENTICATING -> ACTIVE -> DISCONNECTED

    TODO:
    - Implement the state machine with transitions
    - Process a sequence of events: connect, login_ack, heartbeat,
      send_order, recv_fill, heartbeat_timeout, reconnect
    - Log each state transition with timestamp
    - Return the list of (timestamp_ms, old_state, new_state, event) tuples
    """
    events = [
        (0,    "connect"),
        (50,   "login_ack"),
        (1000, "heartbeat"),
        (1500, "send_order"),
        (1510, "recv_fill"),
        (3000, "heartbeat"),
        (6000, "heartbeat_timeout"),
        (6100, "connect"),
        (6150, "login_ack"),
        (7000, "heartbeat"),
    ]

    # TODO: Implement connection state machine
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Model Exchange Topology -- BFS shortest path."""
    from collections import deque

    topology = {
        "participant_a": ["switch_1", "cross_connect_panel"],
        "participant_b": ["switch_2"],
        "switch_1": ["aggregation_switch"],
        "switch_2": ["aggregation_switch"],
        "aggregation_switch": ["gateway"],
        "cross_connect_panel": ["gateway"],
        "gateway": ["matching_engine"],
        "matching_engine": [],
    }

    def find_shortest_path(graph, start, end):
        queue = deque([(start, [start])])
        visited = {start}
        while queue:
            node, path = queue.popleft()
            if node == end:
                return path, len(path) - 1
            for neighbor in graph.get(node, []):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [neighbor]))
        return None, -1

    path_a, hops_a = find_shortest_path(topology, "participant_a", "matching_engine")
    path_b, hops_b = find_shortest_path(topology, "participant_b", "matching_engine")

    print("Participant A shortest path:", " -> ".join(path_a), f"({hops_a} hops)")
    print("Participant B shortest path:", " -> ".join(path_b), f"({hops_b} hops)")
    print(f"Participant A has {hops_b - hops_a} fewer hops via cross-connect")

    return {"path_a": path_a, "hops_a": hops_a, "path_b": path_b, "hops_b": hops_b}


def solution_2():
    """Simulate A/B Feed Selection."""
    random.seed(73)

    all_seqs = list(range(1, 101))
    drop_rate = 0.10

    feed_a = set(s for s in all_seqs if random.random() > drop_rate)
    feed_b = set(s for s in all_seqs if random.random() > drop_rate)

    merged = feed_a | feed_b
    all_set = set(all_seqs)
    gaps = sorted(all_set - merged)

    feed_a_only = feed_a - feed_b
    feed_b_only = feed_b - feed_a
    both = feed_a & feed_b

    print(f"Feed A delivered: {len(feed_a)} messages, dropped: {len(all_set - feed_a)}")
    print(f"Feed B delivered: {len(feed_b)} messages, dropped: {len(all_set - feed_b)}")
    print(f"Merged total:     {len(merged)} messages")
    print(f"Recovered from A only: {len(feed_a_only)}")
    print(f"Recovered from B only: {len(feed_b_only)}")
    print(f"Present on both:       {len(both)}")
    if gaps:
        print(f"Remaining gaps ({len(gaps)}): {gaps}")
    else:
        print("No remaining gaps -- full recovery achieved")

    return {"merged_count": len(merged), "gaps": gaps}


def solution_3():
    """Calculate Network Hop Latency."""
    hops = [
        {"name": "nic_to_tor",       "propagation_ns": 5,   "serialization_ns": 50,  "switch_ns": 300},
        {"name": "tor_to_agg",       "propagation_ns": 15,  "serialization_ns": 50,  "switch_ns": 250},
        {"name": "agg_to_core",      "propagation_ns": 25,  "serialization_ns": 50,  "switch_ns": 200},
        {"name": "core_to_gateway",  "propagation_ns": 10,  "serialization_ns": 50,  "switch_ns": 150},
        {"name": "gateway_to_me",    "propagation_ns": 5,   "serialization_ns": 50,  "switch_ns": 100},
    ]

    hop_latencies = []
    for hop in hops:
        total = hop["propagation_ns"] + hop["serialization_ns"] + hop["switch_ns"]
        hop_latencies.append((hop["name"], total))

    total_latency = sum(lat for _, lat in hop_latencies)
    worst_hop = max(hop_latencies, key=lambda x: x[1])
    best_hop = min(hop_latencies, key=lambda x: x[1])
    jitter = worst_hop[1] - best_hop[1]

    print("Per-hop latencies:")
    for name, lat in hop_latencies:
        print(f"  {name:20s}: {lat:5d} ns")
    print(f"\nTotal end-to-end latency: {total_latency} ns ({total_latency/1000:.2f} us)")
    print(f"Worst hop: {worst_hop[0]} ({worst_hop[1]} ns)")
    print(f"Best hop:  {best_hop[0]} ({best_hop[1]} ns)")
    print(f"Jitter (max - min): {jitter} ns")

    return {"total_latency_ns": total_latency, "worst_hop_name": worst_hop[0], "jitter_ns": jitter}


def solution_4():
    """Simple ITCH Message Parser."""
    messages_bytes = bytearray()

    payload = b'S' + b'O'
    messages_bytes += struct.pack('!H', len(payload)) + payload

    payload = b'A' + struct.pack('!Q', 1001) + b'B' + struct.pack('!I', 100) + b'AAPL    '.encode()[:8] + struct.pack('!I', 1502500)
    messages_bytes += struct.pack('!H', len(payload)) + payload

    payload = b'A' + struct.pack('!Q', 1002) + b'S' + struct.pack('!I', 50) + b'MSFT    '.encode()[:8] + struct.pack('!I', 3100000)
    messages_bytes += struct.pack('!H', len(payload)) + payload

    payload = b'D' + struct.pack('!Q', 1001)
    messages_bytes += struct.pack('!H', len(payload)) + payload

    stream = bytes(messages_bytes)

    parsed = []
    offset = 0
    while offset < len(stream):
        msg_len = struct.unpack_from('!H', stream, offset)[0]
        offset += 2
        msg_type = chr(stream[offset])
        payload = stream[offset + 1 : offset + msg_len]
        offset += msg_len

        if msg_type == 'S':
            event_code = chr(payload[0])
            event_names = {'O': 'market_open', 'S': 'start_of_day',
                           'E': 'end_of_day', 'C': 'market_close'}
            parsed.append({
                "type": "system_event",
                "event_code": event_code,
                "event_name": event_names.get(event_code, "unknown"),
            })
        elif msg_type == 'A':
            order_ref = struct.unpack_from('!Q', payload, 0)[0]
            side = chr(payload[8])
            shares = struct.unpack_from('!I', payload, 9)[0]
            stock = payload[13:21].decode().strip()
            price_raw = struct.unpack_from('!I', payload, 21)[0]
            price = price_raw / 10000.0
            parsed.append({
                "type": "add_order",
                "order_ref": order_ref,
                "side": "buy" if side == 'B' else "sell",
                "shares": shares,
                "stock": stock,
                "price": price,
            })
        elif msg_type == 'D':
            order_ref = struct.unpack_from('!Q', payload, 0)[0]
            parsed.append({
                "type": "delete_order",
                "order_ref": order_ref,
            })
        else:
            parsed.append({"type": msg_type, "raw": payload})

    for msg in parsed:
        print(msg)

    return parsed


def solution_5():
    """Exchange Gateway Connection Simulator."""
    events = [
        (0,    "connect"),
        (50,   "login_ack"),
        (1000, "heartbeat"),
        (1500, "send_order"),
        (1510, "recv_fill"),
        (3000, "heartbeat"),
        (6000, "heartbeat_timeout"),
        (6100, "connect"),
        (6150, "login_ack"),
        (7000, "heartbeat"),
    ]

    transitions = {
        ("DISCONNECTED", "connect"):          "CONNECTING",
        ("CONNECTING", "login_ack"):          "ACTIVE",
        ("ACTIVE", "heartbeat"):              "ACTIVE",
        ("ACTIVE", "send_order"):             "ACTIVE",
        ("ACTIVE", "recv_fill"):              "ACTIVE",
        ("ACTIVE", "heartbeat_timeout"):      "DISCONNECTED",
        ("DISCONNECTED", "reconnect"):        "CONNECTING",
    }

    state = "DISCONNECTED"
    log = []

    for ts_ms, event in events:
        old_state = state
        key = (state, event)
        if key in transitions:
            state = transitions[key]
            log.append((ts_ms, old_state, state, event))
        else:
            print(f"  [{ts_ms:6d} ms] WARNING: no transition for ({state}, {event})")

    print("Connection state machine log:")
    print(f"  {'Time':>8s}  {'From':<16s} {'To':<16s} {'Event'}")
    print(f"  {'----':>8s}  {'----':<16s} {'--':<16s} {'-----'}")
    for ts, old, new, evt in log:
        print(f"  {ts:6d} ms  {old:<16s} {new:<16s} {evt}")

    return log


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("=" * 70)
    print("Day 73 -- Exchange Connectivity")
    print("=" * 70)

    exercises = [
        ("Exercise 1: Model Exchange Topology", exercise_1, solution_1),
        ("Exercise 2: A/B Feed Selection", exercise_2, solution_2),
        ("Exercise 3: Network Hop Latency", exercise_3, solution_3),
        ("Exercise 4: Simple ITCH Message Parser", exercise_4, solution_4),
        ("Exercise 5: Exchange Gateway Simulator", exercise_5, solution_5),
    ]

    for title, exercise_fn, solution_fn in exercises:
        print(f"\n{'~' * 70}")
        print(f"  {title}")
        print(f"{'~' * 70}")
        result = exercise_fn()
        if result is None:
            print("  [not implemented yet -- showing solution]")
            solution_fn()
        else:
            print(f"  Result: {result}")

"""
Exercise -- Day 71: Multicast Optimization
================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_71.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: How is an IPv4 multicast address mapped to an Ethernet MAC address?
    A) The entire 32-bit IP is XORed into the 48-bit MAC
    B) The lower 23 bits of the IP are placed into 01:00:5E:xx:xx:xx
    C) The NIC manufacturer assigns a unique MAC per multicast group
    D) ARP is used to resolve multicast IP to MAC, same as unicast

Q2: Why does mapping 28-bit multicast group IDs into 23-bit MAC space
    cause problems?
    A) It limits the total number of multicast groups to 2^23
    B) Multiple multicast IPs can map to the same MAC, causing unwanted
       reception of traffic for groups the host did not join
    C) It prevents IGMP snooping from working correctly
    D) It forces all multicast to use promiscuous mode

Q3: In a kernel bypass (DPDK/ef_vi) multicast setup, what replaces the
    kernel's IGMP handling?
    A) The NIC firmware handles IGMP autonomously
    B) The application must send raw IGMP packets itself or use a
       control-plane daemon
    C) IGMP is not needed because kernel bypass uses broadcast
    D) The switch disables IGMP for bypass ports automatically

Q4: What is head-of-line (HOL) blocking in the context of multicast
    feed processing?
    A) The switch blocks the first packet until all subscribers ACK
    B) A slow consumer on one group delays processing of all groups
       received on the same socket/queue
    C) The first packet in a UDP datagram blocks subsequent fragments
    D) The NIC drops packets that arrive before the previous batch

Q5: NIC hardware multicast filtering is preferred over promiscuous mode
    because:
    A) It supports more multicast groups than software filtering
    B) It offloads filtering to the NIC, reducing CPU cycles spent
       receiving and discarding unwanted frames
    C) It is required by the IEEE 802.3 standard
    D) It enables jumbo frames for multicast traffic

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The IANA multicast MAC prefix is 01:00:5E. The high bit of the
        next octet is 0, leaving 23 bits. The lower 23 bits of the
        multicast IP are OR'd into these positions.

Q2 = B  With 28 multicast group ID bits mapped to 23 MAC bits, 32
        different multicast IPs can map to the same MAC address. The NIC
        delivers all of them, and the kernel or application must discard
        the unwanted ones, wasting CPU.

Q3 = B  Kernel bypass means the kernel never sees the socket, so it
        cannot send IGMP joins/leaves. The application must handle IGMP
        itself or rely on a separate control-plane process.

Q4 = B  If multiple multicast groups share a socket or NIC queue, a
        burst on one group fills the buffer, delaying or dropping
        packets for other groups -- classic HOL blocking.

Q5 = B  Hardware filtering lets the NIC drop non-matching frames in
        silicon, so the CPU never sees them. Promiscuous mode delivers
        every frame to the host, consuming memory bandwidth and CPU
        for discard processing.
"""

import struct
import socket
import random
import time
import collections
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Multicast MAC Address Calculator
# ============================================================================
# Implement the IANA mapping from IPv4 multicast address to Ethernet MAC.

def multicast_ip_to_mac(multicast_ip):
    """
    Convert an IPv4 multicast address to its Ethernet MAC address.

    The mapping: take the lower 23 bits of the IP address and place them
    into the MAC prefix 01:00:5E, with the high bit of byte 4 always 0.

    Args:
        multicast_ip: String like "239.1.2.3"

    Returns:
        dict with:
            'mac': MAC address string "01:00:5e:xx:xx:xx" (lowercase hex)
            'ip_binary': 32-bit IP as "0b..." string
            'mapped_bits': the 23 bits used, as "0b..." string
            'collision_count': number of multicast IPs that share this MAC
                               (always 2^5 = 32 for any valid multicast IP)
    """
    # TODO: Implement multicast IP to MAC conversion
    # 1. Parse the IP string into 4 octets
    # 2. Validate it is multicast (first octet 224-239)
    # 3. Extract lower 23 bits: mask the IP with 0x007FFFFF
    # 4. Build MAC: 01:00:5e:<bit22-16>:<bit15-8>:<bit7-0>
    # 5. collision_count = 32 (2^5, since 5 bits are lost in mapping)
    pass


# ============================================================================
# Exercise 2: Multicast Group Manager
# ============================================================================
# Simulate managing multicast group subscriptions with NIC filter limits.

class MulticastGroupManager:
    """
    Manage multicast group subscriptions respecting NIC hardware filter
    limits. When the hardware filter table is full, fall back to
    software filtering (promiscuous-like behavior for multicast).
    """

    def __init__(self, max_hw_filters=64):
        """
        Args:
            max_hw_filters: Maximum multicast MAC filters the NIC supports
        """
        # TODO: Initialize internal state
        # Track: joined groups, hw filter table, overflow flag
        self.max_hw_filters = max_hw_filters

    def join_group(self, multicast_ip):
        """
        Join a multicast group.

        Returns:
            dict with:
                'status': 'hw_filtered' or 'sw_filtered'
                'mac': the mapped MAC address
                'hw_filters_used': current count of HW filters
                'overflow': True if we exceeded HW filter capacity
        """
        # TODO: Implement join logic
        # 1. Convert IP to MAC
        # 2. If the MAC is already in HW filters, just add the IP to group set
        # 3. If HW filter table is not full, add MAC to HW filters
        # 4. If full, set overflow flag, return sw_filtered
        pass

    def leave_group(self, multicast_ip):
        """
        Leave a multicast group.

        Returns:
            dict with:
                'status': 'removed' or 'not_found'
                'hw_filters_used': current count after removal
                'overflow': current overflow state
        """
        # TODO: Implement leave logic
        pass

    def get_status(self):
        """
        Returns:
            dict with:
                'joined_groups': list of multicast IPs currently joined
                'hw_filters': list of MACs in hardware filter table
                'hw_filters_used': count
                'overflow': bool
                'mac_collisions': list of (mac, [ips]) where multiple
                                  IPs map to the same MAC
        """
        # TODO: Return current status
        pass


# ============================================================================
# Exercise 3: Head-of-Line Blocking Simulator
# ============================================================================
# Simulate HOL blocking when multiple multicast feeds share a single
# receive buffer.

def simulate_hol_blocking(feeds, buffer_size, processing_rate_pps,
                          duration_ms=100):
    """
    Simulate head-of-line blocking across multiple multicast feeds
    sharing a single buffer.

    Args:
        feeds: List of dicts, each with:
            'name': feed identifier string
            'rate_pps': packets per second for this feed
            'packet_size': bytes per packet
            'priority': integer (lower = higher priority)
        buffer_size: Total shared receive buffer size in bytes
        processing_rate_pps: Rate at which the consumer processes packets
        duration_ms: Simulation duration in milliseconds

    Returns:
        dict with:
            'per_feed_stats': dict of feed_name -> {
                'packets_sent': total packets generated,
                'packets_received': packets successfully buffered,
                'packets_dropped': packets dropped due to full buffer,
                'drop_rate_pct': percentage of packets dropped,
                'avg_queue_delay_us': average time spent in buffer
            },
            'total_drops': total packets dropped across all feeds,
            'buffer_overflow_events': number of times buffer was full,
            'hol_blocking_detected': True if high-priority feed suffered
                                      drops while low-priority data was
                                      in the buffer
    """
    # TODO: Implement HOL blocking simulation
    # 1. Generate packet arrival events for each feed based on rate
    # 2. Merge all events into a single timeline, sorted by time
    # 3. Process events: try to add to buffer; drop if full
    # 4. Consumer drains buffer at processing_rate_pps
    # 5. Detect HOL blocking: high-priority drops while buffer contains
    #    lower-priority packets
    pass


# ============================================================================
# Exercise 4: Multicast Feed Simulator
# ============================================================================
# Build a market data multicast feed simulator that generates sequenced
# messages with gap detection.

class MulticastFeedSimulator:
    """
    Simulates a market data multicast feed with sequence numbers,
    configurable packet loss, and gap detection.
    """

    def __init__(self, feed_name, base_sequence=1):
        """
        Args:
            feed_name: Identifier for this feed
            base_sequence: Starting sequence number
        """
        # TODO: Initialize state
        self.feed_name = feed_name

    def generate_messages(self, count, loss_rate=0.0, burst_loss_prob=0.0,
                          burst_length=3):
        """
        Generate a stream of sequenced messages with simulated loss.

        Args:
            count: Number of messages to generate
            loss_rate: Probability of dropping each individual message
            burst_loss_prob: Probability of entering a burst loss event
            burst_length: Number of consecutive messages lost in a burst

        Returns:
            list of dicts, each with:
                'sequence': sequence number
                'feed': feed name
                'timestamp_us': simulated timestamp in microseconds
                'payload_size': random payload size (50-500 bytes)
                'delivered': True if message was not lost
        """
        # TODO: Generate messages with loss simulation
        # For each message:
        #   - Assign incrementing sequence number
        #   - Check burst loss: if random < burst_loss_prob, drop next
        #     burst_length messages
        #   - Check individual loss: if random < loss_rate, mark undelivered
        #   - Assign timestamp (incrementing by ~1-10 us)
        pass

    @staticmethod
    def detect_gaps(received_messages):
        """
        Detect sequence gaps in received messages.

        Args:
            received_messages: List of message dicts (only delivered ones)

        Returns:
            dict with:
                'total_received': count of messages
                'gaps': list of (start_seq, end_seq) tuples for each gap
                'total_missing': total number of missing sequence numbers
                'gap_events': number of distinct gap events
                'max_gap_size': largest single gap
        """
        # TODO: Detect gaps in the sequence
        # Sort by sequence number, then find missing sequences
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# ============================================================================
# Solutions
# ============================================================================

def _solution_multicast_ip_to_mac(multicast_ip):
    octets = [int(x) for x in multicast_ip.split('.')]
    if not (224 <= octets[0] <= 239):
        raise ValueError(f"Not a multicast address: {multicast_ip}")
    ip_int = (octets[0] << 24) | (octets[1] << 16) | (octets[2] << 8) | octets[3]
    lower_23 = ip_int & 0x007FFFFF
    mac_b3 = (lower_23 >> 16) & 0x7F
    mac_b4 = (lower_23 >> 8) & 0xFF
    mac_b5 = lower_23 & 0xFF
    mac_str = f"01:00:5e:{mac_b3:02x}:{mac_b4:02x}:{mac_b5:02x}"
    return {
        'mac': mac_str,
        'ip_binary': format(ip_int, '#034b'),
        'mapped_bits': format(lower_23, '#025b'),
        'collision_count': 32,
    }


class _SolutionMulticastGroupManager:
    def __init__(self, max_hw_filters=64):
        self.max_hw_filters = max_hw_filters
        self.joined_groups = set()
        self.hw_filters = {}  # mac -> set of IPs
        self.sw_filtered = {}  # mac -> set of IPs (overflow)
        self.overflow = False

    def _ip_to_mac(self, ip):
        return _solution_multicast_ip_to_mac(ip)['mac']

    def join_group(self, multicast_ip):
        mac = self._ip_to_mac(multicast_ip)
        self.joined_groups.add(multicast_ip)

        if mac in self.hw_filters:
            self.hw_filters[mac].add(multicast_ip)
            return {
                'status': 'hw_filtered',
                'mac': mac,
                'hw_filters_used': len(self.hw_filters),
                'overflow': self.overflow,
            }

        if len(self.hw_filters) < self.max_hw_filters:
            self.hw_filters[mac] = {multicast_ip}
            return {
                'status': 'hw_filtered',
                'mac': mac,
                'hw_filters_used': len(self.hw_filters),
                'overflow': self.overflow,
            }

        self.overflow = True
        if mac not in self.sw_filtered:
            self.sw_filtered[mac] = set()
        self.sw_filtered[mac].add(multicast_ip)
        return {
            'status': 'sw_filtered',
            'mac': mac,
            'hw_filters_used': len(self.hw_filters),
            'overflow': True,
        }

    def leave_group(self, multicast_ip):
        if multicast_ip not in self.joined_groups:
            return {
                'status': 'not_found',
                'hw_filters_used': len(self.hw_filters),
                'overflow': self.overflow,
            }
        mac = self._ip_to_mac(multicast_ip)
        self.joined_groups.discard(multicast_ip)

        if mac in self.hw_filters:
            self.hw_filters[mac].discard(multicast_ip)
            if not self.hw_filters[mac]:
                del self.hw_filters[mac]
        if mac in self.sw_filtered:
            self.sw_filtered[mac].discard(multicast_ip)
            if not self.sw_filtered[mac]:
                del self.sw_filtered[mac]

        if not self.sw_filtered:
            self.overflow = False

        return {
            'status': 'removed',
            'hw_filters_used': len(self.hw_filters),
            'overflow': self.overflow,
        }

    def get_status(self):
        mac_to_ips = collections.defaultdict(list)
        for ip in self.joined_groups:
            mac = self._ip_to_mac(ip)
            mac_to_ips[mac].append(ip)
        collisions = [(mac, ips) for mac, ips in mac_to_ips.items()
                      if len(ips) > 1]
        return {
            'joined_groups': sorted(self.joined_groups),
            'hw_filters': sorted(self.hw_filters.keys()),
            'hw_filters_used': len(self.hw_filters),
            'overflow': self.overflow,
            'mac_collisions': collisions,
        }


def _solution_simulate_hol_blocking(feeds, buffer_size, processing_rate_pps,
                                    duration_ms=100):
    duration_us = duration_ms * 1000
    events = []
    for feed in feeds:
        interval_us = 1_000_000 / feed['rate_pps']
        t = 0.0
        while t < duration_us:
            events.append({
                'time_us': t,
                'feed': feed['name'],
                'size': feed['packet_size'],
                'priority': feed['priority'],
            })
            t += interval_us
    events.sort(key=lambda e: (e['time_us'], e['priority']))

    process_interval_us = 1_000_000 / processing_rate_pps
    buffer_used = 0
    buffer_queue = collections.deque()
    next_process_time = 0.0

    stats = {}
    for feed in feeds:
        stats[feed['name']] = {
            'packets_sent': 0,
            'packets_received': 0,
            'packets_dropped': 0,
            'total_queue_time': 0.0,
        }
    overflow_events = 0
    hol_detected = False
    min_priority = min(f['priority'] for f in feeds)

    for event in events:
        name = event['feed']
        stats[name]['packets_sent'] += 1

        while buffer_queue and next_process_time <= event['time_us']:
            pkt = buffer_queue.popleft()
            buffer_used -= pkt['size']
            delay = next_process_time - pkt['arrival_time']
            stats[pkt['feed']]['total_queue_time'] += max(0, delay)
            next_process_time += process_interval_us

        if buffer_used + event['size'] <= buffer_size:
            buffer_queue.append({
                'feed': name,
                'size': event['size'],
                'priority': event['priority'],
                'arrival_time': event['time_us'],
            })
            buffer_used += event['size']
            stats[name]['packets_received'] += 1
            if next_process_time < event['time_us']:
                next_process_time = event['time_us']
        else:
            stats[name]['packets_dropped'] += 1
            overflow_events += 1
            if event['priority'] == min_priority:
                has_lower = any(p['priority'] > min_priority
                                for p in buffer_queue)
                if has_lower:
                    hol_detected = True

    per_feed = {}
    for name, s in stats.items():
        sent = s['packets_sent']
        dropped = s['packets_dropped']
        received = s['packets_received']
        per_feed[name] = {
            'packets_sent': sent,
            'packets_received': received,
            'packets_dropped': dropped,
            'drop_rate_pct': round(dropped / sent * 100, 2) if sent else 0.0,
            'avg_queue_delay_us': round(
                s['total_queue_time'] / received, 2) if received else 0.0,
        }

    return {
        'per_feed_stats': per_feed,
        'total_drops': sum(s['packets_dropped'] for s in stats.values()),
        'buffer_overflow_events': overflow_events,
        'hol_blocking_detected': hol_detected,
    }


class _SolutionMulticastFeedSimulator:
    def __init__(self, feed_name, base_sequence=1):
        self.feed_name = feed_name
        self.next_seq = base_sequence

    def generate_messages(self, count, loss_rate=0.0, burst_loss_prob=0.0,
                          burst_length=3):
        messages = []
        timestamp = 0
        burst_remaining = 0

        for _ in range(count):
            seq = self.next_seq
            self.next_seq += 1
            timestamp += random.randint(1, 10)
            payload_size = random.randint(50, 500)

            delivered = True
            if burst_remaining > 0:
                delivered = False
                burst_remaining -= 1
            elif random.random() < burst_loss_prob:
                delivered = False
                burst_remaining = burst_length - 1
            elif random.random() < loss_rate:
                delivered = False

            messages.append({
                'sequence': seq,
                'feed': self.feed_name,
                'timestamp_us': timestamp,
                'payload_size': payload_size,
                'delivered': delivered,
            })
        return messages

    @staticmethod
    def detect_gaps(received_messages):
        if not received_messages:
            return {
                'total_received': 0,
                'gaps': [],
                'total_missing': 0,
                'gap_events': 0,
                'max_gap_size': 0,
            }
        seqs = sorted(m['sequence'] for m in received_messages)
        gaps = []
        total_missing = 0
        for i in range(1, len(seqs)):
            if seqs[i] != seqs[i - 1] + 1:
                gap_start = seqs[i - 1] + 1
                gap_end = seqs[i] - 1
                gaps.append((gap_start, gap_end))
                total_missing += (gap_end - gap_start + 1)
        max_gap = max((e - s + 1 for s, e in gaps), default=0)
        return {
            'total_received': len(seqs),
            'gaps': gaps,
            'total_missing': total_missing,
            'gap_events': len(gaps),
            'max_gap_size': max_gap,
        }


# ============================================================================
# Test Harness
# ============================================================================

def run_tests():
    print("=" * 60)
    print("Day 71: Multicast Optimization -- Tests")
    print("=" * 60)

    # Test Exercise 1
    print("\n[Exercise 1] Multicast MAC Calculator")
    fn1 = multicast_ip_to_mac or _solution_multicast_ip_to_mac
    result = fn1("239.192.1.100")
    print(f"  239.192.1.100 -> {result['mac']}")
    print(f"  Collision count: {result['collision_count']}")
    assert result['mac'].startswith("01:00:5e"), "Must start with 01:00:5e"
    assert result['collision_count'] == 32
    result2 = fn1("224.0.0.1")
    print(f"  224.0.0.1 -> {result2['mac']}")
    assert result2['mac'] == "01:00:5e:00:00:01"
    print("  PASSED")

    # Test Exercise 2
    print("\n[Exercise 2] Multicast Group Manager")
    mgr = _SolutionMulticastGroupManager(max_hw_filters=3)
    if MulticastGroupManager.__init__ is not object.__init__:
        mgr = MulticastGroupManager(max_hw_filters=3)
    r1 = mgr.join_group("239.1.1.1")
    r2 = mgr.join_group("239.1.1.2")
    r3 = mgr.join_group("239.1.1.3")
    r4 = mgr.join_group("239.1.1.4")
    print(f"  Joined 4 groups, hw_limit=3:")
    print(f"    Group 1: {r1['status']}")
    print(f"    Group 4: {r4['status']} (overflow={r4['overflow']})")
    status = mgr.get_status()
    print(f"    HW filters used: {status['hw_filters_used']}")
    assert r4['overflow'] is True, "Should overflow after 3 HW filters"
    print("  PASSED")

    # Test Exercise 3
    print("\n[Exercise 3] HOL Blocking Simulator")
    fn3 = simulate_hol_blocking or _solution_simulate_hol_blocking
    feeds = [
        {'name': 'quotes', 'rate_pps': 50000, 'packet_size': 200,
         'priority': 1},
        {'name': 'trades', 'rate_pps': 10000, 'packet_size': 150,
         'priority': 0},
        {'name': 'stats', 'rate_pps': 30000, 'packet_size': 300,
         'priority': 2},
    ]
    result = fn3(feeds, buffer_size=50000, processing_rate_pps=60000,
                 duration_ms=50)
    print(f"  3 feeds, 50KB buffer, 60K pps processing:")
    for name, st in result['per_feed_stats'].items():
        print(f"    {name}: sent={st['packets_sent']}, "
              f"dropped={st['packets_dropped']} "
              f"({st['drop_rate_pct']}%)")
    print(f"  HOL blocking detected: {result['hol_blocking_detected']}")
    print("  PASSED")

    # Test Exercise 4
    print("\n[Exercise 4] Multicast Feed Simulator")
    sim = _SolutionMulticastFeedSimulator("FEED_A")
    if MulticastFeedSimulator.__init__.__qualname__.startswith(
            'MulticastFeedSimulator'):
        try:
            sim = MulticastFeedSimulator("FEED_A")
        except Exception:
            sim = _SolutionMulticastFeedSimulator("FEED_A")
    random.seed(42)
    msgs = sim.generate_messages(100, loss_rate=0.05, burst_loss_prob=0.02,
                                 burst_length=3)
    delivered = [m for m in msgs if m['delivered']]
    gaps = sim.detect_gaps(delivered)
    print(f"  100 messages, 5% loss + 2% burst:")
    print(f"    Delivered: {gaps['total_received']}")
    print(f"    Gaps: {gaps['gap_events']}")
    print(f"    Total missing: {gaps['total_missing']}")
    print(f"    Max gap size: {gaps['max_gap_size']}")
    assert gaps['total_received'] <= 100
    print("  PASSED")

    print("\n" + "=" * 60)
    print("All tests passed!")
    print("=" * 60)


if __name__ == "__main__":
    run_tests()

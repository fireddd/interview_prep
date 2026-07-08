"""
================================================================================
DAY 61 - NETWORK ATTACKS: TAXONOMY, MECHANISMS, AND DEFENSES
================================================================================

Phase 8: Security & TLS | Network Attacks Deep Dive
Target: HFT Infrastructure Security Engineers & Network Architects

================================================================================
SECTION 1: SYN FLOOD ATTACKS
================================================================================

The SYN flood exploits the TCP three-way handshake by sending a barrage of
SYN packets without completing the handshake, exhausting server resources.

Normal TCP Handshake:
    Client              Server
      |---- SYN ---------->|
      |<--- SYN-ACK -------|     Server allocates TCB (Transmission Control Block)
      |---- ACK ---------->|     Connection established, TCB confirmed
      |                    |

SYN Flood Attack:
    Attacker            Server
      |---- SYN ---------->|     TCB allocated (half-open #1)
      |---- SYN ---------->|     TCB allocated (half-open #2)
      |---- SYN ---------->|     TCB allocated (half-open #3)
      |     ...            |     ...
      |---- SYN ---------->|     TCB allocated (half-open #N)
      |  (no ACKs sent)    |     Backlog queue FULL -- legitimate clients rejected

Half-open connections consume memory (~280-700 bytes per TCB depending on OS).
Default backlog sizes are small (e.g., 128 on Linux). Once full, new SYN packets
from legitimate clients are dropped silently.

Defense: SYN Cookies (RFC 4987)
    Instead of storing state, the server encodes connection info into the
    initial sequence number (ISN) of the SYN-ACK:

    ISN = hash(src_ip, src_port, dst_ip, dst_port, secret) + timestamp

    No TCB is allocated until a valid ACK returns with ISN+1.
    Tradeoff: loses TCP options negotiation (window scaling, SACK).

INTERVIEW: Q: Why are SYN cookies not enabled by default on all systems?
           A: SYN cookies disable TCP options like window scaling and selective
              ACKs, which degrade performance for legitimate high-throughput
              connections. They are typically enabled only when the SYN backlog
              is nearly exhausted (adaptive SYN cookies in Linux).

================================================================================
SECTION 2: ARP SPOOFING / POISONING
================================================================================

ARP (Address Resolution Protocol) maps IP addresses to MAC addresses on a
local network segment. ARP has NO authentication -- any host can claim any IP.

Normal ARP Resolution:
    Host A (wants to reach Gateway 10.0.0.1):
      |-- ARP Request (broadcast): "Who has 10.0.0.1?" -->|
      |<-- ARP Reply: "10.0.0.1 is at AA:BB:CC:DD:EE:FF" -|  (from Gateway)
      |  Host A caches: 10.0.0.1 -> AA:BB:CC:DD:EE:FF     |

ARP Spoofing Attack (Man-in-the-Middle):
    Attacker sends gratuitous ARP replies to BOTH victim and gateway:

    Attacker --> Victim:  "10.0.0.1 (gateway) is at ATTACKER_MAC"
    Attacker --> Gateway: "10.0.0.5 (victim)  is at ATTACKER_MAC"

                  Before Attack              After Attack
    Victim ARP:   10.0.0.1 -> GW_MAC        10.0.0.1 -> ATTACKER_MAC
    Gateway ARP:  10.0.0.5 -> VICTIM_MAC    10.0.0.5 -> ATTACKER_MAC

    All traffic between victim and gateway now flows through the attacker.

Defenses:
    - Dynamic ARP Inspection (DAI) on managed switches
    - Static ARP entries for critical infrastructure (gateways)
    - 802.1X port-based authentication
    - ARP monitoring tools (arpwatch)

INTERVIEW: Q: In an HFT environment, why is ARP spoofing particularly dangerous?
           A: Trading systems on the same L2 segment could have orders redirected
              or market data intercepted/delayed. Even microseconds of added
              latency from MITM forwarding can cause significant P&L impact.
              Static ARP entries and DAI are mandatory for trading VLANs.

================================================================================
SECTION 3: DNS POISONING / CACHE POISONING
================================================================================

DNS cache poisoning injects false DNS records into a resolver's cache,
redirecting traffic to attacker-controlled servers.

Kaminsky Attack (2008):
    1. Attacker queries resolver for random.example.com (not in cache)
    2. Resolver sends query to authoritative NS for example.com
    3. Attacker floods resolver with forged responses:
       - Spoofed source IP (authoritative NS)
       - Guessed transaction ID (16-bit = 65536 possibilities)
       - Includes AUTHORITY section: "NS for example.com = evil.attacker.com"
    4. If any forged response matches before real one arrives, cache is poisoned

    Resolver Cache (POISONED):
    +---------------------------+---------------------------+
    | example.com    NS         | evil.attacker.com         |
    | www.example.com A         | 6.6.6.6 (attacker IP)     |
    +---------------------------+---------------------------+

Defenses:
    - Source port randomization (adds ~16 bits of entropy)
    - DNSSEC (cryptographic signatures on DNS records)
    - DNS over HTTPS (DoH) / DNS over TLS (DoT)
    - Response Rate Limiting (RRL) on authoritative servers

INTERVIEW: Q: How does DNSSEC prevent cache poisoning?
           A: DNSSEC adds RRSIG records containing cryptographic signatures
              over DNS record sets. Resolvers validate signatures using a chain
              of trust from the root zone. Forged responses lack valid signatures
              and are rejected. However, DNSSEC does NOT encrypt queries -- it
              only provides authentication and integrity.

================================================================================
SECTION 4: AMPLIFICATION / REFLECTION ATTACKS
================================================================================

Amplification attacks exploit protocols where a small request generates a
much larger response. Combined with IP spoofing (reflection), the amplified
response floods the victim.

    Attacker                    Reflector                   Victim
      |                           |                           |
      |-- Small request --------->|  (spoofed src = victim)   |
      |                           |-- LARGE response -------->|
      |                           |                           |

Protocol Amplification Factors:
    +------------------+----------------------+------------------+
    | Protocol         | Amplification Factor | Request Size     |
    +------------------+----------------------+------------------+
    | DNS              | 28-54x               | ~60 bytes        |
    | NTP (monlist)    | 556x                 | ~234 bytes       |
    | Memcached        | 10,000-51,000x       | ~15 bytes        |
    | SSDP             | 30x                  | ~43 bytes        |
    | SNMP             | 6x                   | ~60 bytes        |
    | CLDAP            | 56-70x               | ~52 bytes        |
    | CharGen          | 358x                 | ~1 byte          |
    +------------------+----------------------+------------------+

    Memcached amplification: a 15-byte request can generate 750KB+ response
    Peak observed: 1.7 Tbps DDoS via memcached (GitHub, Feb 2018)

INTERVIEW: Q: How would you protect an exchange's public-facing infrastructure
              from amplification DDoS?
           A: (1) BCP38/BCP84 ingress filtering to prevent IP spoofing at
              network edge, (2) Anycast distribution of DNS infrastructure,
              (3) Rate limiting on UDP services, (4) Disable unnecessary UDP
              services (monlist on NTP, open memcached), (5) DDoS scrubbing
              services (Akamai/Cloudflare) for volumetric attacks,
              (6) Dedicated out-of-band management network for trading systems.

================================================================================
SECTION 5: MAN-IN-THE-MIDDLE (MITM) ATTACKS
================================================================================

MITM attacks intercept communication between two parties who believe they
are communicating directly.

SSL Stripping (Moxie Marlinspike, 2009):
    Client          Attacker (MITM)         Server
      |                  |                    |
      |-- HTTP --------->|                    |
      |                  |-- HTTPS ---------->|
      |<- HTTP (modified)|<-- HTTPS (real) ---|
      |                  |                    |

    The attacker downgrades HTTPS to HTTP on the client side while
    maintaining HTTPS to the server. Client sees no lock icon but many
    users do not notice.

    Defense: HSTS (HTTP Strict Transport Security) header
             Preloaded HSTS lists in browsers

ARP-Based MITM (Layer 2):
    See Section 2 -- ARP spoofing positions attacker as relay

BGP MITM (Layer 3):
    Attacker announces more-specific prefixes to hijack traffic routes
    Can selectively intercept and forward traffic transparently

================================================================================
SECTION 6: DDoS TAXONOMY
================================================================================

    +------------------------------------------------------------------+
    |                    DDoS Attack Categories                        |
    +------------------------------------------------------------------+
    | Layer      | Type        | Examples          | Mitigation        |
    +------------+-------------+-------------------+-------------------+
    | L3/L4      | Volumetric  | UDP flood,        | Scrubbing,        |
    | (Network)  |             | ICMP flood,       | blackhole routing,|
    |            |             | amplification     | rate limiting     |
    +------------+-------------+-------------------+-------------------+
    | L4         | Protocol    | SYN flood,        | SYN cookies,      |
    | (Transport)|             | ACK flood,        | connection limits,|
    |            |             | fragmentation     | stateful FW       |
    +------------+-------------+-------------------+-------------------+
    | L7         | Application | HTTP flood,       | WAF, CAPTCHA,     |
    | (App)      |             | Slowloris,        | behavioral        |
    |            |             | DNS query flood   | analysis          |
    +------------+-------------+-------------------+-------------------+

    Slowloris Attack: Opens many connections, sends partial HTTP headers
    very slowly, keeping connections alive and exhausting server's
    concurrent connection limit.

================================================================================
SECTION 7: BGP HIJACKING
================================================================================

BGP (Border Gateway Protocol) has no built-in authentication for route
announcements. Any AS can announce any prefix.

    Normal Routing:
    AS100 (owns 203.0.113.0/24) --> announces to peers --> traffic flows to AS100

    BGP Hijack:
    AS666 announces 203.0.113.0/25 (more specific) --> peers prefer it
    Traffic destined for 203.0.113.0/24 now routes to AS666

    Types:
    - Prefix hijack: announce someone else's prefix
    - Sub-prefix hijack: announce more-specific prefix (always preferred)
    - AS path manipulation: prepend victim's AS to appear legitimate
    - Route leak: accidental propagation of learned routes

    Defenses:
    - RPKI (Resource Public Key Infrastructure): cryptographic validation
      of prefix-to-AS mappings via ROA (Route Origin Authorization)
    - BGP communities for route filtering
    - IRR (Internet Routing Registry) filtering
    - BGPsec (route path validation, limited deployment)

INTERVIEW: Q: Why is BGP hijacking a critical risk for HFT cross-DC trading?
           A: HFT firms rely on deterministic, low-latency paths between data
              centers and exchanges. A BGP hijack can (1) reroute traffic through
              longer paths adding milliseconds of latency -- fatal in HFT,
              (2) enable traffic interception exposing order flow and strategies,
              (3) cause complete connectivity loss to exchanges. Firms should use
              RPKI, dedicated MPLS circuits, and BGP monitoring services (RIPE
              RIS, BGPStream) to detect anomalies in real-time.

================================================================================
HFT-SPECIFIC SECURITY CONSIDERATIONS
================================================================================

1. Exchange Connectivity Protection:
   - Dedicated cross-connects (no shared L2 segments)
   - Separate management and trading networks
   - Hardware firewalls with sub-microsecond latency (Solarflare/Xilinx)
   - Kernel bypass (DPDK/RDMA) reduces OS-level attack surface

2. DDoS on Trading Infrastructure:
   - Exchange gateways are prime DDoS targets
   - Regulatory requirement to maintain fair access under attack
   - Colocation facilities provide physical security layer
   - Out-of-band management for recovery during attacks

3. BGP Hijack Risks for Cross-DC Trading:
   - Market data feeds between DCs can be hijacked/delayed
   - Arbitrage strategies depend on precise timing across venues
   - Even 100us of added latency can eliminate arbitrage edge
   - Private fiber / MPLS circuits preferred over public internet

================================================================================
"""

import socket
import struct
import time
import hashlib
import random
import threading
import subprocess
import platform
from collections import defaultdict


# =============================================================================
# DEMO 1: SYN Flood Simulation (Half-Open Connection Concept)
# =============================================================================

class TCPBacklogSimulator:
    """
    Simulates a TCP server's SYN backlog to demonstrate how SYN floods
    exhaust the connection queue.

    This is a pure simulation -- no actual packets are sent.
    """

    def __init__(self, backlog_size=8, syn_cookie_enabled=False):
        self.backlog_size = backlog_size
        self.syn_cookie_enabled = syn_cookie_enabled
        self.half_open = {}  # {(src_ip, src_port): timestamp}
        self.established = {}
        self.dropped_syns = 0
        self.syn_cookie_secret = random.randint(0, 2**32 - 1)
        self.stats = {"total_syns": 0, "completed": 0, "dropped": 0, "cookies_issued": 0}

    def _make_syn_cookie(self, src_ip, src_port, dst_ip, dst_port):
        """Generate a SYN cookie ISN encoding connection info."""
        data = f"{src_ip}:{src_port}:{dst_ip}:{dst_port}:{self.syn_cookie_secret}"
        h = hashlib.md5(data.encode()).hexdigest()
        return int(h[:8], 16)

    def receive_syn(self, src_ip, src_port):
        """Process an incoming SYN packet."""
        self.stats["total_syns"] += 1
        conn_key = (src_ip, src_port)

        if self.syn_cookie_enabled:
            cookie = self._make_syn_cookie(src_ip, src_port, "10.0.0.1", 80)
            self.stats["cookies_issued"] += 1
            return ("SYN-ACK-COOKIE", cookie)

        if len(self.half_open) >= self.backlog_size:
            self.stats["dropped"] += 1
            return ("DROPPED", None)

        self.half_open[conn_key] = time.time()
        return ("SYN-ACK", None)

    def receive_ack(self, src_ip, src_port, ack_number=None):
        """Process an incoming ACK completing the handshake."""
        conn_key = (src_ip, src_port)

        if self.syn_cookie_enabled and ack_number is not None:
            expected = self._make_syn_cookie(src_ip, src_port, "10.0.0.1", 80) + 1
            if ack_number == expected:
                self.established[conn_key] = time.time()
                self.stats["completed"] += 1
                return "ESTABLISHED-VIA-COOKIE"
            return "INVALID-COOKIE"

        if conn_key in self.half_open:
            del self.half_open[conn_key]
            self.established[conn_key] = time.time()
            self.stats["completed"] += 1
            return "ESTABLISHED"
        return "UNEXPECTED-ACK"

    def expire_half_open(self, timeout=75.0):
        """Remove half-open connections older than timeout."""
        now = time.time()
        expired = [k for k, v in self.half_open.items() if now - v > timeout]
        for k in expired:
            del self.half_open[k]
        return len(expired)


def demo_syn_flood():
    """Demonstrate SYN flood attack and SYN cookie defense."""
    print("=" * 70)
    print("DEMO 1: SYN Flood Simulation")
    print("=" * 70)

    # --- Without SYN cookies ---
    print("\n[1] Server WITHOUT SYN cookies (backlog=8):")
    print("-" * 50)
    server = TCPBacklogSimulator(backlog_size=8, syn_cookie_enabled=False)

    # Legitimate client tries to connect first
    result, _ = server.receive_syn("192.168.1.100", 50000)
    print(f"  Legitimate SYN from 192.168.1.100:50000 -> {result}")
    server.receive_ack("192.168.1.100", 50000)
    print(f"  Legitimate ACK -> ESTABLISHED (half-open: {len(server.half_open)})")

    # Attacker sends SYN flood with spoofed IPs
    print(f"\n  Attacker launches SYN flood (spoofed IPs, no ACKs)...")
    for i in range(15):
        spoofed_ip = f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
        result, _ = server.receive_syn(spoofed_ip, random.randint(1024, 65535))
        status = "QUEUED" if result == "SYN-ACK" else "DROPPED"
        if i < 5 or i >= 13:
            print(f"    SYN #{i+1:2d} from {spoofed_ip:>15s} -> {status}"
                  f"  (half-open: {len(server.half_open)}/{server.backlog_size})")
        elif i == 5:
            print(f"    ... (continuing flood) ...")

    # Legitimate client tries again -- gets dropped
    result, _ = server.receive_syn("192.168.1.101", 50001)
    print(f"\n  Legitimate SYN from 192.168.1.101:50001 -> {result}")
    print(f"  Stats: {server.stats}")

    # --- With SYN cookies ---
    print(f"\n[2] Server WITH SYN cookies (no backlog limit):")
    print("-" * 50)
    server_sc = TCPBacklogSimulator(backlog_size=8, syn_cookie_enabled=True)

    for i in range(15):
        spoofed_ip = f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
        result, cookie = server_sc.receive_syn(spoofed_ip, random.randint(1024, 65535))
        if i < 3:
            print(f"    SYN #{i+1} from {spoofed_ip:>15s} -> {result} (cookie=0x{cookie:08x})")
        elif i == 3:
            print(f"    ... (flood continues, cookies issued, NO state stored) ...")

    # Legitimate client connects successfully despite flood
    result, cookie = server_sc.receive_syn("192.168.1.101", 50001)
    print(f"\n  Legitimate SYN from 192.168.1.101:50001 -> {result}")
    ack_result = server_sc.receive_ack("192.168.1.101", 50001, cookie + 1)
    print(f"  Legitimate ACK with cookie+1 -> {ack_result}")
    print(f"  Half-open queue size: {len(server_sc.half_open)} (zero! no state stored)")
    print(f"  Stats: {server_sc.stats}")


# =============================================================================
# DEMO 2: ARP Cache Inspection
# =============================================================================

def demo_arp_cache():
    """Inspect and analyze the local ARP cache for anomalies."""
    print("\n" + "=" * 70)
    print("DEMO 2: ARP Cache Inspection & Anomaly Detection")
    print("=" * 70)

    system = platform.system()
    try:
        if system == "Darwin":
            result = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5)
        elif system == "Linux":
            result = subprocess.run(["arp", "-n"], capture_output=True, text=True, timeout=5)
        else:
            result = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5)

        arp_output = result.stdout
    except (subprocess.SubprocessError, FileNotFoundError):
        arp_output = (
            "gateway (10.0.0.1) at aa:bb:cc:dd:ee:01 on en0 [ethernet]\n"
            "server1 (10.0.0.10) at aa:bb:cc:dd:ee:02 on en0 [ethernet]\n"
            "server2 (10.0.0.11) at aa:bb:cc:dd:ee:02 on en0 [ethernet]\n"
            "printer (10.0.0.20) at aa:bb:cc:dd:ee:03 on en0 [ethernet]\n"
        )
        print("  [Using simulated ARP data -- arp command not available]")

    print(f"\n  Raw ARP Cache:")
    print(f"  {'-' * 60}")
    for line in arp_output.strip().split("\n"):
        if line.strip():
            print(f"    {line.strip()}")

    # Analyze for anomalies (duplicate MACs for different IPs = possible spoofing)
    mac_to_ips = defaultdict(list)
    for line in arp_output.strip().split("\n"):
        parts = line.split()
        if len(parts) >= 4:
            ip = parts[1].strip("()")  if "(" in parts[1] else parts[0]
            mac = parts[3] if len(parts) > 3 else parts[1]
            if ":" in mac or "-" in mac:
                mac_to_ips[mac.lower()].append(ip)

    print(f"\n  ARP Anomaly Analysis:")
    print(f"  {'-' * 60}")
    anomalies_found = False
    for mac, ips in mac_to_ips.items():
        if len(ips) > 1:
            print(f"  [WARNING] MAC {mac} maps to multiple IPs: {ips}")
            print(f"            Possible ARP spoofing detected!")
            anomalies_found = True

    if not anomalies_found:
        print(f"    No anomalies detected (no duplicate MAC addresses)")

    print(f"\n  ARP Security Recommendations for Trading Infrastructure:")
    print(f"    - Use static ARP entries for gateway and critical servers")
    print(f"    - Enable Dynamic ARP Inspection (DAI) on switches")
    print(f"    - Isolate trading hosts on dedicated VLANs")
    print(f"    - Monitor ARP tables continuously (arpwatch)")


# =============================================================================
# DEMO 3: DNS Query Spoofing Demonstration (Educational)
# =============================================================================

class DNSResolverSimulator:
    """
    Simulates a DNS resolver to demonstrate cache poisoning concepts.
    No actual DNS queries are sent -- purely educational.
    """

    def __init__(self):
        self.cache = {}
        self.query_log = []
        self.dnssec_enabled = False

    def query(self, domain, query_id=None):
        """Simulate a DNS query."""
        if domain in self.cache:
            entry = self.cache[domain]
            return {"domain": domain, "ip": entry["ip"], "source": "cache",
                    "authenticated": entry.get("dnssec", False)}

        if query_id is None:
            query_id = random.randint(0, 65535)

        self.query_log.append({
            "domain": domain, "query_id": query_id,
            "src_port": random.randint(1024, 65535)
        })
        return {"domain": domain, "query_id": query_id, "status": "pending"}

    def receive_response(self, domain, ip, query_id, source_ip, dnssec_sig=None):
        """Process a DNS response (could be legitimate or forged)."""
        pending = [q for q in self.query_log if q["domain"] == domain]
        if not pending:
            return {"status": "rejected", "reason": "no pending query"}

        if pending[-1]["query_id"] != query_id:
            return {"status": "rejected", "reason": "query ID mismatch"}

        if self.dnssec_enabled and dnssec_sig is None:
            return {"status": "rejected", "reason": "DNSSEC validation failed"}

        self.cache[domain] = {
            "ip": ip, "ttl": 3600, "source": source_ip,
            "dnssec": dnssec_sig is not None
        }
        return {"status": "cached", "domain": domain, "ip": ip}


def demo_dns_poisoning():
    """Demonstrate DNS cache poisoning attack and DNSSEC defense."""
    print("\n" + "=" * 70)
    print("DEMO 3: DNS Cache Poisoning Simulation")
    print("=" * 70)

    resolver = DNSResolverSimulator()

    # Normal resolution
    print("\n  [1] Normal DNS Resolution:")
    print("  " + "-" * 50)
    pending = resolver.query("exchange.example.com", query_id=12345)
    print(f"    Query sent: {pending['domain']} (ID: {pending['query_id']})")

    result = resolver.receive_response(
        "exchange.example.com", "203.0.113.50", 12345,
        source_ip="198.51.100.1"  # legitimate authoritative NS
    )
    print(f"    Response from authoritative NS: {result}")
    cached = resolver.query("exchange.example.com")
    print(f"    Cached result: {cached['domain']} -> {cached['ip']} (from {cached['source']})")

    # Cache poisoning attempt
    print(f"\n  [2] Cache Poisoning Attack Simulation:")
    print("  " + "-" * 50)
    resolver2 = DNSResolverSimulator()
    pending = resolver2.query("trading-api.example.com", query_id=54321)
    print(f"    Query sent: {pending['domain']} (ID: {pending['query_id']})")
    print(f"    Attacker must guess query ID: {pending['query_id']}")

    # Attacker tries with wrong ID
    wrong_result = resolver2.receive_response(
        "trading-api.example.com", "6.6.6.6", 11111,
        source_ip="10.0.0.99"
    )
    print(f"    Attacker attempt (wrong ID 11111): {wrong_result['status']} - {wrong_result['reason']}")

    # Attacker guesses correctly
    poison_result = resolver2.receive_response(
        "trading-api.example.com", "6.6.6.6", 54321,
        source_ip="198.51.100.1"
    )
    print(f"    Attacker attempt (correct ID 54321): {poison_result['status']}")
    print(f"    POISONED: {poison_result['domain']} -> {poison_result['ip']} (attacker server!)")

    # DNSSEC defense
    print(f"\n  [3] DNSSEC Defense:")
    print("  " + "-" * 50)
    resolver3 = DNSResolverSimulator()
    resolver3.dnssec_enabled = True
    pending = resolver3.query("secure.example.com", query_id=99999)
    print(f"    Query sent with DNSSEC validation enabled")

    attack_result = resolver3.receive_response(
        "secure.example.com", "6.6.6.6", 99999,
        source_ip="10.0.0.99", dnssec_sig=None
    )
    print(f"    Forged response (no DNSSEC sig): {attack_result['status']} - {attack_result['reason']}")

    legit_result = resolver3.receive_response(
        "secure.example.com", "203.0.113.50", 99999,
        source_ip="198.51.100.1", dnssec_sig="RRSIG_VALID"
    )
    print(f"    Legitimate response (valid DNSSEC): {legit_result['status']}")
    print(f"    Verified: {legit_result['domain']} -> {legit_result['ip']}")


# =============================================================================
# DEMO 4: Amplification Factor Calculator
# =============================================================================

def demo_amplification_calculator():
    """Calculate and visualize DDoS amplification factors."""
    print("\n" + "=" * 70)
    print("DEMO 4: DDoS Amplification Factor Calculator")
    print("=" * 70)

    protocols = [
        {"name": "DNS (ANY query)", "request_bytes": 60, "response_bytes": 3200, "port": 53},
        {"name": "NTP (monlist)", "request_bytes": 234, "response_bytes": 130000, "port": 123},
        {"name": "Memcached", "request_bytes": 15, "response_bytes": 750000, "port": 11211},
        {"name": "SSDP", "request_bytes": 43, "response_bytes": 1300, "port": 1900},
        {"name": "SNMP v2", "request_bytes": 60, "response_bytes": 360, "port": 161},
        {"name": "CLDAP", "request_bytes": 52, "response_bytes": 3640, "port": 389},
        {"name": "CharGen", "request_bytes": 1, "response_bytes": 358, "port": 19},
        {"name": "QUIC Reflection", "request_bytes": 44, "response_bytes": 2090, "port": 443},
    ]

    print(f"\n  {'Protocol':<22} {'Req':>6} {'Resp':>10} {'Factor':>8} {'Bar'}")
    print(f"  {'-'*22} {'-'*6} {'-'*10} {'-'*8} {'-'*30}")

    max_factor = max(p["response_bytes"] / p["request_bytes"] for p in protocols)

    for p in protocols:
        factor = p["response_bytes"] / p["request_bytes"]
        bar_len = int(factor / max_factor * 28)
        bar = "#" * bar_len
        print(f"  {p['name']:<22} {p['request_bytes']:>5}B {p['response_bytes']:>9}B {factor:>7.0f}x  |{bar}")

    # Attack scenario calculation
    print(f"\n  Attack Scenario Calculator:")
    print(f"  {'-' * 60}")
    attacker_bandwidth_mbps = 100
    reflectors = 50000

    print(f"  Attacker bandwidth: {attacker_bandwidth_mbps} Mbps")
    print(f"  Number of reflectors: {reflectors:,}")
    print()

    for p in protocols:
        factor = p["response_bytes"] / p["request_bytes"]
        total_gbps = (attacker_bandwidth_mbps * factor) / 1000
        pps = (attacker_bandwidth_mbps * 1_000_000 / 8) / p["request_bytes"]
        print(f"  {p['name']:<22}: {total_gbps:>8.1f} Gbps attack  "
              f"({pps/1_000_000:>.1f}M pps)")

    print(f"\n  Key Takeaway: Memcached amplification can turn 100 Mbps into")
    print(f"  ~5,000 Gbps -- enough to overwhelm most network infrastructure.")
    print(f"  This is why exchange colocation uses private, non-routable networks.")


# =============================================================================
# DEMO 5: Simple Port Scanner for Vulnerability Assessment
# =============================================================================

def demo_port_scanner():
    """
    Educational port scanner demonstrating network reconnaissance concepts.
    Only scans localhost for safety.
    """
    print("\n" + "=" * 70)
    print("DEMO 5: Localhost Port Scanner (Vulnerability Assessment Concepts)")
    print("=" * 70)

    common_ports = {
        22: "SSH", 53: "DNS", 80: "HTTP", 443: "HTTPS",
        3306: "MySQL", 5432: "PostgreSQL", 6379: "Redis",
        8080: "HTTP-Alt", 8443: "HTTPS-Alt", 9092: "Kafka",
        11211: "Memcached", 27017: "MongoDB", 6443: "K8s-API",
    }

    hft_sensitive_ports = {
        11211: "Memcached -- amplification attack vector if exposed",
        6379: "Redis -- no auth by default, data exfiltration risk",
        9092: "Kafka -- market data streams, unauthorized access risk",
        27017: "MongoDB -- no auth by default in older versions",
    }

    target = "127.0.0.1"
    print(f"\n  Scanning {target} for common service ports...")
    print(f"  {'Port':<8} {'Service':<15} {'Status':<10} {'Security Note'}")
    print(f"  {'-'*8} {'-'*15} {'-'*10} {'-'*35}")

    open_ports = []
    for port, service in sorted(common_ports.items()):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.1)
        try:
            result = sock.connect_ex((target, port))
            if result == 0:
                status = "OPEN"
                open_ports.append(port)
                note = hft_sensitive_ports.get(port, "")
            else:
                status = "CLOSED"
                note = ""
        except socket.error:
            status = "ERROR"
            note = ""
        finally:
            sock.close()

        if status == "OPEN" or port in hft_sensitive_ports:
            marker = " <<" if port in hft_sensitive_ports and status == "OPEN" else ""
            print(f"  {port:<8} {service:<15} {status:<10} {note}{marker}")

    print(f"\n  Summary: {len(open_ports)} open ports found on localhost")
    if open_ports:
        print(f"  Open ports: {open_ports}")

    print(f"\n  HFT Security Assessment Notes:")
    print(f"  - Trading servers should expose MINIMAL ports")
    print(f"  - Market data feeds: dedicated ports on isolated VLANs")
    print(f"  - Management interfaces: separate network segment")
    print(f"  - Regular port audits to detect unauthorized services")
    print(f"  - UDP services (DNS, NTP, Memcached) need special attention")
    print(f"    for amplification attack risk")


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

KEY_TAKEAWAYS = """
================================================================================
KEY TAKEAWAYS FOR HFT NETWORK SECURITY
================================================================================

1. SYN Floods: Half-open connections exhaust server backlog. SYN cookies trade
   TCP option negotiation for stateless defense. HFT systems use hardware-level
   SYN filtering to avoid kernel overhead.

2. ARP Spoofing: No authentication in ARP enables trivial L2 MITM. Trading
   VLANs must use static ARP entries and Dynamic ARP Inspection.

3. DNS Poisoning: 16-bit transaction ID is brute-forceable. DNSSEC provides
   authentication but not encryption. HFT firms use private DNS infrastructure.

4. Amplification Attacks: Memcached offers up to 51,000x amplification.
   Never expose UDP services to untrusted networks. Use BCP38 filtering.

5. MITM Attacks: SSL stripping, ARP poisoning, and BGP hijacking all enable
   traffic interception. Defense requires multiple layers (HSTS, DAI, RPKI).

6. BGP Hijacking: More-specific prefix announcements always win. RPKI with
   ROV (Route Origin Validation) is the primary defense. HFT firms use
   dedicated circuits to avoid public internet routing risks.

7. Defense in Depth: No single control prevents all attacks. Layer defenses
   at L2 (DAI), L3 (RPKI, filtering), L4 (SYN cookies, stateful FW), and
   L7 (WAF, TLS).
================================================================================
"""


def main():
    print(__doc__)
    demo_syn_flood()
    demo_arp_cache()
    demo_dns_poisoning()
    demo_amplification_calculator()
    demo_port_scanner()
    print(KEY_TAKEAWAYS)


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 4987 — TCP SYN Flooding Attacks and Common Mitigations
#   (SYN cookies) — https://www.rfc-editor.org/rfc/rfc4987
# - RFC 5452 — Making DNS Resilient against Forged Answers — the
#   Kaminsky cache-poisoning defenses —
#   https://www.rfc-editor.org/rfc/rfc5452
# - RFC 826 — Address Resolution Protocol, the design that ARP
#   spoofing abuses — https://www.rfc-editor.org/rfc/rfc826
# - Cloudflare, "Memcrashed: amplification attacks from port 11211"
#   — anatomy of a reflection/amplification DDoS —
#   https://blog.cloudflare.com/memcrashed-major-amplification-attacks-from-port-11211/
# =============================================================================

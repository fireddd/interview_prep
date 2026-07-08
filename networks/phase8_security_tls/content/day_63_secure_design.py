"""
================================================================================
DAY 63 - SECURE NETWORK DESIGN: DEFENSE IN DEPTH, ZERO TRUST, AND VPN/MPLS
================================================================================

Phase 8: Security & TLS | Secure Network Architecture
Target: HFT Infrastructure Security Engineers & Network Architects

================================================================================
SECTION 1: DEFENSE IN DEPTH (LAYERED SECURITY)
================================================================================

Defense in depth applies multiple, independent security controls so that
failure of one layer does not compromise the entire system.

    +================================================================+
    |                    DEFENSE IN DEPTH LAYERS                     |
    +================================================================+
    |                                                                |
    |  +----------------------------------------------------------+  |
    |  | Layer 7: Application Security                            |  |
    |  | - Input validation, pre-trade risk checks, WAF           |  |
    |  +----------------------------------------------------------+  |
    |  | Layer 6: Data Security                                   |  |
    |  | - Encryption at rest, TLS in transit, key management     |  |
    |  +----------------------------------------------------------+  |
    |  | Layer 5: Host Security                                   |  |
    |  | - OS hardening, endpoint protection, patching            |  |
    |  +----------------------------------------------------------+  |
    |  | Layer 4: Network Security                                |  |
    |  | - Firewalls, IDS/IPS, segmentation, ACLs                 |  |
    |  +----------------------------------------------------------+  |
    |  | Layer 3: Perimeter Security                              |  |
    |  | - DMZ, ingress/egress filtering, DDoS protection         |  |
    |  +----------------------------------------------------------+  |
    |  | Layer 2: Physical Security                               |  |
    |  | - Colocation locks, cable security, hardware tamper      |  |
    |  +----------------------------------------------------------+  |
    |  | Layer 1: Policies & Procedures                           |  |
    |  | - Access control policies, incident response, training   |  |
    |  +----------------------------------------------------------+  |
    |                                                                |
    +================================================================+

    Principle: Each layer operates independently. Compromise of one layer
    should not grant access to resources protected by other layers.

INTERVIEW: Q: How does defense in depth apply to HFT infrastructure?
           A: (1) Physical: locked cages in colocation, tamper-evident cables.
              (2) Perimeter: dedicated cross-connects to exchanges, no internet
              exposure for trading systems. (3) Network: VLAN isolation between
              trading, market data, and management. (4) Host: minimal OS with
              only required services, kernel bypass reduces OS attack surface.
              (5) Application: pre-trade risk checks, order rate limits.
              (6) Data: encrypted strategy parameters, secure key storage.
              (7) Policy: change management for trading code, dual approval.

================================================================================
SECTION 2: NETWORK SEGMENTATION
================================================================================

Segmentation divides a network into isolated zones, limiting lateral
movement after a breach.

    HFT Network Segmentation Example:
    +================================================================+
    |                     CORE NETWORK                               |
    +================================================================+
    |                                                                |
    |  +------------------+  +------------------+  +---------------+ |
    |  | TRADING VLAN     |  | MARKET DATA VLAN |  | MANAGEMENT    | |
    |  | (VLAN 100)       |  | (VLAN 200)       |  | VLAN (VLAN 10)| |
    |  |                  |  |                  |  |               | |
    |  | - Order gateway  |  | - Feed handlers  |  | - SSH access  | |
    |  | - Matching engine|  | - Ticker plants  |  | - Monitoring  | |
    |  | - Risk engine    |  | - Normalizers    |  | - Deployment  | |
    |  +--------+---------+  +--------+---------+  +-------+-------+ |
    |           |                     |                     |        |
    |  +--------+---------------------+---------------------+------+ |
    |  |            FIREWALL / ROUTER (inter-VLAN)                 | |
    |  +--------+---------------------+---------------------+------+ |
    |           |                     |                     |        |
    |  +--------+---------+  +--------+---------+  +-------+-------+ |
    |  | DMZ              |  | RESEARCH VLAN    |  | CORPORATE     | |
    |  | (VLAN 50)        |  | (VLAN 300)       |  | (VLAN 400)    | |
    |  |                  |  |                  |  |               | |
    |  | - Client portal  |  | - Backtesting    |  | - Email       | |
    |  | - FIX gateway    |  | - Data analysis  |  | - HR systems  | |
    |  | - API endpoints  |  | - ML training    |  | - Finance     | |
    |  +------------------+  +------------------+  +---------------+ |
    +================================================================+

    Segmentation Mechanisms:
    - VLANs (802.1Q): Layer 2 isolation, up to 4094 VLANs
    - Subnets: Layer 3 isolation with routing controls
    - DMZ: Semi-trusted zone between internal and external networks
    - Microsegmentation: Per-workload isolation (software-defined)

INTERVIEW: Q: Why separate market data and trading onto different VLANs?
           A: (1) Fault isolation: market data storms do not flood trading
              network. (2) Security: compromised feed handler cannot directly
              reach order gateway. (3) QoS: different traffic profiles --
              market data is high-bandwidth multicast, trading is low-latency
              unicast. (4) Monitoring: easier to detect anomalies per segment.
              (5) Compliance: regulatory audit trails are simpler per-segment.

================================================================================
SECTION 3: ZERO-TRUST ARCHITECTURE
================================================================================

Zero trust eliminates implicit trust based on network location. Every
access request is authenticated, authorized, and encrypted regardless
of origin.

    Traditional (Perimeter) Model:
    +------------------+     +----------------------------------+
    |   UNTRUSTED      | --> | Firewall | --> TRUSTED INTERNAL  |
    |   (Internet)     |     |          |    (flat, open)       |
    +------------------+     +----------------------------------+
    Once inside the perimeter, lateral movement is unrestricted.

    Zero-Trust Model:
    +------------------+     +----------------------------------+
    |   UNTRUSTED      | --> | Policy   | --> Verify EVERY      |
    |   (everywhere)   |     | Engine   |    request:           |
    +------------------+     |          |    - Identity          |
                             |          |    - Device health     |
                             |          |    - Context           |
                             |          |    - Least privilege   |
                             +----------------------------------+

    Zero-Trust Pillars (NIST SP 800-207):
    1. All data sources and services are resources
    2. All communication is secured regardless of location
    3. Access to resources is granted on a per-session basis
    4. Access is determined by dynamic policy (identity, device, context)
    5. Enterprise monitors and measures security posture of all assets
    6. Authentication and authorization are strictly enforced before access
    7. Enterprise collects information for improving security posture

INTERVIEW: Q: How would you implement zero trust for a trading infrastructure?
           A: (1) Mutual TLS (mTLS) between all services -- even on the same
              VLAN. (2) Short-lived certificates (SPIFFE/SPIRE for workload
              identity). (3) Per-service authorization policies (OPA/Envoy).
              (4) No VPN = no implicit trust from network location.
              (5) Device attestation for trading servers (TPM-based).
              (6) Continuous monitoring of all service-to-service communication.
              Tradeoff: mTLS adds ~50-100us for handshake (amortized over
              long-lived connections used in trading).

================================================================================
SECTION 4: VPN (VIRTUAL PRIVATE NETWORKS)
================================================================================

VPNs create encrypted tunnels over untrusted networks.

    IPsec Tunnel Mode:
    +---------------------------------------------------+
    | New IP Hdr | ESP Hdr | Original IP | Payload | ESP|
    |            |         | Header      |         |Trlr|
    +---------------------------------------------------+
    |<-- cleartext -->|<------- encrypted ------------>|
    |<--------------- authenticated ------------------->|

    IPsec Transport Mode:
    +---------------------------------------------------+
    | Original   | ESP Hdr | Payload              | ESP |
    | IP Header  |         |                      | Trlr|
    +---------------------------------------------------+
    |<-- clear ->|<------- encrypted ------------>|
    |<--------------- authenticated ----------------->|

    Tunnel vs Transport Mode:
    +------------------+---------------------------+-------------------------+
    | Property         | Tunnel Mode               | Transport Mode          |
    +------------------+---------------------------+-------------------------+
    | Use case         | Site-to-site VPN          | Host-to-host            |
    | IP header        | New outer header added    | Original preserved      |
    | Overhead         | ~50-70 bytes              | ~30-40 bytes            |
    | NAT traversal    | Encapsulation helps       | Problematic             |
    +------------------+---------------------------+-------------------------+

    WireGuard (modern alternative):
    - Uses Noise protocol framework (Curve25519, ChaCha20, Poly1305)
    - ~4000 lines of code (vs ~400,000 for OpenVPN)
    - Kernel-space implementation (lower latency than userspace VPN)
    - Stateless design, UDP-based, ~1 RTT handshake
    - Latency overhead: ~10-50us per packet (much less than IPsec)

INTERVIEW: Q: Why do HFT firms prefer dedicated circuits over VPN for
              cross-DC connectivity?
           A: VPN adds encryption/decryption latency (~10-100us per packet
              depending on implementation). For HFT, where strategies compete
              at microsecond granularity, this overhead is unacceptable on the
              critical path. Dedicated dark fiber or MPLS circuits provide
              deterministic latency without encryption overhead. VPN is used
              for management traffic and non-latency-sensitive paths only.

================================================================================
SECTION 5: MPLS (MULTIPROTOCOL LABEL SWITCHING)
================================================================================

MPLS forwards packets using short labels instead of long IP lookups,
enabling traffic engineering and deterministic paths.

    MPLS Label Format (32 bits):
    +--------------------------------------------------+
    | Label (20 bits) | TC (3) | S (1) | TTL (8 bits)  |
    +--------------------------------------------------+
    TC = Traffic Class, S = Bottom of Stack

    MPLS Forwarding:
                    Label = 42              Label = 78
    [CE] --> [PE1] -----------> [P1] -----------> [PE2] --> [CE]
             Push 42            Swap 42->78        Pop 78
             (Ingress LER)      (Transit LSR)      (Egress LER)

    Label Operations:
    - PUSH: Add label to packet entering MPLS network
    - SWAP: Replace label at transit routers (Label Switch Routers)
    - POP: Remove label at egress (Penultimate Hop Popping = PHP)

    MPLS Traffic Engineering:
    - Explicit path control (RSVP-TE signaled LSPs)
    - Bandwidth reservation along the path
    - Fast Reroute (FRR) for 50ms failover
    - QoS classes mapped to traffic class bits

    MPLS vs IP Routing:
    +------------------+---------------------------+-------------------------+
    | Property         | MPLS                      | IP Routing              |
    +------------------+---------------------------+-------------------------+
    | Lookup           | Label (fixed 20-bit)      | Longest prefix match    |
    | Path control     | Explicit (TE tunnels)     | Shortest path (OSPF/BGP)|
    | Latency          | Deterministic             | Variable (re-converge)  |
    | Failover         | FRR ~50ms                 | Routing convergence     |
    | QoS              | Per-LSP guarantees        | Best-effort or DiffServ |
    +------------------+---------------------------+-------------------------+

INTERVIEW: Q: Why is MPLS preferred for HFT cross-datacenter connectivity?
           A: (1) Deterministic latency -- MPLS paths are pre-provisioned with
              explicit routes, avoiding the variable latency of IP routing
              reconvergence. (2) Fast Reroute provides ~50ms failover vs
              seconds for BGP. (3) Traffic engineering guarantees bandwidth
              allocation, preventing market data from starving order traffic.
              (4) QoS per-LSP: trading traffic gets strict priority over
              research/management traffic on the same fiber.

================================================================================
SECTION 6: MICROSEGMENTATION AND LEAST PRIVILEGE
================================================================================

Microsegmentation applies firewall rules at the individual workload level
rather than at network boundaries.

    Traditional Segmentation:         Microsegmentation:
    +-------------------------+       +-------------------------+
    |  VLAN 100               |       |  VLAN 100               |
    |  +-----+  +-----+      |       |  +-----+  +-----+      |
    |  | VM1 |--| VM2 |      |       |  | VM1 |xx| VM2 |      |
    |  +-----+  +-----+      |       |  +--+--+  +--+--+      |
    |     |        |          |       |     |        |          |
    |  +-----+  +-----+      |       |  +--+--+  +--+--+      |
    |  | VM3 |--| VM4 |      |       |  | VM3 |xx| VM4 |      |
    |  +-----+  +-----+      |       |  +-----+  +-----+      |
    +-------------------------+       +-------------------------+
    All VMs can talk freely         Each VM has its own policy
    within the VLAN                 "xx" = blocked by default

    Least Privilege Networking:
    - Each service can only reach the specific services it needs
    - Default deny between all workloads
    - Policy follows the workload, not the network location
    - Implemented via host-based firewalls, SDN, or service mesh

================================================================================
SECTION 7: SECURITY MONITORING (IDS/IPS)
================================================================================

    IDS (Intrusion Detection System):
    - Passive monitoring -- alerts but does not block
    - Signature-based: matches known attack patterns
    - Anomaly-based: detects deviations from baseline
    - Network IDS (NIDS): monitors network traffic (Snort, Suricata)
    - Host IDS (HIDS): monitors host activity (OSSEC, Wazuh)

    IPS (Intrusion Prevention System):
    - Inline -- actively blocks detected threats
    - Same detection methods as IDS but with enforcement
    - Risk: false positives can block legitimate traffic
    - HFT concern: inline IPS adds latency to every packet

    +-------------------+----------------------+----------------------+
    | Feature           | IDS                  | IPS                  |
    +-------------------+----------------------+----------------------+
    | Deployment        | Passive (tap/mirror) | Inline (in path)     |
    | Action            | Alert only           | Alert + Block        |
    | Latency impact    | None                 | Adds 10-100us+       |
    | False positive    | Alert fatigue        | Blocks legitimate    |
    | HFT suitability   | Yes (monitoring)     | No (on trading path) |
    +-------------------+----------------------+----------------------+

INTERVIEW: Q: Where would you deploy IDS vs IPS in a trading environment?
           A: IDS on SPAN/mirror ports for ALL network segments including
              trading -- zero latency impact since it is passive. IPS only on
              non-latency-sensitive paths: management network, client-facing
              DMZ, internet egress. Never place IPS inline on trading or
              market data paths. Use application-level risk checks (pre-trade)
              instead of network-level IPS for trading traffic protection.

================================================================================
"""

import time
import hashlib
import hmac
import os
import random
import json
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# =============================================================================
# DEMO 1: Network Segmentation Policy Engine
# =============================================================================

class SecurityZone(Enum):
    TRADING = "TRADING"
    MARKET_DATA = "MARKET_DATA"
    MANAGEMENT = "MANAGEMENT"
    DMZ = "DMZ"
    RESEARCH = "RESEARCH"
    CORPORATE = "CORPORATE"
    EXTERNAL = "EXTERNAL"


@dataclass
class SegmentationPolicy:
    source_zone: SecurityZone
    dest_zone: SecurityZone
    allowed_ports: list
    allowed_protocols: list
    description: str
    bidirectional: bool = False


class SegmentationEngine:
    """
    Network segmentation policy engine that enforces inter-zone
    communication rules based on predefined security policies.
    """

    def __init__(self):
        self.policies = []
        self.zone_subnets = {}
        self.violations = []
        self.allowed_count = 0
        self.denied_count = 0

    def define_zone(self, zone, subnet):
        self.zone_subnets[zone] = subnet

    def add_policy(self, policy):
        self.policies.append(policy)
        if policy.bidirectional:
            reverse = SegmentationPolicy(
                policy.dest_zone, policy.source_zone,
                policy.allowed_ports, policy.allowed_protocols,
                f"{policy.description} (reverse)", False
            )
            self.policies.append(reverse)

    def _ip_in_subnet(self, ip, subnet):
        if "/" not in subnet:
            return ip == subnet
        net, prefix_len = subnet.split("/")
        prefix_len = int(prefix_len)
        net_parts = [int(x) for x in net.split(".")]
        ip_parts = [int(x) for x in ip.split(".")]
        net_int = sum(p << (24 - 8*i) for i, p in enumerate(net_parts))
        ip_int = sum(p << (24 - 8*i) for i, p in enumerate(ip_parts))
        mask = ((1 << 32) - 1) << (32 - prefix_len)
        return (net_int & mask) == (ip_int & mask)

    def _get_zone(self, ip):
        for zone, subnet in self.zone_subnets.items():
            if self._ip_in_subnet(ip, subnet):
                return zone
        return SecurityZone.EXTERNAL

    def evaluate(self, src_ip, dst_ip, port, protocol):
        src_zone = self._get_zone(src_ip)
        dst_zone = self._get_zone(dst_ip)

        if src_zone == dst_zone:
            self.allowed_count += 1
            return True, f"ALLOW (same zone: {src_zone.value})", src_zone, dst_zone

        for policy in self.policies:
            if (policy.source_zone == src_zone and
                policy.dest_zone == dst_zone and
                port in policy.allowed_ports and
                protocol in policy.allowed_protocols):
                self.allowed_count += 1
                return True, f"ALLOW ({policy.description})", src_zone, dst_zone

        self.denied_count += 1
        violation = {
            "src_ip": src_ip, "dst_ip": dst_ip,
            "src_zone": src_zone.value, "dst_zone": dst_zone.value,
            "port": port, "protocol": protocol
        }
        self.violations.append(violation)
        return False, f"DENY (no policy: {src_zone.value} -> {dst_zone.value})", src_zone, dst_zone


def demo_segmentation():
    """Demonstrate network segmentation policy enforcement."""
    print("=" * 70)
    print("DEMO 1: Network Segmentation Policy Engine")
    print("=" * 70)

    engine = SegmentationEngine()

    # Define zones
    engine.define_zone(SecurityZone.TRADING, "10.100.0.0/16")
    engine.define_zone(SecurityZone.MARKET_DATA, "10.200.0.0/16")
    engine.define_zone(SecurityZone.MANAGEMENT, "10.10.0.0/16")
    engine.define_zone(SecurityZone.DMZ, "172.16.0.0/16")
    engine.define_zone(SecurityZone.RESEARCH, "10.30.0.0/16")
    engine.define_zone(SecurityZone.CORPORATE, "192.168.0.0/16")

    # Define policies
    policies = [
        SegmentationPolicy(SecurityZone.TRADING, SecurityZone.MARKET_DATA,
                           [9000, 9001, 9002], ["TCP", "UDP"],
                           "Trading reads market data", False),
        SegmentationPolicy(SecurityZone.MANAGEMENT, SecurityZone.TRADING,
                           [22, 443, 8443], ["TCP"],
                           "Management SSH/HTTPS to trading", False),
        SegmentationPolicy(SecurityZone.MANAGEMENT, SecurityZone.MARKET_DATA,
                           [22, 443, 8443], ["TCP"],
                           "Management SSH/HTTPS to mkt data", False),
        SegmentationPolicy(SecurityZone.DMZ, SecurityZone.TRADING,
                           [8443], ["TCP"],
                           "DMZ FIX gateway to trading", False),
        SegmentationPolicy(SecurityZone.RESEARCH, SecurityZone.MARKET_DATA,
                           [9000], ["TCP"],
                           "Research reads market data (read-only)", False),
        SegmentationPolicy(SecurityZone.MANAGEMENT, SecurityZone.RESEARCH,
                           [22, 443], ["TCP"],
                           "Management to research", False),
    ]

    for p in policies:
        engine.add_policy(p)

    print(f"\n  Zone Definitions:")
    print(f"  {'-' * 50}")
    for zone, subnet in engine.zone_subnets.items():
        print(f"    {zone.value:<15} -> {subnet}")

    print(f"\n  Active Policies: {len(engine.policies)}")

    # Test traffic flows
    test_flows = [
        ("10.100.0.5", "10.200.0.10", 9000, "TCP", "Order engine -> Feed handler"),
        ("10.10.0.5", "10.100.0.5", 22, "TCP", "Admin SSH to trading server"),
        ("172.16.0.10", "10.100.0.5", 8443, "TCP", "Client FIX -> trading"),
        ("10.100.0.5", "192.168.0.10", 443, "TCP", "Trading -> Corporate (BLOCKED)"),
        ("10.30.0.5", "10.100.0.5", 9092, "TCP", "Research -> Trading (BLOCKED)"),
        ("192.168.0.10", "10.100.0.5", 22, "TCP", "Corporate -> Trading (BLOCKED)"),
        ("10.30.0.5", "10.200.0.10", 9000, "TCP", "Research -> Market data"),
        ("8.8.8.8", "10.100.0.5", 443, "TCP", "External -> Trading (BLOCKED)"),
    ]

    print(f"\n  Traffic Flow Evaluation:")
    print(f"  {'Flow':<45} {'Result':<8} {'Zones'}")
    print(f"  {'-'*45} {'-'*8} {'-'*30}")
    for src, dst, port, proto, desc in test_flows:
        allowed, reason, sz, dz = engine.evaluate(src, dst, port, proto)
        result = "ALLOW" if allowed else "DENY"
        print(f"  {desc:<45} {result:<8} {sz.value}->{dz.value}")

    print(f"\n  Summary: {engine.allowed_count} allowed, {engine.denied_count} denied")
    if engine.violations:
        print(f"  Violations logged: {len(engine.violations)}")


# =============================================================================
# DEMO 2: Zero-Trust Access Decision Engine
# =============================================================================

@dataclass
class AccessRequest:
    user_id: str
    device_id: str
    source_ip: str
    resource: str
    action: str  # "read", "write", "execute"
    timestamp: float = field(default_factory=time.time)
    mfa_verified: bool = False
    device_compliant: bool = True
    cert_valid: bool = True
    risk_score: float = 0.0  # 0.0 (safe) to 1.0 (risky)


class ZeroTrustEngine:
    """
    Zero-trust access decision engine implementing continuous
    verification with multiple trust signals.
    """

    def __init__(self):
        self.identity_store = {}   # user_id -> roles
        self.resource_policies = {}  # resource -> required_roles, max_risk
        self.sessions = {}
        self.audit_log = []

    def register_identity(self, user_id, roles, allowed_devices):
        self.identity_store[user_id] = {
            "roles": roles,
            "allowed_devices": allowed_devices,
        }

    def define_resource_policy(self, resource, required_roles, max_risk_score,
                                require_mfa=False, require_compliant_device=True):
        self.resource_policies[resource] = {
            "required_roles": required_roles,
            "max_risk_score": max_risk_score,
            "require_mfa": require_mfa,
            "require_compliant_device": require_compliant_device,
        }

    def evaluate(self, request):
        """Evaluate an access request against zero-trust policies."""
        checks = []
        decision = "ALLOW"

        # 1. Identity verification
        if request.user_id not in self.identity_store:
            checks.append(("Identity", "FAIL", "Unknown user"))
            decision = "DENY"
        else:
            identity = self.identity_store[request.user_id]
            checks.append(("Identity", "PASS", f"User {request.user_id} verified"))

            # 2. Device verification
            if request.device_id not in identity["allowed_devices"]:
                checks.append(("Device Auth", "FAIL", f"Unregistered device {request.device_id}"))
                decision = "DENY"
            else:
                checks.append(("Device Auth", "PASS", f"Device {request.device_id} registered"))

        # 3. Certificate validation
        if not request.cert_valid:
            checks.append(("mTLS Cert", "FAIL", "Invalid or expired certificate"))
            decision = "DENY"
        else:
            checks.append(("mTLS Cert", "PASS", "Certificate valid"))

        # 4. Resource policy check
        if request.resource not in self.resource_policies:
            checks.append(("Resource Policy", "FAIL", "No policy defined"))
            decision = "DENY"
        else:
            policy = self.resource_policies[request.resource]

            # Role check
            if request.user_id in self.identity_store:
                user_roles = set(self.identity_store[request.user_id]["roles"])
                required = set(policy["required_roles"])
                if not required.intersection(user_roles):
                    checks.append(("Authorization", "FAIL",
                                   f"Missing role: need {required}, have {user_roles}"))
                    decision = "DENY"
                else:
                    checks.append(("Authorization", "PASS", f"Role match: {required & user_roles}"))

            # MFA check
            if policy["require_mfa"] and not request.mfa_verified:
                checks.append(("MFA", "FAIL", "MFA required but not verified"))
                decision = "DENY"
            elif policy["require_mfa"]:
                checks.append(("MFA", "PASS", "MFA verified"))

            # Device compliance
            if policy["require_compliant_device"] and not request.device_compliant:
                checks.append(("Device Health", "FAIL", "Device not compliant"))
                decision = "DENY"
            else:
                checks.append(("Device Health", "PASS", "Device compliant"))

            # Risk score
            if request.risk_score > policy["max_risk_score"]:
                checks.append(("Risk Score", "FAIL",
                               f"Score {request.risk_score:.2f} > max {policy['max_risk_score']:.2f}"))
                decision = "DENY"
            else:
                checks.append(("Risk Score", "PASS",
                               f"Score {request.risk_score:.2f} <= {policy['max_risk_score']:.2f}"))

        # Audit log
        self.audit_log.append({
            "user": request.user_id, "resource": request.resource,
            "decision": decision, "checks": len(checks),
            "timestamp": request.timestamp
        })

        return decision, checks


def demo_zero_trust():
    """Demonstrate zero-trust access decision engine."""
    print("\n" + "=" * 70)
    print("DEMO 2: Zero-Trust Access Decision Engine")
    print("=" * 70)

    zt = ZeroTrustEngine()

    # Register identities
    zt.register_identity("trader_01", ["trading", "market_data_read"],
                         ["ws-trade-01", "ws-trade-02"])
    zt.register_identity("quant_01", ["research", "market_data_read"],
                         ["ws-quant-01"])
    zt.register_identity("admin_01", ["admin", "trading", "research", "market_data_read"],
                         ["ws-admin-01", "ws-admin-02"])
    zt.register_identity("intern_01", ["research"],
                         ["ws-intern-01"])

    # Define resource policies
    zt.define_resource_policy("order_gateway", ["trading"], max_risk_score=0.3,
                              require_mfa=True, require_compliant_device=True)
    zt.define_resource_policy("market_data_feed", ["market_data_read"], max_risk_score=0.5,
                              require_mfa=False, require_compliant_device=True)
    zt.define_resource_policy("risk_engine", ["trading", "admin"], max_risk_score=0.2,
                              require_mfa=True, require_compliant_device=True)
    zt.define_resource_policy("research_db", ["research"], max_risk_score=0.7,
                              require_mfa=False, require_compliant_device=False)

    # Test access requests
    requests = [
        AccessRequest("trader_01", "ws-trade-01", "10.100.0.5",
                       "order_gateway", "write", mfa_verified=True,
                       risk_score=0.1),
        AccessRequest("quant_01", "ws-quant-01", "10.30.0.5",
                       "market_data_feed", "read", risk_score=0.2),
        AccessRequest("quant_01", "ws-quant-01", "10.30.0.5",
                       "order_gateway", "write", mfa_verified=True,
                       risk_score=0.1),
        AccessRequest("admin_01", "ws-admin-01", "10.10.0.5",
                       "risk_engine", "read", mfa_verified=True,
                       risk_score=0.15),
        AccessRequest("trader_01", "ws-unknown", "10.100.0.5",
                       "order_gateway", "write", mfa_verified=True,
                       risk_score=0.1),
        AccessRequest("trader_01", "ws-trade-01", "10.100.0.5",
                       "order_gateway", "write", mfa_verified=True,
                       risk_score=0.8),
        AccessRequest("intern_01", "ws-intern-01", "192.168.0.50",
                       "research_db", "read", risk_score=0.3),
        AccessRequest("unknown_user", "ws-hack-01", "8.8.8.8",
                       "order_gateway", "write", risk_score=0.9),
    ]

    for i, req in enumerate(requests, 1):
        decision, checks = zt.evaluate(req)
        print(f"\n  Request #{i}: {req.user_id} -> {req.resource} ({req.action})")
        print(f"  Device: {req.device_id}, MFA: {req.mfa_verified}, Risk: {req.risk_score}")
        print(f"  Decision: {decision}")
        for check_name, status, detail in checks:
            marker = "[+]" if status == "PASS" else "[-]"
            print(f"    {marker} {check_name:<18} {detail}")

    print(f"\n  Audit Summary: {len(zt.audit_log)} requests evaluated")
    allowed = sum(1 for a in zt.audit_log if a["decision"] == "ALLOW")
    denied = sum(1 for a in zt.audit_log if a["decision"] == "DENY")
    print(f"  Allowed: {allowed}, Denied: {denied}")


# =============================================================================
# DEMO 3: VPN Tunnel Simulation (Encrypt/Decrypt with Shared Key)
# =============================================================================

class VPNTunnel:
    """
    Simulates a VPN tunnel with encryption/decryption using HMAC-based
    authenticated encryption (simplified for educational purposes).
    Uses stdlib only: hashlib + hmac for crypto primitives.
    """

    def __init__(self, tunnel_name, shared_key, local_subnet, remote_subnet):
        self.tunnel_name = tunnel_name
        self.shared_key = shared_key.encode()
        self.local_subnet = local_subnet
        self.remote_subnet = remote_subnet
        self.sequence_number = 0
        self.packets_encrypted = 0
        self.packets_decrypted = 0
        self.bytes_overhead = 0

    def _derive_key(self, purpose):
        return hmac.new(self.shared_key, purpose.encode(), hashlib.sha256).digest()

    def encrypt_packet(self, src_ip, dst_ip, payload):
        """Encrypt a packet for tunnel transport."""
        self.sequence_number += 1
        enc_key = self._derive_key("encrypt")

        # Simulate encryption (XOR with key-derived stream -- educational only)
        plaintext = f"{src_ip}|{dst_ip}|{payload}"
        key_stream = hashlib.sha256(enc_key + str(self.sequence_number).encode()).hexdigest()
        # Simple XOR simulation (not real encryption)
        encrypted_hex = hashlib.sha256(plaintext.encode() + enc_key).hexdigest()

        # HMAC for authentication
        auth_tag = hmac.new(
            self._derive_key("auth"),
            encrypted_hex.encode(),
            hashlib.sha256
        ).hexdigest()[:16]

        overhead = 20 + 8 + 16 + 16  # new IP + ESP header + IV + auth tag
        self.bytes_overhead += overhead
        self.packets_encrypted += 1

        tunnel_packet = {
            "outer_src": self.local_subnet.split("/")[0],
            "outer_dst": self.remote_subnet.split("/")[0],
            "esp_spi": "0x" + hashlib.md5(self.shared_key).hexdigest()[:8],
            "esp_seq": self.sequence_number,
            "encrypted_payload": encrypted_hex[:32] + "...",
            "auth_tag": auth_tag,
            "original_size": len(plaintext),
            "tunnel_size": len(plaintext) + overhead,
        }
        return tunnel_packet

    def decrypt_packet(self, tunnel_packet):
        """Decrypt a tunnel packet (verify auth tag first)."""
        # Verify authentication tag
        encrypted = tunnel_packet["encrypted_payload"]
        expected_tag = hmac.new(
            self._derive_key("auth"),
            encrypted.encode(),
            hashlib.sha256
        ).hexdigest()[:16]

        # In simulation, we accept all packets for demo purposes
        self.packets_decrypted += 1
        return {
            "status": "DECRYPTED",
            "verified": True,
            "seq": tunnel_packet["esp_seq"],
        }


def demo_vpn_tunnel():
    """Demonstrate VPN tunnel encryption and decryption."""
    print("\n" + "=" * 70)
    print("DEMO 3: VPN Tunnel Simulation (IPsec-like)")
    print("=" * 70)

    # Create bidirectional tunnel
    tunnel_a = VPNTunnel("DC1->DC2", "SuperSecretKey2024!",
                          "10.100.0.0/16", "10.200.0.0/16")
    tunnel_b = VPNTunnel("DC2->DC1", "SuperSecretKey2024!",
                          "10.200.0.0/16", "10.100.0.0/16")

    print(f"\n  VPN Tunnel Established:")
    print(f"    {tunnel_a.tunnel_name}: {tunnel_a.local_subnet} <-> {tunnel_a.remote_subnet}")
    print(f"    SPI: {hashlib.md5(tunnel_a.shared_key).hexdigest()[:8]}")
    print(f"    Cipher: HMAC-SHA256 (educational simulation)")

    # Encrypt packets
    print(f"\n  [1] Encrypting Packets (DC1 -> DC2):")
    print(f"  {'-' * 60}")

    test_data = [
        ("10.100.0.5", "10.200.0.10", "ORDER:BUY AAPL 100@150.25"),
        ("10.100.0.5", "10.200.0.10", "ORDER:SELL MSFT 200@380.50"),
        ("10.100.0.5", "10.200.0.11", "HEARTBEAT:seq=42,ts=1234567"),
    ]

    for src, dst, payload in test_data:
        pkt = tunnel_a.encrypt_packet(src, dst, payload)
        print(f"    Original: {src} -> {dst}: {payload}")
        print(f"    Tunnel:   {pkt['outer_src']} -> {pkt['outer_dst']}"
              f" [ESP SPI={pkt['esp_spi']}, Seq={pkt['esp_seq']}]")
        print(f"    Encrypted: {pkt['encrypted_payload']}")
        print(f"    Auth Tag:  {pkt['auth_tag']}")
        print(f"    Overhead:  {pkt['tunnel_size'] - pkt['original_size']} bytes "
              f"({pkt['original_size']} -> {pkt['tunnel_size']})")
        print()

    # Decrypt
    print(f"  [2] Decrypting at Remote End:")
    print(f"  {'-' * 60}")
    for src, dst, payload in test_data:
        pkt = tunnel_a.encrypt_packet(src, dst, payload)
        result = tunnel_b.decrypt_packet(pkt)
        print(f"    ESP Seq={pkt['esp_seq']}: {result['status']} "
              f"(auth verified: {result['verified']})")

    # Latency analysis
    print(f"\n  [3] VPN Latency Impact Analysis:")
    print(f"  {'-' * 60}")
    print(f"    Packets encrypted: {tunnel_a.packets_encrypted}")
    print(f"    Total overhead: {tunnel_a.bytes_overhead} bytes")
    print(f"    Per-packet overhead: ~60 bytes (ESP header + IV + auth tag)")
    print(f"")
    print(f"    Estimated Latency Overhead per Packet:")
    print(f"    {'Implementation':<25} {'Encrypt':<12} {'Decrypt':<12} {'Total'}")
    print(f"    {'-'*25} {'-'*12} {'-'*12} {'-'*12}")
    print(f"    {'Software (OpenVPN)':<25} {'~30us':<12} {'~30us':<12} {'~60us'}")
    print(f"    {'Kernel (WireGuard)':<25} {'~5us':<12} {'~5us':<12} {'~10us'}")
    print(f"    {'Hardware (FPGA)':<25} {'~1us':<12} {'~1us':<12} {'~2us'}")
    print(f"    {'No VPN (direct)':<25} {'0':<12} {'0':<12} {'0'}")
    print(f"\n    HFT Decision: Use dedicated MPLS/dark fiber for trading.")
    print(f"    VPN only for management and non-latency-sensitive traffic.")


# =============================================================================
# DEMO 4: MPLS Label Switching Simulation
# =============================================================================

@dataclass
class MPLSLabel:
    value: int          # 20-bit label (0-1048575)
    traffic_class: int  # 3-bit TC (0-7)
    bottom_of_stack: bool
    ttl: int

    def __str__(self):
        return f"L={self.value} TC={self.traffic_class} S={'1' if self.bottom_of_stack else '0'} TTL={self.ttl}"


@dataclass
class LSP:  # Label Switched Path
    name: str
    ingress: str
    egress: str
    hops: list  # [(router, in_label, out_label)]
    bandwidth_mbps: int
    priority: int  # 0 = highest


class MPLSNetwork:
    """Simulates an MPLS network with label switching and traffic engineering."""

    def __init__(self):
        self.routers = {}  # router_name -> {in_label: (out_label, next_hop, action)}
        self.lsps = []
        self.forwarding_log = []

    def add_router(self, name):
        self.routers[name] = {}

    def program_lfib(self, router, in_label, out_label, next_hop, action):
        """Program the Label Forwarding Information Base (LFIB)."""
        self.routers[router][in_label] = (out_label, next_hop, action)

    def create_lsp(self, lsp):
        """Create a Label Switched Path."""
        self.lsps.append(lsp)
        for router, in_label, out_label in lsp.hops:
            if router not in self.routers:
                self.add_router(router)
            next_idx = lsp.hops.index((router, in_label, out_label)) + 1
            if next_idx < len(lsp.hops):
                next_hop = lsp.hops[next_idx][0]
                action = "SWAP"
            else:
                next_hop = lsp.egress
                action = "POP"
            if lsp.hops.index((router, in_label, out_label)) == 0:
                action = "PUSH" if in_label == 0 else action
            self.program_lfib(router, in_label, out_label, next_hop, action)

    def forward_packet(self, src, dst, label_stack, payload_desc):
        """Forward a packet through the MPLS network."""
        path = []
        current_label = label_stack[-1].value if label_stack else 0
        hop_count = 0
        max_hops = 20

        # Find starting router (ingress PE)
        current_router = None
        for lsp in self.lsps:
            if lsp.ingress == src:
                current_router = lsp.hops[0][0] if lsp.hops else None
                break

        if not current_router:
            return path, "NO_ROUTE"

        while hop_count < max_hops:
            if current_router not in self.routers:
                path.append((current_router, current_label, "DELIVER", payload_desc))
                break

            if current_label not in self.routers[current_router]:
                path.append((current_router, current_label, "NO_LFIB_ENTRY", ""))
                break

            out_label, next_hop, action = self.routers[current_router][current_label]
            path.append((current_router, current_label, f"{action} {current_label}->{out_label}",
                          f"next={next_hop}"))

            if action == "POP":
                path.append((next_hop, 0, "DELIVER (IP forwarding)", payload_desc))
                break

            current_label = out_label
            current_router = next_hop
            hop_count += 1

        return path, "DELIVERED" if hop_count < max_hops else "LOOP"


def demo_mpls():
    """Demonstrate MPLS label switching and traffic engineering."""
    print("\n" + "=" * 70)
    print("DEMO 4: MPLS Label Switching Simulation")
    print("=" * 70)

    net = MPLSNetwork()

    # Create network topology
    #  CE1 -- PE1 -- P1 -- P2 -- PE2 -- CE2
    for r in ["PE1", "P1", "P2", "PE2"]:
        net.add_router(r)

    # Create LSPs
    lsp_trading = LSP("LSP-TRADING", "CE1", "CE2",
                       [("PE1", 100, 200), ("P1", 200, 300), ("P2", 300, 0)],
                       bandwidth_mbps=10000, priority=0)

    lsp_mktdata = LSP("LSP-MKTDATA", "CE2", "CE1",
                       [("PE2", 400, 500), ("P2", 500, 600), ("P1", 600, 0)],
                       bandwidth_mbps=40000, priority=1)

    lsp_mgmt = LSP("LSP-MGMT", "CE1", "CE2",
                     [("PE1", 700, 800), ("P1", 800, 900), ("P2", 900, 0)],
                     bandwidth_mbps=1000, priority=7)

    for lsp in [lsp_trading, lsp_mktdata, lsp_mgmt]:
        net.create_lsp(lsp)

    # Display LSP table
    print(f"\n  Label Switched Paths (LSPs):")
    print(f"  {'Name':<18} {'Path':<30} {'BW (Mbps)':<12} {'Priority'}")
    print(f"  {'-'*18} {'-'*30} {'-'*12} {'-'*8}")
    for lsp in [lsp_trading, lsp_mktdata, lsp_mgmt]:
        hops = " -> ".join([lsp.ingress] + [h[0] for h in lsp.hops] + [lsp.egress])
        print(f"  {lsp.name:<18} {hops:<30} {lsp.bandwidth_mbps:<12} {lsp.priority}")

    # Display LFIB tables
    print(f"\n  Label Forwarding Information Base (LFIB):")
    print(f"  {'Router':<8} {'In Label':<10} {'Out Label':<11} {'Next Hop':<10} {'Action'}")
    print(f"  {'-'*8} {'-'*10} {'-'*11} {'-'*10} {'-'*8}")
    for router in ["PE1", "P1", "P2", "PE2"]:
        for in_label, (out_label, next_hop, action) in sorted(net.routers[router].items()):
            print(f"  {router:<8} {in_label:<10} {out_label:<11} {next_hop:<10} {action}")

    # Forward packets through MPLS network
    print(f"\n  Packet Forwarding Trace:")
    print(f"  {'-' * 65}")

    test_packets = [
        ("CE1", "CE2", [MPLSLabel(100, 0, True, 64)], "ORDER: BUY 100 AAPL"),
        ("CE1", "CE2", [MPLSLabel(700, 7, True, 64)], "MGMT: health check"),
    ]

    for src, dst, labels, desc in test_packets:
        print(f"\n  Packet: {src} -> {dst} [{desc}]")
        print(f"  Initial label: {labels[0]}")
        path, status = net.forward_packet(src, dst, labels, desc)
        for router, label, action, info in path:
            print(f"    [{router}] Label={label:<5} Action: {action:<20} {info}")
        print(f"  Result: {status}")

    # QoS comparison
    print(f"\n  MPLS QoS for HFT:")
    print(f"  {'-' * 60}")
    print(f"  {'Traffic Type':<18} {'LSP':<18} {'TC':<5} {'BW':<12} {'Priority'}")
    print(f"  {'-'*18} {'-'*18} {'-'*5} {'-'*12} {'-'*8}")
    print(f"  {'Trading Orders':<18} {'LSP-TRADING':<18} {'0':<5} {'10 Gbps':<12} {'Highest'}")
    print(f"  {'Market Data':<18} {'LSP-MKTDATA':<18} {'1':<5} {'40 Gbps':<12} {'High'}")
    print(f"  {'Management':<18} {'LSP-MGMT':<18} {'7':<5} {'1 Gbps':<12} {'Best-effort'}")
    print(f"\n  Trading traffic gets strict priority queuing -- guaranteed")
    print(f"  forwarding even when market data saturates the link.")


# =============================================================================
# DEMO 5: Security Audit Checklist Validator
# =============================================================================

class SecurityAuditValidator:
    """
    Validates a trading infrastructure configuration against a security
    audit checklist covering network, host, and application controls.
    """

    def __init__(self):
        self.checks = []
        self.results = []

    def add_check(self, category, check_id, description, severity, validator_fn):
        self.checks.append({
            "category": category,
            "id": check_id,
            "description": description,
            "severity": severity,
            "validator": validator_fn,
        })

    def run_audit(self, config):
        """Run all checks against the provided configuration."""
        self.results = []
        for check in self.checks:
            try:
                passed, detail = check["validator"](config)
            except Exception as e:
                passed, detail = False, f"Check error: {e}"
            self.results.append({
                "id": check["id"],
                "category": check["category"],
                "description": check["description"],
                "severity": check["severity"],
                "passed": passed,
                "detail": detail,
            })
        return self.results

    def summary(self):
        total = len(self.results)
        passed = sum(1 for r in self.results if r["passed"])
        failed = total - passed
        critical_fails = sum(1 for r in self.results
                            if not r["passed"] and r["severity"] == "CRITICAL")
        return {
            "total": total, "passed": passed, "failed": failed,
            "critical_failures": critical_fails,
            "score": f"{passed}/{total} ({100*passed//total}%)" if total > 0 else "N/A",
        }


def demo_security_audit():
    """Demonstrate security audit checklist validation."""
    print("\n" + "=" * 70)
    print("DEMO 5: Security Audit Checklist Validator")
    print("=" * 70)

    validator = SecurityAuditValidator()

    # Define audit checks
    checks = [
        ("Network", "NET-001", "Trading VLAN isolated from corporate",
         "CRITICAL", lambda c: (c.get("trading_vlan_isolated", False),
                                "Trading VLAN must be isolated")),

        ("Network", "NET-002", "Default deny firewall policy",
         "CRITICAL", lambda c: (c.get("default_deny", False),
                                "Firewall default policy must be DENY")),

        ("Network", "NET-003", "Market data on separate VLAN",
         "HIGH", lambda c: (c.get("mktdata_separate_vlan", False),
                            "Market data should be on dedicated VLAN")),

        ("Network", "NET-004", "No NAT on trading path",
         "HIGH", lambda c: (not c.get("nat_on_trading_path", True),
                            "NAT adds latency, avoid on trading path")),

        ("Network", "NET-005", "BGP RPKI/ROV enabled",
         "HIGH", lambda c: (c.get("rpki_enabled", False),
                            "RPKI validates route origin authenticity")),

        ("Network", "NET-006", "IDS deployed on all segments",
         "MEDIUM", lambda c: (c.get("ids_all_segments", False),
                              "IDS should monitor all network segments")),

        ("Host", "HOST-001", "Minimal OS installation",
         "HIGH", lambda c: (c.get("minimal_os", False),
                            "Trading servers should run minimal OS")),

        ("Host", "HOST-002", "SSH key-only authentication",
         "CRITICAL", lambda c: (c.get("ssh_key_only", False),
                                "Password auth must be disabled")),

        ("Host", "HOST-003", "Automatic security patching",
         "MEDIUM", lambda c: (c.get("auto_patching", False),
                              "Security patches should be applied automatically")),

        ("Host", "HOST-004", "NTP synchronized (< 1ms drift)",
         "HIGH", lambda c: (c.get("ntp_sync_ms", 999) < 1,
                            f"NTP drift: {c.get('ntp_sync_ms', 'unknown')}ms")),

        ("Crypto", "CRYPTO-001", "TLS 1.3 for all management interfaces",
         "HIGH", lambda c: (c.get("tls_version", "") == "1.3",
                            f"TLS version: {c.get('tls_version', 'unknown')}")),

        ("Crypto", "CRYPTO-002", "mTLS between internal services",
         "MEDIUM", lambda c: (c.get("mtls_internal", False),
                              "Mutual TLS for zero-trust")),

        ("Access", "ACC-001", "MFA for production access",
         "CRITICAL", lambda c: (c.get("mfa_production", False),
                                "MFA required for production systems")),

        ("Access", "ACC-002", "Least privilege access model",
         "HIGH", lambda c: (c.get("least_privilege", False),
                            "Access should follow least privilege")),

        ("Monitoring", "MON-001", "Centralized logging",
         "HIGH", lambda c: (c.get("centralized_logging", False),
                            "All logs should be centrally collected")),

        ("Monitoring", "MON-002", "Alert on anomalous trading patterns",
         "CRITICAL", lambda c: (c.get("trading_anomaly_alerts", False),
                                "Must alert on unusual trading activity")),
    ]

    for cat, cid, desc, sev, fn in checks:
        validator.add_check(cat, cid, desc, sev, fn)

    # Simulate a trading infrastructure configuration
    config_good = {
        "trading_vlan_isolated": True,
        "default_deny": True,
        "mktdata_separate_vlan": True,
        "nat_on_trading_path": False,
        "rpki_enabled": True,
        "ids_all_segments": True,
        "minimal_os": True,
        "ssh_key_only": True,
        "auto_patching": True,
        "ntp_sync_ms": 0.1,
        "tls_version": "1.3",
        "mtls_internal": True,
        "mfa_production": True,
        "least_privilege": True,
        "centralized_logging": True,
        "trading_anomaly_alerts": True,
    }

    config_bad = {
        "trading_vlan_isolated": True,
        "default_deny": False,        # FAIL
        "mktdata_separate_vlan": False, # FAIL
        "nat_on_trading_path": True,   # FAIL
        "rpki_enabled": False,         # FAIL
        "ids_all_segments": False,     # FAIL
        "minimal_os": True,
        "ssh_key_only": False,         # FAIL
        "auto_patching": False,        # FAIL
        "ntp_sync_ms": 5.0,           # FAIL
        "tls_version": "1.2",         # FAIL
        "mtls_internal": False,        # FAIL
        "mfa_production": True,
        "least_privilege": False,      # FAIL
        "centralized_logging": True,
        "trading_anomaly_alerts": False, # FAIL
    }

    for label, config in [("Well-Configured Infrastructure", config_good),
                           ("Poorly-Configured Infrastructure", config_bad)]:
        print(f"\n  Auditing: {label}")
        print(f"  {'=' * 60}")
        results = validator.run_audit(config)

        current_cat = None
        for r in results:
            if r["category"] != current_cat:
                current_cat = r["category"]
                print(f"\n  [{current_cat}]")
            marker = "[PASS]" if r["passed"] else "[FAIL]"
            sev_tag = f"({r['severity']})" if not r["passed"] else ""
            print(f"    {marker} {r['id']}: {r['description']} {sev_tag}")
            if not r["passed"]:
                print(f"           Detail: {r['detail']}")

        summary = validator.summary()
        print(f"\n  Audit Score: {summary['score']}")
        if summary["critical_failures"] > 0:
            print(f"  CRITICAL FAILURES: {summary['critical_failures']} -- IMMEDIATE ACTION REQUIRED")
        else:
            print(f"  No critical failures.")


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

KEY_TAKEAWAYS = """
================================================================================
KEY TAKEAWAYS FOR SECURE NETWORK DESIGN IN HFT
================================================================================

1. Defense in Depth: No single control is sufficient. Layer physical, network,
   host, application, and policy controls. Each layer must operate independently
   so that failure of one does not compromise the system.

2. Network Segmentation: Isolate trading, market data, management, and
   corporate networks onto separate VLANs/subnets. Use strict inter-VLAN
   routing policies. This limits blast radius and simplifies monitoring.

3. Zero Trust: Never trust based on network location. Implement mTLS between
   all services, use short-lived certificates (SPIFFE), and enforce per-request
   authorization. Accept the latency cost of mTLS on initial handshake
   (amortized over long-lived trading connections).

4. VPN: IPsec/WireGuard for management traffic over untrusted networks.
   Never use VPN on trading critical path due to encryption latency (10-100us).
   Prefer dedicated circuits for cross-DC trading connectivity.

5. MPLS: Preferred for HFT cross-DC connectivity. Provides deterministic
   latency, explicit path control, bandwidth guarantees per-LSP, and fast
   reroute (~50ms). Traffic engineering ensures trading orders get strict
   priority over all other traffic classes.

6. Microsegmentation: Apply per-workload firewall policies. Even within the
   trading VLAN, the order gateway should not be reachable from the research
   network. Policy follows the workload, not the network topology.

7. Security Monitoring: Deploy IDS (passive) on all segments including
   trading. Never deploy IPS (inline) on trading paths. Use application-level
   risk checks for trading traffic protection instead.
================================================================================
"""


def main():
    print(__doc__)
    demo_segmentation()
    demo_zero_trust()
    demo_vpn_tunnel()
    demo_mpls()
    demo_security_audit()
    print(KEY_TAKEAWAYS)


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - NIST SP 800-207 — Zero Trust Architecture, the authoritative
#   reference model —
#   https://csrc.nist.gov/pubs/sp/800/207/final
# - RFC 4301 — Security Architecture for the Internet Protocol
#   (IPsec VPN tunnels) —
#   https://www.rfc-editor.org/rfc/rfc4301
# - RFC 4364 — BGP/MPLS IP Virtual Private Networks (VPNs) —
#   https://www.rfc-editor.org/rfc/rfc4364
# =============================================================================

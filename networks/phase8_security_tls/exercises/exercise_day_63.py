"""
Exercise -- Day 63: Secure Network Design
==========================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_63.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a defense-in-depth architecture, what is the primary reason for
    deploying multiple overlapping security controls rather than relying
    on a single strong perimeter?

    A) Regulatory compliance requires a minimum of three security layers
    B) Each layer addresses different attack vectors and provides redundancy,
       so a failure or bypass of one control does not grant an attacker
       unrestricted access to the entire infrastructure
    C) Multiple layers reduce network latency by distributing inspection
       load across devices
    D) Defense in depth is only relevant for cloud deployments, not
       on-premises colocation

Q2: In a zero trust architecture applied to an HFT colocation, what
    principle governs how a trading server accesses the matching engine
    gateway?

    A) Any host inside the colocation perimeter is implicitly trusted
       and can access all internal services without authentication
    B) Access is granted based on verified identity, device posture,
       and contextual attributes for every request, regardless of
       network location -- "never trust, always verify"
    C) Zero trust only applies to user-facing applications, not
       machine-to-machine traffic
    D) A single VPN tunnel between the trading server and the exchange
       is sufficient to satisfy zero trust requirements

Q3: Why is microsegmentation particularly valuable in an HFT colocation
    environment compared to traditional VLAN-only segmentation?

    A) Microsegmentation eliminates the need for switches and routers
    B) Microsegmentation enforces per-workload policies at the host level
       (e.g., iptables or eBPF), limiting lateral movement even within
       the same VLAN, which is critical when a compromised trading host
       could otherwise reach all peers on a flat network segment
    C) Microsegmentation only works with IPv6 and is irrelevant to
       IPv4-based trading networks
    D) VLANs already provide the same granularity as microsegmentation

Q4: In an HFT colocation design, why should out-of-band (OOB) management
    traffic be carried on a physically separate network from production
    trading traffic?

    A) OOB traffic uses a different Ethernet frame format incompatible
       with trading switches
    B) Separating management traffic ensures that IPMI/BMC access,
       firmware updates, and administrative SSH sessions cannot be
       reached from compromised trading hosts, and management operations
       do not contend with latency-sensitive market data flows
    C) OOB management traffic is always unencrypted and would corrupt
       trading packets on a shared medium
    D) OOB separation is only required by the SEC, not by exchange
       colocation agreements

Q5: When designing VPN/IPsec tunnels between an HFT firm's primary
    data center and a disaster-recovery site, what is the main trade-off
    between transport mode and tunnel mode IPsec?

    A) Transport mode encrypts only the payload and preserves original
       IP headers (lower overhead, suitable for host-to-host links),
       while tunnel mode encapsulates the entire original packet in a
       new IP header (higher overhead, but supports network-to-network
       routing through gateways) -- HFT DR links typically use tunnel
       mode for subnet-level connectivity
    B) Transport mode is faster because it uses AES-128 while tunnel
       mode requires AES-256
    C) Tunnel mode does not support UDP, making it unusable for market
       data multicast replication
    D) Transport mode provides no encryption; it only authenticates
       packet headers

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: B -- Defense in depth layers security controls (firewalls, IDS/IPS,
    host-based security, network segmentation, authentication, monitoring)
    so that compromising one layer still leaves the attacker facing
    additional barriers. In an HFT environment, this means a compromised
    management interface does not automatically grant access to trading
    networks.

Q2: B -- Zero trust mandates continuous verification. Even inside the
    colocation, a trading server must authenticate (e.g., mTLS
    certificate), pass device posture checks (patched OS, approved
    firmware), and satisfy contextual rules (source VLAN, time window)
    before the policy engine permits a connection to the matching engine
    gateway.

Q3: B -- VLANs segment at the switch port level, but all hosts within
    a VLAN can freely communicate. Microsegmentation applies per-host
    or per-container firewall policies, so even if two trading servers
    share VLAN 100, a compromised host cannot laterally move to its
    neighbor. This limits blast radius in colocation environments where
    tens of servers sit on the same subnet.

Q4: B -- OOB management networks carry IPMI, iLO/iDRAC, serial console,
    and administrative SSH traffic on dedicated NICs, switches, and
    sometimes separate physical cabling. This isolation prevents a
    compromised trading application from pivoting to BMC interfaces
    (which often have weaker security) and avoids management traffic
    injecting jitter into latency-critical data paths.

Q5: A -- Transport mode IPsec adds an ESP header between the original
    IP header and payload (~20-30 bytes overhead) and is used for direct
    host-to-host encryption. Tunnel mode wraps the entire original
    packet in a new IP header plus ESP (~40-60 bytes overhead), enabling
    gateway-to-gateway VPNs where traffic from many internal hosts is
    routed through the tunnel. HFT DR replication typically uses tunnel
    mode between site border routers so that entire subnets can
    communicate across the encrypted link.
"""

import json
import time
import hashlib
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Network Zone Classifier
# ============================================================================
# Implement a network zone classifier that assigns hosts to security zones
# based on their role/function and enforces allowed communication paths
# between zones. In an HFT colocation, typical zones include:
# - TRADING: order execution engines, strategy servers
# - MARKET_DATA: feed handlers, multicast receivers
# - MANAGEMENT: OOB management, monitoring, IPMI/BMC
# - DMZ: external-facing gateways, FIX connections
# - UNTRUSTED: any host not assigned to a known zone

def define_zones() -> dict:
    """
    Define a set of security zones and their allowed communication targets.

    Return a dict mapping zone name -> dict with:
        "description": str describing the zone's purpose
        "allowed_outbound": list of zone names this zone may initiate
                            connections TO
        "sensitivity": str, one of "critical", "high", "medium", "low"

    Zones to define:
        TRADING:     can talk to MARKET_DATA and DMZ; sensitivity critical
        MARKET_DATA: can talk to TRADING; sensitivity critical
        MANAGEMENT:  can talk to TRADING, MARKET_DATA, DMZ; sensitivity high
        DMZ:         can talk to TRADING (inbound orders); sensitivity medium
        UNTRUSTED:   cannot talk to any other zone; sensitivity low
    """
    # TODO: Implement this function
    pass


def classify_host(host: dict, zone_definitions: dict) -> str:
    """
    Classify a host into a security zone based on its role.

    host is a dict with:
        "ip": str
        "hostname": str
        "role": str -- one of "trading_engine", "strategy_server",
                       "feed_handler", "market_data_receiver",
                       "management_server", "ipmi_bmc", "monitoring",
                       "fix_gateway", "external_gateway", or anything else

    Mapping:
        "trading_engine", "strategy_server"       -> "TRADING"
        "feed_handler", "market_data_receiver"    -> "MARKET_DATA"
        "management_server", "ipmi_bmc",
            "monitoring"                          -> "MANAGEMENT"
        "fix_gateway", "external_gateway"         -> "DMZ"
        anything else                             -> "UNTRUSTED"

    Return the zone name string.
    """
    # TODO: Implement this function
    pass


def check_communication_allowed(src_zone: str, dst_zone: str,
                                zone_definitions: dict) -> dict:
    """
    Check whether a communication path from src_zone to dst_zone is allowed.

    Return a dict:
        "allowed": bool
        "src_zone": str
        "dst_zone": str
        "reason": str explaining why allowed or denied
    """
    # TODO: Implement this function
    pass


def audit_host_communications(hosts: list, communications: list,
                              zone_definitions: dict) -> dict:
    """
    Audit a set of observed communications between hosts.

    hosts: list of host dicts (as described in classify_host)
    communications: list of dicts with "src_ip" and "dst_ip"

    Steps:
    1. Build ip -> host lookup, classify each host into a zone
    2. For each communication, check if src_zone -> dst_zone is allowed
    3. Collect results

    Return:
        "total": int, number of communications audited
        "allowed": int, number permitted by zone policy
        "denied": int, number that violate zone policy
        "violations": list of dicts, each with:
            "src_ip", "dst_ip", "src_zone", "dst_zone", "reason"
        "zone_summary": dict mapping zone_name -> number of hosts in that zone
    """
    # TODO: Implement this function
    pass


def test_exercise_1():
    zones = define_zones()
    assert zones is not None
    assert "TRADING" in zones
    assert "UNTRUSTED" in zones
    assert zones["TRADING"]["sensitivity"] == "critical"
    assert "MARKET_DATA" in zones["TRADING"]["allowed_outbound"]

    hosts = [
        {"ip": "10.1.1.10", "hostname": "trade-eng-01", "role": "trading_engine"},
        {"ip": "10.1.1.11", "hostname": "strat-01", "role": "strategy_server"},
        {"ip": "10.2.1.10", "hostname": "feed-01", "role": "feed_handler"},
        {"ip": "10.3.1.10", "hostname": "mgmt-01", "role": "management_server"},
        {"ip": "10.4.1.10", "hostname": "fix-gw-01", "role": "fix_gateway"},
        {"ip": "10.5.1.10", "hostname": "rogue-01", "role": "unknown_device"},
    ]

    assert classify_host(hosts[0], zones) == "TRADING"
    assert classify_host(hosts[2], zones) == "MARKET_DATA"
    assert classify_host(hosts[3], zones) == "MANAGEMENT"
    assert classify_host(hosts[4], zones) == "DMZ"
    assert classify_host(hosts[5], zones) == "UNTRUSTED"

    # Trading -> Market Data: allowed
    result = check_communication_allowed("TRADING", "MARKET_DATA", zones)
    assert result["allowed"] is True

    # Untrusted -> Trading: denied
    result = check_communication_allowed("UNTRUSTED", "TRADING", zones)
    assert result["allowed"] is False

    # Full audit
    comms = [
        {"src_ip": "10.1.1.10", "dst_ip": "10.2.1.10"},  # TRADING -> MARKET_DATA: ok
        {"src_ip": "10.5.1.10", "dst_ip": "10.1.1.10"},  # UNTRUSTED -> TRADING: bad
        {"src_ip": "10.3.1.10", "dst_ip": "10.4.1.10"},  # MANAGEMENT -> DMZ: ok
        {"src_ip": "10.4.1.10", "dst_ip": "10.3.1.10"},  # DMZ -> MANAGEMENT: bad
    ]
    audit = audit_host_communications(hosts, comms, zones)
    assert audit["total"] == 4
    assert audit["allowed"] == 2
    assert audit["denied"] == 2
    assert len(audit["violations"]) == 2
    assert audit["zone_summary"]["TRADING"] == 2

    print("[PASS] Exercise 1: Network Zone Classifier")


# ============================================================================
# Exercise 2: Defense-in-Depth Audit
# ============================================================================
# Analyze a network configuration and check which defense-in-depth security
# layers are present and which are missing. Each layer represents a category
# of control that should be deployed in a secure HFT infrastructure.

REQUIRED_LAYERS = {
    "perimeter_firewall": {
        "description": "Stateful firewall at network perimeter",
        "required_keys": ["enabled", "default_policy"],
        "check": lambda cfg: cfg.get("enabled") is True
                 and cfg.get("default_policy") == "deny",
    },
    "network_segmentation": {
        "description": "VLAN or subnet-based network segmentation",
        "required_keys": ["vlans"],
        "check": lambda cfg: isinstance(cfg.get("vlans"), list)
                 and len(cfg.get("vlans", [])) >= 2,
    },
    "host_firewall": {
        "description": "Host-based firewall (iptables/nftables) on each server",
        "required_keys": ["enabled", "default_policy"],
        "check": lambda cfg: cfg.get("enabled") is True
                 and cfg.get("default_policy") == "deny",
    },
    "ids_ips": {
        "description": "Intrusion detection/prevention system",
        "required_keys": ["enabled", "mode"],
        "check": lambda cfg: cfg.get("enabled") is True
                 and cfg.get("mode") in ("detect", "prevent"),
    },
    "encryption_in_transit": {
        "description": "TLS/IPsec for data in transit",
        "required_keys": ["tls_enabled"],
        "check": lambda cfg: cfg.get("tls_enabled") is True,
    },
    "access_control": {
        "description": "Authentication and authorization controls",
        "required_keys": ["mfa_enabled", "rbac_enabled"],
        "check": lambda cfg: cfg.get("mfa_enabled") is True
                 and cfg.get("rbac_enabled") is True,
    },
    "logging_monitoring": {
        "description": "Centralized logging and monitoring",
        "required_keys": ["siem_enabled", "log_retention_days"],
        "check": lambda cfg: cfg.get("siem_enabled") is True
                 and (cfg.get("log_retention_days", 0) >= 90),
    },
    "patch_management": {
        "description": "Regular patching and vulnerability scanning",
        "required_keys": ["auto_scan_enabled", "max_patch_age_days"],
        "check": lambda cfg: cfg.get("auto_scan_enabled") is True
                 and (cfg.get("max_patch_age_days", 999) <= 30),
    },
}


def audit_defense_in_depth(network_config: dict) -> dict:
    """
    Audit a network configuration against defense-in-depth requirements.

    network_config: dict mapping layer_name -> layer configuration dict.
        e.g., {"perimeter_firewall": {"enabled": True, "default_policy": "deny"},
               "host_firewall": {"enabled": False, "default_policy": "allow"}, ...}

    For each layer in REQUIRED_LAYERS:
        1. Check if the layer exists in network_config
        2. If it exists, check all required_keys are present
        3. If keys present, run the check function
        4. Classify each layer as:
            "pass"    -- present, all keys exist, check returns True
            "fail"    -- present but check returns False
            "missing" -- layer not in network_config at all

    Return:
        "layers": dict mapping layer_name -> {
            "status": "pass"/"fail"/"missing",
            "description": str from REQUIRED_LAYERS,
            "detail": str explaining what was found or missing
        }
        "total_layers": int (number of required layers)
        "passing": int
        "failing": int
        "missing": int
        "score_pct": float, (passing / total_layers) * 100, rounded to 1
        "grade": str -- "A" if score >= 90, "B" if >= 75, "C" if >= 60,
                        "D" if >= 40, "F" otherwise
        "critical_gaps": list of layer names that are missing or failing
    """
    # TODO: Implement this function
    pass


def recommend_improvements(audit_result: dict) -> list:
    """
    Based on an audit result, produce a prioritized list of recommendations.

    For each layer in critical_gaps, produce a dict:
        "priority": int (1 = highest), ordered by:
            missing layers first (sorted alphabetically), then
            failing layers (sorted alphabetically)
        "layer": layer name
        "status": "missing" or "fail"
        "recommendation": str describing what to do

    Recommendations by layer (use these exact strings):
        perimeter_firewall:     "Deploy stateful perimeter firewall with default-deny policy"
        network_segmentation:   "Implement VLAN segmentation with at least trading, market data, management, and OOB zones"
        host_firewall:          "Enable host-based firewalls on all servers with default-deny policy"
        ids_ips:                "Deploy IDS/IPS in at least detection mode on all network segments"
        encryption_in_transit:  "Enable TLS 1.3 for all inter-service communication"
        access_control:         "Enforce MFA and role-based access control for all administrative access"
        logging_monitoring:     "Deploy SIEM with minimum 90-day log retention"
        patch_management:       "Enable automated vulnerability scanning with 30-day patch SLA"

    Return the list of recommendation dicts.
    """
    # TODO: Implement this function
    pass


def test_exercise_2():
    # A mostly-secure config with two gaps
    config = {
        "perimeter_firewall": {"enabled": True, "default_policy": "deny"},
        "network_segmentation": {"vlans": ["trading", "market_data",
                                            "management", "oob"]},
        "host_firewall": {"enabled": True, "default_policy": "deny"},
        "ids_ips": {"enabled": False, "mode": "off"},
        "encryption_in_transit": {"tls_enabled": True},
        "access_control": {"mfa_enabled": True, "rbac_enabled": True},
        "logging_monitoring": {"siem_enabled": True, "log_retention_days": 365},
        # patch_management is entirely missing
    }

    audit = audit_defense_in_depth(config)
    assert audit is not None
    assert audit["total_layers"] == 8
    assert audit["passing"] == 6
    assert audit["failing"] == 1  # ids_ips
    assert audit["missing"] == 1  # patch_management
    assert audit["layers"]["perimeter_firewall"]["status"] == "pass"
    assert audit["layers"]["ids_ips"]["status"] == "fail"
    assert audit["layers"]["patch_management"]["status"] == "missing"
    assert "ids_ips" in audit["critical_gaps"]
    assert "patch_management" in audit["critical_gaps"]
    assert audit["grade"] == "B"  # 6/8 = 75%

    recs = recommend_improvements(audit)
    assert recs is not None
    assert len(recs) == 2
    # missing layers come first
    assert recs[0]["layer"] == "patch_management"
    assert recs[0]["status"] == "missing"
    assert recs[0]["priority"] == 1
    assert recs[1]["layer"] == "ids_ips"
    assert recs[1]["status"] == "fail"
    assert recs[1]["priority"] == 2

    # Completely bare config
    bare_audit = audit_defense_in_depth({})
    assert bare_audit["missing"] == 8
    assert bare_audit["grade"] == "F"

    print("[PASS] Exercise 2: Defense-in-Depth Audit")


# ============================================================================
# Exercise 3: Zero Trust Policy Engine
# ============================================================================
# Implement a zero trust policy engine that evaluates access requests against
# identity, device posture, and contextual attributes. Every request must be
# explicitly authorized -- no implicit trust based on network location.

class ZeroTrustPolicyEngine:
    """
    Zero trust policy engine that evaluates access requests.

    Attributes:
        policies: list of policy dicts
        decision_log: list of decision records
    """

    def __init__(self):
        """
        Initialize the engine with empty policies and decision_log lists.
        """
        # TODO: Implement this method
        pass

    def add_policy(self, policy: dict) -> None:
        """
        Add a policy to the engine.

        A policy dict has:
            "policy_id": str
            "description": str
            "effect": "allow" or "deny"
            "priority": int (lower = higher priority; evaluated in order)
            "conditions": dict with optional keys:
                "roles": list of allowed role strings
                "min_trust_score": int (0-100), device posture minimum
                "allowed_source_zones": list of zone name strings
                "required_mfa": bool
                "time_window": tuple (start_hour, end_hour) in 24h format
                "allowed_resources": list of resource name strings

        Insert the policy so that self.policies stays sorted by priority
        (ascending).
        """
        # TODO: Implement this method
        pass

    def evaluate_request(self, request: dict) -> dict:
        """
        Evaluate an access request against all policies.

        request dict has:
            "request_id": str
            "identity": str (username or service account)
            "role": str
            "device_trust_score": int (0-100)
            "source_zone": str
            "mfa_verified": bool
            "request_hour": int (0-23)
            "resource": str
            "timestamp": float

        Evaluation:
        For each policy (in priority order), check all conditions:
            - "roles": request["role"] must be in the list
            - "min_trust_score": request["device_trust_score"] >= value
            - "allowed_source_zones": request["source_zone"] in list
            - "required_mfa": if True, request["mfa_verified"] must be True
            - "time_window": request["request_hour"] must be >= start
                             and < end
            - "allowed_resources": request["resource"] must be in list

        A condition key that is absent from the policy means "no restriction"
        on that attribute (always passes).

        First fully-matching policy wins. Apply its effect.
        If no policy matches, default to "deny".

        Record the decision in self.decision_log and return:
            "request_id": str
            "decision": "allow" or "deny"
            "matched_policy": policy_id or None
            "reason": description from matched policy or "no matching policy -- default deny"
            "identity": str
            "resource": str
            "timestamp": float
        """
        # TODO: Implement this method
        pass

    def get_decision_log(self, identity: str = None) -> list:
        """
        Return the decision log, optionally filtered to a specific identity.

        If identity is None, return all decisions.
        Otherwise return only decisions where decision["identity"] == identity.
        """
        # TODO: Implement this method
        pass

    def get_stats(self) -> dict:
        """
        Return aggregate stats from the decision log.

        Return:
            "total_requests": int
            "allowed": int
            "denied": int
            "deny_rate_pct": float, rounded to 1 decimal
            "by_resource": dict mapping resource -> {"allowed": int, "denied": int}
        """
        # TODO: Implement this method
        pass


def test_exercise_3():
    engine = ZeroTrustPolicyEngine()
    assert engine is not None

    # High-priority: allow trading engines during market hours with high trust
    engine.add_policy({
        "policy_id": "P1",
        "description": "Allow trading access during market hours",
        "effect": "allow",
        "priority": 10,
        "conditions": {
            "roles": ["trading_engine", "strategy_server"],
            "min_trust_score": 80,
            "allowed_source_zones": ["TRADING"],
            "time_window": (6, 18),
            "allowed_resources": ["matching_engine", "market_data_feed"],
        },
    })

    # Medium priority: allow management access with MFA
    engine.add_policy({
        "policy_id": "P2",
        "description": "Allow management access with MFA",
        "effect": "allow",
        "priority": 20,
        "conditions": {
            "roles": ["admin", "sre"],
            "required_mfa": True,
            "allowed_resources": ["management_console", "monitoring"],
        },
    })

    # Low priority: explicit deny for untrusted zones
    engine.add_policy({
        "policy_id": "P3",
        "description": "Deny all from untrusted zones",
        "effect": "deny",
        "priority": 100,
        "conditions": {
            "allowed_source_zones": ["UNTRUSTED"],
        },
    })

    ts = time.time()

    # Request 1: Trading engine during market hours, high trust -- allow
    r1 = engine.evaluate_request({
        "request_id": "REQ001",
        "identity": "trade-eng-01",
        "role": "trading_engine",
        "device_trust_score": 95,
        "source_zone": "TRADING",
        "mfa_verified": False,
        "request_hour": 10,
        "resource": "matching_engine",
        "timestamp": ts,
    })
    assert r1["decision"] == "allow"
    assert r1["matched_policy"] == "P1"

    # Request 2: Trading engine with low trust -- denied (no match, default deny)
    r2 = engine.evaluate_request({
        "request_id": "REQ002",
        "identity": "trade-eng-02",
        "role": "trading_engine",
        "device_trust_score": 50,
        "source_zone": "TRADING",
        "mfa_verified": False,
        "request_hour": 10,
        "resource": "matching_engine",
        "timestamp": ts,
    })
    assert r2["decision"] == "deny"

    # Request 3: Admin with MFA accessing management console -- allow
    r3 = engine.evaluate_request({
        "request_id": "REQ003",
        "identity": "admin-alice",
        "role": "admin",
        "device_trust_score": 70,
        "source_zone": "MANAGEMENT",
        "mfa_verified": True,
        "request_hour": 14,
        "resource": "management_console",
        "timestamp": ts,
    })
    assert r3["decision"] == "allow"
    assert r3["matched_policy"] == "P2"

    # Request 4: Admin WITHOUT MFA -- denied
    r4 = engine.evaluate_request({
        "request_id": "REQ004",
        "identity": "admin-bob",
        "role": "admin",
        "device_trust_score": 70,
        "source_zone": "MANAGEMENT",
        "mfa_verified": False,
        "request_hour": 14,
        "resource": "management_console",
        "timestamp": ts,
    })
    assert r4["decision"] == "deny"

    # Request 5: Request from untrusted zone -- explicit deny by P3
    r5 = engine.evaluate_request({
        "request_id": "REQ005",
        "identity": "rogue-host",
        "role": "unknown",
        "device_trust_score": 10,
        "source_zone": "UNTRUSTED",
        "mfa_verified": False,
        "request_hour": 10,
        "resource": "matching_engine",
        "timestamp": ts,
    })
    assert r5["decision"] == "deny"
    assert r5["matched_policy"] == "P3"

    # Decision log
    log = engine.get_decision_log()
    assert len(log) == 5

    filtered = engine.get_decision_log(identity="admin-alice")
    assert len(filtered) == 1
    assert filtered[0]["request_id"] == "REQ003"

    stats = engine.get_stats()
    assert stats["total_requests"] == 5
    assert stats["allowed"] == 2
    assert stats["denied"] == 3

    print("[PASS] Exercise 3: Zero Trust Policy Engine")


# ============================================================================
# Exercise 4: VLAN Segmentation Planner
# ============================================================================
# Design a VLAN layout for an HFT colocation with proper segmentation of
# trading, market data, management, and out-of-band networks. Validate
# the design against best-practice rules and compute subnet allocations.

def plan_vlan_layout(requirements: dict) -> dict:
    """
    Generate a VLAN segmentation plan for an HFT colocation.

    requirements dict has:
        "total_hosts": int, total number of servers
        "host_breakdown": dict mapping role -> count, e.g.:
            {"trading": 20, "market_data": 10, "management": 5, "oob": 5}
        "base_network": str, e.g. "10.100.0.0/16"

    Design rules:
        1. Create one VLAN per role in host_breakdown
        2. Assign VLAN IDs starting at 100, incrementing by 10 for each role
           (alphabetical order of role names)
        3. Subnet each VLAN: from the base network, allocate /24 subnets
           sequentially (first role gets .0.0/24, second gets .1.0/24, etc.)
           Use the base network's first two octets.
        4. For each VLAN, compute:
            - "usable_hosts": 254 (for a /24)
            - "utilization_pct": (host_count / 254) * 100, rounded to 1

    Return:
        "vlans": list of dicts, each with:
            "vlan_id": int
            "name": str (the role name, uppercased)
            "subnet": str (CIDR notation)
            "gateway": str (first usable IP, .1)
            "host_count": int
            "usable_hosts": 254
            "utilization_pct": float
        "total_vlans": int
        "total_hosts_planned": int (sum of all host_count)
        "base_network": str (from input)
    """
    # TODO: Implement this function
    pass


def validate_vlan_design(vlan_plan: dict) -> dict:
    """
    Validate a VLAN plan against HFT colocation best practices.

    Rules to check (each produces a "pass" or "fail" entry):
        1. "has_trading_vlan": at least one VLAN named "TRADING"
        2. "has_market_data_vlan": at least one VLAN named "MARKET_DATA"
        3. "has_management_vlan": at least one VLAN named "MANAGEMENT"
        4. "has_oob_vlan": at least one VLAN named "OOB"
        5. "no_oversubscribed_vlans": all VLANs have utilization_pct <= 80
        6. "minimum_segmentation": total_vlans >= 4
        7. "unique_vlan_ids": all vlan_id values are unique
        8. "unique_subnets": all subnet values are unique

    Return:
        "checks": dict mapping check_name -> {
            "status": "pass" or "fail",
            "detail": str
        }
        "total_checks": int
        "passed": int
        "failed": int
        "compliant": bool (True if all checks pass)
    """
    # TODO: Implement this function
    pass


def generate_acl_matrix(vlan_plan: dict) -> dict:
    """
    Generate an inter-VLAN ACL matrix showing allowed/denied traffic flows.

    Default HFT colocation rules:
        - TRADING -> MARKET_DATA: allow (subscribe to feeds)
        - TRADING -> MANAGEMENT: deny (no lateral movement)
        - TRADING -> OOB: deny
        - MARKET_DATA -> TRADING: allow (deliver data)
        - MARKET_DATA -> MANAGEMENT: deny
        - MARKET_DATA -> OOB: deny
        - MANAGEMENT -> TRADING: allow (monitoring/admin)
        - MANAGEMENT -> MARKET_DATA: allow (monitoring/admin)
        - MANAGEMENT -> OOB: allow (manage BMCs)
        - OOB -> TRADING: deny
        - OOB -> MARKET_DATA: deny
        - OOB -> MANAGEMENT: allow (BMC alerts to mgmt)
        - Same-zone traffic: allow (e.g., TRADING -> TRADING)
        - Any zone -> UNTRUSTED or unknown zone: deny
        - UNTRUSTED -> any zone: deny

    Return:
        "matrix": dict of dict -- matrix[src_vlan_name][dst_vlan_name] = "allow"/"deny"
            (include only VLANs present in the plan)
        "total_rules": int (number of src->dst pairs)
        "allow_count": int
        "deny_count": int
    """
    # TODO: Implement this function
    pass


def test_exercise_4():
    requirements = {
        "total_hosts": 40,
        "host_breakdown": {
            "trading": 20,
            "market_data": 10,
            "management": 5,
            "oob": 5,
        },
        "base_network": "10.100.0.0/16",
    }

    plan = plan_vlan_layout(requirements)
    assert plan is not None
    assert plan["total_vlans"] == 4
    assert plan["total_hosts_planned"] == 40

    # Check VLAN IDs are sequential starting at 100 by 10
    vlan_ids = [v["vlan_id"] for v in plan["vlans"]]
    assert vlan_ids == [100, 110, 120, 130]

    # Check names are uppercased and alphabetically ordered
    vlan_names = [v["name"] for v in plan["vlans"]]
    assert vlan_names == ["MANAGEMENT", "MARKET_DATA", "OOB", "TRADING"]

    # Check subnets are sequential /24s
    subnets = [v["subnet"] for v in plan["vlans"]]
    assert subnets[0] == "10.100.0.0/24"
    assert subnets[1] == "10.100.1.0/24"

    # Gateways
    gateways = [v["gateway"] for v in plan["vlans"]]
    assert gateways[0] == "10.100.0.1"

    # Validation
    validation = validate_vlan_design(plan)
    assert validation is not None
    assert validation["compliant"] is True
    assert validation["passed"] == validation["total_checks"]

    # ACL matrix
    acl = generate_acl_matrix(plan)
    assert acl is not None
    assert acl["matrix"]["TRADING"]["MARKET_DATA"] == "allow"
    assert acl["matrix"]["TRADING"]["MANAGEMENT"] == "deny"
    assert acl["matrix"]["MANAGEMENT"]["TRADING"] == "allow"
    assert acl["matrix"]["OOB"]["TRADING"] == "deny"
    assert acl["matrix"]["MANAGEMENT"]["OOB"] == "allow"
    assert acl["matrix"]["TRADING"]["TRADING"] == "allow"
    assert acl["total_rules"] == 16  # 4x4 matrix
    assert acl["allow_count"] + acl["deny_count"] == acl["total_rules"]

    # Test with oversubscribed VLAN
    bad_req = {
        "total_hosts": 260,
        "host_breakdown": {"trading": 210, "management": 50},
        "base_network": "10.200.0.0/16",
    }
    bad_plan = plan_vlan_layout(bad_req)
    bad_val = validate_vlan_design(bad_plan)
    assert bad_val["checks"]["no_oversubscribed_vlans"]["status"] == "fail"
    assert bad_val["checks"]["has_market_data_vlan"]["status"] == "fail"
    assert bad_val["checks"]["has_oob_vlan"]["status"] == "fail"
    assert bad_val["compliant"] is False

    print("[PASS] Exercise 4: VLAN Segmentation Planner")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _solution_define_zones() -> dict:
    return {
        "TRADING": {
            "description": "Order execution engines and strategy servers",
            "allowed_outbound": ["MARKET_DATA", "DMZ"],
            "sensitivity": "critical",
        },
        "MARKET_DATA": {
            "description": "Feed handlers and multicast receivers",
            "allowed_outbound": ["TRADING"],
            "sensitivity": "critical",
        },
        "MANAGEMENT": {
            "description": "OOB management, monitoring, IPMI/BMC access",
            "allowed_outbound": ["TRADING", "MARKET_DATA", "DMZ"],
            "sensitivity": "high",
        },
        "DMZ": {
            "description": "External-facing gateways and FIX connections",
            "allowed_outbound": ["TRADING"],
            "sensitivity": "medium",
        },
        "UNTRUSTED": {
            "description": "Unrecognized hosts with no authorized access",
            "allowed_outbound": [],
            "sensitivity": "low",
        },
    }


def _solution_classify_host(host: dict, zone_definitions: dict) -> str:
    role_to_zone = {
        "trading_engine": "TRADING",
        "strategy_server": "TRADING",
        "feed_handler": "MARKET_DATA",
        "market_data_receiver": "MARKET_DATA",
        "management_server": "MANAGEMENT",
        "ipmi_bmc": "MANAGEMENT",
        "monitoring": "MANAGEMENT",
        "fix_gateway": "DMZ",
        "external_gateway": "DMZ",
    }
    return role_to_zone.get(host["role"], "UNTRUSTED")


def _solution_check_communication_allowed(src_zone: str, dst_zone: str,
                                          zone_definitions: dict) -> dict:
    if src_zone == dst_zone:
        return {
            "allowed": True,
            "src_zone": src_zone,
            "dst_zone": dst_zone,
            "reason": f"Intra-zone communication within {src_zone}",
        }

    if src_zone not in zone_definitions:
        return {
            "allowed": False,
            "src_zone": src_zone,
            "dst_zone": dst_zone,
            "reason": f"Source zone '{src_zone}' is not defined",
        }

    zone = zone_definitions[src_zone]
    if dst_zone in zone["allowed_outbound"]:
        return {
            "allowed": True,
            "src_zone": src_zone,
            "dst_zone": dst_zone,
            "reason": f"{src_zone} is permitted to communicate with {dst_zone}",
        }

    return {
        "allowed": False,
        "src_zone": src_zone,
        "dst_zone": dst_zone,
        "reason": f"{src_zone} is not permitted to communicate with {dst_zone}",
    }


def _solution_audit_host_communications(hosts: list, communications: list,
                                        zone_definitions: dict) -> dict:
    ip_to_host = {h["ip"]: h for h in hosts}

    zone_summary = defaultdict(int)
    for h in hosts:
        zone = _solution_classify_host(h, zone_definitions)
        zone_summary[zone] += 1

    allowed_count = 0
    denied_count = 0
    violations = []

    for comm in communications:
        src_host = ip_to_host.get(comm["src_ip"])
        dst_host = ip_to_host.get(comm["dst_ip"])

        src_zone = _solution_classify_host(src_host, zone_definitions) if src_host else "UNTRUSTED"
        dst_zone = _solution_classify_host(dst_host, zone_definitions) if dst_host else "UNTRUSTED"

        result = _solution_check_communication_allowed(src_zone, dst_zone,
                                                       zone_definitions)
        if result["allowed"]:
            allowed_count += 1
        else:
            denied_count += 1
            violations.append({
                "src_ip": comm["src_ip"],
                "dst_ip": comm["dst_ip"],
                "src_zone": src_zone,
                "dst_zone": dst_zone,
                "reason": result["reason"],
            })

    return {
        "total": len(communications),
        "allowed": allowed_count,
        "denied": denied_count,
        "violations": violations,
        "zone_summary": dict(zone_summary),
    }


def _solution_audit_defense_in_depth(network_config: dict) -> dict:
    layers = {}
    passing = 0
    failing = 0
    missing = 0
    critical_gaps = []

    for layer_name, layer_def in REQUIRED_LAYERS.items():
        if layer_name not in network_config:
            layers[layer_name] = {
                "status": "missing",
                "description": layer_def["description"],
                "detail": f"Layer '{layer_name}' is not configured",
            }
            missing += 1
            critical_gaps.append(layer_name)
        else:
            cfg = network_config[layer_name]
            try:
                if layer_def["check"](cfg):
                    layers[layer_name] = {
                        "status": "pass",
                        "description": layer_def["description"],
                        "detail": f"Layer '{layer_name}' meets requirements",
                    }
                    passing += 1
                else:
                    layers[layer_name] = {
                        "status": "fail",
                        "description": layer_def["description"],
                        "detail": f"Layer '{layer_name}' is configured but does not meet requirements",
                    }
                    failing += 1
                    critical_gaps.append(layer_name)
            except Exception:
                layers[layer_name] = {
                    "status": "fail",
                    "description": layer_def["description"],
                    "detail": f"Layer '{layer_name}' configuration is invalid",
                }
                failing += 1
                critical_gaps.append(layer_name)

    total = len(REQUIRED_LAYERS)
    score = round((passing / total) * 100, 1) if total > 0 else 0.0

    if score >= 90:
        grade = "A"
    elif score >= 75:
        grade = "B"
    elif score >= 60:
        grade = "C"
    elif score >= 40:
        grade = "D"
    else:
        grade = "F"

    return {
        "layers": layers,
        "total_layers": total,
        "passing": passing,
        "failing": failing,
        "missing": missing,
        "score_pct": score,
        "grade": grade,
        "critical_gaps": critical_gaps,
    }


_RECOMMENDATION_TEXT = {
    "perimeter_firewall": "Deploy stateful perimeter firewall with default-deny policy",
    "network_segmentation": "Implement VLAN segmentation with at least trading, market data, management, and OOB zones",
    "host_firewall": "Enable host-based firewalls on all servers with default-deny policy",
    "ids_ips": "Deploy IDS/IPS in at least detection mode on all network segments",
    "encryption_in_transit": "Enable TLS 1.3 for all inter-service communication",
    "access_control": "Enforce MFA and role-based access control for all administrative access",
    "logging_monitoring": "Deploy SIEM with minimum 90-day log retention",
    "patch_management": "Enable automated vulnerability scanning with 30-day patch SLA",
}


def _solution_recommend_improvements(audit_result: dict) -> list:
    critical_gaps = audit_result["critical_gaps"]
    layers_info = audit_result["layers"]

    missing_layers = sorted([g for g in critical_gaps
                             if layers_info[g]["status"] == "missing"])
    failing_layers = sorted([g for g in critical_gaps
                             if layers_info[g]["status"] == "fail"])

    recommendations = []
    priority = 1

    for layer in missing_layers:
        recommendations.append({
            "priority": priority,
            "layer": layer,
            "status": "missing",
            "recommendation": _RECOMMENDATION_TEXT.get(layer, f"Configure {layer}"),
        })
        priority += 1

    for layer in failing_layers:
        recommendations.append({
            "priority": priority,
            "layer": layer,
            "status": "fail",
            "recommendation": _RECOMMENDATION_TEXT.get(layer, f"Fix {layer} configuration"),
        })
        priority += 1

    return recommendations


class _SolutionZeroTrustPolicyEngine:
    def __init__(self):
        self.policies = []
        self.decision_log = []

    def add_policy(self, policy: dict) -> None:
        self.policies.append(policy)
        self.policies.sort(key=lambda p: p["priority"])

    def evaluate_request(self, request: dict) -> dict:
        for policy in self.policies:
            conditions = policy.get("conditions", {})

            if "roles" in conditions:
                if request["role"] not in conditions["roles"]:
                    continue

            if "min_trust_score" in conditions:
                if request["device_trust_score"] < conditions["min_trust_score"]:
                    continue

            if "allowed_source_zones" in conditions:
                if request["source_zone"] not in conditions["allowed_source_zones"]:
                    continue

            if "required_mfa" in conditions:
                if conditions["required_mfa"] and not request["mfa_verified"]:
                    continue

            if "time_window" in conditions:
                start, end = conditions["time_window"]
                if not (start <= request["request_hour"] < end):
                    continue

            if "allowed_resources" in conditions:
                if request["resource"] not in conditions["allowed_resources"]:
                    continue

            # All conditions matched
            decision = {
                "request_id": request["request_id"],
                "decision": policy["effect"],
                "matched_policy": policy["policy_id"],
                "reason": policy["description"],
                "identity": request["identity"],
                "resource": request["resource"],
                "timestamp": request["timestamp"],
            }
            self.decision_log.append(decision)
            return decision

        # No policy matched -- default deny
        decision = {
            "request_id": request["request_id"],
            "decision": "deny",
            "matched_policy": None,
            "reason": "no matching policy -- default deny",
            "identity": request["identity"],
            "resource": request["resource"],
            "timestamp": request["timestamp"],
        }
        self.decision_log.append(decision)
        return decision

    def get_decision_log(self, identity: str = None) -> list:
        if identity is None:
            return list(self.decision_log)
        return [d for d in self.decision_log if d["identity"] == identity]

    def get_stats(self) -> dict:
        total = len(self.decision_log)
        allowed = sum(1 for d in self.decision_log if d["decision"] == "allow")
        denied = total - allowed

        by_resource = defaultdict(lambda: {"allowed": 0, "denied": 0})
        for d in self.decision_log:
            if d["decision"] == "allow":
                by_resource[d["resource"]]["allowed"] += 1
            else:
                by_resource[d["resource"]]["denied"] += 1

        return {
            "total_requests": total,
            "allowed": allowed,
            "denied": denied,
            "deny_rate_pct": round((denied / total) * 100, 1) if total > 0 else 0.0,
            "by_resource": dict(by_resource),
        }


def _solution_plan_vlan_layout(requirements: dict) -> dict:
    breakdown = requirements["host_breakdown"]
    base = requirements["base_network"]
    # Extract first two octets from base_network
    base_parts = base.split("/")[0].split(".")
    octet1, octet2 = base_parts[0], base_parts[1]

    sorted_roles = sorted(breakdown.keys())

    vlans = []
    vlan_id = 100
    subnet_idx = 0

    for role in sorted_roles:
        host_count = breakdown[role]
        subnet = f"{octet1}.{octet2}.{subnet_idx}.0/24"
        gateway = f"{octet1}.{octet2}.{subnet_idx}.1"
        utilization = round((host_count / 254) * 100, 1)

        vlans.append({
            "vlan_id": vlan_id,
            "name": role.upper(),
            "subnet": subnet,
            "gateway": gateway,
            "host_count": host_count,
            "usable_hosts": 254,
            "utilization_pct": utilization,
        })

        vlan_id += 10
        subnet_idx += 1

    return {
        "vlans": vlans,
        "total_vlans": len(vlans),
        "total_hosts_planned": sum(breakdown.values()),
        "base_network": base,
    }


def _solution_validate_vlan_design(vlan_plan: dict) -> dict:
    vlans = vlan_plan["vlans"]
    vlan_names = {v["name"] for v in vlans}
    vlan_ids = [v["vlan_id"] for v in vlans]
    subnets = [v["subnet"] for v in vlans]

    checks = {}

    # 1. has_trading_vlan
    checks["has_trading_vlan"] = {
        "status": "pass" if "TRADING" in vlan_names else "fail",
        "detail": "TRADING VLAN present" if "TRADING" in vlan_names
                  else "TRADING VLAN is missing",
    }

    # 2. has_market_data_vlan
    checks["has_market_data_vlan"] = {
        "status": "pass" if "MARKET_DATA" in vlan_names else "fail",
        "detail": "MARKET_DATA VLAN present" if "MARKET_DATA" in vlan_names
                  else "MARKET_DATA VLAN is missing",
    }

    # 3. has_management_vlan
    checks["has_management_vlan"] = {
        "status": "pass" if "MANAGEMENT" in vlan_names else "fail",
        "detail": "MANAGEMENT VLAN present" if "MANAGEMENT" in vlan_names
                  else "MANAGEMENT VLAN is missing",
    }

    # 4. has_oob_vlan
    checks["has_oob_vlan"] = {
        "status": "pass" if "OOB" in vlan_names else "fail",
        "detail": "OOB VLAN present" if "OOB" in vlan_names
                  else "OOB VLAN is missing",
    }

    # 5. no_oversubscribed_vlans
    oversubscribed = [v["name"] for v in vlans if v["utilization_pct"] > 80]
    checks["no_oversubscribed_vlans"] = {
        "status": "pass" if not oversubscribed else "fail",
        "detail": "All VLANs within capacity" if not oversubscribed
                  else f"Oversubscribed VLANs: {', '.join(oversubscribed)}",
    }

    # 6. minimum_segmentation
    checks["minimum_segmentation"] = {
        "status": "pass" if vlan_plan["total_vlans"] >= 4 else "fail",
        "detail": f"{vlan_plan['total_vlans']} VLANs configured"
                  if vlan_plan["total_vlans"] >= 4
                  else f"Only {vlan_plan['total_vlans']} VLANs; minimum 4 required",
    }

    # 7. unique_vlan_ids
    unique_ids = len(set(vlan_ids)) == len(vlan_ids)
    checks["unique_vlan_ids"] = {
        "status": "pass" if unique_ids else "fail",
        "detail": "All VLAN IDs are unique" if unique_ids
                  else "Duplicate VLAN IDs detected",
    }

    # 8. unique_subnets
    unique_subs = len(set(subnets)) == len(subnets)
    checks["unique_subnets"] = {
        "status": "pass" if unique_subs else "fail",
        "detail": "All subnets are unique" if unique_subs
                  else "Duplicate subnets detected",
    }

    passed = sum(1 for c in checks.values() if c["status"] == "pass")
    failed = len(checks) - passed

    return {
        "checks": checks,
        "total_checks": len(checks),
        "passed": passed,
        "failed": failed,
        "compliant": failed == 0,
    }


# Inter-VLAN ACL rules for HFT colocation
_ACL_RULES = {
    ("TRADING", "MARKET_DATA"): "allow",
    ("TRADING", "MANAGEMENT"): "deny",
    ("TRADING", "OOB"): "deny",
    ("MARKET_DATA", "TRADING"): "allow",
    ("MARKET_DATA", "MANAGEMENT"): "deny",
    ("MARKET_DATA", "OOB"): "deny",
    ("MANAGEMENT", "TRADING"): "allow",
    ("MANAGEMENT", "MARKET_DATA"): "allow",
    ("MANAGEMENT", "OOB"): "allow",
    ("OOB", "TRADING"): "deny",
    ("OOB", "MARKET_DATA"): "deny",
    ("OOB", "MANAGEMENT"): "allow",
}


def _solution_generate_acl_matrix(vlan_plan: dict) -> dict:
    vlan_names = [v["name"] for v in vlan_plan["vlans"]]

    matrix = {}
    allow_count = 0
    deny_count = 0

    for src in vlan_names:
        matrix[src] = {}
        for dst in vlan_names:
            if src == dst:
                matrix[src][dst] = "allow"
                allow_count += 1
            else:
                action = _ACL_RULES.get((src, dst), "deny")
                matrix[src][dst] = action
                if action == "allow":
                    allow_count += 1
                else:
                    deny_count += 1

    total = allow_count + deny_count
    return {
        "matrix": matrix,
        "total_rules": total,
        "allow_count": allow_count,
        "deny_count": deny_count,
    }


# ============================================================================
# Main -- run all tests
# ============================================================================

if __name__ == "__main__":
    # Swap in solutions so tests pass out of the box when run as a demo.
    # Students should implement the TODO functions above and remove this block.
    define_zones = _solution_define_zones
    classify_host = _solution_classify_host
    check_communication_allowed = _solution_check_communication_allowed
    audit_host_communications = _solution_audit_host_communications
    audit_defense_in_depth = _solution_audit_defense_in_depth
    recommend_improvements = _solution_recommend_improvements
    ZeroTrustPolicyEngine = _SolutionZeroTrustPolicyEngine
    plan_vlan_layout = _solution_plan_vlan_layout
    validate_vlan_design = _solution_validate_vlan_design
    generate_acl_matrix = _solution_generate_acl_matrix

    print("=" * 60)
    print("  Day 63: Secure Network Design")
    print("=" * 60)
    print()

    test_exercise_1()
    test_exercise_2()
    test_exercise_3()
    test_exercise_4()

    print()
    print("All exercises passed.")

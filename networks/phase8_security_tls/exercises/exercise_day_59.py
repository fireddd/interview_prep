"""
Exercise Day 59: Certificate Management
========================================

Computer Networks for HFT -- Phase 8 Security & TLS

Quiz Questions:

    1. In a typical PKI hierarchy, why are intermediate CAs used instead
       of signing end-entity certificates directly with the root CA?
       (a) Intermediate CAs produce smaller certificates
       (b) The root CA private key can remain offline and air-gapped,
           limiting exposure; if an intermediate is compromised, only it
           needs to be revoked rather than the entire root
       (c) Intermediate CAs are faster at signing because they use
           shorter keys
       (d) Root CAs cannot sign end-entity certificates per the X.509
           standard

    2. A trading firm's TLS connection to an exchange fails certificate
       verification. Which of the following is NOT a standard step in
       X.509 chain validation?
       (a) Verifying the cryptographic signature on each certificate
           using the issuer's public key
       (b) Checking that each certificate's validity period includes
           the current time
       (c) Confirming that the hostname matches the Subject or SAN field
           of the leaf certificate
       (d) Verifying that the certificate's serial number is a prime
           number

    3. What advantage does OCSP Stapling have over traditional CRL-based
       revocation checking for latency-sensitive HFT applications?
       (a) OCSP Stapling uses longer certificate chains for better security
       (b) The server pre-fetches and caches the OCSP response, including
           it in the TLS handshake, so the client avoids an extra round
           trip to the CA's OCSP responder
       (c) OCSP Stapling eliminates the need for certificate signatures
       (d) CRLs are encrypted while OCSP responses are not

    4. Why do HFT firms typically prefer ECDSA certificates over RSA for
       exchange-facing TLS connections?
       (a) ECDSA certificates are free while RSA certificates are not
       (b) ECDSA signatures are smaller and faster to generate and verify
           (e.g., P-256 signature ~64 bytes vs RSA-2048 ~256 bytes),
           reducing handshake latency
       (c) RSA is no longer supported in TLS 1.3
       (d) ECDSA certificates never expire

    5. What is certificate pinning, and what risk does it mitigate?
       (a) Pinning stores the certificate password on the client for
           faster authentication
       (b) The client remembers (pins) the expected certificate or public
           key hash, so even if a rogue CA issues a fraudulent certificate
           for the same domain, the client will reject it
       (c) Pinning locks the certificate to a single IP address
       (d) Pinning disables certificate chain validation for performance

    Answers: 1-b, 2-d, 3-b, 4-b, 5-b
"""

import hashlib
import time
import struct
import os
import json


# -- Helpers ------------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _current_timestamp() -> float:
    return time.time()


# =============================================================================
# Exercise 1: X.509 Certificate Builder (Simplified)
# =============================================================================

def exercise_1_build_certificate(
    subject: str,
    issuer: str,
    serial_number: int,
    not_before: float,
    not_after: float,
    public_key_hex: str,
    san_list: list,
    key_usage: list,
    is_ca: bool = False,
) -> dict:
    """Build a simplified X.509v3 certificate structure.

    Args:
        subject: subject common name (e.g., "trading.firm.com")
        issuer: issuer common name (e.g., "Intermediate CA 1")
        serial_number: unique certificate serial number
        not_before: validity start as Unix timestamp
        not_after: validity end as Unix timestamp
        public_key_hex: hex-encoded public key bytes
        san_list: list of Subject Alternative Names (e.g., ["trading.firm.com", "*.firm.com"])
        key_usage: list of usage strings (e.g., ["digitalSignature", "keyEncipherment"])
        is_ca: whether this is a CA certificate

    Returns a dict with keys:
        "version": 3
        "serial_number": int
        "subject": {"CN": subject}
        "issuer": {"CN": issuer}
        "validity": {"not_before": float, "not_after": float}
        "public_key": public_key_hex
        "extensions": {
            "subject_alt_names": san_list,
            "key_usage": key_usage,
            "basic_constraints": {"is_ca": bool, "path_length": 0 if CA else None},
        }
        "signature_algorithm": "ecdsa-with-SHA256" if len(public_key_hex) <= 128 else "sha256WithRSAEncryption"
        "fingerprint": SHA-256 hex digest of (subject + issuer + str(serial_number))
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 2: Certificate Chain Validator
# =============================================================================

def exercise_2_validate_chain(
    chain: list,
    trusted_roots: list,
    target_hostname: str,
    current_time: float,
) -> dict:
    """Validate a certificate chain from leaf to root.

    Args:
        chain: list of certificate dicts (index 0 = leaf, last = closest to root).
               Each cert has the structure from exercise_1 plus a "signed_by_fingerprint"
               field that must match the issuer cert's "fingerprint".
        trusted_roots: list of root CA certificate dicts (self-signed).
        target_hostname: the hostname to match against leaf cert's CN or SANs.
        current_time: Unix timestamp for validity checking.

    Validation steps (in order):
        1. Chain must not be empty
        2. Leaf cert hostname must match target_hostname (check CN and SANs;
           support wildcard matching where "*.example.com" matches "sub.example.com"
           but not "example.com" or "a.b.example.com")
        3. Every cert in the chain must be within its validity period
        4. Each cert's "signed_by_fingerprint" must match the next cert's "fingerprint"
        5. The last cert's "signed_by_fingerprint" must match a trusted root's fingerprint
        6. Any intermediate cert must have is_ca=True in basic_constraints

    Returns dict with:
        "valid": bool
        "error": str or None (first error encountered)
        "chain_length": int (number of certs in chain)
        "root_matched": str or None (CN of the matched root CA)
        "checks_passed": list of str (names of checks that passed)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 3: Revocation Checker
# =============================================================================

def exercise_3_check_revocation(
    cert_serial: int,
    method: str,
    revocation_data: dict,
) -> dict:
    """Check if a certificate has been revoked.

    Args:
        cert_serial: the certificate's serial number
        method: "crl", "ocsp", or "ocsp_stapling"
        revocation_data: dict containing method-specific data:
            For "crl": {"revoked_serials": list of int, "last_update": float, "next_update": float}
            For "ocsp": {"responses": dict mapping serial (int) to {"status": str, "this_update": float, "next_update": float}}
            For "ocsp_stapling": {"stapled_response": {"serial": int, "status": str, "this_update": float, "next_update": float} or None}

    Returns dict with:
        "method": str
        "serial": int
        "revoked": bool
        "status": "good" | "revoked" | "unknown"
        "freshness": "fresh" | "stale" | "unavailable"
        "detail": str (human-readable explanation)
        "latency_impact": str (description of latency impact for HFT context)
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 4: Certificate Pinning Validator
# =============================================================================

def exercise_4_check_pin(
    cert_chain: list,
    pin_set: dict,
) -> dict:
    """Validate certificate chain against pinned values.

    Args:
        cert_chain: list of cert dicts (index 0 = leaf), each with
            "fingerprint" and "public_key" fields.
        pin_set: dict with:
            "pins": list of dicts, each with:
                "type": "leaf" | "intermediate" | "spki"
                "value": hex string
                    - for "leaf": must match chain[0]["fingerprint"]
                    - for "intermediate": must match chain[i]["fingerprint"] for some i>0
                    - for "spki": SHA-256 hex digest of any cert's public_key must match
            "include_subdomains": bool
            "report_uri": str or None

    Returns dict with:
        "pinned": bool (True if at least one pin matches)
        "matched_pin": dict or None (the first matching pin)
        "chain_fingerprints": list of fingerprints in chain
        "detail": str
    """
    # TODO: Implement this function
    pass


# =============================================================================
# Exercise 5: Certificate Expiry Monitor
# =============================================================================

def exercise_5_monitor_expiry(
    certificates: list,
    current_time: float,
    warning_days: int = 30,
    critical_days: int = 7,
) -> dict:
    """Monitor certificate expiry for a fleet of exchange connections.

    Args:
        certificates: list of dicts with:
            "name": str (e.g., "CME-FIX-Gateway")
            "subject": str
            "not_before": float (Unix timestamp)
            "not_after": float (Unix timestamp)
            "auto_renew": bool
        current_time: Unix timestamp for "now"
        warning_days: days before expiry to trigger warning
        critical_days: days before expiry to trigger critical alert

    Returns dict with:
        "total": int
        "valid": int
        "warning": int
        "critical": int
        "expired": int
        "certificates": list of dicts, each with:
            "name": str
            "subject": str
            "status": "valid" | "warning" | "critical" | "expired"
            "days_remaining": int (negative if expired)
            "expires_at": float
            "auto_renew": bool
            "action": str (recommended action)
    """
    # TODO: Implement this function
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_build_certificate(subject, issuer, serial_number, not_before,
                                  not_after, public_key_hex, san_list,
                                  key_usage, is_ca=False):
    sig_algo = ("ecdsa-with-SHA256" if len(public_key_hex) <= 128
                else "sha256WithRSAEncryption")
    fingerprint = _sha256_hex(
        (subject + issuer + str(serial_number)).encode()
    )
    return {
        "version": 3,
        "serial_number": serial_number,
        "subject": {"CN": subject},
        "issuer": {"CN": issuer},
        "validity": {"not_before": not_before, "not_after": not_after},
        "public_key": public_key_hex,
        "extensions": {
            "subject_alt_names": list(san_list),
            "key_usage": list(key_usage),
            "basic_constraints": {
                "is_ca": is_ca,
                "path_length": 0 if is_ca else None,
            },
        },
        "signature_algorithm": sig_algo,
        "fingerprint": fingerprint,
    }


def solution_2_validate_chain(chain, trusted_roots, target_hostname, current_time):
    checks_passed = []

    # 1. Chain not empty
    if not chain:
        return {"valid": False, "error": "Empty certificate chain",
                "chain_length": 0, "root_matched": None,
                "checks_passed": checks_passed}
    checks_passed.append("chain_not_empty")

    # 2. Hostname matching on leaf
    leaf = chain[0]
    leaf_cn = leaf["subject"]["CN"]
    sans = leaf.get("extensions", {}).get("subject_alt_names", [])
    all_names = [leaf_cn] + sans

    def _hostname_matches(pattern, hostname):
        if pattern == hostname:
            return True
        if pattern.startswith("*."):
            # Wildcard: *.example.com matches sub.example.com
            # but not example.com or a.b.example.com
            wildcard_base = pattern[2:]
            if hostname.endswith("." + wildcard_base):
                prefix = hostname[: -(len(wildcard_base) + 1)]
                if "." not in prefix:  # single label only
                    return True
        return False

    hostname_ok = any(_hostname_matches(n, target_hostname) for n in all_names)
    if not hostname_ok:
        return {"valid": False,
                "error": f"Hostname '{target_hostname}' does not match certificate names {all_names}",
                "chain_length": len(chain), "root_matched": None,
                "checks_passed": checks_passed}
    checks_passed.append("hostname_match")

    # 3. Validity period for all certs
    for i, cert in enumerate(chain):
        nb = cert["validity"]["not_before"]
        na = cert["validity"]["not_after"]
        if current_time < nb or current_time > na:
            label = "leaf" if i == 0 else f"chain[{i}]"
            return {"valid": False,
                    "error": f"Certificate {label} ({cert['subject']['CN']}) outside validity period",
                    "chain_length": len(chain), "root_matched": None,
                    "checks_passed": checks_passed}
    checks_passed.append("validity_period")

    # 4. Signature chain linkage
    for i in range(len(chain) - 1):
        signed_by = chain[i].get("signed_by_fingerprint", "")
        parent_fp = chain[i + 1]["fingerprint"]
        if signed_by != parent_fp:
            return {"valid": False,
                    "error": f"Signature mismatch: chain[{i}] signed_by does not match chain[{i+1}] fingerprint",
                    "chain_length": len(chain), "root_matched": None,
                    "checks_passed": checks_passed}
    checks_passed.append("signature_chain")

    # 5. Root trust anchor
    last_signed_by = chain[-1].get("signed_by_fingerprint", "")
    matched_root = None
    for root in trusted_roots:
        if root["fingerprint"] == last_signed_by:
            matched_root = root["subject"]["CN"]
            break
    if matched_root is None:
        return {"valid": False,
                "error": "Chain does not terminate at a trusted root CA",
                "chain_length": len(chain), "root_matched": None,
                "checks_passed": checks_passed}
    checks_passed.append("trusted_root")

    # 6. CA constraints on intermediates
    for i in range(1, len(chain)):
        bc = chain[i].get("extensions", {}).get("basic_constraints", {})
        if not bc.get("is_ca", False):
            return {"valid": False,
                    "error": f"Intermediate chain[{i}] ({chain[i]['subject']['CN']}) is not marked as CA",
                    "chain_length": len(chain), "root_matched": None,
                    "checks_passed": checks_passed}
    checks_passed.append("ca_constraints")

    return {"valid": True, "error": None, "chain_length": len(chain),
            "root_matched": matched_root, "checks_passed": checks_passed}


def solution_3_check_revocation(cert_serial, method, revocation_data):
    now = _current_timestamp()

    if method == "crl":
        rd = revocation_data
        revoked_serials = rd.get("revoked_serials", [])
        next_update = rd.get("next_update", 0)
        freshness = "fresh" if now < next_update else "stale"
        is_revoked = cert_serial in revoked_serials
        return {
            "method": "crl",
            "serial": cert_serial,
            "revoked": is_revoked,
            "status": "revoked" if is_revoked else "good",
            "freshness": freshness,
            "detail": (f"Serial {cert_serial} {'found in' if is_revoked else 'not in'} "
                       f"CRL ({len(revoked_serials)} entries)"),
            "latency_impact": "High: client must download full CRL (can be MBs) before validating",
        }

    if method == "ocsp":
        responses = revocation_data.get("responses", {})
        if cert_serial in responses:
            resp = responses[cert_serial]
            next_update = resp.get("next_update", 0)
            freshness = "fresh" if now < next_update else "stale"
            status = resp["status"]
            return {
                "method": "ocsp",
                "serial": cert_serial,
                "revoked": status == "revoked",
                "status": status,
                "freshness": freshness,
                "detail": f"OCSP responder returned status '{status}' for serial {cert_serial}",
                "latency_impact": "Medium: client makes real-time query to OCSP responder (~50-200ms RTT)",
            }
        return {
            "method": "ocsp",
            "serial": cert_serial,
            "revoked": False,
            "status": "unknown",
            "freshness": "unavailable",
            "detail": f"No OCSP response available for serial {cert_serial}",
            "latency_impact": "Medium: client makes real-time query to OCSP responder (~50-200ms RTT)",
        }

    if method == "ocsp_stapling":
        stapled = revocation_data.get("stapled_response")
        if stapled is None or stapled.get("serial") != cert_serial:
            return {
                "method": "ocsp_stapling",
                "serial": cert_serial,
                "revoked": False,
                "status": "unknown",
                "freshness": "unavailable",
                "detail": "No stapled OCSP response available for this certificate",
                "latency_impact": "None: but client may fall back to OCSP query if must-staple is set",
            }
        next_update = stapled.get("next_update", 0)
        freshness = "fresh" if now < next_update else "stale"
        status = stapled["status"]
        return {
            "method": "ocsp_stapling",
            "serial": cert_serial,
            "revoked": status == "revoked",
            "status": status,
            "freshness": freshness,
            "detail": f"Stapled OCSP response: status='{status}' for serial {cert_serial}",
            "latency_impact": "None: response is included in TLS handshake, no extra RTT",
        }

    raise ValueError(f"Unknown revocation method: {method}")


def solution_4_check_pin(cert_chain, pin_set):
    if not cert_chain:
        return {"pinned": False, "matched_pin": None,
                "chain_fingerprints": [], "detail": "Empty certificate chain"}

    chain_fps = [c["fingerprint"] for c in cert_chain]

    for pin in pin_set.get("pins", []):
        pin_type = pin["type"]
        pin_value = pin["value"]

        if pin_type == "leaf":
            if cert_chain[0]["fingerprint"] == pin_value:
                return {"pinned": True, "matched_pin": pin,
                        "chain_fingerprints": chain_fps,
                        "detail": "Leaf certificate fingerprint matches pin"}

        elif pin_type == "intermediate":
            for cert in cert_chain[1:]:
                if cert["fingerprint"] == pin_value:
                    return {"pinned": True, "matched_pin": pin,
                            "chain_fingerprints": chain_fps,
                            "detail": f"Intermediate certificate fingerprint matches pin"}

        elif pin_type == "spki":
            for cert in cert_chain:
                spki_hash = _sha256_hex(cert["public_key"].encode())
                if spki_hash == pin_value:
                    return {"pinned": True, "matched_pin": pin,
                            "chain_fingerprints": chain_fps,
                            "detail": "SPKI hash matches pin"}

    return {"pinned": False, "matched_pin": None,
            "chain_fingerprints": chain_fps,
            "detail": "No pins matched any certificate in the chain"}


def solution_5_monitor_expiry(certificates, current_time,
                               warning_days=30, critical_days=7):
    day_seconds = 86400
    results = []
    counts = {"valid": 0, "warning": 0, "critical": 0, "expired": 0}

    for cert in certificates:
        remaining_sec = cert["not_after"] - current_time
        days_remaining = int(remaining_sec / day_seconds)

        if remaining_sec <= 0:
            status = "expired"
            action = "IMMEDIATE: Certificate has expired! Replace now."
        elif days_remaining <= critical_days:
            status = "critical"
            action = ("URGENT: Certificate expires in {0} days. "
                      "{1}").format(
                days_remaining,
                "Auto-renewal configured." if cert["auto_renew"]
                else "Manual renewal required immediately!"
            )
        elif days_remaining <= warning_days:
            status = "warning"
            action = ("Schedule renewal: {0} days remaining. "
                      "{1}").format(
                days_remaining,
                "Auto-renewal will handle this." if cert["auto_renew"]
                else "Plan manual renewal."
            )
        else:
            status = "valid"
            action = "No action needed. {0} days remaining.".format(days_remaining)

        counts[status] += 1
        results.append({
            "name": cert["name"],
            "subject": cert["subject"],
            "status": status,
            "days_remaining": days_remaining,
            "expires_at": cert["not_after"],
            "auto_renew": cert["auto_renew"],
            "action": action,
        })

    return {
        "total": len(certificates),
        "valid": counts["valid"],
        "warning": counts["warning"],
        "critical": counts["critical"],
        "expired": counts["expired"],
        "certificates": results,
    }


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 59 Solutions: Certificate Management")
    print("=" * 60)

    NOW = time.time()
    DAY = 86400

    # -- Solution 1: Certificate Builder --
    print("\n--- Solution 1: X.509 Certificate Builder ---")
    ecdsa_key = os.urandom(32).hex()  # 64 hex chars -> ECDSA
    leaf_cert = solution_1_build_certificate(
        subject="trading.firm.com",
        issuer="Firm Intermediate CA",
        serial_number=100001,
        not_before=NOW - 30 * DAY,
        not_after=NOW + 335 * DAY,
        public_key_hex=ecdsa_key,
        san_list=["trading.firm.com", "*.firm.com", "fix.firm.com"],
        key_usage=["digitalSignature", "keyEncipherment"],
        is_ca=False,
    )
    assert leaf_cert["version"] == 3
    assert leaf_cert["subject"]["CN"] == "trading.firm.com"
    assert leaf_cert["signature_algorithm"] == "ecdsa-with-SHA256"
    assert leaf_cert["extensions"]["basic_constraints"]["is_ca"] is False
    assert leaf_cert["extensions"]["basic_constraints"]["path_length"] is None
    print(f"  Leaf cert: {leaf_cert['subject']['CN']}")
    print(f"  Algorithm: {leaf_cert['signature_algorithm']}")
    print(f"  SANs: {leaf_cert['extensions']['subject_alt_names']}")

    rsa_key = os.urandom(128).hex()  # 256 hex chars -> RSA
    ca_cert = solution_1_build_certificate(
        subject="Firm Intermediate CA",
        issuer="Firm Root CA",
        serial_number=1,
        not_before=NOW - 365 * DAY,
        not_after=NOW + 3650 * DAY,
        public_key_hex=rsa_key,
        san_list=[],
        key_usage=["keyCertSign", "cRLSign"],
        is_ca=True,
    )
    assert ca_cert["signature_algorithm"] == "sha256WithRSAEncryption"
    assert ca_cert["extensions"]["basic_constraints"]["is_ca"] is True
    assert ca_cert["extensions"]["basic_constraints"]["path_length"] == 0
    print(f"  CA cert: {ca_cert['subject']['CN']} (RSA, is_ca=True)")
    print("  Assertions passed.")

    # -- Solution 2: Chain Validation --
    print("\n--- Solution 2: Certificate Chain Validator ---")
    root = solution_1_build_certificate(
        "Firm Root CA", "Firm Root CA", 0,
        NOW - 3650 * DAY, NOW + 3650 * DAY,
        os.urandom(128).hex(), [], ["keyCertSign"], is_ca=True,
    )
    root["signed_by_fingerprint"] = root["fingerprint"]  # self-signed

    intermediate = solution_1_build_certificate(
        "Firm Intermediate CA", "Firm Root CA", 1,
        NOW - 365 * DAY, NOW + 1825 * DAY,
        os.urandom(64).hex(), [], ["keyCertSign", "cRLSign"], is_ca=True,
    )
    intermediate["signed_by_fingerprint"] = root["fingerprint"]

    leaf = solution_1_build_certificate(
        "trading.firm.com", "Firm Intermediate CA", 100001,
        NOW - 30 * DAY, NOW + 335 * DAY,
        os.urandom(32).hex(),
        ["trading.firm.com", "*.firm.com"], ["digitalSignature"], is_ca=False,
    )
    leaf["signed_by_fingerprint"] = intermediate["fingerprint"]

    result = solution_2_validate_chain(
        [leaf, intermediate], [root], "trading.firm.com", NOW
    )
    assert result["valid"] is True
    assert result["root_matched"] == "Firm Root CA"
    assert len(result["checks_passed"]) == 6
    print(f"  Valid chain: root={result['root_matched']}, "
          f"checks={result['checks_passed']}")

    # Wildcard match
    result_wc = solution_2_validate_chain(
        [leaf, intermediate], [root], "api.firm.com", NOW
    )
    assert result_wc["valid"] is True
    print(f"  Wildcard *.firm.com matches api.firm.com: valid={result_wc['valid']}")

    # Hostname mismatch
    result_bad = solution_2_validate_chain(
        [leaf, intermediate], [root], "evil.example.com", NOW
    )
    assert result_bad["valid"] is False
    assert "hostname" in result_bad["error"].lower() or "does not match" in result_bad["error"].lower()
    print(f"  Hostname mismatch: error='{result_bad['error'][:60]}...'")

    # Expired cert
    expired_leaf = dict(leaf)
    expired_leaf["validity"] = {"not_before": NOW - 400 * DAY, "not_after": NOW - 35 * DAY}
    result_exp = solution_2_validate_chain(
        [expired_leaf, intermediate], [root], "trading.firm.com", NOW
    )
    assert result_exp["valid"] is False
    print(f"  Expired cert: error='{result_exp['error'][:60]}...'")

    # Empty chain
    result_empty = solution_2_validate_chain([], [root], "x.com", NOW)
    assert result_empty["valid"] is False
    print("  Assertions passed.")

    # -- Solution 3: Revocation Checker --
    print("\n--- Solution 3: Revocation Checker ---")
    future = NOW + 3600

    crl_result = solution_3_check_revocation(
        12345, "crl",
        {"revoked_serials": [12345, 67890], "last_update": NOW - 3600, "next_update": future}
    )
    assert crl_result["revoked"] is True
    assert crl_result["status"] == "revoked"
    assert crl_result["freshness"] == "fresh"
    print(f"  CRL: serial=12345 status={crl_result['status']} freshness={crl_result['freshness']}")

    crl_good = solution_3_check_revocation(
        99999, "crl",
        {"revoked_serials": [12345], "last_update": NOW - 3600, "next_update": future}
    )
    assert crl_good["revoked"] is False
    print(f"  CRL: serial=99999 status={crl_good['status']}")

    ocsp_result = solution_3_check_revocation(
        12345, "ocsp",
        {"responses": {12345: {"status": "good", "this_update": NOW, "next_update": future}}}
    )
    assert ocsp_result["status"] == "good"
    print(f"  OCSP: serial=12345 status={ocsp_result['status']}")

    stapled = solution_3_check_revocation(
        12345, "ocsp_stapling",
        {"stapled_response": {"serial": 12345, "status": "good",
                               "this_update": NOW, "next_update": future}}
    )
    assert stapled["status"] == "good"
    assert "no extra RTT" in stapled["latency_impact"].lower() or "none" in stapled["latency_impact"].lower()
    print(f"  OCSP Stapling: status={stapled['status']} latency_impact='{stapled['latency_impact']}'")
    print("  Assertions passed.")

    # -- Solution 4: Certificate Pinning --
    print("\n--- Solution 4: Certificate Pinning ---")
    chain = [
        {"fingerprint": "aaa111", "public_key": "pubkey_leaf"},
        {"fingerprint": "bbb222", "public_key": "pubkey_intermediate"},
    ]

    # Leaf pin match
    pin_result = solution_4_check_pin(chain, {
        "pins": [{"type": "leaf", "value": "aaa111"}],
        "include_subdomains": True, "report_uri": None,
    })
    assert pin_result["pinned"] is True
    print(f"  Leaf pin: pinned={pin_result['pinned']}")

    # Intermediate pin match
    pin_result2 = solution_4_check_pin(chain, {
        "pins": [{"type": "intermediate", "value": "bbb222"}],
        "include_subdomains": False, "report_uri": None,
    })
    assert pin_result2["pinned"] is True
    print(f"  Intermediate pin: pinned={pin_result2['pinned']}")

    # SPKI pin match
    spki_hash = _sha256_hex(b"pubkey_leaf")
    pin_result3 = solution_4_check_pin(chain, {
        "pins": [{"type": "spki", "value": spki_hash}],
        "include_subdomains": False, "report_uri": None,
    })
    assert pin_result3["pinned"] is True
    print(f"  SPKI pin: pinned={pin_result3['pinned']}")

    # No match
    pin_result4 = solution_4_check_pin(chain, {
        "pins": [{"type": "leaf", "value": "zzz999"}],
        "include_subdomains": False, "report_uri": None,
    })
    assert pin_result4["pinned"] is False
    print(f"  No match: pinned={pin_result4['pinned']}")
    print("  Assertions passed.")

    # -- Solution 5: Expiry Monitor --
    print("\n--- Solution 5: Certificate Expiry Monitor ---")
    certs = [
        {"name": "CME-FIX-Gateway", "subject": "fix.cme.com",
         "not_before": NOW - 300 * DAY, "not_after": NOW + 65 * DAY, "auto_renew": True},
        {"name": "NASDAQ-Market-Data", "subject": "md.nasdaq.com",
         "not_before": NOW - 350 * DAY, "not_after": NOW + 15 * DAY, "auto_renew": False},
        {"name": "NYSE-Order-Entry", "subject": "oe.nyse.com",
         "not_before": NOW - 360 * DAY, "not_after": NOW + 5 * DAY, "auto_renew": False},
        {"name": "Internal-Risk-API", "subject": "risk.internal",
         "not_before": NOW - 400 * DAY, "not_after": NOW - 10 * DAY, "auto_renew": True},
        {"name": "Backup-Gateway", "subject": "backup.firm.com",
         "not_before": NOW - 100 * DAY, "not_after": NOW + 265 * DAY, "auto_renew": True},
    ]
    monitor = solution_5_monitor_expiry(certs, NOW, warning_days=30, critical_days=7)
    assert monitor["total"] == 5
    assert monitor["expired"] == 1
    assert monitor["critical"] == 1
    assert monitor["warning"] == 1
    assert monitor["valid"] == 2
    print(f"  Total: {monitor['total']} | Valid: {monitor['valid']} | "
          f"Warning: {monitor['warning']} | Critical: {monitor['critical']} | "
          f"Expired: {monitor['expired']}")
    for c in monitor["certificates"]:
        print(f"    {c['name']:>25s}: {c['status']:>8s} ({c['days_remaining']:>4d}d remaining) "
              f"auto_renew={c['auto_renew']}")
    print("  Assertions passed.")

    print("\n" + "=" * 60)
    print("All Day 59 solutions executed and verified successfully.")
    print("=" * 60)

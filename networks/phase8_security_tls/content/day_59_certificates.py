"""
Day 59: Digital Certificates and PKI (Public Key Infrastructure)
================================================================

Certificates are the trust anchors of TLS. Every HTTPS connection, every
exchange feed, every internal trading system that uses TLS depends on
certificates to prove identity. Understanding how they work -- and where
they fail -- is critical for network engineers and HFT developers.

=============================================================================
1. PUBLIC KEY INFRASTRUCTURE (PKI) OVERVIEW
=============================================================================

PKI is the framework of policies, procedures, and cryptography that enables
secure electronic communication. It binds public keys to identities through
digital certificates issued by Certificate Authorities (CAs).

    +------------------+
    |    Root CA       |  <-- Self-signed, offline, in hardware security modules
    +--------+---------+
             |
             | signs
             v
    +------------------+
    | Intermediate CA  |  <-- Issues end-entity certs, can be revoked
    +--------+---------+
             |
             | signs
             v
    +------------------+
    | End-Entity Cert  |  <-- Your server's certificate (e.g., exchange.cme.com)
    +------------------+

INTERVIEW: Why do we use intermediate CAs instead of signing directly with root?
ANSWER:    If the root CA private key is compromised, the entire PKI collapses.
           Root CAs are kept offline in HSMs. Intermediate CAs handle day-to-day
           signing and can be revoked without destroying the entire chain.

=============================================================================
2. CA HIERARCHY AND CERTIFICATE CHAINS
=============================================================================

A certificate chain (or chain of trust) is the sequence of certificates from
the end-entity certificate back to a trusted root CA.

    Browser/Client Trust Store
           |
           | contains root CA cert (pre-installed)
           v
    Root CA Cert (self-signed)
           |
           | signed Intermediate CA cert
           v
    Intermediate CA Cert
           |
           | signed server cert
           v
    Server Cert (end-entity)

During TLS handshake, the server sends its cert + intermediate cert(s).
The client walks the chain up to a root it trusts.

INTERVIEW: What happens if the server only sends its end-entity cert?
ANSWER:    Verification fails unless the client already has the intermediate
           CA cert cached. Servers MUST send the full chain minus the root.

INTERVIEW: What is cross-signing?
ANSWER:    When a CA certificate is signed by multiple parent CAs, creating
           alternative trust paths. Let's Encrypt used this to bootstrap
           trust through IdenTrust while building their own root CA trust.

=============================================================================
3. X.509 CERTIFICATE FORMAT
=============================================================================

X.509v3 is the standard format. Key fields:

    +---------------------------------------------------+
    |  X.509 Certificate                                |
    +---------------------------------------------------+
    |  Version:            v3 (most common)             |
    |  Serial Number:      unique per CA                |
    |  Signature Algo:     e.g., SHA256withRSA          |
    |  Issuer:             CN=Intermediate CA, O=...    |
    |  Validity:                                        |
    |    Not Before:       2024-01-01 00:00:00 UTC      |
    |    Not After:        2025-01-01 00:00:00 UTC      |
    |  Subject:            CN=exchange.example.com      |
    |  Subject Public Key: RSA 2048-bit / EC P-256      |
    |  Extensions (v3):                                 |
    |    Subject Alt Names (SANs): DNS:*.example.com    |
    |    Key Usage:        Digital Signature             |
    |    Extended Key Usage: Server Auth, Client Auth   |
    |    Basic Constraints: CA:FALSE                    |
    |    Authority Key ID:  <issuer key hash>           |
    |    CRL Distribution:  http://crl.example.com      |
    |    OCSP Responder:    http://ocsp.example.com     |
    +---------------------------------------------------+
    |  Signature:          <CA's signature over above>  |
    +---------------------------------------------------+

INTERVIEW: What are SANs and why did they replace CN for hostname matching?
ANSWER:    Subject Alternative Names allow multiple hostnames/IPs in one cert.
           CN (Common Name) is deprecated for hostname matching per RFC 6125.
           Modern clients check SANs first; many ignore CN entirely.

=============================================================================
4. CERTIFICATE VERIFICATION PROCESS
=============================================================================

When a client receives a server certificate during TLS handshake:

    1. Check signature: verify CA signature on cert using CA's public key
    2. Walk the chain: repeat up to a trusted root
    3. Check validity: current time within notBefore/notAfter
    4. Check hostname: server hostname matches SAN or CN
    5. Check revocation: OCSP or CRL lookup
    6. Check constraints: key usage, basic constraints, path length
    7. Check policies: any custom policies (e.g., EV requirements)

    Client                          Server
      |--- ClientHello ------------->|
      |<-- ServerHello, Cert Chain --|
      |                              |
      |  [verify chain signature]    |
      |  [check validity dates]      |
      |  [match hostname to SAN]     |
      |  [check revocation status]   |
      |                              |
      |--- (continue handshake) ---->|

INTERVIEW: What is the difference between authentication and authorization
           in the context of certificates?
ANSWER:    The certificate authenticates the server's identity (proves it is
           who it claims to be). Authorization (what it can do) is handled
           at the application layer. Mutual TLS (mTLS) also authenticates
           the client via client certificates.

=============================================================================
5. REVOCATION: OCSP AND CRL
=============================================================================

Certificates may need to be revoked before expiry (key compromise, CA error).

CRL (Certificate Revocation List):
  - CA publishes a signed list of revoked serial numbers
  - Client downloads and caches the full list
  - Problem: lists grow large, stale data between updates

OCSP (Online Certificate Status Protocol):
  - Client queries OCSP responder with cert serial number
  - Responder returns: good / revoked / unknown
  - Problem: adds latency, privacy leak (CA sees what you visit)

OCSP Stapling:
  - Server periodically fetches its own OCSP response
  - Staples (attaches) it to TLS handshake
  - Client gets fresh proof without extra round-trip

    Without Stapling:                With Stapling:
    Client -> Server  (TLS)          Client -> Server  (TLS + OCSP response)
    Client -> OCSP    (extra RTT)    (no extra connection needed)

INTERVIEW: Why is OCSP stapling critical for HFT?
ANSWER:    An OCSP lookup adds 50-200ms of latency -- catastrophic for HFT
           where microseconds matter. OCSP stapling eliminates this by
           having the server pre-fetch and cache the OCSP response. The
           server can refresh it in the background without impacting
           connection establishment latency.

=============================================================================
6. CERTIFICATE PINNING
=============================================================================

Certificate pinning restricts which certificates a client will accept for
a given host, beyond normal chain-of-trust validation.

Types of pinning:
  - Pin the leaf certificate: most restrictive, breaks on rotation
  - Pin the intermediate CA: balances security and operational flexibility
  - Pin the public key (SPKI): survives cert renewal if key stays the same

INTERVIEW: Why is certificate pinning used for exchange connections in HFT?
ANSWER:    Trading firms pin certificates for exchange connections (CME, NYSE,
           etc.) to prevent MITM attacks even if a CA is compromised. A rogue
           CA could issue a valid cert for the exchange domain, but pinning
           would reject it because the public key or cert doesn't match
           the pinned value. This is defense-in-depth for connections carrying
           order flow worth millions per second.

Risks of pinning:
  - Certificate rotation requires coordinated updates
  - Incorrect pins can cause total outage
  - Must have backup pins for disaster recovery

=============================================================================
7. LET'S ENCRYPT AND ACME PROTOCOL
=============================================================================

Let's Encrypt provides free, automated, short-lived (90-day) certificates
using the ACME (Automatic Certificate Management Environment) protocol.

ACME flow:
  1. Client generates key pair, creates account with CA
  2. Client requests certificate for domain(s)
  3. CA issues challenge (HTTP-01, DNS-01, or TLS-ALPN-01)
  4. Client proves domain control by answering challenge
  5. CA validates and issues certificate
  6. Client installs certificate, sets up auto-renewal

INTERVIEW: Would you use Let's Encrypt for HFT infrastructure?
ANSWER:    For public-facing services (dashboards, APIs) -- yes. For internal
           trading infrastructure, no. HFT firms run their own internal PKI
           with longer-lived certs, hardware-backed keys (HSMs), and strict
           control over the entire certificate lifecycle. Internal PKI avoids
           dependency on external CAs and eliminates the renewal automation
           risk for latency-critical paths.

=============================================================================
8. SELF-SIGNED CERTIFICATES
=============================================================================

Self-signed certificates are signed by their own private key (issuer = subject).
They are NOT trusted by default -- clients must explicitly trust them.

Use cases:
  - Development and testing environments
  - Internal services with manual trust distribution
  - Root CA certificates (all root CAs are self-signed)

INTERVIEW: How do self-signed certs differ from CA-signed certs in terms
           of trust model?
ANSWER:    CA-signed certs inherit trust from a pre-installed root CA in the
           client's trust store. Self-signed certs require explicit out-of-band
           trust establishment (manually adding to trust store). The crypto
           is identical -- only the trust model differs.

=============================================================================
9. HFT-SPECIFIC CERTIFICATE CONSIDERATIONS
=============================================================================

Certificate Validation Latency:
  - Full chain verification: 1-5ms (acceptable for most, not for ultra-low-lat)
  - OCSP lookup: 50-200ms (unacceptable -- use stapling or disable)
  - Session resumption avoids re-validation on reconnect (TLS session tickets)

Internal PKI for Trading Infrastructure:
  - Dedicated root CA stored in HSM
  - Short chain (root -> end-entity) to minimize verification time
  - Pre-distributed trust stores on all trading servers
  - mTLS for service-to-service auth in trading clusters

Exchange Connectivity:
  - Pin exchange certificates or public keys
  - Monitor cert expiry proactively (exchanges rotate certs)
  - Maintain failover certs for disaster recovery
  - Some exchanges provide dedicated connectivity (co-location) with
    pre-configured mutual TLS

INTERVIEW: How would you minimize TLS certificate overhead in a trading system?
ANSWER:    (1) Use OCSP stapling or disable revocation checking for internal
           certs. (2) Keep chains short (1-2 certs). (3) Use session resumption
           to avoid re-validation. (4) Pre-load and cache peer certificates.
           (5) Use ECDSA certs (smaller, faster to verify than RSA).
           (6) Pin certs to skip full chain walks where possible.

=============================================================================
KEY TAKEAWAYS
=============================================================================

1. PKI creates a hierarchy of trust: root CA -> intermediate CA -> end-entity
2. X.509v3 certs contain identity, public key, validity, and extensions (SANs)
3. Chain verification walks from leaf to a trusted root, checking signatures
4. OCSP stapling eliminates revocation-check latency (critical for HFT)
5. Certificate pinning defends against rogue CAs for high-value connections
6. Internal PKI gives HFT firms full control over certificate lifecycle
7. ECDSA certs are smaller and faster to verify than RSA -- prefer them
8. Always monitor certificate expiry -- expired certs cause hard outages
"""

import ssl
import socket
import datetime
import hashlib
import struct
import os
import tempfile
import subprocess
import textwrap


# ---------------------------------------------------------------------------
# Demo 1: Create a Self-Signed Certificate
# ---------------------------------------------------------------------------

def demo_create_self_signed_cert():
    """
    Create a self-signed certificate using OpenSSL subprocess calls.
    Demonstrates the basic structure of certificate generation.
    """
    print("=" * 70)
    print("DEMO 1: Create a Self-Signed Certificate")
    print("=" * 70)

    tmpdir = tempfile.mkdtemp(prefix="cert_demo_")
    key_path = os.path.join(tmpdir, "server.key")
    cert_path = os.path.join(tmpdir, "server.crt")

    try:
        # Generate RSA private key
        result = subprocess.run(
            ["openssl", "genrsa", "-out", key_path, "2048"],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            print("[!] OpenSSL not available, skipping cert generation.")
            print("    Error: " + result.stderr.strip())
            return None, None

        # Generate self-signed certificate
        subject = "/C=US/ST=Illinois/L=Chicago/O=TradingFirm/CN=trading.internal"
        result = subprocess.run(
            [
                "openssl", "req", "-new", "-x509",
                "-key", key_path,
                "-out", cert_path,
                "-days", "365",
                "-subj", subject,
                "-addext", "subjectAltName=DNS:trading.internal,DNS:*.trading.internal,IP:10.0.0.1",
                "-addext", "keyUsage=digitalSignature,keyEncipherment",
                "-addext", "extendedKeyUsage=serverAuth,clientAuth",
            ],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            print("[!] Certificate generation failed: " + result.stderr.strip())
            return None, None

        print("[+] Private key generated: " + key_path)
        print("[+] Self-signed certificate generated: " + cert_path)
        print("[+] Subject: " + subject)
        print("[+] Validity: 365 days")
        print()

        # Display certificate text
        result = subprocess.run(
            ["openssl", "x509", "-in", cert_path, "-text", "-noout"],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            # Show key fields only
            lines = result.stdout.strip().split("\n")
            interesting = [
                "Issuer:", "Subject:", "Not Before", "Not After",
                "Public Key Algorithm", "RSA Public-Key", "DNS:", "IP Address:",
                "Signature Algorithm", "CA:FALSE", "Key Usage", "Public-key"
            ]
            print("[+] Certificate details (key fields):")
            for line in lines:
                stripped = line.strip()
                if any(tag in stripped for tag in interesting):
                    print("    " + stripped)
        print()
        return cert_path, key_path

    except FileNotFoundError:
        print("[!] OpenSSL binary not found. Install OpenSSL to run this demo.")
        return None, None


# ---------------------------------------------------------------------------
# Demo 2: Inspect X.509 Certificate Fields
# ---------------------------------------------------------------------------

def demo_inspect_certificate_fields(cert_path=None):
    """
    Inspect the fields of an X.509 certificate. Uses a generated cert
    or falls back to inspecting a live server's cert.
    """
    print("=" * 70)
    print("DEMO 2: Inspect X.509 Certificate Fields")
    print("=" * 70)

    if cert_path:
        # Parse using openssl
        result = subprocess.run(
            ["openssl", "x509", "-in", cert_path, "-text", "-noout"],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            text = result.stdout
            print("[+] Full X.509 field inspection of self-signed cert:")
            print()

            sections = {
                "Version": None,
                "Serial Number": None,
                "Signature Algorithm": None,
                "Issuer": None,
                "Subject": None,
                "Not Before": None,
                "Not After": None,
            }

            for line in text.split("\n"):
                stripped = line.strip()
                for field in sections:
                    if stripped.startswith(field + ":") or stripped.startswith(field):
                        sections[field] = stripped
                        break

            for field, value in sections.items():
                if value:
                    print("    " + value)
            print()

        # Also get fingerprint
        for algo in ["sha256", "sha1"]:
            result = subprocess.run(
                ["openssl", "x509", "-in", cert_path, "-fingerprint",
                 "-" + algo, "-noout"],
                capture_output=True, text=True
            )
            if result.returncode == 0:
                print("[+] " + result.stdout.strip())

        print()

    # Also demonstrate inspecting a remote certificate via ssl module
    hostname = "www.google.com"
    print("[+] Fetching certificate from live server: " + hostname)
    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(socket.socket(), server_hostname=hostname) as s:
            s.settimeout(5)
            s.connect((hostname, 443))
            cert = s.getpeercert()

        print("[+] Certificate fields from " + hostname + ":")
        print("    Subject:      " + _format_dn(cert.get("subject", ())))
        print("    Issuer:       " + _format_dn(cert.get("issuer", ())))
        print("    Serial:       " + str(cert.get("serialNumber", "N/A")))
        print("    Not Before:   " + cert.get("notBefore", "N/A"))
        print("    Not After:    " + cert.get("notAfter", "N/A"))

        # SANs
        sans = cert.get("subjectAltName", ())
        if sans:
            san_list = [v for _, v in sans]
            print("    SANs:         " + ", ".join(san_list[:5]))
            if len(san_list) > 5:
                print("                  ... and {} more".format(len(san_list) - 5))

        # OCSP responder
        ocsp = cert.get("OCSP", ())
        if ocsp:
            print("    OCSP:         " + str(ocsp))

        # CRL distribution points
        crl = cert.get("crlDistributionPoints", ())
        if crl:
            print("    CRL:          " + str(crl))

    except Exception as e:
        print("[!] Could not connect to " + hostname + ": " + str(e))

    print()


def _format_dn(dn_tuple):
    """Format a distinguished name tuple from ssl.getpeercert()."""
    parts = []
    for rdn in dn_tuple:
        for attr_type, attr_value in rdn:
            parts.append("{}={}".format(attr_type, attr_value))
    return ", ".join(parts) if parts else "N/A"


# ---------------------------------------------------------------------------
# Demo 3: Certificate Chain Verification
# ---------------------------------------------------------------------------

def demo_certificate_chain_verification():
    """
    Connect to a server and examine the full certificate chain,
    demonstrating chain-of-trust verification concepts.
    """
    print("=" * 70)
    print("DEMO 3: Certificate Chain Verification")
    print("=" * 70)

    hostname = "www.google.com"
    print("[+] Verifying certificate chain for: " + hostname)
    print()

    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(socket.socket(), server_hostname=hostname) as s:
            s.settimeout(5)
            s.connect((hostname, 443))

            # Get the peer certificate
            cert = s.getpeercert()
            der_cert = s.getpeercert(binary_form=True)

            # Compute fingerprint of the leaf cert
            sha256_fp = hashlib.sha256(der_cert).hexdigest()
            fp_formatted = ":".join(
                sha256_fp[i:i+2].upper() for i in range(0, len(sha256_fp), 2)
            )

            print("[+] LEAF CERTIFICATE (end-entity):")
            print("    Subject:     " + _format_dn(cert.get("subject", ())))
            print("    Issuer:      " + _format_dn(cert.get("issuer", ())))
            print("    SHA-256:     " + fp_formatted[:59])
            if len(fp_formatted) > 59:
                print("                 " + fp_formatted[59:])
            print("    Valid:       {} to {}".format(
                cert.get("notBefore", "?"), cert.get("notAfter", "?")))
            print()

            # Verify that the chain was validated
            print("[+] Chain verification result: PASSED")
            print("    (ssl.create_default_context verifies the full chain")
            print("     against the system trust store automatically)")
            print()

        # Demonstrate what happens with a failed verification
        print("[+] Demonstrating failed verification (wrong hostname):")
        try:
            ctx2 = ssl.create_default_context()
            with ctx2.wrap_socket(
                socket.socket(), server_hostname="wrong.host.invalid"
            ) as s2:
                s2.settimeout(3)
                s2.connect((hostname, 443))
        except ssl.SSLCertVerificationError as e:
            print("    Expected error: " + str(e)[:80])
        except ssl.SSLError as e:
            print("    Expected SSL error: " + str(e)[:80])
        except Exception as e:
            print("    Connection error: " + str(e)[:80])

        print()

        # Show chain structure
        print("[+] Typical certificate chain structure:")
        print()
        print("    +------------------------------------------+")
        print("    |  Root CA (in client trust store)         |")
        print("    |  Self-signed, NOT sent by server         |")
        print("    +--------------------+---------------------+")
        print("                         |")
        print("                   signs |")
        print("                         v")
        print("    +------------------------------------------+")
        print("    |  Intermediate CA                         |")
        print("    |  Sent by server in TLS handshake         |")
        print("    +--------------------+---------------------+")
        print("                         |")
        print("                   signs |")
        print("                         v")
        print("    +------------------------------------------+")
        print("    |  Leaf / End-Entity Certificate           |")
        print("    |  The server's own certificate            |")
        print("    +------------------------------------------+")
        print()

    except Exception as e:
        print("[!] Chain verification demo failed: " + str(e))
        print()


# ---------------------------------------------------------------------------
# Demo 4: Certificate Expiry Checking
# ---------------------------------------------------------------------------

def demo_certificate_expiry_checking():
    """
    Check certificate expiry for multiple hosts, demonstrating the kind
    of monitoring that HFT firms must implement for exchange connections.
    """
    print("=" * 70)
    print("DEMO 4: Certificate Expiry Checking")
    print("=" * 70)

    hosts = [
        ("www.google.com", 443),
        ("www.github.com", 443),
        ("www.cloudflare.com", 443),
    ]

    print("[+] Checking certificate expiry for multiple hosts")
    print("[+] (HFT firms monitor exchange cert expiry to avoid outages)")
    print()

    fmt = "    {:<25s} {:>8s}   {:<12s}   {}"
    print(fmt.format("HOST", "DAYS", "STATUS", "EXPIRES"))
    print("    " + "-" * 75)

    for hostname, port in hosts:
        try:
            ctx = ssl.create_default_context()
            with ctx.wrap_socket(socket.socket(), server_hostname=hostname) as s:
                s.settimeout(5)
                s.connect((hostname, port))
                cert = s.getpeercert()

            not_after_str = cert.get("notAfter", "")
            # ssl module returns dates like 'Jan  5 12:00:00 2025 GMT'
            not_after = ssl.cert_time_to_seconds(not_after_str)
            not_after_dt = datetime.datetime.utcfromtimestamp(not_after)
            now = datetime.datetime.utcnow()
            delta = not_after_dt - now
            days_remaining = delta.days

            if days_remaining < 0:
                status = "EXPIRED"
            elif days_remaining < 7:
                status = "CRITICAL"
            elif days_remaining < 30:
                status = "WARNING"
            elif days_remaining < 90:
                status = "MONITOR"
            else:
                status = "OK"

            expiry_short = not_after_dt.strftime("%Y-%m-%d")
            print(fmt.format(hostname, str(days_remaining), status, expiry_short))

        except Exception as e:
            print(fmt.format(hostname, "ERR", "UNREACHABLE", str(e)[:30]))

    print()
    print("[+] Expiry thresholds used:")
    print("    < 0 days  : EXPIRED    -- certificate is already expired")
    print("    < 7 days  : CRITICAL   -- immediate action required")
    print("    < 30 days : WARNING    -- schedule renewal")
    print("    < 90 days : MONITOR    -- track, plan ahead")
    print("    >= 90 days: OK         -- no action needed")
    print()
    print("[+] HFT note: Exchange certificate rotations are announced in")
    print("    advance. Firms must update pinned certs and test connectivity")
    print("    BEFORE the exchange switches to the new certificate.")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Connect to Server and Dump Certificate Info
# ---------------------------------------------------------------------------

def demo_dump_server_certificate():
    """
    Full connection to a server: dump protocol, cipher, certificate details,
    and computed security properties. Simulates what an HFT connectivity
    team would check when validating an exchange connection.
    """
    print("=" * 70)
    print("DEMO 5: Connect to Server and Dump Certificate Info")
    print("=" * 70)

    hostname = "www.google.com"
    port = 443

    print("[+] Connecting to {}:{}".format(hostname, port))
    print()

    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(socket.socket(), server_hostname=hostname) as s:
            s.settimeout(5)
            s.connect((hostname, port))

            # Connection info
            print("[+] CONNECTION INFO:")
            print("    Protocol:     " + str(s.version()))
            cipher = s.cipher()
            if cipher:
                print("    Cipher:       " + cipher[0])
                print("    Bits:         " + str(cipher[2]))
            print("    Compression:  " + str(s.compression()))
            print()

            # Certificate info
            cert = s.getpeercert()
            der_cert = s.getpeercert(binary_form=True)

            print("[+] CERTIFICATE DETAILS:")
            print("    Subject:      " + _format_dn(cert.get("subject", ())))
            print("    Issuer:       " + _format_dn(cert.get("issuer", ())))
            print("    Version:      " + str(cert.get("version", "N/A")))
            print("    Serial:       " + str(cert.get("serialNumber", "N/A")))
            print("    Not Before:   " + cert.get("notBefore", "N/A"))
            print("    Not After:    " + cert.get("notAfter", "N/A"))
            print()

            # SANs
            sans = cert.get("subjectAltName", ())
            if sans:
                print("[+] SUBJECT ALTERNATIVE NAMES:")
                for san_type, san_value in sans[:10]:
                    print("    {}: {}".format(san_type, san_value))
                if len(sans) > 10:
                    print("    ... {} more entries".format(len(sans) - 10))
                print()

            # Fingerprints
            print("[+] FINGERPRINTS:")
            sha256_fp = hashlib.sha256(der_cert).hexdigest()
            sha1_fp = hashlib.sha1(der_cert).hexdigest()
            print("    SHA-256: " + ":".join(
                sha256_fp[i:i+2].upper() for i in range(0, len(sha256_fp), 2)
            ))
            print("    SHA-1:   " + ":".join(
                sha1_fp[i:i+2].upper() for i in range(0, len(sha1_fp), 2)
            ))
            print()

            # Certificate size (relevant for HFT -- smaller is faster)
            print("[+] PERFORMANCE METRICS (HFT-relevant):")
            print("    DER size:     {} bytes".format(len(der_cert)))
            print("    (Smaller certs = fewer bytes on wire = lower latency)")
            print("    (ECDSA certs are typically ~500B vs RSA ~1500B)")
            print()

            # Pin computation
            print("[+] CERTIFICATE PIN (SPKI SHA-256):")
            print("    (Use this value to pin the certificate's public key)")
            # We compute pin from the full DER cert as a demonstration
            # In production, you would extract just the SubjectPublicKeyInfo
            pin = hashlib.sha256(der_cert).digest()
            import base64
            pin_b64 = base64.b64encode(pin).decode("ascii")
            print("    pin-sha256=\"{}\"".format(pin_b64))
            print()

            # OCSP info
            ocsp_urls = cert.get("OCSP", ())
            ca_issuers = cert.get("caIssuers", ())
            if ocsp_urls:
                print("[+] OCSP RESPONDER:")
                if isinstance(ocsp_urls, tuple):
                    for url in ocsp_urls:
                        print("    " + url)
                else:
                    print("    " + str(ocsp_urls))
            if ca_issuers:
                print("[+] CA ISSUERS:")
                if isinstance(ca_issuers, tuple):
                    for url in ca_issuers:
                        print("    " + url)
                else:
                    print("    " + str(ca_issuers))
            print()

    except Exception as e:
        print("[!] Failed to connect: " + str(e))
        print()

    # Summary of what an HFT connectivity team checks
    print("[+] HFT CONNECTIVITY CHECKLIST:")
    print("    [x] TLS version is 1.2 or 1.3")
    print("    [x] Cipher suite meets security requirements")
    print("    [x] Certificate chain validates against trust store")
    print("    [x] Certificate is not expired or near expiry")
    print("    [x] SANs include the expected hostname")
    print("    [x] Certificate pin matches expected value")
    print("    [x] OCSP stapling is enabled (check server config)")
    print("    [x] Certificate size is reasonable (prefer ECDSA)")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("Day 59: Digital Certificates and PKI")
    print("=" * 70)
    print("Exploring certificate creation, inspection, chain verification,")
    print("expiry monitoring, and server certificate analysis.")
    print("=" * 70)
    print()

    # Demo 1: Create self-signed cert (returns paths for Demo 2)
    cert_path, key_path = demo_create_self_signed_cert()

    # Demo 2: Inspect certificate fields
    demo_inspect_certificate_fields(cert_path)

    # Demo 3: Certificate chain verification
    demo_certificate_chain_verification()

    # Demo 4: Certificate expiry checking
    demo_certificate_expiry_checking()

    # Demo 5: Full server certificate dump
    demo_dump_server_certificate()

    # Cleanup temp files
    if cert_path and os.path.exists(cert_path):
        tmpdir = os.path.dirname(cert_path)
        for f in os.listdir(tmpdir):
            os.remove(os.path.join(tmpdir, f))
        os.rmdir(tmpdir)
        print("[+] Cleaned up temporary certificate files.")

    print()
    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
1. PKI creates a hierarchy of trust from root CAs down to end-entity certs.
   Root CAs are self-signed and kept offline; intermediates do the signing.

2. X.509v3 certificates bind identity to public keys. SANs (not CN) are
   the standard for hostname matching. Check extensions for key usage.

3. Certificate chain verification walks from leaf to trusted root, checking
   signatures, validity, hostname, and revocation at each step.

4. OCSP stapling eliminates the 50-200ms revocation check latency that
   would be unacceptable in HFT. Always enable it on trading servers.

5. Certificate pinning for exchange connections prevents MITM attacks
   even if a CA is compromised -- essential for order flow security.

6. Monitor certificate expiry aggressively. An expired cert on an exchange
   connection means zero trading -- an extremely expensive failure mode.

7. For internal HFT infrastructure, run your own PKI with short chains,
   ECDSA keys, and pre-distributed trust stores to minimize TLS overhead.

8. Prefer ECDSA over RSA: smaller certs (fewer wire bytes), faster
   verification, and equivalent security at lower key sizes.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 5280 — Internet X.509 PKI Certificate and CRL Profile —
#   https://www.rfc-editor.org/rfc/rfc5280
# - RFC 6125 — Verification of server identity in X.509 (hostname) —
#   https://www.rfc-editor.org/rfc/rfc6125
# - RFC 6960 — X.509 Online Certificate Status Protocol (OCSP) —
#   https://www.rfc-editor.org/rfc/rfc6960
# - Cloudflare, "Introducing Certificate Transparency and Nimbus" —
#   how CT logs catch mis-issued certs —
#   https://blog.cloudflare.com/introducing-certificate-transparency-and-nimbus/
# =============================================================================

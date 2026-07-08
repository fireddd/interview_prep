"""
Day 40: Domain Name System (DNS)
=================================

Topics Covered:
    1. DNS Hierarchy (Root -> TLD -> Authoritative)
    2. Recursive vs Iterative Resolution
    3. Record Types (A, AAAA, CNAME, MX, NS, SOA, TXT, SRV)
    4. DNS Message Format (Header, Question, Answer, Authority, Additional)
    5. Caching and TTL
    6. Negative Caching
    7. EDNS(0) for Larger Responses
    8. DNS over TCP
    9. DNS Security (DNSSEC Basics)

=============================================================================
SECTION 1: DNS HIERARCHY
=============================================================================

DNS is a distributed, hierarchical naming system that maps human-readable
domain names (e.g., exchange.nasdaq.com) to IP addresses. The hierarchy
has three delegation levels:

    +-----------------------------------------------------------+
    |                      Root Zone (.)                        |
    |  13 logical root server clusters (a.root-servers.net ...  |
    |  m.root-servers.net), anycast to ~1500 physical instances |
    +------------------+-------------------+--------------------+
                       |                   |
          +------------+------+   +--------+-----------+
          |   TLD Servers     |   |   TLD Servers      |
          |   .com  .net      |   |   .org  .io        |
          |   .exchange       |   |   .gov  .edu       |
          +------+------------+   +--------+-----------+
                 |                         |
     +-----------+-----------+   +---------+-----------+
     | Authoritative Servers |   | Authoritative Servers|
     | ns1.example.com       |   | ns1.github.io       |
     | ns2.example.com       |   | ns2.github.io       |
     +---+---------------+---+  +----------------------+
         |               |
    +----+----+    +-----+----+
    | A record|    |AAAA rec. |
    | 1.2.3.4 |    | ::1      |
    +---------+    +----------+

Zone Delegation:
    Root (.)  delegates  .com       to Verisign TLD servers
    .com      delegates  example.com to ns1.example.com / ns2.example.com
    Each zone is authoritative for its own records and knows where to
    refer queries for delegated sub-zones.

HFT Relevance:
    DNS resolution adds 50-200ms of latency to the first connection.
    For market data feeds or order entry gateways, this is catastrophic.
    HFT firms pre-resolve all DNS entries at startup and hardcode IPs
    in configuration, bypassing DNS entirely on the hot path.


=============================================================================
SECTION 2: RECURSIVE VS ITERATIVE RESOLUTION
=============================================================================

When a client queries "exchange.nasdaq.com", two resolution modes exist:

RECURSIVE (client -> local resolver does all the work):

    Client              Local Resolver       Root       .com TLD     nasdaq.com
    ------              --------------       ----       --------     ----------
      |  query A?          |                  |            |             |
      | -----------------> |                  |            |             |
      |                    | query A? ------> |            |             |
      |                    | <-- referral .com|            |             |
      |                    | query A? ----------------->  |             |
      |                    | <-- referral nasdaq.com      |             |
      |                    | query A? --------------------------------> |
      |                    | <-- answer 198.51.100.1 ------------------- |
      | <-- answer --------|                  |            |             |
      |                    |                  |            |             |

    The local resolver performs iterative queries on behalf of the client.
    The client sends ONE query and waits for the final answer.

ITERATIVE (each server returns the best answer it has):

    Each server either answers directly (if authoritative) or returns a
    referral to the next server. The querier must follow the chain itself.

    Stub resolvers (e.g., glibc) always use recursive mode.
    Authoritative servers typically respond iteratively.

HFT Relevance:
    A cold DNS cache means the full iterative chain must be walked:
    Root -> TLD -> Authoritative. Each hop is a round-trip, possibly
    across continents. HFT firms run local BIND/Unbound resolvers
    with aggressive prefetching and pre-warmed caches. Some use
    /etc/hosts files for critical endpoints to eliminate DNS entirely.


=============================================================================
SECTION 3: RECORD TYPES
=============================================================================

    +-------+------+----------------------------------------------------+
    | Type  | Code | Purpose                                            |
    +-------+------+----------------------------------------------------+
    | A     |    1 | Maps name -> IPv4 address                          |
    | AAAA  |   28 | Maps name -> IPv6 address                          |
    | CNAME |    5 | Canonical name (alias). Cannot coexist with other  |
    |       |      | records at the same name (except DNSSEC).          |
    | MX    |   15 | Mail exchange server with priority value            |
    | NS    |    2 | Nameserver for a zone                               |
    | SOA   |    6 | Start of Authority -- zone metadata, serial number, |
    |       |      | refresh/retry/expire timers, negative cache TTL     |
    | TXT   |   16 | Arbitrary text (SPF, DKIM, DMARC, verification)     |
    | SRV   |   33 | Service location: _service._proto.name priority     |
    |       |      | weight port target                                  |
    | PTR   |   12 | Reverse DNS: IP -> name (in-addr.arpa / ip6.arpa)   |
    +-------+------+----------------------------------------------------+

INTERVIEW: Q/A
    Q: Why can a CNAME not coexist with other record types at the zone apex?
    A: RFC 1034 requires that if a CNAME exists at a name, no other data
       may exist at that name. The zone apex (e.g., example.com) typically
       needs NS and SOA records, so CNAME cannot be used there. CDN
       providers work around this with proprietary ALIAS/ANAME records
       that resolve CNAME-like behavior at the apex.

    Q: If you query a CNAME, how many DNS lookups occur?
    A: The resolver first gets the CNAME answer, then must issue a second
       query for the target of the CNAME. Each CNAME hop adds a full
       round-trip. In HFT, CNAME chains are avoided because they
       multiply resolution latency.

    Q: How does SRV differ from A records for service discovery?
    A: SRV records include priority, weight, port, and target hostname --
       enabling client-side load balancing and failover without a separate
       load balancer. Some HFT firms use SRV-like patterns for internal
       service discovery, though most prefer hardcoded configurations
       for deterministic routing.


=============================================================================
SECTION 4: DNS MESSAGE FORMAT
=============================================================================

Every DNS message (query and response) uses the same binary format.
Messages are typically carried over UDP (port 53), with TCP as fallback
for responses exceeding 512 bytes (or with EDNS0, up to ~4096 bytes).

    +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
    |                    Header (12 bytes)             |
    +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
    |                   Question Section               |
    +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
    |                   Answer Section                 |
    +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
    |                  Authority Section               |
    +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
    |                  Additional Section              |
    +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+

Header Format (12 bytes):

    Byte:  0  1  2  3  4  5  6  7  8  9 10 11
          +--+--+--+--+--+--+--+--+--+--+--+--+
          |   ID    | Flags |QDCOUNT|ANCOUNT|NSCOUNT|ARCOUNT|
          +--+--+--+--+--+--+--+--+--+--+--+--+

    Field Breakdown:
    +----------+------+--------------------------------------------------+
    | Field    | Bits | Description                                      |
    +----------+------+--------------------------------------------------+
    | ID       |  16  | Transaction ID (match query to response)         |
    | QR       |   1  | 0 = query, 1 = response                         |
    | OPCODE   |   4  | 0 = standard, 1 = inverse, 2 = server status    |
    | AA       |   1  | Authoritative Answer                             |
    | TC       |   1  | Truncated (response > 512 bytes, retry via TCP)  |
    | RD       |   1  | Recursion Desired (client sets this)             |
    | RA       |   1  | Recursion Available (server sets this)           |
    | Z        |   3  | Reserved (must be 0)                             |
    | RCODE    |   4  | 0=OK, 1=FormatErr, 2=ServFail, 3=NXDomain       |
    | QDCOUNT  |  16  | Number of questions                              |
    | ANCOUNT  |  16  | Number of answer RRs                             |
    | NSCOUNT  |  16  | Number of authority RRs                          |
    | ARCOUNT  |  16  | Number of additional RRs                         |
    +----------+------+--------------------------------------------------+

Flags word layout (16 bits, network byte order):

    Bit: 15 14 13 12 11 10  9  8  7  6  5  4  3  2  1  0
         QR |--OPCODE--| AA TC RD RA |--Z--| |--RCODE--|

Question Section (variable length, per question):
    +--+--+--+--+--+--+--+--+
    |       QNAME            |  (variable: length-prefixed labels, null-terminated)
    +--+--+--+--+--+--+--+--+
    |       QTYPE            |  (2 bytes: A=1, AAAA=28, CNAME=5, etc.)
    +--+--+--+--+--+--+--+--+
    |       QCLASS           |  (2 bytes: IN=1)
    +--+--+--+--+--+--+--+--+

QNAME encoding example for "exchange.nasdaq.com":
    08 exchange 06 nasdaq 03 com 00
    (each label prefixed by its length, terminated by 0x00)

INTERVIEW: Q/A
    Q: What is the maximum size of a DNS UDP response without EDNS0?
    A: 512 bytes (RFC 1035). If the response exceeds this, the TC
       (truncation) bit is set, and the client must retry over TCP.
       With EDNS0, the client advertises a larger buffer (typically
       4096 bytes) via an OPT pseudo-record in the additional section.

    Q: Why does DNS use UDP instead of TCP by default?
    A: UDP is connectionless -- no three-way handshake overhead. A DNS
       query-response is a single round-trip. TCP would add a minimum
       of two extra round-trips (SYN, SYN-ACK, then query, then FIN).
       For HFT, this distinction matters: a DNS lookup over UDP takes
       ~1 RTT; over TCP it takes ~3 RTTs minimum.

    Q: What happens if the transaction ID in the response does not
       match the query?
    A: The resolver discards the response. Transaction ID is a weak
       form of request-response correlation. DNS cache poisoning attacks
       (e.g., Kaminsky attack) exploit the predictability of transaction
       IDs by racing to inject forged responses with guessed IDs.


=============================================================================
SECTION 5: CACHING AND TTL
=============================================================================

Every DNS resource record includes a TTL (Time To Live) field, specified
in seconds. When a resolver caches a record, it decrements the TTL and
evicts the record when TTL reaches zero.

    Client queries "api.exchange.com":
    1. Resolver checks cache -- miss
    2. Walks the hierarchy -- gets answer with TTL=300 (5 minutes)
    3. Caches the answer
    4. Subsequent queries within 5 minutes return the cached answer

    Cache Hit Timeline:
    Time 0s    : Query -> cache miss -> resolve -> cache (TTL=300)
    Time 120s  : Query -> cache hit, remaining TTL=180
    Time 300s  : Cache entry expires
    Time 301s  : Query -> cache miss -> resolve again

Negative Caching (RFC 2308):
    When a name does not exist (NXDOMAIN) or a specific record type
    is absent (NODATA), the resolver caches this negative result.
    The TTL for negative caching comes from the SOA record's MINIMUM
    field (the last field in the SOA RDATA).

    This prevents repeated queries for non-existent names from
    hammering authoritative servers.

    SOA record example:
        example.com. 86400 IN SOA ns1.example.com. admin.example.com. (
            2024010101  ; serial
            3600        ; refresh (1 hour)
            900         ; retry (15 minutes)
            604800      ; expire (7 days)
            300         ; minimum/negative cache TTL (5 minutes)
        )

HFT Relevance:
    - HFT systems resolve all DNS at startup and cache results in-process
    - TTL is irrelevant on the hot path because IPs are hardcoded after
      initial resolution
    - For less critical services (monitoring, logging), resolvers are
      configured with minimum TTL overrides to reduce re-resolution
    - DNS prefetching: resolvers re-query before TTL expires to ensure
      the cache is always warm (Unbound's prefetch option)


=============================================================================
SECTION 6: EDNS(0) -- EXTENSION MECHANISMS FOR DNS
=============================================================================

EDNS0 (RFC 6891) extends DNS beyond the original 512-byte UDP limit by
adding an OPT pseudo-record in the Additional section:

    +-------+--------+---------------------------------------------+
    | Field | Bytes  | Description                                 |
    +-------+--------+---------------------------------------------+
    | NAME  |   1    | 0x00 (root domain)                          |
    | TYPE  |   2    | OPT (type 41)                               |
    | CLASS |   2    | Requestor's UDP payload size (e.g., 4096)   |
    | TTL   |   4    | Extended RCODE and flags (including DO bit) |
    | RDLEN |   2    | Length of RDATA options                      |
    | RDATA |  var   | Option code + option data pairs             |
    +-------+--------+---------------------------------------------+

The DO (DNSSEC OK) bit in the extended flags indicates the resolver
supports DNSSEC-signed responses.

Without EDNS0, large responses (e.g., many AAAA records, DNSSEC
signatures) would always require TCP fallback, adding latency.


=============================================================================
SECTION 7: DNS OVER TCP
=============================================================================

DNS over TCP is used when:
    1. The response is too large for UDP (TC bit set, or > EDNS0 size)
    2. Zone transfers (AXFR/IXFR) between primary and secondary servers
    3. Policy requires TCP (some resolvers enforce TCP for security)

TCP DNS message format prepends a 2-byte length field:

    +--+--+--+--+--+--+--+--+--+
    |  Length (2 bytes, uint16)  |
    +--+--+--+--+--+--+--+--+--+
    |  DNS Message (variable)   |
    +--+--+--+--+--+--+--+--+--+

DNS over TCP adds latency (TCP handshake + TLS if using DoT) but
provides reliability for large responses.

INTERVIEW: Q/A
    Q: When must DNS use TCP instead of UDP?
    A: (1) When the response is truncated (TC bit set). (2) Zone
       transfers (AXFR). (3) When the response exceeds the EDNS0
       advertised buffer size. (4) Some security policies mandate TCP.
       In HFT, TCP fallback for DNS is a latency disaster -- another
       reason to eliminate DNS from the critical path.


=============================================================================
SECTION 8: DNS SECURITY (DNSSEC)
=============================================================================

DNSSEC adds cryptographic authentication to DNS responses:

    +-------------------+-----------------------------------------------+
    | Record            | Purpose                                       |
    +-------------------+-----------------------------------------------+
    | RRSIG             | Signature over an RRset (e.g., all A records  |
    |                   | for a name), signed with zone's private key   |
    | DNSKEY            | Zone's public key for verifying RRSIG          |
    | DS (Delegation    | Hash of child zone's DNSKEY, stored in parent |
    |    Signer)        | zone -- forms the chain of trust               |
    | NSEC / NSEC3      | Authenticated denial of existence (proves a   |
    |                   | name or type does NOT exist)                   |
    +-------------------+-----------------------------------------------+

Chain of Trust:
    Root (.) signs .com DS record
    .com signs example.com DS record
    example.com signs its own A/AAAA/etc. records with RRSIG
    Resolvers validate the chain from a configured trust anchor (root)

DNSSEC does NOT encrypt DNS traffic (that is DNS-over-TLS / DNS-over-HTTPS).
DNSSEC only provides authentication and integrity.

INTERVIEW: Q/A
    Q: Does DNSSEC add latency to DNS resolution?
    A: Yes. DNSSEC responses are larger (RRSIG records, DNSKEY, DS),
       and validation requires the resolver to fetch additional records
       and perform cryptographic operations. This can add 2-10ms per
       validation step. HFT firms generally do not use DNSSEC on the
       hot path -- they hardcode IPs and use private networks where
       DNS spoofing is not a concern.

    Q: What is the difference between NSEC and NSEC3?
    A: NSEC reveals the next existing name in zone order, enabling
       "zone walking" (enumerating all names). NSEC3 uses hashed names
       to prevent enumeration. NSEC3 adds computational overhead.

    Q: How do HFT firms handle DNS in production?
    A: (1) Critical IPs are hardcoded in config files or environment
       variables. (2) Local resolvers (Unbound) with prefetching and
       serve-stale keep the cache warm. (3) DNS is only used for
       non-latency-sensitive operations (monitoring, alerting, CI/CD).
       (4) Some firms use /etc/hosts for exchange gateway IPs.
       (5) Connection pools are established at startup and kept alive,
       so DNS is never on the hot path.
"""

import struct
import socket
import time
import random


# =============================================================================
# DEMO 1: Parse DNS Message Header
# =============================================================================

def demo_1_parse_dns_header():
    """Parse a DNS message header from raw bytes using struct.unpack.

    The DNS header is always 12 bytes:
        - ID:      2 bytes (transaction identifier)
        - Flags:   2 bytes (QR, OPCODE, AA, TC, RD, RA, Z, RCODE)
        - QDCOUNT: 2 bytes (number of questions)
        - ANCOUNT: 2 bytes (number of answer records)
        - NSCOUNT: 2 bytes (number of authority records)
        - ARCOUNT: 2 bytes (number of additional records)
    """
    print("=" * 70)
    print("DEMO 1: Parse DNS Message Header")
    print("=" * 70)

    # Simulate a DNS response header (12 bytes)
    # ID=0xABCD, Flags=0x8180 (response, recursion desired+available, no error)
    # QDCOUNT=1, ANCOUNT=2, NSCOUNT=0, ARCOUNT=1
    raw_header = struct.pack("!HHHHHH",
                             0xABCD,  # ID
                             0x8180,  # Flags
                             1,       # QDCOUNT
                             2,       # ANCOUNT
                             0,       # NSCOUNT
                             1)       # ARCOUNT

    print(f"\n  Raw header bytes ({len(raw_header)} bytes):")
    print(f"    Hex: {raw_header.hex()}")
    print(f"    Bytes: {' '.join(f'{b:02x}' for b in raw_header)}")

    # Unpack the header
    tx_id, flags, qd_count, an_count, ns_count, ar_count = struct.unpack(
        "!HHHHHH", raw_header
    )

    # Decode flags
    qr     = (flags >> 15) & 0x1
    opcode = (flags >> 11) & 0xF
    aa     = (flags >> 10) & 0x1
    tc     = (flags >>  9) & 0x1
    rd     = (flags >>  8) & 0x1
    ra     = (flags >>  7) & 0x1
    z      = (flags >>  4) & 0x7
    rcode  = flags & 0xF

    rcode_names = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL",
                   3: "NXDOMAIN", 4: "NOTIMP", 5: "REFUSED"}

    print(f"\n  Parsed Header:")
    print(f"    Transaction ID : 0x{tx_id:04X}")
    print(f"    QR (type)      : {qr} ({'Response' if qr else 'Query'})")
    print(f"    OPCODE         : {opcode} ({'Standard' if opcode == 0 else 'Other'})")
    print(f"    AA (auth.)     : {aa}")
    print(f"    TC (truncated) : {tc}")
    print(f"    RD (rec. desired): {rd}")
    print(f"    RA (rec. avail.) : {ra}")
    print(f"    Z (reserved)   : {z}")
    print(f"    RCODE          : {rcode} ({rcode_names.get(rcode, 'Unknown')})")
    print(f"    QDCOUNT        : {qd_count}")
    print(f"    ANCOUNT        : {an_count}")
    print(f"    NSCOUNT        : {ns_count}")
    print(f"    ARCOUNT        : {ar_count}")

    # Now parse a query header with different flags
    print(f"\n  --- Parsing a second header (query example) ---")
    query_header = struct.pack("!HHHHHH",
                               0x1234,  # ID
                               0x0100,  # Flags: QR=0, RD=1
                               1,       # 1 question
                               0, 0, 0)

    tx_id2, flags2, qd2, an2, ns2, ar2 = struct.unpack("!HHHHHH", query_header)
    qr2 = (flags2 >> 15) & 0x1
    rd2 = (flags2 >> 8) & 0x1

    print(f"    Transaction ID : 0x{tx_id2:04X}")
    print(f"    QR (type)      : {qr2} ({'Response' if qr2 else 'Query'})")
    print(f"    RD (rec. desired): {rd2}")
    print(f"    Questions      : {qd2}")
    print()


# =============================================================================
# DEMO 2: Build a DNS Query Message by Hand
# =============================================================================

def demo_2_build_dns_query():
    """Construct a complete DNS query message in binary.

    Builds a query for 'example.com' type A (IPv4), class IN.
    Demonstrates QNAME encoding: each label is prefixed by its length,
    terminated by a zero byte.
    """
    print("=" * 70)
    print("DEMO 2: Build a DNS Query Message by Hand")
    print("=" * 70)

    domain = "example.com"

    # --- Header ---
    tx_id = random.randint(0, 0xFFFF)
    flags = 0x0100  # Standard query, recursion desired
    header = struct.pack("!HHHHHH", tx_id, flags, 1, 0, 0, 0)

    # --- Question Section ---
    # Encode QNAME: split by '.', prefix each label with length byte
    qname = b""
    for label in domain.split("."):
        encoded_label = label.encode("ascii")
        qname += struct.pack("!B", len(encoded_label)) + encoded_label
    qname += b"\x00"  # Null terminator

    qtype = 1   # A record
    qclass = 1  # IN (Internet)
    question = qname + struct.pack("!HH", qtype, qclass)

    # --- Full Message ---
    message = header + question

    print(f"\n  Domain          : {domain}")
    print(f"  Transaction ID  : 0x{tx_id:04X}")
    print(f"  Query Type      : A (1)")
    print(f"  Query Class     : IN (1)")
    print(f"\n  QNAME encoding  :")
    print(f"    Labels        : {domain.split('.')}")
    print(f"    Encoded bytes : {qname.hex()}")
    print(f"    Breakdown     :", end="")
    offset = 0
    while offset < len(qname):
        length = qname[offset]
        if length == 0:
            print(f" [00=terminator]", end="")
            break
        label = qname[offset + 1: offset + 1 + length].decode("ascii")
        print(f" [{length:02x}={label}]", end="")
        offset += 1 + length
    print()

    print(f"\n  Full message ({len(message)} bytes):")
    print(f"    Header  ({len(header)} bytes): {header.hex()}")
    print(f"    Question ({len(question)} bytes): {question.hex()}")
    print(f"    Complete: {message.hex()}")

    # Verify message structure
    print(f"\n  Message structure verification:")
    print(f"    Header   : bytes [0:12]   = {len(header)} bytes")
    print(f"    QNAME    : bytes [12:{12+len(qname)}]  = {len(qname)} bytes")
    print(f"    QTYPE    : bytes [{12+len(qname)}:{12+len(qname)+2}]  = 2 bytes")
    print(f"    QCLASS   : bytes [{12+len(qname)+2}:{12+len(qname)+4}]  = 2 bytes")
    print(f"    Total    : {len(message)} bytes")

    # Build a second query for comparison (AAAA record for a longer domain)
    domain2 = "api.exchange.nasdaq.com"
    qname2 = b""
    for label in domain2.split("."):
        qname2 += struct.pack("!B", len(label.encode("ascii"))) + label.encode("ascii")
    qname2 += b"\x00"

    question2 = qname2 + struct.pack("!HH", 28, 1)  # AAAA=28, IN=1
    tx_id2 = random.randint(0, 0xFFFF)
    header2 = struct.pack("!HHHHHH", tx_id2, flags, 1, 0, 0, 0)
    message2 = header2 + question2

    print(f"\n  Second query: {domain2} (AAAA)")
    print(f"    QNAME bytes   : {len(qname2)} (longer domain = more bytes)")
    print(f"    Total message : {len(message2)} bytes")
    print(f"    Size increase : +{len(message2) - len(message)} bytes vs first query")
    print()


# =============================================================================
# DEMO 3: DNS Record Type Reference and Analysis
# =============================================================================

def demo_3_record_type_reference():
    """Display a comprehensive DNS record type reference table and analyze
    record type properties relevant to HFT environments.
    """
    print("=" * 70)
    print("DEMO 3: DNS Record Type Reference and Analysis")
    print("=" * 70)

    # (type_name, type_code, rdata_size_desc, typical_ttl, hft_relevance)
    record_types = [
        ("A",     1,  "4 bytes (IPv4)",            300,   "Critical -- gateway IPs"),
        ("AAAA", 28,  "16 bytes (IPv6)",           300,   "Rare in HFT (IPv4 dominant)"),
        ("CNAME", 5,  "Variable (domain name)",    3600,  "Avoid -- adds extra lookup"),
        ("MX",   15,  "2 + variable (pref + name)", 3600, "Not on hot path"),
        ("NS",    2,  "Variable (domain name)",    86400, "Zone delegation only"),
        ("SOA",   6,  "Variable (7 fields)",       86400, "Zone metadata"),
        ("TXT",  16,  "Variable (up to 255/chunk)", 300,  "Verification, SPF"),
        ("SRV",  33,  "6 + variable (4 fields)",   300,   "Service discovery"),
        ("PTR",  12,  "Variable (domain name)",    3600,  "Reverse DNS lookups"),
        ("OPT",  41,  "Variable (EDNS0)",          0,     "Pseudo-record for EDNS0"),
    ]

    print(f"\n  {'Type':<6} {'Code':>4}  {'RDATA Size':<26} {'Typical TTL':>11}  {'HFT Relevance'}")
    print(f"  {'-'*6} {'-'*4}  {'-'*26} {'-'*11}  {'-'*30}")
    for name, code, size, ttl, relevance in record_types:
        ttl_str = f"{ttl}s" if ttl > 0 else "N/A"
        print(f"  {name:<6} {code:>4}  {size:<26} {ttl_str:>11}  {relevance}")

    # Analysis: response size estimation
    print(f"\n  --- Response Size Estimates ---")
    print(f"  DNS header:                       12 bytes")
    print(f"  Question (example.com, A, IN):   ~21 bytes")
    print(f"  Answer A record:                 ~16 bytes (name + type + class + TTL + rdlen + rdata)")
    print(f"  Answer AAAA record:              ~28 bytes")
    print(f"  Minimal A response:              ~49 bytes")
    print(f"  512-byte UDP limit fits:         ~25 A records")
    print(f"  4096-byte EDNS0 limit fits:      ~250 A records")

    # RCODE reference
    print(f"\n  --- Response Codes (RCODE) ---")
    rcodes = [
        (0, "NOERROR",  "Query completed successfully"),
        (1, "FORMERR",  "Format error in query"),
        (2, "SERVFAIL", "Server failed to process query"),
        (3, "NXDOMAIN", "Domain name does not exist (negative cached)"),
        (4, "NOTIMP",   "Query type not implemented"),
        (5, "REFUSED",  "Server refuses to answer (policy)"),
    ]
    print(f"  {'Code':>4}  {'Name':<10} {'Description'}")
    print(f"  {'-'*4}  {'-'*10} {'-'*45}")
    for code, name, desc in rcodes:
        print(f"  {code:>4}  {name:<10} {desc}")

    # Flag reference
    print(f"\n  --- Common Flag Combinations ---")
    flag_combos = [
        (0x0100, "Standard query (RD=1)"),
        (0x0120, "Standard query (RD=1, AD=1 -- DNSSEC checking)"),
        (0x8180, "Standard response (QR=1, RD=1, RA=1, no error)"),
        (0x8183, "NXDOMAIN response (QR=1, RD=1, RA=1, RCODE=3)"),
        (0x8580, "Authoritative response (QR=1, AA=1, RD=1, RA=1)"),
        (0x8380, "Truncated response (QR=1, TC=1, RD=1, RA=1)"),
    ]
    print(f"  {'Flags':>6}  {'Meaning'}")
    print(f"  {'-'*6}  {'-'*50}")
    for flags_val, meaning in flag_combos:
        print(f"  0x{flags_val:04X}  {meaning}")
    print()


# =============================================================================
# DEMO 4: DNS Resolution Latency Measurement
# =============================================================================

def demo_4_dns_latency_measurement():
    """Measure actual DNS resolution latency for several domains.

    Uses socket.getaddrinfo() which triggers real DNS resolution through
    the system resolver. Demonstrates why HFT firms avoid DNS on the
    critical path.
    """
    print("=" * 70)
    print("DEMO 4: DNS Resolution Latency Measurement")
    print("=" * 70)

    domains = [
        "google.com",
        "amazon.com",
        "cloudflare.com",
        "github.com",
        "example.com",
    ]

    results = []

    print(f"\n  Measuring DNS resolution latency (system resolver)...")
    print(f"  Each domain is resolved twice: first may be cold, second from cache.\n")

    for domain in domains:
        # First resolution (possibly cold cache)
        t_start = time.perf_counter_ns()
        try:
            addrs = socket.getaddrinfo(domain, None, socket.AF_INET, socket.SOCK_STREAM)
            t_end = time.perf_counter_ns()
            elapsed_us = (t_end - t_start) / 1000.0
            ip = addrs[0][4][0] if addrs else "N/A"
            status = "OK"
        except socket.gaierror as e:
            t_end = time.perf_counter_ns()
            elapsed_us = (t_end - t_start) / 1000.0
            ip = "N/A"
            status = f"ERROR: {e}"

        # Second resolution (should be cached)
        t_start2 = time.perf_counter_ns()
        try:
            addrs2 = socket.getaddrinfo(domain, None, socket.AF_INET, socket.SOCK_STREAM)
            t_end2 = time.perf_counter_ns()
            elapsed_us2 = (t_end2 - t_start2) / 1000.0
        except socket.gaierror:
            t_end2 = time.perf_counter_ns()
            elapsed_us2 = (t_end2 - t_start2) / 1000.0

        results.append((domain, ip, elapsed_us, elapsed_us2, status))

    # Display results
    print(f"  {'Domain':<20} {'IP':<16} {'1st (us)':>10} {'2nd (us)':>10} {'Speedup':>8}  Status")
    print(f"  {'-'*20} {'-'*16} {'-'*10} {'-'*10} {'-'*8}  {'-'*10}")

    for domain, ip, t1, t2, status in results:
        speedup = t1 / t2 if t2 > 0 else 0
        print(f"  {domain:<20} {ip:<16} {t1:>10.1f} {t2:>10.1f} {speedup:>7.1f}x  {status}")

    # Summary statistics
    first_times = [r[2] for r in results if r[4] == "OK"]
    second_times = [r[3] for r in results if r[4] == "OK"]

    if first_times:
        print(f"\n  --- Summary ---")
        print(f"  First lookup  -- avg: {sum(first_times)/len(first_times):.1f} us, "
              f"min: {min(first_times):.1f} us, max: {max(first_times):.1f} us")
        print(f"  Second lookup -- avg: {sum(second_times)/len(second_times):.1f} us, "
              f"min: {min(second_times):.1f} us, max: {max(second_times):.1f} us")
        print(f"\n  HFT Context:")
        print(f"    Even cached DNS adds microseconds of jitter.")
        print(f"    At 10Gbps with ~67ns per byte, a {max(first_times):.0f} us DNS")
        print(f"    lookup wastes the equivalent of ~{int(max(first_times)*1000/67)} bytes")
        print(f"    of wire time. This is why HFT firms hardcode IPs.")
    print()


# =============================================================================
# DEMO 5: DNS Caching Simulation with TTL Expiry
# =============================================================================

def demo_5_dns_cache_simulation():
    """Simulate a DNS cache with TTL-based expiry.

    Uses simulated time to demonstrate cache behavior:
    - Cache hits within TTL
    - Cache misses after TTL expires
    - Negative caching (NXDOMAIN)
    - Cache statistics
    """
    print("=" * 70)
    print("DEMO 5: DNS Caching Simulation with TTL Expiry")
    print("=" * 70)

    class DNSCacheEntry:
        """Single cached DNS record."""
        def __init__(self, name, rtype, rdata, ttl, insert_time):
            self.name = name
            self.rtype = rtype
            self.rdata = rdata
            self.ttl = ttl
            self.insert_time = insert_time
            self.is_negative = (rdata is None)  # NXDOMAIN

        def is_expired(self, current_time):
            return (current_time - self.insert_time) >= self.ttl

        def remaining_ttl(self, current_time):
            remaining = self.ttl - (current_time - self.insert_time)
            return max(0, remaining)

    class DNSCache:
        """Simple TTL-based DNS cache."""
        def __init__(self):
            self.cache = {}  # key = (name, rtype)
            self.stats = {"hits": 0, "misses": 0, "expired": 0,
                          "negative_hits": 0, "insertions": 0}

        def lookup(self, name, rtype, current_time):
            key = (name, rtype)
            if key in self.cache:
                entry = self.cache[key]
                if entry.is_expired(current_time):
                    del self.cache[key]
                    self.stats["expired"] += 1
                    self.stats["misses"] += 1
                    return None, "EXPIRED"
                if entry.is_negative:
                    self.stats["negative_hits"] += 1
                    self.stats["hits"] += 1
                    return entry, "NEGATIVE_HIT"
                self.stats["hits"] += 1
                return entry, "HIT"
            self.stats["misses"] += 1
            return None, "MISS"

        def insert(self, name, rtype, rdata, ttl, current_time):
            key = (name, rtype)
            self.cache[key] = DNSCacheEntry(name, rtype, rdata, ttl, current_time)
            self.stats["insertions"] += 1

        def size(self):
            return len(self.cache)

    # --- Simulation ---
    cache = DNSCache()
    sim_time = 0  # Simulated seconds

    # Authoritative data (simulates what upstream resolvers return)
    authoritative = {
        ("api.exchange.com", "A"):      ("198.51.100.10", 300),   # 5-min TTL
        ("feed.marketdata.com", "A"):    ("203.0.113.50", 60),    # 1-min TTL
        ("orders.hft-broker.com", "A"):  ("10.0.1.100", 3600),   # 1-hour TTL
        ("monitoring.internal", "A"):    ("10.0.2.50", 120),      # 2-min TTL
    }

    def resolve(cache, name, rtype, current_time):
        """Simulate DNS resolution with cache."""
        entry, status = cache.lookup(name, rtype, current_time)
        if status in ("HIT", "NEGATIVE_HIT"):
            return entry, status

        # Cache miss or expired -- "query" the authoritative source
        key = (name, rtype)
        if key in authoritative:
            rdata, ttl = authoritative[key]
            cache.insert(name, rtype, rdata, ttl, current_time)
            return cache.cache[key], "RESOLVED"
        else:
            # Negative cache (NXDOMAIN) with 60s TTL
            cache.insert(name, rtype, None, 60, current_time)
            return cache.cache[key], "NXDOMAIN"

    # Simulation timeline
    events = [
        (0,   "api.exchange.com",     "A",  "Initial resolve"),
        (0,   "feed.marketdata.com",  "A",  "Initial resolve"),
        (0,   "nonexistent.fake",     "A",  "Non-existent domain"),
        (10,  "api.exchange.com",     "A",  "Should be cached (TTL=300)"),
        (10,  "feed.marketdata.com",  "A",  "Should be cached (TTL=60)"),
        (30,  "nonexistent.fake",     "A",  "Negative cache hit (TTL=60)"),
        (61,  "feed.marketdata.com",  "A",  "TTL expired (was 60s)"),
        (65,  "nonexistent.fake",     "A",  "Negative cache expired"),
        (120, "api.exchange.com",     "A",  "Still cached (TTL=300)"),
        (301, "api.exchange.com",     "A",  "TTL expired (was 300s)"),
        (301, "orders.hft-broker.com","A",  "First resolve (TTL=3600)"),
        (500, "orders.hft-broker.com","A",  "Still cached (long TTL)"),
    ]

    print(f"\n  {'Time':>4}s  {'Domain':<26} {'Type':<4} {'Result':<13} {'IP/Data':<16} {'Rem.TTL':>7}  Note")
    print(f"  {'-'*4}  {'-'*26} {'-'*4} {'-'*13} {'-'*16} {'-'*7}  {'-'*28}")

    for event_time, name, rtype, note in events:
        entry, status = resolve(cache, name, rtype, event_time)
        if entry and entry.rdata:
            rdata_str = entry.rdata
            rem_ttl = f"{entry.remaining_ttl(event_time)}s"
        elif entry and entry.is_negative:
            rdata_str = "NXDOMAIN"
            rem_ttl = f"{entry.remaining_ttl(event_time)}s"
        else:
            rdata_str = "N/A"
            rem_ttl = "N/A"

        print(f"  {event_time:>4}s  {name:<26} {rtype:<4} {status:<13} {rdata_str:<16} {rem_ttl:>7}  {note}")

    # Cache statistics
    print(f"\n  --- Cache Statistics ---")
    print(f"    Total lookups  : {cache.stats['hits'] + cache.stats['misses']}")
    print(f"    Cache hits     : {cache.stats['hits']}")
    print(f"    Cache misses   : {cache.stats['misses']}")
    print(f"    Expired evicts : {cache.stats['expired']}")
    print(f"    Negative hits  : {cache.stats['negative_hits']}")
    print(f"    Insertions     : {cache.stats['insertions']}")
    print(f"    Current size   : {cache.size()} entries")
    hit_rate = cache.stats['hits'] / (cache.stats['hits'] + cache.stats['misses']) * 100
    print(f"    Hit rate       : {hit_rate:.1f}%")

    print(f"\n  HFT Insight:")
    print(f"    Short TTLs (60s) cause frequent re-resolution and cache churn.")
    print(f"    Long TTLs (3600s) reduce lookups but risk stale data if IPs change.")
    print(f"    HFT solution: resolve once at startup, hardcode IPs, use connection")
    print(f"    pools. If DNS is needed, use local Unbound with 'prefetch: yes' to")
    print(f"    re-resolve at 90% of TTL, keeping the cache perpetually warm.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  DAY 40: DOMAIN NAME SYSTEM (DNS)")
    print("=" * 70 + "\n")

    demo_1_parse_dns_header()
    demo_2_build_dns_query()
    demo_3_record_type_reference()
    demo_4_dns_latency_measurement()
    demo_5_dns_cache_simulation()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. DNS is a hierarchical, distributed naming system (Root -> TLD ->
       Authoritative). Each query can traverse multiple servers, each
       adding a network round-trip of latency. HFT firms eliminate DNS
       from the hot path by hardcoding IPs and pre-resolving at startup.

    2. DNS messages use a compact binary format: 12-byte header followed
       by question, answer, authority, and additional sections. QNAME
       uses length-prefixed labels. Understanding this format is essential
       for writing custom resolvers or packet parsers in HFT systems.

    3. Record types serve different purposes: A/AAAA for addresses, CNAME
       for aliases (avoid in HFT -- adds extra lookups), MX for mail,
       SRV for service discovery. Each CNAME hop multiplies resolution
       latency by adding another full query round-trip.

    4. Caching with TTL is the primary mechanism for reducing DNS latency.
       Negative caching (NXDOMAIN/NODATA) prevents repeated queries for
       non-existent names. HFT firms use aggressive prefetching (re-query
       at 90% TTL) and serve-stale to ensure the cache is always warm.

    5. EDNS0 extends the 512-byte UDP limit to ~4096 bytes, avoiding
       costly TCP fallback. DNS over TCP adds 2+ RTTs of latency from
       the handshake. DNSSEC adds authentication but increases response
       sizes and validation overhead -- rarely used on HFT hot paths.

    6. DNS latency (50-200ms cold, 0.1-5ms cached) is orders of magnitude
       slower than the sub-microsecond latencies HFT firms target. The
       winning strategy: resolve once, cache forever, hardcode IPs for
       critical endpoints, and keep DNS off the critical trading path.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 1035 — Domain Names, Implementation and Specification: the
#   message format, record types, and compression this lesson dissects —
#   https://www.rfc-editor.org/rfc/rfc1035
# - RFC 6891 — EDNS(0): the OPT pseudo-record that advertises larger
#   UDP payloads and carries DNSSEC flags —
#   https://www.rfc-editor.org/rfc/rfc6891
# - RFC 2308 — Negative Caching of DNS Queries: how NXDOMAIN/NODATA are
#   cached using the SOA minimum TTL —
#   https://www.rfc-editor.org/rfc/rfc2308
# - RFC 4033 — DNS Security Introduction and Requirements: the DNSSEC
#   trust model (RRSIG/DNSKEY/DS chain of trust) —
#   https://www.rfc-editor.org/rfc/rfc4033
# =============================================================================

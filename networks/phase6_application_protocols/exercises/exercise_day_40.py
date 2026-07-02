"""
Day 40 - DNS: Domain Name System Internals

=== INSTRUCTIONS ===

This exercise covers the DNS protocol at the wire level -- the kind of
knowledge expected in HFT infrastructure interviews where every microsecond
of name resolution matters.

Topics covered:
  - DNS message header parsing (RFC 1035, Section 4.1.1)
  - QNAME wire-format construction
  - DNS caching with TTL-based expiry
  - Record type classification
  - Resolution latency analysis (cache hit ratio, percentile latencies)

Work through the QUIZ first, then implement each exercise function.
Compare your work against the SOLUTIONS at the bottom.

All code uses Python stdlib only (struct, time, collections, etc.).
"""

import struct
import time
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ SECTION
# ============================================================================

QUIZ = """
Q1: In the DNS hierarchy, which server is contacted FIRST during a fully
    recursive resolution starting from a stub resolver?

    A) The authoritative nameserver for the target domain
    B) The root nameserver
    C) The configured recursive resolver (e.g., ISP or 8.8.8.8)
    D) The TLD nameserver for .com / .net / etc.

Q2: Which DNS record type is used to map a hostname to an IPv6 address?

    A) A (Type 1)
    B) AAAA (Type 28)
    C) CNAME (Type 5)
    D) PTR (Type 12)

Q3: What is the key difference between recursive and iterative DNS queries?

    A) Recursive queries use TCP; iterative queries use UDP
    B) In a recursive query the resolver does all the work and returns
       the final answer; in an iterative query the server returns a
       referral and the client follows it
    C) Iterative queries are encrypted; recursive queries are not
    D) Recursive queries bypass caching; iterative queries always cache

Q4: A DNS record has a TTL of 300 seconds. Which statement is correct?

    A) The record is refreshed every 300 milliseconds
    B) After 300 seconds the cached entry must be discarded or re-queried
    C) The record can never be cached
    D) TTL only applies to authoritative responses, never cached ones

Q5: What problem does EDNS(0) (Extension Mechanisms for DNS) solve?

    A) It encrypts DNS traffic end-to-end
    B) It extends the maximum UDP payload size beyond the original 512-byte
       limit and adds support for additional flags and options
    C) It replaces TCP as the fallback transport for DNS
    D) It adds authentication to zone transfers
"""

# ============================================================================
# QUIZ ANSWERS
# ============================================================================

QUIZ_ANSWERS = """
Q1: C
    The stub resolver on the client always contacts its configured recursive
    resolver first. That recursive resolver then contacts root, TLD, and
    authoritative servers on the client's behalf.

Q2: B
    AAAA records (type 28) hold 128-bit IPv6 addresses. A records (type 1)
    hold 32-bit IPv4 addresses.

Q3: B
    In recursive mode the resolver takes full responsibility for chasing
    referrals until it has a final answer. In iterative mode the server
    returns the best referral it knows and the querying party must follow
    the chain itself. Transport (TCP/UDP) is orthogonal to query mode.

Q4: B
    TTL (Time To Live) is a countdown in seconds. Once elapsed, the cached
    record is stale and must be evicted or refreshed. This is the primary
    mechanism controlling DNS cache freshness.

Q5: B
    The original DNS spec limited UDP messages to 512 bytes. EDNS(0)
    (RFC 6891) uses an OPT pseudo-record to advertise larger buffer sizes
    (commonly 4096 bytes), carry extended RCODE bits, and support options
    like DNSSEC OK (DO) flag and client-subnet (ECS).
"""


# ============================================================================
# EXERCISES
# ============================================================================

def exercise_1(header_hex: str) -> dict:
    """
    Exercise 1: Parse a DNS Header

    A DNS header is exactly 12 bytes (RFC 1035 Section 4.1.1):

        Bytes 0-1:   ID        (16-bit identifier)
        Bytes 2-3:   FLAGS     (QR, Opcode, AA, TC, RD, RA, Z, RCODE)
        Bytes 4-5:   QDCOUNT   (number of questions)
        Bytes 6-7:   ANCOUNT   (number of answer RRs)
        Bytes 8-9:   NSCOUNT   (number of authority RRs)
        Bytes 10-11: ARCOUNT   (number of additional RRs)

    FLAGS decomposition (16 bits, big-endian):
        Bit 15:      QR      (0=query, 1=response)
        Bits 14-11:  Opcode  (0=standard query)
        Bit 10:      AA      (authoritative answer)
        Bit 9:       TC      (truncated)
        Bit 8:       RD      (recursion desired)
        Bit 7:       RA      (recursion available)
        Bits 6-4:    Z       (reserved, must be 0)
        Bits 3-0:    RCODE   (0=no error, 3=NXDOMAIN, etc.)

    Args:
        header_hex: 24-character hex string representing 12 bytes

    Returns:
        dict with keys: id, qr, opcode, aa, tc, rd, ra, rcode,
                        qdcount, ancount, nscount, arcount

    TODO: Implement this function using struct.unpack.
    """
    pass


def exercise_2(domain: str) -> bytes:
    """
    Exercise 2: Build DNS QNAME Wire Format

    In DNS wire format, a domain name like "trade.exchange.com" is encoded as
    a sequence of length-prefixed labels terminated by a zero byte:

        \\x05trade\\x08exchange\\x03com\\x00

    Each label is preceded by a single byte indicating its length.
    The sequence ends with a \\x00 byte (zero-length label = root).

    Label rules:
        - Each label must be 1-63 bytes long
        - Total QNAME must not exceed 255 bytes
        - Trailing dot (if present) should be stripped before encoding

    Args:
        domain: a domain name string, e.g., "api.market-data.hft.com"

    Returns:
        bytes object containing the wire-format QNAME

    Raises:
        ValueError: if any label exceeds 63 bytes or total exceeds 255 bytes

    TODO: Implement this function.
    """
    pass


def exercise_3_cache_class():
    """
    Exercise 3: DNS Cache with TTL Expiry

    Implement a DNSCache class with the following interface:

        cache = DNSCache()
        cache.put(name, record_type, value, ttl_seconds)
        result = cache.get(name, record_type)  -> value or None if expired/missing
        stats = cache.stats()  -> dict with hits, misses, evictions

    Requirements:
        - Store insertion timestamp alongside each entry
        - get() returns None for expired entries and increments evictions count
        - get() on a valid entry increments hits; missing/expired increments misses
        - Support multiple record types per name (e.g., A and AAAA for same host)

    TODO: Implement the DNSCache class below.
    """
    pass


class DNSCache:
    """TODO: Implement this class for exercise 3."""
    pass


def exercise_4(type_code: int) -> str:
    """
    Exercise 4: DNS Record Type Classifier

    Given a DNS record type code (integer), return the human-readable name.

    Standard mappings:
        1  -> "A"
        2  -> "NS"
        5  -> "CNAME"
        6  -> "SOA"
        12 -> "PTR"
        15 -> "MX"
        16 -> "TXT"
        28 -> "AAAA"
        33 -> "SRV"

    If the type code is not in the known set, return "UNKNOWN(<code>)"
    e.g., type_code=99 -> "UNKNOWN(99)"

    In an HFT context, rapid classification of DNS responses matters when
    parsing feed handler connection metadata or monitoring infrastructure
    health via DNS-based service discovery (SRV records).

    Args:
        type_code: integer DNS record type

    Returns:
        string name of the record type

    TODO: Implement this function.
    """
    pass


def exercise_5(queries: list) -> dict:
    """
    Exercise 5: DNS Resolution Latency Analyzer

    Given a list of resolution measurements, compute key performance metrics.

    Each entry is a tuple: (query_name: str, latency_ms: float, cached: bool)

    Return a dict with:
        - "total_queries": int, total number of queries
        - "avg_latency_ms": float, mean latency across all queries (round to 2 decimals)
        - "cache_hit_ratio": float, fraction of queries served from cache (round to 4 decimals)
        - "p50_latency_ms": float, 50th percentile latency (round to 2 decimals)
        - "p99_latency_ms": float, 99th percentile latency (round to 2 decimals)
        - "slowest_query": str, the query name with the highest latency
        - "per_domain_avg": dict mapping each unique query name to its average
                           latency (round to 2 decimals)

    Percentile calculation: use nearest-rank method.
        p = ceil(percentile / 100 * n) - 1  (zero-indexed into sorted list)

    In HFT systems, DNS latency directly impacts connection establishment
    time to exchanges, market data feeds, and co-location services.

    Args:
        queries: list of (query_name, latency_ms, cached) tuples

    Returns:
        dict with the metrics described above

    TODO: Implement this function.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(header_hex: str) -> dict:
    """Solution for Exercise 1: Parse DNS Header."""
    raw = bytes.fromhex(header_hex)
    if len(raw) != 12:
        raise ValueError(f"DNS header must be 12 bytes, got {len(raw)}")

    tid, flags, qdcount, ancount, nscount, arcount = struct.unpack(
        "!6H", raw
    )

    qr     = (flags >> 15) & 0x1
    opcode = (flags >> 11) & 0xF
    aa     = (flags >> 10) & 0x1
    tc     = (flags >> 9)  & 0x1
    rd     = (flags >> 8)  & 0x1
    ra     = (flags >> 7)  & 0x1
    rcode  = flags & 0xF

    return {
        "id":      tid,
        "qr":      qr,
        "opcode":  opcode,
        "aa":      aa,
        "tc":      tc,
        "rd":      rd,
        "ra":      ra,
        "rcode":   rcode,
        "qdcount": qdcount,
        "ancount": ancount,
        "nscount": nscount,
        "arcount": arcount,
    }


def solution_2(domain: str) -> bytes:
    """Solution for Exercise 2: Build DNS QNAME Wire Format."""
    domain = domain.rstrip(".")
    if not domain:
        return b"\x00"

    labels = domain.split(".")
    result = bytearray()

    for label in labels:
        encoded = label.encode("ascii")
        length = len(encoded)
        if length == 0:
            raise ValueError("Empty label in domain name")
        if length > 63:
            raise ValueError(
                f"Label '{label}' exceeds 63-byte limit ({length} bytes)"
            )
        result.append(length)
        result.extend(encoded)

    result.append(0)  # root terminator

    if len(result) > 255:
        raise ValueError(
            f"QNAME exceeds 255-byte limit ({len(result)} bytes)"
        )

    return bytes(result)


class DNSCacheSolution:
    """Solution for Exercise 3: DNS Cache with TTL Expiry."""

    def __init__(self):
        # _store: {(name, record_type): (value, insert_time, ttl)}
        self._store = {}
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def put(self, name: str, record_type: str, value: str, ttl_seconds: int):
        """Insert or update a cache entry with the given TTL."""
        key = (name.lower(), record_type.upper())
        self._store[key] = (value, time.monotonic(), ttl_seconds)

    def get(self, name: str, record_type: str):
        """
        Retrieve a cached value. Returns None if missing or expired.
        Expired entries are evicted on access (lazy eviction).
        """
        key = (name.lower(), record_type.upper())
        entry = self._store.get(key)

        if entry is None:
            self._misses += 1
            return None

        value, insert_time, ttl = entry
        elapsed = time.monotonic() - insert_time

        if elapsed >= ttl:
            del self._store[key]
            self._evictions += 1
            self._misses += 1
            return None

        self._hits += 1
        return value

    def stats(self) -> dict:
        """Return cache performance statistics."""
        return {
            "hits": self._hits,
            "misses": self._misses,
            "evictions": self._evictions,
            "size": len(self._store),
        }


def solution_3_demo():
    """Demonstrate the DNS cache solution."""
    cache = DNSCacheSolution()

    cache.put("api.exchange.com", "A", "10.0.1.50", ttl_seconds=300)
    cache.put("api.exchange.com", "AAAA", "fd00::50", ttl_seconds=300)
    cache.put("feed.market.com", "A", "10.0.2.100", ttl_seconds=60)
    cache.put("stale.example.com", "A", "192.168.1.1", ttl_seconds=0)

    print("=== Exercise 3: DNS Cache with TTL ===")
    print(f"  get(api.exchange.com, A)    = {cache.get('api.exchange.com', 'A')}")
    print(f"  get(api.exchange.com, AAAA) = {cache.get('api.exchange.com', 'AAAA')}")
    print(f"  get(feed.market.com, A)     = {cache.get('feed.market.com', 'A')}")
    print(f"  get(stale.example.com, A)   = {cache.get('stale.example.com', 'A')}")
    print(f"  get(unknown.com, A)         = {cache.get('unknown.com', 'A')}")
    print(f"  stats = {cache.stats()}")
    print()


def solution_4(type_code: int) -> str:
    """Solution for Exercise 4: DNS Record Type Classifier."""
    type_map = {
        1:  "A",
        2:  "NS",
        5:  "CNAME",
        6:  "SOA",
        12: "PTR",
        15: "MX",
        16: "TXT",
        28: "AAAA",
        33: "SRV",
    }
    return type_map.get(type_code, f"UNKNOWN({type_code})")


def solution_5(queries: list) -> dict:
    """Solution for Exercise 5: DNS Resolution Latency Analyzer."""
    import math

    if not queries:
        return {
            "total_queries": 0,
            "avg_latency_ms": 0.0,
            "cache_hit_ratio": 0.0,
            "p50_latency_ms": 0.0,
            "p99_latency_ms": 0.0,
            "slowest_query": "",
            "per_domain_avg": {},
        }

    total = len(queries)
    latencies = [lat for _, lat, _ in queries]
    cached_count = sum(1 for _, _, cached in queries if cached)

    avg_latency = sum(latencies) / total

    sorted_latencies = sorted(latencies)

    def percentile(sorted_data, pct):
        n = len(sorted_data)
        rank = math.ceil(pct / 100.0 * n) - 1
        rank = max(0, min(rank, n - 1))
        return sorted_data[rank]

    p50 = percentile(sorted_latencies, 50)
    p99 = percentile(sorted_latencies, 99)

    slowest_idx = latencies.index(max(latencies))
    slowest_query = queries[slowest_idx][0]

    domain_latencies = defaultdict(list)
    for name, lat, _ in queries:
        domain_latencies[name].append(lat)

    per_domain_avg = {
        name: round(sum(lats) / len(lats), 2)
        for name, lats in domain_latencies.items()
    }

    return {
        "total_queries": total,
        "avg_latency_ms": round(avg_latency, 2),
        "cache_hit_ratio": round(cached_count / total, 4),
        "p50_latency_ms": round(p50, 2),
        "p99_latency_ms": round(p99, 2),
        "slowest_query": slowest_query,
        "per_domain_avg": per_domain_avg,
    }


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("Day 40 - DNS: Domain Name System Internals")
    print("=" * 55)
    print()

    # --- Exercise 1: Parse DNS Header ---
    # Example: a standard recursive query for one question
    #   ID=0xABCD, FLAGS=0x0100 (RD=1), QDCOUNT=1, rest=0
    sample_header = "abcd" "0100" "0001" "0000" "0000" "0000"
    result1 = solution_1(sample_header)
    print("=== Exercise 1: Parse DNS Header ===")
    print(f"  Input (hex): {sample_header}")
    for key, val in result1.items():
        print(f"  {key:>8s}: {val}")
    print()

    # A response header: ID=0x1234, QR=1 RD=1 RA=1, 1 question, 2 answers
    response_header = "1234" "8180" "0001" "0002" "0000" "0000"
    result1b = solution_1(response_header)
    print("  Response header parse:")
    print(f"  Input (hex): {response_header}")
    for key, val in result1b.items():
        print(f"  {key:>8s}: {val}")
    print()

    # --- Exercise 2: Build QNAME ---
    print("=== Exercise 2: Build DNS QNAME Wire Format ===")
    test_domains = [
        "trade.exchange.com",
        "api.market-data.hft.com",
        "a.b.c.d.example.org.",
    ]
    for domain in test_domains:
        qname = solution_2(domain)
        print(f"  {domain:30s} -> {qname.hex()} ({len(qname)} bytes)")
    print()

    # --- Exercise 3: DNS Cache ---
    solution_3_demo()

    # --- Exercise 4: Record Type Classifier ---
    print("=== Exercise 4: DNS Record Type Classifier ===")
    test_codes = [1, 2, 5, 6, 12, 15, 16, 28, 33, 99, 256, 0]
    for code in test_codes:
        print(f"  Type {code:>3d} -> {solution_4(code)}")
    print()

    # --- Exercise 5: Resolution Latency Analyzer ---
    print("=== Exercise 5: Resolution Latency Analyzer ===")
    sample_queries = [
        ("gw.exchange-a.com",  0.45, True),
        ("gw.exchange-a.com",  0.38, True),
        ("gw.exchange-a.com", 12.30, False),
        ("feed.market-b.com",  0.52, True),
        ("feed.market-b.com", 15.70, False),
        ("feed.market-b.com",  0.41, True),
        ("oms.internal.net",   0.22, True),
        ("oms.internal.net",   0.19, True),
        ("oms.internal.net",   8.50, False),
        ("oms.internal.net",   0.25, True),
        ("risk.internal.net", 22.10, False),
        ("risk.internal.net",  0.30, True),
        ("risk.internal.net",  0.28, True),
        ("colo.dc1.hft.com",  45.00, False),
        ("colo.dc1.hft.com",   0.55, True),
        ("colo.dc1.hft.com",   0.48, True),
        ("colo.dc1.hft.com",   0.60, True),
        ("colo.dc1.hft.com",  38.20, False),
        ("colo.dc1.hft.com",   0.42, True),
        ("dns.resolver.isp",   1.10, False),
    ]
    stats = solution_5(sample_queries)
    for key, val in stats.items():
        if key == "per_domain_avg":
            print(f"  {key}:")
            for domain, avg in val.items():
                print(f"    {domain:25s} -> {avg:>8.2f} ms")
        else:
            print(f"  {key:20s}: {val}")
    print()

    print("All solutions executed successfully.")


if __name__ == "__main__":
    main()

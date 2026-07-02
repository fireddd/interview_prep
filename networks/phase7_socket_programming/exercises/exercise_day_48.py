"""
Exercise -- Day 48: Socket Fundamentals
========================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_48.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1. When a process calls socket(AF_INET, SOCK_STREAM, 0), which underlying
    system resource does the kernel allocate to represent that socket?

    (a) A thread ID in the process table
    (b) A file descriptor in the process's file descriptor table
    (c) A dedicated network buffer in userspace
    (d) A named pipe in /tmp

Q2. An HFT matching engine needs to multicast market data updates to many
    subscribers on the same LAN segment with minimal overhead. Which
    combination of address family and socket type is most appropriate?

    (a) AF_UNIX, SOCK_STREAM
    (b) AF_INET, SOCK_STREAM
    (c) AF_INET, SOCK_DGRAM
    (d) AF_INET6, SOCK_STREAM

Q3. What does the function htons() do?

    (a) Converts a 16-bit integer from network byte order to host byte order
    (b) Converts a 16-bit integer from host byte order to network byte order
    (c) Converts a 32-bit IP address from host byte order to network byte order
    (d) Converts a hostname string to a network address

Q4. A co-located trading system uses AF_UNIX sockets for IPC between its
    order gateway and risk engine on the same host. Compared to AF_INET
    over localhost, AF_UNIX provides lower latency primarily because:

    (a) AF_UNIX uses UDP instead of TCP
    (b) AF_UNIX bypasses the full TCP/IP stack (no IP headers, routing, etc.)
    (c) AF_UNIX uses hardware offloading
    (d) AF_UNIX compresses data automatically

Q5. A server calls bind() on a socket to port 9001, then listen(), then
    accept(). The accept() call returns a NEW file descriptor. What does
    this new file descriptor represent?

    (a) A duplicate of the listening socket
    (b) A connected socket specific to one client connection
    (c) A raw socket for the same port
    (d) A file descriptor for logging connection events

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1: (b) -- The socket() syscall returns a file descriptor (a small
    non-negative integer). Sockets are treated as file descriptors in Unix,
    allowing the same read/write/close interface used for files.

Q2: (c) -- AF_INET + SOCK_DGRAM gives UDP, which supports multicast.
    SOCK_STREAM (TCP) is point-to-point and cannot multicast. AF_UNIX is
    local-only. Market data feeds (e.g., via UDP multicast on 239.x.x.x)
    are the standard pattern for exchange dissemination.

Q3: (b) -- htons = Host TO Network Short. It converts a 16-bit value from
    the host's native byte order to network byte order (big-endian). This is
    essential when filling in port numbers in sockaddr_in structures.

Q4: (b) -- AF_UNIX (Unix domain sockets) communicate through kernel buffers
    without constructing IP packets, computing checksums, or traversing the
    IP routing table. This removes several microseconds of overhead that
    matter in latency-sensitive IPC paths.

Q5: (b) -- accept() creates a new connected socket for the specific client.
    The original listening socket remains open to accept further connections.
    Each accepted connection gets its own file descriptor and its own
    send/receive buffers.
"""

import socket
import struct
import errno
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Exercise 1: Create TCP and UDP Sockets, Inspect File Descriptors
# =============================================================================

def exercise_1_inspect_sockets():
    """
    Create one TCP socket (SOCK_STREAM) and one UDP socket (SOCK_DGRAM),
    both using AF_INET. For each socket, capture its file descriptor number,
    address family, and socket type.

    Return a list of two dicts, TCP first, UDP second. Each dict must have:
        "protocol": str     -- "TCP" or "UDP"
        "fd": int           -- the file descriptor number (socket.fileno())
        "family": int       -- the address family constant (e.g. socket.AF_INET)
        "type": int         -- the socket type constant (e.g. socket.SOCK_STREAM)
        "family_name": str  -- "AF_INET"
        "type_name": str    -- "SOCK_STREAM" or "SOCK_DGRAM"

    Close both sockets before returning.

    Hint: use sock.family, sock.type, sock.fileno().
    Note: sock.type may include extra flags on some platforms; mask with
          0xF (sock.type & 0xF) to get the base type.
    """
    # TODO: Implement this function
    pass


def test_exercise_1():
    result = exercise_1_inspect_sockets()
    assert result is not None, "Function returned None"
    assert len(result) == 2, "Expected list of 2 dicts"
    tcp_info, udp_info = result

    assert tcp_info["protocol"] == "TCP"
    assert tcp_info["family"] == socket.AF_INET
    assert tcp_info["type"] & 0xF == socket.SOCK_STREAM
    assert tcp_info["family_name"] == "AF_INET"
    assert tcp_info["type_name"] == "SOCK_STREAM"
    assert isinstance(tcp_info["fd"], int) and tcp_info["fd"] >= 0

    assert udp_info["protocol"] == "UDP"
    assert udp_info["family"] == socket.AF_INET
    assert udp_info["type"] & 0xF == socket.SOCK_DGRAM
    assert udp_info["family_name"] == "AF_INET"
    assert udp_info["type_name"] == "SOCK_DGRAM"
    assert isinstance(udp_info["fd"], int) and udp_info["fd"] >= 0

    assert tcp_info["fd"] != udp_info["fd"], "FDs must differ"
    print("  Exercise 1: PASSED")


# =============================================================================
# Exercise 2: Byte Order Conversion Functions
# =============================================================================

def exercise_2_byte_order_conversions(port, ip_string):
    """
    Demonstrate byte order conversions relevant to socket programming.

    Given:
        port (int):       a 16-bit port number in host byte order (e.g. 9001)
        ip_string (str):  a dotted-decimal IPv4 address (e.g. "192.168.1.10")

    Return a dict with:
        "port_host":       int   -- the original port
        "port_network":    int   -- port converted via socket.htons()
        "port_roundtrip":  int   -- port_network converted back via socket.ntohs()
        "ip_packed":       bytes -- 4-byte packed IP via socket.inet_aton()
        "ip_unpacked":     str   -- dotted-decimal string from ip_packed
                                    via socket.inet_ntoa()
        "ip_host_int":     int   -- the IP as a 32-bit host-order integer
                                    (unpack ip_packed as big-endian '!I',
                                     then convert with socket.ntohl())
        "ip_network_int":  int   -- ip_host_int converted back via socket.htonl()

    All round-trip values must match their originals.
    """
    # TODO: Implement this function
    pass


def test_exercise_2():
    result = exercise_2_byte_order_conversions(9001, "192.168.1.10")
    assert result is not None, "Function returned None"

    assert result["port_host"] == 9001
    assert result["port_network"] == socket.htons(9001)
    assert result["port_roundtrip"] == 9001

    assert result["ip_packed"] == socket.inet_aton("192.168.1.10")
    assert result["ip_unpacked"] == "192.168.1.10"

    packed = socket.inet_aton("192.168.1.10")
    net_int = struct.unpack("!I", packed)[0]
    host_int = socket.ntohl(net_int)
    assert result["ip_host_int"] == host_int
    assert result["ip_network_int"] == socket.htonl(host_int)
    print("  Exercise 2: PASSED")


# =============================================================================
# Exercise 3: Resolve Hostnames with socket.getaddrinfo
# =============================================================================

def exercise_3_resolve_hostname(hostname, port):
    """
    Use socket.getaddrinfo() to resolve a hostname and port, then parse the
    results into a structured list.

    Call socket.getaddrinfo(hostname, port) with no additional arguments so
    that all available address families and socket types are returned.

    Return a list of dicts, one per result. Each dict must have:
        "family":    int  -- address family (e.g. socket.AF_INET)
        "type":      int  -- socket type (e.g. socket.SOCK_STREAM)
        "proto":     int  -- protocol number
        "canonname": str  -- canonical name (may be empty string)
        "address":   str  -- the IP address from the sockaddr tuple
        "port":      int  -- the port number from the sockaddr tuple

    Filter the results to include only AF_INET and AF_INET6 entries.
    Sort the returned list by (family, type).
    """
    # TODO: Implement this function
    pass


def test_exercise_3():
    result = exercise_3_resolve_hostname("localhost", 80)
    assert result is not None, "Function returned None"
    assert isinstance(result, list), "Expected a list"
    assert len(result) > 0, "Expected at least one result"

    for entry in result:
        assert "family" in entry
        assert "type" in entry
        assert "proto" in entry
        assert "canonname" in entry
        assert "address" in entry
        assert "port" in entry
        assert entry["family"] in (socket.AF_INET, socket.AF_INET6)
        assert entry["port"] == 80

    families = [e["family"] for e in result]
    types = [e["type"] for e in result]
    pairs = list(zip(families, types))
    assert pairs == sorted(pairs), "Results must be sorted by (family, type)"
    print("  Exercise 3: PASSED")


# =============================================================================
# Exercise 4: Create Non-Blocking Socket with Error Handling
# =============================================================================

def exercise_4_create_nonblocking_socket(family=socket.AF_INET,
                                         sock_type=socket.SOCK_STREAM):
    """
    Create a socket with the given family and type, configure it as
    non-blocking, and return a tuple of (fd, family, type).

    Requirements:
        1. Create the socket inside a try/except block. If socket creation
           fails (OSError), return the tuple (-1, family, sock_type).
        2. Set the socket to non-blocking mode using sock.setblocking(False).
        3. Enable SO_REUSEADDR on the socket.
        4. Capture fd = sock.fileno(), then detach the socket from the Python
           object using sock.detach() so the caller owns the fd.
        5. Return (fd, family, sock_type).

    The caller is responsible for closing the fd (e.g. via os.close(fd)).

    Why detach? In latency-sensitive code you may want to hand the raw fd to
    a C extension or epoll loop without Python's socket object overhead.
    """
    # TODO: Implement this function
    pass


def test_exercise_4():
    import os

    fd, family, stype = exercise_4_create_nonblocking_socket()
    assert fd >= 0, "Expected a valid file descriptor"
    assert family == socket.AF_INET
    assert stype == socket.SOCK_STREAM

    # Verify the fd is valid by re-wrapping it
    with socket.socket(fileno=fd) as s:
        # Check non-blocking
        assert s.getblocking() is False, "Socket should be non-blocking"
        # Check SO_REUSEADDR
        assert s.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0

    # Test with an invalid family to exercise error handling
    bad_fd, _, _ = exercise_4_create_nonblocking_socket(family=9999)
    assert bad_fd == -1, "Invalid family should return fd=-1"

    print("  Exercise 4: PASSED")


# =============================================================================
# Exercise 5: Manual inet_aton and inet_ntoa
# =============================================================================

def exercise_5_manual_inet_aton(ip_string):
    """
    Convert a dotted-decimal IPv4 string to a 4-byte packed binary
    representation, WITHOUT using socket.inet_aton or socket.inet_pton.

    Steps:
        1. Split the string on '.'
        2. Validate that there are exactly 4 octets.
        3. Convert each octet to an integer; validate each is in [0, 255].
        4. Pack the four integers into 4 bytes in network byte order
           (big-endian), using struct.pack with format '!BBBB'.
        5. Return the 4-byte bytes object.

    Raise ValueError for any invalid input.
    """
    # TODO: Implement this function
    pass


def exercise_5_manual_inet_ntoa(packed_ip):
    """
    Convert a 4-byte packed binary IPv4 address to a dotted-decimal string,
    WITHOUT using socket.inet_ntoa or socket.inet_ntop.

    Steps:
        1. Validate that packed_ip is exactly 4 bytes.
        2. Unpack into four integers using struct.unpack with format '!BBBB'.
        3. Join with '.' and return as a string.

    Raise ValueError if packed_ip is not exactly 4 bytes.
    """
    # TODO: Implement this function
    pass


def test_exercise_5():
    # Test inet_aton
    test_cases = [
        ("0.0.0.0", b"\x00\x00\x00\x00"),
        ("127.0.0.1", b"\x7f\x00\x00\x01"),
        ("192.168.1.10", b"\xc0\xa8\x01\x0a"),
        ("255.255.255.255", b"\xff\xff\xff\xff"),
        ("10.0.0.1", b"\x0a\x00\x00\x01"),
    ]

    for ip_str, expected_packed in test_cases:
        result = exercise_5_manual_inet_aton(ip_str)
        assert result == expected_packed, (
            f"inet_aton('{ip_str}'): got {result!r}, expected {expected_packed!r}"
        )
        assert result == socket.inet_aton(ip_str), (
            f"inet_aton('{ip_str}') does not match socket.inet_aton"
        )

    # Test inet_ntoa
    for expected_str, packed in test_cases:
        result = exercise_5_manual_inet_ntoa(packed)
        assert result == expected_str, (
            f"inet_ntoa({packed!r}): got {result!r}, expected {expected_str!r}"
        )

    # Test round-trip
    for ip_str, _ in test_cases:
        assert exercise_5_manual_inet_ntoa(exercise_5_manual_inet_aton(ip_str)) == ip_str

    # Test error cases
    invalid_inputs = ["256.0.0.1", "1.2.3", "1.2.3.4.5", "abc.def.ghi.jkl", ""]
    for bad_ip in invalid_inputs:
        try:
            exercise_5_manual_inet_aton(bad_ip)
            assert False, f"Should have raised ValueError for '{bad_ip}'"
        except ValueError:
            pass

    try:
        exercise_5_manual_inet_ntoa(b"\x00\x00\x00")
        assert False, "Should have raised ValueError for 3-byte input"
    except ValueError:
        pass

    print("  Exercise 5: PASSED")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_inspect_sockets():
    """Solution for Exercise 1."""
    results = []
    tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        for label, sock in [("TCP", tcp_sock), ("UDP", udp_sock)]:
            base_type = sock.type & 0xF
            if base_type == socket.SOCK_STREAM:
                type_name = "SOCK_STREAM"
            else:
                type_name = "SOCK_DGRAM"

            results.append({
                "protocol": label,
                "fd": sock.fileno(),
                "family": sock.family,
                "type": sock.type,
                "family_name": "AF_INET",
                "type_name": type_name,
            })
    finally:
        tcp_sock.close()
        udp_sock.close()

    return results


def solution_2_byte_order_conversions(port, ip_string):
    """Solution for Exercise 2."""
    port_network = socket.htons(port)
    port_roundtrip = socket.ntohs(port_network)

    ip_packed = socket.inet_aton(ip_string)
    ip_unpacked = socket.inet_ntoa(ip_packed)

    # Unpack as big-endian unsigned 32-bit to get the network-order integer,
    # then convert to host order with ntohl.
    net_int = struct.unpack("!I", ip_packed)[0]
    ip_host_int = socket.ntohl(net_int)
    ip_network_int = socket.htonl(ip_host_int)

    return {
        "port_host": port,
        "port_network": port_network,
        "port_roundtrip": port_roundtrip,
        "ip_packed": ip_packed,
        "ip_unpacked": ip_unpacked,
        "ip_host_int": ip_host_int,
        "ip_network_int": ip_network_int,
    }


def solution_3_resolve_hostname(hostname, port):
    """Solution for Exercise 3."""
    raw = socket.getaddrinfo(hostname, port)
    results = []
    for family, stype, proto, canonname, sockaddr in raw:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        if family == socket.AF_INET:
            address, sa_port = sockaddr
        else:
            address, sa_port = sockaddr[0], sockaddr[1]
        results.append({
            "family": family,
            "type": stype,
            "proto": proto,
            "canonname": canonname,
            "address": address,
            "port": sa_port,
        })
    results.sort(key=lambda e: (e["family"], e["type"]))
    return results


def solution_4_create_nonblocking_socket(family=socket.AF_INET,
                                          sock_type=socket.SOCK_STREAM):
    """Solution for Exercise 4."""
    try:
        sock = socket.socket(family, sock_type)
    except OSError:
        return (-1, family, sock_type)

    sock.setblocking(False)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    fd = sock.fileno()
    sock.detach()
    return (fd, family, sock_type)


def solution_5_manual_inet_aton(ip_string):
    """Solution for Exercise 5 -- manual inet_aton."""
    parts = ip_string.split(".")
    if len(parts) != 4:
        raise ValueError(f"Expected 4 octets, got {len(parts)}: '{ip_string}'")

    octets = []
    for part in parts:
        if not part:
            raise ValueError(f"Empty octet in '{ip_string}'")
        try:
            val = int(part)
        except ValueError:
            raise ValueError(f"Non-integer octet '{part}' in '{ip_string}'")
        if val < 0 or val > 255:
            raise ValueError(f"Octet {val} out of range [0,255] in '{ip_string}'")
        octets.append(val)

    return struct.pack("!BBBB", *octets)


def solution_5_manual_inet_ntoa(packed_ip):
    """Solution for Exercise 5 -- manual inet_ntoa."""
    if len(packed_ip) != 4:
        raise ValueError(
            f"Expected 4 bytes, got {len(packed_ip)}"
        )
    octets = struct.unpack("!BBBB", packed_ip)
    return ".".join(str(o) for o in octets)


# =============================================================================
# Main -- Run and verify all solutions
# =============================================================================

if __name__ == "__main__":
    import os

    print("=" * 60)
    print("Day 48: Socket Fundamentals")
    print("=" * 60)

    # -- Exercise 1 --
    print("\n--- Exercise 1: Inspect TCP/UDP Sockets ---")
    info = solution_1_inspect_sockets()
    for entry in info:
        print(f"  {entry['protocol']:>3s}: fd={entry['fd']}, "
              f"family={entry['family_name']}, type={entry['type_name']}")

    # -- Exercise 2 --
    print("\n--- Exercise 2: Byte Order Conversions ---")
    conv = solution_2_byte_order_conversions(9001, "192.168.1.10")
    print(f"  Port {conv['port_host']} -> network order: {conv['port_network']}")
    print(f"  Round-trip port: {conv['port_roundtrip']}")
    print(f"  IP packed: {conv['ip_packed']!r}")
    print(f"  IP unpacked: {conv['ip_unpacked']}")
    print(f"  IP as host int: {conv['ip_host_int']}")
    print(f"  IP as network int: {conv['ip_network_int']}")

    # -- Exercise 3 --
    print("\n--- Exercise 3: Resolve 'localhost' port 80 ---")
    resolved = solution_3_resolve_hostname("localhost", 80)
    for entry in resolved:
        fam = "IPv4" if entry["family"] == socket.AF_INET else "IPv6"
        print(f"  {fam}: {entry['address']}:{entry['port']} "
              f"type={entry['type']} proto={entry['proto']}")

    # -- Exercise 4 --
    print("\n--- Exercise 4: Non-Blocking Socket ---")
    fd, fam, st = solution_4_create_nonblocking_socket()
    print(f"  Created fd={fd}, family={fam}, type={st}")
    with socket.socket(fileno=fd) as s:
        print(f"  Blocking: {s.getblocking()}")
        print(f"  SO_REUSEADDR: {s.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)}")

    bad_fd, _, _ = solution_4_create_nonblocking_socket(family=9999)
    print(f"  Invalid family -> fd={bad_fd} (expected -1)")

    # -- Exercise 5 --
    print("\n--- Exercise 5: Manual inet_aton / inet_ntoa ---")
    test_ips = ["0.0.0.0", "127.0.0.1", "192.168.1.10", "255.255.255.255"]
    for ip in test_ips:
        packed = solution_5_manual_inet_aton(ip)
        back = solution_5_manual_inet_ntoa(packed)
        status = "OK" if back == ip else "FAIL"
        print(f"  {ip:>15s} -> {packed.hex()} -> {back:>15s}  [{status}]")

    # -- Run tests against TODO functions if they are implemented --
    print("\n" + "=" * 60)
    print("Running tests against exercise functions...")
    print("=" * 60)

    tests = [
        ("Exercise 1", test_exercise_1),
        ("Exercise 2", test_exercise_2),
        ("Exercise 3", test_exercise_3),
        ("Exercise 4", test_exercise_4),
        ("Exercise 5", test_exercise_5),
    ]

    for name, test_fn in tests:
        try:
            test_fn()
        except (AssertionError, TypeError, AttributeError) as e:
            print(f"  {name}: NOT YET IMPLEMENTED -- {e}")
        except Exception as e:
            print(f"  {name}: ERROR -- {type(e).__name__}: {e}")

    print("\nDone.")

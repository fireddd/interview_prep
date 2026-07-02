"""
Exercise -- Day 51: Socket Internals
======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_51.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When a process calls socket(), the kernel creates three interconnected
    structures. Which set is correct?
    A) struct inode, struct dentry, struct page
    B) struct file, struct socket, struct sock
    C) struct task_struct, struct mm_struct, struct vm_area_struct
    D) struct sk_buff, struct net_device, struct dst_entry

Q2: Why does the sk_buff structure maintain headroom before the data pointer?
    A) To store checksums computed by the NIC hardware
    B) To allow each protocol layer to prepend its header via skb_push()
       without copying the entire packet
    C) To align the packet data to page boundaries for DMA
    D) To cache frequently accessed fields for the hot path

Q3: What is NAPI's role in Linux network packet processing?
    A) It provides a userspace API for raw socket access
    B) It handles DNS resolution for network sockets
    C) It switches from interrupt-driven to polling mode under high packet
       rates, amortizing interrupt overhead across multiple packets
    D) It encrypts packets before they reach the TCP/IP stack

Q4: When a process sets SO_RCVBUF to 65536 bytes, what receive buffer size
    does the kernel actually allocate?
    A) 65536 bytes exactly as requested
    B) 131072 bytes -- the kernel doubles the value to account for
       sk_buff metadata overhead
    C) 32768 bytes -- the kernel halves it for safety
    D) The nearest page-aligned size (65536 rounded up to 69632)

Q5: In an HFT trading system, why is creating sockets in the hot path
    (per-order or per-signal) a critical performance mistake?
    A) Sockets use too much memory (several MB each)
    B) Socket creation involves multiple kernel allocations (struct file,
       struct socket, struct sock), VFS inode setup, and file descriptor
       table insertion -- all requiring syscalls and potential locks
    C) The kernel limits each process to 16 sockets
    D) Sockets must be registered with the exchange before use

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  socket() creates: struct file (VFS layer, gives an fd), struct socket
        (BSD socket abstraction with type/state/ops), and struct sock (the
        protocol-specific "network socket" with buffers, timers, congestion
        state). The file is added to the process's fd table, linking
        VFS operations to network I/O.

Q2 = B  sk_buff uses skb_reserve() to leave headroom at allocation time.
        As the packet moves down the stack (TCP -> IP -> Ethernet), each
        layer calls skb_push() to prepend its header into the reserved
        space. This avoids copying the payload -- a critical optimization
        when the kernel processes millions of packets per second.

Q3 = C  NAPI (New API) starts in interrupt mode. When the first packet
        arrives, the NIC raises an IRQ. The handler disables further
        interrupts for that queue and schedules a NAPI poll. The poll
        function processes up to a budget of packets (default 64) per
        cycle. When the queue drains, interrupts are re-enabled. This
        prevents interrupt livelock under high load.

Q4 = B  The kernel doubles the SO_RCVBUF value (see net/core/sock.c,
        sk_rcvbuf = 2 * val). The extra space accounts for struct sk_buff
        overhead, skb_shared_info, and alignment. This is why
        /proc/sys/net/core/rmem_max is the cap on the doubled value.
        setsockopt(SO_RCVBUF) sets val, getsockopt returns 2*val.

Q5 = B  Each socket() syscall triggers: (1) kmem_cache_alloc for struct
        sock, (2) inode allocation in sockfs, (3) struct file allocation,
        (4) fd table slot search and insertion, (5) protocol-specific
        initialization. This path takes locks (fd table lock, inode lock)
        and may sleep on memory allocation. In HFT, sockets should be
        pre-created during initialization and reused via connection pools.
"""

import socket
import time
import struct
import os
import sys
import errno
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Analyze Socket Creation Overhead
# =============================================================================
def exercise_1():
    """
    TODO: Measure the overhead of creating and closing sockets.

    Steps:
        1. Create 1000 TCP (AF_INET, SOCK_STREAM) sockets, timing the total.
        2. Create 1000 UDP (AF_INET, SOCK_DGRAM) sockets, timing the total.
        3. Create 1000 Unix domain (AF_UNIX, SOCK_STREAM) sockets, timing the total.
        4. Close all sockets after each batch (include close time in measurement).
        5. Return a dict with:
            - "tcp_us_per_socket": average microseconds per TCP socket create+close
            - "udp_us_per_socket": average microseconds per UDP socket create+close
            - "unix_us_per_socket": average microseconds per Unix socket create+close
            - "fastest": name of fastest type ("tcp", "udp", or "unix")
            - "hft_verdict": string explaining why socket creation in the hot path is bad

    Hint: Use time.perf_counter() for high-resolution timing.
    """
    pass


# =============================================================================
# EXERCISE 2: Socket Buffer Inspection
# =============================================================================
def exercise_2():
    """
    TODO: Explore how the kernel handles SO_RCVBUF and SO_SNDBUF.

    Steps:
        1. Create a TCP socket.
        2. Read the default SO_RCVBUF and SO_SNDBUF values using getsockopt().
        3. Set SO_RCVBUF to several values: 4096, 32768, 65536, 262144, 1048576.
           For each, call setsockopt then getsockopt and record both the
           requested value and the actual value the kernel reports.
        4. Do the same for SO_SNDBUF.
        5. Return a dict with:
            - "default_rcvbuf": default receive buffer size
            - "default_sndbuf": default send buffer size
            - "rcvbuf_results": list of (requested, actual) tuples
            - "sndbuf_results": list of (requested, actual) tuples
            - "doubling_observed": bool -- True if actual is consistently ~2x requested
            - "max_rcvbuf_set": the largest actual rcvbuf achieved

    Note: The kernel may cap values at rmem_max/wmem_max. On macOS the
    doubling behavior differs from Linux, but the capping is still observable.
    """
    pass


# =============================================================================
# EXERCISE 3: Simulate sk_buff Operations
# =============================================================================
def exercise_3():
    """
    TODO: Simulate the sk_buff data pointer operations using a bytearray.

    The real sk_buff has: head, data, tail, end pointers.
    - skb_reserve(n): advances data and tail by n (creates headroom)
    - skb_put(n): advances tail by n (adds data at the end)
    - skb_push(n): decrements data by n (prepends header)
    - skb_pull(n): advances data by n (strips header on receive)

    Steps:
        1. Create a bytearray of 1500 bytes (simulating MTU-sized buffer).
        2. Initialize head=0, data=0, tail=0, end=1500.
        3. skb_reserve(128) -- reserve headroom for all headers.
        4. skb_put(100) -- application writes 100 bytes of payload.
        5. skb_push(20) -- TCP prepends a 20-byte header.
        6. skb_push(20) -- IP prepends a 20-byte header.
        7. skb_push(14) -- Ethernet prepends a 14-byte header.

        Then simulate the receive side:
        8. skb_pull(14) -- strip Ethernet header.
        9. skb_pull(20) -- strip IP header.
        10. skb_pull(20) -- strip TCP header.

        After each operation, record (head, data, tail, end, headroom, data_len, tailroom).

        Return a dict with:
            - "operations": list of operation names
            - "states": list of dicts with keys head, data, tail, end,
              headroom, data_len, tailroom after each operation
            - "final_payload_offset": data pointer after all pulls
            - "final_payload_len": remaining data length after all pulls
    """
    pass


# =============================================================================
# EXERCISE 4: Socket Option Auditor for HFT
# =============================================================================
def exercise_4():
    """
    TODO: Build a socket option auditor that checks HFT-critical settings.

    Steps:
        1. Create a TCP socket.
        2. Read and report these socket options:
            - SO_RCVBUF, SO_SNDBUF (buffer sizes)
            - SO_REUSEADDR (address reuse)
            - SO_KEEPALIVE (keepalive probes)
            - TCP_NODELAY (Nagle's algorithm)
            - SO_LINGER (linger on close)
            - SO_RCVTIMEO, SO_SNDTIMEO (timeouts)
        3. For each option, provide:
            - current value
            - recommended HFT value
            - whether the current value matches the recommendation
        4. Apply all HFT-recommended settings and re-read to confirm.
        5. Return a dict with:
            - "before": dict of option_name -> current_value
            - "recommendations": dict of option_name -> recommended_value
            - "after": dict of option_name -> value after applying recommendations
            - "all_optimal": bool -- True if all settings match after applying

    HFT recommendations:
        - TCP_NODELAY = 1 (disable Nagle, always)
        - SO_RCVBUF = 212992 or higher (large receive buffer)
        - SO_SNDBUF = 212992 or higher (large send buffer)
        - SO_REUSEADDR = 1 (fast restart)
        - SO_KEEPALIVE = 0 (unnecessary overhead for HFT)
        - SO_LINGER = off (non-blocking close)
    """
    pass


# =============================================================================
# EXERCISE 5: Socket Type Creation Cost Comparison
# =============================================================================
def exercise_5():
    """
    TODO: Detailed comparison of socket creation costs across types and families.

    Steps:
        1. For each socket type below, create and close it 2000 times,
           measuring each individual create+close cycle (not just the batch):
            - TCP IPv4: socket(AF_INET, SOCK_STREAM)
            - UDP IPv4: socket(AF_INET, SOCK_DGRAM)
            - TCP IPv6: socket(AF_INET6, SOCK_STREAM)
            - UDP IPv6: socket(AF_INET6, SOCK_DGRAM)
            - Unix stream: socket(AF_UNIX, SOCK_STREAM)
            - Unix datagram: socket(AF_UNIX, SOCK_DGRAM)
        2. For each type, compute: min, max, mean, median, p99 latency in microseconds.
        3. Return a dict with:
            - "results": dict mapping type name to stats dict
            - "ranking": list of type names sorted fastest to slowest by median
            - "p99_warning": list of types where p99 > 2 * median (jitter risk)
            - "recommendation": string with HFT recommendation

    Hint: Use sorted() on the per-socket times list to compute percentiles.
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """Measure socket creation overhead across types."""
    count = 1000
    results = {}

    for name, family, stype in [
        ("tcp", socket.AF_INET, socket.SOCK_STREAM),
        ("udp", socket.AF_INET, socket.SOCK_DGRAM),
        ("unix", socket.AF_UNIX, socket.SOCK_STREAM),
    ]:
        sockets = []
        t0 = time.perf_counter()
        for _ in range(count):
            s = socket.socket(family, stype)
            sockets.append(s)
        for s in sockets:
            s.close()
        elapsed = time.perf_counter() - t0
        results[name] = (elapsed / count) * 1e6  # microseconds

    fastest = min(results, key=results.get)

    result = {
        "tcp_us_per_socket": round(results["tcp"], 2),
        "udp_us_per_socket": round(results["udp"], 2),
        "unix_us_per_socket": round(results["unix"], 2),
        "fastest": fastest,
        "hft_verdict": (
            "Socket creation requires multiple kernel allocations "
            "(struct file, struct socket, struct sock), VFS inode setup, "
            "and fd table insertion. At {:.1f}-{:.1f} us per socket, creating "
            "sockets in the hot path would add unacceptable jitter. "
            "Pre-allocate all sockets during initialization.".format(
                min(results.values()), max(results.values())
            )
        ),
    }

    print(f"  Socket creation overhead ({count} sockets each):")
    for name in ["tcp", "udp", "unix"]:
        print(f"    {name.upper():>6}: {results[name]:>8.2f} us/socket")
    print(f"  Fastest: {fastest.upper()}")
    print(f"\n  HFT verdict: {result['hft_verdict']}")
    return result


def solution_2():
    """Socket buffer inspection -- requested vs actual."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        default_rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        default_sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)

        test_sizes = [4096, 32768, 65536, 262144, 1048576]
        rcvbuf_results = []
        sndbuf_results = []

        for size in test_sizes:
            # Test SO_RCVBUF
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
                actual = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
                rcvbuf_results.append((size, actual))
            except OSError:
                rcvbuf_results.append((size, -1))

            # Test SO_SNDBUF
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, size)
                actual = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
                sndbuf_results.append((size, actual))
            except OSError:
                sndbuf_results.append((size, -1))

        # Check if doubling is observed (Linux doubles, macOS may not)
        doubling_observed = False
        valid_rcv = [(r, a) for r, a in rcvbuf_results if a > 0]
        if valid_rcv:
            ratios = [a / r for r, a in valid_rcv]
            doubling_observed = all(1.8 <= ratio <= 2.2 for ratio in ratios)

        max_rcvbuf = max(a for _, a in rcvbuf_results if a > 0)

        result = {
            "default_rcvbuf": default_rcvbuf,
            "default_sndbuf": default_sndbuf,
            "rcvbuf_results": rcvbuf_results,
            "sndbuf_results": sndbuf_results,
            "doubling_observed": doubling_observed,
            "max_rcvbuf_set": max_rcvbuf,
        }

        print(f"  Default SO_RCVBUF: {default_rcvbuf:>10} bytes")
        print(f"  Default SO_SNDBUF: {default_sndbuf:>10} bytes")
        print(f"\n  SO_RCVBUF requested vs actual:")
        for requested, actual in rcvbuf_results:
            ratio = actual / requested if requested > 0 else 0
            print(f"    Requested: {requested:>10}  Actual: {actual:>10}  "
                  f"Ratio: {ratio:.2f}x")
        print(f"\n  SO_SNDBUF requested vs actual:")
        for requested, actual in sndbuf_results:
            ratio = actual / requested if requested > 0 else 0
            print(f"    Requested: {requested:>10}  Actual: {actual:>10}  "
                  f"Ratio: {ratio:.2f}x")
        print(f"\n  Doubling observed (Linux behavior): {doubling_observed}")
        print(f"  Max SO_RCVBUF achieved: {max_rcvbuf} bytes")
        return result
    finally:
        sock.close()


def solution_3():
    """Simulate sk_buff pointer operations."""
    buf_size = 1500
    buf = bytearray(buf_size)

    head = 0
    data = 0
    tail = 0
    end = buf_size

    operations = []
    states = []

    def record(op_name):
        headroom = data - head
        data_len = tail - data
        tailroom = end - tail
        operations.append(op_name)
        states.append({
            "head": head, "data": data, "tail": tail, "end": end,
            "headroom": headroom, "data_len": data_len, "tailroom": tailroom,
        })

    record("initial")

    # skb_reserve(128) -- reserve headroom for all protocol headers
    data += 128
    tail += 128
    record("skb_reserve(128)")

    # skb_put(100) -- add 100 bytes of application payload
    tail += 100
    record("skb_put(100) -- payload")

    # Now simulate sending: each layer prepends its header

    # skb_push(20) -- TCP header
    data -= 20
    record("skb_push(20) -- TCP header")

    # skb_push(20) -- IP header
    data -= 20
    record("skb_push(20) -- IP header")

    # skb_push(14) -- Ethernet header
    data -= 14
    record("skb_push(14) -- Ethernet header")

    # Now simulate receiving: strip headers in order

    # skb_pull(14) -- strip Ethernet
    data += 14
    record("skb_pull(14) -- strip Ethernet")

    # skb_pull(20) -- strip IP
    data += 20
    record("skb_pull(20) -- strip IP")

    # skb_pull(20) -- strip TCP
    data += 20
    record("skb_pull(20) -- strip TCP")

    result = {
        "operations": operations,
        "states": states,
        "final_payload_offset": data,
        "final_payload_len": tail - data,
    }

    print("  sk_buff simulation (1500-byte buffer):")
    print(f"  {'Operation':<32} {'head':>5} {'data':>5} {'tail':>5} {'end':>5} "
          f"{'hdroom':>7} {'datlen':>7} {'tlroom':>7}")
    print("  " + "-" * 85)
    for op, st in zip(operations, states):
        print(f"  {op:<32} {st['head']:>5} {st['data']:>5} {st['tail']:>5} "
              f"{st['end']:>5} {st['headroom']:>7} {st['data_len']:>7} "
              f"{st['tailroom']:>7}")

    print(f"\n  After full round-trip:")
    print(f"    Payload starts at offset {data} (same as after reserve)")
    print(f"    Payload length: {tail - data} bytes")
    print(f"    Key insight: No data was copied! Headers were prepended/stripped")
    print(f"    by simply adjusting the data pointer within the headroom.")
    return result


def solution_4():
    """Socket option auditor for HFT."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        # Define options to check with their levels, names, and HFT recommendations
        hft_recommendations = {
            "TCP_NODELAY": {
                "level": socket.IPPROTO_TCP,
                "optname": socket.TCP_NODELAY,
                "recommended": 1,
                "reason": "Disable Nagle -- send immediately, never coalesce",
            },
            "SO_RCVBUF": {
                "level": socket.SOL_SOCKET,
                "optname": socket.SO_RCVBUF,
                "recommended": 212992,
                "reason": "Large receive buffer to absorb bursts",
            },
            "SO_SNDBUF": {
                "level": socket.SOL_SOCKET,
                "optname": socket.SO_SNDBUF,
                "recommended": 212992,
                "reason": "Large send buffer for write throughput",
            },
            "SO_REUSEADDR": {
                "level": socket.SOL_SOCKET,
                "optname": socket.SO_REUSEADDR,
                "recommended": 1,
                "reason": "Allow fast restart without TIME_WAIT blocking bind",
            },
            "SO_KEEPALIVE": {
                "level": socket.SOL_SOCKET,
                "optname": socket.SO_KEEPALIVE,
                "recommended": 0,
                "reason": "Unnecessary periodic probes add jitter",
            },
        }

        # Read current values
        before = {}
        for name, opt in hft_recommendations.items():
            before[name] = sock.getsockopt(opt["level"], opt["optname"])

        recommendations = {name: opt["recommended"]
                           for name, opt in hft_recommendations.items()}

        # Apply HFT settings
        for name, opt in hft_recommendations.items():
            try:
                sock.setsockopt(opt["level"], opt["optname"], opt["recommended"])
            except OSError as e:
                pass  # Some options may be capped by system limits

        # Set SO_LINGER to off (struct linger with l_onoff=0, l_linger=0)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                        struct.pack("ii", 0, 0))

        # Read after values
        after = {}
        for name, opt in hft_recommendations.items():
            after[name] = sock.getsockopt(opt["level"], opt["optname"])

        # Check if values meet recommendations.
        # Note: on macOS, getsockopt may return 4 for boolean options set to 1.
        # Treat any nonzero value as "enabled" for boolean options.
        boolean_opts = {"TCP_NODELAY", "SO_REUSEADDR", "SO_KEEPALIVE"}
        all_optimal = True
        for name in hft_recommendations:
            rec = recommendations[name]
            actual = after[name]
            if name in ("SO_RCVBUF", "SO_SNDBUF"):
                if actual < rec:
                    all_optimal = False
            elif name in boolean_opts:
                if bool(actual) != bool(rec):
                    all_optimal = False
            else:
                if actual != rec:
                    all_optimal = False

        result = {
            "before": before,
            "recommendations": recommendations,
            "after": after,
            "all_optimal": all_optimal,
        }

        print("  HFT Socket Option Audit:")
        print(f"  {'Option':<16} {'Before':>10} {'Recommended':>12} {'After':>10} {'Status':<8}")
        print("  " + "-" * 60)
        for name in hft_recommendations:
            rec = recommendations[name]
            bval = before[name]
            aval = after[name]
            if name in ("SO_RCVBUF", "SO_SNDBUF"):
                ok = aval >= rec
            else:
                ok = aval == rec
            status = "OK" if ok else "CHECK"
            print(f"  {name:<16} {bval:>10} {rec:>12} {aval:>10} {status:<8}")

        print(f"\n  All settings optimal: {all_optimal}")
        for name, opt in hft_recommendations.items():
            print(f"    {name}: {opt['reason']}")
        return result
    finally:
        sock.close()


def solution_5():
    """Detailed socket creation cost comparison."""
    iterations = 2000

    socket_types = {
        "tcp_ipv4": (socket.AF_INET, socket.SOCK_STREAM),
        "udp_ipv4": (socket.AF_INET, socket.SOCK_DGRAM),
        "tcp_ipv6": (socket.AF_INET6, socket.SOCK_STREAM),
        "udp_ipv6": (socket.AF_INET6, socket.SOCK_DGRAM),
        "unix_stream": (socket.AF_UNIX, socket.SOCK_STREAM),
        "unix_dgram": (socket.AF_UNIX, socket.SOCK_DGRAM),
    }

    results = {}
    for name, (family, stype) in socket_types.items():
        times = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            s = socket.socket(family, stype)
            s.close()
            elapsed_us = (time.perf_counter() - t0) * 1e6
            times.append(elapsed_us)

        times.sort()
        n = len(times)
        mean_val = sum(times) / n
        median_val = times[n // 2]
        p99_val = times[int(n * 0.99)]

        results[name] = {
            "min_us": round(times[0], 2),
            "max_us": round(times[-1], 2),
            "mean_us": round(mean_val, 2),
            "median_us": round(median_val, 2),
            "p99_us": round(p99_val, 2),
        }

    ranking = sorted(results.keys(), key=lambda k: results[k]["median_us"])
    p99_warning = [
        name for name, stats in results.items()
        if stats["p99_us"] > 2 * stats["median_us"]
    ]

    recommendation = (
        "Pre-create all sockets during initialization. UDP sockets are "
        "typically fastest to create, but ALL socket creation is too slow "
        "for the hot path. Use connection pools for TCP. For UDP market data, "
        "create sockets once at startup and bind to specific cores."
    )

    result = {
        "results": results,
        "ranking": ranking,
        "p99_warning": p99_warning,
        "recommendation": recommendation,
    }

    print(f"  Socket creation cost ({iterations} iterations each):")
    print(f"  {'Type':<14} {'Min':>8} {'Median':>8} {'Mean':>8} {'P99':>8} {'Max':>8}  (us)")
    print("  " + "-" * 62)
    for name in ranking:
        s = results[name]
        flag = " !" if name in p99_warning else ""
        print(f"  {name:<14} {s['min_us']:>8.2f} {s['median_us']:>8.2f} "
              f"{s['mean_us']:>8.2f} {s['p99_us']:>8.2f} {s['max_us']:>8.2f}{flag}")

    print(f"\n  Ranking (fastest to slowest by median): {ranking}")
    if p99_warning:
        print(f"  P99 jitter warning (p99 > 2x median): {p99_warning}")
    else:
        print(f"  No P99 jitter warnings.")
    print(f"\n  Recommendation: {recommendation}")
    return result


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 51: SOCKET INTERNALS")
    print("=" * 60)

    print("\n--- Solution 1: Socket Creation Overhead ---")
    solution_1()

    print("\n--- Solution 2: Socket Buffer Inspection ---")
    solution_2()

    print("\n--- Solution 3: sk_buff Operations Simulation ---")
    solution_3()

    print("\n--- Solution 4: HFT Socket Option Auditor ---")
    solution_4()

    print("\n--- Solution 5: Socket Type Creation Cost ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")

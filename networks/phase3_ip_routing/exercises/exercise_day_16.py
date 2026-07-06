"""
Exercise: Day 16 - Subnetting and CIDR
Bitwise IPv4 subnet math: CIDR parsing, membership tests,
VLSM allocation, supernetting, and rapid-fire drills for
HFT infrastructure interviews.
"""
import struct
import socket
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS
# ============================================================
QUIZ = [
    {"question": "A host has IP 10.45.200.19/21. How many usable hosts?",
     "options": ["A) 2046", "B) 2048", "C) 510", "D) 8190"],
     "answer": "A",
     "explanation": "/21 -> 11 host bits -> 2^11-2 = 2046 usable."},
    {"question": "What is the subnet mask for /26?",
     "options": ["A) 255.255.255.128", "B) 255.255.255.192",
                 "C) 255.255.255.224", "D) 255.255.255.240"],
     "answer": "B",
     "explanation": "26 ones then 6 zeros. Last octet=11000000=192."},
    {"question": "VLSM: subnets for 100,50,25,10 hosts from /24. Allocate which first?",
     "options": ["A) 10-host (smallest)", "B) 100-host (largest)",
                 "C) Any order", "D) 50-host (median)"],
     "answer": "B",
     "explanation": "VLSM allocates largest first to maintain alignment."},
    {"question": "Four /26s (192.168.1.0-192) summarize to?",
     "options": ["A) 192.168.1.0/24", "B) 192.168.1.0/25",
                 "C) 192.168.1.0/23", "D) 192.168.1.0/22"],
     "answer": "A",
     "explanation": "4 x 64 = 256 addresses = one /24 on boundary."},
    {"question": "HFT VLAN needs exactly 14 usable IPs. Best prefix?",
     "options": ["A) /27 (30 usable)", "B) /28 (14 usable)",
                 "C) /29 (6 usable)", "D) /24 (254 usable)"],
     "answer": "B",
     "explanation": "/28=16 total-2=14 usable. Tight subnets reduce ARP jitter."},
]

# ============================================================
# EXERCISES
# ============================================================
def _ip2int(s):
    return struct.unpack("!I", socket.inet_aton(s))[0]

def _int2ip(n):
    return socket.inet_ntoa(struct.pack("!I", n))

def _parse(cidr):
    ip, pfx = cidr.split("/")
    return _ip2int(ip), int(pfx)

def _mask(pfx):
    return (0xFFFFFFFF << (32 - pfx)) & 0xFFFFFFFF if pfx else 0


# ---- Exercise 1: Subnet properties from CIDR ----
def subnet_properties(cidr):
    """Return dict with 'network','broadcast','usable_hosts','subnet_mask'
    from a CIDR string like '192.168.1.100/24'. Use bitwise ops."""
    pass  # TODO


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def subnet_properties_solution(cidr):
    ip, pfx = _parse(cidr)
    m = _mask(pfx)
    net = ip & m
    bcast = net | (~m & 0xFFFFFFFF)
    hbits = 32 - pfx
    usable = 0 if hbits == 0 else (2 if hbits == 1 else (1 << hbits) - 2)
    return {"network": _int2ip(net), "broadcast": _int2ip(bcast),
            "usable_hosts": usable, "subnet_mask": _int2ip(m)}


# ---- Exercise 2: IP-in-subnet membership ----
def ip_in_subnet(ip_str, cidr):
    """Return True if ip_str belongs to the subnet given by cidr.
    Example: ip_in_subnet('10.0.1.55','10.0.1.0/24') -> True"""
    pass  # TODO

def ip_in_subnet_solution(ip_str, cidr):
    ip = _ip2int(ip_str)
    sip, pfx = _parse(cidr)
    if pfx == 0:
        return True
    m = _mask(pfx)
    return (ip & m) == (sip & m)


# ---- Exercise 3: VLSM allocation ----
def vlsm_allocate(base_cidr, host_counts):
    """Allocate subnets from base_cidr for each host count (largest first).
    Return list of CIDR strings in original order. Raises ValueError if
    space is insufficient.
    Example: vlsm_allocate('192.168.0.0/24',[100,50,25,10])
    -> ['192.168.0.0/25','192.168.0.128/26','192.168.0.192/27','192.168.0.224/28']"""
    pass  # TODO

def vlsm_allocate_solution(base_cidr, host_counts):
    bip, bpfx = _parse(base_cidr)
    base_net = bip & _mask(bpfx)
    end = base_net + (1 << (32 - bpfx))
    indexed = sorted(enumerate(host_counts), key=lambda x: -x[1])
    results = [None] * len(host_counts)
    cur = base_net
    for idx, cnt in indexed:
        hbits = 0
        while (1 << hbits) < cnt + 2:
            hbits += 1
        blk = 1 << hbits
        if cur % blk:
            cur = ((cur // blk) + 1) * blk
        if cur + blk > end:
            raise ValueError(f"Insufficient space for {cnt} hosts")
        results[idx] = f"{_int2ip(cur)}/{32 - hbits}"
        cur += blk
    return results


# ---- Exercise 4: Supernetting ----
def supernet(cidrs):
    """Find smallest single CIDR supernet covering all input subnets.
    Example: supernet(['192.168.1.0/26','192.168.1.64/26',
    '192.168.1.128/26','192.168.1.192/26']) -> '192.168.1.0/24'"""
    pass  # TODO

def supernet_solution(cidrs):
    if not cidrs:
        raise ValueError("Empty list")
    lo, hi = 0xFFFFFFFF, 0
    for c in cidrs:
        ip, pfx = _parse(c)
        if pfx == 0:
            return "0.0.0.0/0"
        m = _mask(pfx)
        net = ip & m
        lo, hi = min(lo, net), max(hi, net | (~m & 0xFFFFFFFF))
    for p in range(32, -1, -1):
        if p == 0:
            return "0.0.0.0/0"
        m = _mask(p)
        cn = lo & m
        if cn <= lo and cn + (1 << (32 - p)) - 1 >= hi:
            return f"{_int2ip(cn)}/{p}"
    return "0.0.0.0/0"


# ---- Exercise 5: Rapid-fire subnet quiz ----
def subnet_rapid_fire(ip_cidr):
    """Speed drill: return dict with network, broadcast, first_usable,
    last_usable, prefix, num_addresses, subnet_mask, wildcard.
    Example: subnet_rapid_fire('172.16.35.17/20')
    -> {'network':'172.16.32.0','broadcast':'172.16.47.255',...}"""
    pass  # TODO

def subnet_rapid_fire_solution(ip_cidr):
    ip, pfx = _parse(ip_cidr)
    m = _mask(pfx)
    wc = ~m & 0xFFFFFFFF
    net = ip & m
    bcast = net | wc
    first = net if pfx >= 31 else net + 1
    last = bcast if pfx >= 31 else bcast - 1
    return {"network": _int2ip(net), "broadcast": _int2ip(bcast),
            "first_usable": _int2ip(first), "last_usable": _int2ip(last),
            "prefix": pfx, "num_addresses": 1 << (32 - pfx),
            "subnet_mask": _int2ip(m), "wildcard": _int2ip(wc)}

# ============================================================
# SELF-TEST
# ============================================================
if __name__ == "__main__":
    import sys

    def _eq(label, got, want):
        ok = got == want
        tag = "PASS" if ok else "FAIL"
        print(f"  {tag}: {label}")
        if not ok:
            print(f"    expected {want}\n    got      {got}")
        return ok

    if "--no-quiz" not in sys.argv and sys.stdin.isatty():
        print("=" * 60 + "\nQUIZ: Subnetting and CIDR\n" + "=" * 60)
        score = 0
        for i, q in enumerate(QUIZ, 1):
            print(f"\nQ{i}: {q['question']}")
            for o in q["options"]:
                print(f"  {o}")
            ans = input("Answer (A/B/C/D): ").strip().upper()
            if ans == q["answer"]:
                print("  Correct!")
                score += 1
            else:
                print(f"  Wrong -> {q['answer']}")
            print(f"  {q['explanation']}")
        print(f"\nScore: {score}/{len(QUIZ)}")

    print("\n" + "=" * 60 + "\nEXERCISE VERIFICATION\n" + "=" * 60)
    p = f = 0

    print("\n-- Ex1: subnet_properties --")
    for cidr, want in [
        ("192.168.1.100/24", {"network": "192.168.1.0", "broadcast": "192.168.1.255",
                              "usable_hosts": 254, "subnet_mask": "255.255.255.0"}),
        ("10.0.0.1/8", {"network": "10.0.0.0", "broadcast": "10.255.255.255",
                        "usable_hosts": 16777214, "subnet_mask": "255.0.0.0"}),
        ("172.16.35.17/20", {"network": "172.16.32.0", "broadcast": "172.16.47.255",
                             "usable_hosts": 4094, "subnet_mask": "255.255.240.0"}),
    ]:
        (p if _eq(cidr, subnet_properties_solution(cidr), want) else f, locals().__setitem__(
            "p" if _eq(cidr, subnet_properties_solution(cidr), want) else "f", None))

    # Recount properly
    p = f = 0
    for cidr, want in [
        ("192.168.1.100/24", {"network": "192.168.1.0", "broadcast": "192.168.1.255",
                              "usable_hosts": 254, "subnet_mask": "255.255.255.0"}),
        ("10.0.0.1/8", {"network": "10.0.0.0", "broadcast": "10.255.255.255",
                        "usable_hosts": 16777214, "subnet_mask": "255.0.0.0"}),
        ("172.16.35.17/20", {"network": "172.16.32.0", "broadcast": "172.16.47.255",
                             "usable_hosts": 4094, "subnet_mask": "255.255.240.0"}),
    ]:
        if subnet_properties_solution(cidr) == want:
            p += 1
        else:
            f += 1

    print("\n-- Ex2: ip_in_subnet --")
    for ip, cidr, want in [("10.0.1.55", "10.0.1.0/24", True),
                           ("10.0.2.1", "10.0.1.0/24", False),
                           ("172.16.5.1", "172.16.4.0/22", True),
                           ("172.16.8.1", "172.16.4.0/22", False),
                           ("192.168.1.1", "0.0.0.0/0", True)]:
        r = ip_in_subnet_solution(ip, cidr) == want
        print(f"  {'PASS' if r else 'FAIL'}: {ip} in {cidr} -> {want}")
        p, f = (p + 1, f) if r else (p, f + 1)

    print("\n-- Ex3: vlsm_allocate --")
    r = vlsm_allocate_solution("192.168.0.0/24", [100, 50, 25, 10])
    w = ["192.168.0.0/25", "192.168.0.128/26", "192.168.0.192/27", "192.168.0.224/28"]
    ok = r == w
    print(f"  {'PASS' if ok else 'FAIL'}: [100,50,25,10] -> {r}")
    p, f = (p + 1, f) if ok else (p, f + 1)

    r2 = vlsm_allocate_solution("10.0.0.0/22", [10, 200, 50])
    w2 = ["10.0.1.64/28", "10.0.0.0/24", "10.0.1.0/26"]
    ok2 = r2 == w2
    print(f"  {'PASS' if ok2 else 'FAIL'}: [10,200,50] -> {r2}")
    p, f = (p + 1, f) if ok2 else (p, f + 1)

    try:
        vlsm_allocate_solution("192.168.0.0/28", [100])
        print("  FAIL: should raise ValueError")
        f += 1
    except ValueError:
        print("  PASS: ValueError on overflow")
        p += 1

    print("\n-- Ex4: supernet --")
    for nets, want in [
        (["192.168.1.0/26", "192.168.1.64/26",
          "192.168.1.128/26", "192.168.1.192/26"], "192.168.1.0/24"),
        (["10.0.0.0/24", "10.0.1.0/24"], "10.0.0.0/23"),
        (["172.16.0.0/24", "172.16.1.0/24",
          "172.16.2.0/24", "172.16.3.0/24"], "172.16.0.0/22"),
    ]:
        r = supernet_solution(nets)
        ok = r == want
        print(f"  {'PASS' if ok else 'FAIL'}: {nets[0]}... -> {r}")
        p, f = (p + 1, f) if ok else (p, f + 1)

    print("\n-- Ex5: subnet_rapid_fire --")
    for ip_c, want in [
        ("172.16.35.17/20",
         {"network": "172.16.32.0", "broadcast": "172.16.47.255",
          "first_usable": "172.16.32.1", "last_usable": "172.16.47.254",
          "prefix": 20, "num_addresses": 4096,
          "subnet_mask": "255.255.240.0", "wildcard": "0.0.15.255"}),
        ("10.200.77.3/13",
         {"network": "10.200.0.0", "broadcast": "10.207.255.255",
          "first_usable": "10.200.0.1", "last_usable": "10.207.255.254",
          "prefix": 13, "num_addresses": 524288,
          "subnet_mask": "255.248.0.0", "wildcard": "0.7.255.255"}),
    ]:
        r = subnet_rapid_fire_solution(ip_c)
        ok = r == want
        print(f"  {'PASS' if ok else 'FAIL'}: {ip_c}")
        p, f = (p + 1, f) if ok else (p, f + 1)

    total = p + f
    print(f"\n{'=' * 60}\nResults: {p}/{total} passed")
    if f:
        print(f"{f} FAILED")
    else:
        print("All exercises verified.")
    print("=" * 60)

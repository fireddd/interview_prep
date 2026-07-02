"""
Exercise -- Bonus 07: XDP Deep Dive
=====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_07.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: At which point in the Linux networking stack does an XDP program execute?
    A) After sk_buff allocation, just before the protocol handler (like tc/BPF)
    B) In the NIC driver's NAPI poll loop, BEFORE any sk_buff allocation --
       the program receives the raw DMA buffer (xdp_buff) directly
    C) In userspace, via a raw socket opened with AF_XDP and SO_ATTACH_BPF
    D) Inside the TCP/IP stack, between the IP and transport layers

Q2: XDP_DROP vs iptables -j DROP on the same traffic -- which is faster?
    A) iptables is faster -- Netfilter runs optimized kernel code
    B) Roughly equivalent -- both drop in kernel before userspace copy
    C) XDP_DROP is ~10-20x faster -- drops in NIC driver before sk_buff
       alloc, skipping the entire networking stack
    D) XDP_DROP is ~2x faster -- skips only Netfilter but still allocs sk_buff

Q3: How does AF_XDP achieve zero-copy packet delivery to userspace?
    A) By mapping the NIC's PCIe BAR directly into userspace via VFIO
    B) Via UMEM shared memory + four lock-free ring buffers (Fill, RX, TX,
       Completion) -- kernel DMAs directly into UMEM frames that userspace
       already has mapped
    C) By using splice() to move pages from kernel socket buffer to userspace
    D) By using io_uring IORING_OP_RECV with pre-registered buffers

Q4: Native vs Generic XDP mode -- what is the key tradeoff?
    A) Native runs in NIC driver (~24 Mpps) but needs driver support; generic
       runs post-sk_buff (~5 Mpps) and works on any NIC but loses pre-sk_buff
       performance
    B) Native only works on Intel NICs; generic works on all vendors
    C) Native cannot use BPF maps; generic has full map support
    D) Generic is faster via SmartNIC offload; native runs on host CPU

Q5: When should a team choose XDP over DPDK?
    A) When they need absolute lowest latency -- DPDK is always slower
    B) When they need kernel coexistence (SSH, monitoring, ARP still work),
       want to avoid dedicating cores to poll-mode drivers, and can tolerate
       slightly higher latency than full kernel-bypass
    C) When processing above 100 Gbps -- XDP scales better than DPDK
    D) When the app needs TCP termination -- XDP has a built-in TCP stack

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  XDP hooks into the NIC driver's NAPI poll loop, executing on the raw
        DMA buffer (xdp_buff) before sk_buff allocation (~200-300 ns saved).

Q2 = C  XDP_DROP discards in the NIC driver before sk_buff alloc, protocol
        parsing, or Netfilter. Benchmarks: ~24 Mpps XDP vs ~1-2 Mpps iptables.

Q3 = B  UMEM is a contiguous block divided into frames, mmap'd into both kernel
        and userspace. Fill ring provides empty frames, RX delivers received
        packets, TX submits outbound frames, Completion signals TX done.

Q4 = A  Native (XDP_FLAGS_DRV_MODE) runs pre-sk_buff at ~24 Mpps but needs
        driver ndo_bpf support. Generic (XDP_FLAGS_SKB_MODE) works everywhere
        at ~5 Mpps. Offloaded mode pushes BPF to SmartNIC (~40+ Mpps).

Q5 = B  DPDK takes full NIC ownership via UIO/VFIO -- no SSH, no monitoring,
        dedicated poll-mode cores. XDP cooperates with the kernel stack. DPDK
        remains best for 100+ Gbps or sub-microsecond latency requirements.
"""

import collections
import random
import time

# XDP action constants

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

XDP_ABORTED, XDP_DROP, XDP_PASS, XDP_TX, XDP_REDIRECT = 0, 1, 2, 3, 4
XDP_ACTION_NAMES = {0: "XDP_ABORTED", 1: "XDP_DROP", 2: "XDP_PASS",
                    3: "XDP_TX", 4: "XDP_REDIRECT"}


# =============================================================================
# EXERCISE 1: XDP Packet Classifier
# =============================================================================
def exercise_1():
    """
    TODO: Classify 500 packets (random.seed(42)) into XDP actions.
    Packet: {"src_ip", "dst_ip", "dst_port", "proto"}.
    Sources: ["10.0.0.1","10.0.0.2","172.16.0.1","192.168.1.100","8.8.8.8"]
    Ports: [22, 53, 80, 443, 8080, 9090]. Protos: ["TCP","UDP","ICMP"].

    Rules (first match wins):
      1. ICMP -> DROP    2. src 10.0.0.* + port 22 -> DROP
      3. port 443 -> REDIRECT    4. port 53 + UDP -> TX    5. else -> PASS
    On exception -> ABORTED.

    Return: {"XDP_DROP": n, "XDP_PASS": n, ...} (only counts > 0)
    """
    pass


# =============================================================================
# EXERCISE 2: AF_XDP Ring Buffer Simulator
# =============================================================================
def exercise_2():
    """
    TODO: Simulate AF_XDP zero-copy ring buffer lifecycle.
    NUM_FRAMES=256, RING_SIZE=64, RX_BATCH=16, TX_BATCH=8, CYCLES=50.
    random.seed(99) for 70/30 forward-vs-consume decision.

    Each cycle: (1) fill: free_pool -> Fill ring, (2) kernel RX: Fill -> RX,
    (3) userspace poll: RX -> 70% TX / 30% free_pool, (4) kernel TX: TX ->
    Completion, (5) reclaim: Completion -> free_pool.

    Return: {"total_rx_packets", "total_tx_packets", "total_consumed",
             "total_reclaimed", "frames_in_free_pool", "frame_reuse_count"}
    """
    pass


# =============================================================================
# EXERCISE 3: XDP Firewall Rule Engine
# =============================================================================
def exercise_3():
    """
    TODO: Priority-ordered firewall. 1000 packets (random.seed(77)).
    Sources: ["10.0.0.1","10.0.0.99","172.16.0.5","192.168.1.50","8.8.4.4"]
    Ports: [22,53,80,443,8080,9999]. Protos: ["TCP","UDP","ICMP"].

    Rules (priority order): p1: src=10.0.0.99->DROP, p2: ICMP->DROP,
    p3: TCP:22->REDIRECT, p4: TCP:443->PASS, p5: UDP:53->TX, p10: *->DROP.
    Match = all non-None fields match packet.

    Return: {"rule_hits":{id:count}, "action_dist":{name:count},
             "total_packets":1000}
    """
    pass


# =============================================================================
# EXERCISE 4: BPF Map Implementations
# =============================================================================
def exercise_4():
    """
    TODO: Implement PerCPUArray (lock-free counters, size=5, cpus=4) and
    LRUHashMap (bounded OrderedDict, max=64 entries, LRU eviction).

    Process 500 packets (random.seed(55)):
    src_ip from 10.0.0.1-20, ports [80,443,22,53,8080], protos [TCP,UDP].
    Action: port 22->DROP, 443->REDIRECT, else->PASS.
    Increment PerCPUArray[action] on random cpu. Track flows in LRU map
    keyed by "src_ip:port:proto".

    Return: {"action_totals":{name:count}, "per_cpu_breakdown":{name:[c0..c3]},
             "flow_table_size":int, "top_5_flows":[(key,count),...],
             "eviction_count":int}
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

def solution_1():
    """XDP packet classifier."""
    random.seed(42)
    SRC = ["10.0.0.1", "10.0.0.2", "172.16.0.1", "192.168.1.100", "8.8.8.8"]
    PORTS = [22, 53, 80, 443, 8080, 9090]
    pkts = [{"src_ip": random.choice(SRC), "dst_ip": random.choice(["192.168.1.1", "10.0.0.5", "172.16.0.50"]),
             "dst_port": random.choice(PORTS), "proto": random.choice(["TCP", "UDP", "ICMP"])} for _ in range(500)]

    def classify(p):
        try:
            if p["proto"] == "ICMP": return XDP_DROP
            if p["src_ip"].startswith("10.0.0.") and p["dst_port"] == 22: return XDP_DROP
            if p["dst_port"] == 443: return XDP_REDIRECT
            if p["dst_port"] == 53 and p["proto"] == "UDP": return XDP_TX
            return XDP_PASS
        except Exception:
            return XDP_ABORTED

    counts = {}
    for p in pkts:
        name = XDP_ACTION_NAMES[classify(p)]
        counts[name] = counts.get(name, 0) + 1

    print("  XDP Packet Classifier (500 packets):")
    for name in ["XDP_DROP", "XDP_PASS", "XDP_TX", "XDP_REDIRECT"]:
        c = counts.get(name, 0)
        if c: print(f"    {name:<16} {c:>4} ({c/5:.1f}%)")
    return counts


def solution_2():
    """AF_XDP ring buffer lifecycle simulator."""
    NUM_FRAMES, RING_SIZE, RX_BATCH, TX_BATCH, CYCLES = 256, 64, 16, 8, 50
    random.seed(99)
    free_pool = list(range(NUM_FRAMES))
    fill, rx, tx, comp = (collections.deque() for _ in range(4))
    total_rx = total_tx = total_consumed = total_reclaimed = reuse = 0

    for _ in range(CYCLES):
        # 1. Userspace: free -> fill
        n = min(RING_SIZE - len(fill), len(free_pool))
        for _ in range(n):
            fill.append(free_pool.pop(0)); reuse += 1
        # 2. Kernel RX: fill -> rx
        n = min(RX_BATCH, len(fill), RING_SIZE - len(rx))
        for _ in range(n):
            rx.append(fill.popleft()); total_rx += 1
        # 3. Userspace poll: rx -> tx or free
        batch = list(rx); rx.clear()
        for f in batch:
            if random.random() < 0.70 and len(tx) < RING_SIZE:
                tx.append(f)
            else:
                free_pool.append(f); total_consumed += 1
        # 4. Kernel TX: tx -> comp
        n = min(TX_BATCH, len(tx), RING_SIZE - len(comp))
        for _ in range(n):
            comp.append(tx.popleft()); total_tx += 1
        # 5. Reclaim: comp -> free
        while comp:
            free_pool.append(comp.popleft()); total_reclaimed += 1

    result = {"total_rx_packets": total_rx, "total_tx_packets": total_tx,
              "total_consumed": total_consumed, "total_reclaimed": total_reclaimed,
              "frames_in_free_pool": len(free_pool), "frame_reuse_count": reuse}
    print("  AF_XDP Ring Buffer Simulation:")
    for k, v in result.items():
        print(f"    {k:<22} {v:>6}")
    print("    Lifecycle: free->Fill->[RX]->RX->[userspace]->TX->[TX]->Comp->[reclaim]->free")
    return result


def solution_3():
    """XDP firewall rule engine."""
    rules = [
        {"id": 1, "priority": 1, "src_ip": "10.0.0.99", "proto": None, "dst_port": None, "action": XDP_DROP},
        {"id": 2, "priority": 2, "src_ip": None, "proto": "ICMP", "dst_port": None, "action": XDP_DROP},
        {"id": 3, "priority": 3, "src_ip": None, "proto": "TCP", "dst_port": 22, "action": XDP_REDIRECT},
        {"id": 4, "priority": 4, "src_ip": None, "proto": "TCP", "dst_port": 443, "action": XDP_PASS},
        {"id": 5, "priority": 5, "src_ip": None, "proto": "UDP", "dst_port": 53, "action": XDP_TX},
        {"id": 6, "priority": 10, "src_ip": None, "proto": None, "dst_port": None, "action": XDP_DROP},
    ]
    rules.sort(key=lambda r: r["priority"])

    random.seed(77)
    SRC = ["10.0.0.1", "10.0.0.99", "172.16.0.5", "192.168.1.50", "8.8.4.4"]
    pkts = [{"src_ip": random.choice(SRC), "dst_port": random.choice([22, 53, 80, 443, 8080, 9999]),
             "proto": random.choice(["TCP", "UDP", "ICMP"])} for _ in range(1000)]

    def matches(r, p):
        return ((r["src_ip"] is None or r["src_ip"] == p["src_ip"]) and
                (r["proto"] is None or r["proto"] == p["proto"]) and
                (r["dst_port"] is None or r["dst_port"] == p["dst_port"]))

    hits = {r["id"]: 0 for r in rules}
    action_dist = {}
    for p in pkts:
        for r in rules:
            if matches(r, p):
                hits[r["id"]] += 1
                n = XDP_ACTION_NAMES[r["action"]]
                action_dist[n] = action_dist.get(n, 0) + 1
                break

    result = {"rule_hits": hits, "action_dist": action_dist, "total_packets": 1000}
    print("  XDP Firewall (1000 packets):")
    for r in rules:
        print(f"    Rule {r['id']} (p={r['priority']:<2}): {XDP_ACTION_NAMES[r['action']]:<14} hits={hits[r['id']]}")
    print(f"    Actions: {action_dist}")
    return result


def solution_4():
    """BPF map implementations: PerCPUArray and LRUHashMap."""

    class PerCPUArray:
        def __init__(self, size, num_cpus):
            self._data = [[0] * size for _ in range(num_cpus)]
            self._size, self._cpus = size, num_cpus
        def increment(self, idx, cpu, val=1): self._data[cpu][idx] += val
        def get_total(self, idx): return sum(self._data[c][idx] for c in range(self._cpus))
        def get_per_cpu(self, idx): return [self._data[c][idx] for c in range(self._cpus)]

    class LRUHashMap:
        def __init__(self, cap):
            self._map, self._cap, self.eviction_count = collections.OrderedDict(), cap, 0
        def lookup(self, k):
            if k in self._map: self._map.move_to_end(k); return self._map[k]
            return None
        def update(self, k, v):
            if k in self._map: self._map.move_to_end(k); self._map[k] = v
            else:
                if len(self._map) >= self._cap: self._map.popitem(last=False); self.eviction_count += 1
                self._map[k] = v
        def __len__(self): return len(self._map)
        def items(self): return list(self._map.items())

    ctr = PerCPUArray(5, 4)
    flows = LRUHashMap(64)
    random.seed(55)
    SRC = ["10.0.0." + str(i) for i in range(1, 21)]
    for _ in range(500):
        src, port = random.choice(SRC), random.choice([80, 443, 22, 53, 8080])
        proto, cpu = random.choice(["TCP", "UDP"]), random.randint(0, 3)
        action = XDP_DROP if port == 22 else (XDP_REDIRECT if port == 443 else XDP_PASS)
        ctr.increment(action, cpu)
        key = f"{src}:{port}:{proto}"
        v = flows.lookup(key)
        flows.update(key, (v or 0) + 1)

    names = {0: "XDP_ABORTED", 1: "XDP_DROP", 2: "XDP_PASS", 3: "XDP_TX", 4: "XDP_REDIRECT"}
    action_totals, per_cpu = {}, {}
    for i in range(5):
        t = ctr.get_total(i)
        if t > 0: action_totals[names[i]] = t; per_cpu[names[i]] = ctr.get_per_cpu(i)
    top5 = sorted(flows.items(), key=lambda x: x[1], reverse=True)[:5]

    result = {"action_totals": action_totals, "per_cpu_breakdown": per_cpu,
              "flow_table_size": len(flows), "top_5_flows": top5,
              "eviction_count": flows.eviction_count}
    print("  BPF Maps (500 packets):")
    print(f"    PerCPUArray totals: {action_totals}")
    for n, cpus in per_cpu.items():
        print(f"      {n}: {cpus}")
    print(f"    LRU flow table: {len(flows)} entries, {flows.eviction_count} evictions")
    print(f"    Top 5 flows: {top5}")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 07: XDP DEEP DIVE")
    print("=" * 60)

    print("\n--- Solution 1: XDP Packet Classifier ---")
    solution_1()
    print("\n--- Solution 2: AF_XDP Ring Buffer Simulator ---")
    solution_2()
    print("\n--- Solution 3: XDP Firewall Rule Engine ---")
    solution_3()
    print("\n--- Solution 4: BPF Map Implementations ---")
    solution_4()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")

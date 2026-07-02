"""
Back-of-Envelope Estimation for HFT Interviews
================================================

Why estimation matters in HFT interviews:
    Quantitative trading firms test estimation because it reveals how you
    reason under uncertainty -- the same skill used when designing low-latency
    systems. Can you quickly determine whether a proposed architecture will
    fit in cache? Whether a feed handler can keep up with peak message rates?
    Whether a network link has enough bandwidth? Getting these wrong by 10x
    means the difference between a profitable strategy and a blown latency
    budget.

The framework:
    1. IDENTIFY UNITS - What are you solving for? (bytes, messages/sec, ns)
    2. ESTIMATE COMPONENTS - Break into measurable pieces you know or can bound
    3. MULTIPLY / ADD - Combine components with arithmetic
    4. SANITY CHECK - Does the answer pass the smell test? Compare to known
       reference points. Check order of magnitude against intuition.

Common estimation traps:
    - Forgetting protocol overhead (TCP/IP headers, FIX tags, framing bytes)
    - Confusing bits and bytes (network speeds in bits, memory in bytes)
    - Ignoring tail latency (p99 vs average can differ by 10-100x)
    - Wrong order of magnitude (us vs ms vs ns -- each is 1000x apart)
    - Assuming uniform load (market open/close can be 10-50x average)
    - Neglecting cache effects (random access vs sequential changes everything)
    - Forgetting kernel overhead (syscalls, context switches, interrupts)
"""

import random
import textwrap


# ---------------------------------------------------------------------------
# Reference numbers every HFT engineer should know
# ---------------------------------------------------------------------------

HFT_REFERENCE_NUMBERS = {
    "CPU Cache & Memory": {
        "Cache line size": "64 bytes",
        "L1 cache latency": "~1 ns (4 cycles @ 4 GHz)",
        "L1 cache size": "32-48 KB per core",
        "L2 cache latency": "~4 ns",
        "L2 cache size": "256 KB - 1 MB per core",
        "L3 cache latency": "~12 ns",
        "L3 cache size": "2-3 MB per core (30-50 MB total)",
        "DRAM latency": "~60-100 ns",
        "TLB miss penalty": "~50 ns (page walk)",
        "Memory bandwidth (per socket)": "~100-200 GB/s (DDR5)",
        "Huge page size": "2 MB (default large) or 1 GB",
        "Page size (standard)": "4 KB",
        "CAS (compare-and-swap)": "~5-15 ns uncontended",
    },
    "Networking": {
        "Ethernet MTU": "1500 bytes",
        "TCP/IP header overhead": "~54 bytes (14 Eth + 20 IP + 20 TCP)",
        "UDP/IP header overhead": "~42 bytes (14 Eth + 20 IP + 8 UDP)",
        "1 GbE line rate": "125 MB/s",
        "10 GbE line rate": "1.25 GB/s",
        "25 GbE line rate": "3.125 GB/s",
        "40 GbE line rate": "5 GB/s",
        "100 GbE line rate": "12.5 GB/s",
        "Colo rack RTT": "~1-5 us",
        "Same datacenter RTT": "~50-500 us",
        "Speed of light in fiber": "~5 us/km (2/3 c)",
        "Speed of light in vacuum/microwave": "~3.3 us/km",
        "Chicago to NJ (fiber)": "~4.0 ms one-way",
        "Chicago to NJ (microwave)": "~3.9 ms one-way",
    },
    "OS & Kernel": {
        "Context switch cost": "~1-5 us",
        "Syscall overhead": "~100-300 ns",
        "Kernel bypass (DPDK) overhead": "~tens of ns per packet",
        "Timer interrupt (default)": "every 1 ms (HZ=1000)",
        "isolcpus context switches": "~0 on isolated cores",
        "NUMA cross-socket penalty": "~2x DRAM latency",
    },
    "Market Data": {
        "NASDAQ ITCH msg size": "~20-50 bytes (variable)",
        "FIX message size": "~200-500 bytes typical",
        "CME MDP3 msg size": "~50-200 bytes",
        "US equities symbols": "~8,000-10,000 active",
        "US options contracts": "~1.5 million",
        "CME futures instruments": "~2,000-4,000 active",
        "Peak message rate (all US equities)": "~5-10M msgs/sec",
        "NASDAQ daily messages (busy day)": "~10-20 billion",
    },
    "Sorting & Algorithms": {
        "Comparison sort 1M int64": "~50 ms (qsort)",
        "Radix sort 1M int64": "~5 ms",
        "Hash table lookup": "~50-100 ns (cache-friendly)",
        "Binary search 1M elements": "~20 iterations = ~200 ns (if cached)",
        "Branch misprediction": "~15-20 cycles = ~5 ns",
    },
}


# ---------------------------------------------------------------------------
# 15 estimation problems
# ---------------------------------------------------------------------------

ESTIMATION_PROBLEMS = [
    {
        "question": "How many bytes/sec does CME market data generate?",
        "firms": ["Citadel", "Jump Trading", "HRT"],
        "approach": [
            "CME has ~3,000 active instruments across futures and options.",
            "During peak periods, each instrument may update ~500-2,000 times/sec.",
            "Average message size is ~100 bytes (MDP3 incremental refresh).",
            "Peak: 3,000 instruments * 1,000 updates/sec * 100 bytes = 300 MB/s.",
            "With all product groups and bursts, total feed can reach 2-5 GB/s.",
            "That is the raw multicast output across all channels.",
        ],
        "answer": "~2-5 GB/s peak across all CME market data channels",
        "key_numbers": [
            "~3,000 active instruments",
            "~100 bytes per MDP3 message",
            "~1,000 updates/sec/instrument at peak",
        ],
    },
    {
        "question": "What is the minimum latency from Chicago to New Jersey?",
        "firms": ["Jump Trading", "Citadel Securities", "DRW"],
        "approach": [
            "Distance: ~1,200 km (720 miles) as the crow flies.",
            "Fiber: light travels at 2/3 c in glass = ~200,000 km/s.",
            "  One-way: 1,200 / 200,000 = 6.0 ms theoretical.",
            "  Actual fiber path is longer + repeaters: ~4.0 ms.",
            "Microwave: travels at ~c in air = ~300,000 km/s.",
            "  One-way: 1,200 / 300,000 = 4.0 ms theoretical.",
            "  Line-of-sight towers add relays: ~3.9 ms achieved.",
            "Microwave wins by ~100 us but has lower bandwidth & weather risk.",
        ],
        "answer": "~4.0 ms fiber, ~3.9 ms microwave (one-way)",
        "key_numbers": [
            "~1,200 km distance",
            "Fiber: ~5 us/km",
            "Microwave: ~3.3 us/km",
        ],
    },
    {
        "question": "How many ITCH messages does NASDAQ send per day?",
        "firms": ["Jane Street", "Two Sigma", "Tower Research"],
        "approach": [
            "NASDAQ handles ~4,000 listed symbols + UTP reporting of others.",
            "Trading day is 6.5 hours = 23,400 seconds.",
            "Average message rate: ~200K-500K msgs/sec across the day.",
            "Peak rates hit 2-5M msgs/sec around open/close.",
            "Total: average ~300K/sec * 23,400 sec = ~7 billion on average day.",
            "Busy days (FOMC, triple witching): 2-3x average = 10-20 billion.",
            "Messages include: Add, Execute, Cancel, Replace, Trade.",
        ],
        "answer": "~10-20 billion messages on a busy day",
        "key_numbers": [
            "6.5 hour trading day = 23,400 seconds",
            "~300K msgs/sec average, ~5M msgs/sec peak",
            "~4,000+ symbols",
        ],
    },
    {
        "question": "How much memory for an order book of 8,000 instruments?",
        "firms": ["Optiver", "IMC", "Flow Traders"],
        "approach": [
            "Each instrument needs a book with bid and ask sides.",
            "Top-of-book only: 2 prices + 2 sizes = ~32 bytes/instrument.",
            "  8,000 * 32 = 256 KB (fits in L2 cache!).",
            "Depth-of-book (10 levels): 20 price/size pairs = ~320 bytes.",
            "  8,000 * 320 = 2.56 MB (fits in L3 cache).",
            "Full book (all orders): ~50-200 orders/side * 2 sides.",
            "  Each order: ~64 bytes (price, qty, order_id, timestamp, flags).",
            "  200 orders * 64B * 8,000 = ~100 MB.",
            "Practical range: 5-50 MB depending on depth and metadata.",
        ],
        "answer": "~5-50 MB depending on book depth (top-of-book: 256 KB)",
        "key_numbers": [
            "~32 bytes for top-of-book per instrument",
            "~320 bytes for 10-level book",
            "~64 bytes per order entry",
        ],
    },
    {
        "question": "What is the cost of a TLB miss in tick-to-trade time?",
        "firms": ["Citadel Securities", "HRT", "Virtu Financial"],
        "approach": [
            "A TLB miss requires a page table walk: 4 levels on x86-64.",
            "Each level may be a DRAM access: 4 * ~15 ns = ~50-60 ns.",
            "Some levels may be cached, so practical cost: ~30-50 ns.",
            "Typical aggressive tick-to-trade budget: ~500 ns.",
            "One TLB miss = ~50 ns = 10% of a 500 ns budget!",
            "Mitigation: huge pages (2MB) reduce TLB pressure by ~500x.",
            "With huge pages, 8,000 instruments * 320B = 2.5 MB = 2 huge pages.",
        ],
        "answer": "~50 ns per TLB miss = ~10% of a 500 ns tick-to-trade budget",
        "key_numbers": [
            "Page walk: ~50 ns (4 levels * ~15 ns)",
            "Aggressive tick-to-trade: ~500 ns",
            "Huge page: 2 MB (vs 4 KB standard)",
        ],
    },
    {
        "question": "How many cache lines does an order book lookup touch?",
        "firms": ["Jump Trading", "Optiver", "Five Rings"],
        "approach": [
            "Scenario: look up best bid/ask for one instrument.",
            "Step 1: Hash table lookup for instrument -> 1-2 cache lines.",
            "  (hash bucket + possible collision chain)",
            "Step 2: Read the book struct header -> 1 cache line.",
            "Step 3: Read top-of-book price level -> 1 cache line.",
            "Total for top-of-book: ~3-4 cache lines.",
            "For depth update (insert into sorted levels): 3-5 cache lines.",
            "Each cache line = 64 bytes, so 3-5 lines = 192-320 bytes.",
            "All fits in L1 if book is hot (which it should be).",
        ],
        "answer": "~3-5 cache lines per order book lookup/update",
        "key_numbers": [
            "Cache line: 64 bytes",
            "L1 hit: ~1 ns per line",
            "L3 miss: ~60-100 ns per line (DRAM)",
        ],
    },
    {
        "question": "Maximum orders/sec a single core can process?",
        "firms": ["HRT", "Citadel Securities", "Tower Research"],
        "approach": [
            "Kernel networking path: syscall (~200 ns) + copy (~100 ns) + "
            "protocol processing (~200 ns) + app logic (~200 ns).",
            "  ~700 ns/msg = ~1.4M msgs/sec. Realistic: ~500K-1M.",
            "DPDK (kernel bypass): no syscall, batch processing.",
            "  Packet parse (~30 ns) + app logic (~150 ns) = ~180 ns/msg.",
            "  Theoretical: ~5M msgs/sec per core.",
            "  Realistic with order book updates: ~1-5M msgs/sec.",
            "FPGA: can process in ~tens of ns, but that is not a CPU core.",
        ],
        "answer": "~1-5M orders/sec per core (with DPDK/kernel bypass)",
        "key_numbers": [
            "Syscall: ~200 ns",
            "DPDK per-packet overhead: ~30 ns",
            "Realistic app logic: ~100-200 ns",
        ],
    },
    {
        "question": "Bandwidth needed for full US equities market data?",
        "firms": ["Virtu Financial", "Two Sigma", "Jane Street"],
        "approach": [
            "US equities: NYSE, NASDAQ, BATS/CBOE, IEX, etc. (~16 exchanges).",
            "Peak aggregate message rate: ~5-10M msgs/sec.",
            "Average message size (ITCH/PITCH): ~40 bytes payload.",
            "With UDP/IP framing: ~40 + 42 = ~82 bytes per message.",
            "Peak bandwidth: 10M msgs/sec * 82 bytes = 820 MB/s = ~6.6 Gbps.",
            "With multicast overhead and retransmits: ~8-10 Gbps.",
            "Need at least 10 GbE, preferably 25 GbE for headroom.",
            "Consolidated (SIP) feeds are lower: ~1-2 Gbps.",
        ],
        "answer": "~1-2 Gbps (SIP), ~6-10 Gbps (direct feeds from all exchanges)",
        "key_numbers": [
            "~16 US equity exchanges",
            "~5-10M msgs/sec peak aggregate",
            "~40 bytes average ITCH message",
        ],
    },
    {
        "question": "How much faster is DPDK vs kernel networking?",
        "firms": ["Jump Trading", "HRT", "Citadel Securities"],
        "approach": [
            "Kernel path: NIC -> driver IRQ -> softirq -> socket buffer -> "
            "copy to user -> syscall return.",
            "  Latency: ~5-15 us per packet (including syscall overhead).",
            "DPDK path: NIC -> user-space poll -> direct buffer access.",
            "  Latency: ~0.5-2 us per packet.",
            "Throughput: kernel ~1-2M pps per core, DPDK ~10-20M pps per core.",
            "Latency improvement: 5-10x lower.",
            "Throughput improvement: 5-10x higher.",
            "Key wins: no syscalls, no interrupts, no copies, batch processing.",
        ],
        "answer": "~5-10x improvement in both latency and throughput",
        "key_numbers": [
            "Kernel: ~5-15 us/packet, ~1-2M pps/core",
            "DPDK: ~0.5-2 us/packet, ~10-20M pps/core",
        ],
    },
    {
        "question": "How many context switches/sec with isolcpus?",
        "firms": ["Optiver", "Flow Traders", "IMC"],
        "approach": [
            "Without isolcpus: kernel schedules freely on all cores.",
            "  A busy system might see 10K-100K context switches/sec per core.",
            "  Each switch costs 1-5 us (cache pollution is the real cost).",
            "With isolcpus: kernel scheduler does not place tasks on those cores.",
            "  Only explicitly pinned threads run there.",
            "  If one thread is pinned per core: ~0 context switches.",
            "  No timer interrupts if nohz_full is also set.",
            "  Result: deterministic, jitter-free execution.",
        ],
        "answer": "~0 context switches on properly isolated cores",
        "key_numbers": [
            "Context switch cost: ~1-5 us",
            "Default timer interrupt: every 1 ms",
            "nohz_full eliminates timer ticks on idle/single-task cores",
        ],
    },
    {
        "question": "What is the memory bandwidth of a modern server?",
        "firms": ["Two Sigma", "DE Shaw", "HRT"],
        "approach": [
            "DDR5-4800: per channel bandwidth = 4800 MT/s * 8 bytes = 38.4 GB/s.",
            "Typical server: 2 sockets, 8 channels per socket.",
            "Per socket: 8 * 38.4 = ~307 GB/s theoretical.",
            "Practical (STREAM benchmark): ~70-80% efficiency.",
            "  Per socket: ~200-250 GB/s sustained.",
            "  Two sockets: ~400-500 GB/s total (but NUMA matters).",
            "DDR4-3200 (still common): ~200 GB/s per socket theoretical.",
            "  Practical: ~100-150 GB/s per socket.",
            "For HFT: you want data in L1/L2, not streaming from DRAM.",
        ],
        "answer": "~100-200 GB/s practical per socket (DDR4/DDR5)",
        "key_numbers": [
            "DDR5-4800: ~38 GB/s per channel",
            "8 channels per socket typical",
            "STREAM efficiency: ~70-80%",
        ],
    },
    {
        "question": "How many L1 cache misses per second is 'too many'?",
        "firms": ["Citadel Securities", "Jane Street", "Five Rings"],
        "approach": [
            "L1 hit: ~1 ns. L1 miss (served from L2): ~4 ns. Penalty: ~3 ns.",
            "L1 miss (served from L3): ~12 ns. Penalty: ~11 ns.",
            "L1 miss (served from DRAM): ~80 ns. Penalty: ~79 ns.",
            "In a 500 ns tick-to-trade budget:",
            "  DRAM misses: 500/80 = at most ~6 before you blow the budget.",
            "  L3 misses: 500/12 = at most ~40.",
            "  L2 misses: 500/4 = at most ~125.",
            "'Too many' depends on where misses are served from.",
            "Rule of thumb: >5 DRAM misses on the hot path is a red flag.",
            "Profile with perf stat: watch LLC-load-misses closely.",
        ],
        "answer": "Depends on budget; >5 DRAM misses per event on a 500 ns path",
        "key_numbers": [
            "L1 miss -> L2: +3 ns",
            "L1 miss -> L3: +11 ns",
            "L1 miss -> DRAM: +79 ns",
        ],
    },
    {
        "question": "Time to sort 1 million 64-bit integers?",
        "firms": ["Jane Street", "Two Sigma", "DE Shaw"],
        "approach": [
            "Data size: 1M * 8 bytes = 8 MB. Fits in L3 cache.",
            "Comparison sort (std::sort / qsort):",
            "  n*log2(n) = 1M * 20 = 20M comparisons.",
            "  Each comparison: ~5 ns (branch + compare + possible swap).",
            "  Total: 20M * 5 ns = 100 ms. Optimized: ~50 ms.",
            "Radix sort (8-bit digits, 8 passes for 64-bit):",
            "  8 passes * 1M elements * ~1 ns/element = ~8 ms.",
            "  With cache effects: ~5-10 ms.",
            "  But needs 2x memory (8 MB extra).",
            "For HFT: prefer radix sort or pre-sorted structures.",
        ],
        "answer": "~50 ms comparison sort, ~5 ms radix sort",
        "key_numbers": [
            "1M * 8B = 8 MB (fits L3)",
            "log2(1M) ~ 20 comparisons per element",
            "Radix: 8 passes for 64-bit keys",
        ],
    },
    {
        "question": "Network round-trip time within a colo rack?",
        "firms": ["Optiver", "Virtu Financial", "Tower Research"],
        "approach": [
            "Physical cable: ~5 ns/meter. Rack cable ~2 meters: ~10 ns.",
            "Switch latency (cut-through): ~300-500 ns for merchant silicon.",
            "  Low-latency switches (Memory, Metamako): ~50-100 ns.",
            "NIC TX processing: ~200-500 ns (kernel bypass).",
            "NIC RX processing: ~200-500 ns.",
            "Total RTT with standard switch: ~1-2 us.",
            "Total RTT with low-latency switch: ~500 ns - 1 us.",
            "Direct cable (no switch): ~400-800 ns NIC-to-NIC.",
            "FPGA-to-FPGA: sub-100 ns possible.",
        ],
        "answer": "~1-5 us (switch dependent; sub-1 us with low-latency gear)",
        "key_numbers": [
            "Cable propagation: ~5 ns/meter",
            "Switch latency: 50 ns (low-lat) to 500 ns (commodity)",
            "NIC processing: ~200-500 ns each direction",
        ],
    },
    {
        "question": "How many FIX messages fit in a 1500-byte Ethernet frame?",
        "firms": ["Goldman Sachs", "Morgan Stanley", "Citadel"],
        "approach": [
            "Ethernet MTU: 1500 bytes.",
            "TCP/IP headers: ~54 bytes (Eth 14 + IP 20 + TCP 20).",
            "Available payload: 1500 - 40 = 1460 bytes (IP+TCP in payload).",
            "Typical FIX NewOrderSingle: ~200-300 bytes.",
            "  Tags: 8,9,35,49,56,34,52,11,55,54,38,40,44... + values.",
            "Typical FIX ExecutionReport: ~300-500 bytes.",
            "Messages per frame: 1460 / 300 = ~4.8 -> practically 1-3.",
            "FIX is verbose (text-based key=value with delimiters).",
            "Binary protocols (SBE, Protobuf) are 5-10x more compact.",
        ],
        "answer": "~1-3 typical FIX messages per Ethernet frame",
        "key_numbers": [
            "MTU: 1500 bytes",
            "TCP/IP overhead: ~54 bytes",
            "FIX order message: ~200-300 bytes",
        ],
    },
]


# ---------------------------------------------------------------------------
# 8 additional problems (order-of-magnitude reasoning under time pressure)
# ---------------------------------------------------------------------------

ESTIMATION_PROBLEMS.extend([
    {
        "question": "How many market-data messages/sec can one core parse (binary vs FIX)?",
        "firms": ["HRT", "Headlands", "Jump Trading"],
        "approach": [
            "Binary (ITCH/SBE): fixed-offset field reads, no branching/allocation.",
            "  ~20-50 ns per message on a hot core => 20-50M msgs/sec.",
            "FIX (tag=value|): tokenize on SOH, parse ints, dict/map per field.",
            "  ~1-5 us per message => 200K-1M msgs/sec, 20-100x slower.",
            "This is WHY exchanges use binary feeds and FIX is only for order entry.",
        ],
        "answer": "~20-50M msgs/sec binary; ~0.2-1M msgs/sec FIX (per core)",
        "key_numbers": ["binary ~20-50 ns/msg", "FIX ~1-5 us/msg", "20-100x gap"],
    },
    {
        "question": "How many small orders/sec can you push through a 10 GbE link?",
        "firms": ["Optiver", "Citadel Securities", "Tower Research"],
        "approach": [
            "10 GbE = 10 Gbit/s = 1.25 GB/s of L1 payload (ignore for a sec).",
            "An order msg on the wire: ~100 B app + 40 B TCP/IP + 24 B framing/IFG.",
            "  ~164 B/frame => 1.25e9 / 164 ~= 7.6M orders/sec (bandwidth bound).",
            "But you are LATENCY bound, not bandwidth bound: 1 order per RTT if",
            "  synchronous. Real systems pipeline; PPS cap (~14.8 Mpps at 64 B)",
            "  and NIC/kernel per-packet cost dominate long before 10G fills.",
        ],
        "answer": "~a few million orders/sec bandwidth-bound; PPS/latency is the real cap",
        "key_numbers": ["10 GbE ~1.25 GB/s", "64 B line rate ~14.8 Mpps", "+24 B framing/IFG"],
    },
    {
        "question": "In a 1 us tick-to-trade budget, how many DRAM misses can you afford?",
        "firms": ["Jump Trading", "Headlands", "Quadeye"],
        "approach": [
            "Reference latencies: L1 ~1 ns, L2 ~4 ns, L3 ~12-40 ns, DRAM ~60-100 ns.",
            "1 us = 1000 ns total budget for the whole path.",
            "If DRAM miss ~80 ns: 1000 / 80 ~= 12 misses would blow most of it.",
            "Realistically parsing + strategy + send leaves ~200-300 ns of stalls:",
            "  => budget ~2-4 DRAM misses on the hot path, hence cache-resident books.",
        ],
        "answer": "~2-4 DRAM misses max => keep the hot path in L1/L2",
        "key_numbers": ["DRAM ~80 ns", "L1 ~1 ns / L2 ~4 ns / L3 ~12-40 ns", "1 us = 1000 ns"],
    },
    {
        "question": "What is the peak bandwidth of the full OPRA options feed?",
        "firms": ["Akuna", "SIG", "IMC"],
        "approach": [
            "OPRA = consolidated US options quotes/trades, the largest US feed.",
            "Peak message rates have grown to ~30-70M msgs/sec in bursts.",
            "Each message ~ tens of bytes (compact binary).",
            "  50M msgs/sec * ~40 B ~= 2 GB/s, spread across many multicast lines.",
            "Firms size NIC/switch capacity and line-handler counts around this.",
        ],
        "answer": "~1-3 GB/s peak across OPRA multicast channels (tens of M msgs/sec)",
        "key_numbers": ["~30-70M msgs/sec peak", "~40 B/msg", "many multicast lines"],
    },
    {
        "question": "How many syscalls/sec can a hot loop afford before they dominate?",
        "firms": ["HRT", "DRW", "Two Sigma"],
        "approach": [
            "A syscall round trip (mode switch + work) ~ 100-1000 ns; ~200-300 ns typical.",
            "If your loop must run at 1M iterations/sec => 1 us/iter budget.",
            "  One ~300 ns syscall/iter eats ~30% of the budget: too much.",
            "This is why HFT uses kernel bypass, batching, io_uring, busy-poll",
            "  to get syscalls OFF the hot path entirely.",
        ],
        "answer": "Effectively zero on the hot path; batch or bypass (~300 ns each is too much)",
        "key_numbers": ["syscall ~200-300 ns", "1M iters/sec = 1 us each", "vDSO avoids some"],
    },
    {
        "question": "At what reconnect rate do you exhaust ephemeral ports to one venue?",
        "firms": ["NK Securities", "Akuna", "Optiver"],
        "approach": [
            "Linux ephemeral range ~32768-60999 => ~28,000 ports.",
            "A closed connection sits in TIME_WAIT for 60 s on Linux (hardcoded).",
            "Steady-state TIME_WAIT sockets = rate * 60.",
            "  28,000 / 60 ~= 467 => ~470 reconnects/sec to ONE dst before exhaustion.",
            "Mitigate: SO_REUSEADDR, tcp_tw_reuse, connection pooling, more dst tuples.",
        ],
        "answer": "~470 reconnects/sec to a single destination (28k ports / 60 s)",
        "key_numbers": ["~28,000 ephemeral ports", "TIME_WAIT = 60 s (Linux, fixed)", "~470/s"],
    },
    {
        "question": "How much storage for one day of US equity tick data?",
        "firms": ["Two Sigma", "AQR", "WorldQuant"],
        "approach": [
            "~10-20 billion messages on a busy consolidated day (see ITCH problem).",
            "Compact binary record ~ 20-40 B; call it ~30 B.",
            "  15e9 * 30 B ~= 450 GB/day raw.",
            "Compression (columnar, delta-of-delta timestamps) ~5-10x => ~50-100 GB/day.",
            "A year ~ 250 trading days => ~15-25 TB/year compressed for one market.",
        ],
        "answer": "~450 GB/day raw, ~50-100 GB/day compressed; ~15-25 TB/year",
        "key_numbers": ["~15B msgs/day", "~30 B/record raw", "5-10x compression"],
    },
    {
        "question": "How many machines to backtest 10,000 strategies over 5 years of data?",
        "firms": ["AQR", "Squarepoint", "WorldQuant"],
        "approach": [
            "5 years * ~15 TB/year compressed ~= 75 TB of history (one market).",
            "Say each strategy backtest streams the data once at ~1 GB/s effective.",
            "  75 TB / 1 GB/s ~= 75,000 s ~= ~21 hours PER strategy single-threaded.",
            "10,000 strategies * 21 h = 210,000 core-hours.",
            "  To finish overnight (~10 h): 210,000 / 10 ~= 21,000 cores ~= ~650 32-core boxes.",
            "Real systems cache hot windows, share scans, and prune early to cut this.",
        ],
        "answer": "~10^5 core-hours => hundreds of multicore machines for an overnight run",
        "key_numbers": ["~75 TB history", "~21 core-h/strategy", "~200k core-hours total"],
    },
])


# ---------------------------------------------------------------------------
# Timed drill (interactive) -- practice estimating under a clock
# ---------------------------------------------------------------------------

def run_timed_drill(n: int = 5, seconds_per_problem: int = 90):
    """Interactive timed estimation drill with self-scoring.

    Presents `n` random problems. For each, you type an order-of-magnitude
    estimate before the clock runs out, then self-grade against the answer.
    HFT estimation is judged on reasoning + right order of magnitude under
    time pressure, so this drills the clock, not just the content.
    """
    import time as _time
    problems = random.sample(ESTIMATION_PROBLEMS, min(n, len(ESTIMATION_PROBLEMS)))
    print("=" * 70)
    print(f"TIMED ESTIMATION DRILL -- {len(problems)} problems, "
          f"{seconds_per_problem}s each")
    print("=" * 70)
    print("State assumptions out loud, then commit to a number. Go.\n")

    scores = []
    total_start = _time.perf_counter()
    for i, p in enumerate(problems, 1):
        print(f"{'-' * 70}")
        print(f"Q{i}: {p['question']}")
        print(f"(asked at: {', '.join(p['firms'])})")
        t0 = _time.perf_counter()
        try:
            your = input(f"  Your estimate (<= {seconds_per_problem}s): ").strip()
        except EOFError:
            print("  [non-interactive: skipping input]")
            your = ""
        elapsed = _time.perf_counter() - t0
        over = " OVER TIME" if elapsed > seconds_per_problem else ""
        print(f"  [you took {elapsed:.0f}s{over}]")
        print("  Approach:")
        for step in p["approach"]:
            print(f"    - {step}")
        print(f"  >>> ANSWER: {p['answer']}")
        try:
            grade = input("  Self-grade -- within 2x=3, 5x=2, 10x=1, off=0: ").strip()
            scores.append(int(grade) if grade in {"0", "1", "2", "3"} else 0)
        except (EOFError, ValueError):
            scores.append(0)
        print()

    total = _time.perf_counter() - total_start
    got = sum(scores)
    best = 3 * len(problems)
    print("=" * 70)
    print(f"RESULT: {got}/{best} points  ({100*got//best if best else 0}%)  "
          f"in {total:.0f}s total")
    if best and got / best >= 0.8:
        print("Interview-ready pace and accuracy. Keep the reference card warm.")
    elif best and got / best >= 0.5:
        print("Solid. Tighten the weak categories and re-drill.")
    else:
        print("Study the reference numbers (demo_reference_numbers) and re-drill.")
    print("=" * 70)


# ---------------------------------------------------------------------------
# Demo functions
# ---------------------------------------------------------------------------

def demo_estimation_walkthrough():
    """Walk through 3 estimation problems step by step."""
    print("=" * 70)
    print("ESTIMATION WALKTHROUGH")
    print("=" * 70)

    selected = ESTIMATION_PROBLEMS[:3]

    for i, problem in enumerate(selected, 1):
        print(f"\n{'─' * 70}")
        print(f"Problem {i}: {problem['question']}")
        print(f"Asked by: {', '.join(problem['firms'])}")
        print(f"{'─' * 70}")

        print("\nApproach:")
        for step_num, step in enumerate(problem["approach"], 1):
            print(f"  {step_num}. {step}")

        print(f"\nKey reference numbers:")
        for num in problem["key_numbers"]:
            print(f"  - {num}")

        print(f"\n>>> ANSWER: {problem['answer']}")

    print(f"\n{'=' * 70}")
    print("Tip: Always state your assumptions explicitly. Interviewers care")
    print("more about your reasoning process than the exact number.")
    print(f"{'=' * 70}")


def demo_reference_numbers():
    """Print the HFT reference number card."""
    print("=" * 70)
    print("HFT REFERENCE NUMBERS - ESTIMATION CHEAT SHEET")
    print("=" * 70)

    for category, numbers in HFT_REFERENCE_NUMBERS.items():
        print(f"\n  {category}")
        print(f"  {'─' * 50}")
        max_key_len = max(len(k) for k in numbers)
        for key, value in numbers.items():
            print(f"    {key:<{max_key_len}}  {value}")

    print(f"\n{'=' * 70}")
    print("Memorize these. They are the building blocks of every estimation.")
    print(f"{'=' * 70}")


def demo_practice_quiz():
    """Present 5 random problems for self-testing."""
    print("=" * 70)
    print("ESTIMATION PRACTICE QUIZ")
    print("=" * 70)
    print("Try to estimate each answer before revealing the solution.")
    print("Aim for the correct order of magnitude.\n")

    selected = random.sample(ESTIMATION_PROBLEMS, min(5, len(ESTIMATION_PROBLEMS)))

    for i, problem in enumerate(selected, 1):
        print(f"{'─' * 70}")
        print(f"  Q{i}: {problem['question']}")
        print(f"  Firms: {', '.join(problem['firms'])}")
        print(f"{'─' * 70}")

        input("  [Press Enter to reveal approach...]\n")

        print("  Approach:")
        for step in problem["approach"]:
            print(f"    - {step}")

        print(f"\n  Key numbers:")
        for num in problem["key_numbers"]:
            print(f"    - {num}")

        print(f"\n  ANSWER: {problem['answer']}\n")

    print(f"{'=' * 70}")
    print("Scoring guide:")
    print("  - Within 2x of answer:  Excellent")
    print("  - Within 5x of answer:  Good")
    print("  - Within 10x of answer: Acceptable (right order of magnitude)")
    print("  - Off by >10x:          Study the reference numbers")
    print(f"{'=' * 70}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    demo_reference_numbers()
    print("\n")
    demo_estimation_walkthrough()
    print("\n")
    print(f"\nProblem bank: {len(ESTIMATION_PROBLEMS)} problems.")
    print("Run interactively for self-testing:")
    print("  >>> from estimation_practice import demo_practice_quiz, run_timed_drill")
    print("  >>> demo_practice_quiz()          # untimed, reveal-on-Enter")
    print("  >>> run_timed_drill(n=5, seconds_per_problem=90)   # timed + scored")

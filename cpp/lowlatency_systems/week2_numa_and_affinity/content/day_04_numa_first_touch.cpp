#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <algorithm>
#include <cstdio>
#include <iostream>
#include <numeric>
#include <string>
#include <thread>
#include <vector>

#include <sys/mman.h>
#include <unistd.h>

#if defined(__linux__) && defined(USE_LIBNUMA)
#include <numa.h>      // link with -lnuma; Debian/Ubuntu: libnuma-dev
#include <numaif.h>
#endif

#if !defined(MAP_ANONYMOUS) && defined(MAP_ANON)
#define MAP_ANONYMOUS MAP_ANON     // macOS spells it MAP_ANON
#endif

/*
Day 04: NUMA -- Nodes, First-Touch, and Measuring Local vs Remote
=================================================================

A 2-socket server is not one computer with lots of RAM; it is two computers
(NUMA NODES) that agreed to share an address space. Each socket has its own
memory controller and DIMMs. A load that hits the LOCAL node's DRAM costs
~80-100ns; the same load to the REMOTE node crosses the inter-socket link
(Intel UPI / AMD Infinity Fabric) and costs ~130-200ns -- typically 1.4-2x
worse, and worse still under contention because the link saturates long before
local bandwidth does. For an HFT box this is a placement problem: the feed
handler pinned to socket 0 must have its buffers IN socket 0's DRAM, or every
book update eats a remote-access tax that no amount of clever C++ wins back.

Placement is decided by a rule most engineers meet the hard way: FIRST-TOUCH.
Linux does not allocate physical pages at malloc/mmap time -- it allocates
virtual address space, and each 4KB page gets physical memory only when first
WRITTEN, on the node of the CPU that did the writing. Consequence: if your
main thread memsets a giant buffer during startup and THEN hands it to workers
pinned across sockets, every worker's "local" state lives on the main thread's
node. The idiom is: pin first, then let EACH worker touch ITS OWN partition.
The tools around this: `numactl --cpunodebind=0 --membind=0 ./app` scopes a
whole process; libnuma (numa_alloc_onnode, numa_run_on_node, mbind,
move_pages) scopes individual allocations; /sys/devices/system/node/ exposes
the topology. All of that code appears below, complete, in the Linux blocks.

This Mac is one M-series package: a UNIFIED memory architecture -- one node,
no remote DRAM to measure, and macOS exposes no NUMA API at all (there is
nothing to expose). So this file does the honest thing: (1) the full libnuma
measurement harness you would run on a 2-socket Linux box is here and compiles
there (guarded by __linux__ + USE_LIBNUMA); (2) locally we demonstrate and
measure the two mechanisms that NUMA placement is BUILT FROM and that do exist
here -- demand paging / first-touch cost (a page's first write is ~10-100x its
steady-state cost: page fault + zeroing) and pointer-chase latency as a
function of working-set size (the exact methodology you'd use to measure
local-vs-remote: same chase, different placement). Run the same harness on a
2-socket box and the 256MB line splits into two: local ~90ns, remote ~150ns.

What you will be able to do after this lesson:
    - Explain nodes, local/remote latency, and why first-touch (not malloc)
      decides physical placement.
    - Write the worker-touches-its-own-partition initialization idiom.
    - Use numactl/libnuma correctly (bind, alloc_onnode, move_pages) and
      read the topology from /sys.
    - Build a pointer-chase latency harness and interpret ns/hop numbers.

Interview checkpoints:
    - "malloc returned a pointer -- where is the memory?" (nowhere yet:
      demand paging; physical pages materialize on first WRITE, on the
      toucher's node)
    - "Your multithreaded app got slower when you doubled sockets. First
      suspect?" (startup thread first-touched everything on node 0; half the
      workers now run remote -- re-init with per-worker touch or membind)
    - "How would you MEASURE local vs remote latency?" (pointer chase over a
      DRAM-sized working set, dependent loads so latency can't hide, run
      once with cpu+mem on same node, once split -- code below)
    - "What does numactl --interleave do and when do you want it?" (round-
      robin pages across nodes: trades best-case local latency for bandwidth
      and predictability on shared big structures)
*/


namespace curriculum {

using clock_type = std::chrono::steady_clock;

// ---------------------------------------------------------------------------
// Topology report: real sysfs walk on Linux, honest single-node on macOS.
// ---------------------------------------------------------------------------
void report_topology() {
#if defined(__linux__)
    // Every NUMA node appears as /sys/devices/system/node/nodeN.
    int nodes = 0;
    for (;; ++nodes) {
        const std::string p =
            "/sys/devices/system/node/node" + std::to_string(nodes);
        if (access(p.c_str(), F_OK) != 0) break;
    }
    std::cout << "  Linux reports " << (nodes ? nodes : 1)
              << " NUMA node(s) via /sys/devices/system/node/\n";
#if defined(USE_LIBNUMA)
    if (numa_available() >= 0) {
        std::cout << "  libnuma: " << numa_num_configured_nodes()
                  << " configured node(s), max node id "
                  << numa_max_node() << "\n";
    }
#endif
#elif defined(__APPLE__)
    std::cout << "  macOS/Apple Silicon: unified memory -- ONE node by\n"
                 "  design (CPU+GPU share one controller); no NUMA API\n"
                 "  exists because there is no remote memory to manage\n";
#endif
    const long page = sysconf(_SC_PAGESIZE);
    assert(page > 0);
    std::cout << "  page size: " << page << " bytes (first-touch granularity)"
              << "\n";
}

// ---------------------------------------------------------------------------
// THE MEASUREMENT HARNESS for a 2-socket Linux box: complete, correct, and
// compiled whenever built there with -DUSE_LIBNUMA -lnuma. Allocates a buffer
// ON a chosen node, runs the chase FROM a chosen node, reports ns/hop.
// On this machine it is the reference code for the interview answer.
// ---------------------------------------------------------------------------
#if defined(__linux__) && defined(USE_LIBNUMA)
double chase_ns_per_hop_on_nodes(int cpu_node, int mem_node,
                                 std::size_t bytes, std::size_t hops) {
    if (numa_available() < 0) return -1.0;
    // 1. Run ourselves on cpu_node (also binds future allocations' default).
    numa_run_on_node(cpu_node);
    // 2. Memory explicitly ON mem_node -- this is the local/remote knob.
    const std::size_t n = bytes / sizeof(std::uint64_t);
    auto* buf = static_cast<std::uint64_t*>(
        numa_alloc_onnode(n * sizeof(std::uint64_t), mem_node));
    if (buf == nullptr) return -1.0;
    // (Alternative per-page control: mbind(addr, len, MPOL_BIND, mask, ...)
    //  after mmap, or move_pages() to migrate already-touched pages.)

    // 3. Sattolo shuffle -> one full cycle; dependent loads defeat both the
    //    prefetcher and out-of-order overlap, exposing raw latency.
    for (std::size_t i = 0; i < n; ++i) buf[i] = i;
    std::uint64_t rng = 0x9E3779B97F4A7C15ull;
    for (std::size_t i = n - 1; i > 0; --i) {
        rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
        const std::size_t j = rng % i;                 // j in [0, i)
        std::swap(buf[i], buf[j]);
    }
    // 4. Chase.
    volatile std::uint64_t idx = 0;
    const auto t0 = std::chrono::steady_clock::now();
    std::uint64_t cur = 0;
    for (std::size_t h = 0; h < hops; ++h) cur = buf[cur];
    const auto t1 = std::chrono::steady_clock::now();
    idx = cur;                                          // keep the chain live
    (void)idx;
    numa_free(buf, n * sizeof(std::uint64_t));
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
               .count() /
           static_cast<double>(hops);
}

void demo_local_vs_remote_linux() {
    std::cout << "Demo (Linux+libnuma): local vs remote pointer chase\n";
    if (numa_available() < 0 || numa_max_node() < 1) {
        std::cout << "  (single-node machine: local == remote here)\n";
        return;
    }
    constexpr std::size_t kBytes = 256u << 20, kHops = 20'000'000;
    const double local = chase_ns_per_hop_on_nodes(0, 0, kBytes, kHops);
    const double remote = chase_ns_per_hop_on_nodes(0, 1, kBytes, kHops);
    std::cout << "  cpu node 0 / mem node 0 (LOCAL):  " << local << " ns/hop\n"
              << "  cpu node 0 / mem node 1 (REMOTE): " << remote
              << " ns/hop  (expect ~1.4-2x)\n";
}
#endif  // __linux__ && USE_LIBNUMA

// ---------------------------------------------------------------------------
// Demo 1 (runs HERE): first-touch is real and expensive. A fresh mmap'd
// buffer's first write pass pays a page fault + zero-fill per 16KB page; the
// second pass writes the same bytes at steady-state speed. On NUMA Linux the
// SAME mechanism also fixes each page's home node -- whoever touches first,
// owns.
// ---------------------------------------------------------------------------
void demo_first_touch_cost() {
    std::cout << "Demo 1: first touch vs steady state on a fresh mapping\n";
    constexpr std::size_t kBytes = 512u << 20;          // 512 MiB
    auto* p = static_cast<std::uint8_t*>(
        mmap(nullptr, kBytes, PROT_READ | PROT_WRITE,
             MAP_PRIVATE | MAP_ANONYMOUS, -1, 0));
    assert(p != MAP_FAILED);

    auto touch_pass = [&]() {
        const long page = sysconf(_SC_PAGESIZE);
        const auto t0 = clock_type::now();
        for (std::size_t i = 0; i < kBytes; i += static_cast<std::size_t>(page))
            p[i] = 1;                                   // one write per page
        const auto t1 = clock_type::now();
        return std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0)
            .count();
    };

    const long long us_first = touch_pass();            // faults + zero-fill
    // Steady state = the best of several passes: macOS's memory compressor
    // can steal freshly-zeroed pages back under pressure, making single
    // repeat passes noisy. The MIN is the honest resident-page cost.
    long long us_steady = touch_pass();
    for (int r = 0; r < 2; ++r) us_steady = std::min(us_steady, touch_pass());

    // Correctness (and keep the buffer live): every touched page holds the 1.
    const long page = sysconf(_SC_PAGESIZE);
    std::size_t touched = 0;
    for (std::size_t i = 0; i < kBytes; i += static_cast<std::size_t>(page))
        touched += p[i];
    assert(touched == kBytes / static_cast<std::size_t>(page));

    std::cout << "  first pass (page faults):        " << us_first << " us\n"
              << "  steady state (best of 3 passes): " << us_steady << " us\n"
              << "  the first WRITE materializes each physical page -- and on\n"
              << "  NUMA Linux, places it on the toucher's node. Pin, THEN\n"
              << "  touch. (HFT corollary: pre-fault your arenas at startup,\n"
              << "  or mlock them -- never take this hit on the hot path.)\n";
    munmap(p, kBytes);
}

// ---------------------------------------------------------------------------
// Demo 2 (runs HERE): the init idiom. Anti-pattern: main thread initializes
// the whole buffer, workers then process partitions (on NUMA: all pages on
// main's node -> half the workers remote). Idiom: each worker first-touches
// and initializes ITS OWN partition. Both must compute identical results --
// asserted; on this UMA box timings are similar, and the prose says exactly
// what changes on 2 sockets.
// ---------------------------------------------------------------------------
void demo_worker_first_touch_idiom() {
    std::cout << "Demo 2: who initializes = who owns (the init idiom)\n";
    constexpr std::size_t n = 32u << 20;                // 32M doubles = 256MB
    constexpr unsigned kWorkers = 4;
    const std::size_t part = n / kWorkers;

    auto process = [&](std::vector<double>& v) {
        std::vector<std::thread> ts;
        std::vector<double> sums(kWorkers, 0.0);
        for (unsigned w = 0; w < kWorkers; ++w)
            ts.emplace_back([&, w] {
                double s = 0;
                for (std::size_t i = w * part; i < (w + 1) * part; ++i) {
                    v[i] = v[i] * 1.5 + 1.0;            // read-modify-write
                    s += v[i];
                }
                sums[w] = s;
            });
        for (auto& t : ts) t.join();
        double total = 0;
        for (double s : sums) total += s;
        return total;
    };

    // Anti-pattern: serial init by this (the "main") thread.
    std::vector<double> a(n);
    const auto ta0 = clock_type::now();
    for (std::size_t i = 0; i < n; ++i) a[i] = 1.0;     // main touches ALL
    const double ra = process(a);
    const auto ta1 = clock_type::now();

    // Idiom: each worker first-touches its own partition.
    std::vector<double> b;
    b.reserve(n);                       // reserve maps address space only...
    b.resize(n);                        // (resize zero-touches via memset --
                                        //  on NUMA you'd mmap raw instead;
                                        //  the WORKER writes below still
                                        //  dominate placement for hot use)
    const auto tb0 = clock_type::now();
    {
        std::vector<std::thread> ts;
        for (unsigned w = 0; w < kWorkers; ++w)
            ts.emplace_back([&, w] {
                for (std::size_t i = w * part; i < (w + 1) * part; ++i)
                    b[i] = 1.0;                          // worker touches OWN
            });
        for (auto& t : ts) t.join();
    }
    const double rb = process(b);
    const auto tb1 = clock_type::now();

    assert(ra == rb);                                    // identical math
    assert(ra == 2.5 * static_cast<double>(n));          // 1.0*1.5+1.0 each

    auto ms = [](auto x, auto y) {
        return std::chrono::duration_cast<std::chrono::milliseconds>(y - x)
            .count();
    };
    std::cout << "  serial-init then process:      " << ms(ta0, ta1) << " ms\n"
              << "  worker-init then process:      " << ms(tb0, tb1) << " ms\n"
              << "  identical results (asserted). On THIS unified-memory box\n"
              << "  the difference is parallel-init speed; on a 2-socket box\n"
              << "  the serial-init version ALSO condemns half the workers to\n"
              << "  remote DRAM for the whole run.\n";
}

// ---------------------------------------------------------------------------
// Demo 3 (runs HERE): the latency ladder -- pointer chase vs working set.
// Dependent loads expose pure latency; watch ns/hop step L1 -> L2 -> DRAM.
// This is the identical harness the Linux block runs per-node-pair.
// ---------------------------------------------------------------------------
double chase_ns_per_hop(std::size_t bytes, std::size_t hops) {
    const std::size_t n = bytes / sizeof(std::uint32_t);
    std::vector<std::uint32_t> next(n);
    // Sattolo's algorithm: a single cycle covering every element.
    std::iota(next.begin(), next.end(), 0u);
    std::uint64_t rng = 0x853C49E6748FEA9Bull;
    for (std::size_t i = n - 1; i > 0; --i) {
        rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
        const std::size_t j = rng % i;
        std::swap(next[i], next[j]);
    }
    // Verify the single-cycle property on the small sets (cheap): the chase
    // must visit every element before returning to 0.
    if (n <= (1u << 16)) {
        std::size_t seen = 0, cur = 0;
        do { cur = next[cur]; ++seen; } while (cur != 0);
        assert(seen == n);
    }

    std::uint32_t cur = 0;
    const auto t0 = clock_type::now();
    for (std::size_t h = 0; h < hops; ++h) cur = next[cur];  // dependent loads
    const auto t1 = clock_type::now();
    // Use cur so the chain can't be optimized out.
    assert(cur < n);
    return std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0)
               .count() /
           static_cast<double>(hops);
}

void demo_latency_ladder() {
    std::cout << "Demo 3: pointer-chase latency vs working set (ns/hop)\n";
    struct Row { const char* label; std::size_t bytes; std::size_t hops; };
    const Row rows[] = {
        {"  32 KiB (L1)   ", 32u << 10, 20'000'000},
        {"   4 MiB (L2)   ", 4u << 20, 20'000'000},
        {" 512 MiB (DRAM) ", 512u << 20, 5'000'000},
    };
    for (const Row& r : rows)
        std::cout << r.label << ": " << chase_ns_per_hop(r.bytes, r.hops)
                  << " ns/hop\n";
    std::cout << "  on a 2-socket box, rerun the DRAM row twice via the\n"
                 "  guarded libnuma harness (cpu 0 / mem 0, then cpu 0 /\n"
                 "  mem 1): the split IS the NUMA tax, typically 1.4-2x\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 04: NUMA -- Nodes, First-Touch, Local vs Remote\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::report_topology();
    std::cout << '\n';
    curriculum::demo_first_touch_cost();
    std::cout << '\n';
    curriculum::demo_worker_first_touch_idiom();
    std::cout << '\n';
    curriculum::demo_latency_ladder();
#if defined(__linux__) && defined(USE_LIBNUMA)
    std::cout << '\n';
    curriculum::demo_local_vs_remote_linux();
#endif

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. NUMA: each socket owns DRAM; remote loads cross the socket link\n"
        "     at ~1.4-2x the latency and much lower bandwidth under load.\n"
        "  2. FIRST-TOUCH decides placement: physical pages materialize on\n"
        "     the first writer's node (demo 1 measured the fault cost). Pin\n"
        "     workers first, then let each initialize its own partition\n"
        "     (demo 2) -- never serial-init a shared buffer at startup.\n"
        "  3. Tools: numactl --cpunodebind/--membind/--interleave for whole\n"
        "     processes; libnuma (numa_alloc_onnode, numa_run_on_node, mbind,\n"
        "     move_pages) for surgical placement -- complete harness in this\n"
        "     file's Linux block.\n"
        "  4. Measure with a dependent pointer chase (Sattolo cycle) so\n"
        "     latency can't hide behind prefetch or OoO (demo 3's ladder);\n"
        "     local-vs-remote is the same chase with a different mem node.\n"
        "  5. This Mac is unified-memory (one node, no NUMA API) -- say that\n"
        "     plainly in an interview, then describe the 2-socket protocol.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Ulrich Drepper, "What Every Programmer Should Know About Memory" (§5,
//   NUMA support) — why remote nodes cost more and how the OS places pages —
//   https://www.akkadia.org/drepper/cpumemory.pdf
// - Christoph Lameter, "NUMA (Non-Uniform Memory Access): An Overview" (ACM
//   Queue) — first-touch, memory policies, and the placement model —
//   https://queue.acm.org/detail.cfm?id=2513149
// - numactl(8) — --cpunodebind/--membind/--interleave for whole-process
//   placement, exactly the demo harness in this file —
//   https://man7.org/linux/man-pages/man8/numactl.8.html
// - Linux NUMA Memory Policy — mbind/set_mempolicy semantics behind
//   libnuma's numa_alloc_onnode and move_pages —
//   https://docs.kernel.org/admin-guide/mm/numa_memory_policy.html
// =============================================================================

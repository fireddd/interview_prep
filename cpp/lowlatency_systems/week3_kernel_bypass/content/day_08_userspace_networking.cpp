#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

/*
Day 08: Full Userspace Networking -- DPDK, AF_XDP, and the Ring Protocol
========================================================================

io_uring (day 07) shrank the syscall count, but market data packets still
crawl the kernel network stack: IRQ, NAPI, sk_buff allocation, IP/UDP
processing, socket queue, copy. FULL BYPASS removes the stack itself: the NIC
DMA-writes packets straight into YOUR memory, and you poll a descriptor ring
to find them. Three ecosystems, one idea:

  DPDK (Data Plane Development Kit): unbind the NIC from the kernel driver
  entirely; a userspace POLL-MODE DRIVER (PMD) talks to the hardware through
  mapped BARs. Packets live in hugepage-backed MEMPOOLS of rte_mbuf; you call
  rte_eth_rx_burst() in a pinned spin loop and get back mbuf POINTERS -- zero
  copies, zero syscalls, zero interrupts. Cost: you gave the whole NIC (or an
  SR-IOV virtual function) to one process, you burn cores, and you must bring
  your own TCP/IP if you need it. The lingua franca of exchange-colocated
  feed handlers.

  AF_XDP: the kernel's official compromise. An eBPF/XDP program at the driver
  hook REDIRECTs chosen packets into an AF_XDP socket backed by UMEM -- a
  block of YOUR memory carved into fixed frames -- while everything else
  proceeds up the normal stack. Ownership moves via four SPSC rings (day 44
  again): FILL (you -> kernel: "empty frames here"), RX (kernel -> you:
  "packet in frame X"), TX (you -> kernel: "send frame Y"), COMPLETION
  (kernel -> you: "frame Y sent, yours again"). In zero-copy driver mode the
  NIC DMAs directly into UMEM. You share the NIC with the kernel, keep eBPF
  filtering, and get most of DPDK's win.

  Solarflare/Xilinx ef_vi (and its friendlier layer, Onload): the classic
  HFT commercial route. Onload is a transparent LD_PRELOAD userspace TCP/UDP
  stack over the NIC's virtual interfaces -- sockets API, no code change,
  kernel out of the data path. ef_vi is the raw layer under it: you post
  buffers to the NIC's event queue and poll completions, sub-microsecond
  half-round-trips, at the price of writing to a proprietary API. When a firm
  says "we run Onload on the gateway and ef_vi on the feed", this is that.

All three share the DESCRIPTOR-RING OWNERSHIP PROTOCOL, and that protocol --
not any vendor API -- is what interviews probe. A frame of packet memory is
owned by EXACTLY ONE side at any instant: you, or the NIC/kernel. Handing it
over is a ring entry; taking it back is another ring's entry; touching a
frame you don't own is the crash (or worse, the silent corruption) that
bypass bugs are made of. This file teaches the protocol three ways: (1) the
complete DPDK RX/TX loop, real API, in a reference block; (2) the complete
AF_XDP setup + forward loop, real libxdp API, in a reference block (both need
Linux + specific NICs, and say so); (3) a RUNNABLE single-threaded simulation
of UMEM + FILL/RX rings where every ownership transition is asserted -- the
same state machine, minus the hardware. The week3 capstone then runs the full
four-ring dance multithreaded with a latency histogram.

The interview script (close of the lesson prints a compact version):
"WALK ME THROUGH A PACKET'S LIFE, WITH AND WITHOUT BYPASS."
  Without: wire -> NIC ring DMA -> IRQ fires -> NAPI softirq polls ->
  sk_buff alloc + protocol walk (eth/IP/UDP) -> socket receive queue ->
  epoll marks ready -> your read() -> kernel->user COPY -> parse. Two context
  switches, one copy, several allocations, ~microseconds, jitter from IRQ
  coalescing and scheduling.
  With (AF_XDP zero-copy / DPDK): you pre-loaned frames via the fill ring
  (or mempool) -> wire -> NIC DMAs INTO your frame -> driver posts a
  descriptor to the RX ring -> your pinned, busy-polling core sees the tail
  advance on its next spin -> you parse IN PLACE in the frame -> recycle the
  frame back to the fill ring. Zero syscalls, zero copies, zero wakeups,
  ~hundreds of ns, and the jitter died with the IRQ.

What you will be able to do after this lesson:
    - Explain PMDs, hugepage mempools, and rx/tx bursts (DPDK) and UMEM +
      four rings + XDP_REDIRECT (AF_XDP), with real API names.
    - State the frame-ownership invariant and walk a frame's full cycle
      fill -> RX -> process -> TX -> completion -> fill.
    - Position ef_vi/Onload against both.
    - Deliver the packet-life narrative cold.

Interview checkpoints:
    - "Why hugepages for packet pools?" (2MB/1GB pages -> few TLB entries
      cover gigabytes of frames; 4KB pages would thrash the TLB at line
      rate; also physically contiguous chunks suit NIC DMA)
    - "What stops the NIC and your code from touching one frame at once?"
      (nothing but the protocol: ownership moves ONLY via ring entries --
      the rings' acquire/release pairs are the synchronization)
    - "AF_XDP vs DPDK in one minute." (share NIC with kernel + eBPF filter +
      upstream driver support vs total ownership + lowest overhead + BYO
      stack; both poll SPSC descriptor rings)
    - "Your zero-copy app corrupts packets under load. First suspect?"
      (frame recycled to the fill ring while the parser still held a pointer
      into it -- an ownership-protocol violation; the sim below asserts
      exactly this class of bug away)
*/


// ===========================================================================
// SECTION 1 -- DPDK reference walkthrough (real API; requires Linux, a DPDK-
// bound NIC, and the dpdk libraries; NOT compiled in this lesson build).
// ===========================================================================
#ifdef LESSON_DPDK_WALKTHROUGH
#include <rte_eal.h>
#include <rte_ethdev.h>
#include <rte_mbuf.h>

int dpdk_feed_handler(int argc, char** argv) {
    // 1. EAL init: claims hugepages, probes PCI devices bound to vfio-pci /
    //    igb_uio, starts one lcore thread per --lcores entry (pinned).
    //    Typical cmdline: ./app -l 2,4 -n 4 --huge-dir /dev/hugepages
    if (rte_eal_init(argc, argv) < 0) rte_panic("EAL init failed\n");

    // 2. The mempool: N pre-allocated, hugepage-backed packet buffers
    //    (rte_mbuf). Per-lcore caches make alloc/free lock-free on the fast
    //    path. THIS replaces sk_buff allocation -- done once, at startup.
    struct rte_mempool* pool = rte_pktmbuf_pool_create(
        "rx_pool",
        /*n=*/8192,                      // frames in the pool
        /*cache_size=*/256,              // per-lcore lockless cache
        /*priv_size=*/0,
        RTE_MBUF_DEFAULT_BUF_SIZE,       // 2048B + headroom
        rte_socket_id());                // NUMA node of THIS core (day 04!)
    if (pool == nullptr) rte_panic("mempool failed\n");

    // 3. Configure port 0: one RX queue, one TX queue (feed handler shape).
    const uint16_t port = 0;
    struct rte_eth_conf conf = {};      // defaults: no offloads needed here
    if (rte_eth_dev_configure(port, /*rx_q=*/1, /*tx_q=*/1, &conf) != 0)
        rte_panic("configure failed\n");
    // RX descriptor ring lives in the NIC; frames come from OUR pool.
    if (rte_eth_rx_queue_setup(port, /*queue=*/0, /*nb_desc=*/1024,
                               rte_eth_dev_socket_id(port), nullptr,
                               pool) != 0)
        rte_panic("rx queue failed\n");
    if (rte_eth_tx_queue_setup(port, 0, 1024,
                               rte_eth_dev_socket_id(port), nullptr) != 0)
        rte_panic("tx queue failed\n");
    if (rte_eth_dev_start(port) != 0) rte_panic("start failed\n");
    rte_eth_promiscuous_enable(port);

    // 4. THE POLL-MODE LOOP. No interrupt, no syscall, no copy: rx_burst
    //    reads the NIC's RX descriptor ring and hands back mbuf POINTERS
    //    whose payloads the NIC already DMA'd into pool memory.
    struct rte_mbuf* bursts[32];
    for (;;) {
        const uint16_t n = rte_eth_rx_burst(port, 0, bursts, 32);
        for (uint16_t i = 0; i < n; ++i) {
            struct rte_mbuf* m = bursts[i];
            // Parse IN PLACE: mtod = "mbuf to data pointer".
            const uint8_t* pkt = rte_pktmbuf_mtod(m, const uint8_t*);
            const uint16_t len = rte_pktmbuf_pkt_len(m);
            handle_market_data(pkt, len);          // your book builder
            // Ownership: rx_burst gave us the mbuf; we must return it --
            // either free to the pool...
            rte_pktmbuf_free(m);
            // ...or transmit it (tx_burst takes ownership of what it accepts;
            // anything NOT accepted is still ours to free -- classic leak):
            //   uint16_t sent = rte_eth_tx_burst(port, 0, &m, 1);
            //   if (sent == 0) rte_pktmbuf_free(m);
        }
        // n == 0: spin again. This core is 100% busy BY DESIGN.
    }
}
#endif  // LESSON_DPDK_WALKTHROUGH


// ===========================================================================
// SECTION 2 -- AF_XDP reference walkthrough (real libxdp/libbpf API; requires
// Linux >= 5.x, driver XDP support for zero-copy; NOT compiled here).
// ===========================================================================
#ifdef LESSON_AF_XDP_WALKTHROUGH
#include <linux/if_xdp.h>
#include <xdp/xsk.h>
#include <sys/mman.h>

int af_xdp_forwarder(const char* ifname) {
    constexpr uint32_t kFrames = 4096;
    constexpr uint32_t kFrameSize = XSK_UMEM__DEFAULT_FRAME_SIZE;  // 4096

    // 1. UMEM: one contiguous block of OUR memory, carved into fixed-size
    //    frames. Every descriptor below refers to a frame by BYTE OFFSET
    //    ("addr") into this block. This is the packet arena.
    void* buf = mmap(nullptr, kFrames * kFrameSize, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB, -1, 0);
    struct xsk_umem* umem = nullptr;
    struct xsk_ring_prod fill;                    // we produce empty frames
    struct xsk_ring_cons comp;                    // we consume sent frames
    if (xsk_umem__create(&umem, buf, kFrames * kFrameSize, &fill, &comp,
                         /*config=*/nullptr) != 0)
        return -1;

    // 2. The socket + its RX/TX rings, bound to a NIC queue. libxdp loads a
    //    default XDP program that redirects this queue's packets into the
    //    socket via an XSKMAP (BPF map: queue-id -> xsk). Custom eBPF can
    //    instead select only e.g. your multicast groups for bypass and pass
    //    everything else to the kernel: bpf_redirect_map(&xsks_map, qid, 0).
    struct xsk_ring_cons rx;                      // kernel -> us: full frames
    struct xsk_ring_prod tx;                      // us -> kernel: send these
    struct xsk_socket_config cfg = {};
    cfg.rx_size = XSK_RING_CONS__DEFAULT_NUM_DESCS;
    cfg.tx_size = XSK_RING_PROD__DEFAULT_NUM_DESCS;
    cfg.bind_flags = XDP_ZEROCOPY;                // NIC DMAs into UMEM itself
    struct xsk_socket* xsk = nullptr;
    if (xsk_socket__create(&xsk, ifname, /*queue_id=*/0, umem, &rx, &tx,
                           &cfg) != 0)
        return -1;

    // 3. Loan every frame to the kernel via the FILL ring: "DMA into these".
    uint32_t idx = 0;
    xsk_ring_prod__reserve(&fill, kFrames, &idx);
    for (uint32_t i = 0; i < kFrames; ++i)
        *xsk_ring_prod__fill_addr(&fill, idx + i) =
            static_cast<uint64_t>(i) * kFrameSize;    // frame's byte offset
    xsk_ring_prod__submit(&fill, kFrames);        // release-publish the tail

    // 4. THE LOOP: RX -> process in place -> TX (zero copy) -> reap
    //    completions -> refill. Ownership moves ONLY through the rings.
    for (;;) {
        uint32_t rx_idx = 0;
        const uint32_t got = xsk_ring_cons__peek(&rx, 32, &rx_idx);
        if (got == 0) {
            // Zero-copy mode may need a kick if the driver naps:
            if (xsk_ring_prod__needs_wakeup(&fill))
                recvfrom(xsk_socket__fd(xsk), nullptr, 0, MSG_DONTWAIT,
                         nullptr, nullptr);
            continue;                              // busy-poll
        }
        uint32_t tx_idx = 0;
        assert(xsk_ring_prod__reserve(&tx, got, &tx_idx) == got);
        for (uint32_t i = 0; i < got; ++i) {
            const struct xdp_desc* rd = xsk_ring_cons__rx_desc(&rx, rx_idx + i);
            uint8_t* pkt = static_cast<uint8_t*>(
                xsk_umem__get_data(buf, rd->addr));
            rewrite_headers_in_place(pkt, rd->len);   // e.g. echo/forward
            // Zero-copy TX: the SAME frame, by offset -- no memcpy anywhere.
            struct xdp_desc* td = xsk_ring_prod__tx_desc(&tx, tx_idx + i);
            td->addr = rd->addr;
            td->len = rd->len;
        }
        xsk_ring_cons__release(&rx, got);          // frames now in TX custody
        xsk_ring_prod__submit(&tx, got);
        if (xsk_ring_prod__needs_wakeup(&tx))
            sendto(xsk_socket__fd(xsk), nullptr, 0, MSG_DONTWAIT, nullptr, 0);

        // 5. Completion ring: kernel finished sending; frames are OURS again
        //    -- recycle them into the fill ring or the NIC starves.
        uint32_t c_idx = 0;
        const uint32_t done = xsk_ring_cons__peek(&comp, 32, &c_idx);
        if (done > 0) {
            uint32_t f_idx = 0;
            assert(xsk_ring_prod__reserve(&fill, done, &f_idx) == done);
            for (uint32_t i = 0; i < done; ++i)
                *xsk_ring_prod__fill_addr(&fill, f_idx + i) =
                    *xsk_ring_cons__comp_addr(&comp, c_idx + i);
            xsk_ring_cons__release(&comp, done);
            xsk_ring_prod__submit(&fill, done);
        }
    }
}
#endif  // LESSON_AF_XDP_WALKTHROUGH


// ===========================================================================
// SECTION 3 -- RUNNABLE: the ownership protocol in pure userspace.
// A UMEM of frames + FILL and RX rings + a simulated NIC. Single-threaded
// and step-driven here so every transition is inspectable and asserted; the
// capstone runs the full four-ring version with real threads.
// ===========================================================================
namespace curriculum {

constexpr std::size_t kFrameSize = 256;
constexpr std::size_t kFrames = 8;

enum class Owner : std::uint8_t { kApp, kNic };

// SPSC descriptor ring, exactly day 44's shape: descriptors are frame ids.
template <std::size_t N>
class DescRing {
    static_assert((N & (N - 1)) == 0);

public:
    bool push(std::uint32_t frame) {
        const std::size_t t = tail_;
        if (t - head_ == N) return false;
        buf_[t & (N - 1)] = frame;
        tail_ = t + 1;                  // single-threaded sim: plain stores
        return true;
    }
    bool pop(std::uint32_t& frame) {
        const std::size_t h = head_;
        if (h == tail_) return false;
        frame = buf_[h & (N - 1)];
        head_ = h + 1;
        return true;
    }
    std::size_t size() const { return tail_ - head_; }

private:
    std::array<std::uint32_t, N> buf_{};
    std::size_t head_ = 0, tail_ = 0;
};

struct Umem {
    std::array<std::array<std::uint8_t, kFrameSize>, kFrames> frames{};
    std::array<Owner, kFrames> owner{};            // the invariant, explicit
};

// The simulated NIC: consumes fill entries, DMA-writes a packet, produces RX
// entries. wire_seq is "the market" -- an unbounded stream of packets.
struct SimNic {
    Umem* umem;
    DescRing<kFrames>* fill;
    DescRing<kFrames>* rx;
    std::uint32_t wire_seq = 0;

    // One packet arrival. Returns false if the NIC is starved (no loaned
    // frame in the fill ring) -- real NICs DROP here; that's why refilling
    // promptly matters.
    bool deliver_one() {
        std::uint32_t f;
        if (!fill->pop(f)) return false;            // starved
        // The NIC may only touch frames the app loaned it:
        assert(umem->owner[f] == Owner::kNic);
        auto& frame = umem->frames[f];
        // "DMA": write a recognizable packet in place.
        std::memcpy(frame.data(), "PKT!", 4);
        std::memcpy(frame.data() + 4, &wire_seq, sizeof wire_seq);
        for (std::size_t b = 8; b < 64; ++b)
            frame[b] = static_cast<std::uint8_t>(wire_seq + b);
        ++wire_seq;
        const bool ok = rx->push(f);                // publish to the app
        assert(ok);                                 // rx sized == frames
        return true;
    }
};

void demo_umem_lifecycle() {
    std::cout << "Demo (runnable): UMEM + fill/RX rings -- the ownership dance"
              << "\n";
    Umem umem;
    DescRing<kFrames> fill, rx;
    SimNic nic{&umem, &fill, &rx, 0};

    // Step 1 -- loan every frame to the NIC (AF_XDP step 3).
    for (std::uint32_t f = 0; f < kFrames; ++f) {
        assert(umem.owner[f] == Owner::kApp);       // ours at birth
        umem.owner[f] = Owner::kNic;                // transfer BEFORE push:
        const bool ok = fill.push(f);               // after push, hands off!
        assert(ok);
    }
    std::cout << "  loaned " << kFrames << " frames via fill ring\n";

    // Step 2 -- traffic: packets arrive while we lag, then we catch up.
    std::uint32_t next_expected = 0;
    std::uint32_t processed = 0, dropped = 0;
    for (int burst = 0; burst < 64; ++burst) {
        // The wire doesn't wait: 3 arrivals per burst.
        for (int a = 0; a < 3; ++a)
            if (!nic.deliver_one()) ++dropped;      // fill starvation = drop

        // The app polls RX and processes up to 2 per burst (slower than the
        // wire -- pressure builds, then drops appear: honest physics).
        for (int p = 0; p < 2; ++p) {
            std::uint32_t f;
            if (!rx.pop(f)) break;
            umem.owner[f] = Owner::kApp;            // RX entry = handover
            const auto& frame = umem.frames[f];
            // Parse IN PLACE (this is the zero-copy part -- no memcpy out):
            assert(std::memcmp(frame.data(), "PKT!", 4) == 0);
            std::uint32_t seq;
            std::memcpy(&seq, frame.data() + 4, sizeof seq);
            assert(seq == next_expected);           // in order, none skipped
            for (std::size_t b = 8; b < 64; ++b)    // payload integrity
                assert(frame[b] == static_cast<std::uint8_t>(seq + b));
            ++next_expected;
            ++processed;
            // Recycle: ownership flips BEFORE the frame re-enters the ring.
            umem.owner[f] = Owner::kNic;
            const bool ok = fill.push(f);
            assert(ok);
        }
    }

    // Conservation: every frame is somewhere, exactly once.
    assert(fill.size() + rx.size() <= kFrames);
    std::uint32_t drained = 0;
    std::uint32_t f;
    while (rx.pop(f)) {
        umem.owner[f] = Owner::kApp;
        ++drained;
    }
    std::uint32_t idle = 0;
    while (fill.pop(f)) {
        umem.owner[f] = Owner::kApp;
        ++idle;
    }
    assert(drained + idle == kFrames);              // no frame lost or duped
    // Every packet that made it onto a frame is either processed or was
    // still sitting in RX; the rest never got a frame at all (drops).
    assert(processed + drained == nic.wire_seq);
    assert(nic.wire_seq + dropped == 64 * 3);       // all arrivals accounted

    std::cout << "  " << (nic.wire_seq + dropped) << " wire arrivals: "
              << processed << " processed in order (asserted), " << dropped
              << " dropped to fill-ring starvation, " << drained
              << " still in RX at shutdown\n"
              << "  every ownership transition asserted; frames conserved ("
              << kFrames << "/" << kFrames << ")\n"
              << "  the drops are the lesson: recycle frames PROMPTLY or the\n"
              << "  NIC starves -- in AF_XDP terms, keep the fill ring fed\n";
}

void print_interview_script() {
    std::cout <<
        "\nThe interview script -- a packet's life:\n"
        "  WITHOUT bypass: wire -> NIC DMA to kernel ring -> IRQ -> NAPI\n"
        "    softirq -> sk_buff alloc -> IP/UDP stack -> socket queue ->\n"
        "    epoll wakeup -> read() -> kernel->user copy -> parse.\n"
        "    ~microseconds; jitter from IRQ coalescing + scheduler.\n"
        "  WITH bypass (DPDK/AF_XDP-ZC/ef_vi): frames pre-loaned (fill ring /\n"
        "    mempool) -> NIC DMAs INTO your frame -> descriptor appears on a\n"
        "    ring your pinned core is spinning on -> parse IN PLACE ->\n"
        "    recycle frame. No syscall, no copy, no wakeup: ~100s of ns,\n"
        "    deterministic.\n"
        "  One-liners: DPDK = own the NIC, PMD + hugepage mempools, BYO\n"
        "    stack. AF_XDP = share the NIC, eBPF selects bypass traffic,\n"
        "    UMEM + 4 rings. ef_vi/Onload = commercial NIC-vendor route,\n"
        "    sockets-compatible (Onload) or raw events (ef_vi).\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 08: Full Userspace Networking -- DPDK, AF_XDP, ef_vi\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_umem_lifecycle();
    curriculum::print_interview_script();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Bypass = the NIC DMAs into memory YOU own and you poll\n"
        "     descriptor rings for arrivals: no IRQ, no syscall, no copy, no\n"
        "     wakeup. The rings are day 44's SPSC rings with hardware on the\n"
        "     other end.\n"
        "  2. The frame-ownership invariant is the whole safety story: one\n"
        "     owner per frame, transfers ONLY via ring entries (fill: app->\n"
        "     nic, RX: nic->app, TX: app->nic, completion: nic->app). The\n"
        "     runnable sim asserts every transition and shows starvation\n"
        "     drops when recycling lags.\n"
        "  3. DPDK: PMD owns the NIC, hugepage mempools of rte_mbuf,\n"
        "     rx_burst/tx_burst pointer handoffs; tx_burst may accept fewer\n"
        "     than offered -- free the rest or leak. AF_XDP: UMEM + 4 rings,\n"
        "     XDP_REDIRECT via XSKMAP, XDP_ZEROCOPY for direct DMA, kernel\n"
        "     keeps the NIC for everything you don't claim.\n"
        "  4. ef_vi/Onload is the buy-it option: userspace stack on\n"
        "     Solarflare NICs, sockets-compatible at the Onload layer.\n"
        "  5. Close with the packet-life narrative -- it is THE kernel-bypass\n"
        "     interview question, and you can now measure (day 06), amortize\n"
        "     (day 07), and delete (today) each stage by name.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - DPDK Poll Mode Driver (ethdev) — rx_burst/tx_burst semantics and why
//   tx_burst may accept fewer mbufs than offered —
//   https://doc.dpdk.org/guides/prog_guide/ethdev/ethdev.html
// - DPDK Mempool Library — hugepage-backed rte_mbuf pools and per-core
//   caches behind the RX/TX/free ring dance simulated here —
//   https://doc.dpdk.org/guides/prog_guide/mempool_lib.html
// - Linux AF_XDP documentation — UMEM, the 4 rings, XDP_REDIRECT via XSKMAP,
//   and XDP_ZEROCOPY for direct DMA —
//   https://docs.kernel.org/networking/af_xdp.html
// - OpenOnload (Xilinx-CNS/onload) — the buy-it userspace stack: sockets-
//   compatible ef_vi on Solarflare NICs —
//   https://github.com/Xilinx-CNS/onload
// =============================================================================

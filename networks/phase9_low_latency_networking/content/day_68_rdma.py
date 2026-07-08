"""
================================================================================
  DAY 68 - RDMA (Remote Direct Memory Access)
================================================================================

RDMA allows one computer to directly read from or write to the memory of
another computer WITHOUT involving either machine's operating system in the
data path. The NIC (called an HCA -- Host Channel Adapter) handles the
transfer autonomously after initial setup.

For HFT, RDMA delivers sub-microsecond, CPU-bypassing data transfer --
the gold standard for inter-server communication in colocated trading
infrastructure.

================================================================================
  WHY RDMA MATTERS FOR HFT
================================================================================

Traditional TCP/IP path (per message):
  App -> syscall -> kernel -> TCP -> IP -> driver -> NIC -> wire
  ~5-15 us, multiple copies, CPU interrupts

RDMA path (after setup, per message):
  App -> post to queue -> HCA handles everything -> wire
  ~0.5-1.5 us, zero copies, zero CPU involvement on remote side

In an HFT system where a risk engine and matching engine communicate:
  - TCP: ~10 us round-trip (kernel involvement on both sides)
  - RDMA: ~1-2 us round-trip (one-sided: no CPU on target at all)

================================================================================
  RDMA TRANSPORT TYPES
================================================================================

  +-------------+------------------+--------------------------------------+
  | Transport   | Network          | Notes                                |
  +-------------+------------------+--------------------------------------+
  | InfiniBand  | InfiniBand       | Purpose-built RDMA fabric, lowest    |
  |             | (dedicated)      | latency (~0.5 us), requires IB       |
  |             |                  | switches and HCAs                    |
  +-------------+------------------+--------------------------------------+
  | RoCE v1     | Ethernet (L2)    | RDMA over Converged Ethernet,        |
  |             |                  | same subnet only, needs lossless     |
  |             |                  | Ethernet (PFC/ECN)                   |
  +-------------+------------------+--------------------------------------+
  | RoCE v2     | Ethernet (L3)    | UDP/IP encapsulation, routable,      |
  |             |                  | most common in HFT data centers      |
  |             |                  | ~1-2 us latency                      |
  +-------------+------------------+--------------------------------------+
  | iWARP       | Ethernet (TCP)   | RDMA over TCP, routable, works       |
  |             |                  | without lossless Ethernet, but       |
  |             |                  | higher latency (~3-5 us)             |
  +-------------+------------------+--------------------------------------+

HFT preference: InfiniBand (lowest latency) or RoCE v2 (Ethernet compatible).

================================================================================
  RDMA ARCHITECTURE -- KEY COMPONENTS
================================================================================

    +-------------------------------------------------------------------+
    |                         APPLICATION                               |
    |  +-------------------+  +-------------------+  +---------------+  |
    |  | Protection Domain |  | Memory Region(MR) |  | Completion    |  |
    |  | (PD)              |  | (registered mem)  |  | Channel (CC)  |  |
    |  +--------+----------+  +--------+----------+  +-------+-------+  |
    |           |                      |                      |         |
    |  +--------v----------+          |              +--------v------+  |
    |  | Queue Pair (QP)   |<---------+              | Completion    |  |
    |  |  +-- Send Queue   |  (MR bound to QP)      | Queue (CQ)    |  |
    |  |  +-- Recv Queue   |                         +-------+-------+  |
    |  +--------+----------+                                 |         |
    +===========|============================================|=========+
                |                                            |
    +-----------v--------------------------------------------v---------+
    |           HCA (Host Channel Adapter / RDMA NIC)                  |
    |  +------------+  +-------------+  +---------------------------+  |
    |  | DMA Engine  |  | RDMA Engine |  | Hardware CQ Processing   |  |
    |  +------+------+  +------+------+  +---------------------------+  |
    +---------+----------------+---------------------------------------+
              |                |
    +---------v----------------v---------+
    |        Network Fabric              |
    |  (InfiniBand / RoCE / iWARP)       |
    +------------------------------------+

Protection Domain (PD):
  - Isolation boundary for RDMA resources
  - All QPs, MRs, and other objects belong to a PD
  - Prevents unauthorized access between processes

Memory Region (MR):
  - Pinned (non-swappable) physical memory registered with HCA
  - HCA gets virtual-to-physical mapping for DMA
  - Returns local key (lkey) and remote key (rkey)
  - rkey is shared with remote side for one-sided operations

Queue Pair (QP):
  - RDMA equivalent of a socket -- the communication endpoint
  - Has a Send Queue (SQ) and Receive Queue (RQ)
  - Each entry is a Work Request (WR)
  - QP states: RESET -> INIT -> RTR -> RTS

Completion Queue (CQ):
  - Where completed operations are reported
  - One CQ can serve multiple QPs
  - Polled by application (no syscall needed after setup)

================================================================================
  ONE-SIDED vs TWO-SIDED OPERATIONS
================================================================================

TWO-SIDED (Send/Recv) -- both sides participate:

    Sender                              Receiver
    +----------+                        +----------+
    | Post     |                        | Post     |
    | Send WR  |                        | Recv WR  |
    +----+-----+                        +----+-----+
         |                                   |
         v                                   v
    +----+-----+                        +----+-----+
    | Send     |   ---data-on-wire-->   | Recv     |
    | Queue    |                        | Queue    |
    +----+-----+                        +----+-----+
         |                                   |
         v                                   v
    +----+-----+                        +----+-----+
    | Send CQE |                        | Recv CQE |
    | (done)   |                        | (done)   |
    +----------+                        +----------+

  - Receiver MUST pre-post a Recv WR before sender transmits
  - Both sides get a Completion Queue Entry (CQE)
  - Like TCP send/recv but without kernel involvement
  - Latency: ~1-2 us

ONE-SIDED (RDMA Read/Write) -- remote CPU NOT involved:

    Initiator                           Target
    +----------+                        +----------+
    | Post     |                        |          |
    | RDMA     |                        | Memory   |
    | Write WR |                        | Region   |
    +----+-----+                        | (passive)|
         |                              |          |
         v                              |          |
    +----+-----+                        |          |
    | Send     |  --RDMA Write pkt-->   | HCA does |
    | Queue    |                        | DMA into |
    |          |  <---ACK (hw level)-   | MR       |
    +----+-----+                        |          |
         |                              | NO CPU   |
         v                              | INVOLVED |
    +----+-----+                        |          |
    | CQE      |                        |          |
    | (done)   |                        +----------+
    +----------+

  - Only initiator posts a WR; target HCA handles DMA autonomously
  - Target CPU never interrupted, never context-switches
  - Requires knowing remote address + rkey (exchanged during setup)
  - Latency: ~0.7-1.5 us
  - Perfect for shared-state systems (e.g., read latest market price
    from another server's memory without disturbing it)

RDMA ATOMIC operations:
  - Compare-and-Swap (CAS): atomic read-modify-write on remote memory
  - Fetch-and-Add: atomic increment on remote memory
  - Used for distributed locking, sequence numbers
  - Same latency as RDMA Write but serialized at target HCA

================================================================================
  RDMA VERBS API -- OPERATION FLOW
================================================================================

  1. ibv_get_device_list()          -- enumerate RDMA devices
  2. ibv_open_device()              -- open specific HCA
  3. ibv_alloc_pd()                 -- create protection domain
  4. ibv_reg_mr(pd, buf, size, ..)  -- register memory region
  5. ibv_create_cq()                -- create completion queue
  6. ibv_create_qp(pd, init_attr)   -- create queue pair
  7. ibv_modify_qp(INIT->RTR->RTS)  -- bring QP to Ready-To-Send
  8. ibv_post_send() / ibv_post_recv() -- post work requests
  9. ibv_poll_cq()                  -- poll for completions

  The verbs API is designed for minimal overhead:
  - ibv_post_send/recv are doorbell writes (no syscall)
  - ibv_poll_cq is a memory read from mapped CQ (no syscall)
  - Only setup calls (steps 1-7) involve syscalls

================================================================================
  QP STATE MACHINE
================================================================================

    +-------+     ibv_modify_qp      +------+
    | RESET | --(port, pkey, etc.)--> | INIT |
    +-------+                         +------+
                                         |
                     ibv_modify_qp       |
                  (dest QPN, LID/GID,    |
                   PSN, MTU, etc.)       v
                                      +------+
                                      | RTR  |  Ready To Receive
                                      +------+
                                         |
                     ibv_modify_qp       |
                  (timeout, retry_cnt,   |
                   rnr_retry, PSN)       v
                                      +------+
                                      | RTS  |  Ready To Send
                                      +------+

  Each transition requires specific attributes:
  - INIT: port number, partition key, access flags
  - RTR:  destination QP number, address (LID/GID), path MTU, PSN
  - RTS:  timeout, retry count, starting PSN

================================================================================
  MEMORY REGISTRATION -- WHY IT IS CRITICAL
================================================================================

  Before RDMA, memory must be "registered" with the HCA:
  1. Pages are pinned (mlock) -- cannot be swapped out
  2. Virtual-to-physical translation table loaded into HCA
  3. HCA can now DMA directly without kernel page fault handling
  4. Returns lkey (local access) and rkey (remote access)

  HFT implication: memory registration is expensive (10-100 us for large
  regions). Must be done during startup, never on the hot path.

  On-Demand Paging (ODP):
  - Newer feature: register all virtual memory lazily
  - Page faults handled by HCA firmware
  - Trades hot-path latency for startup simplicity
  - Generally avoided in HFT due to unpredictable fault latency

================================================================================
  INTERVIEW Q&A
================================================================================

Q1: What is the fundamental difference between RDMA and TCP/IP networking?
A1: TCP/IP requires the kernel on both sides to process every packet (syscalls,
    sk_buff allocation, protocol processing, interrupts). RDMA, after initial
    connection setup, allows the NIC (HCA) to read/write remote memory
    directly via DMA without ANY kernel or CPU involvement in the data path.
    This eliminates syscalls, context switches, copies, and interrupts,
    achieving sub-microsecond latency.

Q2: Explain one-sided RDMA operations and why they matter for HFT.
A2: One-sided operations (RDMA Read/Write) allow an initiator to read from
    or write to a remote machine's memory without the remote CPU being
    involved at all. The remote HCA handles the DMA autonomously. This
    matters for HFT because: (a) the target server's CPU stays free for
    computation (no interrupt handling); (b) latency is deterministic
    (~0.7-1.5 us) since there is no software on the remote side; (c) you
    can read shared state (e.g., latest price, risk limit) from another
    server's memory without disturbing its trading logic.

Q3: What is a Queue Pair and how does it differ from a socket?
A3: A Queue Pair (QP) is RDMA's communication endpoint, analogous to a
    socket. It has a Send Queue (SQ) for outbound operations and a Receive
    Queue (RQ) for inbound. Key differences: (1) posting work requests to
    a QP is a doorbell write, not a syscall; (2) QPs support one-sided
    operations that sockets cannot; (3) QPs have a state machine
    (RESET->INIT->RTR->RTS) that must be explicitly transitioned; (4) QPs
    can do RDMA atomics (CAS, Fetch-and-Add) for distributed coordination.

Q4: Why must memory be registered for RDMA, and what are the implications?
A4: RDMA bypasses the kernel, so the HCA needs its own virtual-to-physical
    address mapping to perform DMA. Registration pins pages (prevents
    swapping) and loads this mapping into HCA hardware. Implications:
    (a) registration is slow (10-100 us) -- must be done at startup;
    (b) pinned memory reduces available RAM for other processes;
    (c) the rkey must be securely shared, as it grants remote DMA access.

Q5: Compare InfiniBand, RoCE v2, and iWARP for an HFT deployment.
A5: InfiniBand: lowest latency (~0.5 us), requires dedicated fabric (IB
    switches, HCAs), highest cost, used by top-tier HFT firms.
    RoCE v2: runs over standard Ethernet with UDP/IP encapsulation, routable
    across L3, needs lossless Ethernet (PFC/ECN), ~1-2 us, most practical
    for HFT firms using Ethernet infrastructure. iWARP: runs over TCP,
    works without lossless Ethernet, but TCP processing adds latency
    (~3-5 us), rarely chosen for latency-sensitive HFT.

Q6: How does RDMA achieve zero-copy data transfer?
A6: The HCA has direct access to application memory via registered Memory
    Regions. For an RDMA Write: the initiator's HCA reads data from the
    local MR via DMA, sends it over the network, and the target HCA writes
    it directly into the target MR via DMA. No kernel buffers, no socket
    buffers, no memcpy -- data moves NIC-to-NIC with DMA on both ends.
    The application buffer IS the network buffer.

Q7: What is a Protection Domain and why does RDMA need it?
A7: A Protection Domain (PD) is an isolation container for RDMA resources.
    All QPs and MRs belong to a PD. A QP can only access MRs in the same
    PD. This prevents one process from using another process's RDMA
    resources -- critical because RDMA bypasses the kernel's normal access
    control mechanisms. Without PDs, any process with an rkey could DMA
    into any registered memory.

Q8: Describe an RDMA-based HFT architecture for market data distribution.
A8: A market data server registers a shared-memory ring buffer as an MR
    and distributes the rkey + remote address to subscriber servers. When
    new data arrives, the server writes it to the ring and updates a
    sequence number. Subscribers use one-sided RDMA Read to poll the
    sequence number and read new data -- the server's CPU is never
    interrupted. This scales to many readers without server-side CPU cost.
    Alternatively, use RDMA Write to push data to subscribers' memory
    (lower latency for the subscriber).

================================================================================
"""

import socket
import struct
import os
import time
import ctypes
import threading
import mmap


# ---------------------------------------------------------------------------
#  RDMA Constants (from libibverbs headers)
# ---------------------------------------------------------------------------

# QP types
IBV_QPT_RC = 2          # Reliable Connected
IBV_QPT_UC = 3          # Unreliable Connected
IBV_QPT_UD = 4          # Unreliable Datagram

# QP states
IBV_QPS_RESET = 0
IBV_QPS_INIT = 1
IBV_QPS_RTR = 2         # Ready To Receive
IBV_QPS_RTS = 3         # Ready To Send
IBV_QPS_SQD = 4         # Send Queue Drained
IBV_QPS_SQE = 5         # Send Queue Error
IBV_QPS_ERR = 6

# Work request opcodes
IBV_WR_RDMA_WRITE = 0
IBV_WR_RDMA_WRITE_WITH_IMM = 1
IBV_WR_SEND = 2
IBV_WR_SEND_WITH_IMM = 3
IBV_WR_RDMA_READ = 4
IBV_WR_ATOMIC_CAS = 11
IBV_WR_ATOMIC_FETCH_AND_ADD = 12

# Access flags
IBV_ACCESS_LOCAL_WRITE = 1
IBV_ACCESS_REMOTE_WRITE = 2
IBV_ACCESS_REMOTE_READ = 4
IBV_ACCESS_REMOTE_ATOMIC = 8

# WC status
IBV_WC_SUCCESS = 0
IBV_WC_LOC_LEN_ERR = 1
IBV_WC_LOC_QP_OP_ERR = 2
IBV_WC_LOC_PROT_ERR = 4
IBV_WC_REM_ACCESS_ERR = 5

QP_STATE_NAMES = {
    IBV_QPS_RESET: "RESET",
    IBV_QPS_INIT: "INIT",
    IBV_QPS_RTR: "RTR (Ready To Receive)",
    IBV_QPS_RTS: "RTS (Ready To Send)",
    IBV_QPS_SQD: "SQD (Send Queue Drained)",
    IBV_QPS_SQE: "SQE (Send Queue Error)",
    IBV_QPS_ERR: "ERROR",
}


def demo_rdma_verbs_workflow():
    """
    DEMO 1: Simulated RDMA Verbs API workflow.

    Shows the complete sequence of verbs calls needed to establish an RDMA
    connection and perform data transfer. This simulates what libibverbs
    does under the hood.
    """
    print("=" * 70)
    print("DEMO 1: RDMA Verbs API Workflow Simulation")
    print("=" * 70)

    class RdmaDevice:
        """Simulates an RDMA HCA device."""
        def __init__(self, name, port_count=1):
            self.name = name
            self.port_count = port_count
            self.guid = os.urandom(8).hex()
            self.context = None

        def open(self):
            self.context = {"device": self.name, "guid": self.guid}
            return self.context

    class ProtectionDomain:
        def __init__(self, context, pd_id):
            self.context = context
            self.pd_id = pd_id
            self.mrs = []
            self.qps = []

    class MemoryRegion:
        def __init__(self, pd, buf, size, access_flags):
            self.pd = pd
            self.buf = buf
            self.size = size
            self.access_flags = access_flags
            self.lkey = struct.unpack('!I', os.urandom(4))[0]
            self.rkey = struct.unpack('!I', os.urandom(4))[0]

    class CompletionQueue:
        def __init__(self, context, cqe_count):
            self.context = context
            self.cqe_count = cqe_count
            self.completions = []

        def poll(self, count=1):
            results = self.completions[:count]
            self.completions = self.completions[count:]
            return results

    class QueuePair:
        def __init__(self, pd, qp_type, send_cq, recv_cq, max_send_wr, max_recv_wr):
            self.pd = pd
            self.qp_type = qp_type
            self.send_cq = send_cq
            self.recv_cq = recv_cq
            self.max_send_wr = max_send_wr
            self.max_recv_wr = max_recv_wr
            self.qpn = struct.unpack('!I', os.urandom(4))[0] & 0xFFFFFF
            self.state = IBV_QPS_RESET
            self.send_count = 0
            self.recv_count = 0

        def modify(self, new_state, **kwargs):
            old_state = self.state
            self.state = new_state
            return old_state, new_state

        def post_send(self, wr_opcode, local_addr, length, remote_addr=0, rkey=0):
            self.send_count += 1
            cqe = {
                "wr_id": self.send_count,
                "status": IBV_WC_SUCCESS,
                "opcode": wr_opcode,
                "byte_len": length,
            }
            self.send_cq.completions.append(cqe)
            return self.send_count

        def post_recv(self, local_addr, length):
            self.recv_count += 1
            return self.recv_count

    # --- Execute the workflow ---

    print("\n  Step 1: Enumerate RDMA devices")
    devices = [RdmaDevice("mlx5_0"), RdmaDevice("mlx5_1")]
    for dev in devices:
        print(f"    Found: {dev.name} (GUID: {dev.guid})")

    print("\n  Step 2: Open device")
    ctx = devices[0].open()
    print(f"    Opened: {ctx['device']}")

    print("\n  Step 3: Allocate Protection Domain")
    pd = ProtectionDomain(ctx, pd_id=1)
    print(f"    PD created: id={pd.pd_id}")

    print("\n  Step 4: Register Memory Region")
    buf_size = 1024 * 1024  # 1 MB
    access = IBV_ACCESS_LOCAL_WRITE | IBV_ACCESS_REMOTE_WRITE | IBV_ACCESS_REMOTE_READ
    mr = MemoryRegion(pd, buf=bytearray(64), size=buf_size, access_flags=access)
    pd.mrs.append(mr)
    print(f"    MR registered: size={buf_size} bytes")
    print(f"    lkey=0x{mr.lkey:08x}  rkey=0x{mr.rkey:08x}")
    print(f"    Access: LOCAL_WRITE | REMOTE_WRITE | REMOTE_READ")

    print("\n  Step 5: Create Completion Queue")
    cq = CompletionQueue(ctx, cqe_count=256)
    print(f"    CQ created: max_cqe={cq.cqe_count}")

    print("\n  Step 6: Create Queue Pair")
    qp = QueuePair(pd, IBV_QPT_RC, send_cq=cq, recv_cq=cq,
                   max_send_wr=128, max_recv_wr=128)
    print(f"    QP created: qpn=0x{qp.qpn:06x}, type=RC")
    print(f"    Send WRs: {qp.max_send_wr}, Recv WRs: {qp.max_recv_wr}")

    print("\n  Step 7: Transition QP states")
    transitions = [
        (IBV_QPS_INIT, {"port": 1, "pkey_index": 0}),
        (IBV_QPS_RTR, {"dest_qpn": 0xABCDEF, "path_mtu": 4096, "rq_psn": 0}),
        (IBV_QPS_RTS, {"sq_psn": 0, "timeout": 14, "retry_cnt": 7}),
    ]
    for new_state, attrs in transitions:
        old, new = qp.modify(new_state, **attrs)
        attr_str = ", ".join(f"{k}={v}" for k, v in attrs.items())
        print(f"    {QP_STATE_NAMES[old]:<30} -> {QP_STATE_NAMES[new]}")
        print(f"      Attributes: {attr_str}")

    print("\n  Step 8: Post RDMA Write (one-sided)")
    wr_id = qp.post_send(
        wr_opcode=IBV_WR_RDMA_WRITE,
        local_addr=0x1000,
        length=256,
        remote_addr=0x7F000000,
        rkey=0xDEADBEEF,
    )
    print(f"    Posted RDMA Write: wr_id={wr_id}, 256 bytes")
    print(f"    Remote: addr=0x7F000000, rkey=0xDEADBEEF")

    print("\n  Step 9: Poll Completion Queue")
    completions = cq.poll(count=1)
    for c in completions:
        status = "SUCCESS" if c["status"] == IBV_WC_SUCCESS else f"ERROR({c['status']})"
        print(f"    CQE: wr_id={c['wr_id']}, status={status}, "
              f"bytes={c['byte_len']}")

    print()


def demo_one_sided_vs_two_sided():
    """
    DEMO 2: Compare one-sided and two-sided RDMA operations.

    Simulates the message flow and CPU involvement for both operation types,
    showing why one-sided operations are preferred in HFT.
    """
    print("=" * 70)
    print("DEMO 2: One-Sided vs Two-Sided RDMA Operations")
    print("=" * 70)

    class RdmaEndpoint:
        """Simulates one side of an RDMA connection."""
        def __init__(self, name):
            self.name = name
            self.memory = bytearray(4096)
            self.cpu_ops = 0
            self.operations = []
            self.total_latency_ns = 0

        def log_op(self, op, latency_ns):
            self.operations.append(op)
            self.cpu_ops += 1
            self.total_latency_ns += latency_ns

    print("\n  --- Two-Sided Send/Recv ---")
    sender = RdmaEndpoint("Server A (Sender)")
    receiver = RdmaEndpoint("Server B (Receiver)")

    # Two-sided: both CPUs involved
    steps_two_sided = [
        (receiver, "Post Recv WR (pre-post buffer)", 50),
        (sender, "Write data to local MR", 20),
        (sender, "Post Send WR", 30),
        (sender, "HCA transmits data", 400),
        (receiver, "HCA writes to Recv buffer via DMA", 100),
        (receiver, "CQE appears in Recv CQ", 50),
        (receiver, "Poll CQ and process data", 80),
        (sender, "CQE appears in Send CQ", 50),
        (sender, "Poll CQ (send confirmed)", 30),
    ]

    total_two = 0
    for endpoint, desc, latency in steps_two_sided:
        endpoint.log_op(desc, latency)
        total_two += latency
        cpu_marker = f"[{endpoint.name}]"
        print(f"    {cpu_marker:<30} {desc:<45} +{latency} ns")

    print(f"\n    Total time: {total_two} ns")
    print(f"    {sender.name} CPU ops: {sender.cpu_ops}")
    print(f"    {receiver.name} CPU ops: {receiver.cpu_ops}")
    print(f"    BOTH CPUs involved: YES")

    print("\n  --- One-Sided RDMA Write ---")
    initiator = RdmaEndpoint("Server A (Initiator)")
    target = RdmaEndpoint("Server B (Target)")

    steps_one_sided = [
        (initiator, "Write data to local MR", 20),
        (initiator, "Post RDMA Write WR (remote addr + rkey)", 30),
        (initiator, "HCA reads local MR via DMA", 50),
        (initiator, "HCA transmits RDMA Write packet", 400),
        (None, "Target HCA writes directly to MR via DMA", 100),
        (None, "Target HCA sends ACK (hardware level)", 50),
        (initiator, "CQE appears in initiator's CQ", 50),
        (initiator, "Poll CQ (write confirmed)", 30),
    ]

    total_one = 0
    for endpoint, desc, latency in steps_one_sided:
        if endpoint:
            endpoint.log_op(desc, latency)
        total_one += latency
        if endpoint:
            cpu_marker = f"[{endpoint.name}]"
        else:
            cpu_marker = "[Target HCA only]"
        print(f"    {cpu_marker:<30} {desc:<45} +{latency} ns")

    print(f"\n    Total time: {total_one} ns")
    print(f"    {initiator.name} CPU ops: {initiator.cpu_ops}")
    print(f"    {target.name} CPU ops: {target.cpu_ops}  <-- ZERO!")
    print(f"    Target CPU involved: NO (HCA handles everything)")

    print(f"\n  --- Comparison ---")
    print(f"    Two-sided total:  {total_two:>6} ns, "
          f"target CPU ops: {receiver.cpu_ops}")
    print(f"    One-sided total:  {total_one:>6} ns, "
          f"target CPU ops: {target.cpu_ops}")
    savings = (1 - total_one / total_two) * 100
    print(f"    Latency savings:  {savings:.1f}%")
    print(f"\n    HFT takeaway: One-sided RDMA Write lets you update remote")
    print(f"    state (e.g., risk limits, prices) without burning any CPU")
    print(f"    cycles on the target machine.")
    print()


def demo_memory_registration_cost():
    """
    DEMO 3: Memory registration overhead analysis.

    Demonstrates why memory registration must be done at startup in HFT
    systems, not on the hot path.
    """
    print("=" * 70)
    print("DEMO 3: Memory Registration Overhead Analysis")
    print("=" * 70)

    # Simulate registration costs for different buffer sizes
    registrations = [
        ("4 KB (single page)", 4 * 1024, 15_000),
        ("64 KB (16 pages)", 64 * 1024, 18_000),
        ("1 MB (256 pages)", 1024 * 1024, 35_000),
        ("16 MB (4096 pages)", 16 * 1024 * 1024, 85_000),
        ("256 MB (65536 pages)", 256 * 1024 * 1024, 450_000),
        ("1 GB (262144 pages)", 1024 * 1024 * 1024, 1_500_000),
    ]

    print(f"\n  {'Buffer Size':<25} {'Pages':<10} {'Reg Time (us)':<15} "
          f"{'Per-Page (ns)':<15}")
    print(f"  {'-' * 25} {'-' * 10} {'-' * 15} {'-' * 15}")

    for name, size, reg_ns in registrations:
        pages = size // 4096
        per_page = reg_ns / pages
        reg_us = reg_ns / 1000
        print(f"  {name:<25} {pages:<10} {reg_us:<15.1f} {per_page:<15.1f}")

    print("\n  Registration involves:")
    print("    1. mlock() -- pin pages in physical memory (prevent swapping)")
    print("    2. Build virtual-to-physical translation table")
    print("    3. Load translation table into HCA hardware/firmware")
    print("    4. Allocate lkey and rkey tokens")

    print("\n  Why this matters for HFT:")
    print("    - A single ibv_reg_mr() for 1 GB takes ~1.5 ms")
    print("    - That is ~1500x longer than an RDMA Write (~1 us)")
    print("    - MUST be done during initialization, NEVER on hot path")
    print("    - Pre-register all buffers at startup")
    print("    - Use memory pools with pre-registered regions")

    # Demonstrate the mlock concept
    print("\n  --- mlock() Simulation (page pinning) ---")
    pin_size = 4096 * 16  # 64 KB
    try:
        buf = mmap.mmap(-1, pin_size, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                        mmap.PROT_READ | mmap.PROT_WRITE)
        # Touch all pages to fault them in
        start = time.perf_counter_ns()
        for offset in range(0, pin_size, 4096):
            buf[offset] = 0xFF
        touch_ns = time.perf_counter_ns() - start
        buf.close()
        print(f"    Allocated and touched {pin_size} bytes ({pin_size // 4096} pages)")
        print(f"    Page fault + touch time: {touch_ns} ns "
              f"({touch_ns / (pin_size // 4096):.0f} ns/page)")
    except Exception as e:
        # mmap flags differ between platforms
        print(f"    mmap simulation: using alternative approach ({e})")
        buf = bytearray(pin_size)
        start = time.perf_counter_ns()
        for offset in range(0, pin_size, 4096):
            buf[offset] = 0xFF
        touch_ns = time.perf_counter_ns() - start
        print(f"    Allocated and touched {pin_size} bytes ({pin_size // 4096} pages)")
        print(f"    Touch time: {touch_ns} ns "
              f"({touch_ns / (pin_size // 4096):.0f} ns/page)")

    print()


def demo_rdma_vs_tcp_latency():
    """
    DEMO 4: RDMA vs TCP/IP latency breakdown comparison.

    Breaks down per-stage latency for both approaches, showing where
    RDMA eliminates overhead.
    """
    print("=" * 70)
    print("DEMO 4: RDMA vs TCP/IP Latency Breakdown")
    print("=" * 70)

    tcp_stages = [
        ("Application write() syscall", 100),
        ("Kernel: copy to socket buffer", 200),
        ("Kernel: TCP segmentation", 150),
        ("Kernel: IP routing/header", 100),
        ("Kernel: Qdisc scheduling", 80),
        ("Driver: DMA to NIC", 100),
        ("Wire propagation (1m)", 5),
        ("Remote NIC: interrupt/NAPI", 200),
        ("Remote kernel: IP/TCP processing", 250),
        ("Remote kernel: copy to app buffer", 200),
        ("Remote: wakeup / context switch", 150),
        ("Remote: read() syscall return", 100),
    ]

    rdma_send_stages = [
        ("Post Send WR (doorbell write)", 30),
        ("HCA: DMA read from local MR", 50),
        ("HCA: build RoCE/IB packet", 30),
        ("Wire propagation (1m)", 5),
        ("Remote HCA: DMA write to MR", 50),
        ("Remote HCA: CQE generation", 20),
        ("Remote: poll CQ (userspace)", 30),
    ]

    rdma_write_stages = [
        ("Post RDMA Write WR (doorbell)", 30),
        ("HCA: DMA read from local MR", 50),
        ("HCA: build RDMA Write packet", 30),
        ("Wire propagation (1m)", 5),
        ("Remote HCA: DMA write to MR", 50),
        ("Remote HCA: ACK (hardware)", 20),
        ("Local: CQE generation", 20),
        ("Local: poll CQ", 30),
    ]

    paths = [
        ("TCP/IP (kernel networking)", tcp_stages),
        ("RDMA Send/Recv (two-sided)", rdma_send_stages),
        ("RDMA Write (one-sided)", rdma_write_stages),
    ]

    for path_name, stages in paths:
        total = sum(ns for _, ns in stages)
        print(f"\n  {path_name} -- Total: {total} ns")
        print(f"  {'Stage':<45} {'ns':>6}  Visual")
        print(f"  {'-' * 45} {'-' * 6}  {'-' * 20}")
        for stage, ns in stages:
            bar = '#' * max(1, ns // 15)
            print(f"  {stage:<45} {ns:>6}  {bar}")

    # Summary comparison
    tcp_total = sum(ns for _, ns in tcp_stages)
    rdma_send_total = sum(ns for _, ns in rdma_send_stages)
    rdma_write_total = sum(ns for _, ns in rdma_write_stages)

    print(f"\n  --- Summary ---")
    print(f"  {'Method':<35} {'Total (ns)':>12} {'Speedup':>10}")
    print(f"  {'-' * 35} {'-' * 12} {'-' * 10}")
    print(f"  {'TCP/IP':<35} {tcp_total:>12} {'1.0x':>10}")
    print(f"  {'RDMA Send/Recv':<35} {rdma_send_total:>12} "
          f"{tcp_total / rdma_send_total:>9.1f}x")
    print(f"  {'RDMA Write (one-sided)':<35} {rdma_write_total:>12} "
          f"{tcp_total / rdma_write_total:>9.1f}x")

    print(f"\n  Key eliminations in RDMA vs TCP:")
    eliminated = [
        "syscall overhead (write/read)",
        "kernel socket buffer copies",
        "TCP/IP protocol processing",
        "interrupt handling / context switches",
        "Qdisc scheduling",
    ]
    for item in eliminated:
        print(f"    [ELIMINATED] {item}")
    print()


def demo_rdma_hft_architecture():
    """
    DEMO 5: RDMA-based HFT architecture patterns.

    Shows concrete HFT use cases for RDMA including shared-state
    distribution, order routing, and risk checking.
    """
    print("=" * 70)
    print("DEMO 5: RDMA Architecture Patterns for HFT")
    print("=" * 70)

    # Pattern 1: One-sided read for market data
    print("\n  PATTERN 1: Market Data Distribution via RDMA Write")
    print("""
    Market Data Server                    Trading Engines (N subscribers)
    +------------------+                  +------------------+
    |  Feed Handler    |                  | Engine 1         |
    |  +-----------+   |  RDMA Write      | +-----------+   |
    |  | Ring Buf  |---+----------------->| | Ring Buf  |   |
    |  | (MR)      |   |  (push to each)  | | (MR)      |   |
    |  +-----------+   |                  | +-----------+   |
    |  | seq: 1042 |   |                  +------------------+
    +------------------+                  +------------------+
                       |  RDMA Write      | Engine 2         |
                       +----------------->| +-----------+   |
                                          | | Ring Buf  |   |
                                          | | (MR)      |   |
                                          | +-----------+   |
                                          +------------------+

    - Server pushes updates via RDMA Write to each subscriber
    - Subscriber CPUs are NOT interrupted -- they poll local memory
    - Latency: ~1 us from server write to subscriber seeing data
    - Scalability: HCA handles all DMA, server CPU writes once
    """)

    # Pattern 2: Risk checking via RDMA Read
    print("  PATTERN 2: Risk Limit Checking via RDMA Read")
    print("""
    Trading Engine                        Risk Server
    +------------------+                  +------------------+
    |  Order Logic     |                  | Risk Limits      |
    |                  |  RDMA Read       | +-----------+   |
    |  Check limits -->+----------------->| | Position  |   |
    |  before sending  |  (one-sided)     | | limits    |   |
    |                  |<-----------------+ | (MR)      |   |
    |  Limit data      |  data returned   | +-----------+   |
    |  in local MR     |                  |                  |
    +------------------+                  | CPU never        |
                                          | interrupted!     |
                                          +------------------+

    - Trading engine reads risk limits from risk server's memory
    - Risk server's CPU is free to compute new limits
    - No serialization/deserialization -- read raw struct
    - Latency: ~1 us for limit check (vs ~10 us via TCP RPC)
    """)

    # Pattern 3: Distributed sequence numbers via atomics
    print("  PATTERN 3: Distributed Sequence Numbers via RDMA Atomics")
    print("""
    Engine A                              Sequencer
    +------------------+                  +------------------+
    | Need next seq    |  Fetch-and-Add   | +-----------+   |
    | number for order |  (atomic +1)     | | seq_num:  |   |
    |                  +----------------->| | 10042     |   |
    | Gets: 10042      |<-old value------+| +-----------+   |
    +------------------+                  +------------------+

    Engine B                                    |
    +------------------+  Fetch-and-Add         |
    | Need next seq    +----------------------->|
    | Gets: 10043      |<-old value-------------+
    +------------------+

    - RDMA Fetch-and-Add atomically increments remote counter
    - Returns old value -- guaranteed unique sequence number
    - No lock contention, no server-side software
    - Latency: ~1.5 us per atomic operation
    """)

    # Simulate throughput for different patterns
    print("  --- Throughput Analysis ---")
    patterns = [
        ("RDMA Write (market data push)", 1000, 64, 1_000_000),
        ("RDMA Read (risk check)", 1200, 128, 833_000),
        ("RDMA Send/Recv (order flow)", 1500, 256, 666_000),
        ("RDMA Atomic CAS (sequencing)", 1800, 8, 555_000),
        ("TCP/IP (baseline)", 10000, 256, 100_000),
    ]

    print(f"\n  {'Pattern':<40} {'Lat (ns)':>10} {'Msg Size':>10} "
          f"{'Msgs/sec':>12}")
    print(f"  {'-' * 40} {'-' * 10} {'-' * 10} {'-' * 12}")
    for name, lat_ns, msg_size, msgs_per_sec in patterns:
        print(f"  {name:<40} {lat_ns:>10} {msg_size:>8} B "
              f"{msgs_per_sec:>11,}")

    print()


# ---------------------------------------------------------------------------
#  KEY TAKEAWAYS
# ---------------------------------------------------------------------------

KEY_TAKEAWAYS = """
================================================================================
  KEY TAKEAWAYS -- DAY 68: RDMA
================================================================================

1. RDMA eliminates the kernel from the data path after setup. The HCA (NIC)
   handles all data transfer via DMA -- no syscalls, no copies, no interrupts
   on the data path. Sub-microsecond latency is achievable.

2. One-sided operations (RDMA Read/Write) are the killer feature for HFT:
   the target machine's CPU is NEVER involved. You can read/write remote
   memory without the remote application knowing or being interrupted.

3. Queue Pairs (QPs) are RDMA's connection endpoints. They have a state
   machine (RESET->INIT->RTR->RTS) and support Send/Recv, RDMA Read/Write,
   and Atomic operations (CAS, Fetch-and-Add).

4. Memory registration (ibv_reg_mr) pins pages and loads VA-to-PA mappings
   into the HCA. It is expensive (10-1500+ us) and MUST be done at startup,
   never on the hot path.

5. Three RDMA transports: InfiniBand (~0.5 us, dedicated fabric), RoCE v2
   (~1-2 us, over Ethernet), iWARP (~3-5 us, over TCP). HFT firms typically
   use InfiniBand or RoCE v2.

6. Protection Domains provide isolation -- they prevent one process from
   accessing another's registered memory via RDMA, which is essential since
   RDMA bypasses kernel access controls.
================================================================================
"""

if __name__ == "__main__":
    demo_rdma_verbs_workflow()
    demo_one_sided_vs_two_sided()
    demo_memory_registration_cost()
    demo_rdma_vs_tcp_latency()
    demo_rdma_hft_architecture()
    print(KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kalia, Kaminsky & Andersen, "Design Guidelines for High Performance
#   RDMA Systems" (USENIX ATC 2016) — one-sided vs two-sided verbs and
#   queue-pair/HCA tuning for lowest latency —
#   https://www.usenix.org/conference/atc16/technical-sessions/presentation/kalia
# - NVIDIA RDMA Aware Networks Programming User Manual — protection
#   domains, memory regions, queue pairs, and the ibverbs API —
#   https://docs.nvidia.com/networking/display/rdmaawareprogrammingv17
# - linux-rdma/rdma-core — libibverbs source for ibv_reg_mr,
#   ibv_post_send, ibv_poll_cq on RoCE/InfiniBand —
#   https://github.com/linux-rdma/rdma-core
# =============================================================================

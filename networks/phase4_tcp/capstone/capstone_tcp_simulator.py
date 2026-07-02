"""
Phase 4 Capstone: TCP Simulator
================================
A software TCP implementation demonstrating the core mechanisms that make
TCP reliable: three-way handshake, sequence number tracking, sliding window
flow control, retransmission with exponential backoff, Nagle's algorithm,
and four-way connection teardown.

- TCP state machine (CLOSED through TIME_WAIT)
- Three-way handshake / four-way close with sequence tracking
- Sliding window with receiver-advertised flow control
- Retransmission timeout via Jacobson/Karels algorithm (RFC 6298)
- Nagle's algorithm toggle (TCP_NODELAY)
- Simulated lossy network with configurable drop rate

HFT relevance: Trading systems disable Nagle (TCP_NODELAY) and tune socket
buffers to minimize latency. Understanding how retransmission and window
sizing affect tail latency is critical at HFT firms.

Dependencies: Python stdlib only (enum, random, time, collections).
"""
import enum
import random
import time
from collections import deque

# ---------------------------------------------------------------------------
# TCPSegment
# ---------------------------------------------------------------------------

SYN, ACK, FIN, PSH, RST = 0x02, 0x10, 0x01, 0x08, 0x04
_FLAG_NAMES = [(SYN, "SYN"), (ACK, "ACK"), (FIN, "FIN"), (PSH, "PSH"), (RST, "RST")]

def flag_str(flags: int) -> str:
    return "|".join(n for v, n in _FLAG_NAMES if flags & v) or "NONE"

class TCPSegment:
    """A single TCP segment with header fields and optional payload."""
    def __init__(self, seq=0, ack=0, flags=0, payload=b"", win=65535):
        self.seq_num, self.ack_num, self.flags = seq, ack, flags
        self.payload, self.window_size = payload, win
        self.send_time: float = 0.0

    def __repr__(self):
        p = [f"seq={self.seq_num}", f"ack={self.ack_num}",
             f"flags={flag_str(self.flags)}", f"win={self.window_size}"]
        if self.payload:
            p.append(f"len={len(self.payload)}")
        return f"Seg({', '.join(p)})"

# ---------------------------------------------------------------------------
# TCP States
# ---------------------------------------------------------------------------

class S(enum.Enum):
    CLOSED = "CLOSED"; LISTEN = "LISTEN"; SYN_SENT = "SYN_SENT"
    SYN_RECEIVED = "SYN_RECEIVED"; ESTABLISHED = "ESTABLISHED"
    FIN_WAIT_1 = "FIN_WAIT_1"; FIN_WAIT_2 = "FIN_WAIT_2"
    CLOSE_WAIT = "CLOSE_WAIT"; LAST_ACK = "LAST_ACK"
    TIME_WAIT = "TIME_WAIT"; CLOSING = "CLOSING"

# ---------------------------------------------------------------------------
# SimulatedNetwork
# ---------------------------------------------------------------------------

class SimulatedNetwork:
    """Network link with configurable loss and delay."""
    def __init__(self, loss=0.0, delay_ms=10.0, seed=42):
        self.loss, self.delay_ms = loss, delay_ms
        self.rng = random.Random(seed)
        self.sent = self.dropped = 0

    def send(self, seg: TCPSegment) -> TCPSegment | None:
        self.sent += 1
        if self.rng.random() < self.loss:
            self.dropped += 1
            return None
        return seg

# ---------------------------------------------------------------------------
# RetransmissionTimer (Jacobson/Karels, RFC 6298)
# ---------------------------------------------------------------------------

class RetransmissionTimer:
    def __init__(self):
        self.srtt = self.rttvar = None
        self.rto, self.backoff, self.retransmissions = 1.0, 0, 0

    def update(self, rtt: float):
        if self.srtt is None:
            self.srtt, self.rttvar = rtt, rtt / 2.0
        else:
            self.rttvar = 0.75 * self.rttvar + 0.25 * abs(self.srtt - rtt)
            self.srtt = 0.875 * self.srtt + 0.125 * rtt
        self.rto = max(0.2, self.srtt + 4 * self.rttvar)
        self.backoff = 0

    def current_rto(self) -> float:
        return self.rto * (2 ** self.backoff)

    def on_timeout(self):
        self.backoff = min(self.backoff + 1, 6)
        self.retransmissions += 1

# ---------------------------------------------------------------------------
# SlidingWindow
# ---------------------------------------------------------------------------

class SlidingWindow:
    """Send-side sliding window with receiver flow control."""
    def __init__(self, size=4):
        self.max_win = self.recv_win = size
        self.unacked: deque[TCPSegment] = deque()
        self.total_sent = self.total_acked = 0

    def can_send(self) -> bool:
        return min(self.max_win, self.recv_win) - len(self.unacked) > 0

    def on_send(self, seg: TCPSegment):
        self.unacked.append(seg); self.total_sent += 1

    def on_ack(self, ack_num: int) -> list[TCPSegment]:
        acked = []
        while self.unacked and self.unacked[0].seq_num < ack_num:
            acked.append(self.unacked.popleft()); self.total_acked += 1
        return acked

# ---------------------------------------------------------------------------
# NagleAlgorithm
# ---------------------------------------------------------------------------

class NagleAlgorithm:
    """Buffers small writes unless TCP_NODELAY is set."""
    def __init__(self, enabled=True, mss=1460):
        self.enabled, self.mss = enabled, mss
        self.buffer = bytearray()
        self.segments_produced = 0
        self.has_unacked = False

    def write(self, data: bytes) -> list[bytes]:
        self.buffer.extend(data)
        ready: list[bytes] = []
        if not self.enabled:                          # TCP_NODELAY
            ready.append(bytes(self.buffer)); self.buffer.clear()
            self.segments_produced += 1
            return ready
        while len(self.buffer) >= self.mss:           # full MSS segment
            ready.append(bytes(self.buffer[:self.mss]))
            self.buffer = self.buffer[self.mss:]
            self.segments_produced += 1
        if self.buffer and not self.has_unacked:      # Nagle rule
            ready.append(bytes(self.buffer)); self.buffer.clear()
            self.segments_produced += 1
        return ready

    def flush(self) -> list[bytes]:
        if self.buffer:
            self.segments_produced += 1
            d = bytes(self.buffer); self.buffer.clear(); return [d]
        return []

# ---------------------------------------------------------------------------
# TCPConnection
# ---------------------------------------------------------------------------

class TCPConnection:
    """TCP endpoint with handshake, data transfer, and teardown."""
    def __init__(self, role: str, net: SimulatedNetwork,
                 init_seq=1000, win_size=4):
        self.role, self.net = role, net
        self.state = S.CLOSED
        self.seq, self.ack = init_seq, 0
        self.window = SlidingWindow(win_size)
        self.timer = RetransmissionTimer()
        self.log: list[str] = []

    def _go(self, st: S):
        old = self.state; self.state = st
        self.log.append(f"  [{self.role}] {old.value} -> {st.value}")

    def _seg(self, fl, payload=b""):
        seg = TCPSegment(self.seq, self.ack, fl, payload, self.window.recv_win)
        seg.send_time = time.monotonic()
        return seg

    # -- Three-way handshake --
    def send_syn(self):
        seg = self._seg(SYN); self._go(S.SYN_SENT); self.seq += 1; return seg

    def recv_syn_send_synack(self, syn):
        self._go(S.LISTEN); self.ack = syn.seq_num + 1
        seg = self._seg(SYN | ACK); self._go(S.SYN_RECEIVED)
        self.seq += 1; return seg

    def recv_synack_send_ack(self, sa):
        self.ack = sa.seq_num + 1
        seg = self._seg(ACK); self._go(S.ESTABLISHED); return seg

    def recv_ack_established(self, _):
        self._go(S.ESTABLISHED)

    # -- Four-way close --
    def send_fin(self):
        seg = self._seg(FIN | ACK); self._go(S.FIN_WAIT_1)
        self.seq += 1; return seg

    def recv_fin_send_ack(self, fin):
        self.ack = fin.seq_num + 1; self._go(S.CLOSE_WAIT)
        return self._seg(ACK)

    def send_fin_passive(self):
        seg = self._seg(FIN | ACK); self._go(S.LAST_ACK)
        self.seq += 1; return seg

    def recv_ack_finwait(self, _):   self._go(S.FIN_WAIT_2)
    def recv_last_ack(self, _):      self._go(S.CLOSED)
    def close_timewait(self):        self._go(S.CLOSED)

    def recv_fin_finwait2(self, fin):
        self.ack = fin.seq_num + 1; self._go(S.TIME_WAIT)
        return self._seg(ACK)

# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def _ps(d, seg):
    print(f"    {d} {seg}")

def run_simulation():
    print("=" * 60)
    print("  PHASE 4 CAPSTONE: TCP SIMULATOR")
    print("=" * 60)
    st = dict(data=0, acks=0, retx=0, nagle_on=0, nagle_off=0)

    # -- Phase 1: Three-Way Handshake --
    print("\n--- Phase 1: Three-Way Handshake " + "-" * 27)
    net = SimulatedNetwork(loss=0.0, delay_ms=5.0)
    cli = TCPConnection("Client", net, init_seq=1000)
    srv = TCPConnection("Server", net, init_seq=5000)

    syn = cli.send_syn();           _ps("-->", syn)
    sa  = srv.recv_syn_send_synack(syn); _ps("<--", sa)
    ack = cli.recv_synack_send_ack(sa);  _ps("-->", ack)
    srv.recv_ack_established(ack)

    for e in cli.log + srv.log: print(e)
    print(f"\n  Client: {cli.state.value} seq={cli.seq} ack={cli.ack}")
    print(f"  Server: {srv.state.value} seq={srv.seq} ack={srv.ack}")

    # -- Phase 2: Sliding Window Data Transfer --
    print("\n--- Phase 2: Sliding Window Data Transfer " + "-" * 18)
    chunks = [f"DATA-{i}".encode() for i in range(8)]
    win = SlidingWindow(size=4)
    tmr = RetransmissionTimer()
    nseq = cli.seq

    for chunk in chunks:
        if not win.can_send():
            old = win.unacked[0]
            an = old.seq_num + len(old.payload)
            win.on_ack(an)
            rtt = 0.010 + random.random() * 0.005
            tmr.update(rtt)
            print(f"    <-- ACK {an}  (RTT={rtt*1000:.1f}ms, "
                  f"RTO={tmr.rto*1000:.1f}ms)")
            st["acks"] += 1
        seg = TCPSegment(nseq, 0, PSH | ACK, chunk)
        net.send(seg); win.on_send(seg); _ps("-->", seg)
        nseq += len(chunk); st["data"] += 1

    while win.unacked:
        old = win.unacked[0]; an = old.seq_num + len(old.payload)
        win.on_ack(an); print(f"    <-- ACK {an}"); st["acks"] += 1
    print(f"\n  Window: sent={win.total_sent}, acked={win.total_acked}")

    # -- Phase 3: Retransmission on Packet Loss --
    print("\n--- Phase 3: Retransmission on Packet Loss " + "-" * 16)
    lossy = SimulatedNetwork(loss=0.5, delay_ms=10.0, seed=7)
    rtmr = RetransmissionTimer()
    payload = b"IMPORTANT"

    for attempt in range(5):
        seg = TCPSegment(nseq, 0, PSH | ACK, payload)
        seg.send_time = time.monotonic()
        result = lossy.send(seg)
        if result is None:
            rto = rtmr.current_rto(); rtmr.on_timeout()
            print(f"    [LOST]      attempt {attempt+1}: seq={nseq}  "
                  f"RTO={rto*1000:.0f}ms (backoff x{2**rtmr.backoff})")
            st["retx"] += 1
        else:
            rtt = 0.012; rtmr.update(rtt)
            print(f"    [DELIVERED] attempt {attempt+1}: seq={nseq}  "
                  f"RTT={rtt*1000:.0f}ms  RTO={rtmr.rto*1000:.0f}ms")
            nseq += len(payload); break

    print(f"\n  Network: sent={lossy.sent}, dropped={lossy.dropped}, "
          f"loss={lossy.dropped/lossy.sent:.0%}")
    print(f"  Retransmissions: {rtmr.retransmissions}, "
          f"final RTO: {rtmr.current_rto()*1000:.0f}ms")

    # -- Phase 4: Nagle On vs Off --
    print("\n--- Phase 4: Nagle Algorithm (On vs Off) " + "-" * 19)
    writes = [bytes([65 + i]) for i in range(10)]  # A..J

    for label, on in [("NAGLE ON  (default)", True),
                      ("NAGLE OFF (TCP_NODELAY)", False)]:
        ng = NagleAlgorithm(enabled=on, mss=10)
        out: list[bytes] = []
        for i, w in enumerate(writes):
            ng.has_unacked = (i % 3 != 0)
            out.extend(ng.write(w))
        out.extend(ng.flush())
        print(f"  {label}: {len(out)} segment(s) for {len(writes)} writes")
        for p in out:
            print(f"    -> payload: {p!r}")
        st["nagle_on" if on else "nagle_off"] = len(out)

    print(f"\n  Nagle ON coalesces small writes -> fewer segments, higher latency")
    print(f"  TCP_NODELAY sends immediately   -> more segments, lower latency")

    # -- Phase 5: Four-Way Close --
    print("\n--- Phase 5: Four-Way Connection Close " + "-" * 21)
    cli.log.clear(); srv.log.clear()

    f1 = cli.send_fin();                _ps("-->", f1)
    a1 = srv.recv_fin_send_ack(f1);     _ps("<--", a1)
    cli.recv_ack_finwait(a1)
    f2 = srv.send_fin_passive();        _ps("<--", f2)
    a2 = cli.recv_fin_finwait2(f2);     _ps("-->", a2)
    srv.recv_last_ack(a2); cli.close_timewait()

    for e in cli.log + srv.log: print(e)
    print(f"\n  Client: {cli.state.value}  |  Server: {srv.state.value}")

    # -- Summary --
    print("\n" + "=" * 60)
    print("  SIMULATION STATISTICS")
    print("=" * 60)
    print(f"  Data segments sent:     {st['data']}")
    print(f"  ACKs received:          {st['acks']}")
    print(f"  Retransmissions:        {st['retx']}")
    print(f"  Nagle ON segments:      {st['nagle_on']}")
    print(f"  Nagle OFF segments:     {st['nagle_off']}")
    print(f"  Handshake:              3-way SYN/SYN-ACK/ACK")
    print(f"  Teardown:               4-way FIN/ACK/FIN/ACK")
    print("=" * 60)


if __name__ == "__main__":
    run_simulation()

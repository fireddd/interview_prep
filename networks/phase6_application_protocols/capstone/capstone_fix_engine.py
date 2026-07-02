"""
Phase 6 Capstone: FIX Protocol Engine
=======================================
A FIX (Financial Information eXchange) engine implementing session and
application layers -- the protocol used by virtually every electronic
trading venue and HFT firm.

Covers: FIX tag-value encoding, session state machine (Logon/Heartbeat/
Logout), sequence number management with gap detection, NewOrderSingle
and ExecutionReport message flow, order lifecycle (partial/full fills).

HFT relevance: FIX 4.2/4.4 remains the dominant order-entry protocol
at exchanges (NYSE, CME, NASDAQ). Understanding session-layer resiliency
and application-layer order flows is table stakes for trading infra roles.

Usage:  python capstone_fix_engine.py
Dependencies: Python stdlib only (time, enum).
"""
import time
from enum import Enum, auto
from typing import Dict, List, Optional

# FIX uses SOH (0x01) as the field delimiter on the wire.
# We use the real SOH for serialization and checksum computation,
# but display messages with '|' for human readability.
SOH = '\x01'
DISPLAY_DELIM = '|'

# ---------------------------------------------------------------------------
# FIX Message Types
# ---------------------------------------------------------------------------

class MsgType:
    HEARTBEAT        = "0"
    TEST_REQUEST     = "1"
    LOGON            = "A"
    LOGOUT           = "5"
    NEW_ORDER_SINGLE = "D"
    ORDER_CANCEL     = "F"
    EXECUTION_REPORT = "8"

MSG_TYPE_NAMES = {
    "0": "Heartbeat", "1": "TestRequest", "A": "Logon", "5": "Logout",
    "D": "NewOrderSingle", "F": "OrderCancelRequest", "8": "ExecutionReport",
}

# ---------------------------------------------------------------------------
# FIX Message
# ---------------------------------------------------------------------------

class FIXMessage:
    """Tag-value FIX message with serialization and parsing.

    Key tags: 8=BeginString, 9=BodyLength, 35=MsgType, 34=MsgSeqNum,
    49=SenderCompID, 56=TargetCompID, 10=CheckSum.
    """

    def __init__(self, msg_type: str = ""):
        self.tags: Dict[int, str] = {}
        if msg_type:
            self.tags[35] = msg_type

    def __setitem__(self, tag: int, value) -> None:
        self.tags[tag] = str(value)

    def __getitem__(self, tag: int) -> str:
        return self.tags[tag]

    def get(self, tag: int, default: str = "") -> str:
        return self.tags.get(tag, default)

    @property
    def msg_type(self) -> str:
        return self.tags.get(35, "")

    @property
    def msg_type_name(self) -> str:
        return MSG_TYPE_NAMES.get(self.msg_type, self.msg_type)

    def serialize(self) -> str:
        """Serialize to FIX wire format: 8=...|9=...|35=...|...|10=...|

        FIX field order is NOT arbitrary: 35=MsgType MUST be the first field
        of the body (immediately after 9=BodyLength), followed by the rest of
        the standard header in canonical order (49,56,34,52), then the message
        body fields. A pure numeric sort would place 34 before 35 and get the
        message rejected by a strict exchange gateway.
        """
        body_tags = {k: v for k, v in self.tags.items() if k not in (8, 9, 10)}
        # Canonical standard-header order; 35=MsgType leads.
        HEADER_ORDER = [35, 49, 56, 34, 52]
        ordered = [t for t in HEADER_ORDER if t in body_tags]
        ordered += [t for t in sorted(body_tags) if t not in HEADER_ORDER]
        body = SOH.join(f"{t}={body_tags[t]}" for t in ordered) + SOH
        header = f"8=FIX.4.2{SOH}9={len(body)}{SOH}"
        checksum = sum(ord(c) for c in header + body) % 256
        return f"{header}{body}10={checksum:03d}{SOH}"

    @classmethod
    def parse(cls, raw: str) -> "FIXMessage":
        """Parse a FIX message string into a FIXMessage object."""
        msg = cls()
        for pair in raw.rstrip(SOH).split(SOH):
            if "=" in pair:
                tag, value = pair.split("=", 1)
                msg.tags[int(tag)] = value
        return msg

    def __repr__(self) -> str:
        return f"FIXMessage({self.msg_type_name}, seq={self.get(34, '?')})"

# ---------------------------------------------------------------------------
# Session State
# ---------------------------------------------------------------------------

class SessionState(Enum):
    DISCONNECTED = auto()
    LOGON_SENT   = auto()
    ACTIVE       = auto()
    LOGOUT_SENT  = auto()

# ---------------------------------------------------------------------------
# FIX Session
# ---------------------------------------------------------------------------

class FIXSession:
    """FIX session layer: sequence numbers, logon/logout, heartbeats."""

    def __init__(self, sender: str, target: str, heartbeat_interval: int = 30):
        self.sender = sender
        self.target = target
        self.heartbeat_interval = heartbeat_interval
        self.state = SessionState.DISCONNECTED
        self.send_seq = 1
        self.recv_seq = 1
        self.sent_messages: List[FIXMessage] = []
        self.recv_messages: List[FIXMessage] = []

    def _stamp(self, msg: FIXMessage) -> FIXMessage:
        """Add session-level fields and increment sequence number."""
        msg[8] = "FIX.4.2"
        msg[49] = self.sender
        msg[56] = self.target
        msg[34] = self.send_seq
        msg[52] = time.strftime("%Y%m%d-%H:%M:%S")
        self.send_seq += 1
        self.sent_messages.append(msg)
        return msg

    def create_logon(self) -> FIXMessage:
        msg = FIXMessage(MsgType.LOGON)
        msg[98], msg[108] = 0, self.heartbeat_interval  # EncryptMethod, HeartBtInt
        self.state = SessionState.LOGON_SENT
        return self._stamp(msg)

    def create_heartbeat(self, test_req_id: str = "") -> FIXMessage:
        msg = FIXMessage(MsgType.HEARTBEAT)
        if test_req_id: msg[112] = test_req_id
        return self._stamp(msg)

    def create_test_request(self, test_req_id: str) -> FIXMessage:
        msg = FIXMessage(MsgType.TEST_REQUEST)
        msg[112] = test_req_id
        return self._stamp(msg)

    def create_logout(self, text: str = "") -> FIXMessage:
        msg = FIXMessage(MsgType.LOGOUT)
        if text: msg[58] = text
        self.state = SessionState.LOGOUT_SENT
        return self._stamp(msg)

    def validate_incoming(self, msg: FIXMessage) -> Optional[str]:
        """Validate sequence number. Returns error string or None."""
        incoming_seq = int(msg.get(34, "0"))
        if incoming_seq == 0:
            return "Missing MsgSeqNum"
        if incoming_seq < self.recv_seq:
            return f"SeqNum too low: got {incoming_seq}, expected {self.recv_seq}"
        if incoming_seq > self.recv_seq:
            gap = incoming_seq - self.recv_seq
            self.recv_seq = incoming_seq + 1
            self.recv_messages.append(msg)
            return f"SeqNum gap detected: expected {incoming_seq - gap}, got {incoming_seq} (gap={gap})"
        self.recv_seq = incoming_seq + 1
        self.recv_messages.append(msg)
        return None

    def handle_logon_response(self, msg: FIXMessage) -> None:
        if msg.msg_type == MsgType.LOGON and self.state == SessionState.LOGON_SENT:
            self.state = SessionState.ACTIVE

    def handle_logout_response(self, msg: FIXMessage) -> None:
        if msg.msg_type == MsgType.LOGOUT:
            self.state = SessionState.DISCONNECTED

# ---------------------------------------------------------------------------
# FIX Engine
# ---------------------------------------------------------------------------

class FIXEngine:
    """Manages session + application layer, routes messages."""

    def __init__(self, sender: str, target: str):
        self.session = FIXSession(sender, target)
        self.order_count = 0

    def send(self, msg: FIXMessage) -> str:
        return msg.serialize()

    def receive(self, raw: str) -> FIXMessage:
        msg = FIXMessage.parse(raw)
        error = self.session.validate_incoming(msg)
        if error:
            print(f"    [WARN] {error}")
        self.session.handle_logon_response(msg)
        self.session.handle_logout_response(msg)
        return msg

    def new_order_single(self, symbol: str, side: str, qty: int,
                         ord_type: str = "2", price: float = 0.0) -> FIXMessage:
        """Create a NewOrderSingle (35=D) message."""
        self.order_count += 1
        msg = FIXMessage(MsgType.NEW_ORDER_SINGLE)
        msg[11] = f"ORD-{self.order_count:04d}"   # ClOrdID
        msg[55] = symbol                           # Symbol
        msg[54] = side                             # Side: 1=Buy, 2=Sell
        msg[38] = qty                              # OrderQty
        msg[40] = ord_type                         # OrdType: 1=Market, 2=Limit
        if price > 0:
            msg[44] = f"{price:.2f}"               # Price
        msg[60] = time.strftime("%Y%m%d-%H:%M:%S") # TransactTime
        return self.session._stamp(msg)

    def order_cancel_request(self, orig_cl_ord_id: str, symbol: str,
                             side: str) -> FIXMessage:
        """Create an OrderCancelRequest (35=F)."""
        self.order_count += 1
        msg = FIXMessage(MsgType.ORDER_CANCEL)
        msg[11] = f"CXL-{self.order_count:04d}"
        msg[41] = orig_cl_ord_id                   # OrigClOrdID
        msg[55] = symbol
        msg[54] = side
        msg[60] = time.strftime("%Y%m%d-%H:%M:%S")
        return self.session._stamp(msg)

# ---------------------------------------------------------------------------
# Exchange Simulator
# ---------------------------------------------------------------------------

class ExchangeSimulator:
    """Simulates an exchange: responds to orders with execution reports."""

    def __init__(self, sender: str, target: str):
        self.session = FIXSession(sender, target)
        self.exec_count = 0
        self.order_id_counter = 0

    def handle_logon(self, incoming: FIXMessage) -> FIXMessage:
        msg = FIXMessage(MsgType.LOGON)
        msg[98], msg[108] = 0, incoming.get(108, "30")
        return self.session._stamp(msg)

    def handle_heartbeat(self) -> FIXMessage:
        return self.session._stamp(FIXMessage(MsgType.HEARTBEAT))

    def handle_logout(self, text: str = "") -> FIXMessage:
        msg = FIXMessage(MsgType.LOGOUT)
        if text: msg[58] = text
        self.session.state = SessionState.DISCONNECTED
        return self.session._stamp(msg)

    def _exec_report(self, cl_ord_id: str, symbol: str, side: str,
                     exec_type: str, ord_status: str, last_qty: int,
                     leaves_qty: int, cum_qty: int, price: str) -> FIXMessage:
        self.exec_count += 1
        self.order_id_counter += 1
        msg = FIXMessage(MsgType.EXECUTION_REPORT)
        msg[37] = f"EXCH-{self.order_id_counter:04d}"  # OrderID
        msg[17] = f"EXEC-{self.exec_count:04d}"        # ExecID
        msg[11] = cl_ord_id
        msg[55] = symbol
        msg[54] = side
        msg[150] = exec_type       # ExecType: 0=New, 1=PartialFill, 2=Fill
        msg[39] = ord_status       # OrdStatus: 0=New, 1=PartialFill, 2=Filled
        msg[32] = last_qty         # LastQty
        msg[151] = leaves_qty      # LeavesQty
        msg[14] = cum_qty          # CumQty
        msg[31] = price            # LastPx
        msg[60] = time.strftime("%Y%m%d-%H:%M:%S")
        return self.session._stamp(msg)

    def fill_order(self, order_msg: FIXMessage) -> List[FIXMessage]:
        """Immediately fill the entire order."""
        cid, sym, side = order_msg[11], order_msg[55], order_msg[54]
        qty, price = int(order_msg[38]), order_msg.get(44, "0.00")
        ack = self._exec_report(cid, sym, side, "0", "0", 0, qty, 0, price)
        fill = self._exec_report(cid, sym, side, "2", "2", qty, 0, qty, price)
        return [ack, fill]

    def partial_fill_order(self, order_msg: FIXMessage,
                           fill_sizes: List[int]) -> List[FIXMessage]:
        """Fill in multiple tranches."""
        cid, sym, side = order_msg[11], order_msg[55], order_msg[54]
        qty, price = int(order_msg[38]), order_msg.get(44, "0.00")
        reports = [self._exec_report(cid, sym, side, "0", "0", 0, qty, 0, price)]
        cum = 0
        for fill_qty in fill_sizes:
            cum += fill_qty
            leaves = qty - cum
            et = "2" if leaves == 0 else "1"
            reports.append(self._exec_report(
                cid, sym, side, et, et, fill_qty, leaves, cum, price))
        return reports

# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

EXEC_LABELS = {"0": "New", "1": "PartialFill", "2": "Fill"}

def _wire(direction: str, msg: FIXMessage, raw: str) -> None:
    arrow = "-->" if direction == "SEND" else "<--"
    display = raw.replace(SOH, DISPLAY_DELIM)
    print(f"  {arrow} [{direction}] {msg.msg_type_name} (seq={msg.get(34, '?')})")
    print(f"      {display[:90]}{'...' if len(display) > 90 else ''}")

def run_simulation():
    print("=" * 60)
    print("  PHASE 6 CAPSTONE: FIX PROTOCOL ENGINE")
    print("=" * 60)

    engine = FIXEngine("CLIENT1", "EXCHANGE")
    exchange = ExchangeSimulator("EXCHANGE", "CLIENT1")

    def phase(n, title):
        print(f"\n[Phase {n}] {title}")
        print("-" * 60)

    def send_recv(msg, handler_result):
        _wire("SEND", msg, engine.send(msg))
        raw_r = handler_result.serialize()
        _wire("RECV", handler_result, raw_r)
        return engine.receive(raw_r)

    # -- Phase 1: Logon --
    phase(1, "Logon Handshake")
    logon = engine.session.create_logon()
    send_recv(logon, exchange.handle_logon(FIXMessage.parse(engine.send(logon))))
    print(f"    Session state: {engine.session.state.name}")

    # -- Phase 2: Heartbeats --
    phase(2, "Heartbeat Exchange")
    send_recv(engine.session.create_heartbeat(), exchange.handle_heartbeat())
    treq = engine.session.create_test_request("TEST001")
    send_recv(treq, exchange.session.create_heartbeat("TEST001"))

    # -- Phase 3: Full Fill --
    phase(3, "NewOrderSingle -> Full Fill")
    order1 = engine.new_order_single("AAPL", "1", 100, price=189.50)
    _wire("SEND", order1, engine.send(order1))
    print(f"    Order: Buy 100 AAPL @ 189.50 (ClOrdID={order1[11]})")
    for rpt in exchange.fill_order(FIXMessage.parse(engine.send(order1))):
        raw_r = rpt.serialize()
        _wire("RECV", rpt, raw_r)
        engine.receive(raw_r)
        print(f"    ExecType={EXEC_LABELS.get(rpt[150])} LeavesQty={rpt[151]} CumQty={rpt[14]}")

    # -- Phase 4: Partial Fills --
    phase(4, "NewOrderSingle -> Partial Fills")
    order2 = engine.new_order_single("MSFT", "2", 500, price=420.75)
    raw = engine.send(order2)
    _wire("SEND", order2, raw)
    print(f"    Order: Sell 500 MSFT @ 420.75 (ClOrdID={order2[11]})")
    for rpt in exchange.partial_fill_order(FIXMessage.parse(raw), [200, 150, 150]):
        raw_r = rpt.serialize()
        _wire("RECV", rpt, raw_r)
        engine.receive(raw_r)
        print(f"    ExecType={EXEC_LABELS.get(rpt[150])} LeavesQty={rpt[151]} CumQty={rpt[14]}")

    # -- Phase 5: Sequence Gap --
    phase(5, "Sequence Number Gap Detection")
    gap_msg = FIXMessage(MsgType.HEARTBEAT)
    gap_msg[34] = exchange.session.send_seq + 5
    gap_msg[49], gap_msg[56] = "EXCHANGE", "CLIENT1"
    exchange.session.send_seq += 6
    raw_gap = gap_msg.serialize()
    _wire("RECV", gap_msg, raw_gap)
    engine.receive(raw_gap)
    print(f"    Client recv_seq now: {engine.session.recv_seq}")
    resp = exchange.session.create_heartbeat()
    _wire("RECV", resp, resp.serialize())
    engine.receive(resp.serialize())

    # -- Phase 6: Logout --
    phase(6, "Logout Sequence")
    logout = engine.session.create_logout("End of session")
    _wire("SEND", logout, engine.send(logout))
    print(f"    Session state: {engine.session.state.name}")
    resp = exchange.handle_logout("Confirmed")
    _wire("RECV", resp, resp.serialize())
    engine.receive(resp.serialize())
    print(f"    Session state: {engine.session.state.name}")

    # -- Session Statistics --
    s = engine.session
    print("\n" + "=" * 60)
    print("  SESSION STATISTICS")
    print("=" * 60)
    for label, val in [("Sent", len(s.sent_messages)), ("Received", len(s.recv_messages)),
                       ("Next send seq", s.send_seq), ("Next recv seq", s.recv_seq),
                       ("Orders", engine.order_count), ("Exec reports", exchange.exec_count),
                       ("Final state", s.state.name)]:
        print(f"  {label + ':':<22} {val}")
    print(f"\n{'='*60}\n  MESSAGE LOG\n{'='*60}")
    for m in s.sent_messages:
        print(f"  seq={m.get(34):>3}  {m.msg_type_name:<22} -> {m.get(56)}")
    for m in s.recv_messages:
        print(f"  seq={m.get(34):>3}  {m.msg_type_name:<22} <- {m.get(49)}")

if __name__ == "__main__":
    run_simulation()

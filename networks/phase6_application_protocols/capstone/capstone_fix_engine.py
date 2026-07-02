"""
Phase 6 Capstone: FIX Protocol Engine
=======================================
A FIX (Financial Information eXchange) engine implementing session and
application layers -- the protocol used by virtually every electronic
trading venue and HFT firm.

Covers: FIX tag-value encoding, session state machine (Logon/Heartbeat/
Logout), sequence number management with gap detection, NewOrderSingle
and ExecutionReport message flow, order lifecycle (partial/full fills),
and -- the part interviewers at HRT/Headlands/DE Shaw actually probe --
full session-layer RECOVERY: ResendRequest, message replay with
PossDupFlag/OrigSendingTime, and SequenceReset-GapFill.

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
    RESEND_REQUEST   = "2"   # receiver -> sender: "replay seqnums B..E"
    SEQUENCE_RESET   = "4"   # sender -> receiver: GapFill / reset expected seqnum
    LOGON            = "A"
    LOGOUT           = "5"
    NEW_ORDER_SINGLE = "D"
    ORDER_CANCEL     = "F"
    EXECUTION_REPORT = "8"

MSG_TYPE_NAMES = {
    "0": "Heartbeat", "1": "TestRequest", "2": "ResendRequest",
    "4": "SequenceReset", "A": "Logon", "5": "Logout",
    "D": "NewOrderSingle", "F": "OrderCancelRequest", "8": "ExecutionReport",
}

# Admin/session message types. In a resend, these carry no business value once
# the moment has passed (a stale heartbeat is useless), so instead of replaying
# them one-by-one the sender collapses a contiguous run of them into a single
# SequenceReset-GapFill that just advances the receiver's expected seqnum.
ADMIN_MSG_TYPES = {"0", "1", "2", "4", "5", "A"}

# Recovery-related tags (see also the tag reference in day_44_fix_protocol.py):
#   7   BeginSeqNo       first seqnum to resend (ResendRequest)
#   16  EndSeqNo         last seqnum to resend; 0 means "up to infinity"
#   43  PossDupFlag      "Y" => this is a possible duplicate / retransmission
#   122 OrigSendingTime  the SendingTime (52) of the ORIGINAL transmission
#   123 GapFillFlag      "Y" => SequenceReset is a gap fill (not a hard reset)
#   36  NewSeqNo         the seqnum the receiver should expect next
#   112 TestReqID        echoed back in the Heartbeat answering a TestRequest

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
        self.send_seq = 1        # next OUTBOUND MsgSeqNum we will assign
        self.recv_seq = 1        # next INBOUND MsgSeqNum we EXPECT to see
        self.sent_messages: List[FIXMessage] = []
        self.recv_messages: List[FIXMessage] = []
        # Persistent store of everything we sent, keyed by its MsgSeqNum, so we
        # can honour a ResendRequest. Real engines persist this to disk because
        # it must survive a process restart and reconnect.
        self.message_store: Dict[int, FIXMessage] = {}

    def _stamp(self, msg: FIXMessage) -> FIXMessage:
        """Add session-level fields, assign+advance the outbound seqnum, store."""
        seq = self.send_seq
        msg[8] = "FIX.4.2"
        msg[49] = self.sender
        msg[56] = self.target
        msg[34] = seq
        msg[52] = time.strftime("%Y%m%d-%H:%M:%S")
        self.send_seq += 1
        self.sent_messages.append(msg)
        self.message_store[seq] = msg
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

    # -----------------------------------------------------------------------
    # SESSION-LAYER RECOVERY
    # -----------------------------------------------------------------------
    # FIX runs over TCP, so why does it need its own retransmission? Because
    # TCP only guarantees delivery WHILE THE CONNECTION LIVES. If the socket
    # drops mid-session and you reconnect, TCP has forgotten everything; the
    # bytes in the kernel send buffer are gone. FIX layers exactly-once,
    # in-order delivery ON TOP of TCP using MsgSeqNum (34) so a reconnecting
    # session can prove which messages the peer missed and replay them.

    def process_incoming(self, msg: FIXMessage) -> tuple:
        """Core inbound seqnum state machine. Returns (action, detail).

        Actions:
          ("accept",     seq)          in-sequence, consumed normally
          ("gap",        (begin, end)) seq HIGHER than expected -> ResendRequest
          ("fatal_low",  seq)          seq LOWER than expected, NO PossDup -> LOGOUT
          ("dup_ignore", seq)          seq LOWER than expected WITH PossDup -> drop
          ("gapfill",    new_seq)      SequenceReset-GapFill -> jump expected seqnum
          ("reject_gapfill", new_seq)  GapFill tried to move seqnum BACKWARDS
        """
        seq = int(msg.get(34, "0"))
        poss_dup = msg.get(43) == "Y"

        # SequenceReset-GapFill: the peer is telling us "don't wait for the
        # messages in this range, just advance your expected seqnum to 36".
        if msg.msg_type == MsgType.SEQUENCE_RESET and msg.get(123) == "Y":
            new_seq = int(msg.get(36, "0"))
            if new_seq < self.recv_seq:
                # A GapFill may only move the sequence FORWARD.
                return ("reject_gapfill", new_seq)
            self.recv_seq = new_seq
            return ("gapfill", new_seq)

        if seq < self.recv_seq:
            # Lower-than-expected is the dangerous case.
            if poss_dup:
                # A retransmission we've already processed -- safe to discard.
                return ("dup_ignore", seq)
            # A LOW seqnum with NO PossDupFlag means the two sides disagree on
            # session state (e.g. the peer reset without telling us). This is
            # unrecoverable in-band: the spec says LOGOUT and reconnect.
            return ("fatal_low", seq)

        if seq > self.recv_seq:
            # Gap: we expected `recv_seq` but got something higher. Request the
            # missing run [recv_seq .. seq-1]. Do NOT advance recv_seq and do
            # NOT consume this message yet -- we queue it until the gap fills.
            return ("gap", (self.recv_seq, seq - 1))

        # In sequence: consume it and advance.
        self.recv_seq += 1
        self.recv_messages.append(msg)
        return ("accept", seq)

    def create_resend_request(self, begin: int, end: int) -> FIXMessage:
        """Build a ResendRequest (35=2). EndSeqNo 0 => 'through infinity'."""
        msg = FIXMessage(MsgType.RESEND_REQUEST)
        msg[7] = begin        # BeginSeqNo
        msg[16] = end         # EndSeqNo (0 = up to the latest)
        return self._stamp(msg)

    def _replay_app_message(self, stored: FIXMessage) -> FIXMessage:
        """Clone a stored app message for retransmission with PossDup set.

        The retransmission KEEPS the original MsgSeqNum (34) -- that's the whole
        point -- and adds 43=Y (PossDupFlag) plus 122=OrigSendingTime so the
        receiver can tell a replay from a fresh message.
        """
        clone = FIXMessage(stored.msg_type)
        for tag, value in stored.tags.items():
            clone.tags[tag] = value
        clone[43] = "Y"                                   # PossDupFlag
        clone[122] = stored.get(52, "")                   # OrigSendingTime
        clone[52] = time.strftime("%Y%m%d-%H:%M:%S")      # new SendingTime
        return clone

    def _gap_fill(self, run_begin: int, new_seq: int) -> FIXMessage:
        """Collapse an admin-message run [run_begin..new_seq-1] into a GapFill."""
        msg = FIXMessage(MsgType.SEQUENCE_RESET)
        msg[49] = self.sender
        msg[56] = self.target
        msg[34] = run_begin       # GapFill sits at the start of the run it fills
        msg[43] = "Y"             # PossDupFlag (a GapFill is always a "dup")
        msg[123] = "Y"            # GapFillFlag: this is a fill, not a hard reset
        msg[36] = new_seq         # NewSeqNo: expected seqnum after the fill
        msg[52] = time.strftime("%Y%m%d-%H:%M:%S")
        return msg

    def handle_resend_request(self, begin: int, end: int) -> List[FIXMessage]:
        """Answer a ResendRequest(begin..end) with the replay stream.

        App messages are replayed individually (PossDup). Contiguous runs of
        admin/session messages -- and any gaps where we have nothing stored --
        are collapsed into a single SequenceReset-GapFill. EndSeqNo 0 means
        'everything from begin up to the last message we sent'.
        """
        if end == 0:
            end = self.send_seq - 1
        resends: List[FIXMessage] = []
        run_begin: Optional[int] = None   # start of the pending admin/gap run

        def flush_run(next_seq: int) -> None:
            nonlocal run_begin
            if run_begin is not None:
                resends.append(self._gap_fill(run_begin, next_seq))
                run_begin = None

        for seq in range(begin, end + 1):
            stored = self.message_store.get(seq)
            is_admin = stored is None or stored.msg_type in ADMIN_MSG_TYPES
            if is_admin:
                if run_begin is None:
                    run_begin = seq
            else:
                # An app message ends the admin run: fill [run_begin..seq-1],
                # then replay this message at its original seqnum.
                flush_run(seq)
                resends.append(self._replay_app_message(stored))
        # Flush any trailing admin run: it advances the peer past `end`.
        flush_run(end + 1)
        return resends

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

# ---------------------------------------------------------------------------
# Recovery Demo: drop -> gap detect -> ResendRequest -> replay + GapFill
# ---------------------------------------------------------------------------

def _show(tag_dir: str, msg: FIXMessage) -> None:
    """Print one wire line for the recovery demo (SOH shown as |)."""
    raw = msg.serialize().replace(SOH, DISPLAY_DELIM)
    flags = []
    if msg.get(43) == "Y":
        flags.append("PossDup")
    if msg.get(123) == "Y":
        flags.append(f"GapFill->NewSeqNo={msg.get(36)}")
    if msg.msg_type == MsgType.RESEND_REQUEST:
        flags.append(f"BeginSeqNo={msg.get(7)} EndSeqNo={msg.get(16)}")
    suffix = ("  [" + ", ".join(flags) + "]") if flags else ""
    print(f"  {tag_dir} {msg.msg_type_name:<15} seq={msg.get(34, '?'):>2}{suffix}")
    print(f"       {raw[:96]}{'...' if len(raw) > 96 else ''}")


def run_recovery_demo():
    print("\n" + "=" * 68)
    print("  FIX SESSION-LAYER RECOVERY: gap -> ResendRequest -> GapFill")
    print("=" * 68)
    print("""
  Why this exists: TCP guarantees delivery only while the socket lives. On a
  reconnect the kernel buffers are gone, so FIX proves what was missed via
  MsgSeqNum(34) and replays it. That replay logic is what this demo exercises.
""")

    exchange = FIXSession("EXCHANGE", "CLIENT1")
    client = FIXSession("CLIENT1", "EXCHANGE")

    def deliver_to_client(msg: FIXMessage):
        """Client receives a message from the exchange; returns the action."""
        return client.process_incoming(FIXMessage.parse(msg.serialize()))

    def deliver_to_exchange(msg: FIXMessage):
        return exchange.process_incoming(FIXMessage.parse(msg.serialize()))

    # -- Phase A: normal in-sequence traffic, both sides synced through seq 2 --
    print("[A] Establish session (both directions reach expected seqnum 3)")
    for factory, note in [
        (lambda: exchange._stamp(FIXMessage(MsgType.LOGON)), "exch->client"),
        (lambda: exchange._stamp(FIXMessage(MsgType.HEARTBEAT)), "exch->client"),
    ]:
        m = factory()
        act, _ = deliver_to_client(m)
        assert act == "accept"
    for _ in range(2):
        c = client._stamp(FIXMessage(MsgType.HEARTBEAT))
        act, _ = deliver_to_exchange(c)
        assert act == "accept"
    print(f"    client expects inbound seq={client.recv_seq}, "
          f"exchange expects inbound seq={exchange.recv_seq}")
    assert client.recv_seq == 3 and exchange.recv_seq == 3

    # -- Phase B: exchange sends a burst (mixed admin + app); network drops 3-5 --
    print("\n[B] Exchange sends seq 3,4,5,6 -- but 3,4,5 are LOST in transit")
    burst = [
        exchange._stamp(FIXMessage(MsgType.HEARTBEAT)),          # seq 3 (admin)
        _mk_exec(exchange, "ORD-0001", "AAPL", "2"),             # seq 4 (app)
        exchange._stamp(FIXMessage(MsgType.HEARTBEAT)),          # seq 5 (admin)
        _mk_exec(exchange, "ORD-0002", "MSFT", "2"),             # seq 6 (app)
    ]
    for m in burst[:3]:
        print(f"    x DROPPED  {m.msg_type_name:<15} seq={m.get(34)}")
    trigger = burst[3]
    print("    Only seq 6 arrives at the client:")
    _show("<--", trigger)

    # -- Client detects the gap and issues a ResendRequest --
    action, detail = deliver_to_client(trigger)
    assert action == "gap", f"expected gap, got {action}"
    begin, end = detail
    print(f"\n    GAP DETECTED: expected {begin}, received {trigger.get(34)} "
          f"-> request replay of [{begin}..{end}]")
    assert (begin, end) == (3, 5)
    buffered_trigger = trigger  # queue the out-of-order msg until the gap fills

    resend_req = client.create_resend_request(begin, end)
    _show("-->", resend_req)
    deliver_to_exchange(resend_req)  # keep exchange's inbound seqnum tracking honest
    assert int(resend_req[7]) == 3 and int(resend_req[16]) == 5

    # -- Phase C: exchange replays; admin msgs collapse into SequenceReset-GapFill
    print("\n[C] Exchange answers ResendRequest(3,5):")
    print("    - seq 3 (Heartbeat) : stale admin -> collapse into GapFill")
    print("    - seq 4 (ExecReport): business msg -> replay with PossDup=Y")
    print("    - seq 5 (Heartbeat) : stale admin -> collapse into GapFill")
    replay = exchange.handle_resend_request(begin, end)

    # Expected shape: GapFill(34=3,NewSeqNo=4), ExecReport(34=4,PossDup),
    #                 GapFill(34=5,NewSeqNo=6).
    kinds = [(m.msg_type, m.get(34), m.get(36)) for m in replay]
    assert kinds == [("4", "3", "4"), ("8", "4", ""), ("4", "5", "6")], kinds
    assert replay[1].get(43) == "Y" and replay[1].get(122) != ""  # PossDup + OrigSendingTime

    print()
    for m in replay:
        _show("<--", m)
        act, det = deliver_to_client(m)
        assert act in ("gapfill", "accept"), act

    print(f"\n    After replay, client expects inbound seq={client.recv_seq}")
    assert client.recv_seq == 6

    # -- Re-process the queued out-of-order message now that the gap is filled --
    print("    Re-processing the buffered seq 6 that originally triggered the gap:")
    act, _ = deliver_to_client(buffered_trigger)
    _show("<--", buffered_trigger)
    assert act == "accept"
    print(f"    client expects inbound seq={client.recv_seq}  <-- back in sync")

    # -- Phase D: the LOW-seqnum rule --------------------------------------
    print("\n[D] Low-seqnum rule (expected {}, both crafted messages are BELOW it)"
          .format(client.recv_seq))
    stale = FIXMessage(MsgType.HEARTBEAT)
    stale[34], stale[49], stale[56] = 2, "EXCHANGE", "CLIENT1"
    act, _ = client.process_incoming(stale)
    print(f"    seq=2, NO PossDup  -> {act}  (fatal: session must LOGOUT + reconnect)")
    assert act == "fatal_low"

    dup = FIXMessage(MsgType.HEARTBEAT)
    dup[34], dup[43], dup[49], dup[56] = 4, "Y", "EXCHANGE", "CLIENT1"
    act, _ = client.process_incoming(dup)
    print(f"    seq=4, PossDup=Y   -> {act}  (already seen: silently discarded)")
    assert act == "dup_ignore"

    # -- Phase E: liveness (Heartbeat / TestRequest) -----------------------
    print("\n[E] Liveness: TestRequest(35=1) forces a Heartbeat(35=0) echoing TestReqID")
    treq = client._stamp(FIXMessage(MsgType.TEST_REQUEST))
    treq[112] = "TR-42"
    deliver_to_exchange(treq)
    _show("-->", treq)
    hb = exchange._stamp(FIXMessage(MsgType.HEARTBEAT))
    hb[112] = "TR-42"          # echo the TestReqID back
    act, _ = deliver_to_client(hb)
    _show("<--", hb)
    assert act == "accept" and hb.get(112) == "TR-42"

    # -- Final reconciliation ---------------------------------------------
    print("\n" + "-" * 68)
    print("  RECONCILIATION")
    print("-" * 68)
    print(f"  exchange next outbound seq : {exchange.send_seq}")
    print(f"  client   expected inbound  : {client.recv_seq}")
    print(f"  client   next outbound seq : {client.send_seq}")
    print(f"  exchange expected inbound  : {exchange.recv_seq}")
    # The receiver's "next expected inbound" must equal the sender's "next
    # outbound" in BOTH directions, or the session is desynchronised.
    assert client.recv_seq == exchange.send_seq, "exch->client seqnums diverged"
    assert exchange.recv_seq == client.send_seq, "client->exch seqnums diverged"
    print("\n  ASSERTS PASSED: both directions are back in lock-step. "
          "Recovery complete.")


def _mk_exec(session: FIXSession, cl_ord_id: str, symbol: str, side: str) -> FIXMessage:
    """Small helper: a filled ExecutionReport used by the recovery demo."""
    msg = FIXMessage(MsgType.EXECUTION_REPORT)
    msg[11] = cl_ord_id
    msg[55] = symbol
    msg[54] = side
    msg[150] = "2"   # ExecType=Fill
    msg[39] = "2"    # OrdStatus=Filled
    return session._stamp(msg)


if __name__ == "__main__":
    run_simulation()
    run_recovery_demo()

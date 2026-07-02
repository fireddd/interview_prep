"""
Exercise Day 44: FIX Protocol (Financial Information eXchange)

FIX is the de facto messaging standard for electronic trading. Every HFT firm,
exchange, and broker-dealer uses FIX for order routing, execution reporting,
and market data. Understanding FIX internals is table stakes for any trading
systems interview.

Key concepts:
- FIX messages are sequences of tag=value pairs separated by SOH (0x01)
- Every message starts with BeginString (tag 8), BodyLength (tag 9), MsgType (tag 35)
- Every message ends with CheckSum (tag 10)
- BodyLength counts bytes from tag 35 up to (but not including) the checksum delimiter
- CheckSum = sum of all bytes (from tag 8 through the SOH before tag 10) mod 256,
  formatted as a zero-padded 3-digit string
- Sequence numbers (tag 34) track message ordering per session

Instructions:
1. Answer the quiz questions (Q1-Q5) by reading each question and selecting A-D.
2. Implement the exercise functions. Each has a docstring describing the task.
3. Compare your implementations with the solutions at the bottom.
4. Run the file to see solution output and verify correctness.
"""
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


SOH = "\x01"  # ASCII Start of Header, the FIX field delimiter


# =============================================================================
# QUIZ SECTION
# =============================================================================

"""
Q1: In a FIX message, what is the correct order of the mandatory header tags?

    A) MsgType(35), BeginString(8), BodyLength(9)
    B) BeginString(8), BodyLength(9), MsgType(35)
    C) BodyLength(9), BeginString(8), MsgType(35)
    D) BeginString(8), MsgType(35), BodyLength(9)


Q2: The FIX checksum is calculated as:

    A) CRC32 of the entire message including the checksum tag itself
    B) MD5 hash of the message body truncated to 3 characters
    C) Sum of all ASCII byte values from tag 8 to the SOH before tag 10, mod 256
    D) XOR of all bytes in the message body, zero-padded to 3 digits


Q3: Which FIX MsgType value represents a NewOrderSingle?

    A) 8
    B) 0
    C) A
    D) D


Q4: What happens when a FIX engine detects a sequence number gap?

    A) It silently drops the message and continues
    B) It sends a ResendRequest (MsgType 2) for the missing range
    C) It terminates the TCP connection immediately
    D) It resets both sides' sequence numbers to 1


Q5: Tag 9 (BodyLength) counts the number of bytes in:

    A) The entire message from tag 8 through tag 10
    B) Only the application-level tags, excluding all header and trailer tags
    C) From the start of tag 35 to the SOH immediately before tag 10
    D) From the SOH after tag 9 to the end of the message including tag 10
"""


# =============================================================================
# QUIZ ANSWERS
# =============================================================================

"""
A1: B) BeginString(8), BodyLength(9), MsgType(35)
    The FIX standard mandates this exact ordering. BeginString identifies the
    protocol version (e.g., FIX.4.2), BodyLength allows the receiver to know
    how many bytes to read, and MsgType tells the engine how to parse the rest.

A2: C) Sum of all ASCII byte values from tag 8 to the SOH before tag 10, mod 256
    The checksum is intentionally simple for speed -- critical in HFT contexts.
    It covers everything from the first byte of tag 8 through the SOH that
    precedes the "10=" checksum tag. The result is mod 256, zero-padded to 3 digits.

A3: D) D
    MsgType D is NewOrderSingle, the most common order entry message.
    MsgType 8 is ExecutionReport, 0 is Heartbeat, and A is Logon.

A4: B) It sends a ResendRequest (MsgType 2) for the missing range
    FIX guarantees ordered delivery at the application layer. When a gap is
    detected (e.g., received seq 10 but expected 8), the engine requests
    retransmission of messages 8-9 via ResendRequest. This is fundamental
    to FIX session-layer reliability.

A5: C) From the start of tag 35 to the SOH immediately before tag 10
    BodyLength counts every byte starting from "35=..." up to and including
    the SOH that comes right before the "10=" checksum tag. It does NOT
    include tag 8, tag 9, or tag 10 themselves.
"""


# =============================================================================
# EXERCISES
# =============================================================================


def exercise_1(fix_message: str) -> dict:
    """
    FIX Message Parser

    Parse a raw FIX message string into a dictionary mapping integer tags
    to their string values.

    The message uses SOH (\\x01) as the delimiter between tag=value pairs.
    Each pair has the format "tag=value".

    Args:
        fix_message: Raw FIX string, e.g. "8=FIX.4.2\\x0135=A\\x0110=123\\x01"

    Returns:
        Dict mapping int tags to str values, e.g. {8: "FIX.4.2", 35: "A", 10: "123"}

    Notes:
        - Tags are always integers
        - Values are always strings
        - Ignore empty fields (trailing SOH may produce an empty split element)
    """
    # TODO: Implement FIX message parser
    pass


def exercise_2(fields: dict, fix_version: str = "FIX.4.2") -> str:
    """
    FIX Message Builder

    Given a dictionary of tag->value pairs (application/body fields), construct
    a complete FIX message with proper header and trailer.

    The builder must:
    1. Start with BeginString (tag 8) set to fix_version
    2. Add BodyLength (tag 9) -- computed after assembling the body
    3. Add MsgType (tag 35) from the fields dict (must be present)
    4. Add remaining fields in ascending tag order (excluding 8, 9, 10, 35)
    5. End with CheckSum (tag 10) -- computed over everything from tag 8 onward

    Args:
        fields: Dict of int tag -> str value. Must include tag 35 at minimum.
        fix_version: FIX protocol version string, default "FIX.4.2"

    Returns:
        Complete FIX message string with SOH delimiters.
    """
    # TODO: Implement FIX message builder
    pass


def exercise_3(message_without_checksum: str) -> str:
    """
    FIX Checksum Calculator

    Compute the FIX checksum for a message body. The checksum is:
    - Sum of all ASCII byte values in the input string
    - Modulo 256
    - Formatted as a zero-padded 3-digit string

    Args:
        message_without_checksum: The FIX message content from tag 8 through
            the last SOH before where tag 10 would appear.

    Returns:
        3-character zero-padded checksum string, e.g. "034" or "217"
    """
    # TODO: Implement FIX checksum calculator
    pass


def exercise_4():
    """
    Session Sequence Tracker

    Implement a class (or use a closure) that tracks FIX session sequence numbers.

    Requirements:
    - Track outbound and inbound sequence numbers independently
    - Outbound: next_outbound_seq() returns current seq and increments
    - Inbound: validate_inbound_seq(seq) returns:
        "OK" if seq matches expected
        "GAP" if seq > expected (also update expected to seq+1)
        "DUPLICATE" if seq < expected
    - reset() sets both counters back to 1

    Return an instance of your tracker class.

    The class should be named SequenceTracker with methods:
        - next_outbound_seq() -> int
        - validate_inbound_seq(seq: int) -> str
        - reset() -> None
        - expected_inbound (property or attribute, int)
        - next_outbound (property or attribute, int)
    """
    # TODO: Implement SequenceTracker class and return an instance
    pass


def exercise_5(msg_type: str) -> tuple:
    """
    Message Type Classifier

    Given a FIX MsgType value, return a tuple of (category, human_readable_name).

    Categories:
        "session"     -- session-level (admin) messages
        "application" -- application-level (business) messages

    Required mappings:
        Session-level:
            "0"  -> ("session", "Heartbeat")
            "1"  -> ("session", "TestRequest")
            "2"  -> ("session", "ResendRequest")
            "3"  -> ("session", "Reject")
            "4"  -> ("session", "SequenceReset")
            "5"  -> ("session", "Logout")
            "A"  -> ("session", "Logon")

        Application-level:
            "D"  -> ("application", "NewOrderSingle")
            "F"  -> ("application", "OrderCancelRequest")
            "G"  -> ("application", "OrderCancelReplaceRequest")
            "8"  -> ("application", "ExecutionReport")
            "9"  -> ("application", "OrderCancelReject")
            "AE" -> ("application", "TradeCaptureReport")
            "V"  -> ("application", "MarketDataRequest")
            "W"  -> ("application", "MarketDataSnapshotFullRefresh")
            "X"  -> ("application", "MarketDataIncrementalRefresh")

    Args:
        msg_type: The MsgType string value (e.g., "D", "A", "8")

    Returns:
        Tuple of (category_str, name_str), or ("unknown", "Unknown") if not found.
    """
    # TODO: Implement message type classifier
    pass


# Admin/session message types -- collapsed into GapFill during a resend.
ADMIN_MSG_TYPES = {"0", "1", "2", "4", "5", "A"}


def exercise_6(message_store: dict, begin: int, end: int) -> list:
    """
    Resend Responder (ResendRequest -> replay + SequenceReset-GapFill)

    This is THE FIX recovery question interviewers at HFT firms actually ask.

    You are the SENDER. The peer detected a sequence gap and sent you a
    ResendRequest for the inclusive range [begin..end]. Build the replay plan.

    Rules:
    - Application (business) messages MUST be replayed individually, at their
      ORIGINAL sequence number, with PossDupFlag(43)=Y. Represent each as:
          ("RESEND", seq)
    - Administrative/session messages (types in ADMIN_MSG_TYPES) are worthless
      to replay -- a stale heartbeat helps nobody. A CONTIGUOUS run of them,
      AND any seqnum missing from the store (nothing to resend), is COLLAPSED
      into a single SequenceReset-GapFill. Represent each collapsed run as:
          ("GAPFILL", run_begin, new_seq)
      where run_begin is the first seqnum of the run and new_seq (NewSeqNo, the
      seqnum the peer should expect next) is one past the last seqnum of the run.
    - Output order must match ascending sequence number.

    Args:
        message_store: dict {seq(int): msg_type(str)} of what you originally sent.
                       A seq absent from this dict means "not stored" -> treat
                       as admin (fill it).
        begin: BeginSeqNo (first seqnum to resend, inclusive).
        end:   EndSeqNo   (last seqnum to resend, inclusive).

    Returns:
        List of tuples, e.g. for store {3:"0",4:"8",5:"0"} range 3..5:
          [("GAPFILL", 3, 4), ("RESEND", 4), ("GAPFILL", 5, 6)]
    """
    # TODO: Walk begin..end. Accumulate contiguous admin/missing runs and flush
    #       them as ("GAPFILL", run_start, next_seq) whenever you hit an app
    #       message (emit ("RESEND", seq)) or reach the end of the range.
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


def solution_1(fix_message: str) -> dict:
    """FIX Message Parser -- Solution"""
    result = {}
    pairs = fix_message.split(SOH)
    for pair in pairs:
        if "=" not in pair:
            continue
        tag_str, value = pair.split("=", 1)
        try:
            tag = int(tag_str)
        except ValueError:
            continue
        result[tag] = value
    return result


def solution_3(message_without_checksum: str) -> str:
    """FIX Checksum Calculator -- Solution"""
    total = 0
    for ch in message_without_checksum:
        total += ord(ch)
    checksum = total % 256
    return f"{checksum:03d}"


def solution_2(fields: dict, fix_version: str = "FIX.4.2") -> str:
    """FIX Message Builder -- Solution"""
    # Build the body: tag 35 first, then remaining tags in sorted order
    msg_type = fields[35]
    body_parts = [f"35={msg_type}"]

    for tag in sorted(fields.keys()):
        if tag in (8, 9, 10, 35):
            continue
        body_parts.append(f"{tag}={fields[tag]}")

    body = SOH.join(body_parts) + SOH

    # Compute body length (number of bytes in the body string)
    body_length = len(body.encode("ascii"))

    # Build the header
    header = f"8={fix_version}{SOH}9={body_length}{SOH}"

    # Full message without checksum
    message_without_checksum = header + body

    # Compute checksum over everything so far
    checksum = solution_3(message_without_checksum)

    # Append checksum tag
    full_message = message_without_checksum + f"10={checksum}{SOH}"
    return full_message


def solution_4():
    """Session Sequence Tracker -- Solution"""

    class SequenceTracker:
        def __init__(self):
            self.next_outbound = 1
            self.expected_inbound = 1

        def next_outbound_seq(self) -> int:
            """Return current outbound sequence number and increment."""
            seq = self.next_outbound
            self.next_outbound += 1
            return seq

        def validate_inbound_seq(self, seq: int) -> str:
            """
            Validate an inbound sequence number.
            Returns 'OK', 'GAP', or 'DUPLICATE'.
            """
            if seq == self.expected_inbound:
                self.expected_inbound += 1
                return "OK"
            elif seq > self.expected_inbound:
                # Gap detected -- in production, we would send ResendRequest
                self.expected_inbound = seq + 1
                return "GAP"
            else:
                return "DUPLICATE"

        def reset(self) -> None:
            """Reset both sequence counters to 1."""
            self.next_outbound = 1
            self.expected_inbound = 1

        def __repr__(self):
            return (
                f"SequenceTracker(next_outbound={self.next_outbound}, "
                f"expected_inbound={self.expected_inbound})"
            )

    return SequenceTracker()


def solution_5(msg_type: str) -> tuple:
    """Message Type Classifier -- Solution"""
    session_types = {
        "0": "Heartbeat",
        "1": "TestRequest",
        "2": "ResendRequest",
        "3": "Reject",
        "4": "SequenceReset",
        "5": "Logout",
        "A": "Logon",
    }

    application_types = {
        "D": "NewOrderSingle",
        "F": "OrderCancelRequest",
        "G": "OrderCancelReplaceRequest",
        "8": "ExecutionReport",
        "9": "OrderCancelReject",
        "AE": "TradeCaptureReport",
        "V": "MarketDataRequest",
        "W": "MarketDataSnapshotFullRefresh",
        "X": "MarketDataIncrementalRefresh",
    }

    if msg_type in session_types:
        return ("session", session_types[msg_type])
    elif msg_type in application_types:
        return ("application", application_types[msg_type])
    else:
        return ("unknown", "Unknown")


def solution_6(message_store: dict, begin: int, end: int) -> list:
    """Resend Responder -- Solution"""
    plan = []
    run_start = None  # first seqnum of the pending admin/missing run

    def flush(next_seq):
        nonlocal run_start
        if run_start is not None:
            plan.append(("GAPFILL", run_start, next_seq))
            run_start = None

    for seq in range(begin, end + 1):
        msg_type = message_store.get(seq)
        # Not stored -> nothing to replay -> treat as admin (fill over it).
        is_admin = msg_type is None or msg_type in ADMIN_MSG_TYPES
        if is_admin:
            if run_start is None:
                run_start = seq
        else:
            flush(seq)                 # GapFill covers [run_start..seq-1]
            plan.append(("RESEND", seq))
    flush(end + 1)                     # trailing admin run advances peer past end
    return plan


# =============================================================================
# EDGE CASE TESTS
# =============================================================================


def test_edge_cases():
    """Test edge cases for FIX protocol solution functions."""
    print("\n--- Edge Case Tests ---\n")
    passed = 0
    total = 0

    # Test 1: Empty FIX message
    total += 1
    result = solution_1("")
    if result == {}:
        print("  PASS: Empty message returns empty dict")
        passed += 1
    else:
        print(f"  FAIL: Empty message returned {result}")

    # Test 2: SOH-only message (no tag=value pairs)
    total += 1
    result = solution_1(SOH)
    if result == {}:
        print("  PASS: SOH-only message returns empty dict")
        passed += 1
    else:
        print(f"  FAIL: SOH-only message returned {result}")

    # Test 3: Missing required tag 35
    total += 1
    msg = f"8=FIX.4.2{SOH}9=5{SOH}10=000{SOH}"
    result = solution_1(msg)
    if 35 not in result:
        print("  PASS: Message without tag 35 parsed correctly (tag 35 absent)")
        passed += 1
    else:
        print(f"  FAIL: Expected tag 35 absent, got {result}")

    # Test 4: Malformed tag=value pair (no equals sign)
    total += 1
    malformed = f"8=FIX.4.2{SOH}BADFIELD{SOH}35=D{SOH}10=000{SOH}"
    result = solution_1(malformed)
    if result.get(35) == "D" and result.get(8) == "FIX.4.2":
        print("  PASS: Malformed pair skipped, valid pairs still parsed")
        passed += 1
    else:
        print(f"  FAIL: Malformed handling incorrect: {result}")

    # Test 5: Non-integer tag string
    total += 1
    bad_tag = f"ABC=hello{SOH}35=A{SOH}10=123{SOH}"
    result = solution_1(bad_tag)
    if result.get(35) == "A" and all(isinstance(k, int) for k in result):
        print("  PASS: Non-integer tag skipped gracefully")
        passed += 1
    else:
        print(f"  FAIL: Non-integer tag handling incorrect: {result}")

    # Test 6: Value containing equals sign (split on first '=' only)
    total += 1
    msg = f"8=FIX.4.2{SOH}35=D{SOH}58=a=b=c{SOH}10=000{SOH}"
    result = solution_1(msg)
    if result.get(58) == "a=b=c":
        print("  PASS: Value with embedded '=' parsed correctly")
        passed += 1
    else:
        print(f"  FAIL: Value with '=' parsed as: {result.get(58)}")

    # Test 7: Maximum length value (10,000 characters)
    total += 1
    long_val = "X" * 10000
    msg = f"8=FIX.4.2{SOH}35=D{SOH}49={long_val}{SOH}10=000{SOH}"
    result = solution_1(msg)
    if result.get(49) == long_val and len(result[49]) == 10000:
        print("  PASS: 10,000-char value handled correctly")
        passed += 1
    else:
        print(f"  FAIL: Long value length: {len(result.get(49, ''))}")

    # Test 8: Checksum of empty string should be "000"
    total += 1
    cs = solution_3("")
    if cs == "000":
        print("  PASS: Checksum of empty string is '000'")
        passed += 1
    else:
        print(f"  FAIL: Checksum of empty string is '{cs}'")

    # Test 9: Sequence tracker - inbound seq 0 is below expected (1)
    total += 1
    tracker = solution_4()
    result = tracker.validate_inbound_seq(0)
    if result == "DUPLICATE":
        print("  PASS: Inbound seq 0 detected as DUPLICATE (expected 1)")
        passed += 1
    else:
        print(f"  FAIL: Inbound seq 0 returned '{result}'")

    # Test 10: Sequence tracker - very large gap
    total += 1
    tracker2 = solution_4()
    result = tracker2.validate_inbound_seq(999999)
    if result == "GAP" and tracker2.expected_inbound == 1000000:
        print("  PASS: Large gap to seq 999999 handled correctly")
        passed += 1
    else:
        print(f"  FAIL: Large gap: result={result}, expected_inbound={tracker2.expected_inbound}")

    # Test 11: Unknown message type classifier
    total += 1
    cat, name = solution_5("")
    cat2, name2 = solution_5("ZZZ")
    if cat == "unknown" and name == "Unknown" and cat2 == "unknown":
        print("  PASS: Unknown/empty MsgType returns ('unknown', 'Unknown')")
        passed += 1
    else:
        print(f"  FAIL: Unknown type: ('', {cat},{name}), ('ZZZ', {cat2},{name2})")

    # Test 12: Minimal message build + checksum round-trip
    total += 1
    fields = {35: "0"}  # Heartbeat only
    built = solution_2(fields)
    reparsed = solution_1(built)
    idx = built.rfind("10=")
    body = built[:idx]
    computed_cs = solution_3(body)
    if reparsed[10] == computed_cs:
        print("  PASS: Minimal heartbeat message checksum round-trip verified")
        passed += 1
    else:
        print(f"  FAIL: Checksum mismatch: embedded={reparsed[10]}, computed={computed_cs}")

    # Test 13: Resend responder collapses admin runs, replays app messages
    total += 1
    store = {3: "0", 4: "8", 5: "0", 6: "8"}   # HB, ExecReport, HB, ExecReport
    plan = solution_6(store, 3, 6)
    expected = [("GAPFILL", 3, 4), ("RESEND", 4), ("GAPFILL", 5, 6), ("RESEND", 6)]
    if plan == expected:
        print("  PASS: Resend plan collapses admin -> GapFill, replays app msgs")
        passed += 1
    else:
        print(f"  FAIL: Resend plan was {plan}")

    # Test 14: All-admin range collapses to a single GapFill spanning the range
    total += 1
    plan = solution_6({7: "0", 8: "1", 9: "5"}, 7, 9)
    if plan == [("GAPFILL", 7, 10)]:
        print("  PASS: All-admin range collapses to one GapFill(7->10)")
        passed += 1
    else:
        print(f"  FAIL: All-admin range gave {plan}")

    # Test 15: Missing seqnum (not stored) is gap-filled, not resent
    total += 1
    plan = solution_6({10: "8", 12: "8"}, 10, 12)  # 11 absent
    if plan == [("RESEND", 10), ("GAPFILL", 11, 12), ("RESEND", 12)]:
        print("  PASS: Missing seqnum treated as GapFill, stored app msgs resent")
        passed += 1
    else:
        print(f"  FAIL: Missing-seqnum handling gave {plan}")

    print(f"\n  Edge case results: {passed}/{total} passed")


# =============================================================================
# MAIN -- Run all solutions with demonstrations
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 44: FIX Protocol Exercises")
    print("=" * 70)

    # --- Solution 1: FIX Message Parser ---
    print("\n--- Solution 1: FIX Message Parser ---\n")

    sample_msg = (
        f"8=FIX.4.2{SOH}9=76{SOH}35=A{SOH}34=1{SOH}"
        f"49=SENDER{SOH}52=20240101-12:00:00{SOH}"
        f"56=TARGET{SOH}98=0{SOH}108=30{SOH}10=191{SOH}"
    )
    parsed = solution_1(sample_msg)
    print(f"Raw message (SOH shown as |):")
    print(f"  {sample_msg.replace(SOH, '|')}")
    print(f"Parsed fields:")
    for tag, value in sorted(parsed.items()):
        print(f"  Tag {tag:>4} = {value}")

    # --- Solution 2: FIX Message Builder ---
    print("\n--- Solution 2: FIX Message Builder ---\n")

    order_fields = {
        35: "D",          # NewOrderSingle
        34: "2",          # MsgSeqNum
        49: "TRADER1",    # SenderCompID
        56: "EXCHANGE",   # TargetCompID
        11: "ORD0001",    # ClOrdID
        21: "1",          # HandlInst (automated)
        38: "100",        # OrderQty
        40: "2",          # OrdType (Limit)
        44: "150.25",     # Price
        54: "1",          # Side (Buy)
        55: "AAPL",       # Symbol
        60: "20240101-12:00:00.000",  # TransactTime
    }

    built_msg = solution_2(order_fields)
    print(f"Built NewOrderSingle (SOH shown as |):")
    print(f"  {built_msg.replace(SOH, '|')}")

    # Verify round-trip: parse the built message
    reparsed = solution_1(built_msg)
    print(f"Round-trip parse successful: {35 in reparsed and reparsed[35] == 'D'}")

    # --- Solution 3: FIX Checksum Calculator ---
    print("\n--- Solution 3: FIX Checksum Calculator ---\n")

    test_body = f"8=FIX.4.2{SOH}9=5{SOH}35=0{SOH}"
    checksum = solution_3(test_body)
    print(f"Message body (SOH shown as |): {test_body.replace(SOH, '|')}")
    print(f"Checksum: {checksum}")

    # Verify against the built message from solution 2
    # Extract everything before "10="
    idx = built_msg.rfind("10=")
    body_for_checksum = built_msg[:idx]
    computed = solution_3(body_for_checksum)
    embedded = reparsed[10]
    print(f"\nBuilt message checksum verification:")
    print(f"  Computed: {computed}")
    print(f"  Embedded: {embedded}")
    print(f"  Match: {computed == embedded}")

    # --- Solution 4: Session Sequence Tracker ---
    print("\n--- Solution 4: Session Sequence Tracker ---\n")

    tracker = solution_4()
    print(f"Initial state: {tracker}")

    seq1 = tracker.next_outbound_seq()
    seq2 = tracker.next_outbound_seq()
    seq3 = tracker.next_outbound_seq()
    print(f"Outbound sequences: {seq1}, {seq2}, {seq3}")

    print(f"Validate inbound seq 1: {tracker.validate_inbound_seq(1)}")
    print(f"Validate inbound seq 2: {tracker.validate_inbound_seq(2)}")
    print(f"Validate inbound seq 5: {tracker.validate_inbound_seq(5)} (gap: 3,4 missing)")
    print(f"Validate inbound seq 3: {tracker.validate_inbound_seq(3)} (duplicate)")
    print(f"Validate inbound seq 6: {tracker.validate_inbound_seq(6)}")
    print(f"State after operations: {tracker}")

    tracker.reset()
    print(f"After reset: {tracker}")

    # --- Solution 5: Message Type Classifier ---
    print("\n--- Solution 5: Message Type Classifier ---\n")

    test_types = ["A", "0", "2", "5", "D", "8", "F", "G", "9", "V", "W", "X", "AE", "Z"]
    print(f"{'MsgType':<10} {'Category':<15} {'Name'}")
    print(f"{'-'*10} {'-'*15} {'-'*35}")
    for mt in test_types:
        category, name = solution_5(mt)
        print(f"{mt:<10} {category:<15} {name}")

    # --- Integration Demo: Full Logon Handshake ---
    print("\n--- Integration Demo: Logon Handshake ---\n")

    tracker2 = solution_4()

    # Build Logon message
    logon_fields = {
        35: "A",
        34: str(tracker2.next_outbound_seq()),
        49: "CLIENT",
        56: "BROKER",
        52: "20240101-09:30:00",
        98: "0",      # EncryptMethod (none)
        108: "30",    # HeartBtInt (30 seconds)
    }
    logon_msg = solution_2(logon_fields)
    logon_parsed = solution_1(logon_msg)

    category, name = solution_5(logon_parsed[35])
    print(f"Sent: {name} ({category})")
    print(f"  Message (SOH as |): {logon_msg.replace(SOH, '|')}")
    print(f"  SeqNum: {logon_parsed[34]}")

    # Simulate receiving Logon response
    inbound_seq = 1
    result = tracker2.validate_inbound_seq(inbound_seq)
    print(f"  Received Logon response, seq {inbound_seq}: {result}")
    print(f"  Session established. Tracker: {tracker2}")

    # --- Solution 6: Resend Responder (gap recovery) ---
    print("\n--- Solution 6: Resend Responder (ResendRequest -> replay/GapFill) ---\n")

    # We sent seq 3..6: Heartbeat, ExecutionReport, Heartbeat, ExecutionReport.
    # The peer missed the whole run and sent ResendRequest(3, 6).
    demo_store = {3: "0", 4: "8", 5: "0", 6: "8"}
    print("  Original store (seq -> MsgType):")
    for seq, mt in sorted(demo_store.items()):
        _, name = solution_5(mt)
        print(f"    seq {seq}: 35={mt} ({name})")
    plan = solution_6(demo_store, 3, 6)
    print("\n  ResendRequest(3, 6) -> replay plan:")
    for entry in plan:
        if entry[0] == "GAPFILL":
            print(f"    SequenceReset-GapFill  34={entry[1]} 123=Y 36={entry[2]}"
                  f"  (collapses stale admin msg {entry[1]})")
        else:
            print(f"    Resend                 34={entry[1]} 43=Y (PossDup)"
                  f"        (business message replayed)")

    test_edge_cases()

    print("\n" + "=" * 70)
    print("All solutions executed successfully.")
    print("=" * 70)

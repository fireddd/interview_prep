"""
Exercise: Day 25 - TCP State Machine

Master the TCP state machine that governs every TCP connection. These exercises
cover the 11 TCP states, transition triggers, connection lifecycle tracing,
TIME_WAIT behavior, and detecting pathological states like CLOSE_WAIT leaks --
all critical knowledge for diagnosing network issues in HFT environments where
stale connections and port exhaustion translate directly to lost trading
opportunities.

Prerequisites: basic Python, understanding of TCP handshake and teardown.
"""

import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# TCP STATE MACHINE REFERENCE
# ============================================================
#
# The 11 TCP states (RFC 793):
#   CLOSED, LISTEN, SYN_SENT, SYN_RECEIVED, ESTABLISHED,
#   FIN_WAIT_1, FIN_WAIT_2, CLOSING, TIME_WAIT,
#   CLOSE_WAIT, LAST_ACK
#
# Key transitions:
#   Client active open:  CLOSED -> SYN_SENT (send SYN)
#   Server passive open: CLOSED -> LISTEN (listen)
#   Server recv SYN:     LISTEN -> SYN_RECEIVED (send SYN+ACK)
#   Client recv SYN+ACK: SYN_SENT -> ESTABLISHED (send ACK)
#   Server recv ACK:     SYN_RECEIVED -> ESTABLISHED
#   Active close:        ESTABLISHED -> FIN_WAIT_1 (send FIN)
#   Passive close recv:  ESTABLISHED -> CLOSE_WAIT (send ACK)
#   After close_wait:    CLOSE_WAIT -> LAST_ACK (send FIN)
#   Recv ACK of FIN:     FIN_WAIT_1 -> FIN_WAIT_2
#   Recv FIN in FW2:     FIN_WAIT_2 -> TIME_WAIT (send ACK)
#   Recv FIN in FW1:     FIN_WAIT_1 -> CLOSING (send ACK)
#   Recv ACK in CLOSING: CLOSING -> TIME_WAIT
#   Recv ACK in LA:      LAST_ACK -> CLOSED
#   Timeout:             TIME_WAIT -> CLOSED (after 2*MSL)

# Complete transition table: (current_state, event) -> next_state
TCP_TRANSITIONS = {
    ("CLOSED", "active_open"):           "SYN_SENT",
    ("CLOSED", "passive_open"):          "LISTEN",
    ("LISTEN", "recv_SYN"):              "SYN_RECEIVED",
    ("LISTEN", "close"):                 "CLOSED",
    ("SYN_SENT", "recv_SYN_ACK"):       "ESTABLISHED",
    ("SYN_SENT", "recv_SYN"):           "SYN_RECEIVED",
    ("SYN_SENT", "close"):              "CLOSED",
    ("SYN_RECEIVED", "recv_ACK"):       "ESTABLISHED",
    ("SYN_RECEIVED", "close"):          "FIN_WAIT_1",
    ("ESTABLISHED", "close"):           "FIN_WAIT_1",
    ("ESTABLISHED", "recv_FIN"):        "CLOSE_WAIT",
    ("FIN_WAIT_1", "recv_ACK"):         "FIN_WAIT_2",
    ("FIN_WAIT_1", "recv_FIN"):         "CLOSING",
    ("FIN_WAIT_1", "recv_FIN_ACK"):     "TIME_WAIT",
    ("FIN_WAIT_2", "recv_FIN"):         "TIME_WAIT",
    ("CLOSING", "recv_ACK"):            "TIME_WAIT",
    ("TIME_WAIT", "timeout_2MSL"):      "CLOSED",
    ("CLOSE_WAIT", "close"):            "LAST_ACK",
    ("LAST_ACK", "recv_ACK"):           "CLOSED",
}

# Default Maximum Segment Lifetime in seconds (RFC 793 recommends 2 minutes)
DEFAULT_MSL = 120


# ============================================================
# QUIZ QUESTIONS
# ============================================================

QUIZ = [
    {
        "question": (
            "How many states does the TCP state machine define "
            "(as per RFC 793)?"
        ),
        "options": {
            "A": "7",
            "B": "9",
            "C": "11",
            "D": "13",
        },
        "answer": "C",
        "explanation": (
            "TCP defines exactly 11 states: CLOSED, LISTEN, SYN_SENT, "
            "SYN_RECEIVED, ESTABLISHED, FIN_WAIT_1, FIN_WAIT_2, CLOSING, "
            "TIME_WAIT, CLOSE_WAIT, and LAST_ACK. Understanding all 11 "
            "is essential for diagnosing connection issues in production "
            "HFT systems."
        ),
    },
    {
        "question": (
            "What is the purpose of the TIME_WAIT state, and how long "
            "does a connection remain in it?"
        ),
        "options": {
            "A": "Prevents SYN floods; lasts 30 seconds",
            "B": (
                "Ensures delayed segments from the old connection do not "
                "corrupt a new connection on the same port; lasts 2*MSL "
                "(typically 60-240 seconds)"
            ),
            "C": "Waits for the remote side to acknowledge FIN; lasts 1*MSL",
            "D": "Buffers retransmissions; lasts until all ACKs arrive",
        },
        "answer": "B",
        "explanation": (
            "TIME_WAIT serves two purposes: (1) it allows the final ACK "
            "to be retransmitted if lost, and (2) it ensures that delayed "
            "segments from the old connection expire before the same "
            "4-tuple can be reused. The duration is 2*MSL (Maximum Segment "
            "Lifetime). In HFT, TIME_WAIT accumulation on frequently "
            "recycled connections can cause port exhaustion, which is why "
            "SO_REUSEADDR and connection pooling are critical."
        ),
    },
    {
        "question": (
            "During a simultaneous close (both sides send FIN at the "
            "same time), which state do both endpoints pass through that "
            "is NOT seen in a normal close sequence?"
        ),
        "options": {
            "A": "FIN_WAIT_2",
            "B": "CLOSING",
            "C": "LAST_ACK",
            "D": "CLOSE_WAIT",
        },
        "answer": "B",
        "explanation": (
            "In a simultaneous close, both sides transition from "
            "FIN_WAIT_1 to CLOSING (upon receiving the other's FIN "
            "before receiving the ACK for their own FIN). From CLOSING, "
            "they move to TIME_WAIT upon receiving the ACK. The CLOSING "
            "state is unique to simultaneous close and is rarely seen in "
            "normal operation."
        ),
    },
    {
        "question": (
            "A TCP half-close occurs when one side sends a FIN while the "
            "other continues sending data. Which pair of states represents "
            "the two endpoints during a half-close?"
        ),
        "options": {
            "A": "FIN_WAIT_1 and LAST_ACK",
            "B": "FIN_WAIT_2 and CLOSE_WAIT",
            "C": "TIME_WAIT and ESTABLISHED",
            "D": "CLOSING and SYN_RECEIVED",
        },
        "answer": "B",
        "explanation": (
            "During a half-close, the side that sent FIN transitions "
            "through FIN_WAIT_1 to FIN_WAIT_2 (after receiving ACK of "
            "its FIN). The other side enters CLOSE_WAIT and can continue "
            "sending data. This is common in protocols like HTTP/1.0 "
            "where the client closes its send side but still reads the "
            "server response."
        ),
    },
    {
        "question": (
            "A large number of connections stuck in CLOSE_WAIT on a "
            "server typically indicates what kind of problem?"
        ),
        "options": {
            "A": "The network is dropping FIN packets",
            "B": "The remote client is too slow",
            "C": (
                "The server application is not calling close() on "
                "sockets after the remote side has disconnected"
            ),
            "D": "The kernel TCP stack has a bug",
        },
        "answer": "C",
        "explanation": (
            "CLOSE_WAIT means the remote side has sent FIN (connection "
            "teardown initiated remotely), and the local TCP has ACKed "
            "it, but the local application has not yet called close(). "
            "Accumulation of CLOSE_WAIT connections is a classic "
            "application-level bug -- a file descriptor leak. In HFT "
            "systems, this can lead to fd exhaustion and inability to "
            "accept new exchange connections."
        ),
    },
]


# ============================================================
# EXERCISE 1: Implement TCP State Transition Function
# ============================================================

def exercise_1_tcp_transition(current_state, event):
    """
    Given the current TCP state and an event, return the next state.

    Parameters
    ----------
    current_state : str
        One of the 11 TCP states (e.g., "LISTEN", "ESTABLISHED").
    event : str
        A transition event (e.g., "recv_SYN", "close", "recv_ACK",
        "recv_FIN", "recv_SYN_ACK", "recv_FIN_ACK", "active_open",
        "passive_open", "timeout_2MSL").

    Returns
    -------
    str : the next TCP state, or "INVALID" if no valid transition
          exists for the given (state, event) pair.

    Hints
    -----
    - Use the TCP_TRANSITIONS dictionary defined at the top of this file,
      or build your own mapping.
    - Not every (state, event) combination is valid. Return "INVALID"
      for undefined transitions.
    """
    pass  # YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def exercise_1_tcp_transition_solution(current_state, event):
    """Solution for Exercise 1."""
    return TCP_TRANSITIONS.get((current_state, event), "INVALID")


# ============================================================
# EXERCISE 2: Trace Connection Lifecycle
# ============================================================

def exercise_2_trace_lifecycle(events):
    """
    Trace through a sequence of events starting from CLOSED, returning
    the list of states visited (including the initial CLOSED state).

    This simulates one side of a TCP connection. For example, a client
    performing an active open, exchanging data, and closing:

        events = ["active_open", "recv_SYN_ACK", "close",
                   "recv_ACK", "recv_FIN", "timeout_2MSL"]
        result = ["CLOSED", "SYN_SENT", "ESTABLISHED", "FIN_WAIT_1",
                   "FIN_WAIT_2", "TIME_WAIT", "CLOSED"]

    Parameters
    ----------
    events : list of str
        Ordered list of events to process.

    Returns
    -------
    list of str : states visited, starting with "CLOSED". If an
        invalid transition is encountered, append "INVALID" and stop
        processing further events.

    Hints
    -----
    - Start in "CLOSED".
    - For each event, look up the transition. If valid, move to the
      next state. If invalid, append "INVALID" and break.
    """
    pass  # YOUR CODE HERE


def exercise_2_trace_lifecycle_solution(events):
    """Solution for Exercise 2."""
    states = ["CLOSED"]
    current = "CLOSED"
    for event in events:
        next_state = TCP_TRANSITIONS.get((current, event), "INVALID")
        states.append(next_state)
        if next_state == "INVALID":
            break
        current = next_state
    return states


# ============================================================
# EXERCISE 3: Identify State from Description
# ============================================================

def exercise_3_identify_state(description):
    """
    Given a textual description of a TCP connection's situation, return
    the name of the TCP state it is in.

    Parameters
    ----------
    description : str
        One of the following descriptions (match by keyword/content):

        - "waiting for a connection request from any remote TCP"
          -> LISTEN
        - "waiting for a matching connection request acknowledgment
           after having sent a SYN"
          -> SYN_SENT
        - "waiting for a confirming connection request acknowledgment
           after having both received and sent a SYN"
          -> SYN_RECEIVED
        - "connection is open and data can be exchanged"
          -> ESTABLISHED
        - "waiting for a FIN acknowledgment from the remote TCP"
          -> FIN_WAIT_1
        - "waiting for a connection termination request from the
           remote TCP"
          -> FIN_WAIT_2
        - "waiting for a connection termination request from the
           local user"
          -> CLOSE_WAIT
        - "waiting for a connection termination acknowledgment from
           the remote TCP after sending a FIN"
          -> CLOSING
        - "waiting enough time to pass to be sure the remote TCP
           received the acknowledgment of its FIN"
          -> TIME_WAIT
        - "waiting for an acknowledgment of the connection termination
           request previously sent, after receiving a FIN"
          -> LAST_ACK
        - "no connection state at all"
          -> CLOSED

    Returns
    -------
    str : the TCP state name, or "UNKNOWN" if the description does
          not match any known state.
    """
    pass  # YOUR CODE HERE


def exercise_3_identify_state_solution(description):
    """Solution for Exercise 3."""
    desc_lower = description.lower()

    mappings = [
        ("no connection state", "CLOSED"),
        ("waiting for a connection request from any remote", "LISTEN"),
        ("after having sent a syn", "SYN_SENT"),
        ("both received and sent a syn", "SYN_RECEIVED"),
        ("data can be exchanged", "ESTABLISHED"),
        ("waiting for a fin acknowledgment", "FIN_WAIT_1"),
        ("waiting for a connection termination request from the remote",
         "FIN_WAIT_2"),
        ("termination request from the local user", "CLOSE_WAIT"),
        ("enough time to pass", "TIME_WAIT"),
        ("termination acknowledgment from the remote tcp after sending",
         "CLOSING"),
        ("previously sent, after receiving a fin", "LAST_ACK"),
    ]

    for keyword, state in mappings:
        if keyword in desc_lower:
            return state

    return "UNKNOWN"


# ============================================================
# EXERCISE 4: Handle TIME_WAIT Scenarios
# ============================================================

def exercise_4_time_wait_analysis(connections, msl=DEFAULT_MSL):
    """
    Analyze TIME_WAIT connections to determine when ports become
    available for reuse.

    Parameters
    ----------
    connections : list of dict
        Each dict has:
            "local_port"    : int
            "remote_ip"     : str
            "remote_port"   : int
            "state"         : str  (the TCP state)
            "entered_state" : float  (timestamp when current state
                                      was entered, as seconds since epoch)

    msl : int
        Maximum Segment Lifetime in seconds (default 120).

    Returns
    -------
    dict with keys:
        "time_wait_count" : int
            Number of connections currently in TIME_WAIT.
        "ports_in_time_wait" : list of int
            Sorted list of local ports occupied by TIME_WAIT connections.
        "earliest_free_time" : float or None
            The timestamp (seconds since epoch) when the first
            TIME_WAIT port will become available. None if no
            connections are in TIME_WAIT.
        "all_free_time" : float or None
            The timestamp when all TIME_WAIT ports will be free.
            None if no TIME_WAIT connections.
        "reusable_with_so_reuseaddr" : list of int
            Sorted list of local ports that could be reused immediately
            if SO_REUSEADDR is set (all TIME_WAIT ports are reusable
            with this option for listening sockets).

    Hints
    -----
    - TIME_WAIT lasts 2 * MSL seconds from when the state was entered.
    - A port becomes free when its TIME_WAIT timer expires.
    - SO_REUSEADDR allows binding to a port in TIME_WAIT for a
      listening socket, so all TIME_WAIT ports are reusable with it.
    """
    pass  # YOUR CODE HERE


def exercise_4_time_wait_analysis_solution(connections, msl=DEFAULT_MSL):
    """Solution for Exercise 4."""
    tw_connections = [
        c for c in connections if c["state"] == "TIME_WAIT"
    ]

    tw_count = len(tw_connections)
    ports = sorted(set(c["local_port"] for c in tw_connections))

    if tw_count == 0:
        return {
            "time_wait_count": 0,
            "ports_in_time_wait": [],
            "earliest_free_time": None,
            "all_free_time": None,
            "reusable_with_so_reuseaddr": [],
        }

    time_wait_duration = 2 * msl
    free_times = [
        c["entered_state"] + time_wait_duration for c in tw_connections
    ]

    return {
        "time_wait_count": tw_count,
        "ports_in_time_wait": ports,
        "earliest_free_time": min(free_times),
        "all_free_time": max(free_times),
        "reusable_with_so_reuseaddr": ports,
    }


# ============================================================
# EXERCISE 5: Detect CLOSE_WAIT Leak
# ============================================================

def exercise_5_detect_close_wait_leak(connections, threshold_seconds=60):
    """
    Identify connections stuck in CLOSE_WAIT, which indicates the
    application has not called close() on sockets whose remote peer
    has already disconnected.

    Parameters
    ----------
    connections : list of dict
        Each dict has:
            "conn_id"       : str  (unique connection identifier)
            "local_port"    : int
            "remote_ip"     : str
            "remote_port"   : int
            "state"         : str
            "entered_state" : float  (timestamp when state was entered)
            "process_name"  : str  (name of the owning process)

    threshold_seconds : int
        A connection in CLOSE_WAIT for longer than this is considered
        leaked (default 60 seconds).

    Returns
    -------
    dict with keys:
        "leaked_connections" : list of dict
            Each dict has:
                "conn_id"       : str
                "local_port"    : int
                "remote"        : str  (formatted as "ip:port")
                "process_name"  : str
                "stuck_seconds" : float  (how long in CLOSE_WAIT)
            Sorted by stuck_seconds descending (worst offenders first).
        "affected_processes" : list of str
            Sorted unique list of process names that have leaked
            connections.
        "total_leaked" : int
            Total number of leaked connections.
        "severity" : str
            "none" if total_leaked == 0,
            "low" if total_leaked <= 5,
            "medium" if total_leaked <= 20,
            "critical" if total_leaked > 20.

    Hints
    -----
    - Only consider connections in "CLOSE_WAIT" state.
    - Use the current time (time.time()) minus entered_state to
      compute how long a connection has been stuck.
    - A connection is "leaked" if it has been in CLOSE_WAIT longer
      than threshold_seconds.
    """
    pass  # YOUR CODE HERE


def exercise_5_detect_close_wait_leak_solution(
    connections, threshold_seconds=60
):
    """Solution for Exercise 5."""
    now = time.time()

    leaked = []
    for c in connections:
        if c["state"] != "CLOSE_WAIT":
            continue
        stuck = now - c["entered_state"]
        if stuck > threshold_seconds:
            leaked.append({
                "conn_id": c["conn_id"],
                "local_port": c["local_port"],
                "remote": "{}:{}".format(c["remote_ip"], c["remote_port"]),
                "process_name": c["process_name"],
                "stuck_seconds": round(stuck, 2),
            })

    leaked.sort(key=lambda x: x["stuck_seconds"], reverse=True)

    affected = sorted(set(entry["process_name"] for entry in leaked))
    total = len(leaked)

    if total == 0:
        severity = "none"
    elif total <= 5:
        severity = "low"
    elif total <= 20:
        severity = "medium"
    else:
        severity = "critical"

    return {
        "leaked_connections": leaked,
        "affected_processes": affected,
        "total_leaked": total,
        "severity": severity,
    }


# ============================================================
# SELF-TEST
# ============================================================

def _run_quiz():
    print("=" * 60)
    print("QUIZ - TCP State Machine")
    print("=" * 60)
    for i, q in enumerate(QUIZ, 1):
        print("\nQ{}: {}".format(i, q["question"]))
        for letter, text in sorted(q["options"].items()):
            print("  {}) {}".format(letter, text))
        print("  --> Answer: {}".format(q["answer"]))
        print("  Explanation: {}".format(q["explanation"]))
    print()


def _run_exercise_tests():
    print("=" * 60)
    print("EXERCISE VERIFICATION")
    print("=" * 60)

    passed = 0
    failed = 0

    def check(label, got, expected):
        nonlocal passed, failed
        status = "PASS" if got == expected else "FAIL"
        if status == "PASS":
            passed += 1
        else:
            failed += 1
        print("  {}: {} = {} (expected {})".format(status, label, got, expected))

    # -- Exercise 1: TCP State Transition --
    print("\n--- Exercise 1: TCP State Transition ---")
    test_transitions = [
        ("CLOSED", "active_open", "SYN_SENT"),
        ("CLOSED", "passive_open", "LISTEN"),
        ("LISTEN", "recv_SYN", "SYN_RECEIVED"),
        ("SYN_SENT", "recv_SYN_ACK", "ESTABLISHED"),
        ("SYN_RECEIVED", "recv_ACK", "ESTABLISHED"),
        ("ESTABLISHED", "close", "FIN_WAIT_1"),
        ("ESTABLISHED", "recv_FIN", "CLOSE_WAIT"),
        ("FIN_WAIT_1", "recv_ACK", "FIN_WAIT_2"),
        ("FIN_WAIT_1", "recv_FIN", "CLOSING"),
        ("FIN_WAIT_2", "recv_FIN", "TIME_WAIT"),
        ("CLOSING", "recv_ACK", "TIME_WAIT"),
        ("TIME_WAIT", "timeout_2MSL", "CLOSED"),
        ("CLOSE_WAIT", "close", "LAST_ACK"),
        ("LAST_ACK", "recv_ACK", "CLOSED"),
        ("ESTABLISHED", "active_open", "INVALID"),
        ("CLOSED", "recv_FIN", "INVALID"),
    ]
    for state, event, expected in test_transitions:
        result = exercise_1_tcp_transition_solution(state, event)
        check("{} + {}".format(state, event), result, expected)

    # -- Exercise 2: Trace Connection Lifecycle --
    print("\n--- Exercise 2: Trace Connection Lifecycle ---")

    # Client lifecycle: active open -> exchange -> active close
    client_events = [
        "active_open", "recv_SYN_ACK", "close",
        "recv_ACK", "recv_FIN", "timeout_2MSL",
    ]
    client_expected = [
        "CLOSED", "SYN_SENT", "ESTABLISHED", "FIN_WAIT_1",
        "FIN_WAIT_2", "TIME_WAIT", "CLOSED",
    ]
    client_result = exercise_2_trace_lifecycle_solution(client_events)
    check("client lifecycle length", len(client_result), len(client_expected))
    check("client lifecycle states", client_result, client_expected)

    # Server lifecycle: passive open -> accept -> passive close
    server_events = [
        "passive_open", "recv_SYN", "recv_ACK",
        "recv_FIN", "close", "recv_ACK",
    ]
    server_expected = [
        "CLOSED", "LISTEN", "SYN_RECEIVED", "ESTABLISHED",
        "CLOSE_WAIT", "LAST_ACK", "CLOSED",
    ]
    server_result = exercise_2_trace_lifecycle_solution(server_events)
    check("server lifecycle states", server_result, server_expected)

    # Simultaneous close
    simul_events = [
        "active_open", "recv_SYN_ACK", "close",
        "recv_FIN", "recv_ACK", "timeout_2MSL",
    ]
    simul_expected = [
        "CLOSED", "SYN_SENT", "ESTABLISHED", "FIN_WAIT_1",
        "CLOSING", "TIME_WAIT", "CLOSED",
    ]
    simul_result = exercise_2_trace_lifecycle_solution(simul_events)
    check("simultaneous close states", simul_result, simul_expected)

    # Invalid transition stops processing
    invalid_events = ["active_open", "recv_FIN", "recv_ACK"]
    invalid_result = exercise_2_trace_lifecycle_solution(invalid_events)
    check(
        "invalid transition stops",
        invalid_result,
        ["CLOSED", "SYN_SENT", "INVALID"],
    )

    # -- Exercise 3: Identify State from Description --
    print("\n--- Exercise 3: Identify State from Description ---")
    descriptions = [
        (
            "waiting for a connection request from any remote TCP",
            "LISTEN",
        ),
        (
            "waiting for a matching connection request acknowledgment "
            "after having sent a SYN",
            "SYN_SENT",
        ),
        (
            "waiting for a confirming connection request acknowledgment "
            "after having both received and sent a SYN",
            "SYN_RECEIVED",
        ),
        (
            "connection is open and data can be exchanged",
            "ESTABLISHED",
        ),
        (
            "waiting for a FIN acknowledgment from the remote TCP",
            "FIN_WAIT_1",
        ),
        (
            "waiting for a connection termination request from the "
            "remote TCP",
            "FIN_WAIT_2",
        ),
        (
            "waiting for a connection termination request from the "
            "local user",
            "CLOSE_WAIT",
        ),
        (
            "waiting for enough time to pass to be sure the remote TCP "
            "received the acknowledgment of its FIN",
            "TIME_WAIT",
        ),
        (
            "waiting for a connection termination acknowledgment from "
            "the remote TCP after sending a FIN",
            "CLOSING",
        ),
        (
            "waiting for an acknowledgment of the connection termination "
            "request previously sent, after receiving a FIN",
            "LAST_ACK",
        ),
        (
            "no connection state at all",
            "CLOSED",
        ),
    ]
    for desc, expected_state in descriptions:
        result = exercise_3_identify_state_solution(desc)
        label = expected_state
        check("identify {}".format(label), result, expected_state)

    # -- Exercise 4: TIME_WAIT Analysis --
    print("\n--- Exercise 4: TIME_WAIT Analysis ---")
    base_time = 1000000.0
    msl = 60  # use 60s MSL for simpler test math

    tw_connections = [
        {
            "local_port": 8080,
            "remote_ip": "10.0.0.1",
            "remote_port": 443,
            "state": "TIME_WAIT",
            "entered_state": base_time,
        },
        {
            "local_port": 8081,
            "remote_ip": "10.0.0.2",
            "remote_port": 443,
            "state": "TIME_WAIT",
            "entered_state": base_time + 30,
        },
        {
            "local_port": 8082,
            "remote_ip": "10.0.0.3",
            "remote_port": 80,
            "state": "ESTABLISHED",
            "entered_state": base_time - 100,
        },
        {
            "local_port": 8083,
            "remote_ip": "10.0.0.4",
            "remote_port": 443,
            "state": "TIME_WAIT",
            "entered_state": base_time + 60,
        },
    ]
    tw_result = exercise_4_time_wait_analysis_solution(tw_connections, msl=msl)
    check("time_wait_count", tw_result["time_wait_count"], 3)
    check(
        "ports_in_time_wait",
        tw_result["ports_in_time_wait"],
        [8080, 8081, 8083],
    )
    check(
        "earliest_free_time",
        tw_result["earliest_free_time"],
        base_time + 2 * msl,
    )
    check(
        "all_free_time",
        tw_result["all_free_time"],
        base_time + 60 + 2 * msl,
    )
    check(
        "reusable_with_so_reuseaddr",
        tw_result["reusable_with_so_reuseaddr"],
        [8080, 8081, 8083],
    )

    # Empty TIME_WAIT case
    no_tw = [
        {
            "local_port": 9090,
            "remote_ip": "10.0.0.1",
            "remote_port": 80,
            "state": "ESTABLISHED",
            "entered_state": base_time,
        },
    ]
    no_tw_result = exercise_4_time_wait_analysis_solution(no_tw, msl=msl)
    check("no_tw count", no_tw_result["time_wait_count"], 0)
    check("no_tw earliest", no_tw_result["earliest_free_time"], None)

    # -- Exercise 5: Detect CLOSE_WAIT Leak --
    print("\n--- Exercise 5: Detect CLOSE_WAIT Leak ---")
    now = time.time()
    cw_connections = [
        {
            "conn_id": "conn_001",
            "local_port": 5000,
            "remote_ip": "10.1.1.1",
            "remote_port": 443,
            "state": "CLOSE_WAIT",
            "entered_state": now - 300,  # stuck 5 minutes
            "process_name": "order_gateway",
        },
        {
            "conn_id": "conn_002",
            "local_port": 5001,
            "remote_ip": "10.1.1.2",
            "remote_port": 443,
            "state": "CLOSE_WAIT",
            "entered_state": now - 120,  # stuck 2 minutes
            "process_name": "market_data_handler",
        },
        {
            "conn_id": "conn_003",
            "local_port": 5002,
            "remote_ip": "10.1.1.3",
            "remote_port": 80,
            "state": "ESTABLISHED",
            "entered_state": now - 600,
            "process_name": "order_gateway",
        },
        {
            "conn_id": "conn_004",
            "local_port": 5003,
            "remote_ip": "10.1.1.4",
            "remote_port": 443,
            "state": "CLOSE_WAIT",
            "entered_state": now - 10,  # only 10 seconds, below threshold
            "process_name": "risk_engine",
        },
        {
            "conn_id": "conn_005",
            "local_port": 5004,
            "remote_ip": "10.1.1.5",
            "remote_port": 443,
            "state": "CLOSE_WAIT",
            "entered_state": now - 180,  # stuck 3 minutes
            "process_name": "order_gateway",
        },
    ]
    cw_result = exercise_5_detect_close_wait_leak_solution(
        cw_connections, threshold_seconds=60
    )
    check("total_leaked", cw_result["total_leaked"], 3)
    check("severity", cw_result["severity"], "low")
    check(
        "affected_processes",
        cw_result["affected_processes"],
        ["market_data_handler", "order_gateway"],
    )
    # Worst offender should be first (conn_001 at ~300s)
    check(
        "worst offender conn_id",
        cw_result["leaked_connections"][0]["conn_id"],
        "conn_001",
    )
    check(
        "worst offender remote",
        cw_result["leaked_connections"][0]["remote"],
        "10.1.1.1:443",
    )

    # No leaks case
    clean_connections = [
        {
            "conn_id": "conn_010",
            "local_port": 6000,
            "remote_ip": "10.2.2.1",
            "remote_port": 80,
            "state": "ESTABLISHED",
            "entered_state": now - 1000,
            "process_name": "web_server",
        },
    ]
    clean_result = exercise_5_detect_close_wait_leak_solution(
        clean_connections
    )
    check("clean total_leaked", clean_result["total_leaked"], 0)
    check("clean severity", clean_result["severity"], "none")

    # -- Summary --
    print("\n" + "=" * 60)
    total = passed + failed
    print("RESULTS: {} / {} checks passed".format(passed, total))
    if failed == 0:
        print("All checks passed.")
    else:
        print("{} check(s) FAILED.".format(failed))
    print("=" * 60)


if __name__ == "__main__":
    _run_quiz()
    _run_exercise_tests()

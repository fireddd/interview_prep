"""
Exercise -- Day 69: Leader Election

Leader election ensures exactly one node in a group is chosen as the leader.
We implement the Bully algorithm, a simplified Raft election, and failover.
"""

import threading
import time
import random
from typing import Optional

# ---------------------------------------------------------------------------
# QUIZ -- 5 multiple-choice questions
# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

QUIZ_ANSWERS: dict[int, str] = {}

# Q1: In the Bully algorithm, which node becomes the leader?
#   a) The node that started the election
#   b) The node with the highest ID among alive nodes
#   c) The node with the lowest ID among alive nodes
#   d) A randomly chosen node
QUIZ_ANSWERS[1] = "b"

# Q2: What triggers a new election in the Bully algorithm?
#   a) A periodic timer always fires elections
#   b) A node detects that the current leader is unresponsive
#   c) The leader voluntarily steps down after a fixed term
#   d) A quorum vote is called by the majority
QUIZ_ANSWERS[2] = "b"

# Q3: In the Raft consensus protocol, what is a "term"?
#   a) The maximum time a leader may serve
#   b) A monotonically increasing logical clock partitioning time into
#      periods, each beginning with an election
#   c) The number of log entries a leader has committed
#   d) The round-trip latency between follower and leader
QUIZ_ANSWERS[3] = "b"

# Q4: What is "split-brain" in a distributed system?
#   a) A node that has lost half its memory
#   b) Two or more partitions each believing they have a valid leader
#   c) A leader that serves reads but not writes
#   d) A follower that rejects all append-entries RPCs
QUIZ_ANSWERS[4] = "b"

# Q5: How does Raft prevent split-brain?
#   a) By using the Bully algorithm as a fallback
#   b) By requiring a candidate to receive votes from a majority (quorum)
#   c) By electing the node with the lowest ID
#   d) By allowing multiple leaders in different terms
QUIZ_ANSWERS[5] = "b"

# ---------------------------------------------------------------------------
# Exercise 1 -- Bully Election
# ---------------------------------------------------------------------------
# Each node has a unique ID (0..N-1) and can be alive or dead.
# The highest-ID alive node must win. Each node is a thread.
# TODO: check if any higher-ID node is alive; if not, declare self leader.

def exercise_1_bully_election(num_nodes: int = 5,
                              dead_nodes: Optional[set[int]] = None) -> int:
    """Return the elected leader ID using the bully algorithm."""
    if dead_nodes is None:
        dead_nodes = set()
    lock = threading.Lock()
    leader: list[Optional[int]] = [None]
    alive = {nid: threading.Event() for nid in range(num_nodes)}
    done = threading.Event()
    for nid in range(num_nodes):
        if nid not in dead_nodes:
            alive[nid].set()

    # ╔═══════════════════════════════════════════════════════════════════╗
    # ║                    STOP — SOLUTIONS BELOW                        ║
    # ║   Try all exercises above before scrolling past this point.      ║
    # ╚═══════════════════════════════════════════════════════════════════╝

    # -- SOLUTION START --
    def node(nid: int):
        if not alive[nid].is_set():
            return
        time.sleep(random.uniform(0.01, 0.03))
        if done.is_set():
            return
        if any(alive[h].is_set() for h in range(nid + 1, num_nodes)):
            return
        with lock:
            if leader[0] is None or leader[0] < nid:
                leader[0] = nid
                done.set()

    threads = [threading.Thread(target=node, args=(i,), daemon=True)
               for i in range(num_nodes)]
    for t in threads:
        t.start()
    done.wait(timeout=2.0)
    for t in threads:
        t.join(timeout=1.0)
    # -- SOLUTION END --
    assert leader[0] is not None, "No leader was elected"
    return leader[0]

# ---------------------------------------------------------------------------
# Exercise 2 -- Simplified Raft Election
# ---------------------------------------------------------------------------
# Each node sleeps a random election timeout (0.05-0.15s). The first to wake
# becomes a candidate in term 1, votes for itself, then collects votes from
# peers. A node votes at most once per term. Majority wins.

def exercise_2_raft_election(num_nodes: int = 5) -> tuple[int, int]:
    """Return (leader_id, winning_term) using simplified Raft election."""
    lock = threading.Lock()
    votes: dict[int, set[int]] = {}
    voted_in: dict[int, int] = {}
    result: list[Optional[tuple[int, int]]] = [None]
    over = threading.Event()

    # -- SOLUTION START --
    def node(nid: int):
        time.sleep(random.uniform(0.05, 0.15))
        if over.is_set():
            return
        term = 1
        with lock:
            if voted_in.get(nid, 0) < term:
                voted_in[nid] = term
                votes.setdefault(term, set()).add(nid)
            for other in range(num_nodes):
                if other != nid and voted_in.get(other, 0) < term:
                    voted_in[other] = term
                    votes[term].add(other)
            if len(votes.get(term, set())) > num_nodes // 2:
                if result[0] is None:
                    result[0] = (nid, term)
                    over.set()

    threads = [threading.Thread(target=node, args=(i,), daemon=True)
               for i in range(num_nodes)]
    for t in threads:
        t.start()
    over.wait(timeout=3.0)
    for t in threads:
        t.join(timeout=1.0)
    # -- SOLUTION END --
    assert result[0] is not None, "No leader elected via Raft"
    return result[0]

# ---------------------------------------------------------------------------
# Exercise 3 -- Leader Failover
# ---------------------------------------------------------------------------
# 1. Run a bully election among N alive nodes.
# 2. Kill the leader (clear its alive flag).
# 3. Surviving nodes detect the vacancy and elect a new leader.
# Return (old_leader_id, new_leader_id).

def exercise_3_leader_failover(num_nodes: int = 5) -> tuple[int, int]:
    """Kill the leader and verify a new one is elected."""
    lock = threading.Lock()
    alive = {nid: threading.Event() for nid in range(num_nodes)}
    for nid in range(num_nodes):
        alive[nid].set()
    leader: list[Optional[int]] = [None]
    first_ready = threading.Event()
    failover_done = threading.Event()
    stop = threading.Event()

    # -- SOLUTION START --
    def try_bully(nid: int) -> bool:
        if not alive[nid].is_set():
            return False
        if any(alive[h].is_set() for h in range(nid + 1, num_nodes)):
            return False
        with lock:
            cur = leader[0]
            if cur is None or not alive[cur].is_set():
                leader[0] = nid
                return True
            return cur == nid
        return False

    def node(nid: int):
        time.sleep(random.uniform(0.01, 0.03))
        try_bully(nid)
        first_ready.set()
        while not stop.is_set():
            time.sleep(0.04)
            if not alive[nid].is_set():
                return
            cur = leader[0]
            need = False
            if cur is not None and not alive[cur].is_set():
                with lock:
                    leader[0] = None
                need = True
            elif cur is None:
                need = True
            if need:
                time.sleep(random.uniform(0.005, 0.02))
                if try_bully(nid):
                    failover_done.set()

    threads = [threading.Thread(target=node, args=(i,), daemon=True)
               for i in range(num_nodes)]
    for t in threads:
        t.start()
    first_ready.wait(timeout=2.0)
    time.sleep(0.15)

    old_leader = leader[0]
    assert old_leader is not None, "Initial election failed"
    alive[old_leader].clear()

    failover_done.wait(timeout=3.0)
    time.sleep(0.10)
    new_leader = leader[0]
    stop.set()
    for t in threads:
        t.join(timeout=1.0)
    # -- SOLUTION END --
    assert new_leader is not None, "Failover election failed"
    assert new_leader != old_leader, "New leader must differ from old"
    return (old_leader, new_leader)

# ---------------------------------------------------------------------------
# Solutions summary
# ---------------------------------------------------------------------------
# Ex 1: Each node thread checks if any alive higher-ID node exists. If none,
#   it declares itself leader. The highest alive ID always wins.
# Ex 2: Nodes sleep random timeouts. First to wake becomes candidate in
#   term 1, votes for itself, collects votes -- majority wins.
# Ex 3: After initial bully election the leader is killed. Survivors detect
#   vacancy, re-run bully. The next-highest alive ID wins.

if __name__ == "__main__":
    print("=" * 60)
    print("Day 48 -- Leader Election")
    print("=" * 60)

    print("\nQUIZ ANSWERS:")
    for q, a in sorted(QUIZ_ANSWERS.items()):
        print(f"  Q{q}: {a}")

    print("\n--- Exercise 1: Bully Election ---")
    lid = exercise_1_bully_election(num_nodes=5, dead_nodes={3, 4})
    print(f"  Leader (nodes 3,4 dead): Node {lid}")
    assert lid == 2, f"Expected 2, got {lid}"
    lid = exercise_1_bully_election(num_nodes=5, dead_nodes=set())
    print(f"  Leader (all alive):      Node {lid}")
    assert lid == 4, f"Expected 4, got {lid}"
    print("  PASSED")

    print("\n--- Exercise 2: Raft Election ---")
    raft_lid, term = exercise_2_raft_election(num_nodes=5)
    print(f"  Raft leader: Node {raft_lid}, term {term}")
    assert 0 <= raft_lid < 5 and term >= 1
    print("  PASSED")

    print("\n--- Exercise 3: Leader Failover ---")
    old_id, new_id = exercise_3_leader_failover(num_nodes=5)
    print(f"  Old leader: Node {old_id}  ->  New leader: Node {new_id}")
    assert old_id != new_id
    print("  PASSED")

    print("\nAll exercises completed.")

"""
Day 69: Leader Election
========================================

Topics Covered:
    bully algorithm, Raft basics, terms, vote requesting

Leader election is a fundamental problem in distributed systems: given a
set of nodes that can communicate with each other, how do they agree on
exactly ONE node to act as the coordinator (leader)?

1. Why Leader Election Matters
------------------------------
In distributed systems many tasks require a single coordinator:
  - Assigning work to worker nodes
  - Serializing writes to a shared resource
  - Making authoritative decisions when consensus is needed

Without a reliable leader election protocol, you get either:
  (a) No leader  -> system stalls, no progress
  (b) Two leaders -> "split brain", conflicting decisions

    Node A ---?---> [ WHO IS LEADER? ] <---?--- Node B
    Node C ---?--->                     <---?--- Node D

2. The Bully Algorithm
----------------------
Proposed by Garcia-Molina (1982). The highest-ID node always wins.

  Step 1: A node notices the leader is down (timeout).
  Step 2: It sends ELECTION messages to all nodes with HIGHER IDs.
  Step 3: If any higher node responds with OK, the initiator backs off.
  Step 4: The highest responding node repeats step 2-3.
  Step 5: When no higher node responds, that node declares itself
          COORDINATOR and broadcasts to everyone.

    Node 1    Node 2    Node 3    Node 4 (was leader, crashed)
      |         |         |         X
      |--ELEC-->|         |
      |--ELEC---------->|
      |--ELEC------------------->X (no reply)
      |         |         |
      |<--OK----|         |
      |<--OK-------------|
      |  (backs off)      |
      |         |--ELEC-->|
      |         |--ELEC-------->X (no reply)
      |         |<--OK----|
      |         | (backs off)
      |         |         |
      |         |         | (no higher node replies)
      |         |         |--COORDINATOR-->all
      |         |         |
    Node 3 is the new leader!

3. Raft Consensus - Overview
----------------------------
Raft (Ongaro & Ousterhout, 2014) is a practical consensus algorithm
designed to be understandable. Leader election is one of its core parts.

Each node is in one of three states:
  - FOLLOWER:  passively waits for heartbeats from the leader
  - CANDIDATE: actively seeking votes to become leader
  - LEADER:    sends heartbeats, coordinates the cluster

    +----------+    timeout    +-----------+   wins vote   +--------+
    | FOLLOWER |------------->| CANDIDATE |-------------->| LEADER |
    +----------+              +-----------+               +--------+
         ^                     |    ^    |                     |
         |  discovers leader   |    |    | loses / split      |
         +---------------------+    +----+                    |
         |                     election timeout               |
         +----------------------------------------------------+
                        discovers higher term

4. Raft Terms and Vote Requesting
---------------------------------
Time is divided into TERMS (monotonically increasing integers).
Each term has at most one leader.

    Term 1          Term 2          Term 3
    |-- Leader A --|-- Leader B --|-- Leader C --|-->
    |  heartbeats  |  heartbeats  |  heartbeats  |

  Vote requesting rules:
    - A candidate increments its current term and votes for itself.
    - It sends RequestVote RPCs to all other nodes.
    - A node grants its vote if:
        (a) It has not already voted in this term, AND
        (b) The candidate's term >= the voter's current term.
    - A candidate becomes leader if it gets votes from a MAJORITY.

5. Split Vote and Randomized Timeouts
--------------------------------------
If two candidates start elections simultaneously, votes may split
and neither gets a majority. Raft handles this with randomized
election timeouts so nodes rarely start elections at the same time.

    Node A (candidate, term 5) gets 2 votes
    Node B (candidate, term 5) gets 2 votes
    Neither has majority of 5 -> election fails
    Both wait random(150ms-300ms) before retrying
    Node A wakes first -> wins term 6 cleanly

6. Leader Heartbeats and Failure Detection
------------------------------------------
Once elected, the leader sends periodic heartbeats to all followers.
If a follower does not receive a heartbeat within its election timeout,
it assumes the leader has failed and starts a new election.

    Leader ----heartbeat----> Follower A  (reset timer)
    Leader ----heartbeat----> Follower B  (reset timer)
    Leader ----heartbeat----> Follower C  (reset timer)
    Leader  X  (crashes)
    ...timeout...
    Follower A: "No heartbeat! Starting election..."

    INTERVIEW: "Why do you need leader election in a distributed system?" -->
    Many tasks require a single coordinator: serializing writes to avoid
    conflicts, assigning partitions to workers, making authoritative
    decisions during network splits.  Without reliable election, you get
    either no leader (system stalls) or split brain (two leaders making
    conflicting decisions).  In HFT, the primary matching engine node
    must be unambiguous -- two engines processing the same order flow
    would corrupt the book.

    INTERVIEW: "How does Raft leader election work?" -->
    Nodes start as followers.  If a follower receives no heartbeat within
    a randomized timeout, it becomes a candidate, increments its term
    (monotonic epoch counter), votes for itself, and sends RequestVote
    RPCs.  A node grants its vote if it has not voted in this term and
    the candidate's term >= its own.  A candidate wins if it receives
    votes from a majority.  Randomized timeouts prevent split votes
    where two candidates tie.  Once elected, the leader sends periodic
    heartbeats to suppress new elections.
"""

import threading
import time
import random
import queue


# ---------------------------------------------------------------------------
# Demo 1: Bully Algorithm
# ---------------------------------------------------------------------------

def demo_bully_algorithm():
    """Demonstrate the Bully Algorithm for leader election.

    Simulates multiple nodes where each node has a unique integer ID.
    When the current leader fails, the node that detects the failure
    initiates an election. The highest-ID surviving node wins.
    """
    print("=" * 60)
    print("DEMO: Bully Algorithm for Leader Election")
    print("=" * 60)

    class BullyNode:
        def __init__(self, node_id, all_nodes):
            self.node_id = node_id
            self.all_nodes = all_nodes  # dict of id -> BullyNode
            self.alive = True
            self.leader_id = None
            self.lock = threading.Lock()

        def receive_election(self, from_id):
            """Respond OK to a lower-ID node's election message."""
            if not self.alive:
                return False
            if self.node_id > from_id:
                return True  # "OK, I outrank you"
            return False

        def receive_coordinator(self, leader_id):
            """Accept the new coordinator announcement."""
            with self.lock:
                self.leader_id = leader_id

        def start_election(self):
            """Initiate a bully election."""
            if not self.alive:
                return
            print(f"  Node {self.node_id}: Starting election!")
            higher_responded = False

            for nid, node in self.all_nodes.items():
                if nid > self.node_id:
                    response = node.receive_election(self.node_id)
                    if response:
                        print(f"  Node {self.node_id}: Got OK from Node {nid} (backing off)")
                        higher_responded = True

            if not higher_responded:
                # No higher node responded -- I am the leader
                print(f"  Node {self.node_id}: No higher node responded. I am the LEADER!")
                for nid, node in self.all_nodes.items():
                    node.receive_coordinator(self.node_id)
            else:
                # A higher node exists; trigger its election
                for nid, node in self.all_nodes.items():
                    if nid > self.node_id and node.alive:
                        node.start_election()
                        break  # only the next higher alive node needs to try

    nodes = {}
    for i in range(1, 6):
        nodes[i] = BullyNode(i, nodes)
    # Fix cross-references
    for node in nodes.values():
        node.all_nodes = nodes

    # Initially, node 5 is the leader
    for node in nodes.values():
        node.leader_id = 5
    print(f"  Initial leader: Node 5")

    # Simulate node 5 crashing
    print(f"\n  ** Node 5 crashes! **")
    nodes[5].alive = False

    # Node 2 detects the failure and starts an election
    print(f"  Node 2 detects leader failure...\n")
    nodes[2].start_election()

    print(f"\n  Final state:")
    for nid, node in nodes.items():
        status = "DEAD" if not node.alive else f"leader={node.leader_id}"
        print(f"    Node {nid}: {status}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Raft-Style Leader Election with Terms and Voting
# ---------------------------------------------------------------------------

def demo_raft_election():
    """Demonstrate a simplified Raft leader election.

    Shows how nodes transition between Follower, Candidate, and Leader
    states, how terms increment, and how vote requesting works with
    majority quorum.
    """
    print("=" * 60)
    print("DEMO: Raft-Style Leader Election with Terms")
    print("=" * 60)

    FOLLOWER = "FOLLOWER"
    CANDIDATE = "CANDIDATE"
    LEADER = "LEADER"

    class RaftNode:
        def __init__(self, node_id, cluster_size):
            self.node_id = node_id
            self.cluster_size = cluster_size
            self.state = FOLLOWER
            self.current_term = 0
            self.voted_for = None  # who I voted for in current term
            self.lock = threading.Lock()

        def request_vote(self, candidate_id, candidate_term):
            """Handle an incoming RequestVote RPC."""
            with self.lock:
                if candidate_term > self.current_term:
                    # Discover higher term: update and grant vote
                    self.current_term = candidate_term
                    self.voted_for = candidate_id
                    self.state = FOLLOWER
                    return True
                if candidate_term == self.current_term and self.voted_for is None:
                    self.voted_for = candidate_id
                    return True
                return False

        def start_election(self, peers):
            """Become a candidate and solicit votes."""
            with self.lock:
                self.current_term += 1
                self.state = CANDIDATE
                self.voted_for = self.node_id  # vote for self
                term = self.current_term
            votes = 1  # self-vote
            print(f"  Node {self.node_id}: Starting election for term {term}")

            for peer in peers:
                granted = peer.request_vote(self.node_id, term)
                if granted:
                    votes += 1
                    print(f"    Node {peer.node_id} grants vote to Node {self.node_id} (term {term})")
                else:
                    print(f"    Node {peer.node_id} denies vote to Node {self.node_id} (term {term})")

            majority = (self.cluster_size // 2) + 1
            if votes >= majority:
                with self.lock:
                    self.state = LEADER
                print(f"  Node {self.node_id}: WON election for term {term} "
                      f"with {votes}/{self.cluster_size} votes (majority={majority})")
            else:
                print(f"  Node {self.node_id}: LOST election for term {term} "
                      f"with {votes}/{self.cluster_size} votes (needed {majority})")
                with self.lock:
                    self.state = FOLLOWER

    cluster_size = 5
    nodes = [RaftNode(i, cluster_size) for i in range(cluster_size)]

    # Scenario 1: Clean election -- node 2 starts election, wins
    print("\n  --- Scenario 1: Clean election by Node 2 ---")
    peers = [n for n in nodes if n.node_id != 2]
    nodes[2].start_election(peers)

    # Scenario 2: Split vote -- two candidates in the same term
    print("\n  --- Scenario 2: Split vote ---")
    # Reset all nodes
    for n in nodes:
        n.state = FOLLOWER
        n.current_term = 1
        n.voted_for = None

    # Node 0 and Node 4 start elections at the same term
    # Node 0 contacts nodes 1, 2 first
    # Node 4 contacts nodes 3 first
    # Then they overlap
    nodes[0].current_term += 1
    nodes[0].state = CANDIDATE
    nodes[0].voted_for = 0
    term_0 = nodes[0].current_term
    print(f"  Node 0: Starting election for term {term_0}")

    nodes[4].current_term += 1
    nodes[4].state = CANDIDATE
    nodes[4].voted_for = 4
    term_4 = nodes[4].current_term
    print(f"  Node 4: Starting election for term {term_4}")

    # Node 1 votes for Node 0
    v1 = nodes[1].request_vote(0, term_0)
    print(f"    Node 1 -> Node 0: {'grant' if v1 else 'deny'}")
    # Node 3 votes for Node 4
    v3 = nodes[3].request_vote(4, term_4)
    print(f"    Node 3 -> Node 4: {'grant' if v3 else 'deny'}")
    # Node 2 gets asked by Node 0 first
    v2 = nodes[2].request_vote(0, term_0)
    print(f"    Node 2 -> Node 0: {'grant' if v2 else 'deny'}")
    # Node 4 also asks Node 2, but it already voted
    v2b = nodes[2].request_vote(4, term_4)
    print(f"    Node 2 -> Node 4: {'grant' if v2b else 'deny'}")

    votes_0 = 1 + (1 if v1 else 0) + (1 if v2 else 0)  # self + node1 + node2
    votes_4 = 1 + (1 if v3 else 0) + (1 if v2b else 0)  # self + node3
    majority = 3
    print(f"  Node 0 has {votes_0} votes, Node 4 has {votes_4} votes, majority={majority}")
    if votes_0 >= majority:
        print(f"  Node 0 wins!")
    elif votes_4 >= majority:
        print(f"  Node 4 wins!")
    else:
        print(f"  SPLIT VOTE -- neither candidate has majority, new election needed!")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Leader Heartbeats and Failure Detection
# ---------------------------------------------------------------------------

def demo_heartbeat_failure_detection():
    """Demonstrate leader heartbeats and follower failure detection.

    A leader sends periodic heartbeats. Followers track elapsed time
    since last heartbeat. If the timeout expires, a follower triggers
    a new election with a randomized delay to avoid simultaneous starts.
    """
    print("=" * 60)
    print("DEMO: Leader Heartbeats and Failure Detection")
    print("=" * 60)

    stop_event = threading.Event()
    election_log = queue.Queue()

    class HeartbeatNode:
        def __init__(self, node_id, is_leader=False):
            self.node_id = node_id
            self.is_leader = is_leader
            self.last_heartbeat = time.monotonic()
            self.timeout = random.uniform(0.3, 0.6)  # randomized timeout
            self.alive = True
            self.lock = threading.Lock()

        def receive_heartbeat(self, leader_id, term):
            with self.lock:
                self.last_heartbeat = time.monotonic()

        def check_timeout(self):
            with self.lock:
                elapsed = time.monotonic() - self.last_heartbeat
                return elapsed > self.timeout

    leader = HeartbeatNode(0, is_leader=True)
    followers = [HeartbeatNode(i) for i in range(1, 4)]

    heartbeats_sent = {"count": 0}

    def leader_loop():
        """Leader sends heartbeats until it 'crashes'."""
        while not stop_event.is_set() and leader.alive:
            for f in followers:
                f.receive_heartbeat(leader.node_id, term=1)
            heartbeats_sent["count"] += 1
            election_log.put(f"  Leader (Node 0): sent heartbeat #{heartbeats_sent['count']}")
            time.sleep(0.15)

    def follower_loop(follower):
        """Follower checks for heartbeat timeout."""
        while not stop_event.is_set():
            if follower.check_timeout():
                election_log.put(
                    f"  Node {follower.node_id}: TIMEOUT! "
                    f"(timeout was {follower.timeout:.3f}s) "
                    f"-> Starting new election!"
                )
                stop_event.set()
                return
            time.sleep(0.05)

    # Start leader and followers
    threads = [threading.Thread(target=leader_loop, daemon=True)]
    for f in followers:
        threads.append(threading.Thread(target=follower_loop, args=(f,), daemon=True))

    for t in threads:
        t.start()

    # Let leader send a few heartbeats, then crash
    time.sleep(0.5)
    print(f"\n  Leader (Node 0) has been sending heartbeats...")
    leader.alive = False
    election_log.put(f"\n  ** Leader (Node 0) crashes! **\n")

    # Wait for a follower to detect the failure
    time.sleep(1.0)
    stop_event.set()
    for t in threads:
        t.join(timeout=2.0)

    # Print collected log
    while not election_log.empty():
        print(election_log.get())
    print()


# ---------------------------------------------------------------------------
# Demo 4: Comparing Election Approaches
# ---------------------------------------------------------------------------

def demo_election_comparison():
    """Compare Bully vs Raft election characteristics through simulation.

    Runs multiple rounds of each algorithm and reports how quickly
    they converge and what properties they guarantee.
    """
    print("=" * 60)
    print("DEMO: Comparing Bully vs Raft Election Properties")
    print("=" * 60)

    # Simulate bully elections with different failure scenarios
    print("\n  --- Bully Algorithm Characteristics ---")

    def bully_elect(alive_ids):
        """Bully: highest alive ID wins instantly (simplified)."""
        rounds = 0
        initiator = min(alive_ids)  # lowest node detects failure
        candidate = initiator
        while True:
            rounds += 1
            higher = [nid for nid in alive_ids if nid > candidate]
            if not higher:
                return candidate, rounds
            candidate = max(higher)

    scenarios = [
        ("5 nodes, leader (5) dies", [1, 2, 3, 4]),
        ("5 nodes, top two (4,5) die", [1, 2, 3]),
        ("5 nodes, only node 1 alive", [1]),
        ("5 nodes, all alive, re-election", [1, 2, 3, 4, 5]),
    ]

    for desc, alive in scenarios:
        winner, rounds = bully_elect(alive)
        print(f"  {desc}")
        print(f"    -> Leader: Node {winner}, rounds: {rounds}")

    # Simulate Raft elections with vote tallying
    print("\n  --- Raft Algorithm Characteristics ---")

    def raft_elect(num_nodes, candidate_ids):
        """Simplified Raft: candidates request votes, majority wins.
        Returns (winner, term) or (None, term) for split vote.
        """
        votes = {c: 1 for c in candidate_ids}  # each votes for self
        voted = set(candidate_ids)  # these nodes already voted

        # Randomize which candidate reaches each voter first
        other_nodes = [i for i in range(num_nodes) if i not in candidate_ids]
        random.shuffle(other_nodes)

        for voter in other_nodes:
            # First candidate to reach this voter gets the vote
            requester = random.choice(candidate_ids)
            votes[requester] += 1
            voted.add(voter)

        majority = (num_nodes // 2) + 1
        for c in candidate_ids:
            if votes[c] >= majority:
                return c, votes
        return None, votes

    random.seed(42)
    raft_scenarios = [
        ("1 candidate (clean election)", 5, [2]),
        ("2 candidates (possible split)", 5, [1, 3]),
        ("3 candidates (likely split)", 5, [0, 2, 4]),
    ]

    for desc, n, candidates in raft_scenarios:
        attempts = 0
        winner = None
        while winner is None:
            attempts += 1
            winner, vote_counts = raft_elect(n, candidates)
            if attempts > 20:
                break
        print(f"  {desc}")
        print(f"    Votes: {vote_counts}")
        if winner is not None:
            print(f"    -> Leader: Node {winner} after {attempts} attempt(s)")
        else:
            print(f"    -> No leader after {attempts} attempts (persistent split)")

    print("\n  --- Property Comparison ---")
    print("  +-------------------+-----------------+------------------+")
    print("  | Property          | Bully           | Raft             |")
    print("  +-------------------+-----------------+------------------+")
    print("  | Deterministic     | Yes (highest ID)| No (random timer)|")
    print("  | Fault tolerant    | Basic           | Strong (quorum)  |")
    print("  | Network partitions| Vulnerable      | Handles via terms|")
    print("  | Split brain safe  | No guarantee    | Yes (majority)   |")
    print("  | Message overhead  | O(n^2) worst    | O(n) per round   |")
    print("  +-------------------+-----------------+------------------+")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("DAY 69: LEADER ELECTION")
    print("*" * 60)
    print()

    demo_bully_algorithm()
    demo_raft_election()
    demo_heartbeat_failure_detection()
    demo_election_comparison()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. Leader election ensures exactly ONE node acts as coordinator
     in a distributed system, preventing split-brain scenarios.

  2. The Bully Algorithm is simple: the highest-ID alive node always
     wins. It is easy to implement but has O(n^2) message overhead
     and is vulnerable to network partitions.

  3. Raft uses TERMS (monotonic epochs) and MAJORITY VOTES to elect
     leaders safely. Each term has at most one leader, and nodes
     only grant one vote per term.

  4. Randomized election timeouts prevent repeated split votes in
     Raft by making it unlikely that two nodes start elections
     simultaneously.

  5. Leader heartbeats serve as failure detection: when followers
     stop receiving heartbeats, they assume the leader has crashed
     and initiate a new election.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ongaro & Ousterhout, "In Search of an Understandable Consensus Algorithm
#   (Raft)" (PDF) — how Raft's randomized election timeouts and terms elect a
#   single leader safely —
#   https://raft.github.io/raft.pdf
# - raft.github.io, interactive Raft visualization — watch elections, split
#   votes, and heartbeats play out step by step in the browser —
#   https://raft.github.io/
# =============================================================================

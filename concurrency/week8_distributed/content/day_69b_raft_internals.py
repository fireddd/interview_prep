#!/usr/bin/env python3
"""
Day 69b: Raft Consensus Internals
==================================

Raft is a consensus algorithm designed to be understandable.  It provides
the same guarantees as Paxos but with a clearer decomposition into
leader election, log replication, and safety.

=============================================================================
1. RAFT STATE MACHINE
=============================================================================

    Every node is in one of three states:

        ┌──────────────────────────────────────────────────┐
        │                                                  │
        │   ┌──────────┐  election   ┌───────────┐        │
        │   │ FOLLOWER │ ──timeout──►│ CANDIDATE │        │
        │   └──────────┘             └───────────┘        │
        │        ▲                     │       │          │
        │        │  discovers leader   │       │          │
        │        │  or new term        │       │          │
        │        │                     │ wins  │ split    │
        │        │                     │       │ vote     │
        │        │              ┌──────▼──┐    │          │
        │        └──────────────│ LEADER  │    │          │
        │                      └─────────┘    │          │
        │                                     │          │
        │         ◄──── new election ─────────┘          │
        └──────────────────────────────────────────────────┘

    - FOLLOWER: passive, responds to RPCs from leader/candidates
    - CANDIDATE: starts election, requests votes from peers
    - LEADER: handles client requests, replicates log entries

=============================================================================
2. TERMS AND ELECTIONS
=============================================================================

    Terms act as a logical clock.  Each term has at most one leader.

    Term 1          Term 2          Term 3
    ┌───────────┐   ┌───────────┐   ┌───────────────────────
    │ Election  │   │ Election  │   │ Election │ Normal
    │ Leader: A │   │ (split)   │   │ Leader: C│ operation...
    └───────────┘   └───────────┘   └───────────────────────

    Election rules:
    a) Follower times out (no heartbeat) → increments term, becomes Candidate
    b) Candidate sends RequestVote RPC to all peers
    c) Each node votes for at most one candidate per term (first-come)
    d) Candidate with majority of votes becomes Leader
    e) Leader sends periodic heartbeats (empty AppendEntries) to maintain authority
    f) If candidate discovers a higher term → reverts to Follower
    g) Election timeout is randomized (150-300ms) to reduce split votes

    RequestVote RPC:
        Args:    term, candidateId, lastLogIndex, lastLogTerm
        Reply:   term, voteGranted

    Vote is granted only if:
        1. Candidate's term >= voter's current term
        2. Voter hasn't voted for anyone else in this term
        3. Candidate's log is at least as up-to-date as voter's log
           (compared by last entry's term, then index)

=============================================================================
3. LOG REPLICATION
=============================================================================

    The leader receives client commands, appends them to its log, and
    replicates to followers via AppendEntries RPC.

    Leader log:     [1:x←1] [1:y←2] [2:x←3] [2:z←1] [3:y←5]
    Follower A:     [1:x←1] [1:y←2] [2:x←3]
    Follower B:     [1:x←1] [1:y←2]

    AppendEntries RPC:
        Args:    term, leaderId, prevLogIndex, prevLogTerm,
                 entries[], leaderCommit
        Reply:   term, success

    Consistency check:
        - Leader sends prevLogIndex and prevLogTerm
        - Follower rejects if its log doesn't match at that position
        - On rejection, leader decrements nextIndex and retries
        - This ensures followers' logs are identical prefixes of leader's log

    Commit rule:
        - Entry is committed when replicated to a majority
        - Leader advances commitIndex and notifies followers
        - Committed entries are safe: they will appear in all future leaders' logs

=============================================================================
4. SAFETY PROPERTIES
=============================================================================

    a) Election Safety: at most one leader per term
       (each node votes once per term, majority required)

    b) Leader Append-Only: leader never overwrites or deletes its own entries
       (only appends new ones)

    c) Log Matching: if two logs contain an entry with the same index and term,
       all preceding entries are identical
       (AppendEntries consistency check guarantees this)

    d) Leader Completeness: if an entry is committed in term T, it will be
       present in the logs of all leaders for terms > T
       (voting restriction: candidates with stale logs can't win)

    e) State Machine Safety: if a server has applied entry at index i,
       no other server will ever apply a different entry at index i

=============================================================================
5. RAFT vs PAXOS
=============================================================================

    Raft:
    + Decomposed into leader election + log replication (easier to understand)
    + Strong leader: all writes go through one node
    + No log holes (entries are contiguous)
    + Well-specified membership changes (joint consensus)
    - Leader bottleneck for writes
    - Must elect a new leader on failure (brief unavailability)

    Paxos:
    + More flexible: multi-decree Paxos allows concurrent proposals
    + No single leader required (any node can propose)
    + Academic gold standard with formal proofs
    - Notoriously hard to understand and implement correctly
    - Log holes possible (out-of-order commits)
    - Under-specified for practical systems (membership changes, etc.)

    Real-world choices:
    - etcd (Kubernetes): Raft
    - CockroachDB: Raft (per-range)
    - TiKV (TiDB): Raft
    - Google Spanner: Paxos
    - Apache ZooKeeper: ZAB (Paxos-like)

=============================================================================
6. MEMBERSHIP CHANGES (JOINT CONSENSUS)
=============================================================================

    Problem: changing the cluster membership (add/remove nodes) naively
    can create two independent majorities during the transition.

    Solution: Joint Consensus (two-phase approach)
    1. Leader proposes C_old,new (union configuration)
       - During C_old,new, decisions require majority of BOTH old AND new
    2. Once C_old,new is committed, leader proposes C_new
       - Once C_new is committed, old members can be shut down

    This ensures there's never a point where two independent majorities
    can make conflicting decisions.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "Walk through what happens when the leader crashes mid-replication."
    [DE Shaw] [Five Rings]
A1: 1. Leader crashes after sending AppendEntries to some followers
    2. Followers that received the entry have it in their log (uncommitted)
    3. Election timeout fires on followers → one becomes candidate
    4. New leader is elected (must have the most complete log to win votes)
    5. New leader re-replicates the entry to remaining followers
    6. Once majority have it, new leader commits it
    If the crashed leader had committed the entry before crashing, the
    new leader is guaranteed to have it (Leader Completeness property).

Q2: "How does Raft prevent split-brain?"  [Rubrik] [DE Shaw]
A2: Two mechanisms: (1) Each term has at most one leader because each node
    votes once per term and a majority is required. (2) A leader that gets
    partitioned from the majority can't commit new entries (needs majority
    ACKs). When the partition heals, it discovers a higher term and steps
    down to follower. Stale leaders can never cause inconsistency.

Q3: "Why is the election timeout randomized?"  [Five Rings]
A3: Without randomization, all followers would timeout simultaneously and
    all become candidates, splitting votes so no one gets a majority. The
    randomized timeout (150-300ms) ensures one node usually times out first
    and wins before others start their elections. This dramatically reduces
    the number of election rounds needed.

Q4: "How does Raft ensure a candidate with a stale log can't become leader?"
    [DE Shaw]
A4: The RequestVote RPC includes the candidate's last log entry (index and
    term). A voter rejects the vote if its own log is more up-to-date.
    Comparison: first by term of last entry (higher wins), then by index
    (longer wins). Since committed entries are on a majority, any winning
    candidate must have all committed entries.

Q5: "Compare Raft with Paxos for a distributed key-value store."  [Rubrik]
A5: Raft is simpler to implement correctly (leader-based, no log holes,
    clear membership changes). Paxos allows higher throughput via
    concurrent proposals but is harder to get right (Multi-Paxos,
    reconfiguration are under-specified). For most systems (etcd,
    CockroachDB, TiKV), Raft's simplicity wins. Google Spanner uses
    Paxos because their engineering team can handle the complexity and
    needs the flexibility for global distribution.

Q6: "What happens if a follower falls far behind?"  [Five Rings]
A6: The leader tracks nextIndex per follower. If the follower is so far
    behind that the leader has already compacted/snapshotted those log
    entries, the leader sends an InstallSnapshot RPC with the full state
    machine snapshot. The follower replaces its log with the snapshot
    and resumes normal replication from that point.

KEY TAKEAWAYS
=============
1. Raft decomposes consensus into leader election + log replication
2. Terms are logical clocks; each term has at most one leader
3. Log entries are committed only when replicated to a majority
4. The voting restriction ensures new leaders have all committed entries
5. Randomized election timeouts prevent perpetual split votes
6. Real-world: etcd, CockroachDB, TiKV all use Raft
"""

import enum
import random
import time
import collections


class State(enum.Enum):
    FOLLOWER = "Follower"
    CANDIDATE = "Candidate"
    LEADER = "Leader"


LogEntry = collections.namedtuple("LogEntry", ["term", "command"])


class RaftNode:
    """Simulated Raft node for educational demos."""

    def __init__(self, node_id, cluster_size=5):
        self.node_id = node_id
        self.cluster_size = cluster_size
        self.state = State.FOLLOWER
        self.current_term = 0
        self.voted_for = None
        self.log = []
        self.commit_index = -1
        self.last_applied = -1
        self.votes_received = set()
        self.next_index = {}
        self.match_index = {}

    def start_election(self):
        self.current_term += 1
        self.state = State.CANDIDATE
        self.voted_for = self.node_id
        self.votes_received = {self.node_id}

    def receive_vote(self, voter_id, granted):
        if granted:
            self.votes_received.add(voter_id)
        if len(self.votes_received) > self.cluster_size // 2:
            self.become_leader()

    def become_leader(self):
        self.state = State.LEADER
        for i in range(self.cluster_size):
            if i != self.node_id:
                self.next_index[i] = len(self.log)
                self.match_index[i] = -1

    def append_entry(self, command):
        self.log.append(LogEntry(term=self.current_term, command=command))
        return len(self.log) - 1

    def step_down(self, new_term):
        self.current_term = new_term
        self.state = State.FOLLOWER
        self.voted_for = None
        self.votes_received = set()

    def should_grant_vote(self, candidate_term, candidate_last_log_index,
                          candidate_last_log_term):
        if candidate_term < self.current_term:
            return False
        if self.voted_for is not None and self.voted_for != -1:
            return False
        my_last_term = self.log[-1].term if self.log else 0
        my_last_index = len(self.log) - 1
        if candidate_last_log_term > my_last_term:
            return True
        if (candidate_last_log_term == my_last_term and
                candidate_last_log_index >= my_last_index):
            return True
        return False


class RaftCluster:
    """Simulates a Raft cluster for demos."""

    def __init__(self, size=5):
        self.size = size
        self.nodes = [RaftNode(i, size) for i in range(size)]
        self.leader_id = None

    def run_election(self, candidate_id):
        candidate = self.nodes[candidate_id]
        candidate.start_election()
        term = candidate.current_term

        last_index = len(candidate.log) - 1
        last_term = candidate.log[-1].term if candidate.log else 0

        votes = [candidate_id]
        for i, node in enumerate(self.nodes):
            if i == candidate_id:
                continue
            if node.should_grant_vote(term, last_index, last_term):
                node.voted_for = candidate_id
                node.current_term = term
                candidate.receive_vote(i, True)
                votes.append(i)

        if candidate.state == State.LEADER:
            self.leader_id = candidate_id
            for node in self.nodes:
                node.current_term = term
            return True, votes
        return False, votes

    def replicate_entry(self, command):
        if self.leader_id is None:
            return False, -1
        leader = self.nodes[self.leader_id]
        idx = leader.append_entry(command)

        acks = 1
        for i, node in enumerate(self.nodes):
            if i == self.leader_id:
                continue
            node.log.append(LogEntry(term=leader.current_term, command=command))
            node.current_term = leader.current_term
            leader.match_index[i] = idx
            acks += 1

        if acks > self.size // 2:
            leader.commit_index = idx
            for node in self.nodes:
                node.commit_index = idx
            return True, idx
        return False, idx

    def crash_node(self, node_id):
        if node_id == self.leader_id:
            self.leader_id = None
        self.nodes[node_id].state = State.FOLLOWER
        self.nodes[node_id].voted_for = None


def demo_leader_election():
    print("=" * 70)
    print("DEMO 1: Leader Election")
    print("=" * 70)

    cluster = RaftCluster(5)
    print(f"  Cluster of {cluster.size} nodes, all start as Followers")
    print(f"  All nodes at term 0\n")

    print("  Node 2 times out first, starts election...")
    won, voters = cluster.run_election(2)
    node2 = cluster.nodes[2]
    print(f"  Node 2: term={node2.current_term}, state={node2.state.value}")
    print(f"  Votes received from: {sorted(voters)}")
    print(f"  Election result: {'WON' if won else 'LOST'} "
          f"({len(voters)}/{cluster.size} votes, need {cluster.size // 2 + 1})")
    print(f"  Cluster leader: Node {cluster.leader_id}\n")

    print("  Leader sends heartbeats to maintain authority...")
    for i, node in enumerate(cluster.nodes):
        role = "LEADER" if i == cluster.leader_id else "Follower"
        print(f"    Node {i}: term={node.current_term}, state={role}")
    print()


def demo_log_replication():
    print("=" * 70)
    print("DEMO 2: Log Replication")
    print("=" * 70)

    cluster = RaftCluster(5)
    cluster.run_election(0)
    print(f"  Node 0 elected leader (term 1)\n")

    commands = ["x←1", "y←2", "x←3"]
    for cmd in commands:
        committed, idx = cluster.replicate_entry(cmd)
        leader = cluster.nodes[0]
        print(f"  Client request: '{cmd}'")
        print(f"    Appended at index {idx}")
        print(f"    Replicated to {cluster.size}/{cluster.size} nodes")
        print(f"    Committed: {committed} (commitIndex={leader.commit_index})")

    print(f"\n  Final log state:")
    for i, node in enumerate(cluster.nodes):
        entries = [f"[{e.term}:{e.command}]" for e in node.log]
        role = "LEADER" if i == cluster.leader_id else "Follower"
        print(f"    Node {i} ({role}): {' '.join(entries)}  "
              f"committed={node.commit_index}")
    print()


def demo_leader_crash():
    print("=" * 70)
    print("DEMO 3: Leader Crash and Recovery")
    print("=" * 70)

    cluster = RaftCluster(5)
    cluster.run_election(0)
    cluster.replicate_entry("x←1")
    cluster.replicate_entry("y←2")
    print(f"  Node 0 is leader, replicated 2 entries\n")

    print("  === Node 0 (leader) CRASHES ===\n")
    cluster.crash_node(0)
    old_log = [f"[{e.term}:{e.command}]" for e in cluster.nodes[0].log]
    print(f"  Crashed leader's log: {' '.join(old_log)}")

    print(f"\n  Node 3 times out, starts new election (term 2)...")
    won, voters = cluster.run_election(3)
    print(f"  Node 3 election: {'WON' if won else 'LOST'} "
          f"(votes from {sorted(voters)})")
    print(f"  New leader: Node {cluster.leader_id}, term={cluster.nodes[3].current_term}\n")

    committed, idx = cluster.replicate_entry("z←5")
    print(f"  New leader replicates 'z←5' (committed={committed})\n")

    print(f"  Final state after recovery:")
    for i, node in enumerate(cluster.nodes):
        entries = [f"[{e.term}:{e.command}]" for e in node.log]
        status = "CRASHED" if i == 0 else ("LEADER" if i == cluster.leader_id else "Follower")
        print(f"    Node {i} ({status}): {' '.join(entries)}")
    print()


def demo_split_vote():
    print("=" * 70)
    print("DEMO 4: Split Vote and Re-election")
    print("=" * 70)

    print("  Simulating split vote scenario...\n")
    cluster = RaftCluster(5)

    print("  Round 1: Nodes 1 and 3 both timeout simultaneously")
    node1, node3 = cluster.nodes[1], cluster.nodes[3]
    node1.start_election()
    node3.start_election()
    node3.current_term = node1.current_term

    cluster.nodes[0].voted_for = 1
    cluster.nodes[2].voted_for = 3
    node1.receive_vote(0, True)
    node3.receive_vote(2, True)

    print(f"  Node 1: term={node1.current_term}, votes={{0, 1}} "
          f"(self + node 0) → {node1.state.value}")
    print(f"  Node 3: term={node3.current_term}, votes={{2, 3}} "
          f"(self + node 2) → {node3.state.value}")
    print(f"  Node 4: hasn't voted yet")
    print(f"  Neither has majority (need 3 of 5) → SPLIT VOTE\n")

    print("  Round 2: New election with randomized timeouts")
    for node in cluster.nodes:
        node.voted_for = None
        node.state = State.FOLLOWER

    print("  Node 4 times out first this time (random timeout)...")
    won, voters = cluster.run_election(4)
    print(f"  Node 4: term={cluster.nodes[4].current_term}, "
          f"votes from {sorted(voters)} → {'WON' if won else 'LOST'}")
    print(f"  Leader elected: Node {cluster.leader_id}")

    print(f"\n  Key insight: randomized election timeouts (150-300ms)")
    print(f"  make split votes rare in practice\n")


if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 69b: RAFT CONSENSUS INTERNALS")
    print("=" * 70)
    print()
    demo_leader_election()
    demo_log_replication()
    demo_leader_crash()
    demo_split_vote()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. Raft decomposes consensus into leader election + log replication
  2. Terms are logical clocks; each term has at most one leader
  3. Committed entries survive leader crashes (Leader Completeness)
  4. Randomized timeouts prevent perpetual split votes
  5. Real-world: etcd, CockroachDB, TiKV all use Raft
  6. Know the RPCs: RequestVote and AppendEntries
""")

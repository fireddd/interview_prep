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

    # -- Follower side of the AppendEntries RPC -----------------------------
    def append_entries(self, leader_term, prev_log_index, prev_log_term,
                       entries, leader_commit):
        """Handle an AppendEntries RPC.  Returns True on success, False on a
        consistency-check failure.  This is the heart of Raft's Log Matching
        property -- the follower only accepts entries that extend a prefix it
        already agrees with, and it truncates any conflicting suffix.

        Raft paper, receiver implementation (Section 5.3):
          1. Reply false if leader_term < currentTerm.
          2. Reply false if log doesn't contain an entry at prevLogIndex
             whose term matches prevLogTerm.
          3. If an existing entry conflicts with a new one (same index,
             different term), delete it and everything after it.
          4. Append any new entries not already in the log.
          5. Advance commitIndex toward leaderCommit.
        """
        # (1) Stale leader -- reject and keep our (newer) term.
        if leader_term < self.current_term:
            return False
        if leader_term > self.current_term:
            self.current_term = leader_term
            self.voted_for = None
        self.state = State.FOLLOWER

        # (2) CONSISTENCY CHECK: our log must already contain a matching entry
        #     at prevLogIndex.  prevLogIndex == -1 means "start of log" and
        #     always matches (nothing precedes the first entry).
        if prev_log_index >= 0:
            if prev_log_index >= len(self.log):
                return False                       # our log is too short
            if self.log[prev_log_index].term != prev_log_term:
                return False                       # term mismatch at the join

        # (3)+(4) Splice in the new entries, truncating on the FIRST real
        #         conflict.  We never blindly delete the tail -- an identical
        #         prefix is left untouched so a stale/duplicate RPC can't wipe
        #         out committed entries.
        insert_at = prev_log_index + 1
        for offset, entry in enumerate(entries):
            pos = insert_at + offset
            if pos < len(self.log):
                if self.log[pos].term != entry.term:
                    del self.log[pos:]             # conflict: drop this + rest
                    self.log.append(entry)
                # else: identical entry already present -> idempotent, skip
            else:
                self.log.append(entry)

        # (5) Learn about newly committed entries from the leader.
        if leader_commit > self.commit_index:
            self.commit_index = min(leader_commit, len(self.log) - 1)
        return True

    # -- Leader side: replicate to one follower, backing off on rejection ----
    def replicate_to_follower(self, follower):
        """Push our log to `follower`, honoring the consistency check.  On a
        rejection we DECREMENT nextIndex[follower] and retry, walking back
        until we find the last index where the logs agree; then we ship the
        divergent tail.  Returns the number of AppendEntries attempts made
        (>1 means we had to back off past divergent/missing entries).
        """
        attempts = 0
        while True:
            attempts += 1
            ni = self.next_index[follower.node_id]
            prev_index = ni - 1
            prev_term = self.log[prev_index].term if prev_index >= 0 else 0
            entries = self.log[ni:]
            ok = follower.append_entries(self.current_term, prev_index,
                                         prev_term, entries, self.commit_index)
            if ok:
                self.match_index[follower.node_id] = len(self.log) - 1
                self.next_index[follower.node_id] = len(self.log)
                return attempts
            # Rejected: back off one slot and try an earlier match point.
            self.next_index[follower.node_id] = max(0, ni - 1)

    def step_down(self, new_term):
        self.current_term = new_term
        self.state = State.FOLLOWER
        self.voted_for = None
        self.votes_received = set()

    def should_grant_vote(self, candidate_term, candidate_last_log_index,
                          candidate_last_log_term):
        if candidate_term < self.current_term:
            return False
        if candidate_term > self.current_term:
            # Discovering a higher term: revert to follower and clear the vote
            # from the (now stale) older term so we may vote in the new one.
            self.current_term = candidate_term
            self.voted_for = None
            self.state = State.FOLLOWER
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

    def _followers(self, followers):
        if followers is None:
            return [i for i in range(self.size) if i != self.leader_id]
        return list(followers)

    def advance_commit_index(self):
        """Advance commitIndex to the highest N such that (a) N is replicated
        on a MAJORITY (match_index[i] >= N for a quorum, counting the leader)
        AND (b) log[N] is from the CURRENT term.  The current-term restriction
        (Raft Section 5.4.2, Figure 8) is what stops a leader from mistakenly
        committing an entry from an earlier term merely because it is stored
        on a majority -- such an entry could still be overwritten.  Earlier-
        term entries commit indirectly once a current-term entry above them
        commits.
        """
        leader = self.nodes[self.leader_id]
        for n in range(len(leader.log) - 1, leader.commit_index, -1):
            if leader.log[n].term != leader.current_term:
                continue
            count = 1  # the leader stores every entry in its own log
            for i in range(self.size):
                if i == self.leader_id:
                    continue
                if leader.match_index.get(i, -1) >= n:
                    count += 1
            if count > self.size // 2:
                leader.commit_index = n
                break

    def _heartbeat(self, followers):
        """Empty AppendEntries round to propagate the (possibly advanced)
        leaderCommit to followers."""
        leader = self.nodes[self.leader_id]
        for i in self._followers(followers):
            f = self.nodes[i]
            prev = leader.next_index.get(i, len(leader.log)) - 1
            prev_term = leader.log[prev].term if 0 <= prev < len(leader.log) else 0
            f.append_entries(leader.current_term, prev, prev_term, [],
                            leader.commit_index)

    def replicate_entry(self, command, followers=None):
        """Leader appends `command`, replicates via AppendEntries (with the
        consistency check + backoff), then advances commitIndex per the
        majority/current-term rule and propagates the commit."""
        if self.leader_id is None:
            return False, -1
        leader = self.nodes[self.leader_id]
        idx = leader.append_entry(command)

        for i in self._followers(followers):
            leader.replicate_to_follower(self.nodes[i])

        self.advance_commit_index()
        self._heartbeat(followers)
        return leader.commit_index >= idx, idx

    def crash_node(self, node_id):
        if node_id == self.leader_id:
            self.leader_id = None
        self.nodes[node_id].state = State.FOLLOWER
        self.nodes[node_id].voted_for = None


def fmt_log(log):
    return " ".join(f"[{e.term}:{e.command}]" for e in log) or "(empty)"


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


def demo_log_divergence_repair():
    print("=" * 70)
    print("DEMO 5: Log Divergence and Repair (AppendEntries consistency check)")
    print("=" * 70)
    print("""
  This is the scenario DE Shaw / Five Rings love to probe: a follower whose
  log has diverged from the leader's (stale, uncommitted entries from an old
  term). The leader must DETECT the mismatch, back off nextIndex to the last
  agreed point, TRUNCATE the follower's conflicting tail, and re-replicate.
""")

    cluster = RaftCluster(5)
    leader = cluster.nodes[0]
    cluster.leader_id = 0
    leader.state = State.LEADER
    leader.current_term = 3
    # Leader's authoritative log: entries from terms 1, 2, and the current 3.
    leader.log = [
        LogEntry(1, "x=1"),
        LogEntry(1, "y=2"),
        LogEntry(2, "x=3"),
        LogEntry(3, "z=4"),
        LogEntry(3, "y=9"),
    ]

    # Nodes 2 and 3 already hold the full log -> the leader's entries are on a
    # majority (nodes 0, 2, 3), so they are committable this term.
    for i in (2, 3):
        cluster.nodes[i].log = list(leader.log)
        cluster.nodes[i].current_term = 3

    # Node 1 is the DIVERGENT follower. It agrees through index 1, then carries
    # two stale entries from term 1 that an old, since-deposed leader appended
    # during a partition and never committed. They MUST be truncated.
    divergent = cluster.nodes[1]
    divergent.current_term = 2
    divergent.log = [
        LogEntry(1, "x=1"),
        LogEntry(1, "y=2"),
        LogEntry(1, "w=7"),   # stale: conflicts with leader's [2:x=3]
        LogEntry(1, "w=8"),   # stale: never committed anywhere
    ]

    # On election the leader sets nextIndex optimistically to the log end, and
    # match_index to -1 (nothing confirmed yet).
    for i in range(cluster.size):
        if i != 0:
            leader.next_index[i] = len(leader.log)
            leader.match_index[i] = -1
    # Nodes 2 and 3 have already acked the whole log.
    leader.match_index[2] = len(leader.log) - 1
    leader.match_index[3] = len(leader.log) - 1

    print("  BEFORE repair:")
    print(f"    Leader   (node 0): {fmt_log(leader.log)}")
    print(f"    In-sync  (node 2): {fmt_log(cluster.nodes[2].log)}")
    print(f"    DIVERGENT(node 1): {fmt_log(divergent.log)}")
    print(f"    nextIndex[1] = {leader.next_index[1]} (optimistic guess)\n")

    # The leader's entries sit on a majority (0,2,3) and the top one is from the
    # current term -> commit rule fires even before we fix node 1.
    cluster.advance_commit_index()
    print(f"  Commit rule: top entry is term {leader.current_term}, replicated on "
          f"nodes {{0,2,3}} (majority) -> commitIndex = {leader.commit_index}\n")

    print("  Leader replicates to the divergent follower (with backoff)...")
    match_prefix = 2  # indices 0,1 agree; everything after diverges
    stale = len(divergent.log) - match_prefix
    attempts = leader.replicate_to_follower(divergent)
    print(f"    AppendEntries attempts: {attempts} "
          f"(each rejection decremented nextIndex until the logs matched)")
    print(f"    Matched at index {match_prefix - 1}; truncated {stale} stale "
          f"entr{'y' if stale == 1 else 'ies'}, shipped the leader's tail")
    print(f"    nextIndex[1] now = {leader.next_index[1]}, "
          f"matchIndex[1] = {leader.match_index[1]}\n")

    # Propagate the commit index to the freshly repaired follower.
    cluster._heartbeat([1])

    print("  AFTER repair:")
    print(f"    Leader   (node 0): {fmt_log(leader.log)}  committed={leader.commit_index}")
    print(f"    Follower (node 1): {fmt_log(divergent.log)}  committed={divergent.commit_index}")

    # The follower's log is now byte-for-byte the leader's log.
    assert divergent.log == leader.log, \
        "follower log must equal leader log after repair"
    up_to = leader.commit_index + 1
    assert divergent.log[:up_to] == leader.log[:up_to], \
        "committed prefix of follower must match leader"
    assert divergent.commit_index == leader.commit_index, \
        "commit index must have propagated to the follower"
    assert LogEntry(1, "w=7") not in divergent.log, \
        "stale divergent entries must have been truncated"
    print("\n  ASSERT PASSED: divergent log truncated and repaired to exactly")
    print("  match the leader (Log Matching property restored).\n")


if __name__ == "__main__":
    print("=" * 70)
    print("  DAY 69b: RAFT CONSENSUS INTERNALS")
    print("=" * 70)
    print()
    demo_leader_election()
    demo_log_replication()
    demo_leader_crash()
    demo_split_vote()
    demo_log_divergence_repair()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. Raft decomposes consensus into leader election + log replication
  2. Terms are logical clocks; each term has at most one leader
  3. AppendEntries carries prevLogIndex/prevLogTerm; a follower REJECTS if it
     has no matching entry there. The leader backs off nextIndex and retries
     until the logs agree, truncating the follower's conflicting tail.
  4. commitIndex advances only when an entry is on a MAJORITY and is from the
     CURRENT term (earlier-term entries commit indirectly -- Figure 8).
  5. Committed entries survive leader crashes (Leader Completeness)
  6. Real-world: etcd, CockroachDB, TiKV all use Raft
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ongaro & Ousterhout, "In Search of an Understandable Consensus
#   Algorithm" (extended, PDF) — the full Raft spec: log replication, the
#   commitIndex rule, and the Figure 8 current-term subtlety —
#   https://raft.github.io/raft.pdf
# - Diego Ongaro, "Consensus: Bridging Theory and Practice" (PhD
#   dissertation, PDF) — the deepest treatment of Raft: membership changes,
#   log compaction, and correctness proofs —
#   https://web.stanford.edu/~ouster/cgi-bin/papers/OngaroPhD.pdf
# - Lamport, "Paxos Made Simple" (PDF) — the consensus algorithm Raft was
#   designed to replace; read it to see what 'understandable' buys you —
#   https://lamport.azurewebsites.net/pubs/paxos-simple.pdf
# =============================================================================

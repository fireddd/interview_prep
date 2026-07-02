#include <cassert>
#include <cstdio>
#include <vector>

/*
Exercise - Day 48: Leader Election (the Bully Algorithm)
=======================================================

This is an IN-PROCESS SIMULATION of a distributed election. Each "node" is a
plain object in a vector; there are no threads or sockets. You implement the
core decision functions; the test harness at the bottom checks them.

Problem -- fill in three functions in namespace curriculum:

    1. int  elect_leader(const std::vector<Node>& nodes)
         Run the Bully rule: return the id of the elected leader, which is the
         highest id among the ALIVE nodes. Return -1 if no node is alive.

    2. bool has_quorum(int reachable, int cluster_size)
         Return true iff `reachable` nodes form a STRICT majority of
         `cluster_size` (i.e. more than half). This is what stops two
         partitioned halves from both committing writes.

    3. bool leader_is_dead(int consecutive_missed_heartbeats, int threshold)
         Heartbeat-based failure detection: return true iff the leader has
         missed at least `threshold` heartbeats in a row. Fewer misses mean
         "slow, not dead" -- do not trigger an election yet.

The tests re-elect a leader after killing the current one, exactly as a real
cluster does when its coordinator crashes.

------------------------------------------------------------------------------
Quiz (make sure you can answer these out loud):

Q1: What is the message complexity of the Bully algorithm, and when is it hit?
A1: O(n^2) messages worst case. It is hit when the LOWEST-id node starts the
    election: it messages every higher node, each of those messages higher
    nodes in turn, so the count grows with n per initiator across n initiators.

Q2: In Raft, what is a "term" and why must terms strictly increase?
A2: A term is a monotonically increasing integer labelling one election round.
    Each server stores currentTerm; a candidate increments it before asking for
    votes. Strictly increasing terms act as a logical clock so stale leaders and
    stale votes from an older term are detected and rejected.

Q3: Why does requiring a MAJORITY vote prevent two leaders in the same term?
A3: Each node votes at most once per term, and any two majorities of the same
    set must overlap in at least one node. That shared node cannot vote twice in
    one term, so two different candidates cannot both collect a majority in the
    same term -- hence at most one leader per term (no split-brain commit).

Q4: How do you tune the election timeout to avoid spurious elections?
A4: Make the timeout comfortably larger than the heartbeat interval plus normal
    network/scheduling jitter, and reset the miss counter on every reply, so a
    momentarily slow leader is not declared dead. Raft also RANDOMIZES timeouts
    across nodes so they do not all time out together and split the vote.
*/


namespace curriculum {

struct Node {
    int  id;
    bool alive = true;
};

// TODO(you): return the highest id among alive nodes (the Bully winner),
// or -1 if none are alive. Replace the wrong sentinel below.
int elect_leader(const std::vector<Node>& nodes) {
    (void)nodes;
    return -999;  // TODO(you): remove this and implement the Bully rule
}

// TODO(you): return true iff `reachable` is a STRICT majority of cluster_size.
bool has_quorum(int reachable, int cluster_size) {
    (void)reachable;
    (void)cluster_size;
    return false;  // TODO(you): implement the strict-majority test
}

// TODO(you): return true iff the leader missed at least `threshold`
// heartbeats in a row.
bool leader_is_dead(int consecutive_missed_heartbeats, int threshold) {
    (void)consecutive_missed_heartbeats;
    (void)threshold;
    return false;  // TODO(you): implement the threshold check
}

}  // namespace curriculum


static void tests() {
    using curriculum::Node;
    using curriculum::elect_leader;
    using curriculum::has_quorum;
    using curriculum::leader_is_dead;

    // --- Bully election: highest alive id wins ---
    std::vector<Node> nodes = {{1}, {2}, {3}, {4}, {5}};
    assert(elect_leader(nodes) == 5);

    // Leader (Node 5) crashes -> re-election picks the next highest survivor.
    nodes[4].alive = false;                 // kill Node 5
    assert(elect_leader(nodes) == 4);
    nodes[3].alive = false;                 // kill Node 4
    assert(elect_leader(nodes) == 3);

    // Everyone dead -> no leader.
    for (Node& n : nodes) n.alive = false;
    assert(elect_leader(nodes) == -1);

    // A lower id can win only if all higher ids are dead.
    std::vector<Node> two = {{1, true}, {2, false}};
    assert(elect_leader(two) == 1);

    // --- Quorum: strict majority ---
    assert(has_quorum(3, 5) == true);       // 3 of 5 is a majority
    assert(has_quorum(2, 5) == false);      // 2 of 5 is not
    assert(has_quorum(3, 4) == true);       // 3 of 4 is a majority
    assert(has_quorum(2, 4) == false);      // exactly half is NOT a majority
    // A 2/3 split of a 5-node cluster: only the size-3 side has quorum.
    assert(has_quorum(2, 5) == false && has_quorum(3, 5) == true);

    // --- Heartbeat failure detection ---
    assert(leader_is_dead(3, 3) == true);   // hit the threshold
    assert(leader_is_dead(4, 3) == true);   // past the threshold
    assert(leader_is_dead(2, 3) == false);  // slow, not dead yet
    assert(leader_is_dead(0, 3) == false);  // healthy
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

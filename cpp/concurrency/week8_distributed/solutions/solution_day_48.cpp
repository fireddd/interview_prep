#include <cassert>
#include <cstdio>
#include <vector>

/*
Solution - Day 48: Leader Election (the Bully Algorithm)
=======================================================

Reference implementation for exercise_day_48.cpp. Same in-process simulation:
each "node" is an object in a vector, no threads or sockets. The three decision
functions are implemented correctly and the identical test harness runs green.

Design notes:
    - elect_leader implements the Bully outcome directly: the winner is always
      the highest-id ALIVE node. A full protocol run (ELECTION/OK/COORDINATOR
      messages) converges on exactly this node, so a single linear scan for the
      max alive id is the faithful, deterministic result.
    - has_quorum uses `reachable * 2 > cluster_size` to express "strict
      majority" without integer-division rounding traps (exactly half fails).
    - leader_is_dead is the election-timeout check: fire only after `threshold`
      consecutive missed heartbeats.
*/


namespace curriculum {

struct Node {
    int  id;
    bool alive = true;
};

// Bully rule: the highest-id alive node wins. -1 if the cluster is empty/dead.
int elect_leader(const std::vector<Node>& nodes) {
    int leader = -1;
    for (const Node& n : nodes) {
        if (n.alive && n.id > leader) leader = n.id;
    }
    return leader;
}

// Strict majority: more than half. `*2 > size` avoids the "exactly half"
// off-by-one that `> size/2` hits on even sizes (e.g. 2 of 4 is NOT a majority).
bool has_quorum(int reachable, int cluster_size) {
    return reachable * 2 > cluster_size;
}

// Declare the leader dead once it has missed `threshold` heartbeats in a row.
bool leader_is_dead(int consecutive_missed_heartbeats, int threshold) {
    return consecutive_missed_heartbeats >= threshold;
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
    assert(has_quorum(3, 5) == true);
    assert(has_quorum(2, 5) == false);
    assert(has_quorum(3, 4) == true);
    assert(has_quorum(2, 4) == false);
    assert(has_quorum(2, 5) == false && has_quorum(3, 5) == true);

    // --- Heartbeat failure detection ---
    assert(leader_is_dead(3, 3) == true);
    assert(leader_is_dead(4, 3) == true);
    assert(leader_is_dead(2, 3) == false);
    assert(leader_is_dead(0, 3) == false);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

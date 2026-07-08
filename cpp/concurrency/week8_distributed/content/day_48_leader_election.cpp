#include <iostream>
#include <string>
#include <vector>

/*
Day 48: Leader Election (the Bully Algorithm)
=============================================

A distributed system is a set of independent computers ("nodes") that
cooperate over a network. Many jobs need exactly ONE node to be in charge --
the "leader" (a.k.a. coordinator): the one that assigns work, commits writes,
or hands out sequence numbers. If two nodes both think they are the leader you
get *split-brain*: conflicting decisions and corrupted state. So the system
needs a *leader-election* protocol that (1) always converges on a single
leader while nodes are up, and (2) elects a NEW leader when the old one dies.

This lesson implements the **Bully algorithm** (Garcia-Molina, 1982), the
classic teaching election. The rule is brutally simple: every node has a
unique integer id, and the highest-id *alive* node always wins -- it "bullies"
the smaller ones. When a node notices the leader is gone it runs an election:
it sends an ELECTION message to every node with a HIGHER id. If any higher
node answers OK, this node stands down and waits -- a bigger bully will take
over. If NO higher node answers (they are all dead), this node declares itself
COORDINATOR and broadcasts that to everyone below it. The election therefore
"bubbles up" to the highest survivor, deterministically.

IMPORTANT -- this is a SIMULATION. Real nodes talk over sockets and race in
real time. Here every "node" is a plain C++ object living in a `std::vector`,
and every "message" (ELECTION, OK, COORDINATOR, heartbeat) is a direct method
call in a single thread with a fixed, controlled order. There are no threads
and no sockets, so the output is 100% deterministic -- but the ALGORITHM is the
real one. That trade is deliberate: you want to *see* the protocol step by
step, not chase a flaky race. The concepts you must carry into an interview --
message complexity, heartbeat-based failure detection, split-brain, and why a
quorum (majority) is the real cure -- are all exercised below in code.

What you will be able to do after this lesson:
    - State the Bully rule and hand-trace an election to the highest-id node.
    - Explain the O(n^2) worst-case message complexity of Bully.
    - Trigger a re-election after the leader "fails" and show survivors agree.
    - Implement heartbeat-based failure detection and separate slow from dead.
    - Explain split-brain and why a quorum requirement, not Bully alone,
      prevents two partitions from both committing.

Interview checkpoints:
    - "Walk through the Bully algorithm. What is its message complexity, and
       what happens when the failed leader recovers?"
    - "You have heartbeats. How do you tune the timeout so a slow node is not
       mistaken for a dead one?"
    - "A network partition splits the cluster in two and each half elects a
       leader. What is split-brain and how does a quorum prevent both halves
       from committing writes?"
*/


namespace curriculum {

// A node in our simulated cluster. In a real system this would be a whole
// machine; here it is an object in a vector. `believes_leader` is what THIS
// node currently thinks the leader's id is (-1 == "I don't know yet").
struct Node {
    int  id;
    bool alive          = true;
    int  believes_leader = -1;
};

// The cluster owns the nodes and drives the (deterministic) message passing.
// Invariant we care about: after any completed election over the alive set,
// every alive node's `believes_leader` equals the single elected coordinator.
class Cluster {
public:
    explicit Cluster(int n) {
        nodes_.reserve(static_cast<std::size_t>(n));
        for (int id = 1; id <= n; ++id) nodes_.push_back(Node{id});
        max_id_ = n;
    }

    void kill(int id) {
        Node& n = at(id);
        n.alive = false;
        std::cout << "    !! Node " << id << " has FAILED (marked dead)\n";
    }

    // Run a Bully election started by `initiator`. Returns the elected
    // coordinator id. Prints every message so the protocol is visible.
    int elect(int initiator) {
        Node& p = at(initiator);
        std::cout << "    Node " << p.id
                  << " starts an ELECTION (it suspects the leader is gone)\n";

        // Send ELECTION to every higher-id node; alive ones answer OK. We
        // remember the highest responder: in Bully every responder starts its
        // OWN election, but the highest one necessarily wins (nothing outranks
        // it), so following that single chain gives the same, correct result.
        int highest_responder = -1;
        for (int h = p.id + 1; h <= max_id_; ++h) {
            if (!is_alive(h)) continue;
            std::cout << "      Node " << p.id << " -> ELECTION -> Node " << h << '\n';
            std::cout << "      Node " << h  << " -> OK -> Node " << p.id
                      << "   (Node " << h << " is alive and outranks it)\n";
            highest_responder = h;
        }

        if (highest_responder == -1) {
            std::cout << "      no higher-id node answered; Node " << p.id
                      << " wins and becomes COORDINATOR\n";
            announce_coordinator(p.id);
            return p.id;
        }

        std::cout << "      Node " << p.id << " stands down; the election passes"
                  << " up to Node " << highest_responder << '\n';
        return elect(highest_responder);
    }

    // The winner tells every alive node "I am the leader now."
    void announce_coordinator(int leader) {
        std::cout << "      Node " << leader << " -> COORDINATOR -> everyone:";
        for (Node& n : nodes_) {
            if (n.alive) {
                n.believes_leader = leader;
                std::cout << " Node" << n.id;
            }
        }
        std::cout << '\n';
    }

    bool all_alive_agree_on(int leader) const {
        for (const Node& n : nodes_)
            if (n.alive && n.believes_leader != leader) return false;
        return true;
    }

    int highest_alive() const {
        int best = -1;
        for (const Node& n : nodes_) if (n.alive && n.id > best) best = n.id;
        return best;
    }

private:
    Node& at(int id) { return nodes_.at(static_cast<std::size_t>(id - 1)); }
    bool  is_alive(int id) const {
        return nodes_.at(static_cast<std::size_t>(id - 1)).alive;
    }

    std::vector<Node> nodes_;
    int               max_id_ = 0;
};

// --- Demo 1: a clean election; the highest-id node bullies the rest ----------
void demo_first_election() {
    std::cout << "Demo 1: five fresh nodes elect a leader; the highest id wins\n";
    Cluster cluster(5);
    // Node 2 boots first and notices there is no leader, so it starts things.
    int leader = cluster.elect(2);
    std::cout << "  elected leader = Node " << leader
              << " (highest alive id was Node " << cluster.highest_alive() << ")\n";
    std::cout << "  all alive nodes agree on Node " << leader << "? "
              << std::boolalpha << cluster.all_alive_agree_on(leader) << '\n';
}

// --- Demo 2: the leader dies; the survivors run a fresh election --------------
void demo_reelection_after_failure() {
    std::cout << "Demo 2: the leader fails, a new leader emerges among survivors\n";
    Cluster cluster(5);
    int first = cluster.elect(1);
    std::cout << "  initial leader = Node " << first << '\n';

    // The coordinator crashes. Node 3 is the first follower whose heartbeat to
    // the leader times out (see Demo 3), so Node 3 opens the new election.
    cluster.kill(first);
    int second = cluster.elect(3);
    std::cout << "  re-elected leader = Node " << second
              << " (new highest alive id is Node " << cluster.highest_alive() << ")\n";
    std::cout << "  all SURVIVING nodes agree on Node " << second << "? "
              << std::boolalpha << cluster.all_alive_agree_on(second) << '\n';
    std::cout << "  note: if Node 5 later recovers it will start its own\n"
              << "  election, out-bully Node " << second
              << ", and reclaim leadership -- Bully is not 'sticky'.\n";
}

// --- Demo 3: heartbeat-based failure detection (slow vs dead) -----------------
// A follower pings the leader every tick and expects a reply. One missed reply
// is not proof of death -- the node might just be slow or the network jittery.
// We only declare the leader dead after `threshold` CONSECUTIVE misses; any
// reply resets the counter. That threshold IS the election timeout: too small
// and a slow node triggers spurious elections; too large and real failures are
// detected slowly. We feed a fixed sequence of tick outcomes so the run is
// deterministic.
void demo_heartbeat_detection() {
    std::cout << "Demo 3: heartbeat failure detection -- slow node vs dead node\n";
    constexpr int kThreshold = 3;  // 3 consecutive misses == election timeout

    struct Scenario { const char* label; std::vector<bool> beats; };
    // true  = heartbeat reply arrived this tick
    // false = no reply this tick
    const std::vector<Scenario> scenarios = {
        {"slow leader", {true, false, true, false, false, true, true}},
        {"dead leader", {true, true, false, false, false, false, false}},
    };

    for (const Scenario& s : scenarios) {
        int missed = 0;
        int declared_dead_at = -1;
        for (std::size_t tick = 0; tick < s.beats.size(); ++tick) {
            if (s.beats[tick]) missed = 0;          // reply -> healthy, reset
            else               ++missed;            // silence -> one more miss
            if (missed >= kThreshold && declared_dead_at < 0) {
                declared_dead_at = static_cast<int>(tick);
            }
        }
        std::cout << "  " << s.label << ": ";
        if (declared_dead_at < 0)
            std::cout << "never hit " << kThreshold
                      << " misses in a row -> treated as ALIVE (do not elect)\n";
        else
            std::cout << "hit " << kThreshold << " misses by tick "
                      << declared_dead_at << " -> declared DEAD, trigger election\n";
    }
}

// --- Demo 4: split-brain, and why Bully alone does not stop it ----------------
// Bully guarantees ONE leader per connected component -- but a network
// partition creates TWO components, and Bully happily elects a leader in each.
// Now two nodes both believe they are coordinator: split-brain. The real fix is
// not the election algorithm; it is a QUORUM rule -- a leader may only commit
// writes if it can reach a strict MAJORITY of the whole cluster. Because two
// disjoint halves cannot both be majorities, at most one side can commit.
void demo_split_brain_and_quorum() {
    std::cout << "Demo 4: a partition causes split-brain; a quorum rule cures it\n";
    constexpr int kTotal = 5;                       // whole cluster is 5 nodes
    const int majority = kTotal / 2 + 1;            // 3 of 5

    // Partition A = {1,2}; Partition B = {3,4,5}. Each half runs its own Bully
    // election over the nodes it can still reach.
    Cluster left(2);                                // ids 1..2
    Cluster right(3);                               // ids 1..3 (stand-ins for 3,4,5)
    int leftLeader  = left.elect(1);               // -> Node 2 within the half
    int rightLeader = right.elect(1);              // -> Node 3 within the half
    std::cout << "  partition A (2 nodes) elected its own leader\n";
    std::cout << "  partition B (3 nodes) elected its own leader\n";
    std::cout << "  => TWO leaders now exist at once: that is split-brain.\n";

    const int sizeA = 2, sizeB = 3;
    std::cout << "  quorum rule: a leader may commit only with >= " << majority
              << " of " << kTotal << " reachable.\n";
    std::cout << "    partition A has " << sizeA << " < " << majority
              << " -> NO quorum -> its leader must refuse writes.\n";
    std::cout << "    partition B has " << sizeB << " >= " << majority
              << " -> has quorum -> only THIS leader may commit.\n";
    std::cout << "  Result: at most one side makes progress; no divergence.\n";
    (void)leftLeader; (void)rightLeader;  // ids are local to each half; unused
}

}  // namespace curriculum


int main() {
    std::cout << "Day 48: Leader Election (the Bully Algorithm)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_first_election();
    std::cout << '\n';
    curriculum::demo_reelection_after_failure();
    std::cout << '\n';
    curriculum::demo_heartbeat_detection();
    std::cout << '\n';
    curriculum::demo_split_brain_and_quorum();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Bully rule: the highest-id ALIVE node always wins. A node sends\n"
        "     ELECTION to higher ids; if none answer it declares COORDINATOR.\n"
        "  2. Message complexity is O(n^2): worst case the lowest node starts,\n"
        "     and every node messages every higher node. Recovery of a higher\n"
        "     node triggers a fresh election that it wins (leadership is not\n"
        "     sticky).\n"
        "  3. Detect failure with heartbeats + a consecutive-miss threshold\n"
        "     (the election timeout). Reset the counter on any reply so a slow\n"
        "     node is not mistaken for a dead one; tune the timeout to trade\n"
        "     detection speed against spurious elections.\n"
        "  4. Split-brain: a partition lets each half elect its own leader.\n"
        "     Bully alone does not prevent it.\n"
        "  5. A QUORUM (strict majority) requirement is the real cure: two\n"
        "     disjoint halves cannot both be majorities, so at most one leader\n"
        "     can commit writes. This is the idea Raft/Paxos build on.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Wikipedia: Bully algorithm — the highest-id-wins election this lesson
//   implements, message by message —
//   https://en.wikipedia.org/wiki/Bully_algorithm
// - Raft (PDF) — "In Search of an Understandable Consensus Algorithm" —
//   production leader election via randomized timeouts and terms —
//   https://raft.github.io/raft.pdf
// =============================================================================

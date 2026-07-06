#include <bit>
#include <cassert>
#include <iostream>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

/*
Capstone: A Quorum-Replicated In-Memory Key-Value Store
=======================================================

This is a Dynamo/Cassandra-style replicated key-value store, built as a
DETERMINISTIC IN-PROCESS SIMULATION. There are no sockets and no threads: each
"node" is a plain C++ object living in a `std::vector`, and the "network" is a
direct method call from the coordinator to a node. That is a deliberate choice
-- it lets us run the exact same event order every time and prove the
distributed-systems INVARIANTS with `assert()`, instead of chasing timing races.
The *algorithm*, though, is the real thing: quorum reads/writes, last-writer-wins
versioning, node failure, and read-repair all behave exactly as they would over a
real network.

The core idea is REPLICATION for availability: we keep N copies of every key so
the data survives node loss. But replicas can disagree, so we need a rule for
"which copy is authoritative" and a rule for "how many copies must agree." Those
are versioning and quorums.

  - Versioning (last-writer-wins). Each node stores, per key, a {value, version}
    pair. `version` is a per-key monotonically increasing counter assigned by the
    write coordinator (a Lamport-style logical clock). When a node receives a
    write, it keeps whichever version is HIGHER -- so a stale message can never
    clobber fresh data. A GET returns the value with the highest version it sees.

  - Quorums and the R + W > N rule. A PUT is not "done" until W nodes acknowledge
    it (the write quorum); a GET asks R nodes and takes the freshest reply (the
    read quorum). If you choose R and W so that R + W > N, then EVERY read quorum
    and EVERY write quorum share at least one node (pigeonhole: two subsets of an
    N-set whose sizes sum to more than N must intersect). That shared node has the
    latest committed write, so a GET is guaranteed to observe it. Here N=5, W=3,
    R=3, and 3 + 3 = 6 > 5, so reads see the latest write. Overlap alone buys
    read-your-writes / strong-ish consistency, NOT full linearizability in general
    -- it reaches linearizable behavior here only because a single coordinator
    assigns versions; no consensus protocol required.

  - Read-repair. Replicas outside a write quorum, or that were down during a
    write, fall behind. When a GET reads a stale replica, the coordinator writes
    the freshest {value, version} back to the laggards it just contacted. The
    system heals itself on the read path, driving live replicas back into
    agreement (anti-entropy).

  - The CAP trade-off, made concrete. When too many nodes die we can no longer
    assemble a quorum. This store then REFUSES the operation rather than serving
    possibly-stale data or accepting a write that could later conflict. That is
    the CP corner of CAP: under a partition we sacrifice Availability to keep
    Consistency. An AP store (Dynamo's "sloppy quorum") would instead accept the
    write on whatever nodes it can reach and reconcile later.

What you will be able to do after this lesson:
    - State and prove the R + W > N quorum-overlap invariant.
    - Implement quorum PUT/GET with last-writer-wins versioning.
    - Explain and implement read-repair, and show replicas converging.
    - Reason about what a quorum store does when a quorum is lost (CAP).

Interview checkpoints:
    - "Why does R + W > N give you read-your-writes? Prove the overlap."
    - "Two replicas disagree on a key. Which wins, and who decides the version?"
    - "A node was down during a write, then rejoins stale. How does it catch up?"
    - "You lose 3 of 5 nodes. Does your store accept writes? Justify via CAP."
*/


namespace curriculum {

// A replicated value: the payload plus the logical version that stamps it.
// version == 0 is the sentinel for "this node has never seen this key".
struct VersionedValue {
    std::string value;
    long version = 0;
};

// ---------------------------------------------------------------------------
// Node: one replica. In a real system this is a separate process reachable over
// the network; here it is an object the coordinator calls directly. A node owns
// its slice of the data and an `alive_` flag we toggle to simulate crashes /
// partitions (a dead node neither answers reads nor accepts writes).
// ---------------------------------------------------------------------------
class Node {
public:
    explicit Node(int id) : id_(id) {}

    int  id()    const { return id_; }
    bool alive() const { return alive_; }
    void set_alive(bool a) { alive_ = a; }

    // Read this node's copy of `key`. Absent key => {"", 0}. Side-effect free,
    // so it doubles as the test-inspection accessor. The coordinator only calls
    // this on live nodes; `alive_` gates participation at the coordinator layer.
    VersionedValue read(const std::string& key) const {
        auto it = store_.find(key);
        return it == store_.end() ? VersionedValue{} : it->second;
    }

    // Apply a replicated write. LAST-WRITER-WINS: we adopt the incoming value
    // only if its version is at least ours, so an out-of-order or stale message
    // can never overwrite fresher data. Returns true = this replica participated
    // (an "ack"). The coordinator only sends here after checking alive().
    bool accept_write(const std::string& key, const VersionedValue& incoming) {
        VersionedValue& cur = store_[key];
        if (incoming.version >= cur.version) cur = incoming;
        return true;
    }

private:
    int  id_;
    bool alive_ = true;
    std::unordered_map<std::string, VersionedValue> store_;
};

// ---------------------------------------------------------------------------
// ReplicatedKVStore: the coordinator. It owns the N nodes and implements the
// quorum protocol on top of them.
//
// Quorum selection is deterministic on purpose so the simulation is
// reproducible AND so we always exercise a non-trivial overlap:
//   - write quorum = the FIRST  W live nodes (lowest ids)
//   - read  quorum = the LAST   R live nodes (highest ids)
// With N=5, W=R=3 that is write={0,1,2}, read={2,3,4}: they overlap at node 2,
// and their UNION is all five nodes -- which is why a single PUT+GET repairs
// every live replica below. The overlap is not luck: any W-subset and any
// R-subset of N nodes must intersect whenever R + W > N.
// ---------------------------------------------------------------------------
class ReplicatedKVStore {
public:
    ReplicatedKVStore(int n, int w, int r) : W_(w), R_(r) {
        for (int i = 0; i < n; ++i) nodes_.emplace_back(i);
        // The invariant that makes reads see the latest write.
        assert(R_ + W_ > n && "quorum overlap requires R + W > N");
        assert(W_ >= 1 && R_ >= 1 && W_ <= n && R_ <= n);
    }

    int N() const { return static_cast<int>(nodes_.size()); }
    int W() const { return W_; }
    int R() const { return R_; }

    int live_count() const {
        int c = 0;
        for (const Node& nd : nodes_) c += nd.alive() ? 1 : 0;
        return c;
    }

    void fail(int id)    { nodes_.at(id).set_alive(false); }
    void recover(int id) { nodes_.at(id).set_alive(true); }

    // Read-only inspection for the test asserts (looks past the alive flag on
    // purpose: we want to check what a crashed replica is holding).
    const Node& node(int id) const { return nodes_.at(id); }

    // Quorum PUT. Returns true iff W live nodes acknowledged the write.
    //   1. Assemble the write quorum; if fewer than W nodes are live, REFUSE.
    //   2. Read the current version from the quorum and assign version = max+1.
    //      Because any two write quorums overlap (2W > N here), this max already
    //      reflects the latest committed write, so versions stay monotonic even
    //      across failures.
    //   3. Ship {value, version} to the quorum and count acks.
    bool put(const std::string& key, const std::string& value) {
        std::vector<int> targets = write_targets();
        if (static_cast<int>(targets.size()) < W_) return false;  // quorum lost

        long max_seen = 0;
        for (int i : targets) max_seen = std::max(max_seen, nodes_[i].read(key).version);

        VersionedValue fresh{value, max_seen + 1};
        int acks = 0;
        for (int i : targets) acks += nodes_[i].accept_write(key, fresh) ? 1 : 0;
        return acks >= W_;
    }

    // Quorum GET with read-repair. Returns nullopt iff a read quorum cannot be
    // formed (quorum lost). Otherwise returns the freshest {value, version} seen
    // and repairs any laggards it contacted.
    std::optional<VersionedValue> get(const std::string& key) {
        std::vector<int> targets = read_targets();
        if (static_cast<int>(targets.size()) < R_) return std::nullopt;  // quorum lost

        VersionedValue freshest{};
        for (int i : targets) {
            VersionedValue vv = nodes_[i].read(key);
            if (vv.version > freshest.version) freshest = vv;
        }
        // Read-repair: push the freshest version back to the stale replicas we
        // just read. This is the self-healing anti-entropy step.
        if (freshest.version > 0) {
            for (int i : targets) {
                if (nodes_[i].read(key).version < freshest.version)
                    nodes_[i].accept_write(key, freshest);
            }
        }
        return freshest;
    }

    // Test helper: do all LIVE replicas agree on `key`? Returns {converged,
    // agreed_version}. If not converged the version field is unspecified.
    std::pair<bool, long> live_converged(const std::string& key) const {
        bool first = true, ok = true;
        long ver = 0;
        std::string val;
        for (const Node& nd : nodes_) {
            if (!nd.alive()) continue;
            VersionedValue vv = nd.read(key);
            if (first) { ver = vv.version; val = vv.value; first = false; }
            else if (vv.version != ver || vv.value != val) ok = false;
        }
        return {ok, ver};
    }

private:
    std::vector<int> write_targets() const {  // first W live nodes
        std::vector<int> t;
        for (int i = 0; i < N() && static_cast<int>(t.size()) < W_; ++i)
            if (nodes_[i].alive()) t.push_back(i);
        return t;
    }
    std::vector<int> read_targets() const {   // last R live nodes
        std::vector<int> t;
        for (int i = N() - 1; i >= 0 && static_cast<int>(t.size()) < R_; --i)
            if (nodes_[i].alive()) t.push_back(i);
        return t;
    }

    std::vector<Node> nodes_;
    int W_;
    int R_;
};


// ===========================================================================
// Scenario 1: prove the R + W > N overlap invariant on the actual number set.
// The whole store rests on this fact, so we verify it exhaustively rather than
// asserting it in prose: every possible write quorum intersects every possible
// read quorum.
// ===========================================================================
void demo_quorum_overlap_invariant() {
    std::cout << "Scenario 1: R + W > N guarantees every read/write quorum overlaps\n";
    constexpr int kN = 5, kW = 3, kR = 3;
    static_assert(kR + kW > kN, "quorum overlap requires R + W > N");

    // Enumerate every W-subset and R-subset of {0..N-1} as bitmasks and assert
    // pairwise intersection. This is the pigeonhole argument, run as code.
    std::vector<unsigned> writes, reads;
    for (unsigned m = 0; m < (1u << kN); ++m) {
        if (std::popcount(m) == kW) writes.push_back(m);
        if (std::popcount(m) == kR) reads.push_back(m);
    }
    long checked = 0;
    for (unsigned w : writes)
        for (unsigned r : reads) {
            assert((w & r) != 0u && "R+W>N must force a shared node");
            ++checked;
        }
    std::cout << "  N=" << kN << " W=" << kW << " R=" << kR
              << ": checked " << checked << " (write x read) quorum pairs, "
              << "all intersect  [PASS]\n";
}

// ===========================================================================
// Scenario 2: a PUT is immediately visible to a GET, and a higher version wins.
// ===========================================================================
void demo_basic_put_get() {
    std::cout << "Scenario 2: quorum PUT is visible to quorum GET; highest version wins\n";
    ReplicatedKVStore kv(5, 3, 3);

    assert(kv.put("user:1", "alice"));
    auto r1 = kv.get("user:1");
    assert(r1 && r1->value == "alice" && r1->version == 1);
    std::cout << "  PUT user:1=alice (W=3 acks) -> GET returns '" << r1->value
              << "' v" << r1->version << "  [PASS]\n";

    // Overwrite: coordinator stamps version 2, which dominates version 1.
    assert(kv.put("user:1", "alice-v2"));
    auto r2 = kv.get("user:1");
    assert(r2 && r2->value == "alice-v2" && r2->version == 2);
    std::cout << "  PUT user:1=alice-v2 -> GET returns '" << r2->value
              << "' v" << r2->version << " (v2 > v1 wins)  [PASS]\n";
}

// ===========================================================================
// Scenario 3: read-repair converges stale replicas. A write reaches only its
// W-node quorum, so replicas outside it are stale; a GET heals the ones it reads
// and (thanks to write-union-read = all nodes here) every live replica catches up.
// ===========================================================================
void demo_read_repair_convergence() {
    std::cout << "Scenario 3: read-repair heals stale replicas after a partial write\n";
    ReplicatedKVStore kv(5, 3, 3);

    // PUT writes only nodes {0,1,2}; nodes {3,4} never receive it.
    assert(kv.put("cfg", "v1"));
    assert(kv.node(0).read("cfg").version == 1);
    assert(kv.node(3).read("cfg").version == 0);  // node 3 is stale (absent)
    assert(kv.node(4).read("cfg").version == 0);  // node 4 is stale (absent)
    std::cout << "  after PUT cfg=v1: nodes {0,1,2}=v1, nodes {3,4} stale (absent)\n";

    // GET reads {2,3,4}; node 2 supplies v1, and read-repair writes v1 back to 3,4.
    auto g = kv.get("cfg");
    assert(g && g->value == "v1" && g->version == 1);
    auto [conv1, ver1] = kv.live_converged("cfg");
    assert(conv1 && ver1 == 1);
    std::cout << "  GET read {2,3,4}, found v1, read-repaired {3,4}"
              << " -> all 5 live replicas converge at v1  [PASS]\n";

    // A second write leaves {3,4} stale again; the next GET re-converges them.
    assert(kv.put("cfg", "v2"));
    assert(kv.node(4).read("cfg").version == 1);  // stale at old version again
    auto g2 = kv.get("cfg");
    assert(g2 && g2->value == "v2" && g2->version == 2);
    auto [conv2, ver2] = kv.live_converged("cfg");
    assert(conv2 && ver2 == 2);
    std::cout << "  PUT cfg=v2 then GET -> read-repair re-converges all replicas"
              << " at v2  [PASS]\n";
}

// ===========================================================================
// Scenario 4: node failure, quorum loss (CAP), recovery, and repair-on-rejoin.
// ===========================================================================
void demo_failure_quorum_and_recovery() {
    std::cout << "Scenario 4: failures, quorum loss (CP choice), and recovery\n";
    ReplicatedKVStore kv(5, 3, 3);

    assert(kv.put("acct", "100"));
    assert(kv.get("acct")->value == "100");

    // One node down: 4 live >= quorum. Still fully operational.
    kv.fail(0);
    assert(kv.live_count() == 4);
    assert(kv.put("acct", "150"));
    assert(kv.get("acct")->value == "150");
    std::cout << "  1 node down (4 live): PUT/GET succeed  [PASS]\n";

    // Two nodes down: exactly 3 live == W == R. The quorum boundary still holds.
    kv.fail(1);
    assert(kv.live_count() == 3);
    assert(kv.put("acct", "175"));
    assert(kv.get("acct")->value == "175");
    std::cout << "  2 nodes down (3 live == quorum): PUT/GET succeed  [PASS]\n";

    // Three nodes down: 2 live < 3. No quorum -> REFUSE both PUT and GET.
    // This is the CP choice: sacrifice availability to avoid split-brain writes.
    kv.fail(2);
    assert(kv.live_count() == 2);
    assert(kv.put("acct", "999") == false);
    assert(kv.get("acct").has_value() == false);
    std::cout << "  3 nodes down (2 live < quorum): PUT and GET REFUSED"
              << " (CAP: chose C over A)  [PASS]\n";

    // Recover the three nodes. They rejoin holding STALE data (node 0 never saw
    // anything past v1; node 1 stopped at v2). The next PUT+GET reconverges all:
    // the write covers the low nodes, read-repair covers the high nodes, and the
    // monotonic version defeats every stale copy (new version > all old ones).
    kv.recover(0);
    kv.recover(1);
    kv.recover(2);
    assert(kv.live_count() == 5);
    assert(kv.node(0).read("acct").version == 1);  // rejoined stale
    assert(kv.put("acct", "200"));
    auto g = kv.get("acct");
    assert(g && g->value == "200" && g->version == 4);
    auto [conv, ver] = kv.live_converged("acct");
    assert(conv && ver == 4);
    assert(kv.node(0).read("acct").value == "200");  // stale replica healed
    std::cout << "  recovered stale nodes; PUT+GET reconverges all 5 at v4=200"
              << " (LWW overwrites stale v1)  [PASS]\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: A Quorum-Replicated In-Memory Key-Value Store\n";
    std::cout << std::string(72, '=') << "\n";
    std::cout << "(deterministic in-process simulation: nodes are objects, the "
                 "network is a call)\n\n";

    curriculum::demo_quorum_overlap_invariant();
    std::cout << '\n';
    curriculum::demo_basic_put_get();
    std::cout << '\n';
    curriculum::demo_read_repair_convergence();
    std::cout << '\n';
    curriculum::demo_failure_quorum_and_recovery();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Replication keeps N copies for availability; versioning + quorums\n"
        "     decide which copy wins and how many must agree.\n"
        "  2. Per-key version = a Lamport-style logical clock set by the write\n"
        "     coordinator. Last-writer-wins: a node keeps the HIGHER version, so\n"
        "     stale messages can never clobber fresh data.\n"
        "  3. R + W > N forces every read quorum to share a node with every write\n"
        "     quorum (pigeonhole), so a GET always sees the latest committed PUT.\n"
        "  4. Read-repair pushes the freshest version back to stale replicas the\n"
        "     GET touched -- the system self-heals (anti-entropy) on reads.\n"
        "  5. 2W > N keeps versions monotonic across failures: any two write\n"
        "     quorums overlap, so a new write sees the prior one's version.\n"
        "  6. Lose a quorum and this store REFUSES the op (CP): it sacrifices\n"
        "     availability to avoid serving stale reads or split-brain writes.\n";

    // Extension TODO: hinted handoff (buffer writes for a down node, replay on
    //   rejoin) so writes need not wait for the node itself.
    // Extension TODO: sloppy quorum / AP mode -- accept writes on any reachable
    //   nodes during a partition and reconcile later (Dynamo).
    // Extension TODO: vector clocks instead of a scalar version, to DETECT
    //   concurrent writes as conflicts (siblings) rather than silently LWW.
    // Extension TODO: Merkle-tree anti-entropy for background convergence of
    //   replicas that reads never touch.
    // Extension TODO: real RPC transport with timeouts, retries, and message
    //   reordering to replace the direct in-process calls.
    return 0;
}

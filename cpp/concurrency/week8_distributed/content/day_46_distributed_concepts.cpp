#include <iostream>
#include <map>
#include <optional>
#include <string>
#include <unordered_set>
#include <vector>

/*
Day 46: CAP, Quorums, and Consistency Models
============================================

This lesson teaches the load-bearing ideas behind every replicated store --
CAP, quorums, consistency models, delivery semantics -- as a CORRECT, IN-PROCESS
SIMULATION. There are no sockets and no real network here: each "replica" is a
plain C++ object holding a versioned key/value map, and the "coordinator" reaches
replicas by ordinary function calls. A "network partition" is modeled by simply
telling the coordinator which replica ids it is allowed to touch. The simulation
is single-threaded and deterministic on purpose: the ALGORITHM is real, and the
output is reproducible so you can trust what it teaches. (Do not confuse this
with a production system; a real one adds RPCs, timeouts, and failure detectors.)

A quorum is just a voting rule. With N replicas, a write must be acknowledged by
W of them and a read must gather responses from R of them. The one inequality
that makes it all work is R + W > N. By the pigeonhole principle, if a write
lands on W replicas and a later read queries R replicas, and R + W > N, then the
two sets MUST overlap in at least one replica -- so the read is guaranteed to
observe at least one copy carrying the newest write. We tag every write with a
monotonically increasing version and the reader reconciles by picking the highest
version it sees ("last-write-wins"), so overlap turns into "the read returns the
fresh value" even when it also queried a stale replica. Set R + W <= N and that
guarantee vanishes: a read can miss the latest write entirely and return stale
data. You will see both outcomes in code below.

CAP is the theorem that during a network Partition you cannot have both
Consistency (every read sees the latest write) and Availability (every request
gets a non-error response); you must sacrifice one. A majority quorum
(W = R = floor(N/2)+1) makes the choice for you: at most one side of any
partition can hold a majority, so only that side can commit -- this is what
prevents "split-brain", two sides accepting conflicting writes. The minority side
cannot assemble a quorum, so it must reject reads and writes: it sacrifices
Availability to preserve Consistency (a "CP" system). This is why you need a
MINIMUM of 3 nodes to tolerate one failure: 3 nodes have a majority of 2, so
losing one still leaves a quorum. Trading and financial systems almost always
choose CP -- they would rather reject an order than accept a stale price or
double-commit an order into a split brain.

Two more ideas interviewers pair with this. Consistency models rank how fresh
reads must be: linearizable (every read sees the most recent completed write, as
if one global real-time timeline -- the strongest; note that quorum overlap alone
buys read-your-writes / strong-ish consistency, NOT full linearizability in general
-- only a single-coordinator setup like this lesson's simulation reaches it)
> sequential (all clients agree on ONE order of operations, but it need not
match real time) > eventual (replicas merely converge once writes stop; until
then reads can be stale or disagree). Delivery semantics rank how many times a
message can act: at-most-once (fire-and-forget; may be lost), at-least-once
(retry until acked; may duplicate), exactly-once. True exactly-once DELIVERY is
impossible end-to-end, but you get exactly-once EFFECT by making the operation
idempotent -- applying it twice equals applying it once, usually via de-duping on
a request id. Idempotency is precisely what makes at-least-once retries safe.

What you will be able to do after this lesson:
    - State and apply the quorum rule R + W > N, and explain the overlap argument.
    - Show, in code, a quorum read returning the freshly written value, and a
      too-weak (R + W <= N) configuration returning stale data.
    - Explain CAP by simulating a partition where the minority fails and the
      majority succeeds, and say why trading systems pick consistency.
    - Rank linearizable / sequential / eventual and give one anomaly each.
    - Explain at-most/at-least/exactly-once and why idempotency enables safe retry.

Interview checkpoints:
    - "State the CAP theorem precisely. Under a partition, why can't you have both
       C and A, and which do trading systems sacrifice?"
    - "Explain quorum. Why does a majority quorum prevent split-brain, and what is
       the minimum node count to tolerate one failure?" (3; majority = 2)
    - "Compare linearizability, sequential, and eventual consistency; give one
       anomaly each weaker model permits."
    - "Define at-most/at-least/exactly-once. Which is achievable end-to-end?"
    - "What is idempotency and why is it the foundation for safe retries?"
*/


namespace curriculum {

// A value stamped with the version that wrote it. version == 0 means "absent":
// the replica has never seen a write for this key. Higher version == newer.
struct VersionedValue {
    long version = 0;
    std::string value;  // meaningful only when version > 0
};

// One replica: a plain object with a versioned key/value store. In a real system
// this would live on its own machine behind an RPC endpoint; here it is a member
// the coordinator calls directly. INVARIANT: a replica only ever moves a key
// FORWARD in version (last-write-wins), never backward.
class Replica {
public:
    explicit Replica(int id) : id_(id) {}
    int id() const { return id_; }

    void apply(const std::string& key, const VersionedValue& v) {
        auto it = store_.find(key);
        if (it == store_.end() || v.version > it->second.version) {
            store_[key] = v;  // accept only strictly newer versions
        }
    }

    VersionedValue get(const std::string& key) const {
        auto it = store_.find(key);
        return it == store_.end() ? VersionedValue{} : it->second;
    }

private:
    int id_;
    std::map<std::string, VersionedValue> store_;  // map => deterministic order
};

// The cluster of N replicas plus a coordinator's version generator. It exposes
// two layers:
//   * low-level write_subset/read_subset: you name the exact replicas touched,
//     so we can demonstrate the quorum-overlap pigeonhole explicitly;
//   * coordinator-level quorum_write/quorum_read: you pass the set of replicas
//     the coordinator can currently REACH (its partition view) plus R or W, and
//     it enforces the quorum threshold -- this is how we model CAP.
class Cluster {
public:
    explicit Cluster(int n) {
        for (int i = 0; i < n; ++i) replicas_.emplace_back(i);
    }
    int size() const { return static_cast<int>(replicas_.size()); }

    // --- low-level, explicit-subset ops (for the overlap demonstration) -------

    // Stamp a fresh version and apply the write to exactly the named replicas.
    // Models "the write has only propagated to these replicas so far"; the rest
    // still hold whatever older version they had. Returns the version written.
    long write_subset(const std::vector<int>& ids,
                      const std::string& key, const std::string& value) {
        long version = ++clock_;
        for (int id : ids) replicas_[id].apply(key, {version, value});
        return version;
    }

    // Query exactly the named replicas and reconcile: return the highest-version
    // copy seen (last-write-wins read repair). This is what turns "the read set
    // overlapped the write set" into "the read returns the fresh value".
    VersionedValue read_subset(const std::vector<int>& ids,
                               const std::string& key) const {
        VersionedValue best;  // version 0 == nothing seen yet
        for (int id : ids) {
            VersionedValue v = replicas_[id].get(key);
            if (v.version > best.version) best = v;
        }
        return best;
    }

    // --- coordinator-level quorum ops over a reachable "view" (for CAP) -------

    // The coordinator can reach the replicas in `view`. A write needs W acks; if
    // the view is smaller than W the coordinator cannot assemble a quorum and the
    // write FAILS without committing (returns false). Otherwise it applies to all
    // reachable replicas and succeeds.
    bool quorum_write(const std::vector<int>& view, int W,
                      const std::string& key, const std::string& value) {
        if (static_cast<int>(view.size()) < W) return false;  // not enough acks
        write_subset(view, key, value);
        return true;
    }

    // A read needs R responses; if the view is smaller than R it FAILS
    // (nullopt). Otherwise it reconciles the reachable replicas by highest
    // version and returns the value ("" means "no write yet").
    std::optional<std::string> quorum_read(const std::vector<int>& view, int R,
                                           const std::string& key) const {
        if (static_cast<int>(view.size()) < R) return std::nullopt;  // no quorum
        return read_subset(view, key).value;
    }

private:
    std::vector<Replica> replicas_;
    long clock_ = 0;  // coordinator's monotonic version source
};

// The single inequality the whole lesson rests on. Exposed as a function because
// the exercise asks the learner to reimplement exactly this.
bool quorum_overlaps(int N, int R, int W) { return R + W > N; }


// --- Demo 1: the quorum rule R + W > N, failure then fix ----------------------
// We seed all replicas with "100" (version 1), then push an update that has only
// reached SOME replicas, and read from a subset -- once with a too-weak config
// (stale read) and once with a proper quorum (fresh read via overlap).
void demo_quorum_rule() {
    std::cout << "Demo 1: the quorum rule R + W > N (N = 3)\n";
    std::cout << "  quorum_overlaps(3, R=1, W=1) = " << std::boolalpha
              << quorum_overlaps(3, 1, 1) << "  (too weak)\n";
    std::cout << "  quorum_overlaps(3, R=2, W=2) = "
              << quorum_overlaps(3, 2, 2) << "  (majority quorum)\n";

    // FAILURE: R = W = 1, so R + W = 2, which is NOT > 3. No overlap guaranteed.
    {
        Cluster c(3);
        c.write_subset({0, 1, 2}, "acct", "100");  // v1 everywhere
        c.write_subset({0}, "acct", "200");        // v2 reached only replica 0
        VersionedValue r = c.read_subset({2}, "acct");  // read replica 2 only
        std::cout << "  R=1,W=1: wrote 200 to {0}, read {2} -> \"" << r.value
                  << "\" (STALE: read set missed the write; 2+1 is not > 3)\n";
    }

    // FIX: R = W = 2, so R + W = 4 > 3. Any 2-of-3 read set intersects any 2-of-3
    // write set. Here the read set {1,2} includes replica 2, which is STALE, but
    // it also includes replica 1, which carries the fresh write -- reconciliation
    // by highest version returns the fresh value.
    {
        Cluster c(3);
        c.write_subset({0, 1, 2}, "acct", "100");  // v1 everywhere
        c.write_subset({0, 1}, "acct", "200");     // v2 on replicas 0 and 1
        VersionedValue r = c.read_subset({1, 2}, "acct");  // 1 is fresh, 2 is stale
        std::cout << "  R=2,W=2: wrote 200 to {0,1}, read {1,2} -> \"" << r.value
                  << "\" (FRESH: sets overlap at replica 1; 2+2 > 3)\n";
    }
}


// --- Demo 2: consistency models -- linearizable > sequential > eventual -------
// We demonstrate the eventual-consistency anomaly concretely (a stale read while
// replication is still in flight), then show the quorum read that avoids it, then
// name each model with one anomaly it permits.
void demo_consistency_models() {
    std::cout << "Demo 2: consistency models and their anomalies\n";

    Cluster c(3);
    c.write_subset({0, 1, 2}, "px", "100");  // everyone agrees at first

    // EVENTUAL: an async write reaches only replica 0; a client reading replica 1
    // sees the OLD value. Replicas disagree -- the eventual-consistency anomaly.
    c.write_subset({0}, "px", "101");
    VersionedValue stale = c.read_subset({1}, "px");
    std::cout << "  eventual: wrote 101 to {0}; read {1} -> \"" << stale.value
              << "\" (ANOMALY: stale read, replicas disagree until they converge)\n";

    // Convergence: anti-entropy replicates the write everywhere; now reads agree.
    c.write_subset({1, 2}, "px", "101");
    VersionedValue conv = c.read_subset({1}, "px");
    std::cout << "  eventual: after convergence, read {1} -> \"" << conv.value
              << "\" (replicas have converged)\n";

    // STRONG / linearizable via majority quorum: a quorum read is guaranteed to
    // observe the latest committed write, so this anomaly cannot occur.
    Cluster q(3);
    q.quorum_write({0, 1, 2}, /*W=*/2, "px", "100");
    q.quorum_write({0, 1}, /*W=*/2, "px", "101");     // committed on a quorum
    auto lin = q.quorum_read({1, 2}, /*R=*/2, "px");   // overlaps the write quorum
    std::cout << "  linearizable (R=W=2): quorum read -> \"" << lin.value_or("?")
              << "\" (always the latest committed write)\n";

    std::cout << "  ranking (strong -> weak), one anomaly each:\n"
              << "    linearizable: reads see the latest completed write in real\n"
              << "      time -- the anomaly it forbids is a stale read.\n"
              << "    sequential:   all clients agree on ONE operation order, but\n"
              << "      not real time -- anomaly: your read can miss a write that\n"
              << "      already finished on the wall clock (no recency guarantee).\n"
              << "    eventual:     replicas only converge once writes stop --\n"
              << "      anomaly: two replicas return different values (shown above).\n";
}


// --- Demo 3: CAP -- a network partition, minority fails, majority succeeds -----
// N = 5, majority quorum R = W = 3 (R + W = 6 > 5). A partition splits the cluster
// into a majority side {0,1,2} and a minority side {3,4}. Each coordinator can
// only reach its own side. We show the minority CANNOT serve requests (it
// sacrifices Availability to preserve Consistency) while the majority proceeds.
void demo_cap_partition() {
    std::cout << "Demo 3: CAP -- partition forces a choice (N=5, R=W=3)\n";
    Cluster c(5);
    c.quorum_write({0, 1, 2, 3, 4}, 3, "order", "100");  // healthy: agreed baseline

    const std::vector<int> majority = {0, 1, 2};
    const std::vector<int> minority = {3, 4};

    // Minority side: only 2 reachable replicas, needs 3 -> both ops FAIL.
    bool min_w = c.quorum_write(minority, 3, "order", "999");
    auto min_r = c.quorum_read(minority, 3, "order");
    std::cout << "  minority {3,4}: write ok? " << std::boolalpha << min_w
              << ", read = " << (min_r ? "\"" + *min_r + "\"" : std::string("<no quorum>"))
              << "  (CP: sacrifices Availability -- refuses rather than split-brain)\n";

    // Majority side: 3 reachable replicas, meets the quorum -> both ops SUCCEED.
    bool maj_w = c.quorum_write(majority, 3, "order", "200");
    auto maj_r = c.quorum_read(majority, 3, "order");
    std::cout << "  majority {0,1,2}: write ok? " << maj_w
              << ", read = " << (maj_r ? "\"" + *maj_r + "\"" : std::string("<no quorum>"))
              << "  (still Consistent AND Available)\n";

    // Because only one side can ever hold a majority, the two sides cannot both
    // commit -- that is why a majority quorum prevents split-brain. Minimum nodes
    // to tolerate one failure = 3 (a majority of 2 survives losing one).

    // Heal the partition: the coordinator reaches everyone again and reconciles.
    // The minority's rejected write "999" never happened; the cluster converges
    // on the majority's "200".
    c.write_subset({3, 4}, "order", "200");  // read-repair the reunited replicas
    auto healed = c.quorum_read({0, 1, 2, 3, 4}, 3, "order");
    std::cout << "  healed: cluster read -> \"" << healed.value_or("?")
              << "\" (minority's 999 was never committed; no split-brain)\n";
}


// --- Demo 4: delivery semantics + idempotency, failure then fix ----------------
// A "deposit 100" message is delivered twice (an at-least-once retry). A
// non-idempotent handler double-counts; an idempotent handler that de-dupes on a
// request id applies the effect exactly once. This is how at-least-once delivery
// yields exactly-once EFFECT.
void demo_delivery_and_idempotency() {
    std::cout << "Demo 4: delivery semantics and idempotency\n";

    // FAILURE: non-idempotent handler. at-least-once retry => the deposit lands
    // twice and the balance is wrong.
    {
        long balance = 0;
        auto deposit = [&](long amount) { balance += amount; };  // NOT idempotent
        deposit(100);  // original delivery
        deposit(100);  // retry after a lost ack -- duplicate delivery
        std::cout << "  at-least-once + non-idempotent: balance = " << balance
                  << " (WRONG: duplicate counted twice)\n";
    }

    // FIX: idempotent handler keyed by request id. A duplicate delivery of the
    // same request id is ignored, so the effect happens exactly once.
    {
        long balance = 0;
        std::unordered_set<std::string> applied;  // request ids we have processed
        auto deposit = [&](const std::string& req_id, long amount) {
            if (!applied.insert(req_id).second) return;  // already applied -> skip
            balance += amount;
        };
        deposit("dep-1", 100);  // original delivery
        deposit("dep-1", 100);  // duplicate -- de-duped, no effect
        std::cout << "  at-least-once + idempotent (dedup): balance = " << balance
                  << " (CORRECT: exactly-once effect from at-least-once delivery)\n";
    }

    std::cout << "  semantics: at-most-once = may LOSE (no retry);\n"
              << "             at-least-once = may DUPLICATE (retry until acked);\n"
              << "             exactly-once DELIVERY is impossible end-to-end, but\n"
              << "             at-least-once + idempotency = exactly-once EFFECT.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 46: CAP, Quorums, and Consistency Models\n";
    std::cout << std::string(72, '=') << "\n";
    std::cout << "(in-process simulation: replicas are objects, the 'network' is\n"
              << " which replica ids the coordinator is allowed to reach)\n\n";

    curriculum::demo_quorum_rule();
    std::cout << '\n';
    curriculum::demo_consistency_models();
    std::cout << '\n';
    curriculum::demo_cap_partition();
    std::cout << '\n';
    curriculum::demo_delivery_and_idempotency();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Quorum rule: with N replicas, R + W > N forces the read set and\n"
        "     write set to overlap, so a quorum read observes the latest write.\n"
        "     R + W <= N permits stale reads (Demo 1).\n"
        "  2. Reconcile a read by highest version (last-write-wins); overlap plus\n"
        "     versioning turns 'we queried a stale replica too' into a fresh read.\n"
        "  3. Consistency models: linearizable (latest, real-time) > sequential\n"
        "     (one agreed order, no recency) > eventual (converges, stale reads).\n"
        "  4. CAP: under a partition you cannot keep both Consistency and\n"
        "     Availability. A majority quorum lets only one side commit, which\n"
        "     prevents split-brain; the minority sacrifices Availability (CP).\n"
        "     Trading systems pick CP -- reject rather than serve stale/conflicting.\n"
        "  5. Minimum 3 nodes to tolerate one failure (majority of 2 survives).\n"
        "  6. Delivery: at-most-once may lose, at-least-once may duplicate;\n"
        "     exactly-once delivery is impossible end-to-end. Idempotency (dedup\n"
        "     on a request id) makes at-least-once retries safe = exactly-once\n"
        "     effect.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Gilbert & Lynch (PDF) — the formal proof of Brewer's CAP conjecture:
//   consistency, availability, partition-tolerance — you get two —
//   https://groups.csail.mit.edu/tds/papers/Gilbert/Brewer2.pdf
// - Jepsen — "Consistency Models" — a navigable map from linearizable down to
//   eventual, with the guarantee each level gives —
//   https://jepsen.io/consistency
// - Amazon Dynamo, SOSP 2007 (PDF) — quorums (R + W > N), sloppy quorums, and
//   last-write-wins reconciliation in practice —
//   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
// - "Designing Data-Intensive Applications" (Kleppmann), Ch. 5 (Replication)
//   and Ch. 9 (Consistency and Consensus) — book, no URL.
// =============================================================================

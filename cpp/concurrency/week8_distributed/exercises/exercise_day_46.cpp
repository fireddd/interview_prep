#include <cassert>
#include <cstdio>
#include <map>
#include <optional>
#include <string>
#include <vector>

/*
Exercise - Day 46: CAP, Quorums, and Consistency Models
=======================================================

This is an in-process SIMULATION of a replicated key/value store. Replicas are
plain objects; the "network" is just which replica ids the coordinator is allowed
to reach. No sockets, no threads -- the algorithm is what matters.

Your job: implement the three TODO stubs so the assertions in tests() pass. The
file will FAIL an assertion until every stub is correct. Do not peek at
solutions/solution_day_46.cpp until you have tried.

What you must implement:
    1. quorum_overlaps(N, R, W)          -- the R + W > N rule.
    2. QuorumStore::put(view, W, k, v)   -- write quorum: need W acks or fail.
    3. QuorumStore::get(view, R, k)      -- read quorum: need R responses, then
                                            reconcile by highest version.

Quiz (answer before you code):
Q1: State the CAP theorem, and under a partition which of C/A do trading systems
    give up, and why?
A1: You cannot simultaneously guarantee Consistency (every read sees the latest
    write) and Availability (every request gets a non-error response) while the
    network is Partitioned; you must drop one. Trading/financial systems give up
    Availability (they are "CP"): they would rather reject a request than serve a
    stale price or let two partitions accept conflicting orders (split-brain).

Q2: You have N replicas. What is the exact rule that guarantees a read sees the
    latest write, and why does it work? What is the minimum N to tolerate one
    node failure, and the matching majority quorum?
A2: R + W > N. By pigeonhole, any W-replica write set and any R-replica read set
    must then share at least one replica, so the read observes at least one copy
    of the newest write (reconciled by highest version). Minimum N = 3; a majority
    quorum is 2, so losing one node still leaves a reachable quorum.

Q3: Rank linearizability, sequential consistency, and eventual consistency, and
    give one anomaly each weaker-than-strongest model permits.
A3: linearizable (strongest: reads see the latest completed write in real time)
    > sequential (all clients agree on one operation order, but not real time --
    anomaly: a read can miss a write that already completed on the wall clock)
    > eventual (replicas only converge once writes stop -- anomaly: two replicas
    return different values for the same key).

Q4: What are at-most-once / at-least-once / exactly-once semantics, which is
    achievable end-to-end, and what makes at-least-once safe?
A4: at-most-once may lose a message (no retry); at-least-once may duplicate it
    (retry until acked); exactly-once DELIVERY is impossible end-to-end. You get
    exactly-once EFFECT by making the handler idempotent -- applying it twice
    equals once (e.g. dedup on a request id) -- which is what makes at-least-once
    retries safe.
*/


namespace curriculum {

// A value stamped with the version that wrote it. version == 0 means "absent".
struct VersionedValue {
    long version = 0;
    std::string value;
};

// One replica -- fully provided. INVARIANT: a key only moves forward in version.
class Replica {
public:
    void apply(const std::string& key, const VersionedValue& v) {
        auto it = store_.find(key);
        if (it == store_.end() || v.version > it->second.version) store_[key] = v;
    }
    VersionedValue get(const std::string& key) const {
        auto it = store_.find(key);
        return it == store_.end() ? VersionedValue{} : it->second;
    }
private:
    std::map<std::string, VersionedValue> store_;
};

// TODO(you): return true iff a W-write and an R-read over N replicas are
// guaranteed to overlap. (Hint: it is a one-line inequality.)
inline bool quorum_overlaps(int N, int R, int W) {
    (void)N; (void)R; (void)W;
    return true;  // WRONG sentinel: replace with the real rule so tests pass.
}

// A cluster of N replicas plus the coordinator's monotonic version source.
class QuorumStore {
public:
    explicit QuorumStore(int n) {
        replicas_.resize(static_cast<std::size_t>(n));
    }
    int size() const { return static_cast<int>(replicas_.size()); }

    // put: the coordinator can reach the replica ids in `view`. A write needs W
    // acks. If it cannot get them it must FAIL without committing.
    //
    // TODO(you):
    //   - if fewer than W replicas are reachable (view.size() < W), return false
    //     WITHOUT writing anything;
    //   - otherwise: stamp a fresh version (++clock_), apply {version, value} to
    //     every replica id in `view`, and return true.
    bool put(const std::vector<int>& view, int W,
             const std::string& key, const std::string& value) {
        (void)view; (void)W; (void)key; (void)value;
        return true;  // WRONG sentinel: implement the write-quorum logic.
    }

    // get: a read needs R responses. If fewer than R replicas are reachable it
    // must FAIL (return std::nullopt). Otherwise reconcile the reachable replicas
    // by HIGHEST version (last-write-wins) and return that value.
    //
    // TODO(you):
    //   - if view.size() < R, return std::nullopt;
    //   - otherwise: among the replicas in `view`, find the one with the highest
    //     version for `key` and return its value (return "" if none has the key).
    std::optional<std::string> get(const std::vector<int>& view, int R,
                                   const std::string& key) const {
        (void)view; (void)R; (void)key;
        return std::nullopt;  // WRONG sentinel: implement the read-quorum logic.
    }

private:
    std::vector<Replica> replicas_;
    [[maybe_unused]] long clock_ = 0;  // you will use this in put() (++clock_)
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // --- 1. the quorum-overlap rule R + W > N ---------------------------------
    assert(quorum_overlaps(3, 2, 2) == true);   // 4 > 3
    assert(quorum_overlaps(3, 1, 1) == false);  // 2 !> 3
    assert(quorum_overlaps(5, 3, 3) == true);   // 6 > 5
    assert(quorum_overlaps(5, 2, 2) == false);  // 4 !> 5
    assert(quorum_overlaps(3, 3, 1) == true);   // 4 > 3 (edge: W=1)

    // --- 2. a proper quorum returns the FRESH value via overlap ----------------
    {
        QuorumStore s(3);
        assert(s.put({0, 1, 2}, 2, "acct", "100"));  // baseline everywhere
        assert(s.put({0, 1}, 2, "acct", "200"));      // update on a 2-quorum
        // read set {1,2} overlaps write set {0,1} at replica 1; replica 2 is stale
        auto r = s.get({1, 2}, 2, "acct");
        assert(r.has_value());
        assert(*r == "200");
    }

    // --- 3. a too-weak config (R+W<=N) can read STALE --------------------------
    {
        QuorumStore s(3);
        assert(s.put({0, 1, 2}, 1, "k", "100"));  // baseline
        assert(s.put({0}, 1, "k", "200"));         // update reached only replica 0
        auto r = s.get({2}, 1, "k");               // read replica 2 only
        assert(r.has_value());
        assert(*r == "100");                       // stale: missed the write
    }

    // --- 4. CAP: minority partition FAILS, majority SUCCEEDS -------------------
    {
        QuorumStore s(5);
        assert(s.put({0, 1, 2, 3, 4}, 3, "order", "100"));  // healthy baseline

        // minority side {3,4}: only 2 reachable, needs W=3 / R=3 -> both fail
        assert(s.put({3, 4}, 3, "order", "999") == false);
        assert(s.get({3, 4}, 3, "order") == std::nullopt);

        // majority side {0,1,2}: 3 reachable -> both succeed
        assert(s.put({0, 1, 2}, 3, "order", "200") == true);
        auto r = s.get({0, 1, 2}, 3, "order");
        assert(r.has_value());
        assert(*r == "200");  // minority's "999" was never committed
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

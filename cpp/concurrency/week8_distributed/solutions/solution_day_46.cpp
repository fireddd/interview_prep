#include <cassert>
#include <cstdio>
#include <map>
#include <optional>
#include <string>
#include <vector>

/*
Solution - Day 46: CAP, Quorums, and Consistency Models
=======================================================

Reference implementation of exercises/exercise_day_46.cpp. Same in-process
simulation (replicas are objects; the "network" is which replica ids the
coordinator may reach), same tests(), all stubs filled in. Compiles and runs
independently and prints "All tests passed."

The three ideas made concrete:
    quorum_overlaps(N,R,W)  ->  R + W > N (pigeonhole overlap guarantee).
    QuorumStore::put        ->  write quorum: need W acks or fail without writing.
    QuorumStore::get        ->  read quorum: need R responses, reconcile by the
                                highest version (last-write-wins).
*/


namespace curriculum {

struct VersionedValue {
    long version = 0;   // 0 == absent
    std::string value;
};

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

// The rule the whole lesson rests on: a W-write set and an R-read set over N
// replicas are guaranteed to share a replica iff R + W > N.
inline bool quorum_overlaps(int N, int R, int W) { return R + W > N; }

class QuorumStore {
public:
    explicit QuorumStore(int n) {
        replicas_.resize(static_cast<std::size_t>(n));
    }
    int size() const { return static_cast<int>(replicas_.size()); }

    // Write quorum: need W acks. Fewer reachable than W => cannot commit.
    bool put(const std::vector<int>& view, int W,
             const std::string& key, const std::string& value) {
        if (static_cast<int>(view.size()) < W) return false;  // no write quorum
        long version = ++clock_;                              // fresh version
        for (int id : view) {
            replicas_[static_cast<std::size_t>(id)].apply(key, {version, value});
        }
        return true;
    }

    // Read quorum: need R responses, then reconcile by highest version.
    std::optional<std::string> get(const std::vector<int>& view, int R,
                                   const std::string& key) const {
        if (static_cast<int>(view.size()) < R) return std::nullopt;  // no read quorum
        VersionedValue best;  // version 0 == nothing seen
        for (int id : view) {
            VersionedValue v = replicas_[static_cast<std::size_t>(id)].get(key);
            if (v.version > best.version) best = v;  // last-write-wins
        }
        return best.value;  // "" if no replica in the read set has the key
    }

private:
    std::vector<Replica> replicas_;
    long clock_ = 0;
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
        auto r = s.get({1, 2}, 2, "acct");            // {1,2} overlaps {0,1} at 1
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

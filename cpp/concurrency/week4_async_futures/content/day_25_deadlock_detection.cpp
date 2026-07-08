#include <algorithm>
#include <iostream>
#include <map>
#include <optional>
#include <string>
#include <vector>

/*
Day 25: Deadlock Detection with a Wait-For Graph
================================================

A *deadlock* is a set of transactions each blocked forever, waiting on a lock
held by another member of the set. The textbook picture: transaction T1 holds
lock A and wants lock B; T2 holds lock B and wants lock A. Neither can proceed,
neither will release, and no amount of waiting helps. A database or lock manager
that just let them wait would hang. So real systems either *prevent* deadlock up
front or *detect* it after the fact and break it. This lesson builds the
detection machinery: a graph and a cycle search.

The key abstraction is the *wait-for graph*. It has one node per transaction and
a directed edge T -> U meaning "T is blocked waiting for a lock currently held by
U." Build that graph from the live lock table and the theorem is exact: the
system is deadlocked if and only if the wait-for graph contains a directed cycle.
T1 -> T2 -> T1 is the two-party case; T1 -> T2 -> T3 -> T1 is a three-party cycle;
a chain with no cycle (T1 -> T2 -> T3, T3 waiting on nobody) is *not* a deadlock,
because T3 can finish, release, and unblock the chain. Detecting deadlock is
therefore exactly the classic algorithm you already know from graph problems:
find a cycle in a directed graph with a depth-first search that colors nodes
white (unseen), gray (on the current DFS stack), and black (fully explored). A
back edge into a gray node closes a cycle; the gray stack lets you print it.

Once a cycle is found the system must break it by choosing a *victim* -- one
transaction in the cycle to abort and roll back, releasing its locks so the
others proceed. Victim selection is a policy: abort the youngest transaction (it
has done the least work), or the one holding the fewest locks, or the one that
has made the least progress. The victim is later restarted. This is *deadlock
detection*: let conflicts happen, run the cycle check periodically or whenever a
request blocks, and abort a victim when a cycle appears.

Contrast that with *deadlock prevention*, which structures locking so a cycle can
never form. The most common scheme is a global *lock ordering* (a lock hierarchy):
number every lock and require that a transaction acquire locks in increasing order
only. Then an edge in the wait-for graph always points from a lower-numbered held
lock to a higher-numbered requested one, so a cycle -- which would need an edge
going back down -- is impossible by construction. `std::scoped_lock` uses a
deadlock-avoidance handshake for exactly this reason. Prevention costs you
flexibility (you must know the order up front); detection costs you the rollback
of aborted victims. HFT and low-latency systems usually prefer prevention via a
strict lock hierarchy because an unbounded rollback is a latency spike you cannot
afford; large databases lean on detection because their access patterns are not
known in advance.

What you will be able to do after this lesson:
    - Represent a wait-for graph and build it from a lock manager's state.
    - Detect a deadlock as a directed cycle with a white/gray/black DFS, and
      reconstruct the actual cycle for logging.
    - Choose and name a victim transaction to abort to break the deadlock.
    - Explain when to prefer runtime detection versus prevention by lock ordering.

Interview checkpoints:
    - "Define a wait-for graph. State the exact condition for deadlock on it."
    - "How do you detect a cycle in a directed graph, and how do you recover the
      cycle itself, not just a yes/no?"
    - "A chain T1->T2->T3 is not a deadlock but a cycle is -- why?"
    - "Contrast deadlock detection with prevention by a lock hierarchy. When does
      an HFT system pick which?"
    - "You found a cycle. Which transaction do you abort, and why that one?"
*/


namespace curriculum {

// ============================================================================
// Wait-for graph: nodes are transaction ids, edge T -> U means "T waits for a
// lock held by U". Stored as an adjacency list.
// ============================================================================
using WaitForGraph = std::map<int, std::vector<int>>;

// Depth-first cycle finder using the classic 3-color scheme. Returns the cycle
// as a path [v, ..., u, v] (first == last) if one exists, else an empty vector.
class CycleFinder {
public:
    explicit CycleFinder(const WaitForGraph& g) : g_(g) {
        // Register every node that appears as a source or a target.
        for (const auto& [u, outs] : g_) {
            color_.try_emplace(u, White);
            for (int v : outs) color_.try_emplace(v, White);
        }
    }

    std::vector<int> find_cycle() {
        for (auto& [node, c] : color_)
            if (c == White && dfs(node)) return cycle_;
        return {};
    }

private:
    enum Color { White, Gray, Black };

    bool dfs(int u) {
        color_[u] = Gray;                 // u is now on the DFS stack
        auto it = g_.find(u);
        if (it != g_.end()) {
            for (int v : it->second) {
                if (color_[v] == Gray) {  // back edge -> cycle found
                    reconstruct(u, v);
                    return true;
                }
                if (color_[v] == White) {
                    parent_[v] = u;
                    if (dfs(v)) return true;
                }
            }
        }
        color_[u] = Black;                // u fully explored, off the stack
        return false;
    }

    // We found a back edge u -> v with v still gray (an ancestor of u on the
    // stack). Walk parents from u up to v to recover the cycle.
    void reconstruct(int u, int v) {
        cycle_.clear();
        cycle_.push_back(v);
        for (int x = u; x != v; x = parent_[x]) cycle_.push_back(x);
        cycle_.push_back(v);
        std::reverse(cycle_.begin(), cycle_.end());
    }

    const WaitForGraph& g_;
    std::map<int, Color> color_;
    std::map<int, int> parent_;
    std::vector<int> cycle_;
};

// Convenience wrappers.
bool has_cycle(const WaitForGraph& g) {
    return !CycleFinder(g).find_cycle().empty();
}
std::vector<int> find_cycle(const WaitForGraph& g) {
    return CycleFinder(g).find_cycle();
}

// Pick a victim to abort from a detected cycle. Policy here: abort the
// youngest transaction, approximated by the highest id (ids are assigned in
// creation order). Real systems weigh work done / locks held / restart count.
int choose_victim(const std::vector<int>& cycle) {
    // cycle is [v, ..., v]; ignore the duplicated closing node.
    int victim = cycle.front();
    for (std::size_t i = 0; i + 1 < cycle.size(); ++i)
        victim = std::max(victim, cycle[i]);
    return victim;
}

// ============================================================================
// A small lock manager. Resources can be held shared (many readers) or
// exclusive (one writer). When a request cannot be granted, the requester
// blocks and we add wait-for edges to every conflicting current holder. This is
// exactly the instrumentation a real lock acquire would perform.
// ============================================================================
enum class Mode { Shared, Exclusive };

class LockManager {
public:
    // Try to grant (txn, resource, mode). If it conflicts, record the wait-for
    // edges instead. Returns true if granted, false if the txn must block.
    bool request(int txn, const std::string& resource, Mode mode) {
        auto& st = table_[resource];
        if (compatible(st, mode)) {
            st.holders.push_back(txn);
            st.mode = mode;               // shared stays shared; exclusive locks it
            std::cout << "  T" << txn << " ACQUIRES " << resource
                      << (mode == Mode::Exclusive ? " (X)\n" : " (S)\n");
            return true;
        }
        // Blocked: T waits for every current holder it conflicts with.
        std::cout << "  T" << txn << " BLOCKS on " << resource << ", waits for {";
        bool first = true;
        for (int holder : st.holders) {
            if (holder == txn) continue;  // ignore self (lock upgrade edge case)
            graph_[txn].push_back(holder);
            std::cout << (first ? "" : ",") << "T" << holder;
            first = false;
        }
        std::cout << "}\n";
        return false;
    }

    const WaitForGraph& graph() const { return graph_; }

    // Abort a victim: drop its edges and release the locks it held so waiters
    // can proceed. (We do not re-run grants here; the point is graph repair.)
    void abort(int victim) {
        graph_.erase(victim);
        for (auto& [_, outs] : graph_)
            outs.erase(std::remove(outs.begin(), outs.end(), victim), outs.end());
        for (auto& [_, st] : table_)
            st.holders.erase(
                std::remove(st.holders.begin(), st.holders.end(), victim),
                st.holders.end());
        std::cout << "  ABORT T" << victim << ": released its locks and edges.\n";
    }

private:
    struct ResourceState {
        Mode mode = Mode::Shared;
        std::vector<int> holders;
    };

    static bool compatible(const ResourceState& st, Mode want) {
        if (st.holders.empty()) return true;           // free
        if (st.mode == Mode::Exclusive) return false;  // X blocks everyone
        return want == Mode::Shared;                   // S grants alongside S only
    }

    std::map<std::string, ResourceState> table_;
    WaitForGraph graph_;
};

// ------------------------------- demos --------------------------------------

static void print_graph(const WaitForGraph& g) {
    for (const auto& [u, outs] : g) {
        std::cout << "    T" << u << " -> {";
        for (std::size_t i = 0; i < outs.size(); ++i)
            std::cout << (i ? "," : "") << "T" << outs[i];
        std::cout << "}\n";
    }
}

void demo_acyclic_is_safe() {
    std::cout << "Demo 1: a wait-for graph with NO cycle is not a deadlock\n";
    // T0 waits for T1 and T2; both eventually wait for T3; T3 waits for nobody.
    // T3 can finish, release, and unblock the whole chain.
    WaitForGraph g = {{0, {1, 2}}, {1, {3}}, {2, {3}}, {3, {}}};
    print_graph(g);
    auto cyc = find_cycle(g);
    std::cout << "  find_cycle -> " << (cyc.empty() ? "no cycle: SAFE\n"
                                                    : "cycle found?!\n");
    std::cout << "  T3 holds locks but waits for no one, so the chain drains.\n";
}

void demo_cyclic_is_deadlock() {
    std::cout << "Demo 2: a directed cycle IS a deadlock; recover and name it\n";
    // T0 -> T1 -> T2 -> T0 : a three-party deadlock.
    WaitForGraph g = {{0, {1}}, {1, {2}}, {2, {0}}};
    print_graph(g);
    auto cyc = find_cycle(g);
    std::cout << "  cycle: ";
    for (std::size_t i = 0; i < cyc.size(); ++i)
        std::cout << "T" << cyc[i] << (i + 1 < cyc.size() ? " -> " : "");
    std::cout << "\n  DEADLOCK detected. victim to abort = T"
              << choose_victim(cyc) << " (youngest, highest id)\n";
}

void demo_lock_manager_builds_the_graph() {
    std::cout << "Demo 3: a lock manager builds the graph, then we detect + break\n";
    LockManager lm;
    // Classic AB-BA deadlock across two exclusive resources.
    lm.request(1, "A", Mode::Exclusive);   // T1 holds A
    lm.request(2, "B", Mode::Exclusive);   // T2 holds B
    lm.request(1, "B", Mode::Exclusive);   // T1 wants B (held by T2) -> edge 1->2
    lm.request(2, "A", Mode::Exclusive);   // T2 wants A (held by T1) -> edge 2->1

    std::cout << "  wait-for graph now:\n";
    print_graph(lm.graph());

    auto cyc = find_cycle(lm.graph());
    if (!cyc.empty()) {
        std::cout << "  cycle: ";
        for (std::size_t i = 0; i < cyc.size(); ++i)
            std::cout << "T" << cyc[i] << (i + 1 < cyc.size() ? " -> " : "\n");
        int victim = choose_victim(cyc);
        std::cout << "  DEADLOCK. Chosen victim = T" << victim << "\n";
        lm.abort(victim);
        std::cout << "  after abort, has_cycle = " << std::boolalpha
                  << has_cycle(lm.graph()) << " -> resolved\n";
    }
}

void demo_prevention_by_ordering() {
    std::cout << "Demo 4: prevention -- a global lock order makes cycles impossible\n";
    // Assign a rank to each lock and ALWAYS acquire low-rank before high-rank.
    // If every transaction obeys this, a wait-for edge only ever points from a
    // lower-ranked held lock toward a higher-ranked requested one, so no back
    // edge (and hence no cycle) can exist. We check that claim on two txns that
    // both grab A(rank 0) then B(rank 1) in order.
    LockManager lm;
    lm.request(1, "A", Mode::Exclusive);   // T1: A first
    lm.request(1, "B", Mode::Exclusive);   // T1: then B  (still holds both)
    // T2 obeys the same order; it will block on A (held by T1) but there is no
    // reverse edge, so the graph stays acyclic.
    lm.request(2, "A", Mode::Exclusive);   // T2 blocks on A -> edge 2->1 only
    std::cout << "  graph under strict ordering:\n";
    print_graph(lm.graph());
    std::cout << "  has_cycle = " << std::boolalpha << has_cycle(lm.graph())
              << " -> ordering prevented the AB-BA cycle entirely.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 25: Deadlock Detection with a Wait-For Graph\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_acyclic_is_safe();
    std::cout << '\n';
    curriculum::demo_cyclic_is_deadlock();
    std::cout << '\n';
    curriculum::demo_lock_manager_builds_the_graph();
    std::cout << '\n';
    curriculum::demo_prevention_by_ordering();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Wait-for graph: node per transaction, edge T->U means T is blocked\n"
        "     on a lock held by U. Deadlock <=> a directed cycle in this graph.\n"
        "  2. Detect a cycle with a white/gray/black DFS; a back edge into a gray\n"
        "     (on-stack) node closes the cycle, and the gray stack reconstructs it.\n"
        "  3. A chain (T1->T2->T3 with T3 waiting on no one) is NOT a deadlock:\n"
        "     the sink finishes and the chain drains. Only a cycle is fatal.\n"
        "  4. Recovery: pick a victim in the cycle (youngest / least work / fewest\n"
        "     locks), abort and roll it back to release its locks, then restart it.\n"
        "  5. Prevention beats detection when rollback is unaffordable: impose a\n"
        "     global lock order (a hierarchy) so wait-for edges only climb and a\n"
        "     cycle cannot form. scoped_lock exists for this reason. HFT prefers\n"
        "     ordering; big databases lean on detection.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::lock -- lock several mutexes at once with a deadlock-
//   avoidance algorithm, the runtime counterpart to a static lock ordering
//   https://en.cppreference.com/w/cpp/thread/lock
// - cppreference: std::scoped_lock -- the RAII wrapper that acquires multiple
//   mutexes deadlock-free; the "prevent" answer to this lesson's "detect"
//   https://en.cppreference.com/w/cpp/thread/scoped_lock
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.3 (3.2.4-3.2.6)
//   -- deadlock, consistent lock ordering, and the hierarchical_mutex idiom.
// =============================================================================

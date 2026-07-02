#include <algorithm>
#include <cassert>
#include <cstdio>
#include <map>
#include <vector>

/*
Exercise -- Day 25: Deadlock Detection with a Wait-For Graph
============================================================

A wait-for graph has one node per transaction and a directed edge T -> U meaning
"T is blocked waiting for a lock currently held by U." The system is deadlocked
if and only if this graph contains a directed cycle. Your job is to implement the
cycle detection and victim selection. The TODO(you) stubs return wrong sentinels
so the tests below FAIL until you implement them.

Quiz (answer before you code):
  Q1: State the exact condition, on the wait-for graph, for the system to be
      deadlocked.
  A1: The graph contains at least one directed cycle. No cycle => no deadlock.

  Q2: Why is a chain T0 -> T1 -> T2 (with T2 waiting on nobody) NOT a deadlock,
      even though everyone in it is waiting?
  A2: T2 is a sink: it holds locks but waits for no one, so it can finish and
      release, unblocking T1, then T0. Progress is possible, so no deadlock.

  Q3: In a white/gray/black DFS, which color marks a node that is on the current
      recursion stack, and what does an edge into such a node mean?
  A3: Gray marks on-stack nodes. An edge into a gray node is a back edge and
      closes a directed cycle (the deadlock).

  Q4: You detected a cycle. What must you do to break the deadlock, and name one
      reasonable policy for choosing which transaction to abort.
  A4: Abort (roll back) one transaction in the cycle to release its locks, then
      restart it later. Policies: abort the youngest, or the one holding the
      fewest locks, or the one that has done the least work.

  Q5: How does a global lock ordering (lock hierarchy) PREVENT cycles instead of
      detecting them?
  A5: If every transaction acquires locks in increasing rank order, wait-for
      edges only ever point from lower to higher rank; a cycle would need an
      edge going back down, which the rule forbids. So no cycle can form.
*/


namespace curriculum {

// Node = transaction id. Edge u -> v means "u waits for a lock held by v".
using WaitForGraph = std::map<int, std::vector<int>>;

// TODO(you): return true iff the directed graph contains a cycle.
// Hint: DFS with three colors. White = unseen, Gray = on the current DFS stack,
// Black = fully explored. When you follow an edge u -> v and v is Gray, you have
// found a back edge, i.e. a cycle. Remember to seed the search from every node,
// since the graph may be disconnected, and to register nodes that appear only as
// edge targets (a key may be missing from the map).
bool has_cycle(const WaitForGraph& g) {
    (void)g;
    // TODO(you): implement the DFS.
    return false;   // wrong: claims every graph is acyclic
}

// TODO(you): return an actual cycle as a path [v, ..., u, v] (first == last) if
// one exists, otherwise an empty vector.
// Hint: keep a parent map during the DFS. When edge u -> v hits a Gray v, walk
// parents from u back up to v to reconstruct the cycle, then close it with v.
std::vector<int> find_cycle(const WaitForGraph& g) {
    (void)g;
    // TODO(you): implement cycle reconstruction.
    return {};      // wrong: never reports a cycle
}

// TODO(you): given a cycle path [v, ..., v], return the victim to abort.
// Policy: abort the youngest transaction, approximated by the highest id.
// (Ignore the duplicated closing node when scanning.)
int choose_victim(const std::vector<int>& cycle) {
    (void)cycle;
    // TODO(you): return the max id among the distinct cycle members.
    return -1;      // wrong sentinel
}

}  // namespace curriculum


// ---- Test helpers ----------------------------------------------------------
// Verify a returned path really is a cycle in g: first==last, length >= 2, and
// every consecutive pair is a real edge.
static bool is_valid_cycle(const curriculum::WaitForGraph& g,
                           const std::vector<int>& path) {
    if (path.size() < 2 || path.front() != path.back()) return false;
    for (std::size_t i = 0; i + 1 < path.size(); ++i) {
        auto it = g.find(path[i]);
        if (it == g.end()) return false;
        if (std::find(it->second.begin(), it->second.end(), path[i + 1]) ==
            it->second.end())
            return false;
    }
    return true;
}

static void tests() {
    using namespace curriculum;

    // (a) Acyclic: a diamond that drains to a sink T3.
    WaitForGraph acyclic = {{0, {1, 2}}, {1, {3}}, {2, {3}}, {3, {}}};
    assert(!has_cycle(acyclic));
    assert(find_cycle(acyclic).empty());

    // (b) Self-loop: T5 waits on itself (a degenerate deadlock).
    WaitForGraph self = {{5, {5}}};
    assert(has_cycle(self));
    assert(is_valid_cycle(self, find_cycle(self)));

    // (c) Two-party AB-BA deadlock: T1 <-> T2.
    WaitForGraph two = {{1, {2}}, {2, {1}}};
    assert(has_cycle(two));
    assert(is_valid_cycle(two, find_cycle(two)));

    // (d) Three-party cycle plus an innocent bystander T9 -> T1.
    WaitForGraph three = {{0, {1}}, {1, {2}}, {2, {0}}, {9, {1}}};
    assert(has_cycle(three));
    auto cyc = find_cycle(three);
    assert(is_valid_cycle(three, cyc));
    assert(choose_victim(cyc) == 2);            // highest id among {0,1,2}

    // (e) Long chain, no cycle.
    WaitForGraph chain = {{0, {1}}, {1, {2}}, {2, {3}}, {3, {4}}, {4, {}}};
    assert(!has_cycle(chain));

    // victim selection on an explicit cycle path.
    assert(choose_victim({7, 3, 11, 7}) == 11);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

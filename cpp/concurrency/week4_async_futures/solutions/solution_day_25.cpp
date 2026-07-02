#include <algorithm>
#include <cassert>
#include <cstdio>
#include <map>
#include <vector>

/*
Solution -- Day 25: Deadlock Detection with a Wait-For Graph
============================================================

Reference implementation for exercise_day_25.cpp. Fills in the three TODO(you)
stubs: has_cycle and find_cycle (a white/gray/black DFS with cycle
reconstruction) and choose_victim. Running it prints "All tests passed."
*/


namespace curriculum {

using WaitForGraph = std::map<int, std::vector<int>>;

namespace detail {

// Shared DFS state + logic; find_cycle reconstructs the path, has_cycle just
// asks whether one exists.
class CycleFinder {
public:
    explicit CycleFinder(const WaitForGraph& g) : g_(g) {
        for (const auto& [u, outs] : g_) {
            color_.try_emplace(u, White);
            for (int v : outs) color_.try_emplace(v, White);
        }
    }

    std::vector<int> run() {
        for (auto& [node, c] : color_)
            if (c == White && dfs(node)) return cycle_;
        return {};
    }

private:
    enum Color { White, Gray, Black };

    bool dfs(int u) {
        color_[u] = Gray;
        auto it = g_.find(u);
        if (it != g_.end()) {
            for (int v : it->second) {
                if (color_[v] == Gray) { reconstruct(u, v); return true; }
                if (color_[v] == White) {
                    parent_[v] = u;
                    if (dfs(v)) return true;
                }
            }
        }
        color_[u] = Black;
        return false;
    }

    void reconstruct(int u, int v) {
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

}  // namespace detail

bool has_cycle(const WaitForGraph& g) {
    return !detail::CycleFinder(g).run().empty();
}

std::vector<int> find_cycle(const WaitForGraph& g) {
    return detail::CycleFinder(g).run();
}

int choose_victim(const std::vector<int>& cycle) {
    if (cycle.empty()) return -1;
    int victim = cycle.front();
    for (std::size_t i = 0; i + 1 < cycle.size(); ++i)   // skip closing dup
        victim = std::max(victim, cycle[i]);
    return victim;
}

}  // namespace curriculum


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

    WaitForGraph acyclic = {{0, {1, 2}}, {1, {3}}, {2, {3}}, {3, {}}};
    assert(!has_cycle(acyclic));
    assert(find_cycle(acyclic).empty());

    WaitForGraph self = {{5, {5}}};
    assert(has_cycle(self));
    assert(is_valid_cycle(self, find_cycle(self)));

    WaitForGraph two = {{1, {2}}, {2, {1}}};
    assert(has_cycle(two));
    assert(is_valid_cycle(two, find_cycle(two)));

    WaitForGraph three = {{0, {1}}, {1, {2}}, {2, {0}}, {9, {1}}};
    assert(has_cycle(three));
    auto cyc = find_cycle(three);
    assert(is_valid_cycle(three, cyc));
    assert(choose_victim(cyc) == 2);

    WaitForGraph chain = {{0, {1}}, {1, {2}}, {2, {3}}, {3, {4}}, {4, {}}};
    assert(!has_cycle(chain));

    assert(choose_victim({7, 3, 11, 7}) == 11);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

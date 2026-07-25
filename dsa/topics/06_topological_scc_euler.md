# Topological Sort, SCC, Bridges & Euler Paths

**Sub-patterns to be fluent in:** Kahn's algorithm (in-degree queue) vs DFS
post-order · DP *along* a topological order (longest path on a DAG) ·
two-level / grouped topo sort · Tarjan for bridges and articulation points ·
Kosaraju/Tarjan SCC · functional graphs (each node has exactly one out-edge →
rho shape, cycle detection by coloring) · Hierholzer for Euler paths.

## Topological sort

- [ ] [207. Course Schedule](https://leetcode.com/problems/course-schedule/) — Med — cycle detection; know both Kahn and DFS-colors
- [ ] [210. Course Schedule II](https://leetcode.com/problems/course-schedule-ii/) — Med — produce the order
- [ ] [802. Find Eventual Safe States](https://leetcode.com/problems/find-eventual-safe-states/) — Med — topo on the reverse graph
- [ ] [1136. Parallel Courses](https://leetcode.com/problems/parallel-courses/) — Med 🔒 — level-by-level Kahn
- [ ] [2115. Find All Possible Recipes from Given Supplies](https://leetcode.com/problems/find-all-possible-recipes-from-given-supplies/) — Med — topo over a string-keyed graph
- [ ] [269. Alien Dictionary](https://leetcode.com/problems/alien-dictionary/) — Hard 🔒 — building the graph is the hard part (mind the prefix edge case)
- [ ] [444. Sequence Reconstruction](https://leetcode.com/problems/sequence-reconstruction/) — Med 🔒 — unique topological order ⇔ queue size always 1
- [ ] [1203. Sort Items by Groups Respecting Dependencies](https://leetcode.com/problems/sort-items-by-groups-respecting-dependencies/) — Hard — **two-level topo**: order groups, then items inside each

## DP over a DAG

- [ ] [329. Longest Increasing Path in a Matrix](https://leetcode.com/problems/longest-increasing-path-in-a-matrix/) — Hard — memoized DFS = DP on an implicit DAG
- [ ] [1857. Largest Color Value in a Directed Graph](https://leetcode.com/problems/largest-color-value-in-a-directed-graph/) — Hard — carry a 26-vector along the topo order
- [ ] [2050. Parallel Courses III](https://leetcode.com/problems/parallel-courses-iii/) — Hard — critical-path / longest-path DP
- [ ] [2192. All Ancestors of a Node in a Directed Acyclic Graph](https://leetcode.com/problems/all-ancestors-of-a-node-in-a-directed-acyclic-graph/) — Med — reverse DFS per source

## Bridges, articulation points, SCC

- [ ] [1192. Critical Connections in a Network](https://leetcode.com/problems/critical-connections-in-a-network/) — Hard — **Tarjan bridges**; the one you must be able to write cold
- [ ] [1568. Minimum Number of Days to Disconnect Island](https://leetcode.com/problems/minimum-number-of-days-to-disconnect-island/) — Hard — answer is always ≤ 2; articulation-point intuition
- [ ] [2360. Longest Cycle in a Graph](https://leetcode.com/problems/longest-cycle-in-a-graph/) — Hard — functional graph, timestamp coloring
- [ ] [2127. Maximum Employees to Be Invited to a Meeting](https://leetcode.com/problems/maximum-employees-to-be-invited-to-a-meeting/) — Hard — functional graph: 2-cycles + chains vs long cycles
- [ ] [457. Circular Array Loop](https://leetcode.com/problems/circular-array-loop/) — Med — cycle detection in a functional graph
- [ ] [2876. Count Visited Nodes in a Directed Graph](https://leetcode.com/problems/count-visited-nodes-in-a-directed-graph/) — Hard — rho-shape: cycle length + tail depth

## Euler path / circuit

- [ ] [332. Reconstruct Itinerary](https://leetcode.com/problems/reconstruct-itinerary/) — Hard — **Hierholzer**; post-order append then reverse
- [ ] [753. Cracking the Safe](https://leetcode.com/problems/cracking-the-safe/) — Hard — de Bruijn sequence as an Euler circuit
- [ ] [2097. Valid Arrangement of Pairs](https://leetcode.com/problems/valid-arrangement-of-pairs/) — Hard — Euler path with a start-node degree argument

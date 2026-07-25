# Shortest Paths — Dijkstra, Bellman-Ford, Floyd, 0-1 BFS

**Sub-patterns to be fluent in:** Dijkstra with a lazy heap (skip stale pops) ·
Dijkstra on an implicit/state graph `(cell, extra_state)` · 0-1 BFS with a deque
when weights ∈ {0,1} · Bellman-Ford / SPFA when there's a hop limit or negative
edges · Floyd-Warshall for all-pairs on n ≤ 400 · multi-source BFS · counting
shortest paths (Dijkstra + DP) · bottleneck/minimax paths (see MST file).

## Warm-up — BFS as shortest path

- [ ] [1091. Shortest Path in Binary Matrix](https://leetcode.com/problems/shortest-path-in-binary-matrix/) — Med — plain BFS with 8 directions
- [ ] [542. 01 Matrix](https://leetcode.com/problems/01-matrix/) — Med — multi-source BFS
- [ ] [1129. Shortest Path with Alternating Colors](https://leetcode.com/problems/shortest-path-with-alternating-colors/) — Med — state = `(node, last_color)`
- [ ] [815. Bus Routes](https://leetcode.com/problems/bus-routes/) — Hard — BFS over *routes*, not stops
- [ ] [127. Word Ladder](https://leetcode.com/problems/word-ladder/) — Hard — bidirectional BFS
- [ ] [126. Word Ladder II](https://leetcode.com/problems/word-ladder-ii/) — Hard — BFS layering + DFS reconstruction

## Dijkstra

- [ ] [743. Network Delay Time](https://leetcode.com/problems/network-delay-time/) — Med — the template; write it from scratch until it's automatic
- [ ] [1514. Path with Maximum Probability](https://leetcode.com/problems/path-with-maximum-probability/) — Med — max-product Dijkstra (negate for the heap)
- [ ] [505. The Maze II](https://leetcode.com/problems/the-maze-ii/) — Med 🔒 — rolling-ball edges
- [ ] [499. The Maze III](https://leetcode.com/problems/the-maze-iii/) — Hard 🔒 — tie-break on lexicographic path
- [ ] [1631. Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/) — Med — minimax Dijkstra
- [ ] [778. Swim in Rising Water](https://leetcode.com/problems/swim-in-rising-water/) — Hard — same, harder to see
- [ ] [1786. Number of Restricted Paths From First to Last Node](https://leetcode.com/problems/number-of-restricted-paths-from-first-to-last-node/) — Med — Dijkstra then DP over sorted distances
- [ ] [1976. Number of Ways to Arrive at Destination](https://leetcode.com/problems/number-of-ways-to-arrive-at-destination/) — Med — **counting** shortest paths during relaxation
- [ ] [1928. Minimum Cost to Reach Destination in Time](https://leetcode.com/problems/minimum-cost-to-reach-destination-in-time/) — Hard — 2D state `(node, time)`
- [ ] [2093. Minimum Cost to Reach City With Discounts](https://leetcode.com/problems/minimum-cost-to-reach-city-with-discounts/) — Med 🔒 — state `(node, discounts_left)`
- [ ] [2699. Modify Graph Edge Weights](https://leetcode.com/problems/modify-graph-edge-weights/) — Hard — repeated Dijkstra with adaptive edge assignment
- [ ] [2812. Find the Safest Path in a Grid](https://leetcode.com/problems/find-the-safest-path-in-a-grid/) — Med — multi-source BFS then maximin search

## 0-1 BFS / deque

- [ ] [1368. Minimum Cost to Make at Least One Valid Path in a Grid](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/) — Hard — **the 0-1 BFS archetype**
- [ ] [2290. Minimum Obstacle Removal to Reach Corner](https://leetcode.com/problems/minimum-obstacle-removal-to-reach-corner/) — Hard — same pattern, thinly disguised
- [ ] [1263. Minimum Moves to Move a Box to Their Target Location](https://leetcode.com/problems/minimum-moves-to-move-a-box-to-their-target-location/) — Hard — 0-1 BFS over `(box, player)` state

## Bellman-Ford / hop-limited / negative

- [ ] [787. Cheapest Flights Within K Stops](https://leetcode.com/problems/cheapest-flights-within-k-stops/) — Med — **k+1 relaxation rounds**; the classic "Dijkstra doesn't work here"
- [ ] [1293. Shortest Path in a Grid with Obstacles Elimination](https://leetcode.com/problems/shortest-path-in-a-grid-with-obstacles-elimination/) — Hard — BFS with a budget dimension

> Longest-path-on-a-DAG (2050, 1857) is the negated-weight cousin of these —
> it lives in `06_topological_scc_euler.md`.

## Floyd-Warshall (all-pairs)

- [ ] [1334. Find the City With the Smallest Number of Neighbors at a Threshold Distance](https://leetcode.com/problems/find-the-city-with-the-smallest-number-of-neighbors-at-a-threshold-distance/) — Med — the one Floyd problem everyone gets asked
- [ ] [1462. Course Schedule IV](https://leetcode.com/problems/course-schedule-iv/) — Med — transitive closure = boolean Floyd
- [ ] [2101. Detonate the Maximum Bombs](https://leetcode.com/problems/detonate-the-maximum-bombs/) — Med — build the reachability graph, then DFS from each node
- [ ] [2959. Number of Possible Sets of Closing Branches](https://leetcode.com/problems/number-of-possible-sets-of-closing-branches/) — Hard — enumerate subsets, Floyd on each (bitmask × Floyd)

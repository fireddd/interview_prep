# Union-Find & Minimum Spanning Tree

**Sub-patterns to be fluent in:** DSU with path compression + union by size · DSU
on grids (cell → id) · rollback / offline DSU (sort queries by weight) · reverse
time DSU (process deletions backwards) · Kruskal (sort edges + DSU) · Prim
(heap, or O(V²) on dense/complete graphs) · virtual-node trick · critical vs
pseudo-critical edges (rebuild MST with an edge forced in / banned).

## Warm-up — DSU mechanics

- [ ] [547. Number of Provinces](https://leetcode.com/problems/number-of-provinces/) — Med — the plain DSU/DFS baseline
- [ ] [261. Graph Valid Tree](https://leetcode.com/problems/graph-valid-tree/) — Med 🔒 — n-1 edges + fully connected
- [ ] [684. Redundant Connection](https://leetcode.com/problems/redundant-connection/) — Med — first union that fails = the cycle edge
- [ ] [990. Satisfiability of Equality Equations](https://leetcode.com/problems/satisfiability-of-equality-equations/) — Med — union all `==` first, then check `!=`
- [ ] [1319. Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/) — Med — components-1 vs spare edges
- [ ] [721. Accounts Merge](https://leetcode.com/problems/accounts-merge/) — Med — DSU keyed by string
- [ ] [947. Most Stones Removed with Same Row or Column](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/) — Med — union row-id with col-id
- [ ] [128. Longest Consecutive Sequence](https://leetcode.com/problems/longest-consecutive-sequence/) — Med — do it with DSU even though the hash-set solution is shorter

## Core DSU

- [ ] [685. Redundant Connection II](https://leetcode.com/problems/redundant-connection-ii/) — Hard — directed: two-parent case vs cycle case
- [ ] [839. Similar String Groups](https://leetcode.com/problems/similar-string-groups/) — Hard — O(n²) pair test + DSU
- [ ] [305. Number of Islands II](https://leetcode.com/problems/number-of-islands-ii/) — Hard 🔒 — incremental DSU on a grid
- [ ] [803. Bricks Falling When Hit](https://leetcode.com/problems/bricks-falling-when-hit/) — Hard — reverse time: deletions become unions
- [ ] [924. Minimize Malware Spread](https://leetcode.com/problems/minimize-malware-spread/) — Hard — component sizes + infected counts
- [ ] [2492. Minimum Score of a Path Between Two Cities](https://leetcode.com/problems/minimum-score-of-a-path-between-two-cities/) — Med — min edge in 1's component
- [ ] [1697. Checking Existence of Edge Length Limited Paths](https://leetcode.com/problems/checking-existence-of-edge-length-limited-paths/) — Hard — **offline DSU**: sort edges and queries together
- [ ] [2503. Maximum Number of Points From Grid Queries](https://leetcode.com/problems/maximum-number-of-points-from-grid-queries/) — Hard — offline again, heap or sorted-cell DSU

## MST proper

- [ ] [1584. Min Cost to Connect All Points](https://leetcode.com/problems/min-cost-to-connect-all-points/) — Med — the canonical MST; dense graph → Prim O(V²) beats Kruskal
- [ ] [1135. Connecting Cities With Minimum Cost](https://leetcode.com/problems/connecting-cities-with-minimum-cost/) — Med 🔒 — textbook Kruskal
- [ ] [1168. Optimize Water Distribution in a Village](https://leetcode.com/problems/optimize-water-distribution-in-a-village/) — Hard 🔒 — **virtual node 0** turns "dig a well" into an edge
- [ ] [1489. Find Critical and Pseudo-Critical Edges in Minimum Spanning Tree](https://leetcode.com/problems/find-critical-and-pseudo-critical-edges-in-minimum-spanning-tree/) — Hard — the MST question that actually separates people
- [ ] [1631. Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/) — Med — minimax path = MST/bottleneck; solve it 3 ways (DSU, Dijkstra, binary search + BFS)
- [ ] [778. Swim in Rising Water](https://leetcode.com/problems/swim-in-rising-water/) — Hard — same bottleneck-path idea on a grid
- [ ] [1102. Path With Maximum Minimum Value](https://leetcode.com/problems/path-with-maximum-minimum-value/) — Med 🔒 — maximin variant
- [ ] [1579. Remove Max Number of Edges to Keep Graph Fully Traversable](https://leetcode.com/problems/remove-max-number-of-edges-to-keep-graph-fully-traversable/) — Hard — two parallel DSUs, type-3 edges first

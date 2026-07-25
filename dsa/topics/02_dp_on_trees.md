# DP on Trees

**Sub-patterns to be fluent in:** post-order "return a tuple, keep a global"
(the `124` shape) · include/exclude state per node (`337`) · subtree
aggregate + path-through-node answer · **rerooting** (two passes: down-tree
then up-tree) · tree diameter via two BFS or via DP · greedy-on-tree from the
leaves up (`968`) · recursion → explicit stack when n hits 1e5.

## Warm-up — post-order returns

- [ ] [543. Diameter of Binary Tree](https://leetcode.com/problems/diameter-of-binary-tree/) — Easy — the base shape: return depth, update a global
- [ ] [687. Longest Univalue Path](https://leetcode.com/problems/longest-univalue-path/) — Med — same shape, conditional extend
- [ ] [1372. Longest ZigZag Path in a Binary Tree](https://leetcode.com/problems/longest-zigzag-path-in-a-binary-tree/) — Med — two states per node (came from left / right)
- [ ] [1448. Count Good Nodes in Binary Tree](https://leetcode.com/problems/count-good-nodes-in-binary-tree/) — Med — top-down accumulator instead of bottom-up
- [ ] [1519. Number of Nodes in the Sub-Tree With the Same Label](https://leetcode.com/problems/number-of-nodes-in-the-sub-tree-with-the-same-label/) — Med — merge 26-counters upward

## Core tree DP

- [ ] [337. House Robber III](https://leetcode.com/problems/house-robber-iii/) — Med — the include/exclude template
- [ ] [124. Binary Tree Maximum Path Sum](https://leetcode.com/problems/binary-tree-maximum-path-sum/) — Hard — "best hanging chain" vs "best path through me"
- [ ] [968. Binary Tree Cameras](https://leetcode.com/problems/binary-tree-cameras/) — Hard — 3-state DP (covered / has camera / needs cover)
- [ ] [979. Distribute Coins in Binary Tree](https://leetcode.com/problems/distribute-coins-in-binary-tree/) — Med — flow on edges = |excess|
- [ ] [1443. Minimum Time to Collect All Apples in a Tree](https://leetcode.com/problems/minimum-time-to-collect-all-apples-in-a-tree/) — Med — prune subtrees with no apples
- [ ] [1245. Tree Diameter](https://leetcode.com/problems/tree-diameter/) — Med 🔒 — diameter on a general (non-binary) tree
- [ ] [310. Minimum Height Trees](https://leetcode.com/problems/minimum-height-trees/) — Med — topological leaf-peeling; centroid(s) of a tree
- [ ] [2246. Longest Path With Different Adjacent Characters](https://leetcode.com/problems/longest-path-with-different-adjacent-characters/) — Hard — `124` shape on an n-ary tree, iterative to avoid recursion limits
- [ ] [1273. Delete Tree Nodes](https://leetcode.com/problems/delete-tree-nodes/) — Med 🔒 — subtree sum + count
- [ ] [2378. Choose Edges to Maximize Score in a Tree](https://leetcode.com/problems/choose-edges-to-maximize-score-in-a-tree/) — Med 🔒 — matching on a tree via include/exclude
- [ ] [2467. Most Profitable Path in a Tree](https://leetcode.com/problems/most-profitable-path-in-a-tree/) — Med — path from Bob + timed DFS from Alice
- [ ] [2003. Smallest Missing Genetic Value in Each Subtree](https://leetcode.com/problems/smallest-missing-genetic-value-in-each-subtree/) — Hard — only the path to node 1 matters; incremental mex

## Rerooting (the sub-pattern most people never learn)

- [ ] [834. Sum of Distances in Tree](https://leetcode.com/problems/sum-of-distances-in-tree/) — Hard — **the rerooting archetype**; do this one first and slowly
- [ ] [2581. Count Number of Possible Root Nodes](https://leetcode.com/problems/count-number-of-possible-root-nodes/) — Hard — reroot a "correct guesses" counter
- [ ] [2538. Difference Between Maximum and Minimum Price Sum](https://leetcode.com/problems/difference-between-maximum-and-minimum-price-sum/) — Hard — max weighted path with one endpoint dropped
- [ ] [1617. Count Subtrees With Max Distance Between Cities](https://leetcode.com/problems/count-subtrees-with-max-distance-between-cities/) — Hard — enumerate subsets (n≤15), check connectivity, take diameter
- [ ] [3241. Time Taken to Mark All Nodes](https://leetcode.com/problems/time-taken-to-mark-all-nodes/) — Hard — rerooting with parity-dependent edge weights

> Once 834 clicks, go back to **310** and solve it a second time as a rerooting
> DP instead of leaf-peeling — same answer, completely different machinery.

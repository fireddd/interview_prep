# Binary Lifting & Lowest Common Ancestor

**Sub-patterns to be fluent in:** `up[k][v]` sparse ancestor table (build in
O(n log n), query k-th ancestor in O(log n)) · LCA by lifting both nodes to the
same depth, then descending together · path aggregates carried alongside the
lifting table (max edge, sum, counts) · Euler tour + sparse table (RMQ) as the
alternative LCA · binary lifting on a **functional graph** (jump pointers, not a
tree) · sparse table for static range min/max.

## LCA on binary trees (interview staples)

- [ ] [235. Lowest Common Ancestor of a Binary Search Tree](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-search-tree/) — Med — walk down using the BST property
- [ ] [236. Lowest Common Ancestor of a Binary Tree](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree/) — Med — the recursive post-order classic
- [ ] [1644. Lowest Common Ancestor of a Binary Tree II](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree-ii/) — Med 🔒 — nodes may not exist; must count matches
- [ ] [1650. Lowest Common Ancestor of a Binary Tree III](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree-iii/) — Med 🔒 — parent pointers → the two-pointer "intersection of linked lists" trick
- [ ] [1676. Lowest Common Ancestor of a Binary Tree IV](https://leetcode.com/problems/lowest-common-ancestor-of-a-binary-tree-iv/) — Med 🔒 — LCA of a *set* of nodes
- [ ] [1257. Smallest Common Region](https://leetcode.com/problems/smallest-common-region/) — Med 🔒 — LCA on a general tree given as parent links
- [ ] [2096. Step-By-Step Directions From a Binary Tree Node to Another](https://leetcode.com/problems/step-by-step-directions-from-a-binary-tree-node-to-another/) — Med — find LCA, then the two root-paths
- [ ] [1740. Find Distance in a Binary Tree](https://leetcode.com/problems/find-distance-in-a-binary-tree/) — Med 🔒 — `d(u)+d(v)-2·d(lca)`

## Binary lifting proper

- [ ] [1483. Kth Ancestor of a Tree Node](https://leetcode.com/problems/kth-ancestor-of-a-tree-node/) — Hard — **the archetype**; build the jump table and query by the bits of k
- [ ] [2846. Minimum Edge Weight Equilibrium Queries in a Tree](https://leetcode.com/problems/minimum-edge-weight-equilibrium-queries-in-a-tree/) — Hard — LCA + per-weight counts carried up the lifting table
- [ ] [2836. Maximize Value of Function in a Ball Passing Game](https://leetcode.com/problems/maximize-value-of-function-in-a-ball-passing-game/) — Hard — binary lifting on a **functional graph**, carrying a sum
- [ ] [1697. Checking Existence of Edge Length Limited Paths](https://leetcode.com/problems/checking-existence-of-edge-length-limited-paths/) — Hard — offline DSU here, but the "max edge on a tree path" variant is pure binary lifting; do both

## Sparse table / static RMQ

- [ ] [1521. Find a Value of a Mysterious Function Closest to Target](https://leetcode.com/problems/find-a-value-of-a-mysterious-function-closest-to-target/) — Hard — AND over ranges; sparse table or the "distinct-prefix-ANDs" trick
- [ ] [1793. Maximum Score of a Good Subarray](https://leetcode.com/problems/maximum-score-of-a-good-subarray/) — Hard — two-pointer is intended; redo it with sparse-table RMQ
- [ ] [2818. Apply Operations to Maximize Score](https://leetcode.com/problems/apply-operations-to-maximize-score/) — Hard — monotonic stack ranges + sorting; RMQ-flavoured

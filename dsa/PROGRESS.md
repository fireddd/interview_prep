# DSA Advanced Topics — Progress Tracker

> **End-of-topic quiz:** No per-problem scores are tracked. At the end of each
> topic, Claude quizzes verbally on that topic's primitives — write the DSU / BIT
> / lifting table from scratch, state the complexity, name the failure mode.

Status legend:
- Not started
- In progress
- Done
- Needs review

A topic is **Done** when every non-premium problem in its file is ticked *and*
its primitives can be written from a blank file with no reference.

## Roll-up

| # | Topic | Problems | Premium | Solved | Status | Notes |
|---|---|---:|---:|---:|---|---|
| 01 | [Union-Find & MST](topics/01_union_find_and_mst.md) | 24 | 5 | 0 | Not started |  |
| 02 | [DP on Trees](topics/02_dp_on_trees.md) | 22 | 3 | 0 | Not started |  |
| 03 | [Segment Tree & Fenwick](topics/03_segment_tree_and_fenwick.md) | 25 | 2 | 0 | Not started |  |
| 04 | [Bitmasking & Bitmask DP](topics/04_bitmasking.md) | 37 | 1 | 0 | Not started |  |
| 05 | [Shortest Paths](topics/05_shortest_paths.md) | 27 | 3 | 0 | Not started |  |
| 06 | [Topo Sort, SCC & Euler](topics/06_topological_scc_euler.md) | 21 | 3 | 0 | Not started |  |
| 07 | [Binary Lifting & LCA](topics/07_binary_lifting_and_lca.md) | 15 | 5 | 0 | Not started |  |
| 08 | [Trie & XOR](topics/08_trie_and_xor.md) | 22 | 3 | 0 | Not started |  |
| 09 | [String Algorithms](topics/09_string_algorithms.md) | 23 | 1 | 0 | Not started |  |
| 10 | [Monotonic Stack & Deque](topics/10_monotonic_stack_and_deque.md) | 27 | 0 | 0 | Not started |  |
| 11 | [Digit DP & Interval DP](topics/11_digit_and_interval_dp.md) | 29 | 2 | 0 | Not started |  |
| 12 | [Line Sweep & Ordered Sets](topics/12_line_sweep_and_ordered_sets.md) | 28 | 4 | 0 | Not started |  |
| 13 | [Matching & Meet-in-the-Middle](topics/13_matching_and_meet_in_the_middle.md) | 16 | 2 | 0 | Not started |  |
| 14 | [Math & Game Theory](topics/14_math_and_game_theory.md) | 32 | 0 | 0 | Not started |  |
| — | **Total** | **348** | **34** | **0** |  |  |

## Primitive checklist — write each from a blank file, no reference

| Primitive | Written cold | Re-written after 2 weeks |
|---|---:|---:|
| DSU (path compression + union by size) | [ ] | [ ] |
| Kruskal | [ ] | [ ] |
| Prim (heap and O(V²) forms) | [ ] | [ ] |
| Rerooting DP (two-pass) | [ ] | [ ] |
| Fenwick tree (point update, prefix query) | [ ] | [ ] |
| Segment tree (generic merge) | [ ] | [ ] |
| Segment tree with lazy propagation | [ ] | [ ] |
| Submask enumeration `sub = (sub-1) & mask` | [ ] | [ ] |
| `dp[mask][last]` TSP/assignment | [ ] | [ ] |
| Dijkstra (lazy heap) | [ ] | [ ] |
| 0-1 BFS (deque) | [ ] | [ ] |
| Bellman-Ford with a hop limit | [ ] | [ ] |
| Kahn's topological sort | [ ] | [ ] |
| Tarjan bridges | [ ] | [ ] |
| Hierholzer Euler path | [ ] | [ ] |
| Binary lifting table + LCA | [ ] | [ ] |
| Sparse table (static RMQ) | [ ] | [ ] |
| Trie (dict and array forms) | [ ] | [ ] |
| Binary trie for max XOR | [ ] | [ ] |
| KMP prefix function | [ ] | [ ] |
| Z-function | [ ] | [ ] |
| Rolling hash (+ collision reasoning) | [ ] | [ ] |
| Manacher | [ ] | [ ] |
| Monotonic stack (next greater) | [ ] | [ ] |
| Monotonic deque (window max) | [ ] | [ ] |
| Digit DP `(pos, tight, started, extra)` | [ ] | [ ] |
| Interval DP loop order | [ ] | [ ] |
| Difference array / sweep events | [ ] | [ ] |
| Two-heap running median | [ ] | [ ] |
| Kuhn's bipartite matching | [ ] | [ ] |
| Meet-in-the-middle split + bisect | [ ] | [ ] |
| Sieve + smallest-prime-factor factorisation | [ ] | [ ] |
| Modpow + modular inverse + nCr mod p | [ ] | [ ] |
| Matrix exponentiation | [ ] | [ ] |
| Minimax game DP | [ ] | [ ] |

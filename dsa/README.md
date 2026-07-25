# DSA — Advanced Topic Question Bank

**Questions only. No teaching content, by design.**

This track is deliberately different from every other folder in this repo. There
are no `content/day_NN_*.py` lessons here and there never will be — theory for
these topics is learned from blogs, editorials, and videos (CP-Algorithms,
USACO Guide, Codeforces EDU, Errichto/Colin Galen, LeetCode editorials). What
this folder provides is the thing those sources *don't*: a curated, ordered,
checkable **problem list per topic**, so practice is systematic instead of
whatever the daily problem happens to be.

The scope is the **advanced tier** — the topics that sit above the standard
arrays/two-pointer/DFS grind and actually decide hard rounds: MST, DP on trees,
segment trees, bitmask DP, and their neighbours.

## Layout

```
dsa/
  README.md      # this file
  PROGRESS.md    # the checklist grid (topics × status)
  topics/        # one file per topic, each a curated problem list
```

Each topic file opens with a **"sub-patterns to be fluent in"** line — the list
of named techniques to go find blogs/videos for — and then the problems, grouped
warm-up → core → hard, each with a one-line note on *what it drills* (not how to
solve it).

## The 14 topics

| # | Topic | Problems |
|---|---|---:|
| 01 | [Union-Find & Minimum Spanning Tree](topics/01_union_find_and_mst.md) | 24 |
| 02 | [DP on Trees](topics/02_dp_on_trees.md) | 22 |
| 03 | [Segment Tree, Fenwick & Sqrt Decomposition](topics/03_segment_tree_and_fenwick.md) | 25 |
| 04 | [Bitmasking & Bitmask DP](topics/04_bitmasking.md) | 37 |
| 05 | [Shortest Paths — Dijkstra, Bellman-Ford, Floyd, 0-1 BFS](topics/05_shortest_paths.md) | 27 |
| 06 | [Topological Sort, SCC, Bridges & Euler Paths](topics/06_topological_scc_euler.md) | 21 |
| 07 | [Binary Lifting & LCA](topics/07_binary_lifting_and_lca.md) | 15 |
| 08 | [Trie & XOR Tricks](topics/08_trie_and_xor.md) | 22 |
| 09 | [String Algorithms — KMP, Z, Rolling Hash, Manacher](topics/09_string_algorithms.md) | 23 |
| 10 | [Monotonic Stack & Deque](topics/10_monotonic_stack_and_deque.md) | 27 |
| 11 | [Digit DP & Interval DP](topics/11_digit_and_interval_dp.md) | 29 |
| 12 | [Line Sweep, Intervals & Ordered Structures](topics/12_line_sweep_and_ordered_sets.md) | 28 |
| 13 | [Bipartite Matching, Flows & Meet-in-the-Middle](topics/13_matching_and_meet_in_the_middle.md) | 16 |
| 14 | [Number Theory, Combinatorics & Game Theory](topics/14_math_and_game_theory.md) | 32 |

**348 problem slots, 325 distinct problems** (11 Easy · 148 Medium · 189 Hard) —
23 slots are deliberately
cross-listed (e.g. 1631 appears under both MST and Dijkstra) because the point
is to solve them *twice, differently*.

## Suggested order

Not strictly sequential, but this order front-loads what actually shows up:

1. **10 → 01 → 05** — monotonic stack, DSU/MST, shortest paths. Highest
   frequency in real interviews; also the cheapest to get fluent in.
2. **02 → 08 → 06** — tree DP, trie/XOR, topo & SCC. Common at senior loops.
3. **03 → 04** — segment tree and bitmask DP. The two heaviest topics; each
   deserves a couple of weeks on its own.
4. **12 → 09 → 11** — sweep line, strings, digit/interval DP.
5. **07 → 13 → 14** — binary lifting, matching, math/game theory. Lowest
   frequency; do them when the rest is solid.

## How to use it

- Read a blog/video on the topic first, implement the *primitive* from scratch
  (the DSU, the BIT, the lifting table) with no reference, **then** open the list.
- Work the warm-up group before the core group. Skipping to the Hards is how you
  end up pattern-matching editorials instead of learning the technique.
- Tick the box only after solving it **without looking at the editorial**. A
  problem solved by reading the answer is unticked and re-queued for two weeks later.
- When a problem's note says "do it two ways", do it two ways — that is where
  most of the transfer comes from.
- Roll the counts up in [`PROGRESS.md`](PROGRESS.md).

## Conventions

- `Easy` / `Med` / `Hard` are LeetCode's own labels.
- 🔒 marks a **premium-only** problem. ~34 of them here; skip freely if there's
  no subscription — every 🔒 problem has a non-premium neighbour in the same
  group covering the same idea.
- Problem numbers, titles, slugs, difficulties and premium flags were verified
  against LeetCode's public problem API, not written from memory.

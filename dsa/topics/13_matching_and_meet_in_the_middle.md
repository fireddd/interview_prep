# Bipartite Matching, Flows & Meet-in-the-Middle

**Sub-patterns to be fluent in:** 2-colouring to test bipartiteness · Kuhn's
augmenting-path matching (O(V·E)) · König's theorem (max matching = min vertex
cover; max independent set = n − matching) — the reframing that turns a flow
problem into something codable · assignment problems solved by bitmask DP when
n ≤ 20 (cheaper than Hungarian) · meet-in-the-middle: split into halves, enumerate
2^(n/2) each, sort one half and binary search it.

LeetCode has very few true max-flow problems — the payoff here is recognising
when a problem *is* matching, then solving it with matching-or-bitmask.

## Bipartite

- [ ] [785. Is Graph Bipartite?](https://leetcode.com/problems/is-graph-bipartite/) — Med — BFS 2-colouring
- [ ] [886. Possible Bipartition](https://leetcode.com/problems/possible-bipartition/) — Med — same, plus a DSU-with-enemies solution
- [ ] [1042. Flower Planting With No Adjacent](https://leetcode.com/problems/flower-planting-with-no-adjacent/) — Med — greedy colouring, degree ≤ 3

## Matching / assignment

- [ ] [1820. Maximum Number of Accepted Invitations](https://leetcode.com/problems/maximum-number-of-accepted-invitations/) — Med 🔒 — **Kuhn's algorithm**, stated plainly
- [ ] [1066. Campus Bikes II](https://leetcode.com/problems/campus-bikes-ii/) — Med 🔒 — assignment via bitmask DP
- [ ] [1879. Minimum XOR Sum of Two Arrays](https://leetcode.com/problems/minimum-xor-sum-of-two-arrays/) — Hard — assignment, n ≤ 14
- [ ] [1595. Minimum Cost to Connect Two Groups of Points](https://leetcode.com/problems/minimum-cost-to-connect-two-groups-of-points/) — Hard — assignment where the smaller side may be reused
- [ ] [1349. Maximum Students Taking Exam](https://leetcode.com/problems/maximum-students-taking-exam/) — Hard — max independent set on a bipartite grid graph = König; also solvable as profile DP
- [ ] [2172. Maximum AND Sum of Array](https://leetcode.com/problems/maximum-and-sum-of-array/) — Hard — assignment with two slots per bucket
- [ ] [2071. Maximum Number of Tasks You Can Assign](https://leetcode.com/problems/maximum-number-of-tasks-you-can-assign/) — Hard — binary search + greedy matching with a deque

## Meet-in-the-middle

- [ ] [494. Target Sum](https://leetcode.com/problems/target-sum/) — Med — subset-sum warm-up (the DP is intended; do MITM too)
- [ ] [1755. Closest Subsequence Sum](https://leetcode.com/problems/closest-subsequence-sum/) — Hard — **the MITM archetype**; sort one half, two-pointer or bisect
- [ ] [2035. Partition Array Into Two Arrays to Minimize Sum Difference](https://leetcode.com/problems/partition-array-into-two-arrays-to-minimize-sum-difference/) — Hard — MITM bucketed by subset size
- [ ] [805. Split Array With Same Average](https://leetcode.com/problems/split-array-with-same-average/) — Hard — MITM or subset-sum-by-count
- [ ] [956. Tallest Billboard](https://leetcode.com/problems/tallest-billboard/) — Hard — DP over the difference; MITM is the alternative
- [ ] [1125. Smallest Sufficient Team](https://leetcode.com/problems/smallest-sufficient-team/) — Hard — set cover; cross-listed with bitmask DP

# Bitmasking & Bitmask DP

**Sub-patterns to be fluent in:** the bit toolkit (`x & -x`, `x & (x-1)`,
`bin(x).count('1')`, `1 << i`, iterate submasks with `sub = (sub-1) & mask`) ·
subset-state DP over n ≤ 20 · **assignment/TSP DP** `dp[mask][i]` · broken-profile
(row-by-row grid) DP · BFS over `(node, mask)` states · SOS / subset-sum-over-
subsets DP · XOR basis and XOR-prefix tricks.

## Warm-up — bit manipulation

- [ ] [191. Number of 1 Bits](https://leetcode.com/problems/number-of-1-bits/) — Easy — know Brian Kernighan's `x & (x-1)`
- [ ] [338. Counting Bits](https://leetcode.com/problems/counting-bits/) — Easy — `dp[i] = dp[i >> 1] + (i & 1)`
- [ ] [136. Single Number](https://leetcode.com/problems/single-number/) — Easy — XOR cancellation
- [ ] [137. Single Number II](https://leetcode.com/problems/single-number-ii/) — Med — count bits mod 3 / two-state automaton
- [ ] [260. Single Number III](https://leetcode.com/problems/single-number-iii/) — Med — split by the lowest set bit of the XOR
- [ ] [201. Bitwise AND of Numbers Range](https://leetcode.com/problems/bitwise-and-of-numbers-range/) — Med — common prefix of the range
- [ ] [371. Sum of Two Integers](https://leetcode.com/problems/sum-of-two-integers/) — Med — carry loop (nasty in Python — mask to 32 bits)
- [ ] [78. Subsets](https://leetcode.com/problems/subsets/) — Med — enumerate all `1 << n` masks
- [ ] [2317. Maximum XOR After Operations](https://leetcode.com/problems/maximum-xor-after-operations/) — Med — OR of everything; see why
- [ ] [2044. Count Number of Maximum Bitwise-OR Subsets](https://leetcode.com/problems/count-number-of-maximum-bitwise-or-subsets/) — Med — brute-force masks

## Subset-state DP

- [ ] [526. Beautiful Arrangement](https://leetcode.com/problems/beautiful-arrangement/) — Med — `dp[mask]`, position = popcount(mask)
- [ ] [464. Can I Win](https://leetcode.com/problems/can-i-win/) — Med — memoized game state as a mask
- [ ] [698. Partition to K Equal Sum Subsets](https://leetcode.com/problems/partition-to-k-equal-sum-subsets/) — Med — do the `dp[mask]` version, not just backtracking
- [ ] [473. Matchsticks to Square](https://leetcode.com/problems/matchsticks-to-square/) — Med — k=4 special case of the above
- [ ] [1986. Minimum Number of Work Sessions to Finish the Tasks](https://leetcode.com/problems/minimum-number-of-work-sessions-to-finish-the-tasks/) — Med — `dp[mask] = (sessions, time_used)` — the ordering trap
- [ ] [1125. Smallest Sufficient Team](https://leetcode.com/problems/smallest-sufficient-team/) — Hard — set cover over a 60-bit mask
- [ ] [1723. Find Minimum Time to Finish All Jobs](https://leetcode.com/problems/find-minimum-time-to-finish-all-jobs/) — Hard — binary search + submask DP, or DFS with pruning
- [ ] [1655. Distribute Repeating Integers](https://leetcode.com/problems/distribute-repeating-integers/) — Hard — **submask enumeration** `for sub in submasks(mask)`
- [ ] [1994. The Number of Good Subsets](https://leetcode.com/problems/the-number-of-good-subsets/) — Hard — mask over the 10 primes ≤ 30
- [ ] [1799. Maximize Score After N Operations](https://leetcode.com/problems/maximize-score-after-n-operations/) — Hard — pick pairs out of a mask
- [ ] [2172. Maximum AND Sum of Array](https://leetcode.com/problems/maximum-and-sum-of-array/) — Hard — base-3 mask (two slots per position)

## Assignment / TSP shape — `dp[mask][last]`

- [ ] [943. Find the Shortest Superstring](https://leetcode.com/problems/find-the-shortest-superstring/) — Hard — **TSP archetype**; overlap cost + path reconstruction
- [ ] [847. Shortest Path Visiting All Nodes](https://leetcode.com/problems/shortest-path-visiting-all-nodes/) — Hard — BFS over `(node, mask)`
- [ ] [864. Shortest Path to Get All Keys](https://leetcode.com/problems/shortest-path-to-get-all-keys/) — Hard — grid BFS with a key mask
- [ ] [980. Unique Paths III](https://leetcode.com/problems/unique-paths-iii/) — Hard — visited-mask backtracking
- [ ] [1434. Number of Ways to Wear Different Hats to Each Other](https://leetcode.com/problems/number-of-ways-to-wear-different-hats-to-each-other/) — Hard — flip the DP axis: iterate hats, mask over people
- [ ] [1879. Minimum XOR Sum of Two Arrays](https://leetcode.com/problems/minimum-xor-sum-of-two-arrays/) — Hard — the assignment problem in DP form
- [ ] [1595. Minimum Cost to Connect Two Groups of Points](https://leetcode.com/problems/minimum-cost-to-connect-two-groups-of-points/) — Hard — assignment where the smaller side may repeat
- [ ] [1066. Campus Bikes II](https://leetcode.com/problems/campus-bikes-ii/) — Med 🔒 — clean assignment warm-up
- [ ] [691. Stickers to Spell Word](https://leetcode.com/problems/stickers-to-spell-word/) — Hard — mask over target letters, unbounded picks
- [ ] [1494. Parallel Courses II](https://leetcode.com/problems/parallel-courses-ii/) — Hard — submask enumeration over *available* courses (greedy fails)

## Grid / broken-profile DP

- [ ] [1349. Maximum Students Taking Exam](https://leetcode.com/problems/maximum-students-taking-exam/) — Hard — row masks + validity against the previous row
- [ ] [2572. Count the Number of Square-Free Subsets](https://leetcode.com/problems/count-the-number-of-square-free-subsets/) — Med — prime mask, same family as 1994
- [ ] [1659. Maximize Grid Happiness](https://leetcode.com/problems/maximize-grid-happiness/) — Hard — broken-profile DP with a base-3 profile

## SOS DP / XOR basis

- [ ] [1178. Number of Valid Words for Each Puzzle](https://leetcode.com/problems/number-of-valid-words-for-each-puzzle/) — Hard — submask enumeration or SOS DP over 26 bits
- [ ] [1863. Sum of All Subset XOR Totals](https://leetcode.com/problems/sum-of-all-subset-xor-totals/) — Easy — the contribution argument behind XOR basis
- [ ] [1938. Maximum Genetic Difference Query](https://leetcode.com/problems/maximum-genetic-difference-query/) — Hard — offline DFS + XOR trie (see `08_trie_and_xor.md`)

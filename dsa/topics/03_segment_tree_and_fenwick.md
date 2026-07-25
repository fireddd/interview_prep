# Segment Tree, Fenwick (BIT) & Sqrt Decomposition

**Sub-patterns to be fluent in:** iterative BIT (prefix sum, point update) ·
BIT over **rank-compressed values** (the "count smaller/greater" trick) ·
recursive segment tree with a generic merge (sum / max / min / gcd) ·
**lazy propagation** (range assign, range add, range flip) · coordinate
compression before building · segment tree on *value* axis vs *index* axis ·
merge-sort tree / offline sorting as a cheaper substitute · sqrt decomposition
when the merge isn't associative-friendly.

## Warm-up — build the structures

- [ ] [303. Range Sum Query - Immutable](https://leetcode.com/problems/range-sum-query-immutable/) — Easy — prefix sums, the baseline you're beating
- [ ] [307. Range Sum Query - Mutable](https://leetcode.com/problems/range-sum-query-mutable/) — Med — write it twice: once BIT, once segment tree
- [ ] [308. Range Sum Query 2D - Mutable](https://leetcode.com/problems/range-sum-query-2d-mutable/) — Med 🔒 — 2D BIT
- [ ] [1206. Design Skiplist](https://leetcode.com/problems/design-skiplist/) — Hard — the other ordered structure worth having built once

## BIT / inversion-counting family

- [ ] [315. Count of Smaller Numbers After Self](https://leetcode.com/problems/count-of-smaller-numbers-after-self/) — Hard — **the archetype**; BIT over compressed values, or merge sort
- [ ] [493. Reverse Pairs](https://leetcode.com/problems/reverse-pairs/) — Hard — same idea with a `2*nums[j]` threshold
- [ ] [327. Count of Range Sum](https://leetcode.com/problems/count-of-range-sum/) — Hard — prefix sums + BIT/merge sort
- [ ] [1649. Create Sorted Array through Instructions](https://leetcode.com/problems/create-sorted-array-through-instructions/) — Hard — count-smaller + count-greater per insert
- [ ] [2179. Count Good Triplets in an Array](https://leetcode.com/problems/count-good-triplets-in-an-array/) — Hard — map to positions, then BIT both directions
- [ ] [1395. Count Number of Teams](https://leetcode.com/problems/count-number-of-teams/) — Med — O(n²) is fine, but redo it with a BIT
- [ ] [2519. Count the Number of K-Big Indices](https://leetcode.com/problems/count-the-number-of-k-big-indices/) — Hard 🔒 — two BIT sweeps

## Segment tree — non-sum merges

- [ ] [2407. Longest Increasing Subsequence II](https://leetcode.com/problems/longest-increasing-subsequence-ii/) — Hard — max-segment-tree over the value axis; the LIS-with-constraint pattern
- [ ] [2940. Find Building Where Alice and Bob Can Meet](https://leetcode.com/problems/find-building-where-alice-and-bob-can-meet/) — Hard — descend the tree to find the first index exceeding a value
- [ ] [1157. Online Majority Element In Subarray](https://leetcode.com/problems/online-majority-element-in-subarray/) — Hard — Boyer-Moore as a mergeable node, or random sampling + index lists
- [ ] [2286. Booking Concert Tickets in Groups](https://leetcode.com/problems/booking-concert-tickets-in-groups/) — Hard — node holds both max and sum; two different descents
- [ ] [2213. Longest Substring of One Repeating Character](https://leetcode.com/problems/longest-substring-of-one-repeating-character/) — Hard — node holds prefix/suffix/best run; the merge is the whole problem
- [ ] [3161. Block Placement Queries](https://leetcode.com/problems/block-placement-queries/) — Hard — max-gap merge over obstacle positions

## Lazy propagation

- [ ] [2569. Handling Sum Queries After Update](https://leetcode.com/problems/handling-sum-queries-after-update/) — Hard — **range flip** lazy tag; the cleanest lazy exercise on LC
- [ ] [699. Falling Squares](https://leetcode.com/problems/falling-squares/) — Hard — range-assign-max + coordinate compression
- [ ] [732. My Calendar III](https://leetcode.com/problems/my-calendar-iii/) — Hard — range-add + range-max, or a dynamic/"sparse" segment tree
- [ ] [731. My Calendar II](https://leetcode.com/problems/my-calendar-ii/) — Med — do it with lazy, not just the two-list trick
- [ ] [729. My Calendar I](https://leetcode.com/problems/my-calendar-i/) — Med — warm-up for the two above
- [ ] [715. Range Module](https://leetcode.com/problems/range-module/) — Hard — range assign 0/1; interval map is the easier dual solution
- [ ] [850. Rectangle Area II](https://leetcode.com/problems/rectangle-area-ii/) — Hard — sweep line + "covered length" segment tree (count + covered-len node)
- [ ] [218. The Skyline Problem](https://leetcode.com/problems/the-skyline-problem/) — Hard — solve with a heap first, then again with a segment tree

# Monotonic Stack & Monotonic Deque

**Sub-patterns to be fluent in:** next-greater / previous-smaller in one pass ·
"for each element, the range where it is the min/max" → **contribution
counting** · sentinel values to flush the stack · monotonic deque for sliding
window max/min in O(n) · deque over a *prefix-sum* array (862's trick) ·
monotonic stack as a greedy lexicographic builder (316, 402) · when the stack
is really "largest rectangle" in disguise.

## Next greater / smaller

- [ ] [496. Next Greater Element I](https://leetcode.com/problems/next-greater-element-i/) — Easy — the template
- [ ] [503. Next Greater Element II](https://leetcode.com/problems/next-greater-element-ii/) — Med — circular: iterate 2n
- [ ] [739. Daily Temperatures](https://leetcode.com/problems/daily-temperatures/) — Med — store indices, not values
- [ ] [901. Online Stock Span](https://leetcode.com/problems/online-stock-span/) — Med — the streaming version
- [ ] [456. 132 Pattern](https://leetcode.com/problems/132-pattern/) — Med — scan right-to-left keeping the best "third" candidate
- [ ] [1019. Next Greater Node In Linked List](https://leetcode.com/problems/next-greater-node-in-linked-list/) — Med — same, on a list
- [ ] [2434. Using a Robot to Print the Lexicographically Smallest String](https://leetcode.com/problems/using-a-robot-to-print-the-lexicographically-smallest-string/) — Med — suffix-min + stack

## Rectangle / histogram family

- [ ] [84. Largest Rectangle in Histogram](https://leetcode.com/problems/largest-rectangle-in-histogram/) — Hard — **must be automatic**; sentinel-flush version
- [ ] [85. Maximal Rectangle](https://leetcode.com/problems/maximal-rectangle/) — Hard — row-wise heights + 84
- [ ] [42. Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/) — Hard — know all three: stack, two-pointer, prefix max
- [ ] [1793. Maximum Score of a Good Subarray](https://leetcode.com/problems/maximum-score-of-a-good-subarray/) — Hard — 84 constrained to contain index k

## Contribution counting (element as range min/max)

- [ ] [907. Sum of Subarray Minimums](https://leetcode.com/problems/sum-of-subarray-minimums/) — Med — **the contribution archetype**; get the strict/non-strict tie-break right
- [ ] [2104. Sum of Subarray Ranges](https://leetcode.com/problems/sum-of-subarray-ranges/) — Med — max-contribution minus min-contribution
- [ ] [1856. Maximum Subarray Min-Product](https://leetcode.com/problems/maximum-subarray-min-product/) — Med — range bounds + prefix sums
- [ ] [2262. Total Appeal of A String](https://leetcode.com/problems/total-appeal-of-a-string/) — Hard — contribution over "last occurrence"
- [ ] [2818. Apply Operations to Maximize Score](https://leetcode.com/problems/apply-operations-to-maximize-score/) — Hard — prime-score ranges + greedy over sorted values
- [ ] [2281. Sum of Total Strength of Wizards](https://leetcode.com/problems/sum-of-total-strength-of-wizards/) — Hard — contribution + prefix-of-prefix sums

## Greedy stack builders

- [ ] [316. Remove Duplicate Letters](https://leetcode.com/problems/remove-duplicate-letters/) — Med — pop while a later occurrence exists
- [ ] [402. Remove K Digits](https://leetcode.com/problems/remove-k-digits/) — Med — same skeleton, budget k
- [ ] [321. Create Maximum Number](https://leetcode.com/problems/create-maximum-number/) — Hard — 402 + merge, over every split
- [ ] [1673. Find the Most Competitive Subsequence](https://leetcode.com/problems/find-the-most-competitive-subsequence/) — Med — 402 restated

## Monotonic deque

- [ ] [239. Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/) — Hard — **the deque archetype**
- [ ] [862. Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/) — Hard — deque over prefix sums; why two-pointer fails with negatives
- [ ] [1425. Constrained Subsequence Sum](https://leetcode.com/problems/constrained-subsequence-sum/) — Hard — DP + deque for the windowed max
- [ ] [1687. Delivering Boxes from Storage to Ports](https://leetcode.com/problems/delivering-boxes-from-storage-to-ports/) — Hard — DP + deque, heavy bookkeeping
- [ ] [1499. Max Value of Equation](https://leetcode.com/problems/max-value-of-equation/) — Hard — deque on `y - x`
- [ ] [1438. Longest Continuous Subarray With Absolute Diff Less Than or Equal to Limit](https://leetcode.com/problems/longest-continuous-subarray-with-absolute-diff-less-than-or-equal-to-limit/) — Med — two deques (max and min)

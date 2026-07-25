# Digit DP & Interval DP

**Sub-patterns to be fluent in:** digit DP state `(pos, tight, started, extra)`
with memo keyed only on the non-tight part · counting f(n) then answering
`f(hi) - f(lo-1)` · digit DP where "extra" is a mask (2376) or a KMP automaton
state (1397) · interval DP looping length → left → split point · "think about
the **last** balloon burst / the **first** cut" reframing · O(n³) intervals with
n ≤ 300, and the Knuth/quadrangle speedup as a talking point.

## Digit DP

- [ ] [357. Count Numbers with Unique Digits](https://leetcode.com/problems/count-numbers-with-unique-digits/) — Med — combinatorial warm-up before the DP version
- [ ] [788. Rotated Digits](https://leetcode.com/problems/rotated-digits/) — Med — smallest real digit DP; good first template
- [ ] [902. Numbers At Most N Given Digit Set](https://leetcode.com/problems/numbers-at-most-n-given-digit-set/) — Hard — the `tight` flag, made explicit
- [ ] [233. Number of Digit One](https://leetcode.com/problems/number-of-digit-one/) — Hard — count contributions per place value, then redo as digit DP
- [ ] [600. Non-negative Integers without Consecutive Ones](https://leetcode.com/problems/non-negative-integers-without-consecutive-ones/) — Hard — digit DP in base 2
- [ ] [1012. Numbers With Repeated Digits](https://leetcode.com/problems/numbers-with-repeated-digits/) — Hard — complement counting + `started` flag
- [ ] [2376. Count Special Integers](https://leetcode.com/problems/count-special-integers/) — Hard — 1012 restated; **state = (pos, mask, tight, started)** — the reference template
- [ ] [2719. Count of Integers](https://leetcode.com/problems/count-of-integers/) — Hard — digit sum bounds + `f(hi)-f(lo-1)`
- [ ] [1067. Digit Count in Range](https://leetcode.com/problems/digit-count-in-range/) — Hard 🔒 — 233 generalized
- [ ] [1397. Find All Good Strings](https://leetcode.com/problems/find-all-good-strings/) — Hard — digit DP over a KMP automaton, two tight flags (lo and hi)
- [ ] [2827. Number of Beautiful Integers in the Range](https://leetcode.com/problems/number-of-beautiful-integers-in-the-range/) — Hard — parity counts + mod state

## Interval DP

- [ ] [516. Longest Palindromic Subsequence](https://leetcode.com/problems/longest-palindromic-subsequence/) — Med — the gentlest interval DP
- [ ] [1312. Minimum Insertion Steps to Make a String Palindrome](https://leetcode.com/problems/minimum-insertion-steps-to-make-a-string-palindrome/) — Hard — `n - LPS`, or direct interval DP
- [ ] [1216. Valid Palindrome III](https://leetcode.com/problems/valid-palindrome-iii/) — Hard 🔒 — same DP, k-budget question
- [ ] [312. Burst Balloons](https://leetcode.com/problems/burst-balloons/) — Hard — **the archetype**: think last-to-burst, not first
- [ ] [1039. Minimum Score Triangulation of Polygon](https://leetcode.com/problems/minimum-score-triangulation-of-polygon/) — Med — split on the third vertex
- [ ] [1547. Minimum Cost to Cut a Stick](https://leetcode.com/problems/minimum-cost-to-cut-a-stick/) — Hard — intervals over *cut positions*
- [ ] [1000. Minimum Cost to Merge Stones](https://leetcode.com/problems/minimum-cost-to-merge-stones/) — Hard — the `(n-1) % (k-1)` feasibility condition + 3D state
- [ ] [1130. Minimum Cost Tree From Leaf Values](https://leetcode.com/problems/minimum-cost-tree-from-leaf-values/) — Med — interval DP, then the O(n) monotonic-stack solution
- [ ] [375. Guess Number Higher or Lower II](https://leetcode.com/problems/guess-number-higher-or-lower-ii/) — Med — minimax over intervals
- [ ] [664. Strange Printer](https://leetcode.com/problems/strange-printer/) — Hard — merge equal endpoints
- [ ] [546. Remove Boxes](https://leetcode.com/problems/remove-boxes/) — Hard — 3D state `(l, r, k)`; the hardest of this family
- [ ] [730. Count Different Palindromic Subsequences](https://leetcode.com/problems/count-different-palindromic-subsequences/) — Hard — dedup by first/last occurrence
- [ ] [87. Scramble String](https://leetcode.com/problems/scramble-string/) — Hard — interval DP on two strings
- [ ] [96. Unique Binary Search Trees](https://leetcode.com/problems/unique-binary-search-trees/) — Med — Catalan; the shape behind all of these

## Matrix exponentiation (linear recurrences at huge n)

- [ ] [935. Knight Dialer](https://leetcode.com/problems/knight-dialer/) — Med — O(n) DP first, then matrix power
- [ ] [790. Domino and Tromino Tiling](https://leetcode.com/problems/domino-and-tromino-tiling/) — Med — derive the recurrence
- [ ] [552. Student Attendance Record II](https://leetcode.com/problems/student-attendance-record-ii/) — Hard — 6-state automaton → matrix power
- [ ] [1220. Count Vowels Permutation](https://leetcode.com/problems/count-vowels-permutation/) — Hard — transition matrix, n up to 2·10⁴ (and think about 10¹⁸)

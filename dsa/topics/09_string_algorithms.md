# String Algorithms — KMP, Z, Rolling Hash, Manacher

**Sub-patterns to be fluent in:** KMP prefix/failure function and what
`pi[n-1]` means (longest proper border) · Z-function · rolling hash (choose a
big prime mod + random base; know the collision argument) · binary search over
answer length + hashing · Manacher for all palindromic radii · "concatenate with
a separator" trick (`s + '#' + rev(s)`) · period detection via `n - pi[n-1]`.

## KMP / prefix function

- [ ] [28. Find the Index of the First Occurrence in a String](https://leetcode.com/problems/find-the-index-of-the-first-occurrence-in-a-string/) — Easy — implement KMP, not `str.find`
- [ ] [459. Repeated Substring Pattern](https://leetcode.com/problems/repeated-substring-pattern/) — Easy — `n % (n - pi[n-1]) == 0`
- [ ] [1392. Longest Happy Prefix](https://leetcode.com/problems/longest-happy-prefix/) — Hard — the prefix function, stated directly
- [ ] [214. Shortest Palindrome](https://leetcode.com/problems/shortest-palindrome/) — Hard — KMP on `s + '#' + rev(s)`
- [ ] [686. Repeated String Match](https://leetcode.com/problems/repeated-string-match/) — Med — how many repeats can possibly be needed?
- [ ] [796. Rotate String](https://leetcode.com/problems/rotate-string/) — Easy — substring of the doubled string
- [ ] [3006. Find Beautiful Indices in the Given Array I](https://leetcode.com/problems/find-beautiful-indices-in-the-given-array-i/) — Med — two KMP passes + two pointers
- [ ] [1397. Find All Good Strings](https://leetcode.com/problems/find-all-good-strings/) — Hard — **digit DP over the KMP automaton**; one of the hardest on LC

## Z-function

- [ ] [2223. Sum of Scores of Built Strings](https://leetcode.com/problems/sum-of-scores-of-built-strings/) — Hard — the Z-array, summed
- [ ] [3008. Find Beautiful Indices in the Given Array II](https://leetcode.com/problems/find-beautiful-indices-in-the-given-array-ii/) — Hard — same as 3006 at scale

## Rolling hash / binary search on length

- [ ] [187. Repeated DNA Sequences](https://leetcode.com/problems/repeated-dna-sequences/) — Med — fixed-width rolling hash
- [ ] [1044. Longest Duplicate Substring](https://leetcode.com/problems/longest-duplicate-substring/) — Hard — **binary search + Rabin-Karp**; the archetype
- [ ] [1147. Longest Chunked Palindrome Decomposition](https://leetcode.com/problems/longest-chunked-palindrome-decomposition/) — Hard — greedy two-pointer with hashing
- [ ] [1316. Distinct Echo Substrings](https://leetcode.com/problems/distinct-echo-substrings/) — Hard — hash all halves
- [ ] [1698. Number of Distinct Substrings in a String](https://leetcode.com/problems/number-of-distinct-substrings-in-a-string/) — Med 🔒 — hashing, or suffix automaton if you want the real tool
- [ ] [1923. Longest Common Subpath](https://leetcode.com/problems/longest-common-subpath/) — Hard — binary search + hashing across k arrays
- [ ] [2851. String Transformation](https://leetcode.com/problems/string-transformation/) — Hard — KMP/Z to count valid rotations + matrix-power counting

## Palindromes / Manacher

- [ ] [5. Longest Palindromic Substring](https://leetcode.com/problems/longest-palindromic-substring/) — Med — expand-around-center first, then Manacher
- [ ] [647. Palindromic Substrings](https://leetcode.com/problems/palindromic-substrings/) — Med — count via radii
- [ ] [1745. Palindrome Partitioning IV](https://leetcode.com/problems/palindrome-partitioning-iv/) — Hard — precompute an is-palindrome table
- [ ] [132. Palindrome Partitioning II](https://leetcode.com/problems/palindrome-partitioning-ii/) — Hard — DP over palindromic cuts
- [ ] [336. Palindrome Pairs](https://leetcode.com/problems/palindrome-pairs/) — Hard — cross-listed with the trie file
- [ ] [730. Count Different Palindromic Subsequences](https://leetcode.com/problems/count-different-palindromic-subsequences/) — Hard — interval DP; see `11_digit_and_interval_dp.md`

# Trie & XOR Tricks

**Sub-patterns to be fluent in:** array-backed vs dict-backed trie nodes ·
trie with a word-count / end-flag for deletion · **binary (0/1) trie over 32
bits** for max/min XOR · greedy bit-by-bit descent from the high bit ·
offline queries sorted by constraint + trie insertion order · prefix-XOR
(`pre[j] ^ pre[i]` = subarray XOR) · trie + DFS over a board (Word Search II).

## Trie mechanics

- [ ] [208. Implement Trie (Prefix Tree)](https://leetcode.com/problems/implement-trie-prefix-tree/) — Med — write both the dict and the 26-array versions
- [ ] [211. Design Add and Search Words Data Structure](https://leetcode.com/problems/design-add-and-search-words-data-structure/) — Med — wildcard `.` → DFS over children
- [ ] [648. Replace Words](https://leetcode.com/problems/replace-words/) — Med — shortest matching prefix
- [ ] [677. Map Sum Pairs](https://leetcode.com/problems/map-sum-pairs/) — Med — store deltas on nodes
- [ ] [720. Longest Word in Dictionary](https://leetcode.com/problems/longest-word-in-dictionary/) — Med — only extend through end-marked nodes
- [ ] [1268. Search Suggestions System](https://leetcode.com/problems/search-suggestions-system/) — Med — top-3 per node, or just sort + binary search
- [ ] [212. Word Search II](https://leetcode.com/problems/word-search-ii/) — Hard — trie + backtracking, and **prune nodes as you find words**
- [ ] [745. Prefix and Suffix Search](https://leetcode.com/problems/prefix-and-suffix-search/) — Hard — index `suffix{word}` keys into one trie
- [ ] [1032. Stream of Characters](https://leetcode.com/problems/stream-of-characters/) — Hard — reversed trie over a sliding stream (or Aho-Corasick)
- [ ] [336. Palindrome Pairs](https://leetcode.com/problems/palindrome-pairs/) — Hard — trie of reversed words + palindromic-remainder bookkeeping
- [ ] [588. Design In-Memory File System](https://leetcode.com/problems/design-in-memory-file-system/) — Hard 🔒 — a trie wearing a filesystem costume
- [ ] [642. Design Search Autocomplete System](https://leetcode.com/problems/design-search-autocomplete-system/) — Hard 🔒 — trie + heap; a real design-round question

## Binary trie / max XOR

- [ ] [421. Maximum XOR of Two Numbers in an Array](https://leetcode.com/problems/maximum-xor-of-two-numbers-in-an-array/) — Med — **the archetype**; also know the prefix-hashset solution
- [ ] [1707. Maximum XOR With an Element From Array](https://leetcode.com/problems/maximum-xor-with-an-element-from-array/) — Hard — sort queries by limit, insert into the trie incrementally
- [ ] [1803. Count Pairs With XOR in a Range](https://leetcode.com/problems/count-pairs-with-xor-in-a-range/) — Hard — count XOR < limit by descending the trie
- [ ] [1938. Maximum Genetic Difference Query](https://leetcode.com/problems/maximum-genetic-difference-query/) — Hard — offline DFS: insert on entry, remove on exit
- [ ] [2479. Maximum XOR of Two Non-Overlapping Subtrees](https://leetcode.com/problems/maximum-xor-of-two-non-overlapping-subtrees/) — Hard 🔒 — subtree XOR sums + trie

## Prefix-XOR arithmetic

- [ ] [1310. XOR Queries of a Subarray](https://leetcode.com/problems/xor-queries-of-a-subarray/) — Med — prefix XOR
- [ ] [1442. Count Triplets That Can Form Two Arrays of Equal XOR](https://leetcode.com/problems/count-triplets-that-can-form-two-arrays-of-equal-xor/) — Med — `pre[i] == pre[k+1]` collapses the triple loop
- [ ] [1734. Decode XORed Permutation](https://leetcode.com/problems/decode-xored-permutation/) — Med — recover the first element from total XOR parity
- [ ] [1738. Find Kth Largest XOR Coordinate Value](https://leetcode.com/problems/find-kth-largest-xor-coordinate-value/) — Med — 2D prefix XOR + quickselect
- [ ] [2317. Maximum XOR After Operations](https://leetcode.com/problems/maximum-xor-after-operations/) — Med — see `04_bitmasking.md`

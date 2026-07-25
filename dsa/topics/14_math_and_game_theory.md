# Number Theory, Combinatorics & Game Theory

**Sub-patterns to be fluent in:** sieve of Eratosthenes + smallest-prime-factor
sieve for fast factorisation · fast modular exponentiation and modular inverse
(`pow(a, MOD-2, MOD)`) · nCr with precomputed factorials mod p · gcd/lcm and
Bézout · minimax DP for two-player games · "can the first player force a win"
memoised over game state · Sprague-Grundy / nim-sum as the general theory ·
BFS over game states when the game can draw (Cat and Mouse).

## Number theory

- [ ] [204. Count Primes](https://leetcode.com/problems/count-primes/) — Med — the sieve
- [ ] [2523. Closest Prime Numbers in Range](https://leetcode.com/problems/closest-prime-numbers-in-range/) — Med — sieve + scan
- [ ] [50. Pow(x, n)](https://leetcode.com/problems/powx-n/) — Med — fast exponentiation
- [ ] [372. Super Pow](https://leetcode.com/problems/super-pow/) — Med — modpow with a huge exponent
- [ ] [1922. Count Good Numbers](https://leetcode.com/problems/count-good-numbers/) — Med — modpow, n up to 10¹⁵
- [ ] [1250. Check If It Is a Good Array](https://leetcode.com/problems/check-if-it-is-a-good-array/) — Hard — Bézout: answer is `gcd == 1`
- [ ] [878. Nth Magical Number](https://leetcode.com/problems/nth-magical-number/) — Hard — lcm + binary search on the answer
- [ ] [1015. Smallest Integer Divisible by K](https://leetcode.com/problems/smallest-integer-divisible-by-k/) — Med — pigeonhole on remainders
- [ ] [1622. Fancy Sequence](https://leetcode.com/problems/fancy-sequence/) — Hard — **modular inverse** to undo a multiply
- [ ] [2183. Count Array Pairs Divisible by K](https://leetcode.com/problems/count-array-pairs-divisible-by-k/) — Hard — count by gcd with k
- [ ] [149. Max Points on a Line](https://leetcode.com/problems/max-points-on-a-line/) — Hard — normalise slopes with gcd, not floats

## Combinatorics

- [ ] [62. Unique Paths](https://leetcode.com/problems/unique-paths/) — Med — do it as C(m+n-2, m-1)
- [ ] [1359. Count All Valid Pickup and Delivery Options](https://leetcode.com/problems/count-all-valid-pickup-and-delivery-options/) — Hard — derive the recurrence
- [ ] [1735. Count Ways to Make Array With Product](https://leetcode.com/problems/count-ways-to-make-array-with-product/) — Hard — stars-and-bars per prime exponent
- [ ] [2338. Count the Number of Ideal Arrays](https://leetcode.com/problems/count-the-number-of-ideal-arrays/) — Hard — divisor chains × stars-and-bars; brutal and worth it
- [ ] [1866. Number of Ways to Rearrange Sticks With K Sticks Visible](https://leetcode.com/problems/number-of-ways-to-rearrange-sticks-with-k-sticks-visible/) — Hard — Stirling numbers of the first kind
- [ ] [1467. Probability of a Two Boxes Having The Same Number of Distinct Balls](https://leetcode.com/problems/probability-of-a-two-boxes-having-the-same-number-of-distinct-balls/) — Hard — multinomials + enumeration
- [ ] [96. Unique Binary Search Trees](https://leetcode.com/problems/unique-binary-search-trees/) — Med — Catalan numbers

## Game theory

- [ ] [292. Nim Game](https://leetcode.com/problems/nim-game/) — Easy — the mod-4 argument
- [ ] [486. Predict the Winner](https://leetcode.com/problems/predict-the-winner/) — Med — **minimax interval DP template**
- [ ] [877. Stone Game](https://leetcode.com/problems/stone-game/) — Med — same DP; also the parity proof
- [ ] [1140. Stone Game II](https://leetcode.com/problems/stone-game-ii/) — Med — state `(i, M)`, suffix sums
- [ ] [1406. Stone Game III](https://leetcode.com/problems/stone-game-iii/) — Hard — take 1-3, score difference
- [ ] [1510. Stone Game IV](https://leetcode.com/problems/stone-game-iv/) — Hard — win/lose DP over square moves
- [ ] [1563. Stone Game V](https://leetcode.com/problems/stone-game-v/) — Hard — interval DP with a split
- [ ] [1686. Stone Game VI](https://leetcode.com/problems/stone-game-vi/) — Med — greedy by combined value
- [ ] [1690. Stone Game VII](https://leetcode.com/problems/stone-game-vii/) — Med — interval DP on difference
- [ ] [1872. Stone Game VIII](https://leetcode.com/problems/stone-game-viii/) — Hard — prefix sums + suffix max DP
- [ ] [464. Can I Win](https://leetcode.com/problems/can-i-win/) — Med — memoised game state as a bitmask
- [ ] [375. Guess Number Higher or Lower II](https://leetcode.com/problems/guess-number-higher-or-lower-ii/) — Med — minimax over intervals
- [ ] [913. Cat and Mouse](https://leetcode.com/problems/cat-and-mouse/) — Hard — retrograde analysis / BFS over game states with draws
- [ ] [1728. Cat and Mouse II](https://leetcode.com/problems/cat-and-mouse-ii/) — Hard — same, on a grid with a turn budget

# Interview Questions — phase2_combinatorics

_Firm-attributed counting questions. Count cleanly and most probability puzzles fall out. Day 3 prepares these._

- "How many 5-card poker hands are there? How many are a full house?" — SIG (Day 3)
- "How many ways to seat 8 people around a round table?" — Jane Street (Day 3)
- "How many distinct arrangements of the letters in MISSISSIPPI?" — Optiver (Day 3)
- "You distribute 10 identical shares among 4 desks; how many ways?" — IMC (Day 3)
- "In a room of 23 people, what's the probability two share a birthday? Why so high?" — Jane Street / Five Rings (Day 3)
- "How many integers from 1 to 100 are divisible by 3 or 5?" — DRW (Day 3)
- "How many ways to choose a committee of 3 from 10?" — Common across all firms (Day 3)
- "How many binary strings of length 8 have exactly three 1s?" — Akuna (Day 3)
- "How many paths from the bottom-left to top-right of a 4×4 grid moving only up/right?" — Jump (Day 3)
- "Ten people shake hands with everyone once. How many handshakes?" — Optiver (Day 3)
- "How many ways can 6 people pair off into 3 pairs?" — SIG (Day 3)
- "What's the coefficient of x³y² in (x+y)⁵?" — Wolverine (Day 3)
- "You have a bag of 5 red and 3 blue balls; draw 3. How many ways to get exactly 2 red?" — Citadel Securities (Day 3)
- "Prove that among any 13 people, at least two share a birth month." (pigeonhole) — Five Rings (Day 3)
- "How many ways to make $1 using pennies, nickels, dimes, and quarters?" — DE Shaw (Day 3)
- "How many diagonals does a convex n-gon have?" — Flow Traders (Day 3)
- "Five letters go into five addressed envelopes at random. How many ways leave NO letter in its correct envelope?" — Two Sigma (Day 3) (derangements: D₅ = 44)
- "Roll three dice. How many of the 216 outcomes show at least one 6?" — HRT (Day 3) (complement: 216 − 5³ = 91)
- "How many integers from 1 to 100 are divisible by 2, 3, or 5?" — QRT (Day 3) (inclusion-exclusion over three sets: 74)
- "Give a committee argument that C(n,k) = C(n−1,k−1) + C(n−1,k)." — Old Mission (Day 3) (condition on whether a fixed person is on the committee)
- "Seat 8 people around a round table if two specific people must sit together. How many ways?" — DRW (Day 3) (glue the pair: 2 · 6! = 1440)
- "Split 12 distinct players into three labeled teams of 4. How many ways? What if the teams are unlabeled?" — Akuna (Day 3) (12!/(4!4!4!) = 34650; unlabeled ÷ 3! = 5775)
- "What's C(8,0) + C(8,1) + … + C(8,8), and why?" — Jane Street (Day 3) (every subset of 8 elements: 2⁸ = 256)
- "On a 4×4 grid, how many up/right lattice paths never cross above the diagonal?" — Jump (Day 3) (Catalan number C₄ = 14)

**Habit to build:** always ask "does order matter?" (perm vs comb) and "is 'at least one' easier as its complement?" before computing.

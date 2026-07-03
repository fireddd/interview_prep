# Interview Questions — phase7_brainteasers_games

_Firm-attributed brainteasers and betting/game-theory puzzles. Name the technique (invariant, symmetry, casework, work backwards, parity) before you compute; for sizing, reach for Kelly. Days 12–13 prepare these._

## Brainteasers (Day 12)

- "Three ants sit on the corners of a triangle and each walks to an adjacent corner. What's the probability none collide?" — Optiver (Day 12)
- "You break a stick at two random points. What's the probability the three pieces form a triangle?" — Jane Street (Day 12)
- "100 lockers, 100 people; person k toggles every k-th locker. Which lockers are open at the end?" — IMC (Day 12)
- "You have 2 eggs and a 100-floor building. Find the highest safe floor in the fewest worst-case drops." — SIG (Day 12)
- "100 prisoners and a light switch: they can strategize once, then are taken to a room with a bulb one at a time forever. How do they prove all have visited?" — Jane Street (Day 12)
- "Twelve coins, one is counterfeit (heavier or lighter, you don't know which). Find it and its type in 3 weighings on a balance." — DE Shaw (Day 12)
- "Keep admitting people until two share a birthday. What's the expected number admitted?" — Five Rings (Day 12)
- "Two players alternately place identical coins on a round table, no overlaps; last to move wins. Who wins and how?" — DRW (Day 12)
- "You have a 3-gallon and a 5-gallon jug and a tap. Measure exactly 4 gallons." — Akuna (Day 12)
- "A 5×5 grid of lights; toggling one flips its neighbors. Prove/say which patterns are reachable." (parity/linear algebra) — Citadel Securities (Day 12)
- "There are 25 horses and a 5-lane track, no clock. Minimum races to find the top 3?" (7) — Jump (Day 12)
- "A frog at the bottom of a well jumps up 3 ft and slips 2 ft each cycle; the well is 30 ft. When does it escape?" — Wolverine (Day 12)

## Betting & Game Theory (Day 13)

- "You have a 60% chance of winning an even-money bet. What fraction of your bankroll do you wager?" (20%, full Kelly) — SIG (Day 13)
- "Why wouldn't you bet more than the Kelly fraction if your edge is real?" (growth falls, ruin risk rises; zero growth at 2×Kelly) — Jane Street (Day 13)
- "A game costs $X to play and pays out on a coin-flip schedule — what's it worth, and would you pay $X?" (expected value vs. price; St. Petersburg framing) — Optiver (Day 13)
- "Five pirates rank-ordered must divide 100 gold coins; each proposes in turn and all vote, majority (proposer breaks ties) or the proposer walks the plank. What's the split?" (98/0/1/0/1) — Akuna (Day 13)
- "Everyone picks a number 0–100; the winner is closest to 2/3 of the average. What do you pick and why?" (iterated dominance → 0) — Citadel Securities (Day 13)
- "What's the value of Matching Pennies, and how should each player play?" (0; 50/50 mixed) — Five Rings (Day 13)

**Habit to build:** for a puzzle, say the technique out loud (invariant / symmetry / casework / work-backwards / parity) before computing. For a bet, compute the edge, then size with Kelly (`f* = p − q/b`) — and remember that over-betting is punished far more than under-betting.

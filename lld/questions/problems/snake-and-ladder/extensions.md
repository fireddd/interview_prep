# Extensions — Snake and Ladder

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Bounce-back finish *(SDE-1)*

**Ask.** The two shipped finish rules are the extremes: you either freeze at the top of the
board until you roll the exact number, or any big enough roll wins. Most printed boards use the
middle rule — you walk up to the last square and the surplus walks you back down. Add it.

**Requirements.**
1. `97 + 5` on a hundred-square board lands on 98, not 100 and not 97.
2. An exact roll still wins.
3. A bounce that would carry the token off the front of a very small board must not produce a
   square below 1.
4. No change to `Game` or `Board`.

**Contract delta.** None. `FinishRule.advance` keeps its signature and stays pure.

**Why this tier.** `FinishRule` is the seam and it already has two implementations, so the third
is a drop-in. The thinking is in the *ordering the contract already fixes*: the finish rule
computes the square, then `Board.resolve` fires. Bounce onto square 98 of the classic board and
the snake there takes you to 78 — implement the bounce inside `resolve` and that disappears.

Solution: [`extension_1_bounce_back.py`](extension_1_bounce_back.py)

## Extension 2 — Shields *(Senior)*

**Ask.** Players can hold shields. A shield absorbs one snake bite and is consumed doing it.
Ladders are never blocked and an unused shield is never spent.

**Requirements.**
1. A player standing on a snake head with a shield stays where they landed; the observer stream
   must report that no jump fired.
2. Consumption is exactly once per bite, and only for snakes.
3. Three maximum rolls in a row cancels the turn — the contract calls it a rollback, so a
   shield spent earlier *in that turn* must come back with the position.
4. A spend inside a turn that ends normally is final, however many turns follow.
5. A game where nobody holds a shield must be identical to the base game, move for move.

**Contract delta.** Real, and worth stating out loud. `Board` promises to be "immutable in
practice and safe to share across any number of concurrent games", and `resolve` promises to be
pure. A warded board spends a shield as a side effect and has to know whose turn it is, so it is
bound to exactly one game — construction takes a callable back to that game, which is the
visible price. `resolve` stays O(1) and still applies at most one jump.

**Why this tier.** The feature is a dictionary; the invariant is not. Rollback has to cover
every effect a turn produced, so the ledger must be keyed by turn number — the cancellation
arrives *after* the spend it reverses, and nothing else ties the two together. It also forces
you to notice that no single seam is enough: `resolve` is where the decision has to happen and
the observer stream is the only thing that knows a turn was cancelled.

Solution: [`extension_2_power_ups.py`](extension_2_power_ups.py)

## Extension 3 — Board generator with a finish guarantee *(Staff)*

**Ask.** Ship a generator: "give me a random 50-square board with six snakes and six ladders
that always finishes and takes about twenty rolls". Say precisely what each of those three
promises means.

**Requirements.**
1. Generated boards are always finishable — not usually, always — and prove it by construction
   rather than by simulation.
2. Report the expected number of rolls, and be explicit about what the number is exact for.
3. An unsatisfiable band is refused, not approximated.
4. Handle dice other than a fair d6, including ones with gaps in their support.
5. Do not let the generator emit a board whose printed layout implies chaining the engine will
   not perform.

**Contract delta.** `generate_board` returns a plain `Board`, so nothing downstream changes.
Layered on top of the constructor's local checks: reachable-to-finish (exact), all jump
endpoints distinct, and an expected length inside the band under a named rule set.
`expected_turns` returns `math.inf` for an unfinishable board rather than raising — infinite is
the value, not an error.

**Why this tier.** Every line of code here is undergraduate material; deciding what the
generator is allowed to promise is not.

**The tension.** Three of them, and they pull different ways. (1) `Board` validates jumps
*locally*, so a board with snake heads on 94–99 is perfectly legal and can never be finished —
the generator must add a global reachability guarantee the constructor cannot express. (2)
`Dice` is a sampler, not a distribution: `roll()` and `max_roll` are all there is, and widening
the interface would force a PMF on implementations that have none, so the model estimates the
PMF by sampling and the guarantee becomes "exact given the estimated PMF". (3) Worst, the
expectation is a Markov chain over squares *only* if a turn is one roll. The shipped rules grant
an extra roll on the maximum and roll the whole turn back after three, which makes the true
state `(turn-start square, current square, consecutive maximums)` — a state space coupled to
house rules that are configuration, not model. I refuse that coupling: the published number is
exact for a named reference rule set, and the size of the gap to the real rules is *measured*
(the demo shows real games running ~44% shorter) rather than hand-waved. Quoting one number
without naming the rule set is the failure mode.

Solution: [`extension_3_board_generator.py`](extension_3_board_generator.py)

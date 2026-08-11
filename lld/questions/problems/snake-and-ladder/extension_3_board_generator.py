"""Extension 3 (Staff) — Generating boards that are guaranteed finishable and roughly fair.

The ask is "give me a random board that is legal, always finishable, and takes about 30 turns".
Two of those three can be promised exactly. The third cannot, and deciding what to say instead
is the whole extension.

**Tension 1 — legality is not finishability.** `Board` validates each jump locally: on the
board, not starting on the last square, no two jumps from one square. It cannot see that a
board with snake heads on all of 94..99 can never be finished under `ExactFinish`, because the
only squares you can roll to 100 from are exactly those. That board is legal, constructible,
and hangs until `GameStalledError`. So the generator adds a *global* guarantee the constructor
cannot: from square 0, the last square is reachable, and every square reachable from 0 can
still reach the last square — no reachable dead ends. That is checked by two BFS passes over
the roll support and it is exact.

**Tension 2 — `Dice` is a sampler, not a distribution.** The interface is `roll()` and
`max_roll`. An analytic model needs a probability mass function, and there is no way to ask for
one. Widening the interface would force every implementation to declare a distribution it may
not have (a networked or hardware dice cannot). So: use `pmf()` when a dice offers it, and
otherwise **estimate it by sampling**, which downgrades the model from exact to exact-given-an-
estimated-PMF. The sampled PMF is honest about what it can see — for `CrookedDice` it correctly
finds zero mass on the odd faces, which is what makes the unfinishable-board verdict correct.

**Tension 3 — the expectation is exact for a rule set nobody plays.** Expected turns is an
absorbing Markov chain over the squares only if a turn is one roll. The shipped `GameRules`
grants another roll on the maximum and *rolls the whole turn back* after three of them, so the
real state is `(square at the start of the turn, square now, consecutive maximums)`: the chain
is over ~3N² states and, worse, it is coupled to house rules that are configuration rather than
model. I refuse that trade. The published guarantee is:

    expected turns is exact for the reference rule set (one roll per turn, no extra rolls),
    given the dice PMF; under any other house rules it is an estimate, and the direction of
    the error is measured, not assumed.

The demo measures it: extra turns make real games materially shorter than the model says, so
the band the generator accepts is a band *in reference-rule turns*, and callers who play with
sixes-roll-again are told to expect fewer. Quoting one number and hiding the rule set is the
failure mode here.

Client contract delta: `generate_board` returns a plain `Board`, so nothing downstream changes.
New guarantees layered on top of the constructor's: reachable-to-finish (exact), no jump
endpoint shared with any other jump's endpoint — which also means no chain can form, matching
`resolve`'s documented refusal to chain — and an expected length inside the requested band
under the stated reference rules. `expected_turns` returns `math.inf` rather than raising for a
board that cannot be finished, because "infinite" is the honest answer, not an error.

    python3 problems/snake-and-ladder/extension_3_board_generator.py
"""
from __future__ import annotations

import math
import random
from collections import deque
from typing import Iterable, Mapping, Sequence

from solution import (
    Board,
    CrookedDice,
    Dice,
    ExactFinish,
    FinishRule,
    Game,
    GameRules,
    GameStalledError,
    Jump,
    JumpKind,
    Player,
    SnakeAndLadderError,
    StandardDice,
    classic_board,
)


class UngeneratableBoardError(SnakeAndLadderError):
    """No board meeting the constraints was found within the attempt budget."""


# ---------------------------------------------------------------------------
# The dice, as a distribution rather than a sampler
# ---------------------------------------------------------------------------


def dice_pmf(dice: Dice, rng: random.Random, samples: int = 20_000) -> dict[int, float]:
    """The roll distribution. Exact if the dice declares one, estimated by sampling otherwise.

    Sampling is the concession that keeps `Dice` a one-method interface. The estimate is
    unbiased and the support is exactly right for anything with a finite face set, which is
    what the reachability guarantee actually depends on — a face that exists with probability
    1/6 and a face that exists with probability 1/1000 are both simply "reachable".
    """
    declared = getattr(dice, "pmf", None)
    if callable(declared):
        return dict(declared())
    counts: dict[int, int] = {}
    for _ in range(samples):
        value = dice.roll()
        counts[value] = counts.get(value, 0) + 1
    return {face: n / samples for face, n in sorted(counts.items())}


# ---------------------------------------------------------------------------
# Exact structure: can this board be finished at all?
# ---------------------------------------------------------------------------


def _step(board: Board, finish: FinishRule, square: int, roll: int) -> int:
    """One roll, using the very components the turn loop uses, in the documented order."""
    return board.resolve(finish.advance(square, roll, board.size))[0]


def reachable_from_start(board: Board, faces: Iterable[int], finish: FinishRule) -> set[int]:
    faces = list(faces)
    seen, queue = {0}, deque([0])
    while queue:
        square = queue.popleft()
        if square == board.size:
            continue
        for roll in faces:
            nxt = _step(board, finish, square, roll)
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def is_finishable(board: Board, faces: Iterable[int], finish: FinishRule) -> bool:
    """Exact: the last square is reachable, and no reachable square is a dead end.

    The second half is the part `Board`'s constructor cannot check and the part that makes the
    Markov solve well posed — a reachable dead end would give an infinite expectation and a
    singular linear system.
    """
    faces = list(faces)
    forward = reachable_from_start(board, faces, finish)
    if board.size not in forward:
        return False
    can_finish = {board.size}
    changed = True
    while changed:  # backwards closure; the graph is tiny, so a fixed point is cheap enough
        changed = False
        for square in forward:
            if square in can_finish:
                continue
            if any(_step(board, finish, square, r) in can_finish for r in faces):
                can_finish.add(square)
                changed = True
    return forward <= can_finish


# ---------------------------------------------------------------------------
# Exact-given-the-PMF: how long does one token take?
# ---------------------------------------------------------------------------


def expected_turns(
    board: Board, pmf: Mapping[int, float], finish: FinishRule | None = None
) -> float:
    """Expected rolls for a lone token to go from square 0 to the last square.

    Absorbing Markov chain, solved exactly by Gaussian elimination over the *reachable*
    transient states: E[s] = 1 + sum_r p(r) E[step(s, r)], with E[last] = 0. Restricting to
    reachable states is what keeps the matrix non-singular; `math.inf` is returned for a board
    that cannot be finished at all, because that is the value, not an error.

    Reference rule set only: one roll per turn. See the module docstring.
    """
    finish = finish or ExactFinish()
    faces = [face for face, p in pmf.items() if p > 0]
    if not is_finishable(board, faces, finish):
        return math.inf

    states = sorted(s for s in reachable_from_start(board, faces, finish) if s != board.size)
    index = {s: i for i, s in enumerate(states)}
    n = len(states)
    rows = [[0.0] * (n + 1) for _ in range(n)]
    for s in states:
        i = index[s]
        rows[i][i] = 1.0
        rows[i][n] = 1.0
        for face, p in pmf.items():
            if p <= 0:
                continue
            nxt = _step(board, finish, s, face)
            if nxt != board.size:
                rows[i][index[nxt]] -= p
    return _solve(rows)[index[0]]


def _solve(rows: list[list[float]]) -> list[float]:
    """Gaussian elimination with partial pivoting. Stdlib only, and n is at most a few hundred."""
    n = len(rows)
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        if abs(rows[pivot][col]) < 1e-12:
            raise SnakeAndLadderError("singular system: the chain has an unreachable absorber")
        rows[col], rows[pivot] = rows[pivot], rows[col]
        inv = 1.0 / rows[col][col]
        for r in range(col + 1, n):
            factor = rows[r][col] * inv
            if factor:
                for c in range(col, n + 1):
                    rows[r][c] -= factor * rows[col][c]
    out = [0.0] * n
    for row in range(n - 1, -1, -1):
        total = rows[row][n] - sum(rows[row][c] * out[c] for c in range(row + 1, n))
        out[row] = total / rows[row][row]
    return out


# ---------------------------------------------------------------------------
# The generator
# ---------------------------------------------------------------------------


def generate_board(
    rng: random.Random,
    size: int = 50,
    snakes: int = 6,
    ladders: int = 6,
    band: tuple[float, float] = (20.0, 30.0),
    pmf: Mapping[int, float] | None = None,
    finish: FinishRule | None = None,
    attempts: int = 400,
) -> tuple[Board, float]:
    """Rejection sampling: propose a legal board, then keep it only if it is finishable and fair.

    Endpoints are drawn without replacement across *all* jumps, so no jump can land on another
    jump's head. That is not decoration: `Board.resolve` applies at most one jump and refuses to
    chain, so a generated board with a ladder into a snake head would read as a chain on paper
    and behave as a stop in play. Making the endpoints disjoint keeps the printed board honest.
    """
    finish = finish or ExactFinish()
    pmf = pmf or {face: 1 / 6 for face in range(1, 7)}
    low, high = band
    playable = list(range(2, size))  # never the start, never the winning square
    needed = 2 * (snakes + ladders)
    if needed > len(playable):
        raise UngeneratableBoardError(f"{needed} distinct squares needed, {len(playable)} exist")

    for _ in range(attempts):
        squares = rng.sample(playable, needed)
        jumps = []
        for i in range(snakes):
            a, b = sorted(squares[2 * i: 2 * i + 2])
            jumps.append(Jump(b, a))  # high to low: a snake
        for i in range(snakes, snakes + ladders):
            a, b = sorted(squares[2 * i: 2 * i + 2])
            jumps.append(Jump(a, b))  # low to high: a ladder
        try:
            board = Board(size, jumps)
        except SnakeAndLadderError:  # pragma: no cover - disjoint squares make this unreachable
            continue
        length = expected_turns(board, pmf, finish)
        if low <= length <= high:
            return board, length
    raise UngeneratableBoardError(f"no board with expected length in {band} after {attempts} tries")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def simulate_solo(board: Board, dice: Dice, finish: FinishRule, rng_games: int) -> float:
    """One token, one roll per turn — the reference rule set the model claims to be exact for."""
    total = 0
    for _ in range(rng_games):
        square, rolls = 0, 0
        while square != board.size:
            square = _step(board, finish, square, dice.roll())
            rolls += 1
        total += rolls
    return total / rng_games


def race_length(board_factory, dice_factory, games: int, **rules: object) -> float:
    """Winner's turn count in a real two-player `Game`, which is a different statistic."""
    total = 0
    for _ in range(games):
        game = Game(
            board_factory(),
            [Player("A"), Player("B")],
            dice_factory(),
            rules=GameRules(**rules),  # type: ignore[arg-type]
        )
        game.play()
        total += game.turns_played
    return total / games


def main() -> None:
    fair = {face: 1 / 6 for face in range(1, 7)}
    finish = ExactFinish()

    # 1. The PMF has to be estimated, because `Dice` will not tell us. It gets it right.
    rng = random.Random(7)
    estimated = dice_pmf(StandardDice(random.Random(1)), rng)
    assert set(estimated) == {1, 2, 3, 4, 5, 6}
    assert all(abs(p - 1 / 6) < 0.01 for p in estimated.values()), estimated
    crooked = dice_pmf(CrookedDice(random.Random(2)), rng)
    assert set(crooked) == {2, 4, 6}, crooked
    print(f"sampled PMF: fair d6 -> {sorted(estimated)}, crooked -> {sorted(crooked)}")

    # 2. Legal but unfinishable: every square you could roll a 100 from is a snake head.
    trap = Board(100, [Jump(head, 10 + i) for i, head in enumerate(range(94, 100))])
    assert len(trap.snakes) == 6, "the constructor is perfectly happy with this board"
    assert is_finishable(classic_board(), range(1, 7), finish) is True
    assert is_finishable(trap, range(1, 7), finish) is False
    assert expected_turns(trap, fair) == math.inf
    stalled = Game(trap, [Player("A"), Player("B")], StandardDice(random.Random(3)),
                   rules=GameRules(turn_cap=400))
    try:
        stalled.play()
    except GameStalledError as exc:
        print(f"legal board, snake heads on 94-99: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("that board cannot be finished")

    # 3. The crooked-dice stall is a property of the pair, not of either alone.
    odd = Board(11)
    assert is_finishable(odd, [1, 2, 3, 4, 5, 6], finish) is True
    assert is_finishable(odd, sorted(crooked), finish) is False
    assert expected_turns(odd, crooked) == math.inf
    print("11 squares: finishable with a fair d6, provably not with even-only dice")

    # 4. The model is exact for the reference rules — checked against 4000 simulated walks.
    model = expected_turns(classic_board(), fair)
    measured = simulate_solo(classic_board(), StandardDice(random.Random(11)), finish, 4000)
    error = abs(model - measured) / model
    print(f"classic board: model {model:.2f} rolls, simulated {measured:.2f}, error {error:.1%}")
    assert 35.0 < model < 45.0, model
    assert error < 0.03, (model, measured)

    # 5. ...and it is only exact for those rules. Turning the house rules back on moves the
    #    number well outside the sampling error, which is exactly why the guarantee names them.
    plain = race_length(classic_board, lambda: StandardDice(random.Random(21)), 200,
                        extra_turn_on_max=False)
    house = race_length(classic_board, lambda: StandardDice(random.Random(21)), 200)
    print(f"two-player race: {plain:.1f} turns under reference rules, {house:.1f} with sixes "
          f"rolling again")
    assert house < plain * 0.85, (plain, house)
    #    And a race is not a solo walk either: the winner is the minimum of two runs.
    assert plain / 2 < model, (plain, model)

    # 6. Generated boards: finishable by construction, and inside the requested band.
    rng = random.Random(2024)
    lengths = []
    for _ in range(8):
        board, length = generate_board(rng, size=50, snakes=6, ladders=6, band=(18.0, 24.0))
        assert is_finishable(board, range(1, 7), finish), "generator must never emit a trap"
        assert 18.0 <= length <= 24.0, length
        heads = {j.start for j in board.snakes + board.ladders}
        tails = {j.end for j in board.snakes + board.ladders}
        assert heads.isdisjoint(tails), "no jump may land on another jump's head"
        assert len(board.snakes) == 6 and len(board.ladders) == 6
        lengths.append(length)
    print(f"8 generated 50-square boards: expected length "
          f"{min(lengths):.1f}-{max(lengths):.1f} rolls, all finishable")

    # 7. The band is a real constraint: an impossible one is refused rather than approximated.
    try:
        generate_board(random.Random(5), size=50, snakes=6, ladders=6, band=(2.0, 3.0),
                       attempts=40)
    except UngeneratableBoardError as exc:
        print(f"asking for a 2-3 roll board: {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("no 50-square board finishes in three rolls on average")

    # 8. A generated board's model tracks its simulation, same as the hand-made one.
    board, length = generate_board(random.Random(99), size=50, snakes=5, ladders=5,
                                   band=(15.0, 35.0))
    measured = simulate_solo(board, StandardDice(random.Random(77)), finish, 4000)
    assert abs(length - measured) / length < 0.05, (length, measured)
    snake_bites = sum(1 for j in board.snakes if j.kind is JumpKind.SNAKE)
    print(f"generated board ({snake_bites} snakes): model {length:.2f}, simulated {measured:.2f}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

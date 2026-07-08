"""
Day 12: Brainteasers — The Techniques That Crack Them
=====================================================

Quant firms do not ask brainteasers to test whether you have memorized the
answer to "ants on a triangle." They ask them to watch you *think out loud* under
pressure. The good news: almost every classic puzzle yields to one of five
reusable techniques. Learn the techniques, not the answers.

    1. INVARIANTS      — find a quantity that never changes; the answer lives in
                         what the process cannot touch.
    2. SYMMETRY        — if the setup treats several outcomes identically, their
                         probabilities are equal; exploit that to skip algebra.
    3. CASEWORK        — partition into disjoint, exhaustive cases and count each.
                         The art is choosing a partition that makes each case easy.
    4. WORKING BACKWARDS — start from the goal/last step and reason toward the
                         start (dynamic programming, minimax, egg drops).
    5. PARITY          — track odd/even (or mod k). Half of all "is it possible?"
                         puzzles are secretly a coloring/parity argument.

The move in an interview is: say which technique you are reaching for and why,
*then* compute. A clean 1/4 with a one-line symmetry argument beats a correct
number with no explanation.

Below, each canonical puzzle is solved by reasoning AND — where a random process
is involved — confirmed by a seeded Monte-Carlo simulation, so you can see the
argument and the empirical frequency agree.

What you will be able to do after this lesson:
    - Name and apply the five core brainteaser techniques.
    - Solve ants-on-a-triangle, broken-stick, lockers, two-egg-drop, birthday
      sharing, and coin-weighing from first principles.
    - Sanity-check any probabilistic answer with a quick simulation.

Interview checkpoints:
    - "Three ants on a triangle — P(no collision)?" (1/4, symmetry)
    - "Break a stick at two random points — P(triangle)?" (1/4, casework/geometry)
    - "100 lockers toggled by divisors — which stay open?" (perfect squares)
    - "Two eggs, 100 floors — worst-case drops to find the breaking floor?" (14)
    - "Twelve coins, one fake — find it in 3 weighings." (information / casework)
"""

import random


# ─────────────────────────────────────────────────────────────────────
# TECHNIQUE 1 & 2: SYMMETRY — ants on a triangle
# ─────────────────────────────────────────────────────────────────────

def ants_triangle_no_collision_prob():
    """
    Three ants sit on the three vertices of a triangle. Each independently and
    simultaneously walks along one of the two edges leaving its vertex (so each
    picks clockwise or counter-clockwise with prob 1/2).

    Reasoning (symmetry): the ants avoid ALL collisions iff they all agree on a
    direction — all clockwise, or all counter-clockwise. Any mismatch forces two
    ants onto the same edge, heading at each other. Two "good" outcomes out of
    2^3 = 8 equally likely direction assignments:

        P(no collision) = 2 / 8 = 1/4.
    """
    return 2 / 8


def simulate_ants_triangle(trials, seed=12):
    """Each ant picks +1 (CW) or -1 (CCW). No collision iff all three match."""
    rng = random.Random(seed)
    no_collision = 0
    for _ in range(trials):
        dirs = [rng.choice((-1, 1)) for _ in range(3)]
        if dirs[0] == dirs[1] == dirs[2]:
            no_collision += 1
    return no_collision / trials


# ─────────────────────────────────────────────────────────────────────
# TECHNIQUE 3: CASEWORK / GEOMETRY — broken stick forms a triangle
# ─────────────────────────────────────────────────────────────────────

def broken_stick_triangle_prob():
    """
    Break a unit stick at two independent uniform points into three pieces. What
    is P(the pieces form a triangle)?

    Reasoning (triangle inequality + geometry): let the two cut points be x, y in
    [0,1]. A triangle exists iff no piece exceeds 1/2 (each side must be less than
    the sum of the other two, i.e. < 1/2). Plot (x,y) on the unit square and shade
    the region where all three pieces are < 1/2 — it is two small triangles whose
    total area is 1/4. So P = 1/4.
    """
    return 1 / 4


def simulate_broken_stick(trials, seed=13):
    """Cut at two uniform points; triangle iff every piece < 1/2."""
    rng = random.Random(seed)
    ok = 0
    for _ in range(trials):
        a, b = sorted((rng.random(), rng.random()))
        pieces = (a, b - a, 1 - b)
        if max(pieces) < 0.5:
            ok += 1
    return ok / trials


# ─────────────────────────────────────────────────────────────────────
# TECHNIQUE 1: INVARIANTS / DIVISOR COUNTING — the 100 lockers
# ─────────────────────────────────────────────────────────────────────

def open_lockers(n=100):
    """
    100 lockers, all closed. Person k (k=1..100) toggles every k-th locker.
    Which lockers are open at the end?

    Reasoning (count divisors): locker L is toggled once per divisor of L. It ends
    OPEN iff it was toggled an ODD number of times, i.e. iff L has an odd number of
    divisors. Divisors pair up (d, L/d) EXCEPT when L is a perfect square (the
    middle divisor sqrt(L) is unpaired). So exactly the perfect squares stay open:
    1, 4, 9, 16, 25, 36, 49, 64, 81, 100 — that's 10 lockers (floor(sqrt(100))).
    """
    lockers = [False] * (n + 1)          # index 0 unused
    for k in range(1, n + 1):
        for L in range(k, n + 1, k):
            lockers[L] = not lockers[L]
    return [L for L in range(1, n + 1) if lockers[L]]


# ─────────────────────────────────────────────────────────────────────
# TECHNIQUE 4: WORKING BACKWARDS / DP — the two-egg drop problem
# ─────────────────────────────────────────────────────────────────────

def two_egg_min_worst_case(floors=100):
    """
    You have 2 identical eggs and a building of `floors` floors. An egg breaks if
    dropped from floor >= some unknown threshold T (and survives below). Minimize
    the WORST-CASE number of drops needed to determine T with certainty.

    Reasoning (working backwards): if your first egg's drops are spaced so that
    each successive gap shrinks by one, the total worst case stays flat. With d
    the max number of drops, the first drop should be at floor d, then d + (d-1),
    then + (d-2), ... The building is covered once d + (d-1) + ... + 1 >= floors,
    i.e. d(d+1)/2 >= floors. For 100 floors, d = 14 (since 14*15/2 = 105 >= 100).

    We confirm with exact DP: E[f, e] = min over first-drop floor x of
        1 + max( E[x-1, e-1]        # egg breaks: search below with one fewer egg
               , E[f-x, e] )         # egg survives: search the f-x floors above
    with E[0, e] = 0 and E[f, 1] = f (must go one-by-one with a single egg).
    """
    # dp[e][f] = worst-case drops with e eggs and f floors.
    INF = float("inf")
    dp = [[0] * (floors + 1) for _ in range(3)]
    for f in range(floors + 1):
        dp[1][f] = f                     # one egg -> linear scan
    for e in (2,):
        for f in range(1, floors + 1):
            best = INF
            for x in range(1, f + 1):
                worst = 1 + max(dp[e - 1][x - 1], dp[e][f - x])
                best = min(best, worst)
            dp[e][f] = best
    return dp[2][floors]


def two_egg_closed_form(floors=100):
    """Smallest d with d(d+1)/2 >= floors."""
    d = 0
    while d * (d + 1) // 2 < floors:
        d += 1
    return d


# ─────────────────────────────────────────────────────────────────────
# BIRTHDAY SHARING — expected number of people until a shared birthday
# ─────────────────────────────────────────────────────────────────────

def expected_people_until_shared_birthday(days=365):
    """
    Keep admitting people one at a time. What is the EXPECTED number of people
    admitted until (and including) the first one who shares a birthday with
    someone already in the room?

    Reasoning: let N be that count. E[N] = sum_{k>=0} P(N > k), and P(N > k) is the
    probability the first k people all have distinct birthdays:

        P(all k distinct) = 365/365 * 364/365 * ... * (365-k+1)/365.

    Summing these "survival" probabilities gives E[N] ≈ 24.6 for 365 days (a bit
    above the famous 23 for a 50% collision — expectation and median differ).
    """
    prob_distinct = 1.0
    expected = 0.0
    k = 0
    while prob_distinct > 1e-15 and k <= days:
        expected += prob_distinct        # add P(N > k)
        prob_distinct *= (days - k) / days
        k += 1
    return expected


def simulate_people_until_shared_birthday(trials, days=365, seed=14):
    """Admit people until one repeats a birthday; average the count."""
    rng = random.Random(seed)
    total = 0
    for _ in range(trials):
        seen = set()
        count = 0
        while True:
            count += 1
            bday = rng.randrange(days)
            if bday in seen:
                break
            seen.add(bday)
        total += count
    return total / trials


# ─────────────────────────────────────────────────────────────────────
# TECHNIQUE 3: CASEWORK / INFORMATION — coin-weighing (12 coins, 1 fake)
# ─────────────────────────────────────────────────────────────────────

def coin_weighing_max_coins(weighings=3):
    """
    You have a balance scale (3 outcomes per use: left heavy, right heavy, equal).
    Among the coins exactly one is counterfeit and differs in weight (you do NOT
    know if it is heavier or lighter). How many coins can you fully resolve —
    identify the fake AND whether it's heavy or light — in `weighings` weighings?

    Reasoning (information counting): each weighing has 3 outcomes, so w weighings
    distinguish at most 3^w outcomes. Each candidate coin carries TWO hypotheses
    (heavy or light), so n coins produce 2n outcomes to separate. We need
    3^w >= 2n, giving n <= (3^w - 1)/2 (the -1 handles the "all genuine" corner /
    reference need). For w = 3: n <= (27-1)/2 = 13 in theory; the clean, fully
    general adaptive solution handles n = 12. That is why the classic puzzle is
    "12 coins in 3 weighings."
    """
    return (3 ** weighings - 1) // 2


# A concrete, verified 3-weighing scheme for 12 coins. Each coin gets a signed
# "code" over the 3 weighings: code[j] = +1 (coin on LEFT pan in weighing j),
# -1 (RIGHT pan), or 0 (off the scale). The codes are chosen so that (a) every
# weighing is balanced 4-vs-4, and (b) no code is the negation of another. That
# second property is what lets a single fake reveal BOTH its identity and its
# direction: the observed outcome pattern equals direction * code(fake), which
# points to a unique (coin, heavy/light).
_COIN_CODES = [
    (0, 0, 1),   # coin 0
    (0, 1, -1),  # coin 1
    (0, 1, 0),   # coin 2
    (0, 1, 1),   # coin 3
    (1, -1, 0),  # coin 4
    (1, -1, 1),  # coin 5
    (1, 0, -1),  # coin 6
    (-1, 0, 0),  # coin 7
    (-1, 0, -1), # coin 8
    (-1, -1, 1), # coin 9
    (1, 1, 0),   # coin 10
    (-1, -1, -1),# coin 11
]


def twelve_coin_weighings():
    """Return the 3 weighings as (left_coins, right_coins) from the code table."""
    weighings = []
    for j in range(3):
        left = [c for c in range(12) if _COIN_CODES[c][j] == 1]
        right = [c for c in range(12) if _COIN_CODES[c][j] == -1]
        weighings.append((left, right))
    return weighings


def solve_twelve_coins(fake_index, heavy):
    """
    Concrete verifier for the classic 12-coin / 3-weighing procedure. `fake_index`
    in 0..11 is the counterfeit; `heavy` True if it weighs more, else less. Runs
    the fixed 3-weighing scheme above and decodes the outcome pattern, returning
    (found_index, found_heavy). Confirms the information bound is achievable: all
    24 (coin, heavy/light) cases are resolved in exactly 3 weighings.
    """
    def true_weigh(left, right):
        """-1/0/+1 = left pan lighter / balanced / left pan heavier."""
        w = [1.0] * 12
        w[fake_index] = 1.1 if heavy else 0.9
        ls, rs = sum(w[i] for i in left), sum(w[i] for i in right)
        return (ls > rs) - (ls < rs)

    pattern = tuple(true_weigh(left, right)
                    for (left, right) in twelve_coin_weighings())

    # Decode: pattern == +code(c) => coin c is heavy; == -code(c) => c is light.
    for c in range(12):
        code = _COIN_CODES[c]
        if pattern == code:
            return (c, True)
        if pattern == tuple(-x for x in code):
            return (c, False)
    return (None, None)


# ─────────────────────────────────────────────────────────────────────
# DEMOS
# ─────────────────────────────────────────────────────────────────────

def demo_ants():
    print("Demo 1: Ants on a triangle (SYMMETRY)")
    p = ants_triangle_no_collision_prob()
    sim = simulate_ants_triangle(200_000)
    print(f"  Reasoning: all-CW or all-CCW -> 2/8 = {p:.4f}")
    print(f"  Simulation (200k trials):        {sim:.4f}")
    assert abs(sim - p) < 0.01, "sim should match 1/4"
    print("  OK: symmetry argument confirmed.")


def demo_broken_stick():
    print("Demo 2: Broken stick forms a triangle (CASEWORK/GEOMETRY)")
    p = broken_stick_triangle_prob()
    sim = simulate_broken_stick(300_000)
    print(f"  Reasoning: all pieces < 1/2 -> area 1/4 = {p:.4f}")
    print(f"  Simulation (300k trials):              {sim:.4f}")
    assert abs(sim - p) < 0.01, "sim should match 1/4"
    print("  OK: geometry argument confirmed.")


def demo_lockers():
    print("Demo 3: 100 lockers (INVARIANTS / divisor parity)")
    open_ones = open_lockers(100)
    squares = [i * i for i in range(1, 11)]
    print(f"  Open lockers: {open_ones}")
    print(f"  Perfect squares <=100: {squares}")
    assert open_ones == squares, "open lockers must be the perfect squares"
    print(f"  OK: {len(open_ones)} stay open (odd # of divisors <=> perfect square).")


def demo_two_egg():
    print("Demo 4: Two-egg drop, 100 floors (WORKING BACKWARDS / DP)")
    dp = two_egg_min_worst_case(100)
    cf = two_egg_closed_form(100)
    print(f"  Exact DP worst-case drops:      {dp}")
    print(f"  Closed form (min d: d(d+1)/2>=100): {cf}")
    assert dp == cf == 14, "should be 14"
    print("  OK: 14 worst-case drops (decreasing-gap strategy).")


def demo_birthday():
    print("Demo 5: Expected people until a shared birthday")
    ev = expected_people_until_shared_birthday(365)
    sim = simulate_people_until_shared_birthday(200_000)
    print(f"  Reasoning: sum of survival probs = {ev:.3f}")
    print(f"  Simulation (200k trials):          {sim:.3f}")
    assert abs(sim - ev) < 0.1, "sim should match ~24.6"
    print("  OK: E[N] ~ 24.6 (vs. 23 for the 50%-collision median).")


def demo_coins():
    print("Demo 6: Coin weighing (INFORMATION / casework)")
    n = coin_weighing_max_coins(3)
    print(f"  3 weighings, 3 outcomes each -> 3^3=27 signals; n <= (27-1)/2 = {n}.")
    print("  A fixed 3-weighing scheme resolves the classic 12 coins completely.")
    # Verify the adaptive resolver on every (coin, heavy/light) instance.
    all_ok = True
    for coin in range(12):
        for heavy in (True, False):
            found_coin, found_heavy = solve_twelve_coins(coin, heavy)
            if (found_coin, found_heavy) != (coin, heavy):
                all_ok = False
    print(f"  Resolver identified all 24 (coin, heavy/light) cases: {all_ok}")
    assert all_ok, "12-coin resolver must handle every case"
    print("  OK: information bound and constructive solution agree.")


if __name__ == "__main__":
    print("Day 12: Brainteasers — The Techniques That Crack Them")
    print("=" * 72)
    demo_ants(); print()
    demo_broken_stick(); print()
    demo_lockers(); print()
    demo_two_egg(); print()
    demo_birthday(); print()
    demo_coins()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. INVARIANTS: 100 lockers -> divisor parity -> only perfect squares
     stay open. Look for a quantity the process cannot change.
  2. SYMMETRY: 3 ants avoid collision only if they all agree on a direction ->
     2/8 = 1/4. Equal-by-symmetry outcomes skip the algebra.
  3. CASEWORK/GEOMETRY: broken stick -> triangle iff every piece < 1/2 ->
     shaded area = 1/4. Choose the partition that makes each case trivial.
  4. WORKING BACKWARDS: two-egg drop -> decreasing gaps -> 14 for 100 floors.
     DP from the goal beats forward guessing.
  5. INFORMATION/PARITY: 3 weighings give 3^3 signals; 12 coins with unknown
     heavy/light fit because 2n <= 27. Count outcomes before you weigh.
  6. ALWAYS sanity-check a probabilistic answer with a quick simulation.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Crack, "Heard on the Street: Quantitative Questions from Wall Street
#   Job Interviews" — the canonical trading-desk brainteaser collection
#   with worked probability and logic solutions (book).
# - Mosteller, "Fifty Challenging Problems in Probability with Solutions"
#   — birthday, matching, and geometric-probability classics (book).
# - Zhou, "A Practical Guide to Quantitative Finance Interviews" — the
#   invariant / symmetry / casework toolkit applied to interviews (book).
# =============================================================================

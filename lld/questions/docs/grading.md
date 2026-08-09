# Grading: levels, dimensions, and bands

Every problem README ends with **Expectations by level** and a **Self-review rubric**. This
document defines what those mean, so ninety rubrics stay comparable instead of each inventing
its own scale.

## Why grade at all

Reading a reference solution teaches you the design. It does not tell you whether *your* attempt
would have passed. Without that, practice has no feedback loop — you read, you nod, you learn
less than you think. The rubric exists to make your own attempt falsifiable.

Score yourself **before** reading `solution.py`. Scoring afterwards measures reading comprehension.

## Levels

Levels describe the bar an interviewer holds you to, not years of experience.

| Level | The question being asked |
|---|---|
| **SDE-1** | Does it work, and is the domain modelled with objects rather than dicts and flags? |
| **Senior** | Does it stay correct under edge cases and concurrency, and does the next requirement cost one class instead of one rewrite? |
| **Staff** | Did you find the requirement that is ambiguous, under-specified, or self-contradictory — and say so before implementing it? |

The jump from SDE-1 to Senior is **correctness under pressure**. The jump from Senior to Staff is
**judgment about the problem itself**. Most candidates who stall at Senior write fine code and
never question the spec.

The **client contract** in each problem is fixed across all three. Every level satisfies the same
external behaviour; what changes is what you build behind it. That separation is deliberate — it
lets you attempt a problem twice at different bars and compare, without the target moving.

## The eight dimensions

Every rubric scores the same eight dimensions, 0–2 each, weighted per problem. Weights sum to 18,
so the maximum is 36 on every problem and scores are comparable across the repo.

| # | Dimension | 0 | 1 | 2 |
|---|---|---|---|---|
| 1 | **Domain modelling** | dicts, tuples, boolean flags | classes with clear responsibilities | closed state sets as enums, invalid states unrepresentable |
| 2 | **Correctness under edge cases** | happy path only | obvious edges handled | the problem's *named* hard case handled (see each README) |
| 3 | **Concurrency / atomicity** | unsynchronized shared state | one coarse lock, correct | correct + stated lock discipline, or a defended single-thread choice |
| 4 | **Complexity** | linear scans where a structure was needed | right structure, bound unstated | right structure + stated per-operation bound |
| 5 | **Extensibility** | `if/elif` on type | behaviour isolated behind an interface | new variant is a new class, zero edits to existing code |
| 6 | **API hygiene** | mutable internals escape | snapshots returned | snapshots + precise exception types + no ambiguous returns |
| 7 | **Testability** | untestable; sleeps, wall clock, globals | dependencies injected | injected + tests assert invariants, not implementation |
| 8 | **Judgment** | took every requirement literally | asked about one ambiguity | named the spec's real conflict and proposed a resolution |

Dimension 8 is the one that separates senior candidates and the one self-review is worst at. Be
honest: you only score 2 if you wrote the ambiguity down **before** you saw the solution.

## Bands

Bands are set by level, not by problem — a passing Staff answer is a strong SDE-1 answer.

| Score /36 | SDE-1 | Senior | Staff |
|---|---|---|---|
| 30–36 | strong hire | strong hire | strong hire |
| 24–29 | strong hire | hire | hire |
| 18–23 | hire | lean hire | lean hire |
| 12–17 | lean hire | no hire | no hire |
| < 12 | no hire | no hire | no hire |

### Gates

The total is weighted, so it can be bought. Six strong dimensions and two zeros lands in the same
cell as eight decent ones, and those are not the same interview. Apply these before reading the
table — a gate caps the band, it never raises it.

- **A zero on dimension 2 (correctness) caps you at `no hire`**, at every level. The problem's
  named hard case is the problem. Everything else is commentary on code that does not work.
- **On a problem with real contention, a zero on dimension 3 caps you at `lean hire`.** Silent
  concurrency is the single most common gap, and a design that never mentions two callers racing
  has not been finished. A defended single-threaded choice scores 2, not 0 — the gate is for
  saying nothing, not for choosing simplicity.
- **Staff requires a 2 on dimension 8.** Naming the spec's real conflict is not a bonus at Staff,
  it is the level. Without it, cap at `hire` no matter what the total says.
- **Senior requires at least a 1 on dimension 5.** An `if/elif` on type from someone who has been
  asked to extend it twice is the whole senior signal, inverted.

If a gate fires, write down which one. "Strong on modelling, gated at lean hire for unaddressed
contention" is a useful note to yourself; a bare 27/36 is not.

## Using it

1. Read the README through **Requirements**. Stop before **Core abstractions**.
2. Write down, in one line each: the ambiguity you would raise, and the hard case you expect to
   break your design. This is your dimension-8 evidence and you cannot backfill it.
3. Implement against the **Client contract** section. The boundary is binding; internals are yours,
   and what you build behind it is what the level bands actually measure.
4. Run the problem's asserts.
5. Score all eight dimensions, apply the gates, then read `solution.py` and re-score honestly.

A 6-point gap between your two scores is normal. A 15-point gap means you were grading your
intentions rather than your code.

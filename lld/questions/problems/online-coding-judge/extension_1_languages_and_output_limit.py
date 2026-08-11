"""Extension 1 (SDE-1): an interactive-problem language and an OUTPUT_LIMIT_EXCEEDED verdict.

What this adds
--------------
Two things that drop into seams `solution.py` already exposes, with zero core changes:

1. `RUST` and `JAVA` — new `Language` values. `Language` is a frozen dataclass whose
   `time_multiplier` already feeds `Limits.for_language`, so a new language is a *value*, not a
   subclass. Java's 2x budget and mandatory compile step come for free.

2. `OutputLimitChecker` — a `Checker` decorator that refuses output above a byte cap before
   delegating. A program that prints a gigabyte of correct-prefixed garbage is not "wrong answer
   with a long diff"; the judge should say so specifically. Because `Checker.check` returns a
   bool, the *reason* travels via a per-check record the checker keeps, and the extension reports
   it alongside the verdict rather than pretending `Verdict` has a new member.

3. `bounded_spec` — wraps a `ProgramSpec.behaviour` so a scripted program can be made to flood
   stdout, which is how test 2 gets a realistic subject without touching `SimulatedSandbox`.

Client-contract delta
---------------------
NONE for existing callers. Every existing `Problem`, `Checker`, `Language` and `ScoringPolicy`
behaves identically. New callers may pass `RUST`/`JAVA` anywhere a `Language` is accepted and may
wrap any checker in `OutputLimitChecker(inner, max_bytes=...)`. The wrapper is strictly stricter:
anything it accepts, the inner checker accepted too.

Note on `Verdict`: `Verdict` is a closed set in `solution.py` and its member order *is* the
severity order used by `worst()`. Adding a member would change folding for every existing problem,
so this tier-1 extension deliberately does not. Output overflow surfaces as WRONG_ANSWER with a
distinguishing message, and `OutputLimitChecker.last_reason` tells the caller which it was.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from solution import (
    CPP,
    Checker,
    Judge,
    JudgeService,
    Language,
    Limits,
    Priority,
    Problem,
    ProgramSpec,
    SimulatedSandbox,
    SubtaskScoring,
    TestCase,
    TestGroup,
    TokenChecker,
    Verdict,
)

# ---------------------------------------------------------------------------
# 1. New languages — pure values behind the existing seam
# ---------------------------------------------------------------------------

RUST = Language("rust1.75", needs_compile=True, time_multiplier=1.0)
JAVA = Language("java21", needs_compile=True, time_multiplier=2.0)
GO = Language("go1.22", needs_compile=True, time_multiplier=1.5)


# ---------------------------------------------------------------------------
# 2. Output-limit checker — a Decorator over Checker
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CheckOutcome:
    """Why the last check said what it said. Kept beside the bool because `Checker.check`'s
    signature is part of the contract and this extension does not get to change it."""

    ok: bool
    reason: str
    produced_bytes: int


class OutputLimitChecker(Checker):
    """Reject output above `max_bytes`, then delegate.

    Real judges cap stdout capture in the sandbox itself (see the `Sandbox` docstring's "bounded
    stdout capture" bullet). This is the orchestration-side half: even with a capped capture, the
    judge must decide what a truncated stream *means*, and "silently compare the truncated prefix"
    is the wrong answer — a program that prints the right first line and then loops forever would
    be accepted.
    """

    def __init__(self, inner: Checker, max_bytes: int = 1024) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self._inner = inner
        self.max_bytes = max_bytes
        self.last: CheckOutcome | None = None
        self.overflows = 0

    @property
    def name(self) -> str:
        return f"OutputLimit({self._inner.name}, {self.max_bytes}B)"

    def check(self, produced: str, expected: str, test: TestCase) -> bool:
        size = len(produced.encode("utf-8"))
        if size > self.max_bytes:
            self.overflows += 1
            self.last = CheckOutcome(
                False, f"output limit exceeded: {size}B > {self.max_bytes}B", size
            )
            return False
        ok = self._inner.check(produced, expected, test)
        self.last = CheckOutcome(
            ok, "accepted" if ok else "output differs from expected", size
        )
        return ok


# ---------------------------------------------------------------------------
# 3. A scripted flooder — data, not code the judge evaluates
# ---------------------------------------------------------------------------


def flooding(answer: Callable[[str], str], repeat: int) -> Callable[[str], str]:
    """Turn a correct behaviour into one that prints the right answer `repeat` times."""

    def behaviour(stdin: str) -> str:
        return "\n".join([answer(stdin)] * repeat)

    return behaviour


def _sum_of(stdin: str) -> str:
    return str(sum(int(token) for token in stdin.split()))


def _problem(checker: Checker | None = None) -> Problem:
    return Problem(
        "SUM",
        "Array Sum",
        groups=(
            TestGroup("small", 40, (TestCase("small-0", "1 2", "3", is_sample=True),)),
            TestGroup("large", 60, (TestCase("large-0", "10 20 30", "60"),)),
        ),
        limits=Limits(time_ms=100, memory_kb=65536),
        checker=checker,
    )


def _judge_once(problem: Problem, language: Language, source: str,
                programs: dict[str, ProgramSpec]):
    service = JudgeService(Judge(SimulatedSandbox(programs)), SubtaskScoring())
    submission = service.submit(problem, "ana", language, source, Priority.CONTEST)
    service.start(1)
    service.drain()
    result = service.wait_for(submission.id)
    service.shutdown()
    return result


def main() -> None:
    programs = {
        "sol.rs": ProgramSpec(behaviour=_sum_of, runtime_ms=lambda s: 90),
        "Sol.java": ProgramSpec(behaviour=_sum_of, runtime_ms=lambda s: 150),
        "flood.rs": ProgramSpec(behaviour=flooding(_sum_of, 500)),
    }

    # --- 1. a new language is a value, and its multiplier does real work -----
    base = Limits(time_ms=100, memory_kb=65536)
    assert base.for_language(RUST).time_ms == 100, base.for_language(RUST).time_ms
    assert base.for_language(JAVA).time_ms == 200, base.for_language(JAVA).time_ms
    assert base.for_language(GO).time_ms == 150, base.for_language(GO).time_ms
    print(f"languages: rust {base.for_language(RUST).time_ms}ms, "
          f"go {base.for_language(GO).time_ms}ms, java {base.for_language(JAVA).time_ms}ms "
          f"from one {base.time_ms}ms problem limit")

    # A 150ms Java program is TLE at the raw limit and ACCEPTED at the Java budget. Same source,
    # same tests, different language row.
    plain = _problem()
    as_rust = _judge_once(plain, RUST, "Sol.java", programs)
    as_java = _judge_once(plain, JAVA, "Sol.java", programs)
    assert as_rust.verdict is Verdict.TIME_LIMIT_EXCEEDED, as_rust.verdict
    assert as_rust.score == 0, as_rust.score
    assert as_java.verdict is Verdict.ACCEPTED, as_java.verdict
    assert as_java.score == 100, as_java.score
    print(f"  the 150ms program: {as_rust.verdict.value} at rust's 100ms budget, "
          f"{as_java.verdict.value} at java's 200ms budget — the multiplier is the whole fix")

    # --- 2. the output limit fires before the comparison --------------------
    limiter = OutputLimitChecker(TokenChecker(), max_bytes=64)
    guarded = _problem(checker=limiter)
    flooded = _judge_once(guarded, RUST, "flood.rs", programs)
    assert flooded.verdict is Verdict.WRONG_ANSWER, flooded.verdict
    assert flooded.score == 0, flooded.score
    assert limiter.overflows == 2, limiter.overflows  # both tests flooded
    assert limiter.last is not None
    # "60" x500 joined by newlines = 1000 + 499 bytes; the small test produced 999.
    assert limiter.last.produced_bytes == 1499, limiter.last.produced_bytes
    assert limiter.last.reason == "output limit exceeded: 1499B > 64B", limiter.last.reason
    print(f"  checker: {limiter.name} -> {limiter.last.reason}; the flooder is "
          f"{flooded.verdict.value}, not a {limiter.last.produced_bytes}-byte diff")

    # Under a plain TokenChecker the same flood is still wrong, but for a different reason — the
    # wrapper is strictly stricter, never more permissive.
    plain_flood = _judge_once(_problem(checker=TokenChecker()), RUST, "flood.rs", programs)
    assert plain_flood.verdict is Verdict.WRONG_ANSWER, plain_flood.verdict
    assert TokenChecker().check("3", "3", TestCase("t", "", "3")) is True
    assert limiter.check("3", "3", TestCase("t", "", "3")) is True
    assert limiter.last is not None and limiter.last.ok is True
    assert limiter.last.produced_bytes == 1, limiter.last.produced_bytes
    print("  short correct output passes both checkers identically — the wrapper only subtracts")

    # --- 3. the sample-vs-hidden leak rule still holds through the wrapper --
    detail = {t.test_id: t.message for g in flooded.groups for t in g.tests}
    assert detail["small-0"].startswith("expected '3', got"), detail["small-0"]
    assert detail["large-0"] == "output differs from expected", detail["large-0"]
    print(f"  hidden test message is still {detail['large-0']!r} — no test data leaked")

    # --- 4. every existing language keeps its behaviour ---------------------
    cpp_run = _judge_once(plain, CPP, "sol.rs", programs)
    assert cpp_run.verdict is Verdict.ACCEPTED and cpp_run.score == 100, cpp_run.score
    assert base.for_language(CPP).time_ms == 100
    print("  cpp17 unchanged: zero core edits, three new languages, one new checker")

    print("extension 1 ok")


if __name__ == "__main__":
    main()

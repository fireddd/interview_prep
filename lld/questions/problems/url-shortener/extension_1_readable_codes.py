"""Extension 1 (SDE-1) — Codes you can read down a phone line and print on a poster.

Two complaints from the same product manager. Support keeps taking calls where `sho.rt/l1I0O5`
was typed as `sho.rt/1lI0Os` — base62 contains several groups of glyphs that are the same shape in
most fonts. And marketing found a code that folded to a word they will not put on a billboard,
because 62^6 codes contain every four-letter string you can imagine.

The whole point of this extension is that it costs you *nothing* in the service. `CodeStrategy` is
already the seam, so a house style is a strategy that wraps another strategy and re-mints until the
candidate passes. It works over sequential, scrambled, sharded or hashed ids without knowing which
one it has. If you found yourself editing `Base62.ALPHABET`, `_allocate`, or adding a `while
is_ugly(code)` inside `UrlShortener`, the Strategy seam was not being used — and changing the
alphabet in `Base62` would have silently broken `decode`, `unscramble` and every code already
issued.

Client contract delta: none. `shorten` still returns a unique, immediately resolvable code, and
the service still sees at most `MAX_ATTEMPTS` candidates because the re-minting happens inside one
`next_code` call. What does change is a fact about the system rather than the API: this is
rejection sampling, so the usable keyspace is 53^6 rather than 62^6 (~2.6x fewer codes, still
2.2e10) and only (53/62)^6 ~ 39% of draws are accepted, which costs ~2.6 draws per code. Both are
cheap at any realistic link volume, and both are numbers you should be able to state rather than
discover in production when the draw budget runs out.

    python3 problems/url-shortener/extension_1_readable_codes.py
"""
from __future__ import annotations

from solution import (
    Base62,
    CodeStrategy,
    HashBase62,
    ScrambledBase62,
    ShortenerError,
    UrlShortener,
    FakeClock,
)


class HouseStyleCodes(CodeStrategy):
    """Decorator over any `CodeStrategy`: draw again until the code is fit to publish.

    Two independent rules, both worth stating out loud:

    * **Confusables.** `0/O`, `1/l/I`, `5/S`, `8/B` are the groups people mistype when a code is
      read aloud or copied off print. Dropping one of each costs 9 of 62 symbols.
    * **Blocklist on the *folded* code.** Checking the raw string is theatre: `Fr4ud` reads as the
      word it is meant to read as. Fold case and undo the obvious digit-for-letter substitutions
      before matching, or the filter only stops the people who were not trying.

    `draws` has to be sized against the acceptance rate, not guessed. Rejecting 9 symbols leaves
    (53/62)^6 ~ 39% of six-character codes acceptable, so 32 draws fail with probability 0.61^32,
    about 1 in 3e6 links — and the failure is a loud `ShortenerError` rather than a bad code.
    """

    name = "house-style"
    CONFUSABLE = frozenset("0O1lI5S8B")
    LEET = str.maketrans({"4": "a", "3": "e", "7": "t", "9": "g", "6": "b", "2": "z"})
    BLOCKED = ("fraud", "scam", "hack", "spam")

    def __init__(self, inner: CodeStrategy, *, draws: int = 32) -> None:
        self._inner = inner
        self._draws = draws
        self.rejected = 0

    @classmethod
    def fold(cls, code: str) -> str:
        return code.lower().translate(cls.LEET)

    @classmethod
    def is_acceptable(cls, code: str) -> bool:
        if cls.CONFUSABLE & set(code):
            return False
        folded = cls.fold(code)
        return not any(word in folded for word in cls.BLOCKED)

    def next_code(self, url: str, attempt: int) -> str:
        # The service's own retry budget is for *collisions*. House style is our problem, so it is
        # resolved inside one call — and `attempt` is threaded through so a hash strategy keeps
        # producing genuinely different digests rather than the same rejected one forever.
        for draw in range(self._draws):
            candidate = self._inner.next_code(url, attempt * self._draws + draw)
            if self.is_acceptable(candidate):
                return candidate
            self.rejected += 1
        raise ShortenerError(
            f"{self._draws} draws from {self._inner.name} all violated house style"
        )


class FixedCodes(CodeStrategy):
    """Test double: hands out a scripted list so the filter's behaviour is observable."""

    name = "fixed"

    def __init__(self, codes: list[str]) -> None:
        self._codes = codes

    def next_code(self, url: str, attempt: int) -> str:
        return self._codes[min(attempt, len(self._codes) - 1)]


def main() -> None:
    # -- the filter itself ---------------------------------------------------------------
    assert HouseStyleCodes.is_acceptable("aWcDeF") is True
    assert HouseStyleCodes.is_acceptable("aWcDe0") is False, "zero/oh"
    assert HouseStyleCodes.is_acceptable("xIxxxx") is False, "capital-eye/ell/one"
    assert HouseStyleCodes.fold("Fr4ud7") == "fraudt", HouseStyleCodes.fold("Fr4ud7")
    assert HouseStyleCodes.is_acceptable("Fr4ud7") is False, "leetspeak must fold before matching"
    assert HouseStyleCodes.is_acceptable("hAckXY") is False
    print("filter: 0/O, 1/l/I, 5/S, 8/B rejected; blocklist matched on the folded code")

    # -- scripted strategy: exactly which candidates were skipped ------------------------
    scripted = HouseStyleCodes(FixedCodes(["0Oops1", "Fr4udX", "gWjKmT"]), draws=3)
    assert scripted.next_code("https://example.com", 0) == "gWjKmT"
    assert scripted.rejected == 2, scripted.rejected
    print(f"scripted mint skipped {scripted.rejected} candidates and settled on 'gWjKmT'")

    # -- over the real default strategy, end to end --------------------------------------
    clock = FakeClock()
    style = HouseStyleCodes(ScrambledBase62())
    svc = UrlShortener(strategy=style, clock=clock)
    codes = [
        svc.shorten(f"https://example.com/p/{i}", owner="marketing").code for i in range(300)
    ]
    assert len(codes) == len(set(codes)) == 300, "still collision-free"
    offenders = [c for c in codes if not HouseStyleCodes.is_acceptable(c)]
    assert offenders == [], offenders
    assert all(len(c) == 6 for c in codes), "shape is unchanged: still six base62 characters"
    assert svc.resolve(codes[0]) == "https://example.com/p/0", "and they still resolve"
    assert svc.collisions == 0, svc.collisions
    draws_per_code = (style.rejected + 300) / 300
    assert 2.0 < draws_per_code < 3.5, draws_per_code  # the predicted ~1/0.39 = 2.6
    print(
        f"300 links: 0 confusable characters, 0 blocked words, "
        f"{draws_per_code:.2f} draws per code (predicted 2.6), {svc.collisions} collisions"
    )

    # -- and it composes with the hash strategy, whose codes must vary per draw ----------
    hashed_style = HouseStyleCodes(HashBase62(width=7))
    hashed = UrlShortener(strategy=hashed_style, clock=FakeClock())
    a = hashed.shorten("https://example.com/a", owner="alice")
    again = hashed.shorten("https://example.com/a", owner="alice", reuse=False)
    assert a.code == again.code, "idempotency of the hash strategy survives the wrapper"
    assert HouseStyleCodes.is_acceptable(a.code), a.code
    print(f"hash strategy stays idempotent under the wrapper: {a.code} twice")

    # -- the honest cost: a narrower alphabet is a smaller keyspace ----------------------
    usable = Base62.BASE - len(HouseStyleCodes.CONFUSABLE)
    assert usable == 53, usable
    shrink = (Base62.BASE**6) / (usable**6)
    assert 2.4 < shrink < 2.7, shrink
    print(f"keyspace: {usable}^6 instead of 62^6 — {shrink:.1f}x fewer codes, still 2.2e10")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

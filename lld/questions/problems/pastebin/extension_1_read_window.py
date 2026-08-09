"""Extension 1 (SDE-1) — Links that expire after they are opened.

"This link works for five minutes once someone opens it." Not five minutes from posting, which
is `TimeToLive` and useless if you paste the URL into a chat nobody reads until tomorrow; and
not one view, which is `BurnAfterReading` and too brutal for a page somebody may refresh. The
clock starts on the first read and not before.

`ExpiryPolicy` is already the seam, and it is deliberately shaped for this: `is_expired` takes
the *paste*, not a timestamp, so a policy may look at `views` as well as the clock. Nothing in
`PasteService`, in `read`, or in the lock changes.

The subtlety worth the twenty lines below: the service evaluates `is_expired` in read-only
contexts too — `list_public()` calls it on every public paste, and does not count a view. A
policy that armed itself the first time it was asked anything would start the countdown when a
stranger loaded the front page. So arming is *provisional*: while `views == 0` the policy keeps
sliding the start time forward, and it freezes the moment it first sees `views >= 1`. Because
`is_expired` runs immediately before `read` increments the counter, the frozen value is exactly
the timestamp of the first real read.

Client contract delta: none to any signature. One nuance for callers: `describe().expires_at`
is now `None` for a paste that will certainly expire, because the deadline does not exist yet.
`expires_at` always meant "the deadline, if one is known" — a UI that renders `None` as "never"
was already wrong, and this policy is what makes it visibly wrong.

Where this policy strains the seam, and what I deliberately did not do about it:
`expires_at(created_at)` is handed a timestamp, not the paste, so the policy cannot tell that
the window has opened until something *else* evaluates it. The deadline therefore becomes
visible on the next evaluation of that paste (any read, listing or sweep) rather than the
instant the link is opened — `describe()` on its own will not publish it. The clean fix is to
pass the paste, `expires_at(paste)`, which is the one core change this feature actually wants.
This file does not make it: a Tier-1 extension that has to edit the core has misjudged its seam,
and naming the smell is worth more here than fixing it.

One policy instance per paste. `BurnAfterReading` and `TimeToLive` are stateless and shareable;
this one is not, and that is the price of putting state in a Strategy.

    python3 problems/pastebin/extension_1_read_window.py
"""
from __future__ import annotations

from solution import (
    AnyExpiry,
    ExpiryPolicy,
    FakeClock,
    PasteExpiredError,
    PasteNotFoundError,
    PasteService,
    PastebinError,
    Paste,
    RandomKeyGenerator,
    TimeToLive,
    Visibility,
)


class ExpiresAfterFirstRead(ExpiryPolicy):
    """Dies `seconds` after the first read that succeeds. Unread pastes live forever.

    Safe to evaluate from `list_public` and `purge_expired`: those never increment `views`, so
    they only push the provisional start forward and can never retire a paste nobody opened.
    Every call site is inside the service lock, which is what makes the mutation below safe
    without a lock of its own — a policy shared across two services would need one.
    """

    name = "read-window"

    def __init__(self, seconds: float) -> None:
        if seconds <= 0:
            raise PastebinError("read window must be positive")
        self.seconds = seconds
        self._started_at: float | None = None
        self._armed = False

    def is_expired(self, paste: Paste, now: float) -> bool:
        if paste.views == 0:
            # Might be the check in front of the first real read, might be a listing sweep.
            # Assume the former; a later call that still sees views == 0 corrects it.
            self._started_at = now
            return False
        if not self._armed:
            self._armed = True
            if self._started_at is None:  # first contact was already a counted view
                self._started_at = now
        assert self._started_at is not None
        return now >= self._started_at + self.seconds

    def expires_at(self, created_at: float) -> float | None:
        """No deadline until the link is opened. `AnyExpiry` folds this in correctly: a
        composite reports the nearest deadline that is actually known."""
        if not self._armed or self._started_at is None:
            return None
        return self._started_at + self.seconds


def main() -> None:
    clock = FakeClock()
    svc = PasteService(key_generator=RandomKeyGenerator(seed=11), clock=clock)
    text = "kubectl get pods -n prod\n"

    print("== an unopened link does not age ==")
    key = svc.create(text, author="alice", filename="cmd.txt", expiry=ExpiresAfterFirstRead(60)).key
    assert svc.describe(key).expires_at is None, "no deadline exists before the first read"
    clock.advance(10_000)
    for _ in range(3):
        svc.list_public()  # the front page evaluates every public policy; it must not arm this
        svc.describe(key)
    assert [m.key for m in svc.list_public()] == [key]
    # The whole extension in one line: 10_000 seconds and three listings later, still readable.
    assert svc.read(key) == text, "the window had not started"
    opened_at = clock.now
    print(f"  created t=1000, listed 3x, read at t={opened_at:.0f} and still alive")

    print("== once opened, the deadline exists and is 60s out ==")
    svc.list_public()  # any evaluation publishes the deadline; see the note in the docstring
    meta = svc.describe(key)
    assert meta.expires_at == opened_at + 60, meta.expires_at
    assert meta.views == 1, meta.views
    print(f"  {meta.summary()}")
    clock.advance(59)
    assert svc.read(key) == text, "still inside the window"
    clock.advance(2)
    try:
        svc.read(key)
        raise AssertionError("the window must close")
    except PasteExpiredError as exc:
        print(f"  PasteExpiredError: {exc}")
    try:
        svc.read(key)
        raise AssertionError("an expired paste is reaped on the read that finds it")
    except PasteNotFoundError:
        print("  second attempt: PasteNotFoundError, leaking nothing")

    print("== each paste needs its own policy instance ==")
    other = svc.create("unrelated\n", author="bob", expiry=ExpiresAfterFirstRead(60)).key
    assert svc.read(other) == "unrelated\n", "bob's paste never started its window"
    svc.list_public()
    assert svc.describe(other).expires_at == clock.now + 60
    print(f"  bob's link opened at t={clock.now:.0f}, independent of alice's")

    print("== composite: 5 minutes after posting, or 60s after opening ==")
    clock2 = FakeClock()
    svc2 = PasteService(key_generator=RandomKeyGenerator(seed=5), clock=clock2)
    combined = svc2.create(
        "one-time credential\n",
        author="alice",
        visibility=Visibility.UNLISTED,
        expiry=AnyExpiry([TimeToLive(300), ExpiresAfterFirstRead(60)]),
    )
    born = combined.created_at
    assert svc2.describe(combined.key).expires_at == born + 300, "only the TTL is known yet"
    clock2.advance(120)
    assert svc2.read(combined.key, viewer="bob") == "one-time credential\n"
    opened = clock2.now
    assert svc2.purge_expired() == 0, "an unlisted paste is still evaluated by the sweep"
    assert svc2.describe(combined.key).expires_at == opened + 60, "the read window is now nearer"
    print(f"  deadline moved {born + 300:.0f} -> {opened + 60:.0f} when the link was opened")
    clock2.advance(61)
    try:
        svc2.read(combined.key, viewer="bob")
        raise AssertionError("the read window should win the race")
    except PasteExpiredError as exc:
        print(f"  the read window won: {exc}")

    print("== unopened pastes survive a sweep; opened-and-stale ones do not ==")
    clock3 = FakeClock()
    svc3 = PasteService(key_generator=RandomKeyGenerator(seed=3), clock=clock3)
    fresh = [svc3.create(f"note {i}\n", author="bot", expiry=ExpiresAfterFirstRead(30)).key
             for i in range(5)]
    for key in fresh[:2]:
        svc3.read(key)
    clock3.advance(31)
    reclaimed = svc3.purge_expired()
    assert reclaimed == 2, reclaimed
    assert len(svc3) == 3, len(svc3)
    assert svc3.read(fresh[4]) == "note 4\n", "an unread paste is not swept"
    print(f"  swept {reclaimed} opened pastes, {len(svc3)} unopened ones untouched")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

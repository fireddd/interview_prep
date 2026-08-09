"""Extension 1 (SDE-1) — Slow mode.

A moderator turns on "one message every 30 seconds" for a room. It is the feature every large chat
product ships, and here it is a fifteen-line `MessageInterceptor`: the chain already hands each
interceptor the sender id and the thread id, which is exactly the key a per-room cooldown is
scoped by. `ChatServer`, `Thread`, `Participant` and every other interceptor are untouched.

Two things make this more than a dictionary lookup, and both are about *where in the chain it goes*:

* **Slow mode runs last.** A message rejected by `MaxLengthPolicy` never reaches it, so a typo that
  blows the length cap does not burn the sender's 30 seconds. Ordering in this chain is a wiring
  decision with visible behaviour, which is the whole reason it is explicit at construction.
* **`BlockList` runs before it**, so a shadow-banned sender never sees a slow-mode rejection. If it
  did, slow mode would be an oracle: post twice, and the error you get tells you whether your first
  message was silently dropped. A shadow-ban that can be detected is not a shadow-ban.

It also needs no clock injected. `Message.sent_at` is already stamped by the server's clock before
the chain runs, so the cooldown reads the message's own timestamp and the interceptor has no
dependencies at all.

Client contract delta: none, and specifically nothing new. Rejection is `MessageRejectedError`,
which `send_to_room` already documents as the loud failure the sender is meant to see, and a
rejected message still burns its sequence number — a gap that the contract already declares legal
and that cursors already tolerate.

    python3 problems/chat-room/extension_1_slow_mode.py
"""
from __future__ import annotations

import threading

from solution import (
    BlockList,
    ChatServer,
    EchoBot,
    FakeClock,
    InMemoryClient,
    MaxLengthPolicy,
    MentionAnnotator,
    Message,
    MessageInterceptor,
    MessageRejectedError,
    Presence,
    ProfanityMask,
    direct_thread_id,
)


class SlowMode(MessageInterceptor):
    """One message per sender per thread per `cooldown` seconds. Moderators exempt.

    Keyed by (thread, sender) rather than by sender: slow mode is a property of the room a
    moderator turned it on for, and a cooldown that followed a user across rooms would be a mute.
    """

    def __init__(self, cooldown: float, exempt: frozenset[str] | set[str] = frozenset()) -> None:
        self._cooldown = cooldown
        self._exempt = set(exempt)
        self._last: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()

    def process(self, message: Message) -> Message | None:
        if message.sender_id in self._exempt:
            return message
        key = (message.thread_id, message.sender_id)
        now = message.sent_at  # already stamped by the server's clock; no second time source
        with self._lock:
            last = self._last.get(key)
            if last is not None and now - last < self._cooldown:
                raise MessageRejectedError(
                    f"slow mode in {message.thread_id!r}: wait "
                    f"{self._cooldown - (now - last):.1f}s before posting again"
                )
            self._last[key] = now
        return message

    def exempt(self, user_id: str) -> None:
        self._exempt.add(user_id)


def _rejects(fn, *args, **kwargs) -> str:
    try:
        fn(*args, **kwargs)
    except MessageRejectedError as exc:
        return str(exc)
    raise AssertionError("expected MessageRejectedError")


def main() -> None:
    clock = FakeClock()
    slow = SlowMode(cooldown=30.0, exempt={"mod"})
    server = ChatServer(clock, interceptors=[
        MaxLengthPolicy(120),          # contract violations fail before anything else runs
        BlockList({"spammer"}),        # a shadow-ban must never be observable downstream
        ProfanityMask({"heck"}),
        MentionAnnotator(),
        slow,                          # last: only messages that would actually post pay the cost
    ])

    ada = server.register(InMemoryClient("ada"))
    bob = server.register(InMemoryClient("bob"))
    mod = server.register(InMemoryClient("mod"))
    spammer = server.register(InMemoryClient("spammer"))
    bot = server.register(EchoBot(trigger="bot"))
    for user in (ada, bob, mod, spammer, bot):
        server.set_presence(user.user_id, Presence.ONLINE)

    server.create_room("general")
    server.create_room("random")
    for room in ("general", "random"):
        for user_id in ("ada", "bob", "mod", "spammer", "bot"):
            server.join(user_id, room)

    # --- 1. the cooldown itself -------------------------------------------
    first = server.send_to_room("ada", "general", "morning all")
    assert first is not None
    why = _rejects(server.send_to_room, "ada", "general", "and another thing")
    assert "wait" in why and "general" in why
    assert bob.texts("general")[-1] == "morning all"
    print(f"ada's second message in 'general' refused: {why}")

    # A rejection still burns a sequence number — legal, documented, and visible.
    second = server.send_to_room("bob", "general", "morning")
    assert second is not None and second.seq == first.seq + 2, (first.seq, second.seq)
    print(f"the refused message burned seq {first.seq + 1}; bob's landed at {second.seq} — gaps "
          f"are legal and cursors tolerate them")

    # --- 2. the cooldown is per (thread, sender), not global ---------------
    elsewhere = server.send_to_room("ada", "random", "different room, no wait")
    assert elsewhere is not None
    print(f"same user, different room: accepted at seq {elsewhere.seq} — a global cooldown would "
          f"be a mute, not slow mode")

    dm = server.send_direct("ada", "bob", "quick question")
    assert dm is not None and dm.thread_id == direct_thread_id("ada", "bob")
    dm_why = _rejects(server.send_direct, "ada", "bob", "actually two questions")
    assert direct_thread_id("ada", "bob") in dm_why
    assert server.send_direct("ada", "mod", "unrelated") is not None
    print(f"DM threads are threads: {dm_why}")

    # --- 3. the cooldown expires ------------------------------------------
    clock.now += 31.0
    resumed = server.send_to_room("ada", "general", "back again")
    assert resumed is not None and bob.texts("general")[-1] == "back again"
    print("31s later ada posts again, unblocked")

    # --- 4. chain order: a rejected message must not consume the cooldown --
    clock.now += 31.0
    over = _rejects(server.send_to_room, "ada", "general", "x" * 200)
    assert "exceeds" in over, over
    immediate = server.send_to_room("ada", "general", "sorry, pasted too much")
    assert immediate is not None, "MaxLengthPolicy runs first, so slow mode never saw the long one"
    print(f"over-length message refused by MaxLengthPolicy; ada could retry instantly — "
          f"slow mode sits last on purpose")

    # --- 5. a shadow-banned sender must not be able to detect slow mode ----
    before = len(bob.inbox)
    assert server.send_to_room("spammer", "general", "buy my course") is None
    assert server.send_to_room("spammer", "general", "seriously, buy it") is None
    assert len(bob.inbox) == before, "the room saw nothing"
    print("shadow-banned sender got None twice, never a slow-mode error — BlockList runs first")

    # --- 6. exemptions and the intercept=False path ------------------------
    assert server.send_to_room("mod", "general", "slow mode is on") is not None
    assert server.send_to_room("mod", "general", "30 seconds between messages") is not None
    print("moderator exempt: two messages back to back")

    replies_before = bot.replies
    server.send_to_room("bob", "general", "@bot ping")
    clock.now += 31.0
    server.send_to_room("bob", "general", "@bot ping again")
    assert bot.replies == replies_before + 2, bot.replies
    assert ada.texts("general")[-1] == "you said: @bot ping again"
    print(f"EchoBot replied {bot.replies - replies_before}x in a row: it sends with intercept=False, "
          f"so no bot is ever slow-moded")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()

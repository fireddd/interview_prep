"""Extension 3 — what does undo mean when the inverse does not exist?

What it adds
------------
Commands whose effect leaves the process: `SendEmail`, `UploadFile`, `NotifySubscribers`. Each
declares how far back it can be taken, `GuardedHistory` enforces the declaration, and a `ConsentGate`
is shown the consequences *before* the command runs — including how much of the existing history the
command is about to make permanent.

Client-contract delta
---------------------
This is the extension that renegotiates the contract, so the delta is real.

* `Command.undo` no longer means "restore the state `execute` changed" for every command on the
  stack. For an `ExternalCommand` it means "take the best available action in the reverse
  direction", and the command says which of four kinds that is (`Reversibility`).
* `do()` can now refuse. `GuardedHistory.do` consults a gate first and raises `EffectDeclined`
  without executing or recording anything. The old `UndoManager.do` never asked permission.
* `undo()` can now refuse, and can refuse *permanently*. Below an irreversible entry the history is
  sealed: `SealedHistoryError`, not `NothingToUndoError`, because the entries are still there and
  the difference matters to the client.
* `undo()` can now have external effects of its own, so it is gated too. Undoing an upload deletes
  a remote object; undoing a delivered email sends a correction.

The plain `UndoManager` is untouched and still does all the bookkeeping. Everything here is a
wrapper around it plus commands that fit its existing `Command` seam.
"""

from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable

from solution import (
    Command,
    FakeClock,
    HistoryError,
    InsertText,
    MacroCommand,
    NoMergePolicy,
    NothingToUndoError,
    SetStyle,
    TextDocument,
    UndoManager,
)

# ---------------------------------------------------------------------------
# The world outside the process
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Message:
    to: str
    subject: str
    body: str


class MailServer:
    """Delivery is one-way. There is no `unsend`, which is the entire premise of this file."""

    def __init__(self) -> None:
        self.delivered: list[Message] = []

    def deliver(self, message: Message) -> None:
        self.delivered.append(message)


class Outbox:
    """The grace window, and the only honest cancel in this file.

    Mail sits here until `flush_due()` decides its deadline has passed. Undo inside the window
    removes the message before anybody sees it — a real inverse, because nothing left the process.
    Undo after the window has no inverse to reach for. Same command, two different meanings of
    undo, separated by a clock the test owns.
    """

    def __init__(self, server: MailServer, clock: Callable[[], float], grace: float = 5.0) -> None:
        self._server = server
        self._clock = clock
        self.grace = grace
        self._pending: dict[int, tuple[float, Message]] = {}
        self._next_id = 1

    def enqueue(self, message: Message) -> int:
        handle = self._next_id
        self._next_id += 1
        self._pending[handle] = (self._clock() + self.grace, message)
        return handle

    def is_pending(self, handle: int | None) -> bool:
        return handle in self._pending

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def cancel(self, handle: int) -> bool:
        return self._pending.pop(handle, None) is not None

    def flush_due(self) -> int:
        now = self._clock()
        due = [h for h, (deadline, _) in self._pending.items() if deadline <= now]
        for handle in due:
            self._server.deliver(self._pending.pop(handle)[1])
        return len(due)


class BlobStore:
    """Deleting an object restores the listing. It does not recall the copy somebody downloaded
    while it was up — which is why an upload is *compensable*, not reversible."""

    def __init__(self) -> None:
        self.objects: dict[str, str] = {}
        self.writes = 0
        self.deletes = 0

    def put(self, key: str, data: str) -> None:
        self.objects[key] = data
        self.writes += 1

    def remove(self, key: str) -> None:
        self.objects.pop(key, None)
        self.deletes += 1


class PushService:
    """A phone that buzzed cannot be un-buzzed. No compensating API exists, and inventing one
    ('never mind') would still be a second buzz."""

    def __init__(self) -> None:
        self.pushed: list[str] = []

    def broadcast(self, text: str) -> None:
        self.pushed.append(text)


# ---------------------------------------------------------------------------
# How far back can this go?
# ---------------------------------------------------------------------------


class Reversibility(IntEnum):
    """Ordered worst-last, so a composite's rating is `max` over its children."""

    REVERSIBLE = 0     # a true inverse: memory only
    DEFERRED = 1       # not out the door yet; undo cancels it with no trace
    COMPENSABLE = 2    # gone, but a reverse action exists and is itself visible outside
    IRREVERSIBLE = 3   # no action in the reverse direction exists at all


@dataclass(frozen=True, slots=True)
class Effect:
    """One thing that happens outside this process, in words a person can approve or refuse."""

    kind: str
    target: str
    on_do: str
    on_undo: str
    rating: Reversibility

    def __str__(self) -> str:
        return f"{self.kind} -> {self.target}: {self.on_do} [undo: {self.on_undo}]"


class ExternalCommand(Command):
    """A command whose `execute` is felt outside memory.

    It keeps `Command`'s interface exactly — it goes on the same stack, merges with nothing, and
    the plain `UndoManager` can run it without knowing any of this exists. What it adds is a
    *declaration*: what leaves the process, and what undo can and cannot do about it. The
    declaration is data, so it can be shown to a human before the command runs.
    """

    __slots__ = ()

    @abstractmethod
    def effects(self) -> list[Effect]: ...

    def rating(self) -> Reversibility:
        """Current worst case. Dynamic on purpose: a queued email is `DEFERRED` until it is
        delivered and `COMPENSABLE` after, and nothing about the command object changed in
        between — the clock did."""
        return max((effect.rating for effect in self.effects()), default=Reversibility.REVERSIBLE)


def rate(command: Command) -> Reversibility:
    """A composite is as irreversible as its worst child, recursively.

    This is the Composite's sharp edge: wrapping a broadcast in a `MacroCommand` would otherwise
    launder it into something that looks like an ordinary undo entry. `MacroCommand.children` is
    public, so the check needs no core change.
    """
    if isinstance(command, ExternalCommand):
        return command.rating()
    if isinstance(command, MacroCommand):
        return max((rate(child) for child in command.children), default=Reversibility.REVERSIBLE)
    return Reversibility.REVERSIBLE


def effects_of(command: Command) -> list[Effect]:
    if isinstance(command, ExternalCommand):
        return command.effects()
    if isinstance(command, MacroCommand):
        found: list[Effect] = []
        for child in command.children:
            found.extend(effects_of(child))
        return found
    return []


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------


class SendEmail(ExternalCommand):
    """Queue a message and log it in the document.

    The two halves come apart under undo, which is the demonstration: the receipt line always
    disappears from the document, and whether the message disappears from the world depends
    entirely on whether the outbox still has it.
    """

    __slots__ = ("_outbox", "message", "_handle", "_position", "_receipt", "retracted")
    label = "Send Email"

    def __init__(self, outbox: Outbox, to: str, subject: str, body: str = "") -> None:
        self._outbox = outbox
        self.message = Message(to, subject, body)
        self._handle: int | None = None
        self._position = 0
        self._receipt = f"\n[sent to {to}: {subject}]"
        self.retracted = False

    def execute(self, doc: TextDocument) -> None:
        self._position = len(doc)
        doc.insert(self._position, self._receipt)
        self._handle = self._outbox.enqueue(self.message)
        self.retracted = False

    def undo(self, doc: TextDocument) -> None:
        doc.delete(self._position, len(self._receipt))
        if self._handle is not None and self._outbox.cancel(self._handle):
            return                      # still in the outbox: a genuine inverse, no trace anywhere
        # Already delivered. The best available action in the reverse direction is another message,
        # which the gate has already shown the user and which they approved.
        self._outbox.enqueue(
            Message(self.message.to, f"Retracted: {self.message.subject}",
                    "Please disregard the previous message.")
        )
        self.retracted = True

    def effects(self) -> list[Effect]:
        if self._outbox.is_pending(self._handle):
            return [Effect("email", self.message.to,
                           f"queued {self.message.subject!r}",
                           f"cancelled before delivery (within {self._outbox.grace:g}s)",
                           Reversibility.DEFERRED)]
        if self._handle is None:
            return [Effect("email", self.message.to,
                           f"queue {self.message.subject!r} for delivery",
                           f"cancellable for {self._outbox.grace:g}s, then only by a follow-up",
                           Reversibility.DEFERRED)]
        return [Effect("email", self.message.to,
                       f"delivered {self.message.subject!r}",
                       "sends a retraction message — the recipient sees both",
                       Reversibility.COMPENSABLE)]

    @property
    def footprint(self) -> int:
        return 64 + len(self._receipt) + len(self.message.body)


class UploadFile(ExternalCommand):
    """Publish a blob. Undo deletes it, which restores the listing and not the world."""

    __slots__ = ("_store", "key", "data", "_previous", "_existed")
    label = "Upload"

    def __init__(self, store: BlobStore, key: str, data: str) -> None:
        self._store = store
        self.key = key
        self.data = data
        self._previous: str | None = None
        self._existed = False

    def execute(self, doc: TextDocument) -> None:
        self._previous = self._store.objects.get(self.key)
        self._existed = self._previous is not None
        self._store.put(self.key, self.data)

    def undo(self, doc: TextDocument) -> None:
        if self._existed and self._previous is not None:
            self._store.put(self.key, self._previous)
        else:
            self._store.remove(self.key)

    def effects(self) -> list[Effect]:
        return [Effect("upload", self.key, f"publishes {len(self.data)} bytes",
                       "deletes the object — anyone who already fetched it keeps their copy",
                       Reversibility.COMPENSABLE)]

    @property
    def footprint(self) -> int:
        return 64 + len(self.data) + len(self._previous or "")


class NotifySubscribers(ExternalCommand):
    """The one with no reverse gear."""

    __slots__ = ("_push", "text", "audience")
    label = "Notify Subscribers"

    def __init__(self, push: PushService, text: str, audience: int) -> None:
        self._push = push
        self.text = text
        self.audience = audience

    def execute(self, doc: TextDocument) -> None:
        self._push.broadcast(self.text)

    def undo(self, doc: TextDocument) -> None:
        # Deliberately not "raise NotImplementedError" and not a quiet no-op: this is unreachable,
        # because `GuardedHistory` seals the history at this entry and never pops it.
        raise HistoryError("a broadcast cannot be undone; this entry should have been sealed")

    def effects(self) -> list[Effect]:
        return [Effect("push", f"{self.audience} subscribers", f"buzzes {self.audience} phones",
                       "nothing — there is no unsend",
                       Reversibility.IRREVERSIBLE)]


# ---------------------------------------------------------------------------
# Consent, previewed before anything runs
# ---------------------------------------------------------------------------


class EffectDeclined(HistoryError):
    """The gate said no. Nothing ran, nothing was recorded."""


class SealedHistoryError(HistoryError):
    """Undo hit an irreversible entry. The entries below it still exist and are still correct —
    they are simply unreachable, because reaching them would require crossing something that
    cannot be crossed. Distinct from `NothingToUndoError` on purpose."""


@dataclass(frozen=True, slots=True)
class Preview:
    """Everything a person needs to answer "are you sure?" — before, not after."""

    label: str
    direction: str
    effects: tuple[Effect, ...] = ()
    rating: Reversibility = Reversibility.REVERSIBLE
    seals: int = 0

    def render(self) -> str:
        head = f"{self.direction} {self.label!r} [{self.rating.name}]"
        lines = [f"    - {effect}" for effect in self.effects]
        if self.seals:
            lines.append(f"    - and permanently seals {self.seals} earlier undo "
                         f"entr{'y' if self.seals == 1 else 'ies'}")
        return "\n".join([head, *lines])


ConsentGate = Callable[[Preview], bool]


@dataclass
class RecordingGate:
    """A scriptable stand-in for the confirmation dialog. Records every preview it was shown, so
    the demo can assert on what the user *would have been told*, not just on what happened."""

    answer: Callable[[Preview], bool] = field(default=lambda preview: True)
    seen: list[Preview] = field(default_factory=list)

    def __call__(self, preview: Preview) -> bool:
        self.seen.append(preview)
        return self.answer(preview)

    @property
    def last(self) -> Preview:
        return self.seen[-1]


class GuardedHistory:
    """Wraps an `UndoManager` and answers the question the core cannot: may this happen?

    Composition, not a subclass, and the reason is the contract. `UndoManager.do` promises to
    execute; this class promises to *ask first and maybe refuse*. Those are different promises, and
    a subclass that swapped one for the other would break every caller typed against the parent.
    """

    def __init__(self, manager: UndoManager, gate: ConsentGate) -> None:
        self._m = manager
        self._gate = gate
        self._floor = 0

    # -- introspection -----------------------------------------------------
    @property
    def manager(self) -> UndoManager:
        return self._m

    @property
    def document(self) -> TextDocument:
        return self._m.document

    @property
    def gate(self) -> ConsentGate:
        return self._gate

    @gate.setter
    def gate(self, gate: ConsentGate) -> None:
        """Swappable so an app can raise the bar per context — a scripted batch and an interactive
        session want different answers to the same preview."""
        self._gate = gate

    @property
    def sealed_depth(self) -> int:
        """How many of the oldest undo entries can never be reached again."""
        self._floor = min(self._floor, self._m.undo_depth)
        return self._floor

    @property
    def can_undo(self) -> bool:
        return self._m.undo_depth > self.sealed_depth

    def preview(self, command: Command, direction: str = "run") -> Preview:
        """Describe a command's consequences without running it. This is the whole 'visible before
        it happens' claim, and it is checkable: calling `preview` must leave the world alone."""
        rating = rate(command)
        seals = 0
        if direction == "run" and rating is Reversibility.IRREVERSIBLE:
            seals = self._m.undo_depth - self.sealed_depth
        return Preview(command.label, direction, tuple(effects_of(command)), rating, seals)

    # -- the guarded operations -------------------------------------------
    def do(self, command: Command) -> None:
        rating = rate(command)
        if rating is not Reversibility.REVERSIBLE:
            preview = self.preview(command, "run")
            if not self._gate(preview):
                raise EffectDeclined(f"declined before execution: {command.label}")
        self._m.do(command)
        if rating is Reversibility.IRREVERSIBLE:
            # The barrier. Everything at or below this entry is now unreachable, which the user was
            # told about in the preview *before* approving it.
            self._floor = self._m.undo_depth

    def undo(self) -> Command:
        top = self._m.peek_undo()
        if top is None:
            raise NothingToUndoError("nothing to undo")
        if self._m.undo_depth <= self.sealed_depth:
            raise SealedHistoryError(
                f"{self._m.undo_depth} entr"
                f"{'y is' if self._m.undo_depth == 1 else 'ies are'} sealed behind "
                f"{top.label!r}, which cannot be undone"
            )
        rating = rate(top)
        if rating is Reversibility.COMPENSABLE:
            # Undo itself is now an outbound action. It gets the same consent as `do`.
            if not self._gate(self.preview(top, "undo")):
                raise EffectDeclined(f"declined the compensating action for {top.label}")
        return self._m.undo()

    def redo(self) -> Command:
        top = self._m.peek_redo()
        if top is not None and rate(top) is not Reversibility.REVERSIBLE:
            if not self._gate(self.preview(top, "redo")):
                raise EffectDeclined(f"declined before re-execution: {top.label}")
        command = self._m.redo()
        if rate(command) is Reversibility.IRREVERSIBLE:
            self._floor = self._m.undo_depth
        return command


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    clock = FakeClock()
    server, store, push = MailServer(), BlobStore(), PushService()
    outbox = Outbox(server, clock, grace=5.0)

    # --- 0. the lie, stated plainly ---------------------------------------
    # A bare UndoManager will happily undo a send. The document goes back; the world does not.
    naive_doc = TextDocument("draft\n")
    naive = UndoManager(naive_doc, policy=NoMergePolicy(), clock=clock)
    naive_mail = MailServer()
    naive_outbox = Outbox(naive_mail, clock, grace=0.0)
    naive.do(SendEmail(naive_outbox, "board@example.com", "Q3 numbers"))
    clock.tick(1.0)
    naive_outbox.flush_due()
    assert len(naive_mail.delivered) == 1, naive_mail.delivered
    naive.undo()
    assert naive_doc.text == "draft\n", naive_doc.text
    assert len(naive_mail.delivered) == 1, "the mail is still delivered"
    print(f"unguarded undo: document restored to {naive_doc.text!r} and the board still has "
          f"{len(naive_mail.delivered)} email — undo restored memory, not the world")

    # --- 1. the guarded setup ---------------------------------------------
    doc = TextDocument("release notes\n")
    gate = RecordingGate()
    history = GuardedHistory(UndoManager(doc, policy=NoMergePolicy(), clock=clock), gate)

    history.do(InsertText(len(doc), "v2.0\n"))
    assert len(gate.seen) == 0, "a memory-only command must not prompt"
    print(f"a purely in-memory edit ran with {len(gate.seen)} prompts")

    # --- 2. preview does not touch the world -------------------------------
    pending = SendEmail(outbox, "ops@example.com", "Deploy starting")
    look = history.preview(pending)
    assert look.rating is Reversibility.DEFERRED, look.rating
    assert look.seals == 0, look.seals
    assert len(server.delivered) == 0 and outbox.pending_count == 0
    print("preview before approval:")
    print(look.render())

    # --- 3. inside the grace window, undo is a real cancel ----------------
    history.do(pending)
    assert len(gate.seen) == 1, gate.seen
    assert doc.text.endswith("[sent to ops@example.com: Deploy starting]"), doc.text
    clock.tick(2.0)                                  # still inside the 5s window
    assert outbox.flush_due() == 0
    history.undo()
    assert len(server.delivered) == 0, server.delivered
    assert doc.text == "release notes\nv2.0\n", doc.text
    print(f"undo inside the {outbox.grace:g}s window cancelled the send outright: "
          f"{len(server.delivered)} delivered, text={doc.text!r}")

    # --- 4. outside the window, undo becomes a visible compensation -------
    sent = SendEmail(outbox, "ops@example.com", "Deploy starting")
    history.do(sent)
    clock.tick(10.0)
    assert outbox.flush_due() == 1
    assert len(server.delivered) == 1, server.delivered
    assert rate(sent) is Reversibility.COMPENSABLE, rate(sent)
    before_prompts = len(gate.seen)
    history.undo()
    assert len(gate.seen) == before_prompts + 1, "undoing a delivered send must ask first"
    assert gate.last.direction == "undo", gate.last.direction
    assert sent.retracted is True
    clock.tick(10.0)
    outbox.flush_due()
    assert len(server.delivered) == 2, server.delivered
    assert server.delivered[1].subject == "Retracted: Deploy starting", server.delivered[1]
    print("the same command, ten seconds later:")
    print(gate.last.render())
    print(f"  approved -> the recipient now has {len(server.delivered)} messages: "
          f"{[m.subject for m in server.delivered]}")

    # --- 5. refusing the compensation leaves the entry on the stack -------
    upload = UploadFile(store, "release/v2.0.zip", "PK" * 40)
    history.do(upload)
    assert store.objects["release/v2.0.zip"].startswith("PK")
    depth_before = history.manager.undo_depth
    stubborn = RecordingGate(answer=lambda preview: preview.direction != "undo")
    history.gate = stubborn
    try:
        history.undo()
        raise AssertionError("the declined compensation should have raised")
    except EffectDeclined as exc:
        print(f"declined: {exc}")
    assert history.manager.undo_depth == depth_before, history.manager.undo_depth
    assert store.deletes == 0 and "release/v2.0.zip" in store.objects
    print(f"  refusing left the object up ({store.writes} writes, {store.deletes} deletes) and the "
          f"entry undoable (depth {history.manager.undo_depth})")
    history.gate = gate
    history.undo()
    assert store.deletes == 1 and "release/v2.0.zip" not in store.objects
    print(f"  approving deleted it: objects now {sorted(store.objects)}")

    # --- 6. refusing a send means nothing ran at all ----------------------
    refusing = RecordingGate(answer=lambda preview: False)
    history.gate = refusing
    text_before, depth_before = doc.text, history.manager.undo_depth
    try:
        history.do(SendEmail(outbox, "everyone@example.com", "Oops"))
        raise AssertionError("expected the gate to refuse")
    except EffectDeclined as exc:
        print(f"declined: {exc}")
    assert doc.text == text_before, doc.text
    assert history.manager.undo_depth == depth_before, history.manager.undo_depth
    assert len(refusing.seen) == 1 and refusing.last.direction == "run"
    print(f"  nothing executed and nothing recorded: depth {history.manager.undo_depth}, "
          f"text unchanged")
    history.gate = gate

    # --- 7. the irreversible one announces its cost first -----------------
    broadcast = NotifySubscribers(push, "v2.0 is live", audience=5000)
    look = history.preview(broadcast)
    assert look.rating is Reversibility.IRREVERSIBLE
    assert look.seals == history.manager.undo_depth, (look.seals, history.manager.undo_depth)
    assert len(push.pushed) == 0, "previewing must not broadcast"
    print("preview of the irreversible action, shown before approval:")
    print(look.render())

    history.do(broadcast)
    assert push.pushed == ["v2.0 is live"], push.pushed
    assert history.sealed_depth == history.manager.undo_depth, history.sealed_depth
    assert history.can_undo is False
    try:
        history.undo()
        raise AssertionError("undo must refuse to cross the broadcast")
    except SealedHistoryError as exc:
        print(f"sealed: {exc}")
    print(f"  the entries are still on the stack (depth {history.manager.undo_depth}) and "
          f"{history.sealed_depth} of them are unreachable — the manager is not lying about "
          f"either number")

    # --- 8. later work is still undoable, down to the barrier -------------
    history.do(InsertText(len(doc), "shipped\n"))
    history.do(SetStyle("status", "released"))
    assert history.can_undo is True
    history.undo()
    history.undo()
    assert doc.text.endswith("v2.0\n"), doc.text
    assert doc.style("status") is None, doc.styles
    print(f"work after the barrier undid normally ({history.manager.undo_depth} entries left, all "
          f"sealed); can_undo={history.can_undo}")
    try:
        history.undo()
        raise AssertionError("expected the seal again")
    except SealedHistoryError:
        print("  and the next undo hits the barrier again, as it must")

    # --- 9. a macro cannot launder an irreversible child ------------------
    fresh_push = PushService()
    fresh = GuardedHistory(UndoManager(TextDocument("x"), policy=NoMergePolicy()), gate)
    disguised = MacroCommand("Publish release", [
        InsertText(1, "y"),
        NotifySubscribers(fresh_push, "hidden inside a macro", audience=12),
    ])
    look = fresh.preview(disguised)
    assert look.rating is Reversibility.IRREVERSIBLE, look.rating
    assert len(look.effects) == 1 and look.effects[0].kind == "push"
    print("a macro is rated by its worst child:")
    print(look.render())
    fresh.do(disguised)
    assert fresh_push.pushed == ["hidden inside a macro"]
    try:
        fresh.undo()
        raise AssertionError("the macro is irreversible and must be sealed")
    except SealedHistoryError as exc:
        print(f"sealed: {exc}")
    assert fresh.document.text == "xy", fresh.document.text
    print(f"  the memory half of the macro stays applied ({fresh.document.text!r}) rather than "
          f"being half-undone — a partially reversed macro would be worse than none")

    # --- 10. redo re-runs the outside world, so it is gated too -----------
    counting = RecordingGate()
    replay = GuardedHistory(UndoManager(TextDocument(), policy=NoMergePolicy()), counting)
    blob = BlobStore()
    replay.do(UploadFile(blob, "a.txt", "hello"))
    replay.undo()                                    # prompt 2: the compensating delete
    assert blob.objects == {}, blob.objects
    replay.redo()                                    # prompt 3: re-uploading is an outbound action
    assert blob.objects == {"a.txt": "hello"}, blob.objects
    assert [p.direction for p in counting.seen] == ["run", "undo", "redo"], counting.seen
    assert blob.writes == 2 and blob.deletes == 1, (blob.writes, blob.deletes)
    print(f"upload/undo/redo asked {len(counting.seen)} times "
          f"({[p.direction for p in counting.seen]}) and cost the store "
          f"{blob.writes} writes + {blob.deletes} deletes for one visible object")

    print("extension 3 ok")


if __name__ == "__main__":
    main()

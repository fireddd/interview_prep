"""Collaborative Editor — operational transformation over insert/delete, with real convergence.

Central abstraction: `transform(a, b)` rewrites operation `a` so that applying it after `b` yields
the same document as applying `b` after `a`. Everything else — the client's outstanding buffer,
the server's total-order history, cursor tracking and undo — is built on that one function and on
its list form, `transform_sequences`.

Patterns: Command (Operation hierarchy with apply/inverse), Strategy (InsertTieBreaker), Observer
(server broadcast to replicas), Memento-free undo via inverse-and-transform. Convergence (TP1) is
asserted exhaustively over randomised concurrent pairs, not asserted by prose.
"""

from __future__ import annotations

import random
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from typing import Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class EditorError(Exception):
    """Base class for every failure this module raises."""


class InvalidPositionError(EditorError):
    """Raised when an operation addresses a position outside the document."""


class UnknownReplicaError(EditorError):
    """Raised when the server is asked about a site it has never seen."""


class RevisionError(EditorError):
    """Raised when a submission names a base revision the server cannot serve."""


class NothingToUndoError(EditorError):
    """Raised when undo is called past the beginning of a replica's local history."""


# ---------------------------------------------------------------------------
# Operations — the Command hierarchy
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Operation(ABC):
    """An intention, not a diff: 'insert this text at this offset', 'delete this character'.

    `site` is part of the operation because concurrent inserts at the same offset need a total
    order that every replica computes identically, and the site id is the only value all replicas
    agree on without talking to each other.
    """

    pos: int
    site: str

    @abstractmethod
    def apply(self, text: str) -> str: ...

    @abstractmethod
    def inverse(self) -> list[Operation]:
        """The ops that undo this one, valid on the document immediately after it was applied."""

    @property
    def is_noop(self) -> bool:
        return False


@dataclass(frozen=True, slots=True)
class Insert(Operation):
    text: str

    def apply(self, text: str) -> str:
        if not 0 <= self.pos <= len(text):
            raise InvalidPositionError(f"insert at {self.pos} into a document of {len(text)}")
        return text[: self.pos] + self.text + text[self.pos:]

    def inverse(self) -> list[Operation]:
        # Deleting `len(text)` times at the same offset removes exactly what was inserted.
        return [Delete(self.pos, self.site, char) for char in self.text]

    def __repr__(self) -> str:
        return f"Ins({self.pos},{self.text!r},{self.site})"


@dataclass(frozen=True, slots=True)
class Delete(Operation):
    """Deletes exactly one character, and remembers which one so it can be inverted.

    Unit deletes are a deliberate simplification of the transform: a ranged delete concurrent with
    an insert *inside* the range has to split into two operations, and splitting is where most
    hand-written OT implementations get subtly wrong. A selection delete becomes N unit deletes at
    the same offset, which costs message volume and buys a transform that provably cannot split.
    """

    char: str = ""

    def apply(self, text: str) -> str:
        if not 0 <= self.pos < len(text):
            raise InvalidPositionError(f"delete at {self.pos} in a document of {len(text)}")
        return text[: self.pos] + text[self.pos + 1:]

    def inverse(self) -> list[Operation]:
        return [Insert(self.pos, self.site, self.char)]

    def __repr__(self) -> str:
        return f"Del({self.pos},{self.char!r},{self.site})"


@dataclass(frozen=True, slots=True)
class Noop(Operation):
    """The identity operation. Transformation annihilates concurrent deletes of the same
    character, and having an explicit identity keeps every list the same length as its input,
    which is what makes the sequence transform easy to reason about."""

    def apply(self, text: str) -> str:
        return text

    def inverse(self) -> list[Operation]:
        return []

    @property
    def is_noop(self) -> bool:
        return True

    def __repr__(self) -> str:
        return "Noop"


# ---------------------------------------------------------------------------
# Tie-breaking — the strategy seam
# ---------------------------------------------------------------------------


class InsertTieBreaker(ABC):
    """Decides which of two concurrent inserts at the *same* offset ends up on the left.

    Every replica must reach the same verdict from local information alone, or the documents
    diverge while every individual transform looks correct. That is the reason this is an
    interface with a comment rather than an inline `if a.site < b.site`.
    """

    @abstractmethod
    def a_first(self, a: Insert, b: Insert) -> bool: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class SiteOrderTieBreaker(InsertTieBreaker):
    """Lexicographic site id. Total, deterministic, requires no clock — and slightly unfair, in
    that site 'alice' always wins ties against site 'bob'."""

    def a_first(self, a: Insert, b: Insert) -> bool:
        return a.site < b.site


class LamportTieBreaker(InsertTieBreaker):
    """Logical timestamp first, site id to break equal timestamps.

    Fairer, because the earlier writer wins rather than the alphabetically luckier one, at the
    cost of carrying a counter on every operation and keeping it monotonic across replicas.
    """

    def __init__(self, stamps: dict[int, int] | None = None) -> None:
        self._stamps: dict[int, int] = stamps if stamps is not None else {}

    def stamp(self, op: Insert, value: int) -> None:
        self._stamps[id(op)] = value

    def a_first(self, a: Insert, b: Insert) -> bool:
        sa, sb = self._stamps.get(id(a), 0), self._stamps.get(id(b), 0)
        return (sa, a.site) < (sb, b.site)


DEFAULT_TIE_BREAKER: InsertTieBreaker = SiteOrderTieBreaker()


# ---------------------------------------------------------------------------
# The transformation function — the whole design in forty lines
# ---------------------------------------------------------------------------


def transform(a: Operation, b: Operation, tie: InsertTieBreaker = DEFAULT_TIE_BREAKER) -> Operation:
    """Rewrite `a` (defined against some state S) to apply against S after `b` has been applied.

    The contract is TP1: apply(apply(S, b), transform(a, b)) == apply(apply(S, a), transform(b, a))
    for every pair of concurrent operations. The demo checks it exhaustively on random pairs,
    because a transform that is wrong in one of the nine cases produces divergence that only
    shows up under a race the tests never reproduce by hand.
    """
    if a.is_noop or b.is_noop:
        return a

    if isinstance(a, Insert) and isinstance(b, Insert):
        if a.pos < b.pos or (a.pos == b.pos and tie.a_first(a, b)):
            return a
        return replace(a, pos=a.pos + len(b.text))

    if isinstance(a, Insert) and isinstance(b, Delete):
        # An insert at or before the deleted character keeps its offset.
        return a if a.pos <= b.pos else replace(a, pos=a.pos - 1)

    if isinstance(a, Delete) and isinstance(b, Insert):
        return replace(a, pos=a.pos + len(b.text)) if b.pos <= a.pos else a

    if isinstance(a, Delete) and isinstance(b, Delete):
        if a.pos < b.pos:
            return a
        if a.pos > b.pos:
            return replace(a, pos=a.pos - 1)
        return Noop(a.pos, a.site)  # both deleted the same character: the second is a no-op

    raise EditorError(f"no transform rule for {type(a).__name__} against {type(b).__name__}")


def transform_sequences(
    a_ops: Sequence[Operation],
    b_ops: Sequence[Operation],
    tie: InsertTieBreaker = DEFAULT_TIE_BREAKER,
) -> tuple[list[Operation], list[Operation]]:
    """Transform two concurrent *sequences* that share a base state.

    Returns (a', b') where a' applies cleanly after all of b, and b' applies cleanly after all of
    a. The loop works because at every step the two operations being transformed share the same
    base: `b_curr` is advanced past each `a` at the same time as each `a` is advanced past it.
    """
    a_prime = list(a_ops)
    b_prime: list[Operation] = []
    for b in b_ops:
        b_curr = b
        next_a: list[Operation] = []
        for a in a_prime:
            next_a.append(transform(a, b_curr, tie))
            b_curr = transform(b_curr, a, tie)
        a_prime = next_a
        b_prime.append(b_curr)
    return a_prime, b_prime


def transform_position(pos: int, op: Operation) -> int:
    """Move a cursor or selection anchor across someone else's edit.

    Cursors are not operations — they carry no intention and must never be transformed against —
    but they do have to move, or every remote keystroke drags the local caret.
    """
    if isinstance(op, Insert):
        return pos + len(op.text) if op.pos <= pos else pos
    if isinstance(op, Delete):
        return pos - 1 if op.pos < pos else pos
    return pos


# ---------------------------------------------------------------------------
# Document
# ---------------------------------------------------------------------------


class Document:
    """A string plus the operations applied to it, in order. Deliberately not thread-safe:
    a replica is single-threaded by construction, and the server serialises through its lock."""

    def __init__(self, text: str = "") -> None:
        self.text = text
        self.applied: list[Operation] = []

    def apply(self, op: Operation) -> None:
        self.text = op.apply(self.text)
        self.applied.append(op)

    def __len__(self) -> int:
        return len(self.text)

    def __str__(self) -> str:
        return self.text


# ---------------------------------------------------------------------------
# Server — the total order
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Broadcast:
    """What the server sends to every replica: the transformed op and the revision it produced."""

    op: Operation
    revision: int
    origin: str


class OTServer:
    """Owns the authoritative document and the total order of operations.

    Its only job is to linearise: a submission names the revision it was composed against, the
    server transforms it past everything committed since, applies it, and broadcasts the result.
    That is what turns an N-way concurrency problem into N independent two-way ones.
    """

    def __init__(self, text: str = "", tie: InsertTieBreaker = DEFAULT_TIE_BREAKER) -> None:
        self.document = Document(text)
        self.history: list[Operation] = []
        self._tie = tie
        self._inboxes: dict[str, list[Broadcast]] = {}
        self._lock = threading.Lock()

    def connect(self, site: str) -> int:
        """Returns the revision the new replica starts from; it also gets the current text."""
        with self._lock:
            self._inboxes.setdefault(site, [])
            return len(self.history)

    @property
    def revision(self) -> int:
        with self._lock:
            return len(self.history)

    @property
    def text(self) -> str:
        with self._lock:
            return self.document.text

    def submit(self, op: Operation, base_revision: int) -> Broadcast:
        """Transform against everything committed since `base_revision`, apply, then broadcast.

        The lock is held across the whole method on purpose: transform-then-append must be atomic,
        or two submissions transform against the same history and the second one is wrong.
        """
        with self._lock:
            if not 0 <= base_revision <= len(self.history):
                raise RevisionError(f"base revision {base_revision} is not in [0, {len(self.history)}]")
            transformed = op
            for committed in self.history[base_revision:]:
                transformed = transform(transformed, committed, self._tie)
            if not transformed.is_noop:
                self.document.apply(transformed)
            self.history.append(transformed)
            message = Broadcast(transformed, len(self.history), op.site)
            for site, inbox in self._inboxes.items():
                inbox.append(message)
            return message

    def pending_for(self, site: str) -> int:
        with self._lock:
            try:
                return len(self._inboxes[site])
            except KeyError:
                raise UnknownReplicaError(site) from None

    def drain(self, site: str, count: int | None = None) -> list[Broadcast]:
        """The network, made explicit. The demo drains replicas in different orders to prove
        convergence does not depend on delivery interleaving."""
        with self._lock:
            inbox = self._inboxes.get(site)
            if inbox is None:
                raise UnknownReplicaError(site)
            take = len(inbox) if count is None else min(count, len(inbox))
            head, self._inboxes[site] = inbox[:take], inbox[take:]
            return head


# ---------------------------------------------------------------------------
# Replica — the client half of the Jupiter control algorithm
# ---------------------------------------------------------------------------


class Replica:
    """A user's editor: applies local edits immediately, reconciles server traffic afterwards.

    The client-side invariant is the Jupiter one: **at most one operation in flight**. Local edits
    apply to the screen instantly; the first goes to the server and the rest queue behind it in
    `_buffer`. That constraint is not an optimisation, it is what makes the algorithm correct — an
    operation must be submitted against a revision the client has fully caught up to, and only the
    acknowledgement of the previous operation proves that.

    `outstanding` (in-flight plus buffered) is the entire client-side state: an incoming remote
    operation is transformed past it to be applied locally, and it is transformed past the remote
    operation to stay valid for the server.
    """

    def __init__(self, site: str, server: OTServer,
                 tie: InsertTieBreaker = DEFAULT_TIE_BREAKER) -> None:
        self.site = site
        self.server = server
        self.document = Document(server.text)
        self.revision = server.connect(site)
        self.cursor = 0
        self.online = True
        self._tie = tie
        self._inflight: Operation | None = None
        self._buffer: list[Operation] = []
        self._undo: list[tuple[Operation, int]] = []  # (op, index into document.applied)

    # -- local edits --------------------------------------------------------

    def insert(self, pos: int, text: str) -> Operation:
        op = Insert(pos, self.site, text)
        self._apply_local(op)
        return op

    def delete(self, pos: int, length: int = 1) -> list[Operation]:
        """A ranged delete is N unit deletes at the same offset: after removing the character at
        `pos`, its successor slides into `pos`."""
        ops: list[Operation] = []
        for _ in range(length):
            char = self.document.text[pos:pos + 1]
            if not char:
                raise InvalidPositionError(f"delete at {pos} in a document of {len(self.document)}")
            op = Delete(pos, self.site, char)
            self._apply_local(op)
            ops.append(op)
        return ops

    def _apply_local(self, op: Operation) -> None:
        self.document.apply(op)
        self._undo.append((op, len(self.document.applied) - 1))
        self.cursor = transform_position(self.cursor, op)
        self._buffer.append(op)
        self._send_next()

    def _send_next(self) -> None:
        """Dispatch the head of the buffer if the wire is free and we are connected."""
        if not self.online or self._inflight is not None or not self._buffer:
            return
        op = self._buffer.pop(0)
        self._inflight = op
        self.server.submit(op, self.revision)

    # -- network ------------------------------------------------------------

    def go_offline(self) -> None:
        self.online = False

    def go_online(self) -> int:
        """Reconnect and start draining the buffer. Returns how many ops were composed offline."""
        pending = len(self._buffer)
        self.online = True
        self._send_next()
        return pending

    def sync(self, count: int | None = None) -> int:
        """Pull `count` messages (all of them by default) and fold them into the local state."""
        messages = self.server.drain(self.site, count)
        for message in messages:
            self._receive(message)
        return len(messages)

    def settled(self) -> bool:
        return (self.server.pending_for(self.site) == 0 and self._inflight is None
                and not self._buffer)

    def _receive(self, message: Broadcast) -> None:
        self.revision = message.revision
        if message.origin == self.site:
            # Our own operation coming back is the acknowledgement, and the proof that we are now
            # caught up to this revision — so the next buffered op may go out against it.
            self._inflight = None
            self._send_next()
            return
        local_form, rebased = transform_sequences([message.op], self.outstanding, self._tie)
        self._rebase(rebased)
        if not local_form[0].is_noop:
            self.document.apply(local_form[0])
        self.cursor = transform_position(self.cursor, local_form[0])

    @property
    def outstanding(self) -> list[Operation]:
        """In-flight plus buffered, in the order they were composed locally."""
        head = [] if self._inflight is None else [self._inflight]
        return head + self._buffer

    def _rebase(self, rebased: list[Operation]) -> None:
        if self._inflight is None:
            self._buffer = rebased
        else:
            self._inflight, self._buffer = rebased[0], rebased[1:]

    # -- undo ---------------------------------------------------------------

    def undo(self) -> list[Operation]:
        """Inverse-and-transform: invert the last local op, then move that inverse past every
        operation applied since, so it lands correctly on the document as it is now."""
        if not self._undo:
            raise NothingToUndoError(f"{self.site!r} has nothing left to undo")
        op, index = self._undo.pop()
        since = self.document.applied[index + 1:]
        inverses, _ = transform_sequences(op.inverse(), since, self._tie)
        applied: list[Operation] = []
        for inverse in inverses:
            if inverse.is_noop:
                continue
            self.document.apply(inverse)
            self.cursor = transform_position(self.cursor, inverse)
            self._buffer.append(inverse)
            self._send_next()
            applied.append(inverse)
        return applied

    @property
    def text(self) -> str:
        return self.document.text

    def __repr__(self) -> str:
        return f"Replica({self.site}, rev={self.revision}, outstanding={len(self.outstanding)})"


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def settle(*replicas: Replica) -> None:
    """Run the network to quiescence: everyone syncs until no inbox and no buffer is left.

    Convergence is a claim about the settled state, not about any intermediate moment — the whole
    point of OT is that the intermediate moments are allowed to disagree.
    """
    while any(not replica.settled() for replica in replicas):
        for replica in replicas:
            replica.sync()


def _random_op(rng: random.Random, text: str, site: str) -> Operation:
    if not text or rng.random() < 0.5:
        pos = rng.randint(0, len(text))
        return Insert(pos, site, rng.choice("XYZ"))
    pos = rng.randint(0, len(text) - 1)
    return Delete(pos, site, text[pos])


def demo() -> None:
    # --- 1. the property the whole design rests on ------------------------
    base = "hello world"
    a = Insert(5, "alice", ",")
    b = Delete(0, "bob", "h")
    left = transform(b, a).apply(a.apply(base))
    right = transform(a, b).apply(b.apply(base))
    assert left == right == "ello, world", (left, right)
    print(f"TP1 by hand: base {base!r}")
    print(f"  alice inserts ',' at 5, bob deletes index 0 -> both orders give {left!r}")

    # --- 2. TP1 exhaustively, on randomised concurrent pairs --------------
    rng = random.Random(42)
    checked = 0
    for _ in range(2000):
        text = "".join(rng.choice("abcde") for _ in range(rng.randint(0, 8)))
        op_a = _random_op(rng, text, "alice")
        op_b = _random_op(rng, text, "bob")
        after_a = transform(op_b, op_a).apply(op_a.apply(text))
        after_b = transform(op_a, op_b).apply(op_b.apply(text))
        assert after_a == after_b, (text, op_a, op_b, after_a, after_b)
        checked += 1
    print(f"TP1 exhaustively: {checked} random concurrent pairs, every one converged")

    # --- 3. two replicas, same ops, opposite delivery order ---------------
    server = OTServer("the quick fox")
    alice = Replica("alice", server)
    bob = Replica("bob", server)
    carol = Replica("carol", server)

    alice.insert(10, "brown ")       # "the quick brown fox"
    bob.insert(13, "!")              # concurrent, composed against "the quick fox"
    carol.delete(4, 6)               # concurrent, removes "quick "

    # Nobody has synced yet: three different local documents, all legitimate.
    assert alice.text != bob.text != carol.text
    print(f"three concurrent edits, unsynced: alice={alice.text!r}")
    print(f"                                  bob={bob.text!r}")
    print(f"                                  carol={carol.text!r}")

    # Deliberately different delivery interleavings per replica before letting them settle.
    alice.sync()          # everything available at once
    bob.sync(1)           # one message
    carol.sync(2)         # two messages
    bob.sync(1)
    settle(carol, bob, alice)  # and in a third order, until quiescent
    assert alice.text == bob.text == carol.text == server.text, (
        alice.text, bob.text, carol.text, server.text)
    assert not alice.outstanding and not bob.outstanding and not carol.outstanding
    print(f"after syncing in three different orders, all four agree: {server.text!r}")

    # --- 4. concurrent delete of the same character annihilates -----------
    dup = OTServer("abc")
    dee, dum = Replica("dee", dup), Replica("dum", dup)
    dee.delete(1)
    dum.delete(1)
    settle(dee, dum)
    assert dee.text == dum.text == dup.text == "ac", (dee.text, dum.text, dup.text)
    assert any(op.is_noop for op in dup.history), "the second delete must transform to a no-op"
    print(f"both replicas deleted index 1 of 'abc': result {dup.text!r}, one delete became a Noop")

    # --- 5. concurrent inserts at the same offset, resolved by tie-break --
    tied = OTServer("ab")
    xa, xb = Replica("alice", tied), Replica("bob", tied)
    xa.insert(1, "A")
    xb.insert(1, "B")
    settle(xa, xb)
    assert xa.text == xb.text == tied.text == "aABb", tied.text
    print(f"concurrent inserts at offset 1: {tied.text!r} — site order put alice's 'A' first")

    # --- 6. an offline replica catches up ---------------------------------
    off = OTServer("shared doc")
    online_user, offline_user = Replica("ann", off), Replica("zed", off)
    offline_user.go_offline()
    offline_user.insert(0, ">> ")
    offline_user.insert(3, "draft: ")
    online_user.insert(len(online_user.text), " (edited)")
    online_user.sync()
    assert off.text == "shared doc (edited)", off.text
    flushed = offline_user.go_online()
    assert flushed == 2
    settle(offline_user, online_user)
    assert online_user.text == offline_user.text == off.text
    assert off.text == ">> draft: shared doc (edited)", off.text
    print(f"zed edited offline ({flushed} ops) while ann edited online; after reconnect: "
          f"{off.text!r}")

    # --- 7. cursors move with other people's edits ------------------------
    cur = OTServer("0123456789")
    reader, writer = Replica("reader", cur), Replica("writer", cur)
    reader.cursor = 5
    writer.insert(0, "ab")
    settle(writer, reader)
    assert reader.cursor == 7, reader.cursor
    writer.delete(2, 1)   # deletes a character to the left of the reader's caret
    settle(writer, reader)
    assert reader.cursor == 6, reader.cursor
    print(f"reader's caret rode two remote edits: 5 -> 7 -> {reader.cursor} without being "
          f"transformed as an operation")

    # --- 8. undo, including undo past the beginning -----------------------
    undo_server = OTServer("base")
    ed, other = Replica("ed", undo_server), Replica("other", undo_server)
    ed.insert(4, " text")
    settle(ed, other)
    other.insert(0, "the ")   # a remote edit lands *after* the op ed is about to undo
    settle(ed, other)
    assert ed.text == "the base text", ed.text
    ed.undo()
    settle(ed, other)
    assert ed.text == other.text == undo_server.text == "the base", undo_server.text
    print(f"undo after a concurrent remote insert: inverse transformed past it -> "
          f"{undo_server.text!r}")

    for _ in range(len(ed._undo)):
        ed.undo()
    try:
        ed.undo()
        raise AssertionError("undo past the beginning must raise")
    except NothingToUndoError as exc:
        print(f"undo past the beginning: {exc}")

    # --- 9. invalid positions are refused ---------------------------------
    try:
        Insert(99, "x", "!").apply("short")
        raise AssertionError("an out-of-range insert must raise")
    except InvalidPositionError as exc:
        print(f"position validated: {exc}")
    try:
        server.submit(Insert(0, "ghost", "?"), base_revision=999)
        raise AssertionError("an impossible base revision must raise")
    except RevisionError as exc:
        print(f"revision validated: {exc}")

    # --- 10. many replicas typing concurrently from threads ---------------
    stress = OTServer("")
    replicas = [Replica(f"s{i}", stress) for i in range(4)]
    barrier = threading.Barrier(len(replicas))

    def typist(replica: Replica, letter: str) -> None:
        barrier.wait()
        for _ in range(25):
            replica.insert(len(replica.text), letter)
            replica.sync()

    threads = [threading.Thread(target=typist, args=(r, c))
               for r, c in zip(replicas, "wxyz")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    settle(*replicas)
    texts = {r.site: r.text for r in replicas}
    assert len(set(texts.values())) == 1, texts
    assert next(iter(texts.values())) == stress.text
    assert len(stress.text) == 100, len(stress.text)
    for letter in "wxyz":
        assert stress.text.count(letter) == 25, (letter, stress.text.count(letter))
    print(f"4 threads x 25 keystrokes: {len(stress.text)} characters, every replica identical, "
          f"25 of each letter preserved")

    print("all collaborative editing invariants hold")


if __name__ == "__main__":
    demo()

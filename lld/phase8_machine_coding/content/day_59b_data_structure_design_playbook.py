"""
=============================================================================
DAY 59b: THE DATA-STRUCTURE DESIGN PLAYBOOK
        (designing a container from an ambiguous name)
=============================================================================

The companion to Day 59. Day 59 is the *product-domain* machine-coding round
(Wallet, Splitwise, KV Store) at Indian product firms. THIS lesson is a
different genre that trading firms and infra teams lean on:

    "Design a <Made-Up-Name>."
        e.g. "Design a StickyList."   -- Akuna Capital
             "Design a versioned map." -- OpenAI / DE Shaw
             "Design an LRU cache."    -- Uber / everyone
             "Design a data structure with O(1) insert, delete, getRandom."

You are handed a NOUN with an ADJECTIVE glued to it and almost no spec. There
is no domain (no orders, no users) to lean on -- just an abstract data type
(ADT) whose behaviour you must *negotiate into existence*, then implement with
the right underlying representation and a clean API. Firms that love this:
Akuna, Optiver, IMC, Jane Street, HRT (C++), and increasingly Uber / DE Shaw /
OpenAI for senior SWE. It also shows up as the "now optimize this" tail of a
LeetCode-style round.

This is a teaching lesson, not a graded build. Run it to watch the worked
example (a StickyList implemented as a slot map) prove its own guarantees.

-----------------------------------------------------------------------------
CASE STUDY THAT MOTIVATES THIS LESSON  (a real Akuna round)
-----------------------------------------------------------------------------
Prompt: "Design a StickyList." The candidate asked the right generic questions
(access speed? space? usage pattern?), then anchored on the word "List" =>
"sequential" => chose a `vector` for cache locality. Late in the round the
better fit looked like a hashmap; time ran out before the design landed there.

What actually went wrong is instructive, because the instincts were GOOD:
  - Cache-locality reasoning is exactly the right register for an HFT firm.
  - Committing to a decision beats dithering.
BUT the design was driven by the wrong word. "List" is the generic noun --
*every* container is some kind of list. "STICKY" is the adjective that makes
this problem specific, and it was never pinned down. That is the whole test.

=============================================================================
THE CENTRAL INSIGHT: THE ADJECTIVE IS THE TEST, NOT THE NOUN
=============================================================================

The made-up name is a compression of a requirement. The noun tells you the
rough shape (list / map / queue / set); the ADJECTIVE encodes the ONE property
they actually want you to design around. Decode the adjective first, out loud,
with a concrete scenario -- before you pick any representation.

"Sticky" alone has at least three readings, each with a DIFFERENT right answer:

  (a) STABLE HANDLES -- an element "sticks" to its identity: once you hold a
      reference/handle/index to it, that stays valid even as neighbours are
      inserted or erased.  => a plain `vector` is WRONG (erase shifts indices,
      growth reallocates and invalidates references), regardless of locality.
      This is the classic HFT reading (stable order handles in a book).

  (b) ACCESS AFFINITY -- accessed elements "stick" to the front (move-to-front
      / self-organizing / LRU-ish).  => intrusive list + index map.

  (c) TOMBSTONE / RESERVATION -- a removed slot stays reserved ("sticky") so
      positions never move.  => a slot map with a free-list.

Force the definition with a yes/no scenario the interviewer must answer:
  "If I hold a handle to element X and then erase element Y that sits before
   it, is my handle to X still valid and still pointing at X?"
That single question collapses the ambiguity and tells you which structure you
are even allowed to use. Asking it IS the signal they are grading.

=============================================================================
THE METHOD: DERIVE THE STRUCTURE FROM THE OPERATION PROFILE
=============================================================================
Never let the *name* pick the representation. Let the *operations* pick it.
The structure is a FUNCTION of (operations x frequency x guarantees). Extract
that profile, then the container falls out and your choice is falsifiable.

STEP 1 -- DECODE THE NAME. Split into noun (shape) + adjective (the property).
         State the 2-3 candidate meanings of the adjective and disambiguate
         with a concrete scenario (see above).

STEP 2 -- EXTRACT THE OPERATION PROFILE. The checklist that changes the design:
    - Operations + frequency:
        push_back? insert-at-position? erase-by-position vs -by-key vs -by-value?
        lookup-by-index vs lookup-by-key? ordered iteration vs access-order?
    - Reference / handle STABILITY   <-- this is the "sticky" axis; ask it.
    - Ordering guarantee: insertion order? sorted? none?
    - Latency shape: p50 or p99/TAIL?  (trading firm => tail. changes everything.)
    - Allocation: fixed capacity / pre-sized arena, or unbounded growth?
    - Concurrency: single-writer? lock-free reads? SPSC? (defer unless asked)

STEP 3 -- MAP THE PROFILE TO A REPRESENTATION using the tradeoff table below.
         Then STEP 4 -- write the API + invalidation contract (the real
         deliverable). Then, if time remains, edge cases and concurrency.

-----------------------------------------------------------------------------
THE TRADEOFF TABLE  (do this comparison OUT LOUD; it makes the choice earned)
-----------------------------------------------------------------------------
                     | vector    | node hashmap | flat hashmap | slot map
                     | (dynarray)| (unordered_  | (open addr,  | (stable vec
                     |           |  map)        |  flat_hash)  |  + free list)
---------------------+-----------+--------------+--------------+-------------
lookup by key        | O(n)      | O(1) avg     | O(1) avg     | -
lookup by index/handle O(1)      | -            | -            | O(1)
ordered iteration    | O(n) FAST | O(n) POINTER | O(n) ok      | O(n) fast
                     |           |  -CHASING    |              |
insert               | O(1)*     | O(1)         | O(1)         | O(1)
                     |  realloc  |  rehash      |  rehash      |  (reuse slot)
                     |  SPIKE    |  SPIKE       |  SPIKE       |
erase-middle         | O(n) shift| O(1)         | O(1)         | O(1)
REFERENCE STABILITY  | NO        | YES          | NO (rehash   | YES (handle
                     | (shift/   |              |  moves)      |  + generation)
                     |  realloc) |              |              |
cache locality       | BEST      | WORST        | good         | best

Two senior signals hide in this table:

  1. "HASHMAP" IS UNDERSPECIFIED -- and the naive pick contradicts locality.
     std::unordered_map / dict-of-nodes is node-based: each element is a
     separate allocation, iteration pointer-chases, cache-hostile. If you
     valued cache locality (right for HFT) and then "switch to a hashmap",
     you just threw away the thing you valued. The locality-preserving map is
     a FLAT / open-addressing hashmap. Naming that distinction reads senior.

  2. TAIL LATENCY REFRAMES BOTH. vector realloc AND hashmap rehash are p99
     SPIKES. In a trading shop the fix for both is the same: PRE-SIZE /
     reserve capacity up front (arena / object pool) so growth never happens
     on the hot path. "Either way I reserve to kill the rehash/realloc spike"
     shows you think in tails, not averages.

-----------------------------------------------------------------------------
THE FALSE BINARY: the answer is often a HYBRID, not either pole
-----------------------------------------------------------------------------
"vector OR hashmap" is usually a false choice. The structure that satisfies a
"sticky = stable handle" spec WITHOUT giving up locality is a hybrid:

  * SLOT MAP (a.k.a. stable vector / generational arena) -- contiguous storage
    (cache-friendly iteration) + a free-list of vacated slots + GENERATIONAL
    indices as handles. A handle = (index, generation). Erase bumps the slot's
    generation and frees the index; a stale handle carries the old generation,
    so get()/contains() detect use-after-free safely. This is THE structure
    for "stable references with locality" -- order books, game-engine entity
    stores, ECS. For a "StickyList" it is very likely the intended answer.

  * VECTOR + INDEX MAP -- data lives contiguously in a vector; a (flat) hashmap
    key->index gives O(1) keyed lookup. You get locality on iteration AND O(1)
    keyed access. Erase via swap-and-pop is O(1) but MOVES the last element,
    so you must fix up its index in the map (and it breaks positional
    stability -- fine if handles are keys, not positions).

Recognizing that the real answer dissolves the vector/hashmap binary is the
move that reads as "I design data structures for a living."

=============================================================================
STEP 4: THE DELIVERABLE THEY ACTUALLY WANT -- THE API + INVALIDATION CONTRACT
=============================================================================
Running out of time before the API means running out of time before the
answer. For an ADT, the INTERFACE is the design. Write signatures, semantics,
complexity, and -- crucially -- the invalidation rules:

    class StickyList[T]:
        insert(value: T)  -> Handle      # O(1); returns a STABLE handle
        get(h: Handle)    -> T           # O(1); precondition: h is live
        erase(h: Handle)  -> None        # O(1); invalidates ONLY h
        contains(h: Handle) -> bool      # O(1); safe stale-handle detection
        __iter__()        -> live values # iteration-order guarantee STATED
        __len__()         -> int

    Invalidation contract:  erase(h) invalidates ONLY h; every other handle
    stays valid and keeps pointing at the same element.  <-- this sentence IS
    the "sticky" property, expressed as a contract. Interviewers score it.

State complexity guarantees PER OP, and name what you're NOT doing (no
ordering guarantee across erases; not thread-safe yet; capacity grows by
doubling unless pre-reserved).

=============================================================================
TIME BUDGET (a ~35-45 min ADT round; scale to the clock you're given)
=============================================================================
   ~5 min   Decode the name + disambiguate the adjective with a scenario.
            COMMIT to one meaning early; don't explore forever.
  ~10 min   Operation profile + tradeoff table out loud; pick the structure.
  ~15 min   Implement the ONE chosen structure end to end; run the happy path.
   ~5 min   API contract + complexity + "when I'd switch to Z".
   ~5 min   Edge cases / stale handle / (concurrency if asked).

"Time is part of the test" -- but the lesson is BUDGET, not "I needed more
time." Resolve ambiguity fast, commit, and land ONE complete design. A
complete-but-provisional design ("given usage X I commit to a slot map; here's
the API and Big-O; if lookups were by external key I'd add a flat index map")
beats an incomplete exploration of two options every single time.

=============================================================================
COMMON TRAPS (each maps to a lost point)
=============================================================================
  - Designing the NOUN, ignoring the ADJECTIVE (picked vector because "List").
  - Letting the name pick the structure instead of the operation profile.
  - "Vector vs hashmap" as a binary; missing the slot-map / index-map hybrid.
  - "Use a hashmap" left unqualified (node vs flat) -- silently kills locality.
  - Averages-only thinking; no word on realloc/rehash TAIL spikes or reserve().
  - Never reaching the API + invalidation contract (the actual deliverable).
  - Over-engineering: templating for concurrency/persistence nobody asked for.

The rest of this file is a runnable worked example: "StickyList" under reading
(a) STABLE HANDLES, implemented as a slot map. Run it; the asserts prove the
sticky contract -- handles survive erasure of their neighbours, and a stale
handle is safely detected rather than silently reused.
"""

from dataclasses import dataclass
from typing import Generic, Iterator, List, Optional, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class Handle:
    """A stable, opaque reference into a StickyList.

    index      -- the slot the element lives in (kept stable across erases).
    generation -- stamps WHEN this handle was minted. Every erase bumps the
                  slot's generation, so a handle from before the erase carries
                  a stale generation and is rejected -- this is what makes
                  reuse of a freed slot safe (no ABA / use-after-free).
    """
    index: int
    generation: int


class _Slot(Generic[T]):
    """One cell of contiguous storage. `alive` + `generation` gate access."""
    __slots__ = ("value", "generation", "alive")

    def __init__(self) -> None:
        self.value: Optional[T] = None
        self.generation: int = 0
        self.alive: bool = False


class StickyList(Generic[T]):
    """
    "Sticky" == STABLE HANDLES. Implemented as a SLOT MAP:
      * contiguous backing storage  -> cache-friendly iteration (the vector win)
      * free-list of vacated slots  -> O(1) insert reuses a hole
      * generational handles        -> O(1) erase, stable handles, safe staleness

    Guarantees:
      insert   O(1) amortized   -> Handle
      get      O(1)             -> value (raises on stale/dead handle)
      erase    O(1)             -> invalidates ONLY that handle
      contains O(1)
      iterate  O(capacity)      -> live values, in slot order

    NOT guaranteed (state this out loud): ordering is slot order, which is
    insertion order until the first erase-then-insert reuses a hole; not
    thread-safe; capacity grows by append when the free-list is empty.
    """

    def __init__(self, reserve: int = 0) -> None:
        # reserve => pre-size the arena so the hot path never reallocates
        # (kills the tail-latency spike an interviewer will probe).
        self._slots: List[_Slot[T]] = [_Slot() for _ in range(reserve)]
        self._free: List[int] = list(range(reserve - 1, -1, -1))  # LIFO reuse
        self._size: int = 0

    # -- core API ----------------------------------------------------------
    def insert(self, value: T) -> Handle:
        if self._free:
            i = self._free.pop()
            slot = self._slots[i]
        else:
            i = len(self._slots)
            slot = _Slot()
            self._slots.append(slot)
        slot.value = value
        slot.alive = True
        self._size += 1
        return Handle(index=i, generation=slot.generation)

    def get(self, h: Handle) -> T:
        slot = self._live_slot_or_raise(h)
        return slot.value  # type: ignore[return-value]

    def erase(self, h: Handle) -> None:
        slot = self._live_slot_or_raise(h)
        slot.alive = False
        slot.value = None
        slot.generation += 1          # <-- invalidates THIS handle only
        self._free.append(h.index)    # slot position stays; index is recycled
        self._size -= 1

    def contains(self, h: Handle) -> bool:
        if not (0 <= h.index < len(self._slots)):
            return False
        slot = self._slots[h.index]
        return slot.alive and slot.generation == h.generation

    # -- introspection -----------------------------------------------------
    def __len__(self) -> int:
        return self._size

    def __iter__(self) -> Iterator[T]:
        for slot in self._slots:
            if slot.alive:
                yield slot.value  # type: ignore[misc]

    # -- internals ---------------------------------------------------------
    def _live_slot_or_raise(self, h: Handle) -> _Slot[T]:
        if not self.contains(h):
            raise KeyError(f"stale or invalid handle: {h}")
        return self._slots[h.index]


def main() -> None:
    print("=== StickyList (slot map) — proving the 'stable handle' contract ===\n")

    sl: StickyList[str] = StickyList(reserve=4)  # pre-sized arena, no realloc
    ha = sl.insert("A")
    hb = sl.insert("B")
    hc = sl.insert("C")
    print(f"inserted A,B,C -> handles {ha}, {hb}, {hc}")
    print(f"len={len(sl)}  values={list(sl)}")
    assert list(sl) == ["A", "B", "C"]

    # THE STICKY PROPERTY: erase a NEIGHBOUR; other handles stay valid and
    # keep pointing at the SAME element. A vector would have shifted C's index.
    sl.erase(hb)
    print(f"\nerased B. len={len(sl)}  values={list(sl)}")
    assert sl.get(ha) == "A", "handle to A must survive erasure of B"
    assert sl.get(hc) == "C", "handle to C must survive erasure of B (no shift)"
    assert not sl.contains(hb), "handle to B must now be dead"
    print("  get(ha)='A', get(hc)='C' still valid; hb is dead  ✓")

    # SAFE SLOT REUSE via generations: the freed slot is recycled for D, but
    # the OLD handle hb (same index, older generation) is rejected -- no ABA.
    hd = sl.insert("D")
    print(f"\ninserted D -> {hd} (reuses B's freed slot index {hd.index})")
    assert hd.index == hb.index, "D should reuse B's slot index"
    assert hd.generation != hb.generation, "but with a bumped generation"
    assert sl.get(hd) == "D"
    assert not sl.contains(hb), "stale hb must NOT resurrect as D"
    try:
        sl.get(hb)
        raise AssertionError("expected stale-handle rejection")
    except KeyError as e:
        print(f"  stale get(hb) correctly raised: {e}  ✓")

    print(f"\nfinal values={list(sl)}  len={len(sl)}")
    print("\nContract held: erase invalidates ONLY its handle; storage stays")
    print("contiguous; stale handles are detected, not silently reused.")


if __name__ == "__main__":
    main()

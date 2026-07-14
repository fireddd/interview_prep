"""
Data-Structure Design Exercise — Day 59b: "StickyList" (stable-handle container)
Time limit: 35-45 minutes (an abstract-ADT round, not a 90-min build)

Asked (in various forms) at: Akuna Capital ("design a StickyList"), Optiver,
IMC, Jane Street, HRT — and increasingly Uber / DE Shaw for senior SWE.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
"Design a StickyList." You get a made-up name and almost no spec. The genre
skill (see content/day_59b) is to DECODE THE ADJECTIVE and DERIVE THE STRUCTURE
FROM THE OPERATION PROFILE — not to let the noun "List" pick a vector.

For this exercise we lock in the reading the adjective most likely means at a
trading firm:

    "STICKY" == STABLE HANDLES. When you insert an element you get back a
    handle. That handle stays valid and keeps pointing at the SAME element for
    the element's whole lifetime — even as OTHER elements are inserted or
    erased around it. Erasing an element invalidates ONLY that element's handle.

Build the container that honours this contract. The intended representation is
a SLOT MAP (contiguous storage + free-list + generational handles): it keeps
the cache locality of a vector while giving O(1) erase and stable handles that
a vector cannot.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. insert(value) -> Handle          O(1) amortized. Returns a stable handle.
2. get(handle)   -> value           O(1). Raise KeyError on a stale/dead handle.
3. erase(handle) -> None            O(1). Invalidates ONLY that handle.
4. contains(handle) -> bool         O(1). True iff the handle is still live.
5. __len__ / __iter__               iterate live values (state the order).
6. Freed slots are REUSED by later inserts, and reuse must be SAFE: an old
   handle to a freed-then-reused slot must be REJECTED (no ABA / use-after-free).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic, no input(). A handle is an
opaque value object — the caller never does arithmetic on it.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works) — dissolve the "vector vs hashmap"
false binary. Add O(1) lookup by an EXTERNAL key on top of the slot map:
    insert_keyed(key, value) -> Handle
    get_by_key(key)          -> value      # O(1)
    erase(handle)                            # must also drop the key mapping
This is the VECTOR + INDEX-MAP hybrid: contiguous data for locality PLUS a
dict{key -> Handle} for O(1) keyed access. Prove both still hold after erases.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Decoded the adjective (stable handles) not the noun | correct slot-map
mechanics (free-list + generation) | the sticky INVALIDATION CONTRACT holds
(neighbour erase doesn't move/break other handles) | safe slot reuse (stale
handle rejected) | clean opaque Handle | extension keeps O(1) both ways.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is a plain `vector`/dynamic-array WRONG for "sticky = stable handles",
    even though it has the best cache locality?
Q2. What two fields does a Handle need, and what is the second one FOR?
Q3. When you erase an element, why bump the slot's generation instead of just
    marking it free?
Q4. What data structure lets insert() find a reusable slot in O(1)?
Q5. Iteration yields elements in what order — and when does that stop equalling
    insertion order?
Q6. In the extension, after erase(handle) why must you also remove the key from
    the index map, and what breaks if you forget?

--- ANSWERS ---
A1. Erase shifts every later element (indices move) and growth reallocates the
    whole buffer — both invalidate outstanding references/indices. Locality is
    irrelevant if the handle no longer points at the right element.
A2. (index, generation). The generation stamps WHEN the handle was minted so a
    handle to a freed-then-reused slot (same index, older generation) is
    detected as stale — it prevents ABA / use-after-free.
A3. A later insert will REUSE that slot's index; bumping the generation means
    the old handle's generation no longer matches, so get/contains reject it
    instead of silently returning the new occupant.
A4. A free-list (a stack/list of vacated indices). Pop for O(1) reuse; append
    a fresh slot only when it's empty.
A5. Slot order. It equals insertion order until the first erase-then-insert
    reuses a hole ahead of the tail, after which the reused slot's new value
    appears at the hole's position, not at the end.
A6. get_by_key would resolve to a dead handle (or, worse, a handle whose slot
    got reused by a different element) and return a wrong/None value. The key
    map and the slot map must be invalidated together.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Optional


@dataclass(frozen=True)
class Handle:
    index: int
    generation: int


class StickyList:
    def __init__(self, reserve: int = 0) -> None:
        # TODO(you): backing storage, a free-list, and a size counter.
        # If reserve > 0, pre-size the arena so the hot path never reallocates.
        raise NotImplementedError

    def insert(self, value: Any) -> Handle:
        # TODO(you): reuse a free slot if any, else append; stamp generation.
        raise NotImplementedError

    def get(self, h: Handle) -> Any:
        # TODO(you): validate handle is live, else raise KeyError.
        raise NotImplementedError

    def erase(self, h: Handle) -> None:
        # TODO(you): mark slot dead, bump its generation, recycle the index.
        raise NotImplementedError

    def contains(self, h: Handle) -> bool:
        # TODO(you): live iff index in range, slot alive, generations match.
        raise NotImplementedError

    def __len__(self) -> int:
        raise NotImplementedError

    def __iter__(self) -> Iterator[Any]:
        # TODO(you): yield live values in slot order.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefSlot:
    __slots__ = ("value", "generation", "alive")

    def __init__(self) -> None:
        self.value: Any = None
        self.generation: int = 0
        self.alive: bool = False


class _RefStickyList:
    """Slot map: contiguous storage + free-list + generational handles."""

    def __init__(self, reserve: int = 0) -> None:
        self._slots: List[_RefSlot] = [_RefSlot() for _ in range(reserve)]
        self._free: List[int] = list(range(reserve - 1, -1, -1))
        self._size = 0

    def insert(self, value: Any) -> Handle:
        if self._free:
            i = self._free.pop()
            slot = self._slots[i]
        else:
            i = len(self._slots)
            slot = _RefSlot()
            self._slots.append(slot)
        slot.value = value
        slot.alive = True
        self._size += 1
        return Handle(i, slot.generation)

    def get(self, h: Handle) -> Any:
        if not self.contains(h):
            raise KeyError(f"stale or invalid handle: {h}")
        return self._slots[h.index].value

    def erase(self, h: Handle) -> None:
        if not self.contains(h):
            raise KeyError(f"stale or invalid handle: {h}")
        slot = self._slots[h.index]
        slot.alive = False
        slot.value = None
        slot.generation += 1
        self._free.append(h.index)
        self._size -= 1

    def contains(self, h: Handle) -> bool:
        if not (0 <= h.index < len(self._slots)):
            return False
        slot = self._slots[h.index]
        return slot.alive and slot.generation == h.generation

    def __len__(self) -> int:
        return self._size

    def __iter__(self) -> Iterator[Any]:
        for slot in self._slots:
            if slot.alive:
                yield slot.value


class _RefKeyedStickyList(_RefStickyList):
    """EXTENSION: slot map + dict{key -> Handle} — the vector+index-map hybrid.
    Locality of contiguous storage AND O(1) lookup by external key."""

    def __init__(self, reserve: int = 0) -> None:
        super().__init__(reserve)
        self._by_key: Dict[Any, Handle] = {}

    def insert_keyed(self, key: Any, value: Any) -> Handle:
        if key in self._by_key:
            raise KeyError(f"duplicate key: {key}")
        h = self.insert(value)
        self._by_key[key] = h
        return h

    def get_by_key(self, key: Any) -> Any:
        return self.get(self._by_key[key])  # O(1) both hops

    def erase(self, h: Handle) -> None:
        super().erase(h)
        # invalidate the two indexes together, or get_by_key resolves to a dead
        # handle. Reverse-scan is fine for the test; production keeps handle->key.
        for k, hh in list(self._by_key.items()):
            if hh == h:
                del self._by_key[k]
                break


def tests() -> None:
    sl = _RefStickyList(reserve=4)
    ha, hb, hc = sl.insert("A"), sl.insert("B"), sl.insert("C")
    assert list(sl) == ["A", "B", "C"] and len(sl) == 3

    # THE STICKY CONTRACT: erasing a neighbour does not move or break others.
    sl.erase(hb)
    assert sl.get(ha) == "A" and sl.get(hc) == "C"
    assert not sl.contains(hb) and len(sl) == 2
    assert list(sl) == ["A", "C"]

    # SAFE REUSE: D takes B's freed slot; the stale hb must be rejected.
    hd = sl.insert("D")
    assert hd.index == hb.index and hd.generation != hb.generation
    assert sl.get(hd) == "D" and not sl.contains(hb)
    try:
        sl.get(hb)
        raise AssertionError("expected stale-handle KeyError")
    except KeyError:
        pass

    # erase-nonexistent / double-erase are rejected, not silent.
    try:
        sl.erase(hb)
        raise AssertionError("double erase should raise")
    except KeyError:
        pass

    # EXTENSION: keyed hybrid, O(1) both ways, consistent across erase.
    k = _RefKeyedStickyList()
    k.insert_keyed("aapl", 100)
    hmsft = k.insert_keyed("msft", 200)
    assert k.get_by_key("aapl") == 100 and k.get_by_key("msft") == 200
    k.erase(hmsft)
    assert "msft" not in k._by_key
    try:
        k.get_by_key("msft")
        raise AssertionError("erased key must be gone")
    except KeyError:
        pass
    assert k.get_by_key("aapl") == 100  # untouched handle still resolves


if __name__ == "__main__":
    tests()
    print("All tests passed.")

"""Extension 3 (Staff) — Deferred, budgeted, cancellable recalculation.

Ten thousand cells depend on `A1` and a slider is bound to it. At sixty frames a second the eager
policy recomputes six hundred thousand cells a second and the UI dies. The README's follow-up
answers "debounce, and make the pass cancellable with a generation counter" — this is that answer
built, and building it means renegotiating a guarantee.

**The tension.** `set` currently promises: *after a successful `set`, the edited cell and its entire
transitive dependent set are consistent with the new source.* That promise puts the cost of the
whole dependent subgraph on the writer's critical path, which is exactly the cost the slider cannot
pay. You cannot keep the promise as written and also be interruptible: an interrupted pass is a
sheet with two generations of values in it, which is the failure mode the "errors are values, not
exceptions" decision exists to prevent.

The alternative resolution — keep the promise, debounce in the UI — is worse than it looks. It puts
the correctness argument in the view layer, and it still cannot interrupt a pass that has already
started, so one edit to a heavy cell janks regardless of how few edits reach the engine.

**Resolution.** Weaken the promise on the *write* side and keep it on the *read* side:

    set(address, source) guarantees that the edited cell and its transitive dependent set are
    INVALIDATED before it returns, and that no subsequent get() ever observes a value computed
    from a superseded input. It no longer guarantees that the work has been done.

Everything follows from that one sentence. Correctness lives in `value()`, which recomputes a stale
cell on read and recurses into stale precedents, so the recalculation *pass* is demoted from "the
definition of correctness" to "a cache-warming optimisation". That demotion is what makes the rest
legal: a pass may be given a budget, may stop halfway, and may be abandoned mid-flight when a newer
edit arrives, because a partly-warmed cache is still a correct sheet and needs no rollback. A
generation counter is then sufficient — there is nothing to undo, only work to stop wasting.

What the caller loses: `get` is no longer O(1) after an edit, so read latency is now data
dependent, and a UI that repaints a screenful of cells pays the deferred bill in the paint. What it
gains: an edit costs O(cells invalidated) instead of O(cells evaluated), fifty slider edits collapse
into one recomputation, and a cell nobody looks at is never computed at all. The weakened promise is
made *observable* rather than merely weaker: `stale_count()` is the "calculating…" indicator, and
`flush(budget)` is how a caller buys back the eager behaviour when it wants it. The `Sheet` contract's
other promise — that the policy changes when work happens and never what the values are — survives
intact and is asserted below.

**The part that bites.** `set` mutates the cell and both directions of the graph, *then* looks for a
cycle, then unwinds all three. Deferred recalculation adds a fourth piece of state — the stale set —
and `Sheet.set`'s rollback knows nothing about it. Any bookkeeping done before `super().set()`
returns is bookkeeping you have to unwind yourself on the exception path. The obvious optimisation
"an edit supersedes the pending recompute of the cell being edited, so drop its stale mark first" is
correct on every happy path and silently corrupts the sheet on the rejected one: the edit rolls
back, the cell keeps its old formula and its stale input, and the mark that would have refreshed it
is gone — so the cell serves a stale value forever, with nothing left in the sheet to indicate it.
`OptimisticDeferredSheet` below is that bug, demonstrated rather than described. The rule it teaches:
derive recalculator state only inside `on_change`, which `Sheet.set` calls after the cycle check as
its last act, and let the existing rollback stay total by never giving it anything new to restore.

Client contract delta: `set`'s completeness guarantee is replaced by the invalidation guarantee
above; `get`, `display` and error propagation are unchanged, as is the cycle-rejection rollback.
New reads: `stale_count()`. New call: `flush(budget=None, on_cell=None) -> FlushReport`.

    python3 problems/spreadsheet-engine/extension_3_deferred_recalc.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from solution import (
    CellRef,
    CircularReferenceError,
    FunctionRegistry,
    Recalculator,
    Sheet,
    Value,
)


@dataclass(frozen=True, slots=True)
class FlushReport:
    """What a warming pass got through. `abandoned` means a newer edit superseded it."""

    computed: int
    remaining: int
    abandoned: bool


class DeferredRecalculator(Recalculator):
    """Invalidate on write; compute on read; warm the cache in interruptible passes.

    The stale set is expanded eagerly at edit time (it is a set union over `affected_order`, which
    is graph work, not evaluation work) so that `value` can answer "is this cell stale" in O(1)
    without walking anything. `generation` advances on every edit and is the cancellation signal.
    """

    def __init__(self) -> None:
        self._stale: set[CellRef] = set()
        self.generation = 0
        self.recomputes = 0

    # -- Recalculator ---------------------------------------------------------

    def on_change(self, sheet: Sheet, changed: CellRef) -> None:
        # Called by Sheet.set only after the cycle check has passed. Everything this touches is
        # therefore already committed, which is why the existing rollback stays total.
        self._stale.update(sheet.graph.affected_order(changed))
        self.generation += 1

    def value(self, sheet: Sheet, ref: CellRef) -> Value:
        if ref in self._stale:
            self._stale.discard(ref)  # discard first: computing recurses back through here
            self.recomputes += 1
            sheet.store_value(ref, sheet.compute(ref))
        return sheet.cached(ref)

    # -- the pass -------------------------------------------------------------

    def stale_count(self) -> int:
        return len(self._stale)

    def forget(self, ref: CellRef) -> None:
        """Drop a stale mark. Nothing in the correct design calls this; the bug demo does."""
        self._stale.discard(ref)

    def flush(
        self,
        sheet: Sheet,
        budget: int | None = None,
        on_cell: Callable[[CellRef], None] | None = None,
    ) -> FlushReport:
        """Warm up to `budget` cells. Abandons the moment a newer edit arrives.

        Order is deterministic but not topological, and it does not need to be: computing a cell
        recurses into its stale precedents through `value`, so any order produces the same values
        and each cell is still computed exactly once per generation.
        """
        started_at = self.generation
        computed = 0
        while self._stale:
            if budget is not None and computed >= budget:
                break
            if self.generation != started_at:
                return FlushReport(computed, len(self._stale), abandoned=True)
            ref = min(self._stale)
            before = self.recomputes
            self.value(sheet, ref)
            computed += self.recomputes - before
            if on_cell is not None:
                on_cell(ref)
        return FlushReport(computed, len(self._stale), abandoned=self.generation != started_at)


class DeferredSheet(Sheet):
    """A `Sheet` wired to a `DeferredRecalculator`, plus the calls the weakened contract owes.

    A subclass because `flush` must take the sheet's lock, and the lock is private. Note where the
    edit counter is incremented: *after* `super().set()` returns. A rejected edit is not an edit.
    """

    def __init__(self, functions: FunctionRegistry | None = None) -> None:
        self.calc = DeferredRecalculator()
        super().__init__(functions=functions, recalculator=self.calc)
        self.edits = 0

    def set(self, address: str, source: str) -> None:
        super().set(address, source)
        self.edits += 1

    def stale_count(self) -> int:
        with self._lock:
            return self.calc.stale_count()

    def flush(
        self,
        budget: int | None = None,
        on_cell: Callable[[CellRef], None] | None = None,
    ) -> FlushReport:
        with self._lock:
            return self.calc.flush(self, budget, on_cell)


class OptimisticDeferredSheet(DeferredSheet):
    """The plausible wrong turn, kept so the demo can show it failing.

    "This cell is about to be rewritten, so its pending recompute is moot — drop the mark before
    applying the edit." True whenever the edit is applied. `Sheet.set` restores the cell, the
    formula and both graph directions when it is not, and cannot restore this.
    """

    def set(self, address: str, source: str) -> None:
        self.calc.forget(CellRef.parse(address))
        super().set(address, source)


class _CountingSheet(Sheet):
    """Eager baseline that counts evaluations, so the demo can compare costs rather than assert them."""

    def __init__(self) -> None:
        super().__init__()
        self.computations = 0

    def compute(self, ref: CellRef) -> Value:
        self.computations += 1
        return super().compute(ref)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

FAN_OUT = 300
DRAG = [float(v) for v in range(1, 51)]  # a slider dragged across fifty positions


def build(sheet: Sheet) -> Sheet:
    sheet.set("A1", "1")
    for i in range(1, FAN_OUT + 1):
        sheet.set(f"B{i}", f"=A1*{i}")
    return sheet


def main() -> None:
    eager = build(_CountingSheet())
    deferred = build(DeferredSheet())
    assert deferred.stale_count() == FAN_OUT + 1, deferred.stale_count()
    print(f"loaded A1 plus {FAN_OUT} dependents; deferred sheet computed nothing yet")

    # -- the slider drag -----------------------------------------------------
    eager.computations = 0
    deferred.calc.recomputes = 0
    for position in DRAG:
        eager.set("A1", str(position))
        deferred.set("A1", str(position))

    assert eager.computations == len(DRAG) * (FAN_OUT + 1) == 15_050, eager.computations
    assert deferred.calc.recomputes == 0, "a deferred edit evaluates nothing"
    assert deferred.stale_count() == FAN_OUT + 1
    report = deferred.flush()
    assert report == FlushReport(computed=FAN_OUT + 1, remaining=0, abandoned=False), report
    print(
        f"\n{len(DRAG)} edits to A1: eager evaluated {eager.computations} cells, "
        f"deferred evaluated {report.computed} after one flush"
    )

    # Same values, different timing -- the Sheet contract's policy-independence promise survives.
    for address in ("A1", "B1", "B7", f"B{FAN_OUT}"):
        assert deferred.get(address) == eager.get(address), address
    assert deferred.get(f"B{FAN_OUT}") == DRAG[-1] * FAN_OUT
    print(f"  both sheets agree cell for cell; B{FAN_OUT} = {deferred.display(f'B{FAN_OUT}')}")

    # -- budget: a pass may stop early -----------------------------------------
    deferred.set("A1", "2")
    assert deferred.stale_count() == FAN_OUT + 1
    partial = deferred.flush(budget=100)
    assert partial == FlushReport(computed=100, remaining=201, abandoned=False), partial
    # A half-warmed cache is still a correct sheet: an unwarmed cell computes on read.
    assert deferred.get(f"B{FAN_OUT}") == 2.0 * FAN_OUT
    print(f"\nflush(budget=100) warmed 100 cells, left {partial.remaining}; reads still exact")

    # -- cancellation: a newer edit abandons the pass in flight ----------------
    fired: list[CellRef] = []

    def interrupt(ref: CellRef) -> None:
        fired.append(ref)
        if len(fired) == 5:
            deferred.set("A1", "7")  # the user moved the slider again, mid-pass

    abandoned = deferred.flush(on_cell=interrupt)
    assert abandoned.abandoned is True and abandoned.computed == 5, abandoned
    assert abandoned.remaining == FAN_OUT + 1, abandoned
    assert deferred.get(f"B{FAN_OUT}") == 7.0 * FAN_OUT, "abandoning must not cost correctness"
    assert deferred.get("B9") == 63.0
    print(
        f"  an edit at cell 5 abandoned the pass after {abandoned.computed} cells; "
        f"B{FAN_OUT} still reads {deferred.display(f'B{FAN_OUT}')}"
    )

    # -- the rejected cycle must still roll back completely --------------------
    def stale_after_rejected_cycle(sheet: DeferredSheet) -> Value:
        """B1 is stale with a cached value from before A1 moved. Then a self-reference is rejected."""
        sheet.set("A1", "10")
        sheet.set("B1", "=A1*2")
        assert sheet.get("B1") == 20.0
        sheet.set("A1", "50")  # B1 now stale, still caching 20
        try:
            sheet.set("B1", "=B1+1")
        except CircularReferenceError as exc:
            assert str(exc) == "B1 -> B1", str(exc)
        else:
            raise AssertionError("a self-reference must be rejected")
        return sheet.get("B1")

    good = DeferredSheet()
    bad = OptimisticDeferredSheet()
    assert stale_after_rejected_cycle(good) == 100.0
    assert stale_after_rejected_cycle(bad) == 20.0, "the bug demo is supposed to be broken"
    print("\nrejected cycle: correct sheet reads B1 = 100.0, optimistic sheet reads B1 = 20.0 (stale)")

    # And the rollback is total over the new state too, not just the cell and the graph.
    victim = DeferredSheet()
    victim.set("A1", "3")
    victim.set("C1", "=A1+1")
    victim.flush()
    victim.set("A1", "4")  # leave real pending work outstanding across the rejected edit
    before = (victim.edits, victim.calc.generation, victim.stale_count())
    try:
        victim.set("C1", "=C1*2")
    except CircularReferenceError:
        pass
    else:
        raise AssertionError("cycle should have been rejected")
    assert (victim.edits, victim.calc.generation, victim.stale_count()) == before, "no residue"
    assert victim.graph.precedents(CellRef.parse("C1")) == {CellRef.parse("A1")}
    assert victim.graph.dependents(CellRef.parse("A1")) == {CellRef.parse("C1")}
    assert victim.get("C1") == 5.0, "the pending edit survived the rejected one"
    print(f"  edits/generation/stale unchanged at {before}; C1 recomputes to 5.0 as it should")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()

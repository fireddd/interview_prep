# Extensions — Cross-Platform UI Toolkit

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **A widget never learns about
pixels** — it measures against `Constraints`, is arranged into a `Rect`, and asks a `Renderer` for
the only two metrics it is allowed to know. And **the widget tree is the only shared truth** —
layout, painting, hit-testing and event propagation are four different walks over the same nodes,
so anything you add has to survive all four.

## Extension 1 — A `Divider` widget and a `StackLayout` *(SDE-1)*

**Ask.** Add a horizontal rule that stretches to whatever width it is offered, and an overlay
layout that gives every child the same origin so later children paint on top of earlier ones.

**Requirements.**
1. `Divider` is a `Widget` leaf: it measures as "all the width you will give me, one row tall", so
   it is the first widget in the toolkit that wants its *constraint* rather than its natural size.
   Shrink the shell and it shrinks with it.
2. `StackLayout` is a `LayoutStrategy`: measure returns the union (max on each axis, not a sum),
   arrange gives every child the container's origin clipped to the container's rect.
3. Neither costs the core file anything: no change to `Widget`, `Container`, `UiApp`, or any
   existing strategy.

**Contract delta.** None. `Divider(...)` goes into any `Container` like any other leaf;
`StackLayout()` goes exactly where `RowLayout`/`ColumnLayout` go. Both honour the existing rules —
measure never exceeds the constraints, arrange places children inside the rect it was handed — and
hit-testing keeps working for free, because `Widget.hit_test` already walks `reversed(children())`
so the topmost overlay child wins.

**Why this tier.** This is the Strategy and Composite seams working exactly as advertised, and the
point of doing it is what you notice on the way. `StackLayout` is the natural place to want
*centring* — an overlay badge belongs in the middle of the button, not glued to its top-left. You
cannot write it. `ColumnLayout.arrange` re-measures each child inside the arrange pass, so a
strategy only ever sees "what the child wants", never "how much room is left over" as a separate
quantity it can halve. The extension left-aligns and says so, rather than faking it. Extension 3 is
where that fusion stops being a cosmetic limitation and starts being a correctness problem.

Solution: [`extension_1_divider_and_stack.py`](extension_1_divider_and_stack.py)

## Extension 2 — Focus management and keyboard traversal *(Senior)*

**Ask.** Add keyboard focus. Tab moves forward through focusable widgets, Shift-Tab backwards, and
key events reach the focused widget through the same capture/bubble machinery clicks use.

**Requirements.**
1. Tab order must survive widgets being **added and removed** mid-session — including the focused
   one disappearing — without the client re-seeding anything.
2. Focus must agree with the meanings `visible` and `enabled` already have. A hidden widget is out
   of the layout, so it is out of the tab order. A disabled widget "occupies space but runs no
   handlers", so it still takes room but cannot be focused.
3. Key events have no coordinate, so they cannot be hit-tested. They must still produce the same
   `["capture:root", ..., "bubble:root"]` visiting order, and a capture-phase `stop_propagation`
   must still cancel the bubble phase entirely.

**Contract delta.** Additive but stateful. `FocusManager(root).register(w, ...)` marks tab stops;
`focus_next()`/`focus_prev()`/`focus(w)` move the cursor and return the newly focused widget or
`None`. `KeyRouter.press(key)` returns a visiting order in `UiApp.dispatch`'s exact shape. `UiApp`
is untouched, and a client that never constructs a `FocusManager` sees no change at all.

**Why this tier.** The whole design turns on one decision: **do not store the tab order.** The
tempting implementation is a list plus an integer index, and it is wrong within about two client
calls — `container.add(...)` and `widget.visible = False` are both public, neither notifies anyone,
and an index into a stale list silently points at the wrong widget. So the order is *derived* on
every query, as the depth-first walk of visible, enabled, registered widgets, reusing
`Container.children()` (which already filters invisibles). Adding a button makes it reachable with
no bookkeeping; hiding one removes it the same way.

That leaves the genuinely hard case, which is the one interviews are actually asking about: what
happens when the *focused* widget vanishes. Resetting to the first tab stop is the common answer
and it is user-hostile — deleting a row in a form throws you back to the top of the page. So the
manager remembers a second thing, the widget that *preceded* the focused one, and resumes from
there; if the anchor is gone too it walks up `parent` until it finds something still in the tree.
The result is that tabbing after a deletion continues from the hole. `focused` is a property that
re-validates rather than a stored flag, so a widget that was disabled a moment ago reports as
unfocused without anyone calling in to say so.

The router closes the loop on the README's second sharp edge. A capture-phase stop already kills
the bubble phase; here it must *also* suppress the default focus move, which is precisely how a
widget claims Tab for itself (a grid, a text field with indentation). The demo asserts the stopped
Tab leaves `focused` where it was.

Solution: [`extension_2_focus_manager.py`](extension_2_focus_manager.py)

## Extension 3 — How many layout passes does the toolkit promise? *(Staff)*

**Ask.** Add a `WrapLabel` whose height depends on the width it is given, then state — precisely
and executably — how many measure/arrange rounds the toolkit performs and what it does when the
geometry never settles.

**Requirements.**
1. Width-dependent sizing must actually work: put a wrap label in a column and the widgets below it
   move down by the right number of rows.
2. Trees with no width-dependent widget must not pay for the machinery.
3. Non-convergence must be a *reported* condition, not an exception and not an infinite loop, and
   the tree must be fully arranged and paintable either way.

**The tension.** `UiApp.layout` says "Two passes, never interleaved" and the code says otherwise:
`ColumnLayout.arrange` calls `child.measure(...)` again, inside the arrange pass. That fusion is not
sloppiness, it is what keeps every strategy about eight lines long — and it is *harmless* as long as
measuring is idempotent, which it is for every widget in the core, because none of their sizes
depend on the width they end up with.

`WrapLabel` destroys the idempotence. Measure says 37×1; arrange offers 16; the widget becomes 16×3;
the column that sized itself around a 1-row child is now two rows too short; re-measuring the column
changes the width offered to the label, which changes its height again. Measure and arrange are
mutually recursive, and the two-pass promise is simply false.

Three answers exist. **Unfuse the passes** — give arrange the measured sizes so it never re-measures
— which is the textbook fix and rewrites every strategy, every custom layout a client has already
written, and still does not help, because the label's height genuinely is unknown until the width is
decided. **Forbid it** — declare width-dependent widgets out of scope, which makes text wrapping,
the single most common thing a real UI does, impossible. Or **keep the fusion and bound it**:
iterate measure/arrange to a fixed point, cap the iteration, and report honestly when the cap is hit.

The third is the only one that scales, and the reason is worth saying out loud: layout convergence
is not a property the toolkit can decide, because the widget set is open *by design* — that openness
is the entire reason `Widget` is abstract. Someone will eventually write a widget with no fixed
point (the demo writes one deliberately: `OscillatingLabel` wants to be one column wider when it is
even and one narrower when it is odd). A contract that assumes convergence is a contract that
crashes on a widget it was designed to accept.

So the promise is renegotiated, explicitly, in three clauses. **At most `max_passes` rounds**
(default 3, and a round is one full measure+arrange). **Always terminating, always arranged** — on
return the tree is paintable no matter what happened, so a pathological widget degrades the layout
instead of taking down the frame. **Convergence is data**: `layout()` now returns a `LayoutResult`
instead of `None`, carrying `passes`, `converged`, and the names of the widgets still moving. That
return-type change is the real client-contract delta, and it is confined to a new `ReflowApp` that
*composes* a `UiApp` — the old class keeps its old signature for the width-independent trees it was
always correct for.

Two details carry their weight. Convergence is detected by comparing full geometry snapshots
round-to-round, not by trusting widgets to report that they moved — the same reason extension 2
derives its tab order instead of storing it. And `ReflowApp` scans the tree once for a `reflows`
flag: a tree of plain `Label`s and `Button`s is stable by construction, takes exactly one pass, and
skips even the verification round. The `MeasureCache` renderer decorator makes the repeated rounds
affordable (the demo asserts hits outnumber misses), which matters because the fused design measures
each child at least twice per round *before* you add any iteration on top.

Solution: [`extension_3_reflow_wrapping.py`](extension_3_reflow_wrapping.py)

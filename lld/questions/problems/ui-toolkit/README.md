# Cross-Platform UI Toolkit

> Build a widget framework whose component tree knows nothing about the platform it draws on:
> measure and arrange, paint through a renderer interface, and deliver input by capture and bubble.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/ui-toolkit)

## Problem

You are building the toolkit, not the app. Application teams will write `Container` trees full of
buttons and labels; your job is the machinery underneath - how a tree of components turns into
positioned rectangles, how those rectangles turn into whatever the current platform draws with,
and how a click at coordinate (12, 6) finds the widget that should react to it.

The requirement that shapes everything is that the same tree must run on more than one platform.
A terminal, a browser, a native window and a test harness all have to render the same
`Container(Label, Button)` without the widget classes knowing which one is active. That rules out
the obvious inheritance answer - `TerminalButton`, `HtmlButton`, `NativeButton` - because the
number of classes becomes widgets times platforms, and every new widget has to be written three
times. The answer is Bridge: widgets form one hierarchy that varies by behaviour, renderers form
another that varies by platform, and widgets hold a renderer rather than inheriting from one.

The second structural idea is that layout is a separate pass from painting, and it has two
sub-passes. Measure runs bottom-up: a parent offers each child a constraint, the child reports the
size it wants, and the parent aggregates. Arrange runs top-down: now that the parent knows its own
box, it assigns each child a concrete rectangle. Fusing these - deciding where a widget goes while
you are still finding out how big it wants to be - is the single most common design error here,
and it is why a naive toolkit cannot centre anything or right-align a button row.

Input is the third piece and it runs opposite to layout. A click carries coordinates, so the tree
is hit-tested to find the deepest widget under the point; then the event travels from the root
down to that target (capture) and back up to the root (bubble), giving ancestors a chance to
intercept before the target sees it and to react after. This is what makes "close the dialog when
anything inside it is clicked" a handler on the dialog rather than a handler on every descendant.

## Requirements

### Functional

1. Widgets compose into a tree; a container holds children and a leaf does not, but both are
   usable wherever a widget is expected.
2. Layout runs as two passes: `measure(constraints)` bottom-up, then `arrange(rect)` top-down.
3. A container's arrangement policy is pluggable; provide at least vertical and horizontal stacking
   with configurable spacing, and container padding.
4. Painting goes through a renderer interface with a small primitive set; provide at least two
   renderers producing different artifacts from the same tree.
5. Hit-testing maps a point to the deepest visible widget containing it, with later siblings
   winning overlaps.
6. Events dispatch in two phases - capture from root to target, then bubble from target to root -
   and any handler may stop propagation.
7. Widgets can be hidden, which removes them from layout, painting and hit-testing, and disabled,
   which keeps them laid out and painted but runs no handlers.
8. Handlers register per event type and per phase, so a container can intercept clicks on the way
   down without stealing them on the way up.

### Non-functional

Layout must be deterministic and produce the same geometry for the same tree and constraints,
because that is what makes the toolkit testable without a screen. The renderer interface must stay
small: every primitive added is work for every future platform. A single mutation should not force
a full-tree relayout in principle, though this implementation relayouts eagerly and names that as
the simplification. All of this is single-threaded by construction - UI toolkits universally
confine tree mutation to one thread, and pretending otherwise is worse than admitting it.

### Out of scope

Damage tracking and partial repaint, animation and a frame clock, focus management and keyboard
navigation order, scrolling and clipping to a viewport, text wrapping and internationalised text
shaping, styling cascades and themes beyond a style tag passed through to the renderer, data
binding, and accessibility trees.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Size` | Immutable width/height pair returned by measure |
| `Rect` | Immutable box with `contains` for hit-testing and `inset` for padding |
| `Constraints` | What a parent offers a child during measure |
| `Renderer` | Abstract drawing primitives; the implementor side of the Bridge |
| `TerminalRenderer` | Paints into a character grid and returns the screen as text |
| `HtmlRenderer` | Emits absolutely positioned markup from the same tree |
| `Widget` | Abstract tree node: bounds, parent, handlers, layout and paint contract |
| `Label` | Leaf widget rendering a run of text |
| `Button` | Leaf widget rendering a bordered caption and counting clicks |
| `Container` | Composite widget: children plus a `LayoutStrategy` and padding |
| `LayoutStrategy` | Abstract arrangement policy for a container's children |
| `ColumnLayout` | Stacks children vertically with spacing |
| `RowLayout` | Stacks children horizontally with spacing |
| `EventType` | Enum of input kinds |
| `Phase` | Enum of propagation phases: capture and bubble |
| `Event` | Mutable event carrying coordinates, target, phase and a stop flag |
| `UiApp` | Shell: owns the root and the renderer, runs layout, render and dispatch |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Two audiences again: **application teams**, who assemble trees and attach handlers, and **platform
authors**, who implement a renderer. The renderer interface is the narrower and more expensive
contract — every primitive added is work for every platform that will ever exist.

### `Container.add(*widgets) -> Container`
- **Guarantees** children are laid out, painted and hit-tested in insertion order, and that a
  container is usable anywhere a widget is, however deeply nested.
- **Caller must** not add a widget that already has a parent, and must not create a cycle. Neither
  is checked, and both turn painting and hit-testing into infinite recursion.

### `app.layout() -> None`
- **Caller must** call this before `render` or `dispatch`, and again after any change that could
  affect geometry. Nothing invalidates automatically. Before the first `layout`, every widget's
  bounds are the empty rectangle, so hit-testing finds nothing.
- **Guarantees** measure completes for the whole tree before arrange begins — the two passes are
  never interleaved. A child is asked how big it wants to be while the answer can still influence
  its parent, and told where it is only once the parent's own box is final.
- **Guarantees determinism**: the same tree and the same size produce byte-identical geometry, every
  time, with no screen involved. This is what makes layout assertable in a unit test.
- **Silently clips** a widget whose measured size exceeds the rectangle it is given. Overflow is not
  reported and not an error.

### `app.render() -> str`
- **Guarantees** the widget tree is untouched by rendering, so the same tree rendered through two
  renderers produces two artifacts from one state. Swapping the renderer is the only thing that
  changes the platform — no widget class knows which one is active.
- **Guarantees** an invisible widget contributes nothing: it is skipped in layout, paint **and**
  hit-testing, so hiding it reflows its siblings into the space it was occupying. This is the
  documented difference from `enabled`, which keeps the widget laid out and painted and only
  suppresses its handlers. Hiding moves the UI; disabling does not.

### `app.dispatch(event) -> list[str]`
Returns the visiting order as `phase:name` strings — the observable that makes the phase model
testable rather than a claim.
- **Guarantees** the target is the **deepest visible widget** containing the point, with later
  siblings winning an overlap. A point outside everything targets the root rather than returning
  nothing.
- **Guarantees** the event visits every ancestor from root to target (capture), then target back to
  root (bubble). An ancestor can therefore intercept *before* the target reacts as well as after.
- **`stop_propagation()` truncates everything that remains, including the phase change.** Called by
  a capture handler on an ancestor, it means the target's own handlers never run and the bubble
  phase never happens at all. It is not "skip the rest of this phase".
- A **disabled** widget stays a valid hit-test target and runs none of its own handlers; the event
  still travels through its ancestors as usual.
- **Does not isolate handler failures.** An exception from an application handler propagates out of
  `dispatch` and abandons the remaining phases, so one buggy handler can stop a container ever
  seeing the bubble. Handlers must not raise.
- **The chain is captured before dispatch begins.** A handler that removes a widget mid-dispatch
  does not stop that widget from receiving the event.

### Implementing a `Renderer`
- **Caller must** implement `begin_frame`, `end_frame`, `draw_box`, `draw_text` and `measure_text`,
  and nothing else — that is the whole surface. `measure_text` is the only platform fact a widget is
  permitted to ask for, and it is called during measure, so it must be cheap and pure.
- **Guarantees** any widget written against this interface works on your platform without
  modification, and vice versa. The price is that the interface is a lowest common denominator: a
  widget cannot reach a native control even where one exists.

### Read-only views
`widget.bounds` (valid only after `layout`, and rewritten by the next one), `widget.parent`,
`widget.children()`, `Button.clicks`. `bounds` is a live snapshot of a value the next layout will
overwrite — do not cache it across a mutation.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — widgets know their own coordinates

Every widget stores `x, y, width, height` and a `draw()` that writes into the character grid. The
form is built by giving the panel `(0,0)`, the title `(2,1)`, the hint `(2,2)` and the button row
`(2,3)`. It renders correctly on the first try.

**What breaks.** Set `hint.visible = False`. The hint vanishes and leaves a blank line; the button
row is still at `y=3` because nothing recomputed it. Every conditional widget forces the author to
hand-edit the coordinates of everything below it, and one missed edit is a hole in the UI.

### V2 — measure, then arrange

Two passes. `measure(constraints, renderer)` runs bottom-up and returns the size a widget wants;
`arrange(rect)` runs top-down and tells it where it actually is. `Container` stacks children and
skips invisible ones, so hiding the hint moves the button row up on the next `layout()`.

**What breaks.** Save and Cancel must sit side by side inside a column. Stacking is baked into
`Container`, so the fix is a second container class — and then a third for grids — each
re-implementing padding, the invisible-child filter and the recursion into sub-containers.

### V3 — stacking as a strategy

`LayoutStrategy` takes `(children, constraints, renderer)`; `ColumnLayout` and `RowLayout` are
instances with a `spacing` field. `Container` keeps the composite duties — children, padding,
visibility — and delegates placement.

**What breaks.** `paint_self` still writes characters, and `measure` needs to know how wide "Save"
is, which only the platform knows. Shipping to the browser means a per-platform branch inside every
widget class: widgets × platforms.

### V4 — one renderer interface, one event path

`Renderer` is the seam: `measure_text`, `draw_box`, `draw_text`, plus frame hooks. The same tree
drives `TerminalRenderer` and `HtmlRenderer`. Input mirrors it — `hit_test` finds the target,
`dispatch` walks the ancestor chain down in capture and back up in bubble.

**What it costs.** The renderer interface is a treaty every platform must implement in full, which
is why it stays four methods and why a native date picker is unreachable. Layout also measures
twice: `arrange` re-measures each child rather than caching the measure pass, and there is no dirty
flag — `layout()` re-runs the whole tree. Fine at this size; the named next step, not built.

## Design patterns

**Bridge** is the point of the exercise. `Widget` is the abstraction hierarchy and `Renderer` is
the implementor hierarchy, and they vary independently: adding a `Checkbox` costs one class and
works on every renderer, while adding a `NativeRenderer` costs one class and works with every
widget. The seam is `paint_self(renderer)`, which is the only place a widget touches the platform,
and `measure_text`, which is the only platform fact a widget is allowed to ask for. Note what
would happen without it: `TerminalButton` and `HtmlButton` would duplicate the click counting, the
padding constant and the measure logic, and the third platform would triple it.

**Composite** is `Container`. It is a `Widget` that holds `Widget`s, so a panel of buttons nests
inside a form inside a window with no special cases in layout, painting, hit-testing or event
propagation. `children()` returning an empty tuple on the base class is what lets `paint` and
`hit_test` be written once for leaves and containers alike.

**Strategy** is `LayoutStrategy`. Arrangement is the thing containers actually differ in, and
making it a separate object rather than a `Container` subclass means a grid layout is a new
strategy rather than a new container type, and a container can change its layout at runtime. Both
`ColumnLayout` and `RowLayout` implement the same two methods, which mirrors the two passes.

**Chain of Responsibility** is event propagation. `UiApp.dispatch` builds the ancestor chain from
the hit-test target and walks it twice, and `Event.stop_propagation` truncates the walk. The
capture phase is the part candidates forget: it exists so an ancestor can intercept before the
target reacts, which is how modal overlays and drag handlers are implemented.

**Template Method** is `Widget.paint`: the base class fixes the order - self first, then children,
skipping the whole subtree if invisible - and subclasses supply only `paint_self`. That guarantees
no widget can accidentally paint over its own children or forget to recurse.

## Key decisions and trade-offs

I chose Bridge over a widget hierarchy per platform because the cost model is multiplicative
otherwise. The trade-off is that the renderer interface becomes a lowest common denominator: it
has `draw_box` and `draw_text` and nothing else, so a widget cannot use a native platform control
even when one exists. Real toolkits split on exactly this line - Flutter draws everything itself
and gets perfect consistency, React Native maps to native controls and gets platform fidelity at
the cost of a much wider bridge. I would widen the interface only when a specific widget cannot be
built from the primitives, and I would add it as an optional capability query rather than a
required method, so existing renderers keep compiling.

I chose two-pass measure/arrange over a single positioning pass. Single-pass is simpler and
sufficient if every widget's size is intrinsic, and it becomes impossible the moment a child needs
to know the space available - centring, right-alignment, or a child that fills the remainder. The
cost is that measure can be called more than once per widget per frame: `ColumnLayout.arrange`
re-measures each child rather than caching the result from the measure pass. That is O(n) redundant
work and it is the first thing I would fix, by having measure store its result on the widget and
having arrange read it, with a dirty flag to invalidate. I left it uncached because the caching
protocol is where two-pass layout gets subtle and I would rather the pass structure be legible.

I chose to relayout the entire tree on any change rather than track damage. For a form with twenty
widgets that is free, and damage tracking is a genuinely hard subsystem - you need per-widget dirty
flags, a way to know whether a change affects only paint or also size, and a merge of invalidated
rectangles. I would add it when the tree got into the thousands, and the first step would be
separating "needs repaint" from "needs relayout", because most changes are the former.

I chose `enabled` and `visible` as two distinct flags with different semantics. Invisible removes a
widget from layout, paint and hit-testing entirely - it stops occupying space, and the demo shows a
button row moving up a row when a label is hidden. Disabled keeps the widget laid out and painted
in a disabled style, and only suppresses handlers. Conflating them is a real bug in real toolkits:
a disabled button that stops taking space makes the UI jump.

I chose to have `fire` check `enabled` rather than have `dispatch` skip disabled widgets when
building the chain. A disabled widget must still be a valid hit-test target, because otherwise the
click falls through to whatever is behind it - which for a disabled button inside a panel means the
panel handler runs, and the user has just triggered the thing the disabled state was meant to
prevent. Blocking at the handler rather than at the chain is the safe default.

## Concurrency and failure modes

There is no shared mutable state across threads here and no locks, deliberately. Every mainstream
UI toolkit confines tree mutation and event dispatch to a single thread, because the alternative -
locking the widget tree - deadlocks the first time a handler triggers a layout that calls back into
application code. The correct pattern for background work is a queue drained on the UI thread,
which is a `post_to_main_thread(callable)` on `UiApp` and is not implemented here.

The failure modes that do exist are structural. A handler that mutates the tree during dispatch is
iterating over a chain captured before the mutation, so a widget removed mid-dispatch still
receives the event; a real toolkit either defers structural changes to the end of the frame or
revalidates the chain at each step. A handler that raises propagates out of `dispatch` and aborts
the remaining phases, which means one buggy application handler can prevent a container from ever
seeing the bubble - wrapping `fire` in a try/except and logging is the same isolation argument that
a logging framework makes for handlers.

A cycle in the tree - adding a container to itself as a descendant - makes `paint`, `hit_test` and
`path_from_root` all recurse forever. `add` does not check, which is a real gap; the cheap fix is
rejecting a widget that already has a parent, which also prevents the subtler bug of one widget
appearing in two places and getting two different `bounds`.

Layout on a constraint smaller than a widget's minimum silently clips: `min(size.width,
rect.width)` truncates rather than overflowing or erroring. That is the right default for a
terminal, and a real toolkit would surface it as an overflow warning, because silent clipping is
how UI bugs reach production.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Fusing measure and arrange. A toolkit that decides where a widget goes while
> it is still discovering how big that widget wants to be renders a plain stacked column perfectly
> and then cannot centre anything, cannot right-align a button row, and cannot give a child the
> remaining space — because those all need the parent's final box, which is not known until every
> child has reported its size. The companion trap is a capture-phase handler calling
> `stop_propagation`: it must cancel the target's own handlers *and* the entire bubble phase, not
> merely the rest of the capture walk.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Widgets compose into a tree, a container lays its children out, and a click reaches the widget under the point.
- Geometry is a `Rect`/`Size` value object and event kinds are an enum — not four loose ints and a string compared against `"click"`.

### Senior — expected
- Layout is genuinely two passes: measure bottom-up over the whole tree, then arrange top-down, never interleaved.
- Widgets hold a renderer rather than inheriting one, so widget count and platform count add instead of multiplying — no class has a platform in its name.
- Events dispatch capture-then-bubble over a chain built from the hit-test target, and any handler can truncate what remains.
- `visible` and `enabled` are distinct: one removes the widget from layout, paint and hit-testing; the other keeps its box and suppresses only its handlers.

### Staff — differentiators
- Names the cost of the Bridge honestly — the renderer interface is a lowest common denominator, and widening it taxes every platform forever — and proposes capability queries over required methods.
- Points out that relayouting the whole tree on every change is the simplification, and that the first real step is separating "needs repaint" from "needs relayout", because most changes are the former.
- Says out loud that a handler mutating the tree mid-dispatch walks a stale chain, and that a raising handler aborts the remaining phases — the same isolation argument a logging framework makes about its appenders.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Subclassing per platform. `HtmlButton(Button)` looks reasonable for the first platform and is
unrecoverable by the third. If a widget has a platform in its name, the bridge is missing.

Doing layout and painting in one pass. It works until a widget's position depends on its siblings'
sizes, which is immediately, and the symptom is that alignment and fill are impossible to express.

Measuring with the parent's full constraints for every child in a stack. A column must shrink the
constraint by what it has already consumed, or the last child believes it has the whole height and
overflows.

Hit-testing front-to-back in child order instead of reverse order. Later siblings paint on top, so
they must be tested first; getting this backwards means overlapping widgets receive each other's
clicks.

Implementing bubble but not capture, then discovering there is no way to write a modal overlay or a
drag interceptor without touching every descendant.

Letting a stopped event still reach later handlers on the same widget. `stop_propagation` has to
break out of the handler loop as well as the chain walk, or "stop" means something subtly different
depending on how many handlers a widget happens to have.

Storing absolute coordinates on widgets and forgetting to recompute them for the whole subtree when
a parent moves. This design recomputes bounds in `arrange_tree`, which is why a parent's move is
automatically correct for its descendants.

Making the renderer interface rich - `draw_rounded_rect_with_shadow`, `draw_gradient` - because the
first platform makes it easy. Every one of those is a required method on every future renderer.

## Follow-up questions

1. **How would you add a `GridLayout`?** One new `LayoutStrategy` with row and column counts;
   measure returns the summed row heights and max column widths, arrange assigns cells. Nothing
   else changes, which is the payoff for making layout a strategy rather than a container subclass.
2. **How would you support a widget that fills the remaining space?** Add a flex weight to the
   layout protocol: measure fixed children first, subtract from the constraint, then divide the
   remainder among flexible children by weight. This is the reason measure returns a size rather
   than setting one.
3. **How would you avoid relayouting the whole tree on every change?** Per-widget dirty flags with
   two levels - needs-paint and needs-layout - propagated up to the nearest ancestor whose size
   cannot change, then relayout from there. Most changes are paint-only, so the win is large.
4. **How would you implement focus and keyboard navigation?** A focus pointer on `UiApp`, a
   focusable predicate on `Widget`, and Tab moving through a depth-first traversal of focusable
   widgets. Key events then dispatch to the focused widget's chain instead of a hit-tested one,
   reusing the same capture and bubble walk.
5. **How would you add scrolling?** A container that clips children to its own bounds and offsets
   their arranged rectangles by a scroll position. It forces the renderer to grow a clip primitive,
   which is the concrete example of the bridge widening under pressure.
6. **How would you test layout without a screen?** Exactly as the demo does: assert on `bounds`
   after `layout()`. A third renderer that records primitive calls into a list gives you golden
   tests for painting, and it costs one small class because of the bridge.
7. **A handler removes a widget from the tree while the event is bubbling. What happens?** Right
   now it still receives the event, because the chain was captured up front. Defer structural
   mutations into a queue drained after dispatch, which is what browsers effectively do, or
   revalidate the parent pointer at each step.
8. **How would you support a native renderer that owns its own widget objects?** The renderer stops
   being stateless per frame and starts holding a handle per widget, which means the widget needs a
   stable identity and a create/update/destroy lifecycle rather than an immediate-mode `paint`.
   That is a real change to the bridge contract and worth naming as such.

## Complexity

Measure is O(n) node visits in principle, but this implementation re-measures during arrange, so a
full layout is O(n) measure calls plus O(n) arrange calls with a constant factor of roughly two per
node - and O(n * d) in the worst case for deeply nested containers, since a container's measure
calls its children's. Caching measure results collapses this to a strict O(n).

Painting is O(n) plus the renderer's own cost per primitive: the terminal renderer's `draw_box` is
O(perimeter), so a full frame is O(total drawn cells). Hit-testing is O(d) for a point in a
well-nested tree, since each level tests its children and descends into at most one, degrading to
O(n) when siblings overlap heavily. Dispatch is O(d) for the chain plus O(handlers) per node,
walked twice.

Space is O(n) for the tree and O(width * height) for the terminal renderer's grid; the HTML
renderer is O(primitives emitted).

## Run it

```bash
python3 problems/ui-toolkit/solution.py
```

The demo builds one form - a panel with two labels and a row of two buttons - lays it out, and
prints it as ASCII art, then renders the identical tree through the HTML renderer to show the
bridge. It then clicks Save and prints the full capture-then-bubble path, has the panel stop
propagation so the root never sees a Cancel click, shows a disabled button ignoring a click while
keeping its space, hides a label and shows the button row reflowing upward, and finishes with a
click that misses every child and lands on the root.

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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```

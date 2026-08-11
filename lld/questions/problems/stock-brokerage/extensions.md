# Extensions — Stock Brokerage

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Money stays exact throughout — integer minor units, never float — and every extension asserts it.
The failure mode being avoided is specific and cheap to reproduce: one maker types `50.10` and
another ticks down from `50.30`, and in binary those are `50.1` and `50.099999999999994`. Two
dict keys, two price levels, two queues that never share time priority for what is one price.

## Extension 1 — Time in force: IOC, FOK and post-only *(SDE-1)*

**Ask.** Three new order types. **IOC** takes whatever crosses right now and kills the remainder
instead of resting it. **FOK** fills entirely at your price or not at all — never a partial,
never a resting order. **POST_ONLY** rests or is rejected, because a maker who accidentally
crosses pays the taker fee and loses the rebate.

**Requirements.**
1. Zero changes to `solution.py`. `MatchingEngine`, `OrderBook` and `Order` are untouched.
2. A killed FOK and a rejected POST_ONLY never reach the book — no id, no tape entry, no cash
   moved. Assert all three.
3. IOC's remainder must be gone from the book, not merely marked; compare against the same order
   sent `DAY`, which does rest.

**Contract delta.** None for existing callers. New callers get `TimeInForceRouter.submit(...,
tif=...)`, returning the same `(Order, list[Trade])` pair. A refused order comes back as a real
`Order` in `CANCELLED` with `filled == 0` rather than as an exception, because the caller
usually wants to reprice and retry, not unwind.

**Why this tier.** The README advertises `Allocator` as the extension seam, and this deliberately
uses a different one — everything about *routing* already lives above `OrderBook.match`. The book
answers only two questions, "what is resting?" (`depth`, `best_price`) and "sweep this taker"
(`match`), and the engine exposes both plus `cancel`. A time-in-force is therefore a decision made
*before* and *after* `submit`, and the whole extension is composition over a public surface. The
one judgement call worth having an opinion about is FOK: it is a pre-trade check, so it must read
depth and refuse, never send-and-unwind. Unwinding a partial fill means printing trades you then
have to bust.

Solution: [`extension_1_time_in_force.py`](extension_1_time_in_force.py)

## Extension 2 — A stop desk *(Senior)*

**Ask.** Stop-limit orders, plus a stop trigger that is correct during a multi-level sweep. A
market order sweeping down through the book can trip a stop halfway, and the trigger must not be
evaluated against a book that the sweep is currently changing.

**Requirements.**
1. Stop-limit: a triggered stop becomes a limit order, so a stop-loss into a gap does not sell at
   any price at all. Show that it can *rest* rather than fill.
2. Evaluate stops against the whole price path of a sweep, not against `_last[symbol]`.
3. Cascades: a triggered stop's own prints may trip further stops. Bound the depth and report a
   halt rather than recursing.
4. Prove the failure the design prevents, do not just assert its absence.

**Contract delta.** `desk.submit(...)` returns a `SweepResult`, not `(Order, list[Trade])`.
`MatchingEngine.submit` already mixes other people's stop fills into your trade list — a caller
who sums `t.quantity` to get "my fill" is silently wrong the moment a stop trips. `SweepResult`
splits `own` from `cascade` and adds `triggered` and `halted`. A parked stop is not an order: it
has no book id, `engine.cancel` cannot reach it, and `desk.cancel_stop` raises rather than
silently succeeding on one that already went.

**Why this tier.** The stop-limit is new state, but the interesting part is what that state
collides with. `OrderBook.match` computes an allocation plan against a snapshot and then applies
it:

```python
resting = [o for o in level if o.is_open]
for maker, shares in self._allocator.allocate(taker.remaining, resting):
    maker.record_fill(shares)
```

Between the plan and its application, the book must not move. Fire a stop *during* the sweep and
it does: the outer plan says "fill raj 60", the stop's own market sell already took 30 of them,
and `record_fill` raises `InvalidOrderError: cannot fill 60 of 30`. `threading.RLock` is no help
whatsoever — this is one thread re-entering itself, which is exactly what a re-entrant lock is
for. The extension provokes that failure on purpose through the `Allocator` seam and asserts the
error text, then shows the deferred FIFO queue getting the same scenario right. The bound on the
cascade is the other half: an unbounded `_execute → _fire_stops → _execute` recursion in a thin
book is the software shape of a flash crash, and a halt that leaves the untriggered stops parked
and visible is a better outcome than one that leaves them half-applied.

Solution: [`extension_2_stop_desk.py`](extension_2_stop_desk.py)

## Extension 3 — Settlement *(Staff)*

**Ask.** A position is not what you own until it settles. Add T+1 settlement, reservations against
open orders, and tell a customer how much money they have.

**Requirements.**
1. Buying power is committed at *submission*, released as fills land, on cancel, and on the
   residual of a partial fill. Shares work the same way — shares committed to an open sell are not
   deliverable to a second one.
2. Sale proceeds are tradeable immediately and withdrawable only on the settlement session.
   Debits do not wait.
3. Detect the good-faith violation: buying with unsettled proceeds and selling before they settle.
4. Deterministic. An injected session counter, no wall clock, no sleeps.
5. Answer "how much money do I have" without lying.

**Contract delta.** `SettledBrokerage.submit(...)` returns a `FillReport` and may now *refuse* an
order that `MatchingEngine.submit` would have accepted, raising `InsufficientBuyingPower` or
`InsufficientDeliverableShares` pre-trade. A resting order now costs buying power while it rests,
so two orders that were each individually affordable are no longer both submittable — a real
behaviour change, and the point of the exercise. `AccountStatement` replaces `portfolio.cash` and
`portfolio.market_value(...)` as the reporting surface and has no `cash`, no `total`, no `value`.
`reconcile()` must be called by the operator; a settlement layer that is never reconciled is
decoration.

**The tension.** `Portfolio.cash` is a single `Money` and the type says nothing about which number
it is. In `solution.py` that is fine, because there is only one: cash moves the instant a fill
applies, so the money you have, the money you may spend and the money you may withdraw are the
same integer. Settlement splits that into three integers permanently — settled cash, buying power,
equity — and they are three answers to three different questions.

The obvious move is to add `settled_cash` and `buying_power` next to `cash`. That is the wrong
one. It leaves `Portfolio.cash` sitting there as the shortest, most obvious, most wrong thing to
reach for, and now there are three ways to be right and one way to be quietly wrong. Handing a
customer their unsettled proceeds as withdrawable cash is not a rounding error; it is an unsecured
loan nobody underwrote, and it is exactly how brokerages end up funding trades against money that
does not exist. But the layer cannot delete `Portfolio.cash` either: `solution.py` is frozen and
`MatchingEngine._settle` writes to it on every fill.

**The resolution.** Split *authority* from *record*, and make the split checkable rather than
merely documented.

1. `Portfolio` keeps its exact meaning and is never modified. It records **what happened**;
   `Portfolio.cash` is redefined in prose as *total cash on deposit, settled or not* — true about
   the past, never a spendable number.
2. `SettlementLedger` is the authority on **what may happen next**. Every risk decision goes
   through it, and it never writes to `Portfolio`.
3. Because the two are separate they can disagree, and a layer whose safety depends on everyone
   politely using the front door is not safe, it is lucky. So `reconcile()` has teeth: it compares
   the ledger's cash and share counts against `Portfolio` and raises on any drift. The extension
   deliberately submits an order straight to the engine and asserts that reconciliation catches
   it. That is the honest weakness of the design, stated and instrumented rather than hidden.
4. `AccountStatement` has no single-number accessor. The caller must name which number they mean.
   This is the part of the client contract that genuinely breaks, and it breaks on purpose: code
   that used to read `portfolio.cash` now fails with `AttributeError` instead of returning a
   plausible wrong answer. A `settled_cash` that has gone **negative** is left unclamped and
   visible for the same reason — it is the signal that gets buried the moment everything is
   collapsed into one figure.

One detail worth defending on its own: a reservation is released at the price it was *reserved*
at, not the price the fill cost. A limit buy for 100 at 58.00 that fills 60 at 55.00 must free
`58.00 × 60`, leaving exactly `58.00 × 40` for the shares still working. Releasing the cost
instead strands 180.00 of the customer's own buying power for as long as the order rests — the
mirror image of the headline bug, and the same failure to distinguish what is committed from what
is spent.

Out of scope, deliberately: margin, interest, corporate actions, and a real trading calendar.

Solution: [`extension_3_settlement.py`](extension_3_settlement.py)

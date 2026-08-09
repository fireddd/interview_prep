# Traffic Signal

> An intersection controller where the interesting part is not the timer, it is the invariant the
> timer must never break.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/traffic-signal)

## Problem


You are writing the software inside a signal cabinet at a four-way junction. The junction has
through movements and protected left turns in both directions, and pedestrian crossings on each
roadway. The cabinet grants green to groups of movements, one group at a time, and its job is to
allocate a scarce resource — the conflict area in the middle of the box — among streams of traffic
that want it simultaneously and cannot share it.

What makes this different from every other scheduler is that the cost of a wrong allocation is not
a slow response, it is a collision. So the design has to be built around one invariant: at no
instant may two conflicting movements show anything other than red. Not two greens; not a green
and an amber, because a driver clearing the box on amber is still in the box. That is why every
phase change costs an amber and then an all-red clearance interval, and why the lost time in those
intervals is the real budget you are spending each cycle.

On top of that safety floor sits the allocation policy, and this is where the interviewer will
push. A fixed-time controller runs every phase every cycle regardless of demand, which is
predictable and coordinatable into a green wave but holds a red against an empty street at 3am. A
vehicle-actuated controller reads the loop detectors, skips phases nobody has called, and extends
a running green while cars keep arriving — until a maximum-green cap fires, because otherwise a
saturated approach starves the cross street forever. Pedestrians press a button, which is a call
that must be answered within a bounded time even though it competes with a queue of cars, and once
answered it needs a walk interval plus a clearance interval sized for the slowest person crossing.
An emergency vehicle preempts the sequence — but it reorders phases, it never shortens a safety
interval.

## Requirements


### Functional

1. Model movements, signal heads and phases, where a phase is a set of movements that may run
   together and carries its own timing envelope.
2. Enforce a conflict matrix: constructing a phase that grants green to two conflicting movements
   must fail, and no sequence of ticks may ever leave two conflicting movements non-red.
3. Run every phase change as green, then amber, then an all-red clearance interval before the
   next green begins.
4. Refuse illegal per-head transitions (green straight to red) at the head itself.
5. Support fixed-time and vehicle-actuated allocation behind one interface, including skipping
   phases with no demand and resting in the current phase when nobody else has called.
6. Extend a running green while detectors keep reporting arrivals, subject to a minimum green
   floor and a maximum green cap; record whether each green ended on gap-out or max-out.
7. Serve pedestrian calls: a button press latches, WALK is granted only when called, and the walk
   plus its flashing clearance must complete inside the vehicle green that carries it.
8. Preempt for an emergency vehicle, honouring the minimum green, the full amber and the full
   all-red before the requested movement gets its green.
9. Degrade to flashing amber on a cabinet fault, and never grant a green again until reset.

### Non-functional

Determinism is a hard requirement, not a testing nicety: a signal fault has to be reproducible
from the tick number. Time therefore comes from an injected clock that the controller reads and
never advances, and the simulation steps that clock one second at a time. The controller is
single-threaded by design — concurrency in a signal cabinet is a safety hazard rather than a
throughput win — so there are no locks and external input mutates counters that are read only on
the next tick. The safety check runs on every tick rather than at phase boundaries, because the
whole point of a conflict monitor is that it does not trust the sequencer.

### Out of scope

Corridor coordination and green waves across adjacent junctions, which is an offset optimisation
problem over a network rather than a design problem at one box. Signal timing optimisation from
historical volumes (Webster's method and friends). The hardware layer: lamp monitors, load
switches, the physical conflict monitor card that would independently trip this cabinet. Transit
signal priority, which is preemption with a different policy. Turning movement modelling beyond a
queue length per approach.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The caller constructs `Phase` objects and an `IntersectionController`, then owns the clock and the
tick loop. `Movement`, `SignalState` and the stats record cross the boundary as values.

### Constructing a `Phase`
- **Guarantees** a phase that grants green to two conflicting movements **cannot be constructed**.
  The check runs in the constructor, so an unsafe phase plan fails at start-up rather than at
  whichever tick first happens to reach it.
- **Raises** `ConflictingPhaseError` for a conflicting pair, an empty movement set, or a
  `min_green` above `max_green`.
- The timing envelope on the phase — min green, max green, extension, amber, all-red, walk and
  pedestrian clearance — is a **per-phase policy**, not a controller-wide constant, because the
  fairness ceiling for a heavy arterial and a side street are different numbers.

### `tick() -> None`
One step of the cabinet, at whatever time the injected clock now reports.

- **Caller must** advance the clock. The controller reads time and never moves it; a caller who
  forgets ticks without progressing.
- **Guarantees** the safety invariant is re-derived from the **actual head states** after every
  tick, not checked at phase boundaries and not inferred from what the sequencer intended. It
  raises rather than continuing. This is the software conflict monitor, and it deliberately does
  not trust the code that sits above it.
- **Guarantees** amber counts as **not red**. A green and an amber on conflicting movements is a
  violation, because a driver clearing the box on amber is still in the box.
- **Guarantees** every phase change pays a full amber and then a full all-red clearance before the
  next green. No input can shorten either.
- **Raises** `TrafficError` if the clock moved backwards — rejected outright rather than clamped,
  because clamping would hide a broken time source and could shorten an amber. `IllegalTransitionError`
  if any head is ever asked to go green straight to red.
- A **missed** tick lengthens a stage rather than shortening it, which is the safe direction.

### `vehicle_arrives(movement, count=1) -> None`
A loop detector trip. **Guarantees** the arrival is only read on the **next** tick — inputs set
counters, the tick consumes them. **Raises** `UnknownMovementError` if you point it at a pedestrian
crossing.

### `press_button(crossing) -> None`
A pedestrian call. **Idempotent**: pressing twice does not call twice, and holding the button down
is the same as one press.

- **Guarantees** the call **latches**. WALK is never displayed on a phase nobody called, and once
  called it is answered with the full walk interval plus its flashing clearance, sized for the
  slowest person crossing — never a truncated one.
- **Guarantees nothing about how long you wait.** There is no absolute per-call maximum wait timer
  here. A call pressed after its phase has already gone green forces that phase to terminate and be
  re-served, which costs a whole amber and all-red of lost time; that is real controller behaviour
  and it is the honest reason the walk is not simply granted mid-green.
- **Raises** `UnknownMovementError` for a vehicle movement.

### `request_preemption(movement) -> None`
Emergency vehicle approaching.

- **Guarantees** the sequence is **reordered**, never shortened. The running green still gets its
  minimum, the amber runs its full length, and the all-red clearance still happens before the
  requested movement is served. "Legally" is the entire content of preemption.
- **Raises** `UnknownMovementError` immediately if no phase in the plan can serve that movement —
  fail fast, rather than silently never honouring the request.
- **Last writer wins.** Preemption is a single slot: two requests for different approaches collide
  and only the later survives. A priority queue is the fix and it is not here.

### `enter_fault_mode() -> None`
Lamp monitor failure, conflict monitor trip, cabinet fault.

- **Guarantees** every head goes to flashing amber, and that **no green is ever granted again**.
  This is deliberately **one-way**: there is no reset method. Correct for safety, annoying for
  operations, and a decision rather than an omission.
- Ticking a faulted controller still runs the safety check and does nothing else.

### Read-only views
`state_of(movement)`, `greens()`, `live_movements()`, `demand_for(phase)`, `detector(movement)`,
`phase`, `stats`, `log`, `snapshot()`. `live_movements()` is everything **not** showing red —
green *or* amber — which is the set the safety check operates on and the one worth asserting in a
test. All are snapshots of the state as of the last tick; input arriving since then is not
reflected until the next one.

### Threading
**There is no lock, and adding one would be a regression.** A cabinet that could interleave two
threads inside a phase change is a cabinet that can display conflicting greens. Single-threaded
operation is a safety property of this design, not an omission — call `tick` from one thread only.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```

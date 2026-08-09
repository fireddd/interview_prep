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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Movement` | One stream through the box, vehicular or pedestrian; the unit the conflict matrix relates. |
| `SignalState` | Red, green, amber, flashing — the closed set of head states. |
| `Signal` | One head, its state, and the transition table that refuses green straight to red. |
| `Phase` | A conflict-free set of movements plus its timing envelope: min/max green, amber, all-red, walk. |
| `PhaseStage` | Where inside a phase the controller is: green, amber, all-red. |
| `Detector` | One approach's queue length and last arrival time — what a loop actually reports. |
| `PhaseSelector` | Strategy interface: which phase runs next, and should this green be extended. |
| `FixedCycleSelector` | Round robin, every phase every cycle, demand ignored. |
| `ActuatedSelector` | Skips uncalled phases, extends green on arrivals, terminates on gap-out or max-out. |
| `PedestrianPrioritySelector` | Actuated, but a waiting pedestrian outranks a vehicle queue. |
| `IntersectionController` | The cabinet: phase sequence, timers, preemption, and the conflict check. |
| `IntersectionStats` | Cycles, phase changes, gap-outs, max-outs, service counts, safety checks. |
| `ManualClock` | The injected clock; the only thing that moves time, and the caller moves it. |
| `Simulation` | Steps clock and controller together, one second at a time. |
| `TrafficError` | Base exception; `SafetyViolationError`, `ConflictingPhaseError`, `IllegalTransitionError` and `UnknownMovementError` specialise it. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a table of green durations

A list of `(movement, seconds)` and a loop that sets one head green, waits, sets it red, moves on.
Round robin, thirty seconds each, and the junction visibly works.

**What breaks.** Nothing in the program says which movements may share green — that property lives
in the durations, so one plausible edit puts `NORTH_LEFT` and `EAST_THROUGH` green together and the
code is delighted. And greens butt straight against each other: the driver crossing on the tail of
one meets the driver launching on the next.

### V2 — phases, a conflict matrix, and clearance

A `Phase` is a set of movements that may run together, and `__post_init__` refuses to construct one
whose members conflict. Every change runs green → amber → all-red, and `Signal.set` rejects
green-straight-to-red at the head itself.

**What breaks.** Not safety — allocation. At 03:00 the empty side street still takes its thirty
seconds while one car waits on the main road, and every timing decision is welded into the
sequencer, so "be smarter at night" means rewriting the state machine.

### V3 — allocation behind a selector

`PhaseSelector` splits the two questions worth asking: `next_phase` skips phases nobody has called
and rests in the current one when the junction is empty; `should_extend` buys more green while
detectors report arrivals inside a 3-second gap.

**What breaks.** Extension has no ceiling, so a saturated main road buys three more seconds forever
and the cross street never goes green. Then an ambulance calls, and the tempting answer — jump to
its phase now — hands the allocation policy the power to cut an amber.

### V4 — a timing envelope policy cannot cross

Shipped. `_maybe_end_green` returns before `should_extend` is consulted if `min_green` has not
elapsed, and `max_green` forces a max-out because fairness beats throughput. Preemption only sets
`self.preemption`: the minimum green, the full amber and the full all-red still run, so it reorders
phases and never shortens an interval. A latched walk raises `_min_green` to `walk + ped_clear` so
the crossing finishes inside its own green. Above all of it, `_assert_safe` runs on **every** tick,
counting amber as live, because a conflict monitor that trusts the sequencer is not a monitor.

**What it costs.** That check is O(live²) every second, forever, on a box that would otherwise be
idle. There is no lock, so a button press lands on a counter read at the next tick. And each policy
split is a class, not a flag: `PedestrianPrioritySelector` exists because "pedestrians outrank
cars" is right at a school and wrong on a ring road.

## Design patterns

**State machine**, twice and at two levels. Each `Signal` owns a transition table
(`_LEGAL_TRANSITIONS`) that makes green-to-red unrepresentable at the head, so no controller bug,
however creative, can produce that display — the head raises `IllegalTransitionError`. Above it,
`PhaseStage` sequences green, amber and all-red, and `_advance_stage` is the transition function.
Splitting the machine this way means the safety property "amber always precedes red" is enforced
by a different object from the one deciding when the phase should end, which is exactly the
separation a real cabinet has between its load switches and its sequencer.

**Strategy** is the allocation seam. `PhaseSelector` has two methods — `next_phase` for which
phase runs next and `should_extend` for whether this green continues — and three implementations.
`FixedCycleSelector` ignores demand entirely; `ActuatedSelector` reads detectors, skips uncalled
phases and extends green until the gap opens or the cap fires; `PedestrianPrioritySelector`
subclasses it to change only the ordering rule. The demo runs the same junction under two
selectors and prints how long the pedestrian waited under each, which is the concrete argument for
the seam: the policy question "should walkers outrank cars outside a school" is answered by
choosing a class, not by editing the controller.

**Table-driven design** for the conflict matrix. `_CONFLICT_PAIRS` is a tuple of unordered pairs
expanded symmetrically into `CONFLICTS`, so `conflicting_pairs` is a two-line function used in
three places: validating a `Phase` at construction, checking the live set after every tick, and
asserting independently from inside the demo. Adding a movement is one line of data and every
check picks it up. Written as an if-chain instead, the same knowledge would be duplicated in all
three places and would drift.

**Dependency injection of the clock**, with `Simulation` as the driver. The controller reads
`self._clock()` and never advances time itself, so the same class runs against `time.monotonic`
with a hardware timer in the field and against `ManualClock` in the demo. That is what makes
twenty minutes of traffic run in milliseconds, and what makes "the junction faulted at t=743"
reproducible rather than anecdotal.

## Key decisions and trade-offs

I chose a conflict matrix over per-phase trust. The obvious design lets the engineer define phases
and assumes they are correct; mine treats every phase definition as suspect, validates it at
construction, and re-derives the live set from the actual head states after every tick. The cost
is an O(k^2) check per tick over the non-red movements, which for six movements is nothing and for
a fifty-movement interchange would want an incremental conflict set instead. I would flip to
incremental only when a profile showed the check mattered, because the whole value of this code is
that the check is obviously correct by inspection.

I chose to treat amber as not-red in the safety check. It is tempting to compare only greens,
because that is what "conflicting greens" literally means and it makes the check cheaper. It is
also wrong: the collision this prevents is a driver still in the box on amber meeting a
cross-street driver who has just been given green. Making `Signal.is_red` the predicate, and
having it return true for flashing amber as well, puts that judgement in one place.

I chose to make the controller read an injected clock rather than own a counter it increments.
The earlier version had `tick()` advance `self.now`, which works and is simpler, but it couples
the cabinet to the assumption that ticks are the only source of time and it makes it impossible to
ask "what is the state at t=743.5" without replaying. Reading the clock means the controller is a
pure function of clock plus inputs, and it means the same class drives a real timer unchanged. The
cost is that a caller who forgets to advance the clock gets a controller that ticks without
progressing — which is why `tick` raises if the clock ever moves backwards, the one failure mode
that would silently corrupt the timers.

I chose to serve pedestrian calls by recycling the phase rather than granting WALK mid-green. When
a button is pressed after its phase has already gone green, the controller cannot simply light
WALK: the crossing needs the full walk plus clearance, and the green may end at any moment. So
`_unserved_walk_here` forces the phase to terminate and be re-served, paying a full amber and
all-red to do it. That is real controller behaviour and it costs a cycle of lost time; the
alternative — granting the walk when the remaining max-green provably exceeds walk plus clearance
— is a genuine optimisation and the right follow-up answer.

I chose a maximum green cap over a purely gap-based termination. Gap-out alone is optimal for
throughput and starves the cross street the moment one approach saturates, which is exactly the
failure a fairness cap exists to prevent. The trade is measurable: the demo shows continuous
arrivals extending a green to precisely the twelve-second cap and no further. Setting that cap is
a policy decision per phase, which is why it lives on `Phase` rather than on the selector.

I chose no locking at all, and stated it in the class docstring. Every other allocation problem in
this repo needs a mutex; this one needs the opposite discipline. A signal cabinet that could
interleave two threads inside a phase change is a cabinet that can produce conflicting greens, so
the single-threaded tick loop is a safety property and adding threads would be a regression.

## Concurrency and failure modes

There is no shared mutable state across threads because there is deliberately only one thread.
Buttons, loop trips and preemption requests mutate `Detector` counters and a single
`preemption` field, and all of them are consumed on the next tick — the input-card discipline. In a
real cabinet those inputs arrive on an interrupt and the equivalent guarantee is that the ISR only
sets flags.

The failure modes that remain are about time and about trust. A clock that steps backwards would
make `green_elapsed` negative and could shorten an amber, so `tick` rejects it outright rather than
clamping; clamping would hide a broken time source. A tick that is missed entirely — a scheduler
hiccup, a long garbage collection — lengthens a stage rather than shortening it, which is the safe
direction, and the clearance assertion in `_enter_green` re-checks that the all-red interval
actually elapsed rather than trusting that the stage machine ran. That assertion is the one place
the code does not believe its own sequencer, and it is the software analogue of the hardware
conflict monitor.

What still breaks. The pedestrian recycle can be starved in principle: if a phase keeps gapping in
and out fast enough the walk is re-served each time, but a pathological selector could return a
different phase forever, and there is no absolute maximum wait per call. Real controllers carry a
per-call maximum wait timer and this one does not. Preemption is a single field, so two emergency
requests for different approaches collide and the last one wins; a queue with a priority order is
the fix. Fault mode is one-way — there is no reset path — which is correct for safety and annoying
for operations. And the detector model is a queue count rather than presence-with-occupancy, so
the extension logic cannot distinguish a single slow truck from a platoon.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Continuous arrivals on the main road. Every detector trip extends the running
> green, the gap never opens, and a purely gap-based controller holds that green forever while the
> cross street and the pedestrian who pressed the button wait indefinitely. Then the harder half:
> that button was pressed *after* its phase had already turned green, so there may not be enough
> green left to fit the walk interval plus its clearance — and a truncated walk is somebody in the
> crossing when the cross street gets green.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Phases cycle through green, amber and red on timers, and the head states are a closed enum
  rather than strings.
- A phase is a set of movements that run together, not one signal per approach cycled by hand.

### Senior — expected
- The conflict relation is data checked in more than one place — at phase construction *and*
  re-derived from live head states every tick — rather than trusted because the phase plan looked
  right.
- Amber is treated as not-red in that check, because the collision being prevented is a driver
  clearing the box meeting a cross-street driver who just got green.
- A maximum-green cap bounds the extension logic, and the green records *why* it ended: gap-out or
  max-out. Without the cap, one saturated approach owns the junction.
- Allocation policy is a strategy — fixed-time, actuated, pedestrian-priority — and the controller
  cannot tell which one it is running.

### Staff — differentiators
- Says explicitly that this design must **not** be made concurrent, and that a mutex here would be
  a safety regression rather than a throughput win.
- Rejects a backwards clock instead of clamping it, and can explain that clamping hides a broken
  time source while shortening an amber.
- Names what the design still cannot promise: no absolute maximum wait per pedestrian call, a
  single-slot preemption field where two emergency requests collide, and a detector model that
  counts queue length so it cannot tell one slow truck from a platoon.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling the signal as a per-direction timer instead of as phases. If each approach owns its own
green timer, the safety property becomes an emergent consequence of arithmetic that nobody can
check, and the first change request breaks it. Phases make the conflict-free set the unit of
allocation, which is what it actually is.

Forgetting the all-red clearance, or treating it as part of the amber. Amber tells approaching
drivers to stop; all-red gives the ones already in the box time to leave it. They are different
intervals for different populations and collapsing them is the classic candidate error.

Comparing only greens in the conflict check. It passes every test that starts a green from a red
and misses the exact case the interval exists to prevent.

Extending green with no cap. The gap-out rule alone is a perfectly reasonable-sounding policy that
starves the cross street the moment one approach saturates, and it is the first thing a heavy
traffic scenario will show.

Granting WALK for as long as the vehicle green lasts. The walk interval and the vehicle green are
different lengths for different reasons: the crossing needs a bounded walk followed by a clearance
sized for the slowest pedestrian, and it must finish before the green does.

Letting preemption skip the amber or the clearance. An emergency vehicle changes which phase runs
next; it does not change physics, and a candidate who truncates the all-red to serve it faster has
answered the wrong question.

Reading the wall clock inside the controller. Every interesting scenario in this file — a
twenty-minute run, an emergency two seconds into a minimum green, a max-out at exactly the cap —
becomes either a sleep or untestable.

Using threads because the junction "does several things at once". It does not: it does one thing
at a time and the whole design is about making that sequence unambiguous.

## Follow-up questions

1. **How would you coordinate this junction with the next one to make a green wave?** Give the
   controller an offset and a cycle length from a corridor master, and constrain the selector to
   return to the coordinated phase at a fixed point in the cycle. The selector interface survives;
   what changes is that the actuated logic may only borrow time inside the non-coordinated phases.
2. **How do you grant a pedestrian call without recycling the whole phase?** Light WALK mid-green
   when the remaining time before the max-green cap provably exceeds walk plus clearance, and pin
   the green open for that long. It saves a cycle of lost time and it adds a coupling between the
   walk timer and the max-green cap that has to be reasoned about carefully.
3. **How would you support a five-phase junction with a shared left turn?** Add the movement, add
   its conflict pairs, define the phases. The validation and the tick-level check pick it up with
   no code change, which is the argument for the matrix being data.
4. **How would you detect that a lamp has failed?** A lamp monitor reports current draw per head;
   compare it against the commanded state each tick and call `enter_fault_mode` on a mismatch. The
   deeper point is that the conflict monitor in a real cabinet is independent hardware precisely
   because software cannot be trusted to detect its own faults.
5. **How would you tune the timings from data rather than by hand?** Log per-cycle queue lengths
   and gap-outs, fit arrival rates per approach, and set green splits proportional to critical lane
   volumes. That is Webster's method, and it belongs offline: the controller consumes the numbers,
   it does not derive them.
6. **What changes if the intersection is at a level crossing or a drawbridge?** Preemption becomes
   absolute and stateful rather than a single request field: the junction must reach and hold a
   specific safe phase, and it must not resume until an external interlock clears.
7. **How do you handle two emergency vehicles approaching from conflicting directions?** Preemption
   needs a queue with a priority order and a hold time, and the second call is served after the
   first has cleared — with the full amber and all-red between them. The single field in this
   implementation is a deliberate simplification.
8. **How would you make this testable by someone who does not know traffic engineering?** Exactly
   as the demo does: assert the invariant externally on every tick over a long randomised run, and
   assert conservation — every vehicle that arrived is either discharged or still queued.

## Complexity

Let `P` be the number of phases and `M` the number of movements.

`tick` is O(M^2) in the worst case, but only over the movements that are currently non-red, which
is bounded by the largest phase and is typically two or three. `_discharge` is O(|phase|),
`_advance_stage` is O(|phase|), and the conflict check is O(k^2) over the k non-red heads. For a
real junction all three are single-digit constants, which is why the check can afford to run every
second rather than at phase boundaries.

`ActuatedSelector.next_phase` is O(P) — it scans the rotation for the first phase with demand — and
`should_extend` is O(|phase|). `demand_for` is O(|phase|). Phase construction validates in
O(|phase|^2) once, at startup.

Space is O(M) heads plus O(M) detectors plus O(P) phases, all fixed at construction. The only
unbounded structure is the event log, which is append-only and would be a ring buffer in a cabinet
with finite memory.

## Run it

```bash
python3 problems/traffic-signal/solution.py
```

The demo runs ten scenarios on a manual clock. It shows fixed-time cycling and the lost time each
change costs, asserts the no-conflicting-movements invariant externally on every one of six hundred
ticks, then shows the two ways the design refuses to be unsafe: a head rejecting green-to-red and a
conflicting phase failing at construction. It runs actuated control against north-south-only
traffic to show empty approaches being skipped, holds a green open with continuous arrivals until
it hits the max-green cap exactly, and contrasts that with the same green gapping out when the
traffic thins. It then presses a pedestrian button and shows WALK granted with the parallel traffic
still green and the conflicting traffic red, compares pedestrian wait under two selectors,
preempts for an emergency vehicle without shortening any safety interval, faults the cabinet to
flashing amber, and finally runs twenty simulated minutes of mixed traffic asserting both the
safety invariant and vehicle conservation on every tick.

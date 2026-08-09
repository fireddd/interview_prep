# Elevator System

> Three cars, one lobby full of people, and a dispatcher you can swap without touching the shaft.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/elevator-system)

## Problem

You are writing the controller for a bank of elevators in an office block. People press up or down
on a landing, a car eventually arrives, they get in, press a floor inside, and the car takes them
there. That is the whole user story, and it hides two completely different decisions that
candidates routinely collapse into one.

The first decision is *which car answers a landing call*. That is a group control problem: you have
several cars in different places heading in different directions, and you have to pick one, at the
moment the button is pressed, without knowing what traffic is coming next. Nearest-car is the
obvious answer and it is the wrong one under load, because it will send a car that is about to
sweep past in the opposite direction, and because it herds every car into a clump around the busy
floors. The second decision is *how one car orders its own stops*, which is a disk-scheduling
problem in disguise: a car committed to going up serves every request above it before reversing,
which is the LOOK algorithm, and the reason a down-call at floor seven is not answered by a car
that is on its way up to floor ten.

Those two decisions want different homes in the code. Stop ordering is physics — it is the same in
every building, and it belongs inside the car as a state machine over three sets of pending stops.
Dispatch is policy — it changes with the building, the time of day and whether the lobby has
destination panels — and it belongs behind an interface. Get that split right and the follow-up
questions ("how would you add destination dispatch?", "what about a fire recall?") are answered by
pointing at the seam. Get it wrong and everything lives in one 400-line `Elevator` class with a
flag for every feature.

## Requirements

### Functional

1. Accept external requests: a landing call is a floor plus a direction, assigned to exactly one
   car by a dispatch policy.
2. Accept internal requests: a button inside the cabin adds a stop to that car and never goes
   through dispatch.
3. Order each car's stops by collective control — serve everything ahead in the committed
   direction, then reverse — so a down-call is not served on the up leg.
4. Support at least three interchangeable dispatch policies: nearest car, LOOK-style
   estimated-time-to-arrival, and destination dispatch where the rider declares the target floor.
5. Model doors and direction as an explicit state machine, with the doors dwelling for a tick at
   each stop.
6. Enforce car capacity: riders who do not fit stay on the landing and the call is re-issued.
7. Take a car out of service, returning its passengers to the landing and re-dispatching their
   calls to the remaining cars.
8. Advance the whole bank one tick at a time so the simulation is deterministic and reproducible.
9. Reject calls for floors outside the building, and report when no car is in service at all.

### Non-functional

The safety invariant is absolute: a car never changes floor while its doors are open, and never
leaves the shaft. Both are asserted on every tick of every simulation rather than trusted. Dispatch
must be a decision, not a search: it is O(cars) per call, because it runs while somebody is
standing at a button. The simulation must be deterministic — no wall clock, no unseeded randomness
— so that a scheduling regression is reproducible from the traffic schedule alone. Hall calls
arrive from many threads (many landings, one controller), so assignment and the tick must not
interleave.

### Out of scope

Real-time motor control, acceleration profiles and the fact that travelling one floor is not one
unit of time. Fire service and independent service modes, which are overrides on top of dispatch.
Load weighing, door obstruction sensors and the safety interlocks that are actually implemented in
hardware. Predictive dispatch that learns the building's traffic pattern. Multi-bank buildings with
express zones, which add a routing layer above this one.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Direction` | Up, down or idle; the committed heading of a car and the sense of a hall call. |
| `DoorState` | Open or closed — half of the safety invariant. |
| `CarMode` | In service or maintenance; a withdrawn car takes no calls. |
| `TickEvent` | What a car did in a tick, so the bank knows when to exchange passengers. |
| `HallCall` | Immutable landing request: floor, direction, and optionally a destination. |
| `Passenger` | A rider with origin, destination, and the tick they were requested, boarded, arrived. |
| `CarStats` | Floors travelled, stops, boarded and delivered counts for one car. |
| `ElevatorCar` | The state machine: position, direction, doors, three stop sets, LOOK sweep. |
| `DispatchStrategy` | Interface picking the car for a hall call. |
| `NearestCarDispatch` | Fewest floors away wins; simple, explainable, poor under load. |
| `LookDispatch` | Estimated-time-to-arrival scoring that rewards a car already heading your way. |
| `DestinationDispatch` | Uses the declared destination to pool riders and remove stops. |
| `BankStats` | Calls placed, deferred, re-issued, passengers delivered, ticks elapsed. |
| `ElevatorBank` | Facade: routes calls, runs the tick loop, boards and alights passengers. |
| `build_bank` | Test helper constructing a bank of cars at given start floors. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`ElevatorBank` is the facade you call. `HallCall`, `Passenger` and the two stats records cross the
boundary as values. How a car orders its stops, and how many sets it keeps them in, is behind the
line and must not be relied on.

### `request(origin: int, destination: int) -> Passenger`
Somebody on a landing pressed a button.

- **Caller must** pass two distinct in-range floors.
- **Guarantees** the returned passenger is queued on the landing at `origin` and that either a car
  has been assigned to that landing call, or the call is **parked and retried on every subsequent
  tick**. A call is never silently dropped because the fleet happened to be full at that instant.
- **Guarantees** the scoring pass and the assignment are one critical section, so two concurrent
  requests can never be scored against the same stale car positions and both land on the same car.
- **Raises** `InvalidFloorError` for a floor outside the building or `origin == destination`;
  `NoCarAvailableError` only when **no car is in service at all**. Those two "no car" conditions
  are deliberately distinct: every car being full is temporary and the call survives it, whereas
  every car being withdrawn is an outage the caller has to hear about right now.
- **Does not** guarantee the assigned car is the best one, or that assignment is revisited.
  Assignment is final: a car that fills up after committing to your call still serves it, late.

### `press_inside(car_id: str, floor: int) -> None`
A button inside the cabin. **Guarantees** it never goes through dispatch — you are already in the
car, so there is no choice to make. **Raises** `InvalidFloorError` out of range,
`CarUnavailableError` if that car has been withdrawn.

### `take_out_of_service(car_id: str) -> int`
Withdraw a car for maintenance. Returns how many riders were put off.

- **Guarantees** nobody is stranded: everyone aboard is returned to the landing **at whatever floor
  the car had reached**, and a fresh hall call is issued for each of them against the remaining
  cars. The car's own pending hall calls are re-dispatched too.
- **Guarantees** the withdrawn car accepts no further calls until `return_to_service`.
- Note the honest consequence: a rider's journey now restarts from a floor they did not choose.
  That is what a lift stopping and emptying actually does, and modelling it any other way would be
  a lie about the physical system.

### `set_strategy(strategy: DispatchStrategy) -> None`
Swap group control at runtime — buildings switch to destination dispatch for the morning peak.

- **Guarantees** calls **already assigned** keep their car. The new policy applies only to calls
  placed after the swap and to parked calls on their next retry. If you need a full re-plan of
  outstanding calls, that is a different requirement and you should say so.

### `step() -> None` / `run(ticks, trace=False) -> None`
Advance the simulation by one tick, or by many.

- **Guarantees** the safety invariant holds at every tick boundary: a car never changes floor with
  its doors open, and never leaves the shaft.
- **Guarantees** each stop is a full exchange — everyone alighting leaves before anyone boards, and
  boarding respects capacity. Riders who do not fit **stay in the landing queue and have a fresh
  call issued**. They are never absorbed by the fact that the button was already lit.
- **Guarantees** determinism. No wall clock and no unseeded randomness: the same traffic schedule
  produces the same trace, which is the only way a scheduling regression is reproducible.

### `run_until_idle(max_ticks=200) -> int`
Runs until nobody is waiting and every car is idle; returns the tick count. **Bounded** — it raises
`ElevatorError` at the cap rather than hanging, so a starved call fails a test instead of a build.

### Read-only views
`cars`, `car(car_id)`, `waiting_count`, `delivered`, `stats`, `snapshot()`. `car(car_id)` returns
the **live** car, not a copy: its floor, direction and door state move under you between ticks.
Everything else is a snapshot taken at the tick boundary. Never read `waiting_count` and then
decide whether to call `request` — the tick loop is the only thing allowed to act on that value.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a FIFO queue of floors per car, nearest car wins

Each car visits floors in the order they were pressed; a hall call goes to the nearest car.

**What breaks.** Order. A car at floor 2 with `[10, 3]` queued travels 2→10→3 — fifteen floors of
travel for eight floors of work, passing floor 3 twice. And it stops for a *down* call while
sweeping up, carrying a lobby-bound rider to the tenth floor first.

### V2 — LOOK sweep with hall calls split by direction

`ElevatorCar` keeps three stop sets: `_cabin`, `_hall_up`, `_hall_down`. `_stop_direction_here`
opens only when the call's direction matches the sweep, or at the turnaround; `_next_direction`
reverses only once the leg is exhausted.

**What breaks.** Dispatch, which is still distance. A car idle two floors below you beats one
already ascending that will pass your landing anyway, so the ascending car goes by empty. Under
lobby traffic every call lands on whichever car is nearest the lobby, and the rider on 14 waits
while a car sits parked on 15.

### V3 — score the arrival, not the distance

`LookDispatch._cost` charges a car moving your way distance plus pending load, one heading away
the full detour to its extreme plus `reverse_penalty`, and an idle car only `idle_penalty` — so
the car passing anyway wins. `DestinationDispatch` subtracts `shared_stop_bonus` when a car
already stops at your destination, removing a stop rather than reordering one.

**What breaks.** Physics. Eight riders are sent to a car with four free spaces, four are squeezed
out, and their call has already been consumed — they wait at a landing whose button reads as
answered.

### V4 — capacity and doors as first-class facts

`_exchange` boards only riders matching `serving_direction`, only while `free_space > 0`, then
re-issues a `HallCall` for whoever was left behind. `step()` orders door-close ahead of movement
so the safety invariant holds by construction, and the bank asserts every tick that no car moved
with its doors open or left the shaft.

**What it costs.** One lock spans the whole tick, so every landing's calls serialise behind the
simulation — which is why dispatch must be O(cars), not a search. And a re-issued call goes back
through the same policy and may pick the same full car: `_retry_deferred` is retry, not a
starvation guarantee.

## Design patterns

**Strategy** carries the variation that matters. `DispatchStrategy.select(cars, call)` has three
implementations and the rest of the system never branches on which one is installed;
`ElevatorBank.set_strategy` swaps it at runtime, which is what a building does when it turns on
destination dispatch for the morning peak. The demo drives identical traffic through all three and
prints the difference — nearest-car takes forty ticks and forty-four floors, LOOK clears it in
eighteen, destination dispatch travels only nineteen floors with the fewest stops. That table is
the argument for the seam, made in numbers rather than prose.

**State machine** is `ElevatorCar.step`. Doors open, dwell one tick, close; direction is committed
and only reverses at a turnaround. Writing it as one method with an explicit ordering — doors
first, then "should I stop here", then movement — is what makes the safety invariant provable by
inspection, and it is why the assertion in `ElevatorBank.step` has never fired.

**Facade** is `ElevatorBank`. The outside world presses buttons and advances ticks; it never
touches a car's stop sets. That is also where the lock lives, so there is exactly one place to
reason about concurrent button presses.

**Template method**, quietly: `DestinationDispatch` composes `LookDispatch` rather than
reimplementing its cost function, and falls back to it entirely when a call arrives without a
destination — which is what happens on a floor with an old two-button panel. Composition over
copy-paste in a strategy family is a small thing that reads as experience.

**Value objects** are `HallCall` and `Passenger`. The call is frozen because it is a fact about a
button press; the passenger is mutable only in its three timestamps, which is what lets the demo
report worst wait and worst journey without a separate metrics pipeline.

## Key decisions and trade-offs

I chose to keep hall calls in two sets per car — up calls and down calls — rather than one set of
floors. One set is simpler and produces the wrong behaviour immediately: a car sweeping up to
floor ten stops at floor seven for someone who wants to go down, opens its doors, and either drags
them upwards or leaves them standing while the doors cycle. Two sets is what makes collective
control expressible, and the turnaround case — serve the opposite-direction call when there is
nothing further ahead — is the only subtle part of `_stop_direction_here`. I would flip to one set
only in a building with a single car and no direction buttons, which is a lift, not an elevator
system.

I chose to make dispatch a scoring function over cars rather than a queue of calls the cars pull
from. Scoring commits a call to a car immediately, which is what a landing indicator needs in order
to light up, and it makes each policy a pure function that is trivial to test. The cost is that an
early assignment can turn out badly — a car that is nearest now may be full by the time it arrives
— and real group controllers reassign continuously. That is the honest weakness of this design and
the first thing I would change at scale: keep the assignment provisional and re-run the scoring
each tick.

I chose a tick-driven simulation over threads with sleeps. Each car moves at most one floor per
tick, the bank steps every car and then performs the passenger exchange. This makes the entire
system deterministic and testable — the demo asserts exact stop sequences — and it makes the safety
invariants checkable at a single point. The cost is that the model is coarse: dwell time is one
tick regardless of how many people board, and travel time is uniform per floor. A real controller
runs on a timer and the model would need per-floor travel times and load-dependent dwell.

I chose to have the bank own passenger boarding rather than the car. The car knows floors; the bank
knows people. That keeps `ElevatorCar` free of any knowledge about waiting queues and makes
capacity overflow — the passenger who does not fit — a bank concern, where the re-issued hall call
belongs. The cost is that `_exchange` reaches into the car for its serving direction, which is a
small leak of car state into the bank, and the alternative (a callback passed to `step`) is worse
to read.

I chose to distinguish "every car is full" from "every car is out of service". They look identical
at the call site and they are completely different situations: the first is temporary and must not
lose the call, so it is parked and retried each tick; the second is an outage the caller has to
hear about, so it raises. Collapsing them into one error is how you get the bug where a full car
silently drops a landing call and someone waits forever.

## Concurrency and failure modes

The shared mutable state is each car's three stop sets, its onboard list, and the bank's waiting
queues. Buttons are pressed by people, which in software means several threads calling `request`
concurrently, and the dangerous interleaving is two calls being scored against the same stale
snapshot of car positions and both landing on the same car — a car that is now over-committed while
its neighbour sits idle. One `RLock` on the bank covers assignment, and `step` takes the same lock
so a tick never observes a half-assigned call. The lock is coarse on purpose: the critical section
is a scoring pass over a handful of cars, and a building has a few button presses per second.

The failure this design handles explicitly is capacity overflow. When a car opens its doors and
cannot take everybody, the remainder stay in the queue and a fresh hall call is issued for them.
Skipping that is the classic bug — the button is already "lit", the car has already served the
call, and the leftover passengers are invisible to the controller forever.

What still breaks. Assignment is final, so a call committed to a car that subsequently fills up or
is withdrawn is served late; withdrawal is handled by re-dispatching, filling is not. There is no
starvation guard: under sustained one-directional traffic, a down-call at a low floor can be
deferred repeatedly while the sweep keeps finding work above it, and a production controller adds
an age term to the cost function for exactly that reason. The tick model assumes every car steps
in the same loop, so this design does not survive being split across processes without a shared
clock. And `take_out_of_service` puts passengers back on the landing at whatever floor the car
happened to be on, which is the correct model of a lift that stops and empties, but means their
destination is now reached from somewhere they did not choose.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Starvation. Under continuous requests in one direction, a request for the opposite direction must eventually be served.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Elevators, floors, requests and directions are modelled; direction and door state are enums.
- A single elevator serves requests and stops at the right floors.

### Senior — expected
- Dispatch policy is pluggable — nearest-car, scan and look are classes, not an if-chain.
- Internal (cabin) and external (hall) requests are distinguished and handled correctly.
- The state machine forbids impossible transitions such as moving with doors open.
- Multi-car dispatch does not assign two cars to the same hall call.

### Staff — differentiators
- Addresses starvation explicitly, with aging or a directional sweep, and can demonstrate the pathological input.
- Separates the simulation tick from the scheduling decision so the policy is testable without running time.
- Discusses what changes under capacity limits and express zones.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×1 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Sorting all pending stops by distance and visiting the nearest one next. It looks like the greedy
answer, it is not collective control, and it produces a car that oscillates around the middle of
the building while the top and bottom starve.

Treating a hall call and a cabin call as the same thing. A cabin call has no direction and always
stops the car; a hall call has a direction and is served only on the matching leg. One set of
integers cannot represent that difference, and every awkward special case downstream comes from
having lost it.

Putting dispatch inside the car. "Should I take this call?" asked of each car in turn is a
negotiation with no global view, and it makes the interesting policies — pooling by destination,
balancing load — impossible to express.

Forgetting the turnaround. The car reaches the top of its sweep and there is a down-call at exactly
that floor; if the stop test only matches the committed direction, the car closes its doors, turns
round, and stops again at the floor it is already standing on.

Ignoring capacity, or ignoring it in the way that loses the call. A full car that serves a landing
call and boards nobody has consumed the button press without moving anyone.

Reading the wall clock. The moment the simulation depends on real time, the tests need sleeps, they
become flaky, and nobody can reproduce the one scheduling bug that matters.

Not asserting the safety invariant. "The doors are closed while moving" is exactly the sort of
property that is obviously true of the code you just wrote and false three refactors later.

## Follow-up questions

1. **How would you add fire service mode?** A building-level mode that overrides dispatch entirely:
   clear all calls, send every car to the recall floor, then leave the cars under manual control.
   It is a state on the bank, not a strategy, because it suspends the policy rather than replacing
   it.
2. **How would you stop low-traffic floors from starving?** Add an age term to the dispatch cost
   and a deadline to the car's stop selection, so a call that has waited long enough outranks the
   sweep. That converts LOOK into something closer to an EDF scheduler and costs you some total
   travel.
3. **The assignment turns out badly — the car fills up before it arrives. What now?** Make the
   assignment provisional and re-score every outstanding call each tick, moving calls between cars
   until the car actually arrives. That is what real group controllers do, and it means the landing
   indicator can only be lit once the decision is final.
4. **How would you park idle cars?** A zoning policy: after a period of inactivity, send each car
   to a home floor derived from the building's traffic pattern (lobby in the morning, spread out at
   midday). It is a second strategy interface on the bank, evaluated when a car goes idle.
5. **What changes if travel time is not uniform per floor?** The tick model becomes a priority
   queue of timed events, and `LookDispatch._cost` becomes a real ETA computation including
   acceleration and per-stop dwell. The interfaces survive; the simulation loop does not.
6. **How do you test a dispatch policy?** Replay recorded traffic schedules and compare aggregate
   metrics — average wait, worst wait, total travel, stops per journey. The demo does exactly this
   in miniature, which is why the traffic is a data structure rather than a sequence of calls.
7. **How would you handle an express zone — a car that only serves floors 20 to 40?** Give the car
   a serviceable floor range and have `DispatchStrategy._serviceable` filter on it. Because the
   filter already exists for maintenance mode, this is a predicate change rather than a new
   concept.
8. **Would you keep the per-car stop sets or move to a shared plan?** Shared planning — one
   optimiser assigning all stops to all cars each tick — gives better results and is what
   destination-dispatch systems actually do. It also makes the car dumb and the optimiser
   untestable in isolation, which is the trade I would only take with real traffic data to tune
   against.

## Complexity

Let `C` be the number of cars, `F` the number of floors and `P` the passengers in flight.

`DispatchStrategy.select` is O(C) for nearest-car and O(C) for LOOK and destination dispatch, where
the LOOK cost function is O(pending stops) per car because it inspects the extreme pending floor —
so O(C · F) in the worst case where every floor is pending, and O(C) in practice.

`ElevatorCar.step` is O(F) in the worst case: `_stop_direction_here` and `_next_direction` scan the
pending set, which is bounded by the number of floors. Keeping the stops in a sorted structure
would make those O(log F), which is worth doing for a hundred-storey building and is noise for ten.

`ElevatorBank.step` is O(C · F + P) per tick: every car steps, and each stop scans the waiting queue
at that floor. `request` is O(C) plus the strategy's cost.

Space is O(C · F) for the stop sets plus O(P) for passengers waiting and aboard. Nothing grows
without bound except the delivered list and the event log, which are demo instrumentation and would
be a metrics sink in production.

## Run it

```bash
python3 problems/elevator-system/solution.py
```

The demo traces a single car doing a full LOOK sweep and shows the down-call deliberately left for
the return leg; contrasts an internal button press with an external one; runs the same morning-peak
traffic schedule through all three dispatchers and prints ticks, floors and stops for each; shows
destination dispatch pooling two riders heading to the same floor into one car; overflows a
two-person car and re-issues the call for whoever was left behind; withdraws a loaded car mid-run
and proves nobody is stranded; rejects a call when every car is out of service and when the floor
does not exist; and finishes with eight riders of mixed-direction traffic, checking on every tick
that no car moved with its doors open.

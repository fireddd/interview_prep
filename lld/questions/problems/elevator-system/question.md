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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```

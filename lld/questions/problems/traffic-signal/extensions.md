# Extensions — Traffic Signal

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension is measured against them. **You can never go
green without first taking every conflicting movement through amber and all-red** — which means
every change of mind, however urgent, costs at least `amber + all_red` seconds. And **the conflict
matrix is data, checked after every tick** — nothing an extension does may make two conflicting
movements live at the same instant, and none of these three extensions is allowed to touch a signal
head to get its way.

## Extension 1 — An exclusive pedestrian phase *(SDE-1)*

**Ask.** Convert the junction to a scramble crossing (a Barnes dance): pedestrians never cross
beside moving traffic. Both crossings walk together in one phase with every vehicle head red, and a
pressed button calls that phase directly.

**Requirements.**
1. No vehicle phase may contain a pedestrian movement — the parallel walk goes away entirely.
2. The exclusive phase must be legal by the existing rules, not by an exemption.
3. A phase nobody has called must cost nothing.
4. Measure the price. An exclusive phase is not free and the extension should say how much.

**Contract delta.** None. The phase list is already a constructor argument and `PhaseSelector` is
already the strategy seam, so `IntersectionController(scramble_phases(), ScrambleSelector(), clock)`
is the entire change; a client that keeps passing `standard_phases()` behaves exactly as before.

**Why this tier.** This is the seam working as advertised, and the interest is in how much of the
work the existing machinery does unasked. `Phase.__post_init__` accepts `{PED_NS, PED_EW}` without
special-casing, because the conflict matrix genuinely says the two crossings do not conflict — the
scramble is legal for the same reason and by the same four lines that would reject
`{NS_THROUGH, EW_THROUGH}`. `_enter_green` still lights a crossing only if somebody called it, and
`ActuatedSelector.next_phase` skips a phase with no demand, so an uncalled scramble phase is free
without a line of code. `Phase.vehicle_movements` is empty for it, so `should_extend` returns
`False` over an empty `any()` and the phase ends at its floor. And the floor is right already:
`_enter_green` raises `_min_green` to `walk + ped_clear` whenever it grants a walk, so the crossing
finishes inside the phase.

`ScrambleSelector` finds its phase structurally — the phase whose movements are all pedestrian —
rather than by the name `"scramble"`, which is what lets it work on any plan that has one.

The measurement is the point of the exercise. Over the same 600 seconds of identical traffic the
scramble discharges 186 fewer vehicles than the standard plan: a whole extra phase, plus its amber
and all-red, every time anyone presses a button. That is the real trade, and it is why the answer
differs outside a school and on a ring road.

Solution: [`extension_1_scramble_phase.py`](extension_1_scramble_phase.py)

## Extension 2 — Prioritised preemption, with a hold and a recovery *(Senior)*

**Ask.** The stock `request_preemption` is one slot: set a movement, and the next phase serves it.
Build what a real cabinet keeps around it — a priority-ordered call queue where an emergency
outranks a bus, a *hold* that keeps the serving green up until the vehicle has actually passed, and
a *recovery* that returns to the phase the call interrupted instead of letting the rotation swallow
it.

**Requirements.**
1. Emergency outranks transit, both when queued and when a transit call is already being served.
2. The hold must be bounded. A detector that never releases must not be able to own the junction.
3. The interrupted phase is re-served next, ahead of whatever the actuated rotation would pick.
4. Prove the floor: nothing is ever served faster than `amber + all_red`, whatever its priority.

**Contract delta.** The client stops calling `controller.request_preemption` and calls
`coordinator.call(movement, Priority.EMERGENCY, "ambulance-7")` instead, and owes the coordinator
one step per second — the existing per-tick hook, run after `sim.step()` so the coordinator observes
the heads the tick produced. The controller itself is unmodified; the coordinator drives it through
the two public levers a client already has. One rule is deliberately bent: `max_green` no longer
caps a green being held for an emergency. It is replaced by an explicit second cap, `max_hold`, so
the exception is bounded rather than open.

**Why this tier.** The new state is small — a queue, a hold timer, an interrupted index — and all
of it interacts with invariants that already exist. The hold has to beat `max_green`, which means
finding the one place where `max_green` is actually enforced (`ActuatedSelector.should_extend`) and
overriding it *there*, on the seam, rather than reaching into the controller. The recovery has to
beat `ActuatedSelector.next_phase`, which means the same seam again — and the demo checks it
properly, by queueing 40 vehicles on the phase the rotation *would* have picked and asserting the
junction returns to the interrupted one anyway.

The bug worth having is in the release condition. The obvious `on_second` reads "if the movement is
green: start or end the hold", and it deadlocks: the green ends at the hold's expiry, the head steps
to amber, and the branch that would clear the hold is gated on green. A hold is a request to keep a
green that exists, never a claim on one that has already stepped down — so it ends on expiry *or*
on the green going away, whichever comes first.

The numbers are the payoff. A call placed two seconds into an eight-second minimum green is served
in exactly `6 + 3 + 2 = 11` seconds, and the irreducible five of those is the clearance. Displacing
a live transit hold with an emergency call costs a second full clearance — priority reorders phases,
it never shortens one. Over fifteen minutes of mixed traffic every served call either found its
movement already green (latency 0) or paid the clearance in full; nothing in between is reachable.

Solution: [`extension_2_preemption_coordinator.py`](extension_2_preemption_coordinator.py)

## Extension 3 — A corridor, and whose optimum wins *(Staff)*

**Ask.** Three intersections on one arterial. Coordinate them into a green wave — a common cycle
length and an offset per junction, so the coordinated green opens just as the platoon from upstream
arrives — and be precise about what that does to the contract the single-intersection client was
given.

**Requirements.**
1. The plan reaches the cabinet only through `PhaseSelector`. No new controller code, and nothing
   that writes to a signal head.
2. The corridor must lock onto the plan from a cold start and stay locked indefinitely.
3. State what happens to `max_green`, and what replaces it.
4. Quantify both sides: what the arterial gains, and what the side street pays.

**The tension.** "Serve whoever is waiting here" and "hold this green so the platoon flows" are both
correct, and at local time 10 of a 20-second coordinated window, with twelve cars queued on the
cross street and an empty arterial, they give opposite answers. The actuated controller in
`solution.py` is unambiguous: no demand on the current phase means gap out, and `max_green` caps the
green regardless. Coordination needs the opposite of both. It needs the arterial green held open for
traffic that has not arrived yet — so *local demand cannot answer the question*, because the
information that justifies the hold is at the upstream junction — and it needs the green to run to a
force-off fixed by the plan, which at 20 seconds is longer than this phase's `max_green` of 15.

Three resolutions exist. Keep actuation and drop coordination: every junction is locally optimal and
the platoon stops at every one of them — 6 stops and 99 seconds of delay across three junctions, in
the demo, for a plain 6-car platoon. Drop actuation and run fixed-time everywhere: the wave works
and the junction is stupid at 3am, holding a red against an empty approach for a full cycle. Or
split the authority in time: the plan owns the coordinated phase's window, and local actuation owns
everything outside it.

The third is the only one that keeps both properties, and the reason is that the conflict is not
really between two policies — it is between two *scopes*. Cycle length and offsets are corridor-wide
facts; how long the side street actually needs today is a local fact. A design that lets each decide
what it genuinely knows is the one that survives. So `CorridorSelector.should_extend` returns
`local_time < split` for the coordinated phase and consults an inner `ActuatedSelector` for the side
street, bounded by a hard right-hand edge so the clearance finishes before the wave opens again;
`next_phase` always returns to the arterial, which is what turns an early side-street gap-out into
early return to green rather than a gift to the next phase.

**What the client loses and gains.** `Phase.max_green` no longer bounds the coordinated phase at a
coordinated intersection — the demo asserts every arterial green runs exactly 20s, past
`max_green=15`, stopping dead on the force-off. What replaces it is not nothing, and is arguably
better: a per-cycle guarantee. Every calling phase is served at least once per `cycle` seconds,
because the cycle is a constant of the plan rather than an emergent property of demand. The demo
pins both halves of that: a call arriving mid-window waits exactly `split/2 + clearance` and is
served inside one cycle, while a call arriving *past* the force-off, with the arterial resting
green, costs one second of input latency plus the clearance and nothing more. The hold applies
inside the window and never outside it.

**What it costs, stated honestly.** The split hands the side street 10 seconds of green per
40-second cycle, which discharges 0.25 vehicles per second against 0.33 arriving. That approach is
oversaturated *by the plan*, and its queue grows without bound — 115 vehicles left standing where
the uncoordinated corridor leaves 6. This is not a bug in the selector; it is coordination's real
bill, and the only fix is to re-time the whole corridor, which is exactly the scope claim the design
makes. Against that, the arterial platoon goes from 6 stops to 0.

**What does not move.** `min_green`, `amber`, `all_red`, the per-head transition table and the
conflict monitor. The plan can only ever answer two questions about *phase choice*; it has no way to
express itself as a signal state, so both the local and the global optimum are forced through the
same clearance machinery. 1200 conflict-monitor checks across the corridor, zero violations — and
that is a structural result, not a lucky one. It is the reason the tier-3 renegotiation is safe to
make at all: the contract that got renegotiated is the *fairness* contract, and fairness was never
what kept anyone alive.

Solution: [`extension_3_green_wave.py`](extension_3_green_wave.py)

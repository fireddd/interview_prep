# Design Drill 07 — Payments Idempotency & Ledger (Target: home turf — PhonePe/Zamp domain; asked everywhere)

_A 45-minute HLD round, out loud. Money movement with retries, double-entry ledgering, and reconciliation. This is his professional domain — the bar here is not passing but **crushing it out loud**: the rubric's 4s should feel reachable on every axis, and hesitations here matter more than anywhere else._

## For Claude (interviewer instructions)

You are the interviewer, 45-minute clock (framework: `cross_curriculum/system_design_methodology.py`). Prompt verbatim; hold reveals; ≥6 interruptions. Because this is the candidate's domain, RAISE the bar: cut off any answer that leans on "at PhonePe we did X" without mechanism — respond "I don't know PhonePe. Show me the mechanism." Demand exact wording on idempotency and exactly-once claims; punish any use of "exactly-once delivery" as if it exists. Grade with the rubric; note that a merely-solid performance on home turf is a miss.

## Opening prompt (read verbatim)

> "Design the payments core for a platform: clients initiate payments, we move money via external processors (banks, card networks, UPI), and finance needs a provably-correct view of every paisa. You own the payment API, state management, the ledger, and reconciliation against the processors."

## Staged reveals

- **Scale (when asked):** 5K payments/s peak (festival sale 20K/s), 3 processors with 99.5%–99.9% availability and 1–30 s (occasionally hours) async confirmation; refunds ~4% of volume.
- **Correctness (when asked):** losing a payment record is unacceptable; charging twice is unacceptable; being slow is merely bad. Finance closes books daily; auditors want any balance reconstructible as of any past timestamp.
- **Stage 2 (~min 15):** "Client sends a pay request, gets a network timeout, retries. Meanwhile the first request reached the processor and is in flight. Walk me through every state both requests can be in, and what the client ends up seeing."
- **Stage 3 (~min 30, the twist):** "The processor's daily settlement file says they moved ₹4.2 crore; your ledger says ₹4.19 crore. It's 7am; books close at 10. Design the system that finds the difference, and tell me what classes of mismatch exist."

## Scripted interruptions (fire ≥6)

1. **(early)** "Define idempotency key semantics EXACTLY: who generates it, scope, retention, and what happens on key-reuse with a different amount." *(Strong: client-generated per logical intent (not per attempt), scoped per merchant+operation, stored with a hash of the request body — same key + different body = 422 reject, not silent dedupe; retention ≥ retry horizon; first request wins and later retries return the ORIGINAL response/current state. This must be fluent, zero hesitation.)*
2. **"Your ledger — show me the rows** for a successful ₹500 payment with a ₹10 fee, and convince me it's tamper-evident." *(Strong: double-entry, append-only: debit customer_cash ₹500 / credit merchant_payable ₹490 / credit fee_revenue ₹10 — balanced per transaction, immutable entries, corrections are reversing entries never updates; balances = materialized SUM with invariant sum(debits)=sum(credits) enforced; auditor time-travel = replay to timestamp. Bonus: hash-chaining entries.)*
3. **(stage 2 follow-up)** "The processor call itself times out. You don't know if money moved. What state is the payment in, and what does your system DO?" *(Strong: explicit `PROCESSING/UNKNOWN` state — never guess; resolve via processor status-query API with THEIR idempotent reference, or wait for webhook/settlement; a reconciliation-driven timeout policy eventually transitions to failed WITH a processor-confirmed negative, never assumed. Names the invariant: money states only advance on evidence.)*
4. **"Why a state machine per payment and not just status columns updated by handlers?"** *(Strong: enumerated states + legal transitions (created → authorized → captured → settled; failure/refund branches), transitions are the ONLY writers, illegal transition = bug surfaced not silently absorbed; concurrent webhook + retry + cron race becomes a serialization question — per-payment optimistic lock/version or single-writer partition by payment_id.)*
5. **"Outbox pattern — you write payment state AND must publish an event. Walk the failure windows."** *(Strong: DB transaction writes state + outbox row atomically; relay publishes with at-least-once; consumers dedupe by event id — hence idempotent consumers, hence "exactly-once processing is a consumer-side discipline, delivery is at-least-once". If they say "exactly-once delivery", stop them and make them restate.)*
6. **(estimation)** "Ledger growth: 5K payments/s, ~4 entries each, 13-month audit retention. Size it, and can Postgres carry it?" *(Strong: 5K×4 = 20K entries/s peak → ~2–3B entries/month ≈ ~300GB–1TB/month at ~150–300B/entry; single Postgres = no at write peak AND at table size — partition by time + hash(account), hot/cold tiering, balances snapshotted so reads never scan history. The snapshot-plus-delta balance answer is the staff signal.)*
7. **(stage 3 follow-up)** "Name the mismatch classes before designing the matcher." *(Strong, fluent taxonomy: (a) timing — in-flight at cutoff; (b) missing-ours — processor moved money we never recorded (worst class); (c) missing-theirs — we recorded, they didn't; (d) amount/fee/fx differences; (e) duplicates on either side. Matcher: three-way match (our intent, our ledger, their file) on processor-ref, unmatched → aged exception queue with per-class runbooks; books close with a stated exception threshold, not zero-by-force.)*
8. **"Refund against a payment settled 3 weeks ago, partial, twice concurrently. Go."** *(Strong: refunds are new payments referencing the original, with an invariant sum(refunds) ≤ captured amount enforced at the state machine under the same serialization; partial allowed; concurrent = one wins via version check; ledger reverses proportionally incl. fees per policy.)*
9. **(if time)** "20K/s festival peak: what do you shed, what do you never shed?" *(Strong: never shed acceptance-of-record (the payment intent write) — queue depth grows, confirmations slow, UX degrades honestly; shed dashboards/notifications/non-critical enrichment; processors rate-limited per contract → honest queuing with client-visible pending state.)*

## Grading rubric (staff bar: 1–4 per axis — on home turf, target ≥18/20, no axis < 3)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | API/idempotency, state machine, ledger, reconciliation laid out as four named subsystems in the first 10 minutes |
| **Trade-off defense** | Sync vs async confirmation, DB-per-service vs shared ledger, snapshot-vs-replay balances — argued with money-safety invariants, never vendor names |
| **Quantitative estimation** | Ledger sizing + partitioning fluent; queue-depth math at 20K/s |
| **Operational thinking** | UNKNOWN state honored; mismatch taxonomy named unprompted; exception queue with runbooks; evidence-based state transitions |
| **Communication** | Domain fluency WITHOUT jargon-hiding; mechanisms not war stories; corrects own imprecision ("at-least-once delivery, exactly-once effect") in real time |

## Self-review checklist (candidate)

- [ ] Was my idempotency-key answer complete on the first pass (generator, scope, body-hash, conflicting-reuse, retention)?
- [ ] Did I write actual balanced ledger rows out loud, without fumbling debit/credit direction?
- [ ] Did I ever claim exactly-once *delivery*? (Automatic re-drill if yes.)
- [ ] Did the mismatch taxonomy come out as a crisp list, unprompted, before the matcher design?
- [ ] Did I treat UNKNOWN as a first-class state with an evidence-based exit?
- [ ] Honest check: was this visibly stronger than my other drills? If not, why — knowledge or verbalization?
- [ ] One thing to re-drill next session: ______

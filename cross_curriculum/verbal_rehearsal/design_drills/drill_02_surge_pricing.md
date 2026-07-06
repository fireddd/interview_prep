# Design Drill 02 — Surge Pricing (Target: Uber)

_A 45-minute HLD round, out loud. Real-time supply/demand pricing per city zone — a systems problem wearing an economics hat, and a favorite Uber staff-loop question because it mixes streaming, consistency, and product judgment._

## For Claude (interviewer instructions)

You are the interviewer, on the 45-minute clock (`cross_curriculum/system_design_methodology.py` framework). Read the prompt verbatim; hold every reveal until asked or the stated minute. Fire ≥6 interruptions. This drill deliberately probes *product* judgment too — push on fairness/gaming, not just plumbing. Grade with the rubric, then run the checklist with the candidate.

## Opening prompt (read verbatim)

> "Design surge pricing: when demand outstrips driver supply in an area, the price multiplier rises to rebalance the market. You own computing the multiplier, serving it, and applying it consistently to a trip. Dispatch (drill 01) exists and can feed you events."

## Staged reveals

- **Scale (when asked):** 500 cities, each divided into hex zones (~1–5K zones per large city); demand events (app opens, requests) ~50K events/s globally at peak; multiplier recomputed per zone.
- **Freshness (when asked):** multiplier should reflect the market within ~1 minute; shown to the rider *before* they request; a quoted price must be honored for 2 minutes.
- **Stage 2 (~min 15):** "Riders see 1.8x, hesitate 90 seconds, then book — and get charged 2.3x. Legal says the quote must be binding. How does your design guarantee the price the rider saw?"
- **Stage 3 (~min 30, the twist):** "Drivers have learned to log out en masse in a zone to trigger surge, then log back in. And a competitor scrapes your multipliers via the app API. What in your design detects or resists each?"

## Scripted interruptions (fire ≥6)

1. **(estimation)** "50K events/s, ~1M zones globally, 1-minute freshness — batch job, streaming job, or on-demand compute? Do the math that decides it." *(Strong: events/zone/minute is tiny on average (~3/s per busy zone), so a 1-min sliding window stream job (or even periodic micro-batch) per zone is cheap; on-demand per rider-request recompute is wasteful and racy. States window type: sliding vs tumbling and why.)*
2. **"What exactly is your supply and demand signal?"** *(Strong: demand = requests + app-opens (leading indicator) in zone over window; supply = idle available drivers; discusses smoothing (EMA) to avoid multiplier flapping, and hysteresis/clamping on the multiplier curve. Weak: "demand divided by supply" with no smoothing or bounds story.)*
3. **(stage 2 follow-up)** "Where does the binding quote live? Walk me through the request path from 'rider sees 1.8x' to 'trip charged at 1.8x'." *(Strong: quote is a signed/stored object `{zone, multiplier, expires_at, quote_id}` created at display time; trip creation references quote_id; server validates expiry. The multiplier stream is eventually consistent, the quote is the consistency boundary. Weak: "we'll read the same multiplier again and hope".)*
4. **"Why compute per-zone multipliers centrally at all** — why not compute in the client from local data, or in the pricing service at request time?" *(Strong: needs global zone view + auditability + tamper-resistance; client can't be trusted, request-time compute re-does work per rider and races. Engages the alternative honestly.)*
5. **"Your streaming job falls 10 minutes behind** (rebalance, hot partition). What do riders see, and what should they see?" *(Strong: staleness detector on the multiplier's compute watermark; serve last-known-good with a TTL, decay toward 1.0x rather than serving stale 3.0x forever; alerts on watermark lag. This is the operational heart of the drill.)*
6. **"Estimate storage** for a year of per-zone-per-minute multipliers for audit." *(Strong: 1M zones × 525K min × ~16B ≈ 8TB raw — fine for a columnar store, aggressively compressible (most zones sit at 1.0x, so delta/run-length encode or store only changes → 100x smaller). Bonus: notes this is exactly a lakehouse table.)*
7. **(stage 3 follow-up)** "Detect the driver logout cartel — what signal, what response?" *(Strong: anomaly on supply-drop velocity vs historical, correlated logouts, cap multiplier rise-rate per zone; response is damping + fraud review, not real-time punishment. Weak: "ML will find it" with no feature named.)*
8. **"At 10x event volume** (World Cup final), what breaks first?" *(Strong: identifies the actual bottleneck in THEIR design — usually the per-zone aggregation state or the serving cache fan-out — and gives a partition/split/degrade answer, versus generic "add more servers".)*
9. **(if time)** "One metric on the wall for this system. Which?" *(Strong: quote-honored rate or multiplier staleness p99 — a user-truth metric, not CPU.)*

## Grading rubric (staff bar: 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Separates compute (streaming aggregation) / serve (cache) / bind (quote object) / audit; states the consistency boundary explicitly |
| **Trade-off defense** | Streaming vs batch vs on-demand decided by arithmetic; smoothing vs responsiveness; binding quotes vs always-fresh price — each argued with a failure case |
| **Quantitative estimation** | Events-per-zone and audit-storage math done cleanly, with the compression observation |
| **Operational thinking** | Watermark-lag staleness story with a safe-degrade policy; gaming detection with a named signal; rise-rate caps |
| **Communication** | Handles the legal/product interruptions without rabbit-holing; flags product decisions as product decisions ("cap at 3x is policy, here's the mechanism") |

## Self-review checklist (candidate)

- [ ] Did I define supply and demand signals concretely (with smoothing) before designing pipes?
- [ ] Did I identify the binding quote as the consistency boundary — unprompted, or only after the stage-2 reveal?
- [ ] Did my staleness answer include detection (watermark) AND a safe default (decay to 1.0x)?
- [ ] Did I do both estimates without stalling, and did the storage one lead me to "store changes only"?
- [ ] Did I treat the gaming question as a systems question (signals, damping) rather than waving at ML?
- [ ] One thing to re-drill next session: ______

# Extensions — Middleware Pipeline

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Retry as a stage *(SDE-1)*

**Ask.** One of our upstreams drops roughly one connection in three. Product wants those
requests retried a couple of times before the customer sees a failure, and they want it
switchable per route. Nothing else about the request should change: the same trace, the same
response envelope, one line in the access log.

**Requirements.**
1. A `RetryMiddleware(attempts=N)` that re-invokes the rest of the pipeline when an inner
   stage raises, and gives up after N attempts by re-raising the last failure.
2. A `ShortCircuit` is a decision, not a failure — it must pass straight through unretried.
3. Zero changes to `Pipeline`, `PipelineBuilder`, `_compose` or `_link`.
4. The retry must be invisible to the stages outside it: the envelope wraps once, tracing
   records one request.
5. Prove the composer survives it — every stage entered is still exited, in mirror order,
   with the inner stages appearing once per attempt.

**Contract delta.** None. `run` still returns a `Context`. The only place retries are visible
is `ctx.trail`, which now shows inner stages more than once — which is the intended
diagnostic, not a leak.

**Why this tier.** The README promises re-entrancy explicitly: "a stage may call `next` more
than once", because composition is a right fold of closures with no shared cursor. Retry is
the stage that cashes that promise in. It is fifteen lines and a `use()` call — and it is
exactly the thing an index-driven composer cannot do, which is why it belongs at tier 1 here
and would be a rewrite anywhere else.

Solution: [`extension_1_retry_stage.py`](extension_1_retry_stage.py)

## Extension 2 — Reconfiguring a running pipeline *(Senior)*

**Ask.** Enabling a stage currently means a deploy. Ops wants a feature flag: flip it and the
next request runs the new arrangement, with no restart and no dropped traffic. They also want
to be sure that flipping a flag does not quietly reset anything — in particular, that reload
is not a way to hand yourself a fresh bucket of rate-limit tokens.

**Requirements.**
1. `ReloadablePipeline(compose)` holds a composed `Pipeline` and swaps it on `reload()`.
2. A request executes exactly one configuration end to end. A request in flight when a reload
   lands finishes on the chain it started; it never runs some old stages and some new ones.
3. Per-request cost stays O(1) reference reads — no recomposing per request, and no lock on
   the read path.
4. Long-lived stage state survives reload. The token bucket and the cache are supplied to the
   composer, not created by it; prove the bucket is still empty after two reloads.
5. Correct under concurrency: many threads running while another thread reloads in a loop must
   never observe a mixed configuration and must never raise.

**Contract delta.** "Composition happens once at build time" becomes "once per reload". `run`
gains a guarantee (one whole configuration per request) and loses a certainty (*which*
configuration, if you race a reload). `generation` is diagnostics only — it is bumped next to
the publish, not atomically with it.

**Why this tier.** It is a lifecycle bolted onto a design whose central property is
immutability, and the two obvious implementations each break something real: rebuilding per
request throws away the composition guarantee, mutating the stage list in place lets a request
straddle two configurations. Getting copy-on-write publish right, and then noticing that
rebuilding the *stages* is a security bug rather than a refresh, is the senior part.

Solution: [`extension_2_hot_reload.py`](extension_2_hot_reload.py)

## Extension 3 — Telling a deliberate stop from a dropped request *(Staff)*

**Ask.** Production is losing requests. A small fraction come back 200-shaped and empty, and
the handler never ran — somebody's stage forgot to call `next` on one branch. Ops wants an
alert every time a request is dropped. The README says this is not detectable.

**Requirements.**
1. Detect, per request, which stage stopped the pipeline without calling `next`.
2. Distinguish a bug from a deliberate short-circuit — `auth` rejecting, `cache` hitting and
   `Terminal` are all legitimate and must not page anyone.
3. Do not change the `(ctx, nxt) -> Context` signature. Every stage anyone has written must
   keep working unmodified.
4. Do not charge the cost to pipelines that did not ask for it.
5. State plainly what the mechanism still cannot see.

**Contract delta.** A new `AuditedPipeline(Pipeline)`; the base `Pipeline` is untouched and
pays nothing. New guarantee: every stage that stops the onion is recorded — no sampling, no
heuristic, no false negatives. New obligation on stage authors: a deliberate stop must be
declared, by raising `ShortCircuit` or by `declares_stop(mw)`. New non-guarantee, stated
rather than buried: a stage that calls `next` and then discards the result is not detected,
because it did call `next`.

**Why this tier.** The code is thirty lines; the work is deciding what to promise. The
README's own "Not detected" note is the requirement being renegotiated, and the honest
alternative — stages returning `Continue`/`Stop` — has a price tag that has to be quoted
before it is rejected.

**The tension.** The contract says a forgotten `next` and a deliberate stop are
indistinguishable, and that is true for the reason that matters: *whether* a stage called
`next` is a mechanical fact the composer can observe, but *why it didn't* is intent, and the
middleware signature has nowhere to put intent. The exhaustive fix is `Continue`/`Stop`, which
makes intent explicit and breaks every stage ever written — a disqualifying cost for a
framework whose whole value is that other people's code plugs into it. So the promise is split
and made deliberately asymmetric: **detection is exact, classification is opt-in.** Every
stopper is reported; only declared stoppers are exonerated. Errors therefore point at false
positives, never false negatives — an over-eager alert costs one annotation, a missed one
costs the requests you never knew you lost. The migration bill is quoted honestly: every
legitimate short-circuiter needs a decorator before this can be switched on. And it lives in a
subclass, because the probe must sit *between* each stage and its successor — that is the
composer's job, and it is also where the extra per-request allocation would otherwise be
charged to people who never asked for auditing.

Solution: [`extension_3_dropped_requests.py`](extension_3_dropped_requests.py)

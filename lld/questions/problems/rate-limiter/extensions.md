# Extensions — Rate Limiter

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Leaky bucket (smooth output rate) *(SDE-1)*

**Ask.** The downstream service we protect falls over when it gets a hundred requests in the same
millisecond, even if the previous minute was quiet — and the token bucket hands out exactly that
burst by design. Add a fifth algorithm that enforces a *smooth* rate: one request per emission
interval, with burst tolerance as a dial you turn up from 1 rather than get for free.

**Requirements.**
1. Implement it behind the existing `RateLimitStrategy` interface — no change to `RateLimiter`.
2. Constant memory and no background timer: keep one float, the theoretical arrival time of the
   next conforming request (the GCRA formulation), and do the arithmetic lazily on read like the
   token bucket's refill does.
3. `burst=1` must admit strictly one request per interval; `burst=k` must admit a k-sized burst
   from idle and then throttle to the steady rate.
4. `Decision.retry_after` must be the real wait until the next conforming instant, not a fixed
   window remainder.
5. Reject invalid configuration with the existing `InvalidLimitError`.
6. It must drop into `TieredRateLimiter` and `evict_idle` untouched, alongside the four existing
   strategies.

**Contract delta.** None. `Decision.headers()`, per-key isolation, tiering and eviction all work
unchanged, because the algorithm was always a constructor argument.

**Why this tier.** It is a pure Strategy-seam drop-in — if writing it forces an edit inside
`RateLimiter`, the Strategy seam was never real.

Solution: [`extension_1_leaky_bucket.py`](extension_1_leaky_bucket.py)

## Extension 2 — Hierarchical quotas, all-or-nothing *(Senior)*

**Ask.** A request from `acme/eng/alice` has to fit inside Alice's quota, her team's quota and the
whole organisation's quota simultaneously. `TieredRateLimiter` composes limiters already, but its
own docstring admits that a denial at tier two has *already spent* budget at tier one. For a paid
quota that is a bug you can be billed for: an org whose users each hammer past their per-user
limit watches its paid-for org budget evaporate on requests nobody was ever served. Make a denied
request cost nothing, anywhere.

**Requirements.**
1. Accept a path (`org/team/user`) and check every ancestor level, cheapest scope first.
2. A denial at *any* level must leave usage at *every* level exactly as it was before the call.
3. You may not reach into a strategy to un-spend a token: `try_acquire` is documented as the
   record of an action already taken, with no release, refund or commit step, and the strategies
   keep their state private. Compensate one level up instead.
4. Total grants at a level must never exceed that level's configured limit, even with the
   compensation mechanism in play. Prove it with a concurrent hammer.
5. Report the denying level to the caller so the 429 can say which quota was hit.
6. Make the discrepancy between raw and effective usage observable rather than hidden.

**Contract delta.** `try_acquire(path, cost)` returns `(denying level | None, Decision)` and adds
the guarantee the tiered limiter disclaims — a denied request consumes budget at no level.
`RateLimiter.usage(key)` on a level now *over-reports* by the outstanding credit; `effective_usage`
is the number to trust and `outstanding_credit` exposes the gap. Rollback is not atomic with
respect to concurrent requests: another thread may see the transient over-count and be denied
spuriously — stricter, never looser, the same one-sided error the base contract already accepts
for a backwards clock.

**Why this tier.** It adds state with a lifecycle (a credit with a TTL), the compensation must
hold under concurrency, and an unclaimed credit expiring is a starvation question you have to
reason about rather than code around.

Solution: [`extension_2_hierarchical_quotas.py`](extension_2_hierarchical_quotas.py)

## Extension 3 — One limit across a fleet *(Staff)*

**Ask.** We run N replicas behind a load balancer. `time.monotonic()` is per-process, so each
replica enforces the whole limit independently and a customer paying for 100 rps gets `N*100`.
Enforce one global limit across the fleet without putting a network round trip on the hot path of
the component whose entire job is protecting the hot path.

**Requirements.**
1. Nodes lease blocks of the global budget from a shared store and spend them locally; a round
   trip happens on lease renewal only, roughly one request in `lease_size`.
2. While the store is reachable the fleet must never over-admit — state and prove the exact bound.
3. State the under-admission bound too, as a formula in `lease_size` and node count, and assert it.
4. Partition behaviour is a declared policy, not an accident: offer fail-closed (exact bound
   preserved, degrades to already-leased budget) and fail-open (bounded static share), and give
   the admission bound for each.
5. Per-key isolation and the `Decision` shape survive; say precisely what `remaining` now means.
6. Name anything in `solution.py` that genuinely could not be reused, and why.

**Contract delta.** "Never exceeds the limit" becomes "never exceeds the limit while the store is
reachable; at most `2*limit` while it is not, under `FAIL_OPEN_SHARE`". A new promise appears: the
fleet serves at least `limit - N*(lease_size - 1)`. `Decision.remaining` now means *this node's
local budget*, so `headers()` under-reports — the right direction to be wrong in. `try_acquire`
may block for one store round trip, on renewal requests only.

**The tension.** Two guarantees in the client contract cannot both survive a fleet: "the total
granted across a window never exceeds the configured limit" and "`try_acquire` is bounded by local
work — never raises, never blocks". Exactness needs a round trip per request; locality means no
node can know what the others spent. The resolution keeps exactness and *sacrifices tightness*:
leases make the error one-sided — never over-admit, possibly under-admit by a stated amount — and
`lease_size` is the single number that trades round trips against stranded budget. Also worth
noting: `StrategyFactory` takes no arguments, so a strategy cannot learn its own key, and a leased
strategy must know its key to address the store. That one-line upstream change
(`StrategyFactory.__call__(key)`) is exactly what README follow-up 5 asks for.

Solution: [`extension_3_distributed_leases.py`](extension_3_distributed_leases.py)

"""
=============================================================================
Day 15 — Grafana, SLOs & Error Budgets, Multi-Window Burn-Rate Alerting
=============================================================================

Probed at: Google/SRE (this is the SRE-book chapter made concrete), Grafana
Labs, Datadog, Netflix, Stripe, DoorDash, Shopify.

Grafana is the visualization + alerting layer that sits on top of metric stores
(Prometheus, Mimir), logs (Loki), and traces (Tempo). This file is an IN-PROCESS
SIMULATION — real Grafana is a Go/React app querying data sources. Python can't
run it; we model the part interviewers actually test: SLOs, error budgets, and
the MULTI-WINDOW BURN-RATE alert decision that separates a senior answer from a
junior one.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
Grafana connects to DATA SOURCES (Prometheus, Loki, Tempo, SQL, Cloud) and
renders DASHBOARDS of PANELS. Each panel runs a query (PromQL/LogQL/SQL) against
a data source; template VARIABLES ($service, $region) make one dashboard serve
many targets. Alerting (unified in Grafana 8+) evaluates rules on a schedule and
routes firing alerts through contact points and notification policies (its own
Alertmanager-style pipeline).

    data sources            Grafana                      humans
   +-----------+        +-------------------+        +-------------+
   |Prometheus |---->   | dashboards/panels |  --->  | on-call eng |
   |  Loki     |---->   | template vars     |        | (a page)    |
   |  Tempo    |---->   | alert rules ------>+---->   | Slack/email |
   +-----------+        | contact points    |        +-------------+
                        | notif. policies    |
                        +-------------------+

SLO / SLI / ERROR BUDGET (the vocabulary):
  - SLI  = Service Level INDICATOR — a measured ratio, e.g.
           good_requests / total_requests (availability), or fraction of
           requests under a latency threshold.
  - SLO  = the TARGET for that SLI over a window, e.g. 99.9% over 30 days.
  - ERROR BUDGET = 1 - SLO. At 99.9% you may fail 0.1% of requests in the
           window. It's a BUDGET you get to SPEND: ship fast while budget
           remains; freeze risky changes when it's exhausted. A budget of 0.1%
           over 30 days ≈ 43m of full downtime.

BURN RATE = how fast you're consuming the error budget, expressed as a
MULTIPLIER of the "sustainable" rate.
  - Burn rate 1  = you'll exactly exhaust the budget at the end of the window.
  - Burn rate 14.4 over 1h = you'd burn 2% of a 30-day budget in ONE hour.
  Formula: burn_rate = (observed error ratio) / (error budget).
    e.g. SLO 99.9% -> budget 0.001. If you're erroring at 1.4%, burn = 14.4.

MULTI-WINDOW, MULTI-BURN-RATE ALERTS (the Google SRE workbook recipe). A single
threshold forces a bad trade-off: tight = noisy false pages, loose = you miss
fast outages. So you combine windows:
  - FAST page: burn_rate >= 14.4 over a LONG 1h window AND over a SHORT 5m
    window. The long window gives significance (not one bad scrape); the short
    window makes it RESET fast once you fix it (no lingering page).
  - SLOW ticket: burn_rate >= 3 over 6h AND over 30m — catches a slow leak that
    would still blow the monthly budget, at lower urgency (ticket, not page).
The AND across a long+short window is the whole trick: long = few false
positives, short = fast reset. You alert on BUDGET BURN, not on raw error rate,
so the page correlates with user-visible SLO risk.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- Unified dashboards across metrics/logs/traces from many backends in one pane.
- SLO-based alerting: page on error-budget burn, not on every CPU blip.
- Multi-tenant / multi-team visualization with RBAC, folders, and provisioned
  dashboards as code (JSON in git).
- Executive/ops "single pane of glass" plus deep drill-down via linked panels.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Grafana STORES nothing (except its own config) — it's a query/visualization
  layer. It is not a metrics DB, log store, or alert de-dup backend by itself.
  → the storage is Prometheus/Mimir/Loki/Tempo; the state is in the data source.
- Don't alert on RAW resource thresholds ("CPU > 80%") as your primary paging
  strategy — that's cause-based and noisy. → alert on SLO burn-rate (symptoms).
- Don't page on a SINGLE short window ("errors > X for 1 minute") — one bad
  scrape pages you at 3am for nothing. → multi-window burn-rate with a long
  significance window AND a short reset window.
- Complex, stateful event correlation / anomaly detection / on-call scheduling
  is not Grafana's core. → PagerDuty/Opsgenie for on-call rotation & escalation;
  dedicated tools for anomaly detection.
- Ultra-high-cardinality per-user dashboards belong in a logs/trace explorer,
  not a metrics dashboard (same cardinality trap as Day 14).

-----------------------------------------------------------------------------
WHAT TO MONITOR (and what to actually PAGE on)
-----------------------------------------------------------------------------
The SLO dashboard every service should have:
  - SLI over the window: good/total, plotted against the SLO line.
  - REMAINING error budget (%) and BURN-DOWN chart — the single number that
    tells you "can we ship today?".
  - Current burn rate at multiple windows (5m, 1h, 6h) — the inputs to the page.
The PAGE (what wakes you at 3am):
  - Fast-burn: budget being consumed 14.4x over 1h (confirmed by 5m). This is
    an active, user-visible outage. Page immediately.
  - Slow-burn: 3x over 6h — a leak; open a ticket, don't page overnight.
Signal-vs-noise hygiene (this IS the interview question at SRE loops):
  - Every alert is ACTIONABLE and has a RUNBOOK link. If there's no action,
    it's a dashboard, not an alert.
  - Track PAGE VOLUME and the false-positive / actionable ratio per rotation —
    alert fatigue is a measurable, reviewable metric.
  - Symptom-based paging (users hurting) > cause-based (a disk is 80% full).
  - Group by incident (one page per outage, not per pod). Use `for:`/pending to
    require sustained breach. Silence during known maintenance.
On Grafana itself: data-source health/up, alert rule evaluation errors (a rule
that errors evaluates to nothing and silently stops paging), notification
delivery failures.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What's an error budget and how does it change how you operate?"
   Budget = 1 - SLO; the allowed unreliability over the window. While budget
   remains you ship fast; when it's spent you freeze risky changes and focus on
   reliability. It turns "how reliable?" from an argument into a number both
   product and SRE agreed on.
Q: "Why multi-window multi-burn-rate instead of a single threshold?"
   A single threshold is either too noisy (fast reset but false pages) or too
   slow (significant but misses fast outages). The long window gives statistical
   significance (few false positives); the ANDed short window makes the alert
   RESET quickly once fixed. Different burn rates map to page vs ticket.
Q: "Alert fires at burn 14.4 for 1h but the short 5m window is already back to
    normal — do you page?"
   No. The multi-window rule requires BOTH; the short window clearing means the
   incident is over. That's the point of the short reset window — it prevents a
   lingering page after recovery.
Q: "Your on-call is drowning in pages. How do you fix it?"
   Audit for non-actionable and cause-based alerts; convert them to dashboards
   or tickets. Move to SLO burn-rate paging. Add `for:`. Group by incident.
   Measure page volume and actionable-ratio and review it every rotation.
Q: "SLO of 99.9% over 30 days — how much downtime is that?"
   0.1% of 30 days ≈ 43 minutes of full outage-equivalent budget.

=============================================================================
IN-PROCESS SIMULATION (a model, NOT real Grafana)
=============================================================================
We model an SLI over a stream of PER-SECOND buckets (each second carries many
requests, like a real service), compute the error budget and burn rate, and
implement the multi-window multi-burn-rate decision. Using per-second buckets
lets a SHORT window still contain enough requests to resolve a small error
ratio AND reset quickly — exactly why real burn-rate alerts use time windows.
Deterministic: the stream is fixed; windows are slices; no wall clock, no net.
"""

from __future__ import annotations

from dataclasses import dataclass


# --- SLO math ---------------------------------------------------------------

def error_budget(slo: float) -> float:
    """Budget = 1 - SLO. e.g. SLO 0.999 -> budget 0.001 (0.1% may fail)."""
    if not 0.0 < slo < 1.0:
        raise ValueError("slo must be in (0,1)")
    return 1.0 - slo


def observed_error_ratio(good: int, total: int) -> float:
    """SLI complement: fraction of requests that FAILED in a window."""
    if total == 0:
        return 0.0
    return (total - good) / total


def burn_rate(good: int, total: int, slo: float) -> float:
    """How fast the error budget is being consumed, as a multiplier.

    burn_rate = observed_error_ratio / error_budget. burn_rate == 1 means you
    will exactly exhaust the budget at the window's end; 14.4 means you'd burn
    ~2% of a 30-day budget in a single hour.
    """
    budget = error_budget(slo)
    return observed_error_ratio(good, total) / budget


def budget_remaining(good: int, total: int, slo: float) -> float:
    """Fraction of the error budget still unspent, in [.., 1.0] (can go < 0)."""
    budget = error_budget(slo)
    consumed = observed_error_ratio(good, total)
    return 1.0 - consumed / budget


# --- Windows over a per-second bucketed stream ------------------------------
# A "stream" is a list of per-second buckets, each a (good, total) pair. This
# mirrors a real service: even a 5-second window holds hundreds of requests, so
# a short window both resolves a small error ratio AND resets fast.

Bucket = tuple[int, int]   # (good, total) in one second


@dataclass
class Window:
    """A time window's request tally (good vs total), summed over buckets."""
    good: int
    total: int


def tally(stream: list[Bucket], last_n: int) -> Window:
    """Sum the last N per-second buckets into one (good, total) window."""
    slice_ = stream[-last_n:] if last_n <= len(stream) else stream
    good = sum(g for g, _ in slice_)
    total = sum(t for _, t in slice_)
    return Window(good=good, total=total)


# --- The multi-window multi-burn-rate decision ------------------------------

@dataclass
class AlertRule:
    """One severity tier: fire only if BOTH a long and a short window burn
    at/above the threshold. Long = significance; short = fast reset.
    Windows are counts of per-second buckets."""
    name: str
    threshold: float      # burn-rate multiplier that trips this tier
    long_n: int           # long window (seconds) — significance
    short_n: int          # short window (seconds) — fast reset
    severity: str         # "page" or "ticket"


def evaluate_burn_alerts(stream: list[Bucket], slo: float,
                         rules: list[AlertRule]) -> list[dict]:
    """Return the firing tiers. A tier fires iff the burn rate is >= its
    threshold in BOTH its long and short windows — the SRE-workbook recipe.
    """
    firing = []
    for r in rules:
        lw = tally(stream, r.long_n)
        sw = tally(stream, r.short_n)
        long_burn = burn_rate(lw.good, lw.total, slo)
        short_burn = burn_rate(sw.good, sw.total, slo)
        if long_burn >= r.threshold and short_burn >= r.threshold:
            firing.append({
                "name": r.name, "severity": r.severity,
                "long_burn": long_burn, "short_burn": short_burn,
            })
    return firing


# Standard two-tier config (Google SRE workbook thresholds; windows in seconds,
# shortened so the demo is legible but the long-AND-short structure is intact).
def default_rules() -> list[AlertRule]:
    return [
        AlertRule("fast-burn", threshold=14.4, long_n=60, short_n=5,
                  severity="page"),    # long 60s / short 5s  (proxy for 1h/5m)
        AlertRule("slow-burn", threshold=3.0, long_n=360, short_n=30,
                  severity="ticket"),  # long 360s / short 30s (proxy for 6h/30m)
    ]


# --- helpers to build deterministic per-second streams ----------------------

def make_stream(seconds: int, error_ratio: float, rps: int = 1000) -> list[Bucket]:
    """Deterministic stream: `seconds` buckets, each with `rps` requests at the
    given error ratio. rps is high enough that even a 5s window resolves a
    small ratio (5s * 1000 = 5000 requests)."""
    if not 0.0 <= error_ratio <= 1.0:
        raise ValueError("error_ratio in [0,1]")
    bad = round(rps * error_ratio)
    good = rps - bad
    return [(good, rps) for _ in range(seconds)]


# --- Demos ------------------------------------------------------------------

def demo_error_budget_math() -> None:
    """SLO -> budget -> minutes of downtime."""
    slo = 0.999
    budget = error_budget(slo)
    assert abs(budget - 0.001) < 1e-12
    # 0.1% of a 30-day window, in minutes.
    minutes = budget * 30 * 24 * 60
    assert abs(minutes - 43.2) < 0.01, minutes
    print(f"[ok] SLO {slo:.3f} -> budget {budget:.3%} -> {minutes:.1f} min/30d")


def demo_burn_rate() -> None:
    """1.4% error against a 0.1% budget = 14.4x burn."""
    stream = make_stream(120, error_ratio=0.014)
    w = tally(stream, 120)
    br = burn_rate(w.good, w.total, slo=0.999)
    assert abs(br - 14.0) < 0.5, br     # 0.014 / 0.001 = 14x
    print(f"[ok] 1.4% errors vs 0.1% budget => burn rate {br:.1f}x")


def demo_healthy_no_page() -> None:
    """Below budget: no tier fires."""
    stream = make_stream(400, error_ratio=0.0005)   # well under 0.1%
    firing = evaluate_burn_alerts(stream, slo=0.999, rules=default_rules())
    assert firing == [], firing
    print("[ok] healthy service (<0.1% err) => no alert")


def demo_fast_burn_pages() -> None:
    """A hard outage: both long and short windows burn hot => PAGE."""
    # Sustained 5% error over the recent window (long and short both hot).
    stream = make_stream(400, error_ratio=0.05)     # 50x budget
    firing = evaluate_burn_alerts(stream, slo=0.999, rules=default_rules())
    names = {f["name"]: f for f in firing}
    assert "fast-burn" in names and names["fast-burn"]["severity"] == "page"
    print(f"[ok] 5% outage => fast-burn PAGE (short_burn={names['fast-burn']['short_burn']:.0f}x)")


def demo_short_window_resets_page() -> None:
    """The reset window: long window still hot, but short window recovered =>
    fast-burn does NOT fire (incident is over)."""
    # 55s of total outage (fills the 60s long window), then 5s fully recovered.
    outage = [(0, 1000)] * 55           # every request failing
    recovered = [(1000, 1000)] * 5      # every request succeeding
    stream = outage + recovered
    firing = evaluate_burn_alerts(stream, slo=0.999, rules=default_rules())
    names = {f["name"] for f in firing}
    # short (last 5s) is now all-good => burn 0 => fast-burn suppressed even
    # though the 60s long window is still ~92% errored.
    assert "fast-burn" not in names, firing
    print("[ok] short window recovered => fast-burn suppressed (no lingering page)")


def demo_slow_burn_tickets() -> None:
    """A slow leak: ~0.5% error, below the fast page but above 3x slow tier."""
    stream = make_stream(400, error_ratio=0.005)     # 5x budget
    firing = evaluate_burn_alerts(stream, slo=0.999, rules=default_rules())
    names = {f["name"]: f for f in firing}
    assert "slow-burn" in names and names["slow-burn"]["severity"] == "ticket"
    assert "fast-burn" not in names     # 5x < 14.4 -> not urgent enough to page
    print(f"[ok] 0.5% leak => slow-burn TICKET (burn={names['slow-burn']['long_burn']:.0f}x), no page")


def main() -> None:
    demo_error_budget_math()
    demo_burn_rate()
    demo_healthy_no_page()
    demo_fast_burn_pages()
    demo_short_window_resets_page()
    demo_slow_burn_tickets()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real Grafana queries data sources with PromQL over TIME windows (5m/1h/6h),
#   not fixed-count slices; our "last N requests" models the same idea with
#   counts so it's deterministic and clockless.
# - Real burn-rate alerts use rate(errors[window]) / rate(total[window]) divided
#   by (1-SLO); the thresholds 14.4 (1h) and near-6 (6h) come from the Google SRE
#   workbook's "2% of budget in 1h" targets. We reuse 14.4 and 3 with small
#   windows so the demo is legible.
# - Alert routing/dedup/silencing/escalation lives in Grafana Alerting or
#   Alertmanager + PagerDuty/Opsgenie; we model only the fire/suppress decision.
# - Dashboards, RBAC, template variables, and provisioning-as-code are all real
#   Grafana features not modeled here.

# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Error budget = 1 - SLO: the allowed unreliability. Spend it to ship fast;
#   freeze when it's gone. 99.9%/30d ≈ 43 minutes of budget.
# - Burn rate = observed_error_ratio / error_budget: a multiplier. 1 = exhaust
#   at window end; 14.4 over 1h = 2% of a monthly budget in an hour.
# - Multi-window, multi-burn-rate is the recipe: a LONG window for significance
#   (few false pages) ANDed with a SHORT window for fast RESET. Different burn
#   rates map to page (14.4/1h) vs ticket (3/6h).
# - The short reset window is why a recovered service stops paging immediately
#   even while the long window is still hot — no lingering 3am page.
# - Page on SYMPTOMS / budget burn, not raw resource thresholds. Every alert is
#   actionable with a runbook; measure page volume and actionable-ratio to kill
#   alert fatigue.
# - Grafana visualizes and alerts; it STORES nothing — the data lives in
#   Prometheus/Mimir/Loki/Tempo and on-call scheduling lives in PagerDuty.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Google SRE Workbook, "Alerting on SLOs" — the multi-window,
#   multi-burn-rate recipe modeled in this file (the 14.4/1h+5m page,
#   3/6h+30m ticket) — https://sre.google/workbook/alerting-on-slos/
# - Google SRE Book, "Service Level Objectives" — SLI vs SLO vs error
#   budget, and how much you get to spend —
#   https://sre.google/sre-book/service-level-objectives/
# - Google SRE Book, "Practical Alerting" — why you page on symptoms
#   (burn rate) not causes —
#   https://sre.google/sre-book/practical-alerting/
# - Grafana docs, "Introduction to alerting" — how a Grafana alert
#   rule, contact point, and notification policy fit together —
#   https://grafana.com/docs/grafana/latest/alerting/fundamentals/
# =============================================================================

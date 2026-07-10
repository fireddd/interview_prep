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

THE ARITHMETIC OF 14.4x (why that exact number). A burn rate of 1 exhausts the
whole 30-day budget in exactly 30 days. A burn rate of 14.4 exhausts it in
30 / 14.4 days, which is about 2 days — equivalently it burns ~2% of the monthly
budget in a single hour (1h is 1/720 of 30 days, times 14.4 is ~2%). That "2% in
an hour" is the Google SRE workbook's chosen page threshold: fast enough to catch
a real outage, high enough that a brief blip does not trip it. The SLOW tier
(~6x over 6h, ANDed with 30m) burns ~5% of the budget in 6 hours — a leak worth a
ticket, not a 3am page. The SHORT window on each tier exists for RESET: because
it holds only a few minutes of data, it returns to normal within minutes of the
burn stopping, so a recovered service stops paging almost immediately instead of
holding the page for the length of the long window.

THE ALERTING PIPELINE — the state machine every rule walks before it ever pages.
A rule re-runs its query every EVALUATION INTERVAL (say 1m). One evaluation
crossing the condition does NOT page: the alert enters PENDING and must stay true
for the entire `for:` duration (say `for: 5m`) before it transitions to FIRING.
`for:` is what suppresses FLAPPING — a metric that crosses and un-crosses the
line every scrape never accumulates enough consecutive true evaluations to fire.
`for:` is distinct from the evaluation interval: the interval is how OFTEN you
look; `for:` is how LONG it must stay bad before you page. Set `for:` too short
and one bad scrape pages you at 3am; set it too long and you learn about the
outage after your customers do.

    query true? --no--> INACTIVE
        | yes
        v
    PENDING --(stayed true for the whole `for:`)--> FIRING --> Alertmanager
        '--(went false before `for:` elapsed)--> INACTIVE  (never paged)

AN ALERT'S IDENTITY IS ITS LABEL SET. Alertmanager keys an alert by the full set
of labels on it, not by the rule name. Change a label value (the `instance`, a
templated `severity`, a `region`) and it becomes a DIFFERENT alert: the old one
resolves and a new one fires and RE-NOTIFIES. This is why you keep the label set
stable and low-cardinality — churning labels manufactures notification noise out
of nothing.

ALERTMANAGER MECHANICS (the part that turns a pile of firing alerts into at most
a few useful notifications):
  - group_by: collapse many firing alerts that share these label values into ONE
    notification. group_by [service] gives one page per service, not one per the
    200 pods. The wrong group_by is the difference between a page and a storm.
  - group_wait (~30s): after the FIRST alert in a brand-new group fires, wait a
    moment so sibling alerts about to fire together land in the SAME notification.
  - group_interval (~5m): the minimum gap before sending an UPDATED notification
    for a group that has gained or lost member alerts.
  - repeat_interval (~4h): how often to RE-SEND a still-firing group so a long
    outage keeps reminding on-call without spamming every evaluation.
  - INHIBITION: a firing alert of one kind SUPPRESSES the alerts it caused. A
    single `ClusterDown` inhibits the 200 `InstanceDown` alerts for that cluster,
    so you get one page about the cluster rather than 200 about its members.
    Inhibition is the mechanical cure for the causal fan-out behind pager storms.
  - SILENCES: time-boxed mutes matched by labels (during a known deploy or
    maintenance window). A growing pile of PERMANENT silences is a smell — it
    usually hides a chronically noisy alert nobody will fix.
  - ROUTING TREE: a tree of label matchers routes each alert to the right
    receiver (team-A Slack, team-B PagerDuty) with per-node group_by and timings.

THE FOUR GOLDEN SIGNALS (Google SRE): LATENCY, TRAFFIC, ERRORS, SATURATION. RED
(Rate, Errors, Duration) is the request-centric cut for services; USE
(Utilization, Saturation, Errors) is the resource-centric cut for machines and
queues. The senior rule that ties them together: alert on SYMPTOMS (user-visible
— error rate, latency, budget burn) and NOT on CAUSES (CPU high, a disk 80%
full). A cause may or may not hurt users; a symptom hurts them by definition.
Cause metrics belong on the dashboard you open AFTER the symptom pages.

PERCENTILES DO NOT AVERAGE. You cannot take the p99 latency of each pod and
average those numbers to get the fleet p99 — the average of percentiles is not a
percentile of anything, it corresponds to no real distribution. The correct
aggregation keeps the histogram BUCKETS per series, SUMS the buckets across
instances, then runs the quantile on the merged buckets:
    histogram_quantile(0.99, sum by (le) (rate(http_latency_bucket[5m])))
Averaging per-instance p99s is a real, common, and confidently-wrong bug; it can
be off by a wide margin whenever pods carry different load or one has a heavy
tail (see demo_averaging_percentiles_is_wrong below).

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
- Dashboards are for DIAGNOSIS, not DETECTION. A human staring at a wall of
  dashboards is NOT monitoring — attention is not a control loop, it lapses and
  it sleeps. Detection is an alert rule that fires without a human; the dashboard
  is where you go to understand WHY once it has fired.
- Don't create an alert for every metric you collect. Coverage is not the count
  of alerts. An alert with no clear action is noise (see the pathologies below).
- Grafana-managed alerting vs Prometheus-native alerting (recording/alerting
  rules in Prometheus + a standalone Alertmanager): prefer Prometheus-native when
  you want alerting to keep working even if Grafana is down and to live as code
  next to the metrics; prefer Grafana alerting when a single rule must span MIXED
  data sources (a SQL table AND Loki logs AND Prometheus) or you want it managed
  in the same UI as the dashboards.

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

MONITOR THE ALERTING SYSTEM ITSELF (the meta-monitoring that separates people
who have run an on-call rotation from people who have only configured one):
  - ALERT VOLUME per week and the ACTIONABLE:NON-ACTIONABLE ratio — the single
    number that tells you whether on-call is being trained to ignore its pager.
  - TIME-TO-ACKNOWLEDGE — a rising TTA is the LEADING indicator of alert fatigue,
    well before someone misses a real page.
  - NUMBER OF SILENCES, especially permanent ones — a growing pile means noisy
    alerts nobody will fix; each is a small hole in your coverage.
  - Rule EVALUATION DURATION and MISSED EVALUATIONS — a rule that times out or
    errors evaluates to nothing and SILENTLY STOPS PAGING. This is the failure
    that looks like "all quiet" until an incident sails through undetected.
  - NOTIFICATION DELIVERY FAILURES — a page Alertmanager tried and failed to
    deliver is worse than no alert, because you believe you are covered.
  - DEAD MAN'S SWITCH — an always-firing "Watchdog" alert wired so that its
    ABSENCE pages you (via a separate, dumb heartbeat check, often a third-party
    like healthchecks.io or a Prometheus watchdog receiver). If the whole
    pipeline breaks — Prometheus down, Alertmanager wedged, network partition —
    no normal alert CAN fire, so the failure is silent. The only safe design is
    one alert whose SILENCE is itself the page. This is the answer to "who
    watches the watchmen?".

THE NAMED PATHOLOGIES (each is a specific failure with a specific cure):
  - THE PAGER STORM / ALERT FATIGUE LOOP. One failure fans out into hundreds of
    alerts (200 pods of a downed cluster each firing InstanceDown); on-call stops
    reading them; the ONE real page gets missed inside the flood. Cures, all
    mechanical: grouping (group_by service, not instance), inhibition
    (ClusterDown suppresses the InstanceDown children it caused), and alerting on
    SYMPTOMS at the service level rather than per-instance causes. Alert fatigue
    is not a discipline problem, it is a design problem.
  - THE FLAPPING ALERT. No `for:` clause, so a metric bouncing across the
    threshold pages on every crossing. Its mirror image is a `for:` set so long
    that you detect the outage only after your customers tweet about it — `for:`
    is a tuning knob balancing false positives against detection lag, not a value
    to leave at the default.
  - THE ALERT WITH NO RUNBOOK AND NO ACTION. If there is nothing for the human to
    DO when it fires, it is not a page — it is a dashboard that texts you at 3am.
    Every paging alert links a runbook that names the action; if you can't write
    the runbook, the alert should be a dashboard panel instead.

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
Q: "How do you alert on an SLO rather than on a raw threshold?"
   Alert on ERROR-BUDGET BURN RATE with a multi-window, multi-burn-rate rule: a
   fast page at ~14.4x over 1h ANDed with 5m, and a slow ticket at ~6x over 6h
   ANDed with 30m. That combination gives fast detection for big outages, slow
   detection for slow leaks, a low false-positive rate (the long window), and a
   quick reset (the short window) once the burn stops.
Q: "Your one outage produced 300 pages. How do you make it one?"
   group_by the service (not the instance) so the 300 collapse into one
   notification; add an INHIBITION rule so the `ClusterDown` alert suppresses the
   per-instance `InstanceDown` alerts it caused; and alert on the SYMPTOM at the
   service level instead of a cause per pod. Grouping and inhibition are the two
   levers, and symptom-level alerting stops the fan-out at the source.
Q: (misconception) "More alerts means better coverage, right?"
   The opposite. Every non-actionable alert trains on-call to ignore its pager,
   so the ONE real page gets missed. Coverage is the set of symptom/SLO alerts
   that are each actionable and runbooked; everything else is a dashboard.
   Measure the actionable ratio and delete alerts that fail it.
Q: "Why can't I just average p99 latency across my pods?"
   Because the average of percentiles is not a percentile — the result maps to
   no real distribution. Aggregate the histogram BUCKETS across pods
   (sum by (le)) and run histogram_quantile on the merged buckets. Averaging
   p99s can be off by a wide margin when pods carry different load or one has a
   heavy tail.
Q: "What is a dead man's switch and why do you need one?"
   An always-firing alert whose ABSENCE pages you, checked by a separate dumb
   heartbeat. If your monitoring pipeline itself dies, no normal alert can fire,
   so the outage is silent. A watchdog whose silence is the page is the only
   thing that catches a broken alerting pipeline.

=============================================================================
IN-PROCESS SIMULATION (a model, NOT real Grafana)
=============================================================================
We model an SLI over a stream of PER-SECOND buckets (each second carries many
requests, like a real service), compute the error budget and burn rate, and
implement the multi-window multi-burn-rate decision. Using per-second buckets
lets a SHORT window still contain enough requests to resolve a small error
ratio AND reset quickly — exactly why real burn-rate alerts use time windows.
We also model the `for:` PENDING->FIRING state machine (flapping suppression),
Alertmanager grouping + inhibition (the pager-storm cure), and histogram-bucket
quantiles (why you cannot average percentiles). Deterministic: the stream is
fixed; windows are slices; states step over a boolean signal; no wall clock,
no net.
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


# --- The `for:` state machine (PENDING -> FIRING; suppresses flapping) ------
# A rule re-runs on an interval. A single breach does NOT page: the alert must
# stay true for `for_evals` consecutive evaluations (the `for:` duration divided
# by the eval interval) before it FIRES. A flapping signal never accumulates the
# run of consecutive true evaluations, so it never pages — that is the point.

@dataclass
class ForStateMachine:
    """Models Grafana/Prometheus `for:`. `for_evals` is how many consecutive
    true evaluations are required before PENDING becomes FIRING. Any false
    evaluation resets the pending run to zero."""
    for_evals: int
    state: str = "inactive"            # "inactive" | "pending" | "firing"
    _consecutive_true: int = 0

    def evaluate(self, condition_true: bool) -> str:
        if condition_true:
            self._consecutive_true += 1
            if self._consecutive_true >= self.for_evals:
                self.state = "firing"
            else:
                self.state = "pending"
        else:
            self._consecutive_true = 0     # any miss resets the pending timer
            self.state = "inactive"
        return self.state


def run_for_machine(for_evals: int, signal: list[bool]) -> list[str]:
    """Feed a per-evaluation boolean signal through the machine; return the
    state after each evaluation."""
    m = ForStateMachine(for_evals=for_evals)
    return [m.evaluate(x) for x in signal]


# --- Alertmanager: grouping + inhibition (a page, not a pager storm) --------

@dataclass
class FiringAlert:
    """A firing alert. Its IDENTITY is its full label set, not its name — change
    a label value and Alertmanager treats it as a different alert."""
    alertname: str
    labels: dict


@dataclass
class InhibitionRule:
    """A firing alert matching `source_alertname` SUPPRESSES firing alerts
    matching `target_alertname` that share the label values named in `equal`.
    The canonical rule: a ClusterDown inhibits the InstanceDown alerts for the
    same cluster."""
    source_alertname: str
    target_alertname: str
    equal: list[str]


def apply_inhibition(alerts: list[FiringAlert],
                     rules: list[InhibitionRule]) -> list[FiringAlert]:
    """Drop target alerts inhibited by a present source alert (same `equal`
    labels). Returns the alerts that survive to be notified."""
    kept: list[FiringAlert] = []
    for a in alerts:
        inhibited = False
        for r in rules:
            if a.alertname != r.target_alertname:
                continue
            # is there a firing SOURCE alert sharing the `equal` label values?
            for src in alerts:
                if src.alertname != r.source_alertname:
                    continue
                if all(src.labels.get(k) == a.labels.get(k) for k in r.equal):
                    inhibited = True
                    break
            if inhibited:
                break
        if not inhibited:
            kept.append(a)
    return kept


def group_notifications(alerts: list[FiringAlert],
                        group_by: list[str]) -> dict[tuple, list[FiringAlert]]:
    """Collapse alerts into notification groups keyed by the group_by label
    values. Each group becomes exactly ONE notification."""
    groups: dict[tuple, list[FiringAlert]] = {}
    for a in alerts:
        key = tuple(a.labels.get(k) for k in group_by)
        groups.setdefault(key, []).append(a)
    return groups


# --- Histograms: why you cannot average percentiles ------------------------
# A histogram is a set of CUMULATIVE buckets (le, count): "count observations
# were <= le". The q-th quantile is the value at rank q*total; you find the
# bucket that contains that rank and interpolate within it. To aggregate across
# instances you SUM the per-le counts and THEN quantile — you never average the
# per-instance p99s (that is a number for no distribution at all).

Histogram = list[tuple[float, int]]   # [(le, cumulative_count)], last le == inf


def histogram_quantile(q: float, buckets: Histogram) -> float:
    """Prometheus-style quantile over cumulative buckets sorted ascending by le
    with a final le == inf. Linear interpolation within the containing bucket."""
    if not buckets:
        return 0.0
    total = buckets[-1][1]
    if total == 0:
        return 0.0
    rank = q * total
    prev_le, prev_count = 0.0, 0.0
    for le, count in buckets:
        if count >= rank:
            if le == float("inf"):
                return prev_le          # can't interpolate the open top bucket
            if count == prev_count:
                return le
            frac = (rank - prev_count) / (count - prev_count)
            return prev_le + (le - prev_le) * frac
        prev_le, prev_count = le, count
    return buckets[-1][0]


def merge_histograms(hists: list[Histogram]) -> Histogram:
    """Sum cumulative counts per le across instances (they share le bounds).
    This is the `sum by (le)` a correct fleet quantile needs."""
    les = [le for le, _ in hists[0]]
    return [(le, sum(h[i][1] for h in hists)) for i, le in enumerate(les)]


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


def demo_for_duration_suppresses_flapping() -> None:
    """`for:` requires N consecutive true evaluations. A flapping signal never
    reaches FIRING; a sustained breach does."""
    # eval interval 1m, `for: 3m` => 3 consecutive true evals to fire.
    flapping = [True, False, True, False, True, False]
    states = run_for_machine(for_evals=3, signal=flapping)
    assert "firing" not in states, states       # never 3 in a row => no page

    sustained = [True, True, True, True]
    states2 = run_for_machine(for_evals=3, signal=sustained)
    assert states2 == ["pending", "pending", "firing", "firing"], states2
    print("[ok] `for:` suppresses flapping; fires only on a sustained breach")


def demo_multiwindow_burn_rate_alert() -> None:
    """Fast burn pages quickly (both windows hot); a slow leak does NOT page;
    and once the burn stops the SHORT window makes the fast page reset."""
    rules = default_rules()
    # Fast, large outage: 5% errors (50x budget) fills both windows => PAGE.
    fast = make_stream(120, error_ratio=0.05)
    fnames = {f["name"] for f in evaluate_burn_alerts(fast, 0.999, rules)}
    assert "fast-burn" in fnames, fnames

    # Slow leak: 0.4% (4x budget) is above the 3x ticket but below the 14.4x
    # page — a ticket, not an overnight page.
    slow = make_stream(400, error_ratio=0.004)
    snames = {f["name"] for f in evaluate_burn_alerts(slow, 0.999, rules)}
    assert "fast-burn" not in snames and "slow-burn" in snames, snames

    # Burn stopped: long window still hot, short window recovered => reset.
    recovered = [(0, 1000)] * 55 + [(1000, 1000)] * 10
    rnames = {f["name"] for f in evaluate_burn_alerts(recovered, 0.999, rules)}
    assert "fast-burn" not in rnames, rnames
    print("[ok] multi-window burn rate: fast pages, slow tickets, short window resets")


def demo_inhibition_collapses_a_pager_storm() -> None:
    """One ClusterDown + 200 InstanceDown. Inhibition drops the 200; grouping
    yields ONE notification instead of 201 — a page, not a pager storm."""
    cluster = "us-east-1"
    instance_alerts = [
        FiringAlert("InstanceDown", {"cluster": cluster, "instance": f"pod-{i}"})
        for i in range(200)
    ]
    cluster_alert = FiringAlert("ClusterDown", {"cluster": cluster})
    firing = instance_alerts + [cluster_alert]
    assert len(firing) == 201

    rule = InhibitionRule("ClusterDown", "InstanceDown", equal=["cluster"])
    after = apply_inhibition(firing, [rule])
    assert len(after) == 1 and after[0].alertname == "ClusterDown", after

    groups = group_notifications(after, group_by=["cluster"])
    assert len(groups) == 1, groups             # one page, not a 201-page storm
    print("[ok] inhibition + grouping: 201 firing alerts => 1 notification")


def demo_averaging_percentiles_is_wrong() -> None:
    """Averaging per-instance p99s != the true global p99 from merged buckets."""
    # le boundaries in seconds; counts are CUMULATIVE. Two pods with very
    # different latency profiles under the SAME bucket layout.
    les = [0.01, 0.05, 0.1, 0.5, 1.0, float("inf")]
    fast: Histogram = list(zip(les, [10, 990, 995, 999, 1000, 1000]))  # fast pod
    slow: Histogram = list(zip(les, [0, 100, 200, 500, 900, 1000]))    # tail-heavy

    p99_fast = histogram_quantile(0.99, fast)
    p99_slow = histogram_quantile(0.99, slow)
    avg_of_p99s = (p99_fast + p99_slow) / 2

    true_global = histogram_quantile(0.99, merge_histograms([fast, slow]))

    assert abs(avg_of_p99s - true_global) > 0.05, (avg_of_p99s, true_global)
    print(f"[ok] avg(p99)={avg_of_p99s:.3f}s != true global p99={true_global:.3f}s "
          f"(you cannot average percentiles)")


def main() -> None:
    demo_error_budget_math()
    demo_burn_rate()
    demo_healthy_no_page()
    demo_fast_burn_pages()
    demo_short_window_resets_page()
    demo_slow_burn_tickets()
    demo_for_duration_suppresses_flapping()
    demo_multiwindow_burn_rate_alert()
    demo_inhibition_collapses_a_pager_storm()
    demo_averaging_percentiles_is_wrong()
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
# - Our `for:` machine counts consecutive true EVALUATIONS; real Alertmanager
#   tracks a wall-clock ActiveAt timestamp and fires once (now - ActiveAt) >=
#   the `for:` duration, which behaves the same but survives irregular scrape
#   intervals. Real inhibition/grouping also handle resolved alerts, group_wait
#   timers, and repeat_interval, none of which we model.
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
# - `for:` (PENDING before FIRING) suppresses flapping; it is NOT the evaluation
#   interval. Too short pages on one bad scrape; too long detects after the user.
# - An alert's identity is its LABEL SET: churning a label resolves one alert and
#   re-notifies as a new one. group_by + inhibition turn a 201-alert fan-out into
#   one page; a dead man's switch catches the pipeline dying silently.
# - You cannot average p99 across pods: sum the histogram buckets by le, THEN
#   run histogram_quantile. Averaging percentiles is a confidently-wrong bug.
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
# - Prometheus docs, "Alertmanager" — group_by / group_wait /
#   group_interval / repeat_interval, inhibition rules, and silences,
#   the mechanics modeled in apply_inhibition/group_notifications —
#   https://prometheus.io/docs/alerting/latest/alertmanager/
# - Prometheus docs, "Querying: histogram_quantile" — why quantiles are
#   computed from summed le buckets, not from averaged percentiles —
#   https://prometheus.io/docs/prometheus/latest/querying/functions/#histogram_quantile
# =============================================================================

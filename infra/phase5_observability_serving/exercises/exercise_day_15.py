"""
Exercise — Day 15: Grafana, SLOs & burn-rate alerting

=============================================================================
QUIZ
=============================================================================
Q1. What is an error budget for a 99.9% SLO over a window, in percentage terms?
Q2. What does "burn rate" mean, and why alert on it instead of a raw error-rate
    threshold?
Q3. Why use MULTIPLE windows (e.g. fast 5m + slow 1h) for burn-rate alerts?
Q4. WHEN NOT to page: give an example of a symptom you'd make a ticket, not a page.
Q5. WHAT TO MONITOR to avoid alert fatigue — what distinguishes a good page?

--- ANSWERS ---
A1. 100% - 99.9% = 0.1% of requests may error. That 0.1% is the budget.
A2. Burn rate = how fast you're consuming the error budget relative to "spend it
    evenly over the window" (rate 1 = exactly on pace to exhaust it at window end).
    Alerting on burn rate ties the page to budget impact, not an arbitrary %.
A3. A fast window catches sudden severe outages quickly; a slow window catches
    slow leaks without paging on a brief blip. Requiring BOTH to fire cuts noise.
A4. A slow burn (e.g. 14.4x is fast->page, but ~1-2x sustained) -> a ticket to
    fix this week, not a 3am page. Also anything with budget still healthy.
A5. A good page is symptom-based (user-facing SLO impact), actionable, and urgent.
    Cause-based/flappy/non-actionable alerts create fatigue and get ignored.

=============================================================================
TASK: implement `burn_rate` and `should_page` (multi-window). Fill the stubs.
=============================================================================
"""
from __future__ import annotations


def burn_rate(good: int, total: int, slo: float) -> float:
    """Observed error ratio divided by the error budget (1 - slo).

    good = successful requests, total = all requests, slo e.g. 0.999.
    Return 0.0 if total == 0. burn_rate 1.0 == spending budget exactly on pace.
    """
    # TODO(you)
    raise NotImplementedError


def should_page(fast: tuple[int, int], slow: tuple[int, int], slo: float,
                threshold: float = 14.4) -> bool:
    """Page only if BOTH the fast and slow windows exceed the burn threshold.

    fast/slow are (good, total) tallies for the two windows.
    """
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================
def _burn_rate(good, total, slo):
    if total == 0:
        return 0.0
    err = (total - good) / total
    budget = 1.0 - slo
    return err / budget if budget > 0 else 0.0


def _should_page(fast, slow, slo, threshold=14.4):
    return (_burn_rate(*fast, slo) >= threshold
            and _burn_rate(*slow, slo) >= threshold)


# =============================================================================
# TESTS
# =============================================================================
def tests() -> None:
    # 99.9% SLO, budget = 0.001. 1% errors -> burn = 0.01/0.001 = 10x.
    assert abs(_burn_rate(990, 1000, 0.999) - 10.0) < 1e-9
    assert _burn_rate(0, 0, 0.999) == 0.0
    # Fast burn in both windows -> page.
    assert _should_page((80, 1000), (800, 10000), 0.999) is True   # 20x both
    # Fast blip but slow window healthy -> no page.
    assert _should_page((80, 1000), (9999, 10000), 0.999) is False

    for arg in [((80, 1000), (800, 10000), 0.999)]:
        try:
            assert should_page(*arg) == _should_page(*arg)
        except NotImplementedError:
            pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")

"""
Day 5: Bayes' Theorem — Updating Beliefs on Evidence
====================================================

Bayes' theorem is the single most-tested probability idea at quant firms because
it exposes whether you can reason about *conditional* probability under a base
rate:

    P(H | E) = P(E | H) * P(H) / P(E)

    posterior = likelihood * prior / evidence

where P(E) = P(E|H)P(H) + P(E|¬H)P(¬H) by the law of total probability. In words:
your updated belief in hypothesis H after seeing evidence E is the prior times
how well H predicts E, normalized.

The canonical trap is the **base-rate fallacy**. A disease affects 1 in 1000. A
test is 99% accurate (99% true-positive, 99% true-negative). You test positive.
Intuition screams "99% chance I'm sick." Bayes says otherwise, because the 999
healthy people generate ~10 false positives that swamp the ~1 true positive:

    P(sick | +) = (0.99 * 0.001) / (0.99 * 0.001 + 0.01 * 0.999) ≈ 0.09

Only ~9%. The prior (base rate) dominates when the disease is rare. Optiver, SIG,
Jane Street, and Citadel all ask a version of this — usually phrased as a
trading-signal problem ("your model flags a trade as profitable with 95%
accuracy, but only 2% of trades are actually profitable...").

A clean mental technique is **natural frequencies**: instead of probabilities,
imagine 100,000 people, flow them through the tree, and count. It sidesteps the
formula and the intuition trap at once.

Monty Hall is the same idea: the host's action is *evidence* that updates your
belief. Switching wins 2/3 because the host's choice is not independent of where
the car is.

What you will be able to do after this lesson:
    - Apply Bayes' theorem and compute the evidence via total probability.
    - Beat the base-rate fallacy with natural frequencies.
    - Explain Monty Hall as a Bayesian update.

Interview checkpoints:
    - "Disease 1/1000, test 99% accurate, you test positive — P(sick)?" (~9%)
    - "Monty Hall — should you switch? Why exactly?" (yes, 2/3)
    - "Your signal is right 90% of the time but only fires on 5% of real moves —
      given it fired, P(real move)?"
"""


def bayes(prior, likelihood, false_positive_rate):
    """
    P(H | E) with:
      prior            = P(H)
      likelihood       = P(E | H)         (true positive rate)
      false_positive_rate = P(E | not H)
    Evidence P(E) = likelihood*prior + false_positive_rate*(1-prior).
    """
    evidence = likelihood * prior + false_positive_rate * (1 - prior)
    return likelihood * prior / evidence


def natural_frequencies(population, prevalence, tpr, tnr):
    """
    Same computation via counts (the interview-friendly method). Returns a dict
    with the 2x2 table and the posterior P(sick | positive).
    """
    sick = population * prevalence
    healthy = population - sick
    true_pos = sick * tpr
    false_neg = sick * (1 - tpr)
    true_neg = healthy * tnr
    false_pos = healthy * (1 - tnr)
    posterior = true_pos / (true_pos + false_pos)
    return {
        "true_pos": true_pos, "false_pos": false_pos,
        "false_neg": false_neg, "true_neg": true_neg,
        "posterior_sick_given_pos": posterior,
    }


def monty_hall_switch_prob():
    """P(win | switch). Enumerate: car behind door 1/2/3, you pick door 1."""
    wins_switch = 0
    trials = 0
    for car in (1, 2, 3):
        pick = 1                       # WLOG you always pick door 1
        # Host opens a non-car, non-pick door; you switch to the remaining door.
        host_options = [d for d in (1, 2, 3) if d != pick and d != car]
        for host in host_options:
            switch_to = next(d for d in (1, 2, 3) if d != pick and d != host)
            wins_switch += (switch_to == car)
            trials += 1
    return wins_switch / trials


def demo_disease_test():
    print("Demo 1: base-rate fallacy — rare disease, accurate test")
    p = bayes(prior=0.001, likelihood=0.99, false_positive_rate=0.01)
    print(f"  Bayes: P(sick | +) = {p:.4f}  (~9%, not 99%)")
    nf = natural_frequencies(100_000, 0.001, tpr=0.99, tnr=0.99)
    print(f"  Natural frequencies over 100,000 people:")
    print(f"    true positives  = {nf['true_pos']:.0f}")
    print(f"    false positives = {nf['false_pos']:.0f}")
    print(f"    P(sick | +) = {nf['true_pos']:.0f}/"
          f"({nf['true_pos']:.0f}+{nf['false_pos']:.0f}) "
          f"= {nf['posterior_sick_given_pos']:.4f}")


def demo_signal():
    print("Demo 2: trading-signal framing")
    # Signal fires with 90% TPR; only 5% of trades are real; 10% false-positive.
    p = bayes(prior=0.05, likelihood=0.90, false_positive_rate=0.10)
    print(f"  Signal fired. P(real move | fired) = {p:.3f}")
    print(f"  Even a 'good' signal is unreliable when real moves are rare.")


def demo_monty_hall():
    print("Demo 3: Monty Hall as a Bayesian update")
    print(f"  P(win | switch) = {monty_hall_switch_prob():.4f}  (2/3)")
    print(f"  P(win | stay)   = {1 - monty_hall_switch_prob():.4f}  (1/3)")
    print("  The host's choice is EVIDENCE — not independent of the car's door.")


if __name__ == "__main__":
    print("Day 5: Bayes' Theorem — Updating Beliefs on Evidence")
    print("=" * 72)
    demo_disease_test(); print()
    demo_signal(); print()
    demo_monty_hall()

    print("\nKEY TAKEAWAYS")
    print("-" * 72)
    print("""  1. posterior = likelihood * prior / evidence; evidence via total prob.
  2. Base-rate fallacy: a rare condition + an accurate test still yields a low
     posterior, because false positives from the large healthy group dominate.
  3. Natural frequencies (imagine 100,000 people, count the tree) beat both the
     formula and the intuition trap — use them out loud.
  4. Monty Hall: switch, win 2/3 — the host's action updates your belief.""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia, "Bayes' theorem" — posterior = likelihood * prior / evidence,
#   with the medical-test worked example —
#   https://en.wikipedia.org/wiki/Bayes%27_theorem
# - Wikipedia, "Base rate fallacy" — why a rare condition plus an accurate
#   test still yields a low posterior —
#   https://en.wikipedia.org/wiki/Base_rate_fallacy
# - Wikipedia, "Monty Hall problem" — the switch-wins-2/3 result framed as a
#   Bayesian update — https://en.wikipedia.org/wiki/Monty_Hall_problem
# =============================================================================

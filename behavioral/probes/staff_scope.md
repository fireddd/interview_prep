# Probe Bank — Staff Scope & Ownership

The axis behind every senior-vs-staff calibration: **how big was the thing you
actually owned, and would it have happened without you?** Interviewers here are
listening for altitude — decisions, blast radius, org-level consequences — and
they downgrade answers that stay at the code layer no matter how good the code
was.

## The answer structure for scope questions

Every answer in this category should carry four layers, in roughly this order:

1. **The system and its blast radius** — who/what depended on it (merchants,
   revenue, teams, other engineers' velocity). One sentence, quantified.
2. **What was YOURS** — the decisions only you were positioned to make; the
   one-way doors. Distinguish explicitly from what you executed and what you
   delegated.
3. **The judgment call** — one decision with a real alternative, and why you
   chose as you did. Scope without judgment reads as being in the right place.
4. **The org-level residue** — what outlived the project: the standard, the
   platform, the practice, the people who grew.

Anti-pattern: narrating a timeline ("first we, then we, then we"). Scope
answers are structured by *decisions*, not chronology.

## The questions

Primary story mapping in parentheses; every question should be answerable by
at least one drafted story.

- "What's the largest thing you've owned end-to-end?" (01 SDK; 03 Epoch)
- "Tell me about a time your work affected teams beyond your own." (03 Epoch —
  org-wide standards; 01/10 SDK family)
- "What's a decision you made that your company still lives with?" (01 — the
  public API surface; 05 — the action contract)
- "Describe a time you were responsible for something you couldn't personally
  do all of." (10 mentorship; 02 DR drill)
- "What's the difference between what a senior and a staff engineer would have
  done in your last project?" (any — but answer with the *decision altitude*
  contrast, not a leveling-guide recital)
- "Tell me about a time you identified a problem no one asked you to solve."
  (04 RBAC; 03 — missing logs)
- "How did you decide what NOT to do?" (06 browser agent scoping; see
  prioritization_tradeoffs.md)
- "Walk me through the blast radius if your system failed for an hour." (01,
  02, 03 — have the honest failure-impact picture for each)
- "What have you built that's still running without you?" (01, 03 — the
  residue layer)
- "When did you last change how your *organization* worked, not just your
  team?" (03 — structural reforms + missing-logs fix)

## Drill notes

- For each question above, say the answer out loud and check: did the first
  30 seconds establish blast radius and MY-decision framing? If the first 30s
  was project setup, restart.
- Rehearse the **"would it have happened without you?"** follow-up for every
  story — it's the standard level-2 probe on all of these. The honest strong
  answer names the specific counterfactual: "the SDK would have been built
  eventually; the compatibility policy and the one-family design contract are
  the parts that were me."
- Beware the modesty failure AND the credit failure: "we" for everything reads
  as passenger; "I" for everything reads as untrustworthy. The fix is the
  explicit decided/executed/delegated split — it lets you use "I" precisely.

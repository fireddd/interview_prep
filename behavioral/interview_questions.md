# Interview Questions — Behavioral & Fit (Master Probe List)

_Firm-attributed questions are representative of the firm's STYLE, not
verbatim; story numbers point to `story_bank/` files, probe banks to
`probes/`. Use with the cold-start drill in `rehearsal_protocol.md`: random
question → 10 seconds to map → 2-minute answer._

## Ownership & scope

- "What's the largest thing you've owned end-to-end, and what was the blast radius?" — Uber (Story 01, 03; probes/staff_scope)
- "Tell me about something you built that's still running without you." — Databricks (01, 03)
- "What's a decision you made that your company still lives with?" — Uber staff (01 — API surface; 05 — action contract)
- "Tell me about a time you saw a problem nobody assigned you and fixed it." — Databricks (04 RBAC; 03 missing-logs)
- "Walk me through the business impact of your most important project — and how the number was measured." — Uber (01; the attribution thread)
- "Would that project have happened without you? What specifically was you?" — any staff loop (all stories — the counterfactual drill in probes/staff_scope)

## Architecture & technical leadership

- "Tell me about a system you redesigned. How did you justify work with no feature output?" — Databricks (05 Actions Hub)
- "Describe a technical decision where you were wrong about the design." — Uber (05 Thread C; 09)
- "How do you approach a migration where the old system is live and money-touching?" — Uber / DE Shaw (03 Epoch; 02 Mahape)
- "What's the hardest API-design decision you've made, knowing external users would depend on it forever?" — Databricks (01)
- "Tell me about building something with no playbook to follow." — Databricks / HRT (06 browser agent)

## Operational leadership & pressure

- "Tell me about a time you led during a high-stakes operational event." — Uber (02 DR drill)
- "You coordinated people who didn't report to you, live, under time pressure. What did that actually look like?" — Uber (02)
- "How do you think about production risk in systems that move money?" — DE Shaw / HFT (02, 03, 07 — mid-based kill switches, reconciliation, abort criteria)
- "Markets don't pause. Tell me how you operate when something is on fire." — Optiver / IMC (02, HFT-cut per firm_specific/hft.md)

## Influence & collaboration

- "Tell me about influencing a decision owned by a team you had no authority over." — Uber staff (04; 03) (probes/cross_team_influence)
- "How did you get maintainers of an open-source project to accept your design?" — Databricks (04 RBAC)
- "How do you drive adoption of a platform teams didn't ask for?" — Uber (03 — epoch-cli + standards)
- "Tell me about earning trust from a counterpart whose job is to say no." — any (02 SREs; 07 Valuation Control)
- "Tell me about a time your influence attempt failed." — Uber staff (`[FILL]` — see cross_team_influence bank)

## Conflict & disagreement

- "Tell me about a serious disagreement with a peer. What was their strongest argument?" — Uber (08 `[FILL]`) (probes/conflict)
- "Tell me about disagreeing with your manager." — Uber (`[FILL]` — needs distinct incident)
- "Tell me about committing to a decision you disagreed with." — Databricks (08 — the commit beat)
- "When were you last completely wrong about something you were confident about — and how fast did you flip?" — Optiver / HRT (09, HFT-cut)
- "Have you ever escalated over someone's head?" — any (08; 02 — pre-agreed path)

## Failure & self-awareness

- "Tell me about your biggest failure. What did it cost, in numbers?" — Uber (09 `[FILL]`) (probes/failure)
- "Tell me about shipping something that broke for real users." — Databricks (09 or the smaller shipped-bug incident `[FILL]`)
- "What's your biggest weakness — and what would your last manager say it is?" — any (probes/failure — consistency pair)
- "Tell me about the hardest feedback you've ever received." — Databricks (`[FILL]`)
- "What's a decision you'd take back?" — any (09)

## Mentorship & growing others

- "Have you managed or grown anyone? Prove it without a title." — Uber staff (10 mentorship)
- "Tell me about a mentee's decision you disagreed with but accepted." — Databricks (10 — the letting-go beat)
- "Tell me about the person you mentored who struggled most." — Uber (10 Thread C `[FILL]`)
- "How do you scale yourself off the critical path?" — staff loops (10 — artifacts over availability)

## Prioritization & judgment

- "Tell me about sacrificing quality for speed — or refusing to." — Uber (03, 06) (probes/prioritization_tradeoffs)
- "How did you justify platform work over features — and what metric did you commit to beforehand?" — Databricks (05)
- "Tell me about a risk you consciously accepted." — DE Shaw (02, 03)
- "Two stakeholders wanted opposite things from you. Go." — any (07; 01)
- "Tell me about killing something you'd invested in." — any (`[FILL]`)
- "Knowing the outcome, was it the right call?" — the universal level-3 (all trade-off stories — decision quality vs outcome quality)

## Narrative, motivation & fit

- "Tell me about yourself." — every round of every loop (probes/tell_me_about_yourself — 90s, four beats)
- "What have you been doing since Zamp?" — guaranteed, every screen (Story 11 — reflexive, 90s)
- "Why did you leave Zamp / PhonePe / Morgan Stanley?" — any (probes/why_leave_why_us — verbatim-stable sentences)
- "Why us? Why now?" — any (firm turn sentences + Story 11's close)
- "You've crossed three industries — are you a generalist who'll leave in two years?" — any (the throughline thesis; 11)
- "Where do you see yourself in five years?" — any (probes/why_leave_why_us)
- "Why trading? And you left finance once — why won't you leave again?" — Optiver / IMC / HRT / Jump (firm_specific/hft.md — the lineage + matching engine)
- "Is this about the money?" — HFT (firm_specific/hft.md — the honest structure, then stop talking)
- "Sharpe 4 pre-cost — at what turnover, and what did costs do to it?" — any quant-literate interviewer (hft.md `[VERIFY]` — know this cold before citing the number)
- "Pick one valuation adjustment and teach it to me." — DE Shaw / HFT (07 Thread A — one adjustment at full depth)
- "What did fourteen months working alone teach you about how you work?" — any (11 Thread C)

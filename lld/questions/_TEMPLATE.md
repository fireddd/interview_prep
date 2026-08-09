# <Problem Name>

> **Level:** SDE-1 / SDE-2 / SDE-3
> **Time budget:** 90 min
> **Themes:** <concurrency, state machines, strategy selection, …>

---

## 1. Scenario

Narrative framing. Who is the user, what breaks today, why this system needs to exist.
Two or three paragraphs. Enough that the requirements below feel motivated rather than arbitrary.

---

## 2. Functional requirements

Numbered, individually testable. Each one should map to at least one assertion.

- **F1.** …
- **F2.** …

---

## 3. Non-functional requirements & constraints

- **N1.** …
- **N2.** …

---

## 4. Explicitly out of scope

State these so you don't burn time. In a real interview, these are what you'd confirm in the
clarifying-questions phase.

- …

---

## 5. Required public API

The exact surface your implementation must expose. Signatures are binding — a harness will call
these. Internal structure is entirely yours.

```python
# signatures with full type hints, docstrings stating contract + raised exceptions
```

---

## 6. Domain invariants

Properties that must hold after *every* public operation, including under concurrency.
These are what a reviewer probes.

- **I1.** …

---

## 7. Concurrency requirements

Threading model, what must be atomic, what may be eventually consistent, which operations
must not block which others.

---

## 8. Worked example

A concrete call sequence with exact expected output. Copy-pasteable as a smoke test.

---

## 9. Expectations by level

What separates a pass from a strong hire. Written as observable behaviours, not adjectives.

### SDE-1 — baseline
### SDE-2 — expected
### SDE-3 — differentiators

---

## 10. Follow-ups the interviewer will ask

Extensions you should be able to *describe* even if you don't implement them. Each should be
cheap to add if your design is right, expensive if it isn't — that's the point of the question.

---

## 11. Anti-patterns / common failure modes

Specific mistakes seen on this problem, and why each one costs you.

---

## 12. Self-review rubric

| Dimension | Weight | 0 | 1 | 2 |
|---|---|---|---|---|

---

## 13. Design hints

<details>
<summary>Spoilers — open only after your first attempt</summary>

Patterns that fit and why. Not a solution.

</details>

# Interview Questions — phase3_probability_foundations

_Firm-attributed probability questions. Conditional probability and Bayes are asked at nearly every quant firm. Days 4-5 prepare these._

- "Two dice. P(sum = 7)? P(at least one 6)? P(sum ≥ 10)?" — Optiver (Day 4)
- "A family has two children, at least one is a boy. Probability both are boys?" — Jane Street (Day 4)
- "Disease affects 1 in 1000. Test is 99% accurate. You test positive — what's the probability you're actually sick?" — SIG / Citadel (Day 5)
- "Explain the difference between P(A|B) and P(B|A). When are they equal?" — Jane Street (Day 4-5)
- "Monty Hall: three doors, host opens a goat, do you switch? Prove it." — Optiver / Five Rings (Day 5)
- "You draw two cards from a deck. P(both aces)?" — IMC (Day 4)
- "A signal flags trades as profitable with 90% accuracy, but only 5% of trades are truly profitable. Given a flag, P(profitable)?" — DE Shaw (Day 5)
- "Flip a fair coin until you get heads. P(you flipped an even number of times)?" — Jane Street (Day 4)
- "Three events, each probability 1/2, pairwise independent but not mutually independent — construct them." — Two Sigma (Day 4)
- "P(A ∪ B) if P(A)=0.6, P(B)=0.5, and A,B independent?" — Akuna (Day 4)
- "You roll two dice. Given the sum is even, P(you rolled doubles)?" — Optiver (Day 4)
- "There are 3 coins: one fair, one two-headed, one two-tailed. You pick one, flip heads. P(it's the two-headed coin)?" — SIG (Day 5)
- "A test has a 5% false-positive rate and catches 100% of true cases. If 1% of the population has the condition, what fraction of positives are real?" — Jump (Day 5)
- "I have two kids. One is a boy born on a Tuesday. P(both boys)?" — Jane Street (Day 4-5)
- "You're 80% sure a coin is fair vs two-headed. You flip 3 heads. Now how sure are you it's two-headed?" — Five Rings (Day 5)
- "P(at least one shared birthday among 30 people)?" — DRW (Day 4)
- "Can two events with positive probability be both mutually exclusive and independent?" — IMC (Day 4) (no — exclusivity forces P(A∩B)=0, but independence needs P(A)P(B)>0)
- "Urn A holds 2 red, 3 blue; urn B holds 4 red, 1 blue. Pick an urn at random, draw one ball. P(red)?" — Optiver (Day 4) (law of total probability: ½·⅖ + ½·⅘ = 0.6)
- "Deal a well-shuffled deck one card at a time. P(the 10th card dealt is an ace)?" — Citadel Securities (Day 4) (by symmetry every position is alike: 4/52 = 1/13)
- "If A and B are independent, prove Aᶜ and B are also independent." — Jane Street (Day 4) (P(Aᶜ∩B)=P(B)−P(A)P(B)=P(Aᶜ)P(B))
- "Flip a fair coin 4 times. Given exactly two heads appeared, P(the first flip was heads)?" — SIG (Day 4) (favorable C(3,1)=3 over C(4,2)=6 → 1/2)
- "Prior odds a coin is biased are 1:3. The evidence you saw is 4× more likely under 'biased.' Posterior odds and probability?" — Two Sigma (Day 5) (odds form: 4:3 → 4/7)
- "A box is fair (p=0.5) or biased (p=0.7), equal prior. You observe H, H, T. Posterior P(biased)?" — DRW (Day 5) (likelihoods .5³=.125 vs .7²·.3=.147 → .147/.272 ≈ 0.54)
- "A test has 95% sensitivity, 90% specificity, prevalence 2%. Given a negative result, P(actually healthy)?" — HRT (Day 5) (negative predictive value: .98·.90 / (.98·.90 + .02·.05) ≈ 0.9989)

**Habit to build:** for any "given X" question, shrink the sample space to X and recount. For any "how accurate is this positive result" question, reach for Bayes / natural frequencies — never trust the raw accuracy number.

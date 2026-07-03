# Interview Questions — phase6_testing

_LLD curriculum. Firm-attributed questions for the testing phase, covering unit testing, mocking, test doubles, TDD, coverage, and SOLID review. Day numbers point to the content/exercise file that prepares you for each question._

- "What's the difference between a mock, a stub, a spy, and a fake? Give a concrete case where using a mock instead of a fake makes a test worse." — Google (Day 47)
- "Walk me through the red-green-refactor cycle. What does the 'refactor' step buy you that writing correct code first does not?" — Amazon (Day 47)
- "You have a class that calls an external payment API. How do you unit-test it without hitting the network? Show how `patch` and dependency injection differ as approaches." — Stripe (Day 47)
- "When should you assert on interactions (`assert_called_with`) versus asserting on state? What's the failure mode of over-verifying calls?" — Microsoft (Day 47)
- "Explain `Mock(spec=...)`. Why is a spec'd mock safer than a bare `Mock()` when the real dependency's interface changes?" — Atlassian (Day 47)
- "Your test suite is 95% line-coverage but a bug still shipped. What kinds of bugs does line coverage miss, and what would you measure instead?" — Meta (Day 47)
- "Design a parametrized test for a pricing function with 20 edge cases. How do you keep one failing case from hiding the others?" — Jane Street (Day 47)
- "How do you test that a function raises the right exception with the right message? Why is asserting on the message sometimes a bad idea?" — Amazon (Day 47)
- "What is a flaky test? Name three common causes and how test doubles help remove them." — Google (Day 47)
- "Given a 300-line `OrderManager` class, run a SOLID review. Which principle is it most likely violating and how would you split it?" — Microsoft (Day 48)
- "How would you use the Liskov Substitution Principle as a *testing* strategy — i.e., write one test that must pass for every subclass?" — Optiver (Day 48)
- "Your teammate injects dependencies through the constructor 'because it's testable.' When is dependency injection over-engineering, and how does that show up at review time?" — Atlassian (Day 48)
- "A market-data normalizer has an `if/elif` chain over 12 exchange types. Which SOLID principle does this smell violate, and how does refactoring it change the test suite?" — Jane Street (Day 48)
- "You're reviewing a low-latency component where a colleague mocked out the clock and the queue. How do you decide the mocks still reflect real behavior, and what integration test backstops them?" — Optiver (Day 47, 48)

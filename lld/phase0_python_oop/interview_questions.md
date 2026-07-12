# Interview Questions — phase0_python_oop

_LLD curriculum. Firm-attributed questions for the Python object-model phase. Day numbers point to the content/exercise file (Days 1-6) that prepares you for each question._

- "In Python, `self` is an explicit first parameter, not a keyword. Why did the language designers choose that, and what does it let you do that Java's implicit `this` can't?" — Google (Day 1)
- "You set `Dog.species = 'Wolf'` after creating two instances. What do the instances now report and why? Explain class vs instance attribute lookup." — Amazon (Day 1)
- "What's the difference between `@staticmethod`, `@classmethod`, and an instance method? Give a real use for a classmethod as an alternative constructor." — Atlassian (Day 1)
- "Python has no `private` keyword. How do you signal 'internal', and what does the double-underscore prefix actually do at runtime?" — Microsoft (Day 1)
- "Explain `__repr__` vs `__str__`. Which one should every class implement, and what's the ideal contract for `__repr__`?" — Stripe (Day 2)
- "Implement `__eq__` and `__hash__` for a value object so instances work correctly as dict keys and set members. What breaks if you define `__eq__` but not `__hash__`?" — Optiver (Day 2)
- "Make a class that supports `len(obj)`, `obj[i]`, `for x in obj`, and `x in obj`. Which dunder does each map to, and what's the minimum set for iteration?" — Uber (Day 2)
- "You want `a + b` and `a < b` on your own type. Which dunders, and what should `__add__` return when the operand type is wrong?" — Jane Street (Day 2)
- "Making an instance callable via `__call__` — give a real case where a stateful callable object beats a plain function, and how does that let you build a configurable strategy or a decorator that carries state?" — Airbnb (Day 2)
- "When should a plain attribute become a `@property`? Show adding validation to a setter without changing any existing call site." — Flipkart (Day 3)
- "Compare `@dataclass` to a hand-written class. What do `frozen=True` and `eq=True` generate for you, and when would you still write `__init__` by hand?" — Meta (Day 3)
- "What's the difference between an `abc.ABC` with `@abstractmethod` and a `typing.Protocol`? When do you reach for structural typing over nominal inheritance?" — IMC (Day 3)
- "Python allows multiple inheritance. Explain the MRO and how `super()` cooperates with it. Give a case where diamond inheritance surprises people." — Microsoft (Day 3)
- "Functions are first-class objects in Python. Show how that collapses the Strategy pattern into 'just pass a function', and explain closures over loop variables." — Two Sigma (Day 4)
- "Write a decorator that instruments a method with `functools.wraps`. Why does `wraps` matter, and what breaks without it?" — Amazon (Day 4)
- "What does `yield` turn a function into, and how is a generator lazier and more memory-efficient than building a list? Give an HFT-flavored streaming example." — Jane Street (Day 5)
- "Which design pattern does the `with` statement most directly replace? Implement a context manager that rolls back state if the body raises." — Uber (Day 5)
- "Explain `__slots__` and exactly what memory it saves. What do you give up by using it?" — Optiver (Day 5)
- "How does `__new__` differ from `__init__`, and when do you actually need to override `__new__`?" — Google (Day 5)
- "Explain the descriptor protocol: what do `__get__`, `__set__`, and `__set_name__` do? Show that `@property` is itself just a descriptor, then write a reusable `Positive` descriptor that validates on every assignment." — Databricks (Day 5)
- "What's the difference between `__getattr__` and `__getattribute__`? Which one fires only when normal lookup fails, and why is `__getattr__` the safe hook for building a delegation/proxy wrapper without infinite recursion?" — Netflix (Day 5)
- "Walk through exactly when `__init_subclass__` fires and on which class. How does it give you plugin auto-registration without a metaclass, and what's the one thing a metaclass can do that `__init_subclass__` can't?" — LinkedIn (Day 5)
- "You inherited code with a custom metaclass overriding `__call__`. Explain precisely what that intercepts in the `Instance()` flow, and when a metaclass genuinely earns its complexity over `__init_subclass__` or a class decorator." — Booking.com (Day 5)
- "Contrast EAFP with LBYL and tie it to duck typing. Why is a `try/except` around `obj.read()` more Pythonic than `isinstance(obj, File)`, and when does LBYL still win?" — PhonePe (Day 5)
- "Is `import` a compile-time or runtime construct in Python? Walk through what happens on first vs second import of the same module." — Stripe (Day 6)
- "Two modules import each other and you get an ImportError. Diagnose the circular import and give three distinct ways to break it." — Atlassian (Day 6)
- "Explain absolute vs relative imports and why `from .sibling import X` fails when you run the file directly with `python file.py`." — Flipkart (Day 6)
- "What is `if __name__ == '__main__'` guarding against, and what value does `__name__` hold in a module that was imported rather than run?" — Meta (Day 6)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks / Blind. Python-specific firm attribution is thinner than for system design — items are labeled by how strongly they're sourced, and generic "Python-heavy teams" attribution is used where no single firm's reported use was found. Items carrying a `↳ Src:` link trace to a first-person Medium interview write-up (2024–2026)._

- "Given a CSV string of transaction records, parse it, compute each user's fees by status (payment_completed → Amount × 2.1% + 30; dispute_lost → flat 15; dispute_won → 15 if provider is 'card' else 0), and aggregate results by user_id." — Stripe (Day 3)
  - ↳ Src: [Stripe New Grad VO (Program)](https://medium.com/@programhelp/stripe-2026-new-grad-round-1-vo-in-depth-interview-guide-0618ba9be92c) (verbatim fee rules). Multi-part: Part 2 replaces the fixed 2.1% with variable rates by provider+country, then "how do you scale to more business rules?"
  - ↳ Lesson: graded on readability, not big-O — "Readability is King; variables like `x` or `temp` are a no-go" ([Stripe intern (Diyaag)](https://medium.com/@diyaag2020/my-stripe-interview-experience-2025-2026-a-journey-to-the-final-round-19990fa6876a)). Parts unlock sequentially, so write modular code from the start; shallow nesting, fee logic extracted into independent functions. Stripe "don't care about the time or space complexity."
- "Build a script that bridges multiple services to reconcile financial transactions: authenticate and fetch with pagination + rate-limit handling, parse JSON from internal APIs, transform per the docs' business rules, POST results downstream, and handle idempotency and HTTP error codes (400 vs 500)." — Stripe (Day 6)
  - ↳ Src: [Stripe SWE intern (Debjyoti)](https://medium.com/nybles/stripe-software-engineering-intern-interview-experience-off-campus-a83b30aabed4) (verbatim) — the Integration round: private repo + API docs + open internet, graded on resourcefulness and how fast you read docs. Prep: study API docs (idempotency, webhooks, pagination); be "Google-Fu ready" for in-interview lookup, not LeetCode grinding.
- "What is runtime polymorphism, and how exactly is it implemented in C++ (vptr / vtable)? Why do you need a virtual destructor?" plus collection internals — HashMap internals & conflict resolution, `map`/`set` implementation (balanced BST / AVL / red-black), ArrayList vs Vector. — DE Shaw (Day 1)
  - ↳ Src: [DE Shaw intern 2021 (Harshit Verma)](https://medium.com/@hverma1/how-i-got-internship-2021-at-de-shaw-fec5d7e5ed41) (vptr/vtable, virtual destructors); STL/collection internals in [DE Shaw CDC (Jothi Prakash)](https://medium.com/@suryan535/cdc-internship-de-shaw-9597bae7eb56).
  - ↳ Note: DE Shaw grades the low-level dispatch mechanism directly (C++/Java-flavored); the Python analogue is the object model + MRO + descriptor protocol, but be ready to explain the vtable itself. "DE Shaw asks a lot of OS + OOP internals."
- "Write a decorator that takes arguments — e.g. `@retry(times=3, backoff=2)` — and explain the three nested function layers. Why does a parameterized decorator need one more level of nesting than a plain one?" — Uber (Day 4) _(retry/backoff decorator is a commonly reported Python-services prompt)_
  - ↳ Twist: Now stack it with `@timed`. Does decorator order matter, and what does `functools.wraps` on each layer preserve for the caller (`__name__`, `__doc__`, signature)?
- "`[f() for f in [lambda: i for i in range(3)]]` returns `[2, 2, 2]`, not `[0, 1, 2]`. Explain late-binding closures over the loop variable, then fix it two ways." — Python-heavy teams (bug-bash / debugging style, e.g. Stripe) (Day 4)
  - ↳ Twist: Why does the default-arg capture (`lambda i=i: i`) fix it, and what does that reveal about when a closure reads its free variable — at definition or at call time?
- "A function with `def add(x, acc=[])` accumulates across calls. Explain exactly when the default is evaluated and why the list is shared. When is a mutable default actually the right tool?" — Stripe (bug-bash style) (Day 5)
  - ↳ Twist: Give the `None`-sentinel idiom, and explain why `@dataclass` forbids a bare mutable default and forces `field(default_factory=list)`.
- "Explain `*args`/`**kwargs` forwarding through a wrapper, plus positional-only (`/`) and keyword-only (`*`) parameter markers. When would an API deliberately make a parameter keyword-only?" — Python-heavy teams (Day 4)
  - ↳ Twist: Your decorator's wrapper is `def wrapper(*a, **kw)`. Why can that silently break a function that relies on positional-only params, and how does `functools.wraps` help introspection recover the real signature?
- "`functools.cached_property` vs a plain `@property` vs `lru_cache` on a method — how does each cache, and which one holds `self` alive? Show the descriptor mechanics that make `cached_property` write into the instance `__dict__`." — Databricks (descriptor-depth style) (Day 5)
  - ↳ Twist: Why does `cached_property` break on a class with `__slots__` and no `__dict__`, and why is `lru_cache` on a method a latent memory leak?
- "Compare a class decorator, `__init_subclass__`, and a metaclass for building a plugin auto-registry. Rank them by complexity and name the smallest tool that does the job." — Python-heavy teams (Day 5)
  - ↳ Twist: One of these can rewrite the class's bases or intercept attribute creation before the body finishes — which, and is that ever worth the cost over a decorator?

# Recall — Week 8: Error Handling

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week8_error_handling`.

## Day 37 — Exceptions & Safety Guarantees
- Q: What are the three exception-safety guarantees, and what does each one promise?
  A: Basic guarantee: if the operation throws, no resources leak and every
     object is left in a valid (destructible, usable) but unspecified state —
     invariants may be weakened but nothing is broken. Strong guarantee:
     commit-or-rollback — if the operation throws, program state is exactly as
     it was before the call. Nothrow guarantee: the operation cannot throw at
     all (required for destructors, swap, and move ops used in strong-guarantee
     code).

- Q: In `add(int qty)` — `total_ += qty; orders_.push_back(qty);` — why is this only the BASIC guarantee and not strong?
  A: The nothrow side effect (`total_ += qty`) is applied FIRST, then
     `push_back` may throw on reallocation. If it throws, `total_` and
     `orders_` are each individually still valid, but the claimed invariant
     `total_ == sum(orders_)` is broken — total_ was already bumped while the
     order was never appended. Valid-but-unspecified state = basic, not strong.

- Q: How does copy-and-swap upgrade an operation to the strong guarantee, and which line is the "point of no return"?
  A: Do ALL potentially-throwing work on a temporary/copy first (building `next`
     may throw, but that's harmless because no live state has been touched yet).
     Then commit by swapping the temporary into place using only a NOEXCEPT
     swap. The `venues_.swap(next)` line is the point of no return: it is
     noexcept so it cannot fail, so once you reach it the operation succeeds
     atomically — either the throwing work failed before it (state unchanged) or
     the swap completed (state fully replaced).

- Q: What is stack unwinding, and why must a destructor never throw during it?
  A: When an exception propagates, every automatic (local) object whose
     constructor fully completed is destroyed in reverse order of construction —
     this is what turns "an error happened" into "resources were released" and
     makes RAII work. A destructor must not throw during unwinding because
     there would then be two exceptions in flight at once; C++ handles this by
     calling std::terminate. RAII is THE enabling mechanism: a guard's
     destructor runs cleanup on every path (normal return, early return,
     exception), since C++ has no try/finally.

## Day 38 — noexcept and Move Operations
- Q: What is the difference between the noexcept SPECIFIER and the noexcept OPERATOR?
  A: The specifier (`void f() noexcept`) is part of the function's TYPE — a
     machine-checked promise that no exception will escape; callers and the
     library dispatch on it. The operator (`noexcept(expr)`) is a compile-time
     query that yields true if the compiler can prove `expr` will not throw; it
     does NOT evaluate expr. The operator is used to write conditional noexcept
     specifications. E.g. `noexcept(x + 1)` is true, `noexcept(s.at(0))` is
     false (at() throws), `noexcept(s.size())` is true.

- Q: Exactly when does std::vector move its elements on reallocation instead of copying them, and why does the rule exist?
  A: On reallocation vector must relocate existing elements into new storage. It
     will MOVE them only if the element's move constructor is noexcept;
     otherwise it COPIES (slower). The reason is the STRONG guarantee: if a move
     mid-relocation could throw, the already-moved-from originals would be
     wrecked and the vector couldn't roll back. A copy leaves the originals
     intact so a throw partway through preserves the old state. This is the
     same logic std::move_if_noexcept uses (rvalue ref only when moving is safe,
     else lvalue ref forcing a copy).

- Q: What happens if an exception tries to escape a noexcept function, and why should move ctors be marked noexcept?
  A: The runtime calls std::terminate immediately — no further unwinding, no
     upstream catch. So never mark a function noexcept unless you can guarantee
     it. Move ctors should be noexcept so the standard library (vector growth,
     etc.) will actually MOVE instead of copy, making container growth O(n)
     moves rather than O(n) copies, and so the optimizer can drop
     exception-handling scaffolding on the hot path.

- Q: How do you get a correct noexcept move "for free," and how do you make a generic wrapper's move noexcept only when appropriate?
  A: Use `= default`: a defaulted move ctor is noexcept iff every member's move
     is noexcept (deduced automatically from the members). For a generic
     wrapper, use a CONDITIONAL noexcept that mirrors the wrapped type:
     `Boxed(Boxed&&) noexcept(std::is_nothrow_move_constructible_v<T>)`. Then
     `Boxed<std::string>` is nothrow-movable while `Boxed<BadMove>` is not,
     tracking T's guarantee exactly.

## Day 39 — Error Codes, error_code, and expected<T,E>
- Q: What are the two pitfalls of errno, and what must you do around a call that uses it?
  A: errno is a thread-local int set only on FAILURE and never cleared on
     success, and nothing forces you to check it — it is only meaningful
     immediately after a call that documents it. So you must clear it (`errno =
     0`) BEFORE the call, and always check the function's own return/status
     first, then read errno. No type safety at all.

- Q: What does std::error_code hold, and why does carrying a category matter?
  A: It is a (category, value/int) pair passed BY VALUE — cheap, comparable,
     portable. The category matters because each subsystem gets its own, so int
     0 in the generic category is distinct from int 0 in a socket/order
     category; three subsystems can all use int 0 without collision. A
     default-constructed error_code is the "no error" sentinel (falsy).
     error_condition lets you compare portably across platforms regardless of
     the underlying errno numbering (e.g. `ec == std::errc::permission_denied`).

- Q: How does expected<T,E> change the error channel, and how do you define a custom error category?
  A: With expected<T,E> the RETURN VALUE itself is the error channel — no output
     parameter, no separate errno read, no exception. The caller must inspect
     the result (`if (r) ... else ...`) to extract the value, so forgetting to
     check is awkward by construction; the value converts implicitly into the
     value channel, or you return make_unexpected(err). A custom category:
     subclass std::error_category overriding `name()` and `message(int)`, expose
     a singleton `order_category()`, and provide `make_error_code(OrderError)`
     that pairs the enum value with that category so your domain enum slots into
     the standard machinery (comparable, printable).

- Q: Give the decision matrix: when do you reach for exceptions vs error_code vs expected?
  A: Exceptions: rare, cannot-continue, cold-path failures (startup/config);
     keeps the happy path clean. error_code: cross-boundary / ABI / C-interop
     and OS/library errors where a portable value type travels well. expected:
     expected-and-frequent failures on the hot path where you want the failure
     to be explicit and value-based. HFT rule: value-based errors (expected /
     status enums) on the hot path — no unwinding, an ordinary predictable
     branch you can benchmark, no exception-table lookup.

## Day 40 — RTTI, typeid, and dynamic_cast
- Q: When does typeid report the DYNAMIC type versus the STATIC type?
  A: For a polymorphic object (the type has at least one virtual function)
     accessed through a base pointer/reference, typeid consults the object's
     RTTI and reports the DYNAMIC (most-derived) type — e.g. `typeid(e)` where
     `Event& e = trade` yields Trade. For a non-polymorphic expression it
     reports the STATIC type, resolved at compile time without touching the
     object. type_info objects are comparable with ==.

- Q: What does dynamic_cast do on failure for pointers vs references, and what does it require of the source type?
  A: On a POINTER it returns nullptr on failure (there is a null pointer to hand
     back). On a REFERENCE it throws std::bad_cast (there is no null reference).
     It requires a POLYMORPHIC source type — the base must have at least one
     virtual member — because it consults the runtime type metadata to perform
     the checked downcast.

- Q: How does RTTI work mechanically, what does dynamic_cast cost, and why do HFT desks compile with -fno-rtti?
  A: A polymorphic object's vtable carries a pointer to its std::type_info;
     dynamic_cast walks the class-hierarchy metadata at run time. Its cost
     depends on inheritance-graph depth and is NOT constant, and RTTI adds
     type_info tables that bloat the binary. HFT shops use -fno-rtti to remove
     typeid/dynamic_cast entirely — cutting binary size, hidden non-constant
     cost, and non-determinism — so you must design to never need them on the
     hot path.

- Q: Name the three RTTI-free dispatch alternatives and when each fits.
  A: (1) Virtual dispatch — if you're type-switching with dynamic_cast, add a
     virtual function and let the vtable pick the impl in O(1) with one indirect
     call, no RTTI. (2) std::variant + std::visit — for a CLOSED set of types;
     variant stores an internal index and visit dispatches via a jump table,
     value semantics, cache-friendly, no RTTI. (3) Explicit enum type-tag — a
     POD with a leading enum/int field is C-ABI friendly (shared memory, wire
     formats), switched with a plain jump table, trivially copyable, no
     virtuals — how many exchange feed messages are laid out.

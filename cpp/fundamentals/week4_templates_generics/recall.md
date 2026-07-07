# Recall — Week 4: Templates & Generics

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week4_templates_generics`.

## Day 16 — Function & Class Templates
- Q: When is a template actually instantiated, and what does "implicit instantiation" mean?
  A: A template is only instantiated when it is used with a concrete set of
     arguments — the compiler deduces (or is given) the arguments and stamps out a
     fresh, fully typed function/class at that point. "Implicit instantiation"
     means the compiler generates the specialization on demand from a call/use
     site (e.g. max_value(3,7) makes max_value<int>), without you writing an
     explicit instantiation. Each distinct argument set yields a distinct
     type/function with its own code.

- Q: Why can function templates NOT be partially specialized, and what do you use instead?
  A: The language only permits partial specialization for class templates.
     Function templates instead rely on overloading: you write additional
     overloads (or constrained/tag-dispatched variants), and overload resolution
     picks the best match. Full (explicit) specialization of a function template
     is allowed, but partial is not — attempting a "more specific but still open"
     function template is expressed as another overload.

- Q: What is a non-type template parameter (NTTP), and why does FixedVector<int,4> differ from FixedVector<int,8>?
  A: An NTTP is a compile-time constant value baked into the type, not a type
     itself (e.g. std::size_t N). Because N is part of the type, each value of N
     produces a distinct type — FixedVector<int,4> and FixedVector<int,8> are
     unrelated types with different std::array<T,N> storage. This lets storage be
     stack-allocated and sizes/scales become compile-time constants (e.g.
     FixedPrice<TickScale> turns tick math into constant multiplies, no runtime
     division).

- Q: Why does `typename Container::value_type` need the `typename` keyword, and how does two-phase lookup cause this?
  A: In two-phase lookup, phase one parses the template before the arguments are
     known. A name like Container::value_type is a dependent name — the compiler
     cannot yet tell whether it names a type or a value/member. The default
     assumption is "not a type," so you must write `typename` to declare it is a
     type. Similarly, a dependent member template needs the `.template` /
     `->template` disambiguator.

## Day 17 — Template Argument Deduction, auto & decltype(auto)
- Q: For a parameter of form `T`, `const T&`, and `T&&`, what does T deduce to when you pass an lvalue `int x` vs an rvalue `42`?
  A: By-value `T`: top-level const and references are stripped, so T = int for
     both x and cx (you get a copy). By `const T&`: T = int. By forwarding
     reference `T&&`: for an lvalue int, T = int& (and T&& collapses to int&); for
     a const lvalue, T = const int&; for an rvalue 42, T = int (so T&& is int&&).
     The forwarding-reference case is the one that encodes value category into T.

- Q: State the reference-collapsing rule and its four cases.
  A: References to references collapse: T& &, T& &&, and T&& & all collapse to an
     lvalue reference (T&); only T&& && stays an rvalue reference (T&&). Rule of
     thumb: "an lvalue-ref anywhere in the pair wins" — & beats &&. This is what
     makes forwarding references work: an lvalue argument gives T=U&, so U& &&
     collapses to U&.

- Q: How does `auto x = expr;` differ from `decltype(auto) x = expr;`, and why does `decltype((y))` differ from `decltype(y)`?
  A: `auto` uses template-style deduction: it drops top-level const and
     references, so it always makes a copy (auto a = c; is a mutable int even if c
     is const int&). `decltype(auto)` uses decltype rules and preserves the exact
     declared type including const/ref — so it can bind a reference. decltype(y)
     on a bare name gives the declared type (int), but decltype((y)) on a
     parenthesized lvalue expression yields an lvalue reference (int&), because
     decltype of an lvalue expression adds &.

- Q: Why must a forwarding wrapper return `decltype(auto)` and use `std::forward`, not `auto`?
  A: If the wrapped call returns a reference (e.g. map::operator[] returns int&),
     `auto` would strip the reference and return a copy, breaking write-through
     and possibly adding an allocation/copy on the hot path. `decltype(auto)`
     propagates the callee's exact return category (the reference). std::forward<T>
     restores the original value category captured by the T&& parameter, so
     lvalues stay lvalues and rvalues stay rvalues — no accidental copy or move.

- Q: What does CTAD do, and what role does a deduction guide play?
  A: Class Template Argument Deduction lets you write Boxed{42} without <int> — the
     compiler deduces the class template arguments from the initializer. A
     deduction guide (`Boxed(T) -> Boxed<T>;`) tells the compiler how to map
     constructor argument types to template arguments, typically deducing from the
     decayed initializer type. Standard types ship library guides (e.g. std::pair
     p{1, 2.5} deduces pair<int,double>).

## Day 18 — SFINAE, enable_if, Tag Dispatch & if constexpr
- Q: What is SFINAE, and why do errors in the immediate context "soft-fail" while body errors hard-fail?
  A: SFINAE = Substitution Failure Is Not An Error. When template arguments are
     substituted into a candidate's signature (the immediate context: return type,
     parameter types, template parameter defaults) and produce an ill-formed
     construct, that candidate is silently removed from the overload set rather
     than causing a compile error. Errors that only appear when the function BODY
     is instantiated are outside the immediate context — they are hard errors, not
     silently discarded, because the candidate was already selected.

- Q: How do you write two enable_if overloads that don't conflict, e.g. classify() for integral vs floating-point?
  A: Use std::enable_if_t as a return-type (or extra template-param) gate with
     mutually exclusive conditions: one overload gated on std::is_integral_v<T>,
     the other on std::is_floating_point_v<T>. The conditions must be disjoint —
     for any given T at most one overload may be viable, otherwise both survive
     substitution and the call is ambiguous / ill-formed. enable_if works by making
     the return type exist only when the predicate is true.

- Q: How does the detection idiom with std::void_t decide whether T has a member like push_back?
  A: You write a primary trait inheriting std::false_type with a defaulted second
     parameter `typename = void_t<>`, and a partial specialization whose second
     argument is `void_t<decltype(...the expression you want to probe...)>`
     inheriting std::true_type. If the decltype expression is well-formed,
     void_t<...> is void and the specialization matches (true_type); if it is
     ill-formed, SFINAE removes the specialization and you fall back to the primary
     (false_type). void_t maps any valid type list to void so the specialization's
     signature matches.

- Q: Contrast tag dispatch with `if constexpr`, and why can if constexpr call members that exist in only one branch?
  A: Tag dispatch uses multiple overloaded functions selected by an empty tag
     object (e.g. iterator_category tag), so overload resolution picks the path at
     compile time. `if constexpr` keeps a single function and branches on a
     compile-time bool; the untaken branch is discarded from instantiation
     (never type-checked for that T), so a branch may reference members/operations
     that don't exist for other T. Tag dispatch predates and is the pre-C++17 way;
     if constexpr replaces most of it with one readable function.

## Day 19 — C++20 Concepts & Constraints
- Q: What is a concept, and what does a constrained template like `template <Numeric T>` gain over an unconstrained one?
  A: A concept is a named, composable compile-time predicate on template
     parameters (e.g. Numeric = std::integral<T> || std::floating_point<T>).
     Constraining a template rejects non-conforming types at the call site with a
     short, readable diagnostic ("string does not satisfy Numeric") instead of a
     wall of substitution noise from deep instantiation. Concepts also participate
     in overload resolution via subsumption. They are a compile-time-only check —
     no runtime cost.

- Q: Name the four requirement kinds inside a requires-expression and what each checks.
  A: (1) Simple requirement: `a + b;` — the expression must be valid/well-formed.
     (2) Type requirement: `typename T::value_type;` — the named type must exist.
     (3) Compound requirement: `{ a += b } -> std::same_as<T&>;` — the expression
     is valid AND its result type satisfies the given concept/return constraint.
     (4) Nested requirement: `requires sizeof(T) > 0;` — an additional bool
     constraint that must hold. The whole requires-expression yields a compile-time
     bool, nothing runtime.

- Q: Explain subsumption: why does the `HasSize`-constrained `count_of` beat the unconstrained overload for a vector?
  A: When multiple overloads are viable, the compiler prefers the more-constrained
     one — its constraints subsume (logically imply) the other's. The unconstrained
     count_of has no constraints; the HasSize-constrained one adds a requirement,
     so for a type that satisfies HasSize (like std::vector) it is strictly
     more constrained and wins, giving the O(1) size() path. A type lacking size()
     (like int) fails the constraint and falls back to the unconstrained overload.

- Q: Distinguish `requires C<T>` (a requires clause) from `requires { ... }` (a requires-expression), plus the terse constrained-auto form.
  A: `requires C<T>` is a requires CLAUSE — it introduces a constraint expression
     (here just applying an existing concept/bool) after the template parameter
     list. `requires { ... }` is a requires-EXPRESSION — it defines a set of
     requirements and evaluates to a bool, typically used to define a concept.
     The terse form `std::integral auto x` constrains a parameter (or return type)
     inline, reading "some integral type," equivalent to a template<std::integral T>.

## Day 20 — Variadic Templates, Fold Expressions & CRTP
- Q: Expand the fold `(0 + ... + args)` and give the difference between unary/binary and left/right folds.
  A: `(0 + ... + args)` is a binary left fold with identity 0; it expands to
     ((0 + a0) + a1) + a2 ... A binary fold has an init operand (allows empty
     packs and sets a base value); a unary fold like `(... && flags)` has no init
     (an empty pack is only valid for &&, ||, and comma). Left fold `(... op args)`
     groups left-to-right; right fold `(args op ...)` groups right-to-left. A comma
     fold `((expr), ...)` evaluates expr once per pack element to visit each arg.

- Q: What is sizeof...(pack), and how does pack expansion work in a perfect-forwarding factory?
  A: sizeof...(Ts) (or sizeof...(args)) yields the number of elements in the pack
     as a compile-time constant. In a factory `T make(Args&&... args)`, the pattern
     `std::forward<Args>(args)...` expands the pack inside the call, applying
     std::forward to each element so every argument keeps its original value
     category (lvalue copies, rvalue moves) — this is the variadic emplace pattern
     that constructs T in place with no extra copies.

- Q: How does CRTP achieve polymorphism without a vtable, and why can the dispatch inline?
  A: CRTP has the base templated on the derived type (`struct Base<Derived>`), and
     the derived class inherits from Base<itself>. The base dispatches by
     `static_cast<Derived*>(this)->handle(...)` — because the concrete type is
     known at compile time, this is resolved statically, not through a vtable.
     There is no indirect call, so the target is a candidate for inlining and there
     is no per-call indirect-branch misprediction. Each handler is monomorphized.

- Q: What is the classic CRTP hazard, and how does a CRTP mixin like `Comparable<Derived>` synthesize operators?
  A: Hazard: calling a derived method through the static_cast before the derived
     object is fully constructed (e.g. from the base constructor) is undefined —
     the Derived part doesn't exist yet. The mixin pattern: Base<Derived> defines
     operators (>, ==, <) implemented in terms of a single primitive the derived
     supplies (less_than), so the concrete type writes one function and inherits a
     full comparison interface (Barton-Nackman style reuse) with no runtime cost.

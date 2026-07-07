# Recall — Week 6: Modern C++ Idioms

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week6_modern_idioms`.

## Day 27 — Auto & Structured Bindings
- Q: What deduction rules does `auto x = expr;` follow, and what does it do to top-level const and references?
  A: `auto` uses the SAME rules as template argument deduction for `f(T x)`.
     It strips top-level const and reference, so `auto a = cr;` (where cr is a
     `const int&`) yields a plain `int` — a fresh, independent, mutable copy.
     To keep them you must spell it out: `const auto&` gives `const int&`,
     and `auto&&` is a forwarding reference (binds to a `const int&` here).

- Q: Why does `auto proxy = flags[1];` on a `std::vector<bool>` NOT give you a `bool`, and why is that a trap?
  A: `vector<bool>::operator[]` returns a PROXY object (`vector<bool>::reference`),
     not a `bool&`, because the bits are packed. `auto` deduces the proxy type, so
     `proxy` still aliases the underlying bit and writing to it writes back into
     the bitset. It generalizes to any proxy / expression-template type (matrix,
     lazy libs). Fix: spell the value type — `bool value = flags[2];`.

- Q: What is a structured binding actually, mechanically, and why does `const auto& [k, v]` avoid copies while `auto [k, v]` does not?
  A: A structured binding introduces a HIDDEN anonymous object initialized from the
     RHS, plus names that alias that object's members (pair/tuple elements, array
     elements, or an aggregate's public fields). With `auto [k,v]` the hidden object
     is a COPY of each entry; with `const auto& [k,v]` the hidden object is a
     reference, so the names alias the original entry with no copy. `auto& [k,v]`
     lets you mutate in place (e.g. bump each map value by one tick).

- Q: What does an init-statement in `if (init; cond)` buy you, and how does `decltype(auto)` differ from `auto` as a return type?
  A: The init-statement scopes the declared name (e.g. a `find()` iterator) to
     exactly the if/else block, so it cannot leak into the surrounding scope and be
     reused by mistake. (Also available in switch since C++17, range-for since C++20.)
     `decltype(auto)` deduces exactly what `decltype` would — preserving reference
     and const — so a function `decltype(auto) f() { return g_row[0]; }` returns
     `int&`, letting `f() = 99;` write through it, whereas `auto` would decay to `int`.

## Day 28 — Lambdas and Closures
- Q: In terms of a hand-written class, what IS a lambda and what is the closure? What are the captures?
  A: A lambda is compiler-generated sugar for an unnamed class with an
     `operator()`. The CLOSURE is an INSTANCE of that class; its data members are
     the captured variables (captures are member initializations). So `[n](int x){return x+n;}`
     desugars to a `struct { int n; int operator()(int x) const {return x+n;} };`.

- Q: Why is a lambda's `operator()` const by default, and precisely what does `mutable` change?
  A: The compiler generates `operator()` as `const`, so by-value captures are
     read-only inside the body (you cannot modify the members). `mutable` removes
     that const, making the by-value COPY writable and giving the closure its own
     persistent private state across calls — e.g. `[id=0]() mutable { return ++id; }`
     is a per-closure counter.

- Q: Contrast `[=]`/`[v]` capture vs `[&]`/`[&v]`, and what is init-capture `[x = expr]` uniquely needed for?
  A: `[=]`/`[v]` COPIES (snapshots) the variable at the moment the closure is
     CREATED — later mutations of the original are invisible. `[&]`/`[&v]` aliases
     the original (sees later changes, and dangles if the original dies first).
     Init-capture `[x = expr]` initializes a new closure member from any expression —
     it is the ONLY way to MOVE a move-only type (e.g. `[p = std::move(uptr)]`) into a
     closure, and a handy spot to precompute a captured value once.

- Q: How does a by-reference capture cause a dangling closure, and how do generic/template lambdas relate to templates?
  A: If a closure captures by reference (`[&local]`) and OUTLIVES the referent's
     frame (e.g. it's returned/stored), the reference member dangles → undefined
     behavior. Fix: capture by VALUE so the closure owns its state. A generic lambda
     `[](auto a, auto b)` generates a TEMPLATED `operator()`; C++20 `[]<class T>(...)`
     lets you name/constrain the type parameter. (Bonus: a capture-less lambda
     converts to a plain function pointer.)

## Day 29 — constexpr, consteval, constinit
- Q: What is the difference between "may run at compile time" and "must", and which keyword is which?
  A: `constexpr` = MAY run at compile time — usable in a constant-expression context
     if the inputs allow, otherwise it falls back to running at run time. ONE function
     serves both worlds (e.g. `factorial(10)` folds via static_assert; `factorial(n)`
     with a run-time `n` executes normally). `consteval` (C++20) = MUST — it is an
     IMMEDIATE function; every call is folded away at translation, so you cannot pass
     it a run-time argument (`bit_mask(runtime_width)` won't compile).

- Q: What does `constinit` guarantee, and how does it differ from `const` and `constexpr`?
  A: `constinit` (C++20) guarantees CONSTANT INITIALIZATION of a static/thread-local:
     the object is initialized at compile time (no run-time init, no ordering
     dependency), which kills the static-initialization-order fiasco. Unlike `const`
     / `constexpr`, the object stays MUTABLE — e.g. `constinit int g = 20240101;`
     can later be written to (`g += 1;`). It only applies to namespace-scope or
     static/thread_local variables.

- Q: How does `if constexpr` differ from a normal `if`, and why can each arm contain type-specific code?
  A: `if constexpr` picks a branch at COMPILE time based on a constant condition and
     DISCARDS (does not instantiate/compile the body of) the untaken arm. Because the
     dead arm isn't instantiated, each arm only needs to be valid for its own type —
     making it a modern replacement for tag dispatch / SFINAE (e.g. branch on
     `std::is_integral_v<T>` vs `std::is_floating_point_v<T>`).

- Q: How can a constexpr function build a lookup table baked into the binary, and where can you force compile-time evaluation?
  A: A `constexpr` function can return a `std::array` filled by a loop that runs at
     BUILD time (loops allowed in constexpr since C++14); assigned to a `constexpr`
     variable, the whole table is embedded in the binary and indexed for free on the
     hot path. To FORCE evaluation, use a constexpr/consteval result where a constant
     is REQUIRED — an array bound (`std::array<int, make_table()[1]>`), a template
     argument, or a `static_assert`.

## Day 30 — std::optional, std::variant, std::any
- Q: What does `std::optional<T>` replace, and why must you be careful with `value_or`?
  A: It models "a T, or nothing", making ABSENCE explicit in the type — replacing
     sentinel values (-1, "", nullptr) and out-parameters (e.g. a parse that returns
     `std::nullopt` on failure). The caller is forced to acknowledge the absent case.
     Caveat: `value_or(default)` evaluates its argument EAGERLY regardless of whether
     the optional is engaged, so a costly default is always computed.

- Q: What invariant does `std::variant` maintain, how do you query which alternative is active, and how can it become valueless?
  A: A variant is a type-safe TAGGED UNION: exactly ONE alternative is active at a
     time (value semantics, no heap). Query it with `index()`, `holds_alternative<T>`,
     `get<T>` (throws on wrong type), or `get_if<T>(&v)` (the checked peek, returns
     nullptr on mismatch). It can become `valueless_by_exception` if an assignment /
     emplace that changes the active type throws mid-operation, leaving no valid alternative.

- Q: How does `std::visit` with the "overloaded" idiom dispatch, and why is it preferred over a virtual hierarchy on the hot path?
  A: The `overloaded{...}` idiom inherits from several lambdas (`struct overloaded : Ts... { using Ts::operator()...; }`
     with a CTAD guide) to build ONE callable that handles EVERY alternative — `std::visit`
     requires the visitor to cover every alternative or it won't compile. Dispatch is
     resolved statically and INLINABLE (non-virtual), so a closed set of wire messages
     modeled as a variant beats a virtual hierarchy: no vtables, cache-friendly value
     semantics, no heap.

- Q: What does `std::any` hold, how do you retrieve a value safely, and when is it the right tool?
  A: `std::any` type-erases a SINGLE copyable value whose concrete type is known only
     at run time; it can be reassigned to a different type. Recover it with the CHECKED
     `std::any_cast<T>`, which throws `std::bad_any_cast` on a type mismatch (you can
     also test `box.type() == typeid(T)`). Use it sparingly (config plumbing, test
     scaffolding) — it's the escape hatch when the set of types is genuinely OPEN;
     for a closed set prefer `variant`.

## Day 31 — std::string_view and std::span
- Q: What exactly are `std::string_view` and `std::span`, and what is the shared source of both their power and their peril?
  A: Both are NON-OWNING views: a (pointer, length) pair that borrows a contiguous
     range with zero copies and zero allocation. `string_view` (C++17) windows char
     data; `span` (C++20) views any contiguous range. The power AND peril are the same
     fact — a view OWNS NOTHING; if the backing buffer is freed, resized, or was a
     temporary, the view DANGLES → undefined behavior.

- Q: Why is slicing a string_view cheap, and what is the null-termination gotcha?
  A: `substr` / `remove_prefix` / `remove_suffix` just move the pointer or shorten the
     length — pointer arithmetic that yields MORE views into the SAME buffer, never
     copying characters (ideal for in-place tokenizing). Gotcha: a string_view is a
     length-delimited window and is NOT guaranteed null-terminated — the char after
     `data()+size()` may be anything. Never hand `data()` to a C API (strlen, printf
     "%s", fopen); materialize a `std::string` first to get a real terminator.

- Q: What does `std::span` decouple, and what is the difference between static and dynamic extent?
  A: `span` decouples an algorithm from its STORAGE kind — one function taking
     `span<const int>` works over a vector, std::array, or C array while keeping bounds.
     Pass it by value (it's just ptr+len). `span<T, N>` has STATIC extent — the size is
     carried in the TYPE (compile-time bounds); `span<T>` has DYNAMIC extent — size held
     at run time. `first`/`last`/`subspan` carve sub-views without copying.

- Q: Give two concrete ways a view dangles, and the general rule for passing/returning views.
  A: (1) A view into a returned-BY-VALUE temporary dangles immediately —
     `std::string_view sv = make_name();` binds to a temporary that dies at the `;`.
     (2) A `span` into a `vector` is invalidated by any REALLOCATION — a `push_back`
     that grows the buffer leaves the span pointing at freed memory. General rule:
     PASS views for read-only ranges, but RETURN owning types, and prove the backing
     store outlives every view.

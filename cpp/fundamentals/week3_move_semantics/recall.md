# Recall — Week 3: Move Semantics

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week3_move_semantics`.

## Day 11 — Value Categories
- Q: Define lvalue, xvalue, and prvalue via the two axes (identity / movable).
  A: lvalue = has identity, NOT movable (a named object). xvalue = has identity
     AND movable (an expiring glvalue, e.g. the result of std::move or a T&&
     return). prvalue = no identity, movable (a pure computed value, e.g. a
     literal or `x+1`). glvalue = has identity; rvalue = movable.
- Q: Why is `std::move(x)` an xvalue but the parameter `int&& r` an lvalue?
  A: `std::move(x)` is an expression that yields an unnamed expiring value -> an
     xvalue (movable). But once you NAME an rvalue reference (the parameter `r`),
     using `r` is an lvalue expression — a named thing has identity and is not
     implicitly movable. To forward it onward as an rvalue you must re-apply
     std::move.
- Q: State the decltype rule for `decltype(x)` vs `decltype((x))`.
  A: `decltype(entity)` reports the DECLARED type of the entity (e.g. `int`).
     `decltype((expr))` with extra parentheses reports a reference by category:
     lvalue -> `T&`, xvalue -> `T&&`, prvalue -> `T`. So `decltype((x))` is `int&`
     when x is an lvalue.
- Q: Which overload does an rvalue argument prefer, and why does it matter?
  A: An rvalue prefers `T&&` over `const T&` when both are viable. That preference
     is exactly what routes hot-path temporaries into move-constructor code
     instead of copy code — a mis-read category is the difference between a
     zero-cost move and a heap-allocating copy.

## Day 12 — Move Constructor and Move Assignment
- Q: Walk the anatomy of a move constructor. Why null out the source?
  A: Steal the source's resource handle (copy its pointer/size into `this`), then
     reset the source to empty (null the pointer, zero the size). You null it so
     the source's destructor doesn't free the buffer you just took — leaving it
     valid-but-empty and safe to destroy.
- Q: What does `std::move` actually do at runtime?
  A: Nothing — it is a `static_cast<T&&>`, which emits zero instructions. It only
     changes the value category so overload resolution picks the move ctor/assign.
     The MOVE MEMBER is what actually transfers ownership; std::move just enables it.
- Q: What contract must a moved-from object satisfy?
  A: It must be valid but unspecified: still safe to destroy and to assign to, but
     you may not assume its value. The move member ensures this (typically leaves
     it empty), so subsequent destruction / reassignment is well-defined.
- Q: Walk move assignment and its self-move hazard.
  A: Release what `this` currently owns (delete its buffer), take the source's
     resources, null the source. Guard against self-move (`if (this != &other)`)
     or use the swap idiom — otherwise you free your own buffer then read from the
     nulled pointer.

## Day 13 — Copy Elision, RVO, and NRVO
- Q: Distinguish guaranteed elision from NRVO.
  A: Since C++17, returning a PRVALUE (an unnamed temporary) is GUARANTEED elision
     — the object is constructed directly in the caller's storage, zero
     copies/moves. NRVO (Named Return Value Optimization) on a named local return
     is PERMITTED but not mandated — the compiler MAY elide it; treat the extra
     move as possible, not guaranteed.
- Q: Why is `return std::move(local)` an anti-pattern?
  A: std::move turns the named local into an xvalue, which is not a prvalue — so
     guaranteed elision can't apply, and NRVO is disabled because the operand is no
     longer the plain name. Result: you force a move that would otherwise have been
     elided ENTIRELY. It pessimizes, never helps.
- Q: How can a C++17 prvalue initialize a type whose copy AND move are deleted?
  A: Guaranteed elision means no temporary is materialized to copy/move FROM — the
     prvalue is constructed directly in the destination. So no copy/move
     constructor need even be accessible. `Immovable x = Immovable(99);` compiles
     in C++17 though both were deleted (it was ill-formed pre-C++17).
- Q: Name cases where elision is impossible.
  A: Returning a reference; returning a subobject/member (not the whole local);
     and multiple return paths that bind to DIFFERENT named locals (the compiler
     can't pick one slot), so at least one path uses a move/copy.

## Day 14 — Perfect Forwarding
- Q: When is `T&&` a forwarding reference vs a plain rvalue reference?
  A: `T&&` is a forwarding (universal) reference ONLY when T is a DEDUCED template
     parameter in that context. `void f(Widget&&)` with a concrete type — or a
     member function of a non-deduced class — is a plain rvalue reference that
     only binds rvalues.
- Q: How does deduction plus reference collapsing preserve the caller's category?
  A: For an lvalue argument, T deduces to `U&`; for an rvalue, T deduces to `U`
     (no ref). Reference collapsing then applies: `& &`, `& &&`, `&& &` all
     collapse to `&`, and only `&& &&` stays `&&`. So the parameter ends up `U&`
     for lvalues and `U&&` for rvalues — the original category.
- Q: Why use std::forward and not std::move in a forwarding wrapper?
  A: `std::forward<T>` casts to rvalue ONLY when T is a non-reference (i.e. the
     caller passed an rvalue), otherwise it yields an lvalue — so it restores the
     caller's EXACT category. `std::move` unconditionally casts to rvalue, so it
     would forward even lvalues as rvalues, silently moving-from an object the
     caller still owns.
- Q: What is the shape of a variadic perfect-forwarding factory (like
     make_unique)?
  A: `template<class T, class... Args> T make(Args&&... args) { return T(std::
     forward<Args>(args)...); }` — forwarding references capture each argument's
     category, and forward restores it into the constructor, adding zero copies.

## Day 15 — Move-Only Types and noexcept Moves
- Q: How do you make a type move-only, and what does it model?
  A: `=delete` the copy ctor and copy assignment, and define (or =default) the
     move ctor/assign. It models UNIQUE ownership of a resource that must never be
     silently duplicated — a socket, order handle, mmap region — like unique_ptr
     and std::thread.
- Q: State the exact rule std::vector uses to pick move vs copy when it grows.
  A: It uses `std::move_if_noexcept`: if the element's move ctor is `noexcept`
     (or the type has no copy ctor), it MOVES elements into the new buffer (O(1)
     each); if the move can throw and a copy exists, it COPIES them (O(n) each) to
     preserve the strong exception guarantee.
- Q: Why does a throwing move force vector back to copying?
  A: To keep the strong exception guarantee: if a move mid-reallocation threw, the
     already-moved-from source elements would be corrupted and the operation
     couldn't roll back. Copying leaves the originals intact, so a throw can be
     recovered from — hence vector won't risk a throwing move.
- Q: Why is a missing noexcept on a move ctor a real bug, not decoration?
  A: It is part of the type's contract that the standard containers (e.g. std::vector) rely on. Without it, a
     reallocation-heavy hot path silently turns cheap O(1) moves into expensive
     O(n) copies — a latency regression that never surfaces as a functional bug.
     Mark move ctor/assign noexcept whenever they truly can't throw.

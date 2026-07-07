# Recall — Week 1: The C++ Object Model

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week1_object_model`.

## Day 01 — Value and Reference Semantics
- Q: Contrast value semantics and reference semantics precisely.
  A: Value semantics: an object OWNS its bytes, so copies are fully independent
     (mutating one leaves the other unchanged). Reference semantics: many names
     ALIAS one object, so a mutation through any alias is visible through all.
- Q: What state is a moved-from object left in, and what must stay true of it?
  A: Valid but UNSPECIFIED. The move steals the resource handle (e.g. nulls the
     source's pointer / empties it), so you may still destroy or assign to it
     safely, but you may not assume any particular value. This is why move ops
     leave the source destructible.
- Q: Does a reference ever keep a temporary's storage alive? State the exception.
  A: Normally no — a reference does not extend lifetime, so returning a reference
     to a local dangles. The exception: a `const T&` (or an rvalue reference)
     bound DIRECTLY to a temporary extends that temporary's lifetime to the
     reference's scope.
- Q: What is the modern idiom for a "sink" parameter that stores its argument,
     and why?
  A: Take it BY VALUE, then `std::move` it into the member. The by-value parameter
     is constructed by one copy (from an lvalue) or one move (from an rvalue), and
     the std::move steals from it — so callers passing temporaries pay zero copies.

## Day 02 — Object Lifetime and Storage Duration
- Q: Distinguish storage duration from lifetime, and name the four storage
     durations.
  A: Storage duration answers "when are the bytes allocated and freed?"; lifetime
     answers "between which two points is it legal to USE the object?". Raw
     storage can exist before construction and after destruction. The four:
     automatic, static, dynamic, thread_local.
- Q: Why do members and locals destruct in reverse construction order?
  A: Later objects may depend on earlier ones (a member built second may use one
     built first), so tearing down LIFO guarantees a dependency is never destroyed
     before its dependents. Destruction is deterministic and mirrors construction.
- Q: What is the static-initialization-order fiasco and the standard fix?
  A: The init order of namespace-scope statics across different translation units
     is unspecified, so one static using another may see it uninitialized. Fix:
     a function-local static (Meyers singleton) — `static Config cfg;` inside an
     accessor — which is initialized on first use and thread-safe to init since
     C++11.
- Q: When exactly is a temporary destroyed, absent lifetime extension?
  A: At the end of the full-expression that created it (the enclosing `;`). So in
     `int v = Loud().value();` the temporary lives until the semicolon completes,
     then its destructor runs — unless a const&/rvalue-ref extends it.

## Day 03 — Stack, Heap, Alignment, Padding, Cache Lines
- Q: Distinguish alignment from padding.
  A: Alignment is an ADDRESS constraint (`alignof`): an object's address must be a
     multiple of its alignment. Padding is the SIZE consequence: the compiler
     inserts gap bytes between/after members so each member lands on its required
     alignment, which is why sizeof can exceed the sum of member sizes.
- Q: How does field ordering change sizeof, and what is the rule of thumb?
  A: Members are laid out in declaration order with padding inserted to satisfy
     each one's alignment; a small member before a large one forces padding.
     Reorder largest-to-smallest to minimize padding — same members, smaller
     struct (e.g. {char,double,char} at 24 bytes vs {double,char,char} at 16).
- Q: What is false sharing and how do you fix it?
  A: Two independent variables (e.g. per-thread counters) that land on the SAME
     cache line: every write by one core invalidates the other core's copy via
     MESI, serializing work that should be independent. Fix: `alignas(cache line)`
     each so they sit on separate lines (hardware_destructive_interference_size).
- Q: What does standard-layout / over-alignment guarantee about heap allocation
     since C++17?
  A: For an over-aligned type (e.g. `alignas(64)`), `new` automatically calls the
     aligned `operator new(size, align_val_t)`, so heap memory is returned aligned
     to the type's alignment — no manual aligned-alloc needed.

## Day 04 — Trivial, Standard-Layout, Aggregate, and (former) POD
- Q: What are the two orthogonal properties "POD" was split into in C++11?
  A: TRIVIAL (the special members do nothing, so the compiler may skip work and
     the bytes can be copied/relocated) and STANDARD-LAYOUT (predictable,
     C-compatible memory layout). POD = trivial AND standard-layout — but use the
     two traits, not the deprecated word "POD".
- Q: What breaks trivial-ness? Give a concrete member that does.
  A: A user-provided special member (e.g. a default ctor that runs code) breaks
     trivially-default-constructible; a member that owns a resource breaks
     trivial copy/destruction. Concretely, a `std::string` member — it owns a heap
     buffer, so copy/dtor are non-trivial and the struct is not memcpy-able.
- Q: What breaks standard-layout, and what does standard-layout guarantee about
     the object's address?
  A: Data split across multiple access-control sections (some public, some
     private) or the presence of a vptr (a virtual function) breaks it.
     Standard-layout guarantees no leading padding: the address of the object
     equals the address of its first member — enabling safe C interop / punning.
- Q: What is the precondition for `memcpy`-ing an object to be defined behavior?
  A: `std::is_trivially_copyable_v<T>` must be true. Only then may you memcpy the
     object's bytes (e.g. serialize a wire message) and read them back as a valid
     object. A std::string member destroys this guarantee. static_assert it to
     lock a wire-format contract at compile time.

## Day 05 — Const Correctness, References, and Pointers
- Q: Read right-to-left: distinguish `const int*`, `int* const`, and
     `const int* const`.
  A: `const int*` = pointer-to-const (low-level const): can rebind the pointer,
     cannot write through it. `int* const` = const pointer (top-level const): can
     write through it, cannot rebind. `const int* const` = both: cannot rebind and
     cannot write through.
- Q: Why must a reference be initialized, and does assigning to it rebind it?
  A: A reference is an ALIAS with no storage of its own — it must be bound to an
     object at creation and can never be re-seated. Assignment (`r = b`) writes
     b's VALUE into the object r aliases; it never makes r refer to b.
- Q: What is logical const, and what feature enables it without UB?
  A: Logical const = a `const` member function that doesn't change OBSERVABLE
     state but does mutate an internal cache (e.g. memoize a sum). The `mutable`
     keyword lets those members be written inside a const method legally. Using
     `const_cast` to mutate a truly-const object is UB, not the same thing.
- Q: Why provide a const/non-const overload pair for an accessor like `at`?
  A: The non-const overload is selected on mutable objects and returns a writable
     reference; the const overload is selected on const objects and returns a
     read-only reference. This preserves const-correctness — a const view can read
     but the compiler forbids writing through it.

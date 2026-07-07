# Recall — Week 2: RAII and Smart Pointers

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week2_raii_smart_pointers`.

## Day 06 — The RAII Principle and Destructors
- Q: State RAII in one sentence and where acquisition/release happen.
  A: Resource Acquisition Is Initialization: bind a resource's lifetime to a stack
     object's lifetime. The constructor ACQUIRES the resource; the destructor
     RELEASES it deterministically on every exit path, including exceptions.
- Q: Why is exception safety a "free" by-product of RAII?
  A: When an exception unwinds the stack, every fully-constructed automatic
     object's destructor runs in reverse order — so an RAII lock/handle releases
     automatically. There is no manual cleanup on each early-return/throw path to
     forget, hence no leak paths.
- Q: Why must a destructor never throw?
  A: If a destructor throws while the stack is already unwinding from another
     exception, you have two live exceptions at once and the runtime calls
     std::terminate. So dtors must swallow/log errors, never propagate them.
- Q: If a member's constructor throws partway through building an object, what
     gets cleaned up?
  A: Only the members already fully constructed are destroyed (in reverse order).
     The object's OWN destructor does NOT run because the object never finished
     construction — so it must never have acquired a raw resource before the
     throwing step, or that resource leaks.

## Day 07 — The Rule of Zero, Three, and Five
- Q: Name the six special member functions and state the Rule of Three vs Five.
  A: Default ctor, destructor, copy ctor, copy assignment, move ctor, move
     assignment. Rule of Three (C++98): if you write one of {dtor, copy ctor,
     copy assign} you almost certainly need all three. Rule of Five (C++11): also
     add the move ctor and move assign.
- Q: State the Rule of Zero and why it is the version you ship.
  A: Design classes that own nothing raw — push ownership into self-managing
     members (unique_ptr, vector, string). Then the compiler generates all six
     special members correctly, with zero boilerplate to get wrong.
- Q: Why is the compiler's default copy dangerous over a raw owning pointer?
  A: The implicit copy is SHALLOW — it copies the pointer value, so two objects
     now point at one buffer. At scope end both destructors delete it: a
     double-free. You must supply a deep copy (or make the type move-only) to fix it.
- Q: What silently breaks when you declare a destructor on a resource-owning
     class?
  A: Declaring a destructor (or any copy op) SUPPRESSES the implicit move ctor and
     move assignment. Intended moves then silently fall back to expensive copies.
     Fix: `=default` the moves explicitly, or better, adopt the Rule of Zero.

## Day 08 — std::unique_ptr and Exclusive Ownership
- Q: What ownership model does unique_ptr enforce, and what makes it enforceable?
  A: Exclusive ownership — exactly one unique_ptr owns the pointee at a time. The
     copy ctor/assign are DELETED, so it is move-only; a move transfers the
     one-owner-one-delete invariant. Its destructor frees the pointee.
- Q: Contrast `release()` and `reset()`, including the bug each side risks.
  A: `release()` surrenders ownership and returns the raw pointer WITHOUT deleting
     — the caller must now free it (forgetting = leak). `reset()` deletes the
     current pointee (and optionally adopts a new one). Calling `get()` and then
     deleting the result = double free, since the unique_ptr still owns it.
- Q: What is the space cost of a default-deleter unique_ptr, and when does that
     change?
  A: `sizeof(unique_ptr<T>) == sizeof(T*)` — zero overhead over a raw pointer with
     the default (stateless) deleter. A stateful custom deleter (a lambda with
     captures, or a struct with data) adds its own storage, so the unique_ptr
     grows beyond pointer-size.
- Q: How does a custom deleter enable the HFT pool pattern?
  A: The deleter, instead of `::operator delete`, runs the object's destructor and
     pushes its storage slot back onto a freelist — O(1), allocation-free teardown.
     You get RAII lifetime safety while recycling slabs (placement-new) on the hot
     path.

## Day 09 — std::shared_ptr, the Control Block, and std::weak_ptr
- Q: What does the control block hold, and when is the object vs the control
     block freed?
  A: A heap-allocated control block holds two ATOMIC counts (strong + weak) plus
     the deleter/allocator. The object is destroyed when the STRONG count hits 0;
     the control block itself is freed only when BOTH strong and weak counts hit 0.
- Q: Why is shared_ptr not free, and where does the cost bite?
  A: Every copy/destroy is an ATOMIC refcount increment/decrement. That atomic sits
     on a cache line shared across threads/copies, so it causes real cache-line
     contention — don't default to shared_ptr on the hot path.
- Q: How do two shared_ptrs cause a leak, and how does weak_ptr fix it?
  A: If A holds a shared_ptr to B and B holds a shared_ptr to A (a cycle), neither
     strong count ever reaches 0, so neither destructor runs — memory leaks. Make
     one edge a `weak_ptr`: it observes without contributing to the strong count,
     breaking the cycle.
- Q: What does weak_ptr::lock() do, and why is it the safe way to observe?
  A: weak_ptr owns nothing and does not extend lifetime. `lock()` atomically checks
     if the object is still alive; if so it returns a shared_ptr (bumping the
     strong count for the duration), otherwise it returns empty (`expired()`
     is true). So you never dereference a dangling object.

## Day 10 — make_unique/make_shared, enable_shared_from_this, Aliasing, Pitfalls
- Q: Why prefer make_shared/make_unique over a naked `new`?
  A: They are exception-safe (no raw owning temporary that can leak if another
     argument throws mid-expression), DRY (the type is written once), and
     make_shared does a SINGLE allocation co-locating the object and its control
     block — half the allocator traffic and better locality.
- Q: What is the memory-retention caveat of make_shared's single allocation?
  A: Because the object and control block share one allocation, that block of
     memory can't be freed until BOTH strong and weak counts hit 0. So a lingering
     weak_ptr keeps the whole storage (object's bytes included) alive even after
     the object itself is destroyed.
- Q: When does shared_from_this() throw, and why?
  A: It throws `std::bad_weak_ptr` if the object is not ALREADY owned by a
     shared_ptr (e.g. called on a stack object or before the first shared_ptr
     exists). enable_shared_from_this only works once a control block exists to
     hand out a shared_ptr to *this.
- Q: What is the double-control-block pitfall?
  A: Wrapping ONE raw pointer in TWO independent shared_ptrs
     (`shared_ptr p1(raw); shared_ptr p2(raw);`) creates two separate control
     blocks, each thinking it is sole owner — both delete it -> double free. Fix:
     create once via make_shared and COPY the shared_ptr, never re-wrap the raw
     pointer.

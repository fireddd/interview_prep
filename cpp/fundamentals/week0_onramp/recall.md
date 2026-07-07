# Recall — Week 0: On-Ramp

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week0_onramp`.

## Day 01 — How a C++ Program Actually Builds
- Q: Name the three build stages of a translation unit and what each produces.
  A: Preprocess (textually pastes every #include and expands macros -> one big
     expanded source), compile (turns that TU into a .o object file, checking
     types/syntax), link (stitches all .o files + stdlib into an executable,
     resolving each name to its one definition).
- Q: Why does a missing #include give a COMPILE error but an undefined function
     give a LINK error?
  A: #include failure means the name was never pasted in, so the compiler can't
     even see it -> compile-time. A declared-and-called function that has no body
     compiles fine (the compiler trusts the declaration) but the linker can't
     find the definition -> "undefined reference", a link error.
- Q: Distinguish a declaration from a definition, and state the ODR.
  A: A declaration names something and its type (a promise it exists):
     `int add(int,int);`. A definition supplies the body/storage:
     `int add(int a,int b){return a+b;}`. ODR (One Definition Rule): each entity
     has exactly one definition program-wide — zero is a link error, two is a
     link error.
- Q: Why can a .cpp compile successfully against a function whose body lives in
     another file?
  A: Compilation only needs the DECLARATION to type-check the call and emit the
     object file; the actual binding to the one definition is deferred to the
     linker, which resolves it across all object files.

## Day 02 — Values, References, and Pointers
- Q: Contrast value, reference (T&), and pointer (T*) in one line each.
  A: Value = the variable IS the data; copying copies the data. Reference =
     another NAME for an existing object (no null, bound at creation, can't
     re-seat). Pointer = a variable holding an ADDRESS (nullable, reassignable,
     must be dereferenced with *).
- Q: State the practical parameter-passing rules interviewers expect.
  A: Read-only and possibly big (string, vector) -> `const T&` (no copy). Need to
     modify the caller's object -> `T&`. Small and cheap (int, double, pointer)
     -> by value. "I want my own copy to store" -> take by value and std::move it in.
- Q: What is a dangling reference/pointer and the one rule that prevents the
     common case?
  A: A reference or pointer that outlives what it named — e.g. the storage was
     reclaimed. The rule: never return a reference/pointer to a LOCAL variable;
     the local dies at the return, leaving you pointing at reclaimed stack memory
     (undefined behavior).
- Q: For value/reference/pointer, which make a mutation visible to the caller?
  A: Value: no — the callee mutates an independent copy. Reference: yes — it
     aliases the caller's object. Pointer: yes (when non-null) — dereferencing it
     writes through to the pointee's address.

## Day 03 — Stack, Heap, and Why C++ Has "Ownership"
- Q: Contrast stack (automatic) vs heap (dynamic) storage: lifetime and cost.
  A: Stack locals are created when control reaches them and destroyed
     automatically at scope-end in reverse order — fast, no bookkeeping, but gone
     the instant the scope exits. Heap memory from `new` outlives the current
     scope and lives until you `delete` it — you control the lifetime but must
     free it yourself.
- Q: Name the three classic bugs of manual heap management.
  A: Leak (forget to delete), double-free (delete twice -> corruption/crash), and
     use-after-free (touch memory after delete -> undefined behavior).
- Q: What question does "ownership" answer, and what is RAII's answer to it?
  A: Ownership answers "whose job is it to free this?" RAII ties a resource's
     lifetime to an object's lifetime: the destructor frees the resource
     automatically when the owner leaves scope, on every exit path including
     early returns and exceptions.
- Q: Why does unique_ptr beat manual new/delete for correctness?
  A: Manual delete is a human promise you must repeat on every code path
     (especially early-return and exception paths, where people forget).
     unique_ptr's destructor runs the delete automatically no matter how the
     scope is left, so there is no path to forget.

## Day 04 — Undefined Behavior and the Tools That Catch It
- Q: Define undefined behavior and why "it worked on my machine" proves nothing.
  A: UB = your program broke a language rule (out-of-bounds, use-after-free,
     uninitialized read, signed overflow, null deref, dangling ref); the compiler
     is then free to do ANYTHING. The optimizer assumes you never trigger UB, so
     code can appear to work at -O0 and miscompile at -O2 or on another CPU —
     testing can't prove its absence.
- Q: List several common UB sources you will actually hit.
  A: Out-of-bounds access (v[v.size()]), use-after-free, uninitialized read
     (`int x; if (x>0)`), signed overflow (INT_MAX+1), null dereference, and a
     dangling reference (returning a reference to a local).
- Q: What is your safety net for catching UB, and what does each tool catch?
  A: `-Wall -Wextra` (treat warnings as bugs), AddressSanitizer (out-of-bounds +
     use-after-free at runtime), UBSan (overflow, bad casts, etc.), and prefer
     `.at()` over `[]` while learning because it bounds-checks and throws instead
     of silently corrupting memory.

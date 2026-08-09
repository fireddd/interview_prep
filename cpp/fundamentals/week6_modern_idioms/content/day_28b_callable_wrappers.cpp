#include <cstddef>
#include <cstdio>
#include <functional>
#include <iostream>
#include <memory>
#include <new>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 28b: Callable Wrappers -- std::function Is Legacy, and What Replaced It
==========================================================================

Day 28 introduced lambdas and std::function. This day is the follow-up an
interviewer is really fishing for when they say "explain std::function." The
textbook answer recites type erasure, small-buffer optimization, and the
allocation fallback. That answer is correct and dated. The 2026 answer is that
std::function has two defects that cannot be fixed without breaking ABI, and the
standard has spent a decade shipping replacements.

DEFECT 1: IT LIES ABOUT CONST. std::function's operator() is const-qualified, but
it happily invokes a *mutable* lambda whose call operator is non-const. So a
`const std::function<void()>&` can mutate captured state -- const on the wrapper
tells you nothing about const on the thing inside. This was recognised as a
defect (LWG 2420 and the surrounding discussion), and it cannot be repaired:
changing the const-qualification of operator() changes the type's interface and
therefore its ABI. Every std::function in every shipped binary would break.

DEFECT 2: IT DEMANDS COPYABILITY. std::function requires its target to be
CopyConstructible, because the wrapper itself is copyable and the copy has to
copy the target. That means a lambda capturing a `unique_ptr`, a `promise`, or a
socket handle -- exactly the things a task or a completion handler holds -- cannot
go into a std::function at all. This is the single most common reason people hit
a wall of template error text when writing a thread pool.

THE REPLACEMENTS, and this is the list to have ready:

    std::move_only_function<Sig>   C++23. Drops the copyability requirement, and
                                   fixes const by putting the qualifier IN the
                                   signature: `move_only_function<void() const>`
                                   has a const operator(); `move_only_function<
                                   void()>` has a non-const one. The const-ness
                                   of the wrapper now matches the target. This
                                   is the default choice for task/handler types.

    std::copyable_function<Sig>    C++26. Same corrected design, but copyable --
                                   the honest successor to std::function itself.

    std::function_ref<Sig>         C++26. NON-OWNING: two pointers (the object
                                   and a thunk), never allocates, never copies
                                   the target. The right parameter type for a
                                   callback that does not outlive the call --
                                   which is most callbacks. Dangles if you store
                                   it.

WHY HFT CODEBASES MOSTLY SKIPPED std::function ENTIRELY: the small-buffer
optimization is IMPLEMENTATION-DEFINED. The standard never promised an SBO at
all, let alone a size. libstdc++ and libc++ pick different capacities, and the
rule is not simply "how many bytes did you capture" -- libstdc++ additionally
requires the target to be nothrow-move-constructible to qualify for the buffer.
So "small lambdas don't allocate" is folklore, not a guarantee, and an
unpredictable malloc on the order path is unacceptable. The hot-path answers are:
a template parameter (no erasure at all, the call inlines), function_ref for
non-owning callbacks, or a fixed-capacity wrapper with a compile-time size --
`inplace_function` from SG14 is the well-known one, and it static_asserts rather
than silently allocating.

This file measures the allocation, demonstrates the const defect as a printed
fact, and implements working stand-ins for move_only_function and function_ref
so the mechanism is code rather than vocabulary.

TOOLCHAIN NOTE: std::move_only_function is C++23 and std::function_ref is C++26;
neither is available on this repo's Apple clang / libc++ C++20 toolchain. The
MoveOnlyFunction and FunctionRef below are minimal stand-ins with the same shape
and the same fixes. Where the real thing is present the file says so at runtime.

What you will be able to do after this lesson:
    - Demonstrate, not just assert, that const std::function is not const.
    - Explain why the defect is unfixable (ABI) rather than merely unfixed.
    - Name and correctly choose between move_only_function, copyable_function,
      and function_ref.
    - Justify why a hot path uses a template or function_ref instead of any of
      them.

Interview checkpoints:
    - "Explain std::function." -> type erasure + SBO + allocation fallback, THEN
      the const defect, the copyability requirement, and the C++23/26 successors.
    - "Why can't they fix std::function?" -> operator()'s const-qualification is
      part of the ABI.
    - "Your thread pool won't compile with a unique_ptr capture. Why?" ->
      std::function requires CopyConstructible; use move_only_function.
    - "Does a small lambda allocate?" -> unspecified; the SBO is implementation-
      defined and libstdc++ also requires nothrow-move. Never rely on it.
*/


// --- Global allocation counter, so "it allocates" is measured, not claimed ----
namespace {
std::size_t g_allocs = 0;
}

void* operator new(std::size_t n) {
    ++g_allocs;
    if (void* p = std::malloc(n)) return p;
    throw std::bad_alloc();
}
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// --- A stand-in for C++23 std::move_only_function ----------------------------
// Two fixes over std::function: (1) the target need not be copyable, so it can
// own a unique_ptr; (2) operator() is NOT const, so a const wrapper cannot
// mutate the target. The real C++23 type expresses (2) by letting you write the
// qualifier in the signature -- move_only_function<void() const> -- so you opt
// into a const operator() only when the target genuinely supports one.
template <class Sig>
class MoveOnlyFunction;

template <class R, class... Args>
class MoveOnlyFunction<R(Args...)> {
    struct Concept {
        virtual ~Concept() = default;
        virtual R invoke(Args... args) = 0;
    };
    template <class F>
    struct Model final : Concept {
        F f;
        explicit Model(F fn) : f(std::move(fn)) {}
        R invoke(Args... args) override {
            return f(std::forward<Args>(args)...);
        }
    };
    std::unique_ptr<Concept> impl_;

public:
    MoveOnlyFunction() = default;

    template <class F,
              class = std::enable_if_t<
                  !std::is_same_v<std::decay_t<F>, MoveOnlyFunction>>>
    MoveOnlyFunction(F&& f)  // NOLINT: implicit, like the standard type
        : impl_(std::make_unique<Model<std::decay_t<F>>>(std::forward<F>(f))) {}

    // Move-only, exactly like the target it is allowed to hold.
    MoveOnlyFunction(MoveOnlyFunction&&) noexcept = default;
    MoveOnlyFunction& operator=(MoveOnlyFunction&&) noexcept = default;

    // NON-const on purpose. This is the fix.
    R operator()(Args... args) {
        return impl_->invoke(std::forward<Args>(args)...);
    }
    explicit operator bool() const noexcept { return impl_ != nullptr; }
};

// --- A stand-in for C++26 std::function_ref ----------------------------------
// Non-owning: a pointer to the callable plus a thunk that knows how to call it.
// Two pointers, trivially copyable, and it can NEVER allocate because it never
// takes ownership of anything. The right parameter type for "call me back during
// this call". Storing one past the lifetime of the referent dangles -- that is
// the whole hazard, and it is the same hazard as std::string_view.
template <class Sig>
class FunctionRef;

template <class R, class... Args>
class FunctionRef<R(Args...)> {
    void* obj_ = nullptr;
    R (*thunk_)(void*, Args...) = nullptr;

public:
    template <class F,
              class = std::enable_if_t<
                  !std::is_same_v<std::decay_t<F>, FunctionRef>>>
    FunctionRef(F&& f) noexcept  // NOLINT: implicit, like the standard type
        : obj_(const_cast<void*>(
              static_cast<const void*>(std::addressof(f)))),
          thunk_([](void* o, Args... args) -> R {
              using Target = std::remove_reference_t<F>;
              return (*static_cast<Target*>(o))(std::forward<Args>(args)...);
          }) {}

    R operator()(Args... args) const {
        return thunk_(obj_, std::forward<Args>(args)...);
    }
};


// --- Demos -------------------------------------------------------------------

// The defect, as an observable fact rather than a claim.
void demo_const_defect() {
    std::cout << "Demo 1: const std::function is not const\n";

    int calls = 0;
    std::function<void()> f = [n = 0, &calls]() mutable {
        ++n;            // mutating CAPTURED state through a mutable lambda
        calls = n;
    };

    const std::function<void()>& cf = f;   // a CONST reference...
    cf();                                  // ...which compiles and mutates.
    cf();
    std::cout << "  invoked a mutable lambda twice through a const reference; "
                 "captured n is now " << calls << '\n';
    std::cout << "  std::function::operator() is const-qualified but forwards to\n"
                 "  a NON-const call operator. const on the wrapper says nothing\n"
                 "  about const on the target.\n";

    // The type system agrees, and will tell you so:
    std::cout << "  is_invocable_v<const std::function<void()>&>      = "
              << std::boolalpha
              << std::is_invocable_v<const std::function<void()>&> << '\n';
    std::cout << "  is_invocable_v<const MoveOnlyFunction<void()>&>   = "
              << std::is_invocable_v<const MoveOnlyFunction<void()>&>
              << "   <- the fix\n";
    std::cout << "  Unfixable in std::function: the const-qualification of\n"
                 "  operator() is part of the mangled name, so changing it is an\n"
                 "  ABI break for every binary that already links against it.\n";
}

// The copyability requirement, and what it costs you in a thread pool.
void demo_move_only_target() {
    std::cout << "Demo 2: std::function cannot hold a move-only target\n";

    auto make_task = [] {
        auto payload = std::make_unique<int>(42);   // move-only capture
        return [p = std::move(payload)] { return *p; };
    };
    using Task = decltype(make_task());

    std::cout << "  is_copy_constructible_v<Task> = " << std::boolalpha
              << std::is_copy_constructible_v<Task>
              << "   (it captured a unique_ptr)\n";
    std::cout << "  std::function REQUIRES a CopyConstructible target, so\n"
                 "    std::function<int()> f = make_task();\n"
                 "  does not compile. Uncomment it to see the wall of text.\n";

    // AND HERE IS THE NASTY PART -- the trait lies:
    std::cout << "  is_constructible_v<std::function<int()>, Task> = "
              << std::is_constructible_v<std::function<int()>, Task>
              << "   <- WRONG, and it still won't compile\n";
    std::cout << "  The CopyConstructible requirement is a *Mandates* (a hard\n"
                 "  error inside the constructor body), NOT a constraint on the\n"
                 "  constructor. So it does not remove the overload, the type\n"
                 "  trait reports true, you cannot SFINAE on it, and you find out\n"
                 "  as 200 lines of error text from deep inside <functional>.\n";

    MoveOnlyFunction<int()> task = make_task();
    std::cout << "  MoveOnlyFunction holds the same target and returns "
              << task() << "   <- the fix\n";
    std::cout << "  Every thread pool that stores std::function<void()> has this\n"
                 "  wall waiting for the first task that owns a resource. C++23\n"
                 "  std::move_only_function is the answer.\n";
}

// The SBO is implementation-defined. Measure it instead of trusting it.
void demo_sbo_is_unspecified() {
    std::cout << "Demo 3: the small-buffer optimization is not a guarantee\n";
    std::cout << "  sizeof(std::function<void()>)  = "
              << sizeof(std::function<void()>) << " bytes\n";
    std::cout << "  sizeof(FunctionRef<void()>)    = "
              << sizeof(FunctionRef<void()>)
              << " bytes  (object + thunk, always)\n";

    std::cout << "  capture bytes -> allocations when constructing a std::function:\n";
    {
        std::size_t before = g_allocs;
        char small[8]{};
        std::function<void()> f1 = [small] { (void)small; };
        std::size_t a1 = g_allocs - before;

        before = g_allocs;
        char medium[32]{};
        std::function<void()> f2 = [medium] { (void)medium; };
        std::size_t a2 = g_allocs - before;

        before = g_allocs;
        char large[256]{};
        std::function<void()> f3 = [large] { (void)large; };
        std::size_t a3 = g_allocs - before;

        std::cout << "      8-byte capture:   " << a1 << " allocation(s)\n";
        std::cout << "     32-byte capture:   " << a2 << " allocation(s)\n";
        std::cout << "    256-byte capture:   " << a3 << " allocation(s)\n";

        // Keep them observable so nothing above is optimized away.
        f1(); f2(); f3();
    }
    std::cout << "  Those numbers are THIS stdlib's. libstdc++ picks a different\n"
                 "  capacity and additionally requires the target to be nothrow-\n"
                 "  move-constructible to qualify for the buffer at all. The\n"
                 "  standard promises no buffer whatsoever. 'Small lambdas don't\n"
                 "  allocate' is folklore -- and an unpredictable malloc on the\n"
                 "  order path is exactly the tail latency you are hired to remove.\n";
}

// The non-owning wrapper: zero allocations by construction.
void demo_function_ref() {
    std::cout << "Demo 4: function_ref -- non-owning, cannot allocate\n";

    // A callback consumer written against FunctionRef takes ANY callable without
    // erasing it onto the heap and without being a template itself.
    auto for_each_price = [](const std::vector<int>& px,
                             FunctionRef<void(int)> cb) {
        for (int p : px) cb(p);
    };

    std::vector<int> prices{100, 101, 102};
    long total = 0;
    char fat[256]{};                       // a capture far beyond any SBO

    const std::size_t before = g_allocs;
    for_each_price(prices, [&total, &fat](int p) {
        (void)fat;
        total += p;
    });
    const std::size_t after = g_allocs;

    std::cout << "  summed " << prices.size() << " prices with a 256-byte capture\n";
    std::cout << "  total=" << total << "  allocations=" << (after - before)
              << "  <- zero, by construction\n";
    std::cout << "  THE HAZARD: FunctionRef points at the caller's lambda. Store\n"
                 "  one beyond that lambda's lifetime and you have a dangling\n"
                 "  pointer -- the same failure mode as string_view. Use it for\n"
                 "  parameters, never for members.\n";
}

void demo_what_to_reach_for() {
    std::cout << "Demo 5: the decision table (commentary)\n";
    std::cout <<
        "  callback that does NOT outlive the call   -> function_ref (C++26)\n"
        "     ... or a template parameter, if you can afford the header/instantiation\n"
        "  owned task, moved into a queue            -> move_only_function (C++23)\n"
        "  owned callable that must be copyable      -> copyable_function (C++26)\n"
        "  hot path, size known at compile time      -> a fixed-capacity wrapper\n"
        "     (SG14 inplace_function) which static_asserts instead of allocating\n"
        "  hot path, one call site                   -> no erasure at all: make it\n"
        "     a template parameter so the call inlines\n"
        "  legacy interop / pre-C++23 codebase       -> std::function, knowing both\n"
        "     defects and saying so\n";

#ifdef __cpp_lib_move_only_function
    std::cout << "  This toolchain HAS std::move_only_function (__cpp_lib_"
                 "move_only_function="
              << __cpp_lib_move_only_function << ") -- prefer it over the\n"
                 "  stand-in above.\n";
#else
    std::cout << "  This toolchain does NOT have std::move_only_function; the\n"
                 "  stand-in above is the shape to recognise when you meet it.\n";
#endif
}

}  // namespace curriculum


int main() {
    std::cout << "Day 28b: Callable Wrappers -- std::function and Its Successors\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "std::function's const defect, and why ABI makes it unfixable",
        "the CopyConstructible requirement that breaks move-only tasks",
        "std::move_only_function (C++23): qualifier in the signature",
        "std::copyable_function (C++26): the honest successor",
        "std::function_ref (C++26): non-owning, two pointers, no allocation",
        "the SBO is implementation-defined -- measure, never assume"
    });
    curriculum::demo_const_defect();
    std::cout << '\n';
    curriculum::demo_move_only_target();
    std::cout << '\n';
    curriculum::demo_sbo_is_unspecified();
    std::cout << '\n';
    curriculum::demo_function_ref();
    std::cout << '\n';
    curriculum::demo_what_to_reach_for();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. std::function's operator() is const but calls a non-const target,\n"
        "     so a const std::function can mutate. Demonstrated above.\n"
        "  2. That defect is UNFIXABLE, not merely unfixed: the qualifier is part\n"
        "     of the ABI, so a fix would break every linked binary.\n"
        "  3. std::function also requires a CopyConstructible target, so it\n"
        "     cannot hold a unique_ptr capture -- the classic thread-pool wall.\n"
        "  4. C++23 std::move_only_function fixes both: move-only targets, and\n"
        "     the const-ness moves into the signature (void() const).\n"
        "     C++26 adds std::copyable_function for the copyable case.\n"
        "  5. C++26 std::function_ref is non-owning -- two pointers, never\n"
        "     allocates -- and is the right type for a callback PARAMETER. It\n"
        "     dangles if stored, exactly like string_view.\n"
        "  6. The small-buffer optimization is implementation-defined and the\n"
        "     standard promises nothing. HFT hot paths use a template parameter\n"
        "     or a fixed-capacity wrapper that static_asserts, so there is no\n"
        "     malloc hiding on the order path.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::move_only_function (C++23): note how the const/&/&&
//   qualifier is written INTO the template argument's signature, which is the
//   design fix for std::function's const defect.
//   https://en.cppreference.com/w/cpp/utility/functional/move_only_function
// - cppreference — std::copyable_function (C++26) and std::function_ref (C++26):
//   the owning-copyable and non-owning members of the same corrected family.
//   https://en.cppreference.com/w/cpp/utility/functional/copyable_function
//   https://en.cppreference.com/w/cpp/utility/functional/function_ref
// - P0792 — "function_ref: a non-owning reference to a Callable" (Vittorio
//   Romeo): the rationale, including why a callback parameter should never own.
//   https://wg21.link/p0792
// - P0288 — "move_only_function": the paper that states the const-correctness
//   and copyability problems with std::function directly.
//   https://wg21.link/p0288
// - SG14 inplace_function — a fixed-capacity callable wrapper that fails to
//   compile rather than silently allocating; the pattern HFT codebases use.
//   https://github.com/WG21-SG14/SG14/blob/master/include/sg14/inplace_function.h
// =============================================================================

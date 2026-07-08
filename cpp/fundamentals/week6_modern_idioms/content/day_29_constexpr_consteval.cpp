#include <array>
#include <cstdint>
#include <iostream>
#include <string_view>
#include <type_traits>

/*
Day 29: constexpr, consteval, constinit
=======================================

Compile-time computation moves work from run time (nanoseconds you cannot
afford on the hot path) to build time (free at run time). C++ gives you a
graded vocabulary: `constexpr` means "usable at compile time IF the inputs
allow, otherwise fall back to run time"; `consteval` (C++20) means "immediate
function -- MUST run at compile time, every call is folded away"; `constinit`
(C++20) means "this static/thread-local MUST be constant-initialized" (killing
the static-initialization-order fiasco without forcing const). In HFT you use
these to bake lookup tables, bitmasks, fixed-point scales, and protocol
constants into the binary so the hot path just reads a ready-made value.

Topics Covered:
    1. constexpr functions and variables: compile-time when the context demands
    2. consteval: immediate functions that must fold at compile time
    3. constinit: guarantee constant initialization of statics (no SIOF)
    4. if constexpr: compile-time branch that discards the untaken arm
    5. building compile-time tables (std::array filled by a constexpr loop)
    6. constexpr limits and how they relaxed across C++14/17/20
    7. HFT angle: precompute tables/masks/scales into the binary, zero run-time cost

Expert checkpoints:
    - State the difference between "may run at compile time" and "must".
    - Explain why consteval calls cannot appear in a run-time-only context.
    - Explain how constinit differs from const and from constexpr.
    - Know that if constexpr discards (does not compile the body of) the dead arm.
    - Force compile-time evaluation with a constexpr/consteval result in an
      array bound, template arg, or static_assert.
*/


namespace curriculum {

// --- constexpr: usable at compile time, or at run time --------------------
// The SAME function serves both worlds. In a constant-expression context it is
// folded; called with run-time inputs it executes normally.
constexpr std::uint64_t factorial(std::uint64_t n) {
    std::uint64_t result = 1;
    for (std::uint64_t i = 2; i <= n; ++i) result *= i;  // loops allowed since C++14
    return result;
}

void demo_constexpr_dual_use() {
    std::cout << "Demo: one constexpr function, compile-time AND run-time\n";
    constexpr std::uint64_t ct = factorial(10);   // folded at compile time
    static_assert(ct == 3628800);                 // proven at compile time
    std::uint64_t n = 5;                          // run-time value
    std::cout << "  compile-time 10! = " << ct
              << "  run-time " << n << "! = " << factorial(n) << '\n';
}

// --- consteval: immediate function, must fold at compile time --------------
// Every call is evaluated during translation; you cannot pass a run-time value.
// Great for enforcing that a constant really is computed at build time.
consteval std::uint32_t bit_mask(unsigned width) {
    return width >= 32 ? 0xFFFFFFFFu : ((1u << width) - 1u);
}

void demo_consteval() {
    std::cout << "Demo: consteval forces build-time evaluation\n";
    constexpr std::uint32_t low12 = bit_mask(12);  // must be a constant expr
    static_assert(low12 == 0xFFF);
    std::cout << "  consteval bit_mask(12) = 0x" << std::hex << low12
              << std::dec << '\n';
    // bit_mask(runtime_width);  // would NOT compile: needs a constant argument
}

// --- constinit: guarantee constant initialization of a static --------------
// Solves the static-initialization-order fiasco: the object is initialized at
// compile time (no run-time init, no ordering dependency) but stays mutable,
// unlike const/constexpr. Must be a namespace-scope or static/thread_local var.
constinit int g_session_epoch = 20240101;  // constant-initialized, still writable

void demo_constinit() {
    std::cout << "Demo: constinit -> constant init, still mutable\n";
    g_session_epoch += 1;  // legal: constinit is not const
    std::cout << "  g_session_epoch after mutation = " << g_session_epoch << '\n';
}

// --- if constexpr: compile-time branch, dead arm is discarded --------------
// The untaken branch is not instantiated, so each arm may contain code that is
// only valid for its type. This is the modern replacement for tag dispatch/SFINAE
// in many cases.
template <class T>
std::string_view describe(const T&) {
    if constexpr (std::is_integral_v<T>) {
        return "integral";
    } else if constexpr (std::is_floating_point_v<T>) {
        return "floating-point";
    } else {
        return "other";
    }
}

void demo_if_constexpr() {
    std::cout << "Demo: if constexpr selects a branch at compile time\n";
    std::cout << "  describe(42)   = " << describe(42) << '\n';
    std::cout << "  describe(3.14) = " << describe(3.14) << '\n';
    std::cout << "  describe(\"x\")  = " << describe("x") << '\n';
}

// --- Building a compile-time lookup table -----------------------------------
// A constexpr function returning std::array runs a loop at build time; the
// result is embedded in the binary. On the hot path you just index into it.
constexpr std::array<std::uint32_t, 16> make_pow10_table() {
    std::array<std::uint32_t, 16> t{};
    std::uint32_t value = 1;
    for (std::size_t i = 0; i < t.size(); ++i) {
        t[i] = value;
        if (i < 9) value *= 10;  // avoid overflow past 10^9 in 32 bits
    }
    return t;
}

void demo_compile_time_table() {
    std::cout << "Demo: constexpr-built power-of-ten table baked into the binary\n";
    constexpr auto pow10 = make_pow10_table();      // computed at compile time
    static_assert(pow10[0] == 1 && pow10[3] == 1000);
    std::cout << "  pow10[6] = " << pow10[6]
              << " pow10[9] = " << pow10[9] << '\n';
    // Use the constexpr result where a constant is REQUIRED (an array bound):
    std::array<int, make_pow10_table()[1]> ten_slots{};  // size 10
    std::cout << "  array sized by constexpr result: " << ten_slots.size() << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 29: constexpr, consteval, constinit\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_constexpr_dual_use();
    curriculum::demo_consteval();
    curriculum::demo_constinit();
    curriculum::demo_if_constexpr();
    curriculum::demo_compile_time_table();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. constexpr = usable at compile time when the context demands it,\n";
    std::cout << "     otherwise it runs at run time -- one function, both worlds.\n";
    std::cout << "  2. consteval = immediate function; every call MUST fold at compile\n";
    std::cout << "     time, so you cannot feed it a run-time argument.\n";
    std::cout << "  3. constinit = guaranteed constant initialization of a static/thread\n";
    std::cout << "     local; kills the init-order fiasco but stays mutable (not const).\n";
    std::cout << "  4. if constexpr picks a branch at compile time and discards the other,\n";
    std::cout << "     so each arm only needs to be valid for its own type.\n";
    std::cout << "  5. A constexpr function can build std::array tables at compile time;\n";
    std::cout << "     the result is embedded in the binary and indexable for free.\n";
    std::cout << "  6. HFT: bake lookup tables, bitmasks, and scales into the binary so\n";
    std::cout << "     the hot path only reads precomputed constants.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — constexpr specifier: "usable at compile time if the inputs
//   allow, else at run time"; how the rules relaxed across C++14/17/20.
//   https://en.cppreference.com/w/cpp/language/constexpr
// - cppreference — consteval specifier: immediate functions that MUST fold at
//   compile time; every call is evaluated away.
//   https://en.cppreference.com/w/cpp/language/consteval
// - cppreference — constinit specifier: guarantee constant initialization of a
//   static/thread-local, killing the static-init-order fiasco without const.
//   https://en.cppreference.com/w/cpp/language/constinit
// =============================================================================

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string_view>
#include <type_traits>

/*
Exercise - Day 29: constexpr, consteval, constinit
==================================================

Problem:
    Implement four compile-time-capable helpers in `curriculum`.

    1. ipow(base, exp): constexpr integer power (base^exp), usable at compile
       time or run time.
    2. checked_len(s): consteval that returns s.size() -- forced to fold at
       compile time at every call site.
    3. factorials(): constexpr function building an array<uint64_t,6> of 0!..5!
       with a loop, so it can seed a compile-time table.
    4. type_tag(x): use `if constexpr` on type traits to return 1 for integral,
       2 for floating-point, 0 otherwise. The untaken branches are discarded.

    NOTE: tests() uses runtime assert() (not static_assert) so the shipped stub
    file still COMPILES; a correct implementation makes every assert pass.

Quiz:
Q1: constexpr vs consteval?
A1: constexpr MAY run at compile time (else at run time); consteval MUST run at
    compile time -- every call is an immediate, folded invocation.

Q2: What does constinit guarantee, and how does it differ from const?
A2: it guarantees constant (compile-time) initialization of a static/thread-local
    (avoiding the static-init-order fiasco), but the object stays MUTABLE -- const
    would additionally forbid modification.

Q3: Why is `if constexpr` different from a normal `if` with a compile-time condition?
A3: the untaken branch is discarded (not instantiated), so it may legally contain
    code that is only valid for the other type/branch.
*/


namespace curriculum {

// constexpr: base^exp, at compile time or run time.
constexpr std::uint64_t ipow(std::uint64_t base, unsigned exp) {
    // TODO(you): multiply base into an accumulator exp times.
    (void)base;
    (void)exp;
    return 0;
}

// consteval: must fold at compile time; returns the length of a string_view.
consteval std::size_t checked_len(std::string_view s) {
    // TODO(you): return s.size();
    (void)s;
    return 0;
}

// constexpr table builder: t[i] = i! for i in 0..5.
constexpr std::array<std::uint64_t, 6> factorials() {
    std::array<std::uint64_t, 6> t{};
    // TODO(you): t[0] = 1; then t[i] = t[i-1] * i.
    return t;
}

// if constexpr branch selection on type traits.
template <class T>
constexpr int type_tag(const T& value) {
    // TODO(you):
    //   if constexpr (std::is_integral_v<T>)            return 1;
    //   else if constexpr (std::is_floating_point_v<T>) return 2;
    //   else                                            return 0;
    (void)value;
    return -1;
}

}  // namespace curriculum


static void tests() {
    assert(curriculum::ipow(2, 10) == 1024);
    assert(curriculum::ipow(3, 4) == 81);
    assert(curriculum::ipow(5, 0) == 1);

    assert(curriculum::checked_len("fixed") == 5);
    assert(curriculum::checked_len("") == 0);

    auto ft = curriculum::factorials();
    assert(ft[0] == 1);
    assert(ft[3] == 6);
    assert(ft[5] == 120);

    assert(curriculum::type_tag(1) == 1);
    assert(curriculum::type_tag(1.0) == 2);
    assert(curriculum::type_tag("x") == 0);  // const char* -> neither
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

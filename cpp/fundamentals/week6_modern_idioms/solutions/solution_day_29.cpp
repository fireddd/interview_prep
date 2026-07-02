#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string_view>
#include <type_traits>

/*
Solution - Day 29: constexpr, consteval, constinit
==================================================
Complete, self-checking implementation. See exercises/exercise_day_29.cpp for
the problem statement and quiz. The extra static_asserts below prove the helpers
are genuinely usable in constant expressions.
*/


namespace curriculum {

constexpr std::uint64_t ipow(std::uint64_t base, unsigned exp) {
    std::uint64_t r = 1;
    for (unsigned i = 0; i < exp; ++i) r *= base;
    return r;
}

consteval std::size_t checked_len(std::string_view s) { return s.size(); }

constexpr std::array<std::uint64_t, 6> factorials() {
    std::array<std::uint64_t, 6> t{};
    t[0] = 1;
    for (std::size_t i = 1; i < t.size(); ++i) t[i] = t[i - 1] * i;
    return t;
}

template <class T>
constexpr int type_tag(const T& value) {
    (void)value;
    if constexpr (std::is_integral_v<T>)            return 1;
    else if constexpr (std::is_floating_point_v<T>) return 2;
    else                                            return 0;
}

}  // namespace curriculum


// These prove genuine compile-time usability (not required by tests(), but nice).
static_assert(curriculum::ipow(2, 10) == 1024);
static_assert(curriculum::checked_len("fixed") == 5);
static_assert(curriculum::factorials()[5] == 120);
static_assert(curriculum::type_tag(1) == 1 && curriculum::type_tag(1.0) == 2);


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

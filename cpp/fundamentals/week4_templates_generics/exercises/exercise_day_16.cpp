#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <string>
#include <type_traits>

/*
Exercise - Day 16: Function and Class Templates
===============================================

Instructions:
    1. Read the quiz answers, then implement every TODO(you) so that tests()
       passes. The file compiles as given but ABORTS on an assertion until the
       stubs are filled in.
    2. Compile & run:  clang++ -std=c++20 -Wall -Wextra exercise_day_16.cpp -o ex && ./ex

Problem:
    Build a small generic toolkit that exercises each instantiation mechanism:
      (a) a function template `clamp_value(v, lo, hi)`;
      (b) a class template `Ring<T, N>` (fixed-capacity circular buffer);
      (c) a trait `is_ring` that is true only for Ring instantiations, expressed
          with a partial specialization;
      (d) a full specialization of a `Formatter<T>` for bool.

Quiz:
Q1: Can a function template be partially specialized?
A1: No. You overload it or delegate to a partially specialized class template.

Q2: What is a non-type template parameter (NTTP)?
A2: A compile-time constant (e.g. std::size_t N) baked into the type; Ring<int,4>
    and Ring<int,8> are distinct, unrelated types.

Q3: Why must templates usually live in headers?
A3: The definition must be visible at each instantiation point; the compiler
    generates code per instantiation, so a separate .cpp definition would not
    be seen unless explicitly instantiated.

*/


namespace curriculum {

// (a) Function template: return v clamped into [lo, hi].
template <typename T>
T clamp_value(T v, T lo, T hi) {
    // TODO(you): return lo if v < lo, hi if hi < v, otherwise v.
    (void)lo;
    (void)hi;
    return v;  // wrong: no clamping yet
}

// (b) Class template with an NTTP capacity: a fixed-size circular buffer.
template <typename T, std::size_t N>
class Ring {
public:
    void push(const T& v) {
        // TODO(you): store v at head_, advance head_ modulo N, and grow count_
        //            up to N.
        (void)v;  // wrong: drops the value
    }
    std::size_t size() const {
        // TODO(you): return the number of live elements.
        return 0;  // wrong sentinel
    }
    static constexpr std::size_t capacity() { return N; }
    T newest() const {
        // TODO(you): return the most recently pushed element.
        return {};  // wrong: default-constructed
    }

private:
    std::array<T, N> buf_{};
    std::size_t head_ = 0;
    std::size_t count_ = 0;
};

// (c) Trait via partial specialization: is_ring<X> is true only for Ring<T,N>.
template <typename>
struct is_ring : std::false_type {};
// TODO(you): add a partial specialization `is_ring<Ring<T, N>> : std::true_type`.
template <typename X>
inline constexpr bool is_ring_v = is_ring<X>::value;

// (d) Formatter primary + full specialization for bool.
template <typename T>
struct Formatter {
    static std::string fmt(const T& v) { return std::to_string(v); }
};
template <>
struct Formatter<bool> {
    static std::string fmt(bool v) {
        // TODO(you): return "true"/"false".
        (void)v;
        return "?";  // wrong
    }
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // (a) clamp_value.
    assert(clamp_value(15, 0, 10) == 10);
    assert(clamp_value(-3, 0, 10) == 0);
    assert(clamp_value(5, 0, 10) == 5);

    // (b) Ring capacity is already correct; size/newest are yours to implement.
    static_assert(Ring<int, 3>::capacity() == 3);
    Ring<int, 3> r;
    r.push(1);
    r.push(2);
    r.push(3);
    r.push(4);  // overwrites the oldest (1)
    assert(r.size() == 3);
    assert(r.newest() == 4);

    // (c) is_ring trait.
    static_assert(!is_ring_v<int>);  // already true in the stub
    const bool ring_is_ring = is_ring_v<Ring<int, 3>>;
    assert(ring_is_ring == true);  // fails until you add the partial spec

    // (d) Formatter.
    assert(Formatter<int>::fmt(42) == "42");
    assert(Formatter<bool>::fmt(true) == "true");
    assert(Formatter<bool>::fmt(false) == "false");
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

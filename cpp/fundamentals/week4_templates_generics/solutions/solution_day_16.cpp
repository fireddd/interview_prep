#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <string>
#include <type_traits>

/*
Solution - Day 16: Function and Class Templates
===============================================

Reference implementation. Compile & run:
    clang++ -std=c++20 -Wall -Wextra solution_day_16.cpp -o sol && ./sol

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

// (a) Function template.
template <typename T>
T clamp_value(T v, T lo, T hi) {
    return (v < lo) ? lo : (hi < v) ? hi : v;
}

// (b) Class template with an NTTP capacity: a fixed-size circular buffer.
template <typename T, std::size_t N>
class Ring {
public:
    void push(const T& v) {
        buf_[head_] = v;
        head_ = (head_ + 1) % N;
        if (count_ < N) ++count_;
    }
    std::size_t size() const { return count_; }
    static constexpr std::size_t capacity() { return N; }
    T newest() const { return buf_[(head_ + N - 1) % N]; }

private:
    std::array<T, N> buf_{};
    std::size_t head_ = 0;
    std::size_t count_ = 0;
};

// (c) Trait via partial specialization: is_ring<X> is true only for Ring<T,N>.
template <typename>
struct is_ring : std::false_type {};
template <typename T, std::size_t N>
struct is_ring<Ring<T, N>> : std::true_type {};
template <typename X>
inline constexpr bool is_ring_v = is_ring<X>::value;

// (d) Formatter primary + full specialization for bool.
template <typename T>
struct Formatter {
    static std::string fmt(const T& v) { return std::to_string(v); }
};
template <>
struct Formatter<bool> {
    static std::string fmt(bool v) { return v ? "true" : "false"; }
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // (a) clamp_value.
    assert(clamp_value(15, 0, 10) == 10);
    assert(clamp_value(-3, 0, 10) == 0);
    assert(clamp_value(5, 0, 10) == 5);

    // (b) Ring.
    static_assert(Ring<int, 3>::capacity() == 3);
    Ring<int, 3> r;
    r.push(1);
    r.push(2);
    r.push(3);
    r.push(4);  // overwrites the oldest (1)
    assert(r.size() == 3);
    assert(r.newest() == 4);

    // (c) is_ring trait.
    static_assert(!is_ring_v<int>);
    static_assert(is_ring_v<Ring<int, 3>>);
    const bool ring_is_ring = is_ring_v<Ring<int, 3>>;
    assert(ring_is_ring == true);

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

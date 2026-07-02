#include <array>
#include <cstddef>
#include <iostream>
#include <string>
#include <type_traits>
#include <vector>

/*
Exercise - Day 16: Function and Class Templates
===============================================

Instructions:
    1. Read the quiz answers, then implement the TODOs in your head (or a scratch
       copy) before reading solution_demo().
    2. Compile directly:  g++ -std=c++20 -pthread exercise_day_16.cpp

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

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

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


void todo_practice() {
    std::cout << "TODO practice for Day 16:\n";
    std::cout << "  - Add a partial specialization Formatter<T*> that prints \"ptr\".\n";
    std::cout << "  - Give Ring an oldest() accessor and a compile-time full() check.\n";
    std::cout << "  - Prove is_ring_v<int> is false and is_ring_v<Ring<int,4>> is true.\n";
}

void solution_demo() {
    using namespace curriculum;
    std::cout << "\nReference solution demo:\n";
    print_topics({
        "function template instantiation",
        "class template with an NTTP capacity",
        "trait via partial specialization",
        "full specialization for bool"
    });

    std::cout << "  clamp_value(15, 0, 10) = " << clamp_value(15, 0, 10) << '\n';
    std::cout << "  clamp_value(-3, 0, 10) = " << clamp_value(-3, 0, 10) << '\n';

    Ring<int, 3> r;
    r.push(1); r.push(2); r.push(3); r.push(4);  // 1 overwritten
    std::cout << "  Ring<int,3> size=" << r.size() << " cap=" << r.capacity()
              << " newest=" << r.newest() << '\n';

    std::cout << "  is_ring_v<int>          = " << is_ring_v<int> << '\n';
    std::cout << "  is_ring_v<Ring<int,3>>  = " << is_ring_v<Ring<int, 3>> << '\n';

    std::cout << "  Formatter<int>::fmt(42)   = " << Formatter<int>::fmt(42) << '\n';
    std::cout << "  Formatter<bool>::fmt(true)= " << Formatter<bool>::fmt(true) << '\n';
}

int main() {
    todo_practice();
    solution_demo();
    return 0;
}

#include <array>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <memory>
#include <string>
#include <type_traits>
#include <vector>

/*
Day 16: Function and Class Templates
====================================

This C++ module opens the week on templates and generic programming. Templates
are the mechanism behind zero-overhead generic code in C++: the compiler stamps
out a fresh, fully typed function or class for each set of template arguments, so
there is no runtime dispatch, no boxing, and every call can be inlined.

Topics Covered:
    1. function templates and implicit instantiation
    2. class templates and explicit template arguments
    3. explicit (full) specialization
    4. partial specialization (class templates only)
    5. non-type template parameters (NTTP)
    6. two-phase name lookup and the `template`/`typename` disambiguators
    7. templates are compiled per-instantiation: header-only, code-bloat trade-offs

Expert checkpoints:
    - State when a template is instantiated and what "implicit instantiation" means.
    - Explain why function templates cannot be partially specialized (only overloaded).
    - Explain why every instantiation is a distinct type/function with its own code.
    - Identify the ODR and linkage implications of defining templates in headers.

HFT angle:
    Templates let a low-latency shop write one `RingBuffer<T, N>` or one
    `price_to_ticks<Instrument>` and get monomorphized, branch-free, inlinable
    code for every instrument type -- no virtual dispatch on the hot path. The
    cost is compile time and code bloat, both of which matter when a binary must
    fit in the instruction cache.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ---------------------------------------------------------------------------
// 1. Function templates: the compiler deduces T from the call site and stamps
//    out one concrete function per distinct T actually used.
// ---------------------------------------------------------------------------
template <typename T>
T max_value(T a, T b) {
    return (a < b) ? b : a;
}

void demo_function_template() {
    std::cout << "Demo: function template implicit instantiation\n";
    // max_value<int> and max_value<double> are two separate functions.
    std::cout << "  max_value(3, 7)     = " << max_value(3, 7) << '\n';
    std::cout << "  max_value(2.5, 1.5) = " << max_value(2.5, 1.5) << '\n';
    // Explicit template argument forces the type when deduction would be ambiguous.
    std::cout << "  max_value<long>(1, 2) = " << max_value<long>(1, 2) << '\n';
}

// ---------------------------------------------------------------------------
// 2. Class templates with a non-type template parameter (the capacity N).
//    N is a compile-time constant, so the buffer storage is stack-allocated
//    and its size is baked into the type -- a Vector<4> is a different type
//    from a Vector<8>.
// ---------------------------------------------------------------------------
template <typename T, std::size_t N>
class FixedVector {
public:
    void push(const T& v) {
        if (size_ < N) data_[size_++] = v;
    }
    T sum() const {
        T total{};
        for (std::size_t i = 0; i < size_; ++i) total += data_[i];
        return total;
    }
    std::size_t size() const { return size_; }
    static constexpr std::size_t capacity() { return N; }

private:
    std::array<T, N> data_{};
    std::size_t size_ = 0;
};

void demo_class_template() {
    std::cout << "Demo: class template with a non-type parameter (capacity)\n";
    FixedVector<int, 4> v;
    v.push(10);
    v.push(20);
    v.push(30);
    std::cout << "  capacity=" << v.capacity() << " size=" << v.size()
              << " sum=" << v.sum() << '\n';
}

// ---------------------------------------------------------------------------
// 3. Explicit (full) specialization: override the primary template for one
//    exact set of arguments. Here bool is packed differently.
// ---------------------------------------------------------------------------
template <typename T>
struct TypeTraits {
    static std::string name() { return "generic"; }
    static constexpr std::size_t bits = sizeof(T) * 8;
};

template <>
struct TypeTraits<bool> {
    static std::string name() { return "bool (specialized)"; }
    static constexpr std::size_t bits = 1;  // logically 1 bit, not sizeof*8
};

void demo_full_specialization() {
    std::cout << "Demo: full specialization of a class template\n";
    std::cout << "  TypeTraits<int>::name()  = " << TypeTraits<int>::name()
              << " bits=" << TypeTraits<int>::bits << '\n';
    std::cout << "  TypeTraits<bool>::name() = " << TypeTraits<bool>::name()
              << " bits=" << TypeTraits<bool>::bits << '\n';
}

// ---------------------------------------------------------------------------
// 4. Partial specialization: only class templates support it. We specialize
//    for "pointer to anything" and "std::vector of anything" while leaving the
//    element type open. Function templates instead rely on overloading.
// ---------------------------------------------------------------------------
template <typename T>
struct Describe {
    static std::string what() { return "value type"; }
};

template <typename T>
struct Describe<T*> {  // partial: matches any pointer
    static std::string what() { return "pointer to " + Describe<T>::what(); }
};

template <typename T>
struct Describe<std::vector<T>> {  // partial: matches any vector
    static std::string what() { return "vector of " + Describe<T>::what(); }
};

void demo_partial_specialization() {
    std::cout << "Demo: partial specialization dispatches on type shape\n";
    std::cout << "  Describe<int>            = " << Describe<int>::what() << '\n';
    std::cout << "  Describe<int*>           = " << Describe<int*>::what() << '\n';
    std::cout << "  Describe<vector<int*>>   = " << Describe<std::vector<int*>>::what() << '\n';
}

// ---------------------------------------------------------------------------
// 5. Dependent names: inside a template, names that depend on a template
//    parameter need `typename` (for types) or `.template`/`->template` (for
//    member templates). This is a direct consequence of two-phase lookup.
// ---------------------------------------------------------------------------
template <typename Container>
typename Container::value_type first_or_default(const Container& c) {
    // `typename Container::value_type` -- without `typename` the compiler cannot
    // know value_type is a type at parse time (phase one).
    using Value = typename Container::value_type;
    return c.empty() ? Value{} : c.front();
}

void demo_dependent_names() {
    std::cout << "Demo: dependent name needs the typename disambiguator\n";
    std::vector<int> v{42, 7};
    std::vector<int> empty;
    std::cout << "  first_or_default(v)     = " << first_or_default(v) << '\n';
    std::cout << "  first_or_default(empty) = " << first_or_default(empty) << '\n';
}

// ---------------------------------------------------------------------------
// 6. HFT-style example: price scaling that is fully monomorphized. A fixed-point
//    price type carries its tick scale as a non-type parameter, so all the
//    multiplications become compile-time constants -- no division on the hot path.
// ---------------------------------------------------------------------------
template <std::int64_t TickScale>
struct FixedPrice {
    std::int64_t ticks = 0;
    static constexpr std::int64_t scale = TickScale;

    // Convert an integer number of currency units to ticks at compile-time scale.
    static constexpr FixedPrice from_units(std::int64_t units) {
        return FixedPrice{units * TickScale};
    }
    constexpr std::int64_t whole_units() const { return ticks / TickScale; }
};

void demo_nttp_price() {
    std::cout << "Demo: NTTP baked tick scale (branch-free price math)\n";
    using CentPrice = FixedPrice<100>;   // 100 ticks per unit
    constexpr auto p = CentPrice::from_units(3);
    std::cout << "  scale=" << CentPrice::scale << " ticks=" << p.ticks
              << " whole_units=" << p.whole_units() << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 16: Function and Class Templates\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "function templates and implicit instantiation",
        "class templates and explicit template arguments",
        "explicit (full) specialization",
        "partial specialization (class templates only)",
        "non-type template parameters (NTTP)",
        "two-phase lookup and the typename disambiguator",
        "templates compile per-instantiation: header-only and code-bloat trade-offs"
    });
    curriculum::demo_function_template();
    curriculum::demo_class_template();
    curriculum::demo_full_specialization();
    curriculum::demo_partial_specialization();
    curriculum::demo_dependent_names();
    curriculum::demo_nttp_price();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Templates — function and class templates, instantiation,
//   and specialization
//   https://en.cppreference.com/w/cpp/language/templates
// - CppCon Back to Basics: Templates in C++ (Nicolai Josuttis, 2022) — when
//   and how to write modern function and class templates
//   https://www.youtube.com/watch?v=HqsEHG0QJXU
// =============================================================================

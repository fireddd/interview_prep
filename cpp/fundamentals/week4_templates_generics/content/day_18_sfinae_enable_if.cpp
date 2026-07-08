#include <cstdint>
#include <iostream>
#include <iterator>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 18: SFINAE, std::enable_if, Tag Dispatch, and if constexpr
==============================================================

Before C++20 concepts, "select this overload only when the type supports X" was
expressed with SFINAE -- Substitution Failure Is Not An Error. When substituting
template arguments produces an ill-formed *signature* (not body), that candidate
is silently removed from the overload set instead of causing a hard error. This
day walks the classic techniques and shows how `if constexpr` replaces much of
the boilerplate while SFINAE and tag dispatch remain essential vocabulary.

Topics Covered:
    1. what SFINAE is and where substitution failures are (and are not) "soft"
    2. std::enable_if as a return-type / extra-parameter gate
    3. detection with decltype + std::void_t (the detection idiom)
    4. tag dispatch on iterator categories / type traits
    5. if constexpr for compile-time branch elimination
    6. std::true_type / std::false_type trait building blocks
    7. why concepts (Day 19) supersede most of this for readability

Expert checkpoints:
    - Explain "substitution failure in the immediate context" -- why body errors hard-fail.
    - Write an enable_if that admits only integral types and rejects the rest.
    - Contrast tag dispatch (multiple functions) with if constexpr (one function).
    - Explain why if constexpr discards the untaken branch from instantiation.

HFT angle:
    A serializer for market messages must pick a byte-copy path for trivially
    copyable POD structs and a field-by-field path for everything else -- chosen
    at compile time so the hot path has zero runtime type checks. SFINAE and
    if constexpr are how you route that decision with no branch in the binary.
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
// 1. std::enable_if as a return-type gate. Two mutually exclusive overloads:
//    one enabled for integral types, one for floating-point types. If both were
//    viable for the same T the program would be ill-formed, so the conditions
//    must be disjoint.
// ---------------------------------------------------------------------------
template <typename T>
std::enable_if_t<std::is_integral_v<T>, std::string> classify(T) {
    return "integral";
}
template <typename T>
std::enable_if_t<std::is_floating_point_v<T>, std::string> classify(T) {
    return "floating-point";
}

void demo_enable_if() {
    std::cout << "Demo: enable_if selects disjoint overloads\n";
    std::cout << "  classify(7)    = " << classify(7) << '\n';
    std::cout << "  classify(3.14) = " << classify(3.14) << '\n';
}

// ---------------------------------------------------------------------------
// 2. The detection idiom with std::void_t. has_push_back<T> is true only when
//    T has a member push_back that accepts T::value_type.
// ---------------------------------------------------------------------------
template <typename, typename = std::void_t<>>
struct has_push_back : std::false_type {};

template <typename T>
struct has_push_back<
    T, std::void_t<decltype(std::declval<T&>().push_back(
           std::declval<typename T::value_type>()))>> : std::true_type {};

template <typename T>
inline constexpr bool has_push_back_v = has_push_back<T>::value;

void demo_detection_idiom() {
    std::cout << "Demo: detection idiom (void_t) probes for a member\n";
    std::cout << "  has_push_back<std::vector<int>> = "
              << has_push_back_v<std::vector<int>> << '\n';
    std::cout << "  has_push_back<int>              = "
              << has_push_back_v<int> << '\n';
}

// ---------------------------------------------------------------------------
// 3. Tag dispatch: choose an algorithm from an iterator's category tag. The
//    compiler picks the overload by the tag type, with zero runtime cost.
// ---------------------------------------------------------------------------
template <typename It>
std::size_t distance_impl(It a, It b, std::random_access_iterator_tag) {
    std::cout << "    (random-access: O(1) subtraction)\n";
    return static_cast<std::size_t>(b - a);
}
template <typename It>
std::size_t distance_impl(It a, It b, std::forward_iterator_tag) {
    std::cout << "    (forward: O(n) stepping)\n";
    std::size_t n = 0;
    for (; a != b; ++a) ++n;
    return n;
}
template <typename It>
std::size_t my_distance(It a, It b) {
    using cat = typename std::iterator_traits<It>::iterator_category;
    return distance_impl(a, b, cat{});
}

void demo_tag_dispatch() {
    std::cout << "Demo: tag dispatch on iterator category\n";
    std::vector<int> v{1, 2, 3, 4, 5};
    std::cout << "  my_distance(vector) = " << my_distance(v.begin(), v.end()) << '\n';
}

// ---------------------------------------------------------------------------
// 4. if constexpr: one function, compile-time branch elimination. The untaken
//    branch is not instantiated, so we can call members that only exist in one
//    branch. This is the modern replacement for most tag dispatch.
// ---------------------------------------------------------------------------
struct Trivial {
    std::int32_t a;
    std::int32_t b;
};

template <typename T>
std::string serialize(const T& value) {
    if constexpr (std::is_trivially_copyable_v<T> && !std::is_pointer_v<T>) {
        // Fast path: treat the object as raw bytes.
        return "raw-bytes[" + std::to_string(sizeof(T)) + "]";
    } else if constexpr (std::is_same_v<T, std::string>) {
        return "string:" + value;
    } else {
        return "generic";
    }
}

void demo_if_constexpr() {
    std::cout << "Demo: if constexpr routes at compile time (no runtime branch)\n";
    std::cout << "  serialize(Trivial)     = " << serialize(Trivial{1, 2}) << '\n';
    std::cout << "  serialize(std::string) = " << serialize(std::string{"hi"}) << '\n';
}

// ---------------------------------------------------------------------------
// 5. Combining SFINAE with a trailing enable_if parameter -- a common style
//    that keeps the return type clean. Only enabled when T is default
//    constructible.
// ---------------------------------------------------------------------------
template <typename T,
          typename = std::enable_if_t<std::is_default_constructible_v<T>>>
T make_default() {
    return T{};
}

void demo_enable_if_param() {
    std::cout << "Demo: enable_if as an anonymous defaulted template param\n";
    std::cout << "  make_default<int>()    = " << make_default<int>() << '\n';
    std::cout << "  make_default<double>() = " << make_default<double>() << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 18: SFINAE, enable_if, Tag Dispatch, if constexpr\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "what SFINAE is and the immediate-context rule",
        "std::enable_if as a return-type / parameter gate",
        "detection idiom with decltype + std::void_t",
        "tag dispatch on type traits / iterator categories",
        "if constexpr for compile-time branch elimination",
        "std::true_type / std::false_type building blocks",
        "why C++20 concepts supersede most SFINAE"
    });
    curriculum::demo_enable_if();
    curriculum::demo_detection_idiom();
    curriculum::demo_tag_dispatch();
    curriculum::demo_if_constexpr();
    curriculum::demo_enable_if_param();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: SFINAE — substitution failure is not an error, the basis of
//   template overload filtering
//   https://en.cppreference.com/w/cpp/language/sfinae
// - cppreference: std::enable_if — conditionally remove a function from
//   overload resolution
//   https://en.cppreference.com/w/cpp/types/enable_if
// =============================================================================

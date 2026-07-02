#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

/*
Exercise - Day 30: std::optional, std::variant, std::any
========================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: When would you return std::optional<T> instead of T with a sentinel?
A1: whenever "no value" is a valid result -- optional makes absence part of the
    type and forces the caller to handle it (no magic -1 / empty string).

Q2: How does std::visit choose which lambda runs?
A2: it dispatches on the variant's currently active alternative; the visitor must
    provide a callable for EVERY alternative.

Q3: What does get_if return on a type mismatch?
A3: a null pointer (the non-throwing checked accessor), unlike std::get which throws.

*/


namespace curriculum {

// Reference solution helpers -------------------------------------------------

std::optional<int> to_int(std::string_view s) {
    if (s.empty()) return std::nullopt;
    int v = 0;
    for (char c : s) {
        if (c < '0' || c > '9') return std::nullopt;
        v = v * 10 + (c - '0');
    }
    return v;
}

// A closed set of "token" alternatives to visit.
using Token = std::variant<int, double, std::string>;

template <class... Ts> struct overloaded : Ts... { using Ts::operator()...; };
template <class... Ts> overloaded(Ts...) -> overloaded<Ts...>;

std::string kind_of(const Token& t) {
    return std::visit(overloaded{
        [](int)                { return std::string("int"); },
        [](double)             { return std::string("double"); },
        [](const std::string&) { return std::string("string"); },
    }, t);
}

void solution_vocab() {
    std::cout << "Solution: optional parse + variant visit\n";
    std::cout << "  to_int(\"123\").value_or(-1)=" << to_int("123").value_or(-1) << '\n';
    std::cout << "  to_int(\"1x\").value_or(-1)=" << to_int("1x").value_or(-1) << '\n';
    std::vector<Token> toks{7, 3.5, std::string("hi")};
    for (const auto& t : toks) std::cout << "  token kind=" << kind_of(t) << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 30: optional / variant / any\n";
    std::cout << "  - Parse a string into optional<int> and handle absence.\n";
    std::cout << "  - Visit a variant with a full overload set.\n";
    std::cout << "  - Use get_if to peek at a variant alternative safely.\n";

    // TODO: sum only the successfully parsed integers.
    std::vector<std::string> inputs{"10", "oops", "32", ""};
    int total = 0;
    for (const auto& s : inputs) {
        if (auto v = curriculum::to_int(s); v.has_value()) total += *v;
    }
    std::cout << "    sum of parseable ints=" << total << '\n';

    // TODO: use get_if to extract the int alternative without throwing.
    curriculum::Token t = 42;
    if (const int* p = std::get_if<int>(&t)) {
        std::cout << "    variant holds int=" << *p << '\n';
    }
    if (std::get_if<double>(&t) == nullptr) {
        std::cout << "    variant does NOT hold double (get_if returned null)\n";
    }
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_vocab();
    return 0;
}

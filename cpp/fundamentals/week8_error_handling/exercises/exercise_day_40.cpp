#include <iostream>
#include <memory>
#include <string>
#include <type_traits>
#include <variant>
#include <vector>

/*
Exercise - Day 40: RTTI, typeid, and dynamic_cast
=================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Problem:
    You are given a stream of market messages that are either a Quote or a
    Trade. First write the ANTI-PATTERN: a type switch using dynamic_cast.
    Then REWRITE it two RTTI-free ways: (a) virtual dispatch, and (b)
    std::variant + std::visit. Confirm all three produce the same total, and
    note which two survive compilation under -fno-rtti.

Quiz:
Q1: What does dynamic_cast return/do on failure for pointers vs references?
A1: pointer form returns nullptr; reference form throws std::bad_cast

Q2: Why do HFT shops often compile with -fno-rtti?
A2: to drop type_info tables (binary size) and avoid dynamic_cast's non-constant
    runtime hierarchy walk and hidden non-determinism on the hot path

Q3: What is the RTTI-free replacement for a dynamic_cast type switch?
A3: virtual dispatch (open set) or std::variant + std::visit / an enum tag
    (closed set)

Q4: For a polymorphic object via a base reference, does typeid give the static
    or dynamic type?
A4: the dynamic (most-derived) type
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ---- Polymorphic hierarchy for the dynamic_cast anti-pattern ----
struct Msg { virtual ~Msg() = default; };
struct Quote : Msg { long ask; explicit Quote(long a) : ask(a) {} };
struct Trade : Msg { long notional; explicit Trade(long n) : notional(n) {} };

// Anti-pattern: switch on type with dynamic_cast (needs RTTI).
long sum_rtti(const std::vector<std::unique_ptr<Msg>>& msgs) {
    long sum = 0;
    for (const auto& m : msgs) {
        if (auto* t = dynamic_cast<Trade*>(m.get())) sum += t->notional;
        else if (auto* q = dynamic_cast<Quote*>(m.get())) sum += q->ask;
    }
    return sum;
}

// Rewrite (a): virtual dispatch -- add a virtual, delete the type switch.
struct Msg2 { virtual ~Msg2() = default; virtual long score() const = 0; };
struct Quote2 : Msg2 { long ask; explicit Quote2(long a) : ask(a) {} long score() const override { return ask; } };
struct Trade2 : Msg2 { long n;   explicit Trade2(long x) : n(x)   {} long score() const override { return n; } };

long sum_virtual(const std::vector<std::unique_ptr<Msg2>>& msgs) {
    long sum = 0;
    for (const auto& m : msgs) sum += m->score();  // no RTTI
    return sum;
}

// Rewrite (b): std::variant + std::visit -- closed set, no RTTI.
struct QuoteV { long ask; };
struct TradeV { long notional; };
using MsgV = std::variant<QuoteV, TradeV>;

long sum_variant(const std::vector<MsgV>& msgs) {
    long sum = 0;
    for (const auto& m : msgs) {
        sum += std::visit([](const auto& x) -> long {
            using T = std::decay_t<decltype(x)>;
            if constexpr (std::is_same_v<T, QuoteV>) return x.ask;
            else                                     return x.notional;
        }, m);
    }
    return sum;
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 40: RTTI and dynamic_cast\n";
    std::cout << "  - Write the dynamic_cast type-switch (the anti-pattern).\n";
    std::cout << "  - Rewrite it with virtual dispatch and with variant/visit.\n";
    std::cout << "  - Recompile with -fno-rtti: which versions still build?\n";
}

void solution_demo() {
    using namespace curriculum;

    std::vector<std::unique_ptr<Msg>> rtti;
    rtti.push_back(std::make_unique<Trade>(40));
    rtti.push_back(std::make_unique<Quote>(11));

    std::vector<std::unique_ptr<Msg2>> virt;
    virt.push_back(std::make_unique<Trade2>(40));
    virt.push_back(std::make_unique<Quote2>(11));

    std::vector<MsgV> var{TradeV{40}, QuoteV{11}};

    long a = sum_rtti(rtti);
    long b = sum_virtual(virt);
    long c = sum_variant(var);
    std::cout << "  sum_rtti=" << a << " sum_virtual=" << b << " sum_variant=" << c
              << " all_equal=" << (a == b && b == c) << '\n';
    std::cout << "  note: sum_virtual and sum_variant compile under -fno-rtti;\n"
              << "        sum_rtti (dynamic_cast) does NOT.\n";
}

int main() {
    curriculum::print_topics({
        "dynamic_cast type-switch is the anti-pattern",
        "virtual dispatch as the RTTI-free replacement (open set)",
        "std::variant + std::visit (closed set, no RTTI)",
        "why -fno-rtti is common on HFT hot paths"
    });
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}

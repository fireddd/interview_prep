#include <cassert>
#include <cstdio>
#include <memory>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

/*
Exercise - Day 40: RTTI, typeid, and dynamic_cast
=================================================

Problem:
    You are given a stream of market messages that are either a Quote or a Trade.
    Compute the same total three ways:
      (1) sum_rtti     -- the ANTI-PATTERN: a type switch using dynamic_cast.
      (2) sum_virtual  -- RTTI-free: virtual dispatch (open set).
      (3) sum_variant  -- RTTI-free: std::variant + std::visit (closed set).
    A message's contribution is its payload value (Quote::ask / Trade::notional).
    All three must produce the same total. Note that (2) and (3) still compile
    under -fno-rtti while (1) does not.

    Fill in the three TODO(you) bodies so the tests below pass.

Quiz:
Q1: What does dynamic_cast return/do on failure for pointers vs references?
A1: the pointer form returns nullptr; the reference form throws std::bad_cast.

Q2: Why do HFT shops often compile with -fno-rtti?
A2: to drop type_info tables (binary size) and avoid dynamic_cast's non-constant
    runtime hierarchy walk and hidden non-determinism on the hot path.

Q3: What is the RTTI-free replacement for a dynamic_cast type switch?
A3: virtual dispatch (open set) or std::variant + std::visit / an enum tag
    (closed set).

Q4: For a polymorphic object via a base reference, does typeid give the static
    or dynamic type?
A4: the dynamic (most-derived) type.
*/


namespace curriculum {

// ---- Polymorphic hierarchy for the dynamic_cast anti-pattern ----
struct Msg { virtual ~Msg() = default; };
struct Quote : Msg { long ask; explicit Quote(long a) : ask(a) {} };
struct Trade : Msg { long notional; explicit Trade(long n) : notional(n) {} };

// Anti-pattern: switch on type with dynamic_cast (needs RTTI).
long sum_rtti(const std::vector<std::unique_ptr<Msg>>& msgs) {
    // TODO(you): for each msg, dynamic_cast to Trade*/Quote* and add its payload.
    (void)msgs;
    return 0;
}

// Rewrite (a): virtual dispatch -- add a virtual, delete the type switch.
struct Msg2 { virtual ~Msg2() = default; virtual long score() const = 0; };
struct Quote2 : Msg2 { long ask; explicit Quote2(long a) : ask(a) {} long score() const override { return ask; } };
struct Trade2 : Msg2 { long n;   explicit Trade2(long x) : n(x)   {} long score() const override { return n; } };

long sum_virtual(const std::vector<std::unique_ptr<Msg2>>& msgs) {
    // TODO(you): sum m->score() over msgs (no RTTI).
    (void)msgs;
    return 0;
}

// Rewrite (b): std::variant + std::visit -- closed set, no RTTI.
struct QuoteV { long ask; };
struct TradeV { long notional; };
using MsgV = std::variant<QuoteV, TradeV>;

long sum_variant(const std::vector<MsgV>& msgs) {
    // TODO(you): std::visit each variant and add its payload (no RTTI).
    (void)msgs;
    return 0;
}

}  // namespace curriculum


static void tests() {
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

    assert(a == 51);
    assert(b == 51);
    assert(c == 51);
    assert(a == b && b == c);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

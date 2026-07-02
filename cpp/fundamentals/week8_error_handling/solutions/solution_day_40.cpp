#include <cassert>
#include <cstdio>
#include <memory>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

/*
Solution - Day 40: RTTI, typeid, and dynamic_cast
=================================================
Three ways to total a heterogeneous message stream: the dynamic_cast anti-
pattern, virtual dispatch, and std::variant + std::visit. The latter two need
no RTTI.
*/


namespace curriculum {

struct Msg { virtual ~Msg() = default; };
struct Quote : Msg { long ask; explicit Quote(long a) : ask(a) {} };
struct Trade : Msg { long notional; explicit Trade(long n) : notional(n) {} };

long sum_rtti(const std::vector<std::unique_ptr<Msg>>& msgs) {
    long sum = 0;
    for (const auto& m : msgs) {
        if (auto* t = dynamic_cast<Trade*>(m.get())) sum += t->notional;
        else if (auto* q = dynamic_cast<Quote*>(m.get())) sum += q->ask;
    }
    return sum;
}

struct Msg2 { virtual ~Msg2() = default; virtual long score() const = 0; };
struct Quote2 : Msg2 { long ask; explicit Quote2(long a) : ask(a) {} long score() const override { return ask; } };
struct Trade2 : Msg2 { long n;   explicit Trade2(long x) : n(x)   {} long score() const override { return n; } };

long sum_virtual(const std::vector<std::unique_ptr<Msg2>>& msgs) {
    long sum = 0;
    for (const auto& m : msgs) sum += m->score();  // no RTTI
    return sum;
}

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

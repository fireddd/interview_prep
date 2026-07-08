#include <any>
#include <cmath>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

/*
Day 30: std::optional, std::variant, std::any
=============================================

These three vocabulary types encode presence, choice, and type-erasure without
heap allocation or inheritance:

  * std::optional<T>  -- "a T, or nothing". Replaces sentinel values (-1, "",
    nullptr) and out-parameters with a type that makes absence explicit.
  * std::variant<A,B,C> -- a type-safe tagged union: exactly one alternative is
    active at a time, and std::visit dispatches on it with no virtual calls.
  * std::any -- a type-erased single value of ANY copyable type, retrieved with
    a checked any_cast. The escape hatch when the set of types is open.

In HFT: optional models "maybe a fill", "maybe a best bid"; variant models a
closed set of message types decoded from the wire (NewOrder | Cancel | Trade)
and dispatched with an inlinable visitor -- faster and cache-friendlier than a
virtual hierarchy; any is used sparingly (config plumbing, test scaffolding)
because its type is only known at run time.

Topics Covered:
    1. std::optional: construction, has_value, operator*, value_or, and nullopt
    2. std::variant: index()/holds_alternative/get/get_if and valueless state
    3. std::visit with an overload set (the "overloaded" idiom)
    4. std::any and the checked any_cast (throws bad_any_cast)
    5. why variant beats a hand-rolled union or a virtual hierarchy on the hot path
    6. C++23 monadic optional (and_then/transform/or_else) -- discussed, emulated
    7. HFT angle: closed-set message dispatch with zero virtual overhead

Expert checkpoints:
    - Explain why value_or evaluates its argument eagerly (and the cost).
    - Describe how a variant can become valueless_by_exception and when.
    - Show why std::visit needs a callable handling EVERY alternative.
    - Contrast variant (closed set, value semantics) vs virtual (open set, heap).
    - Retrieve from std::any safely and handle the bad_any_cast path.
*/


namespace curriculum {

// --- std::optional: presence without sentinels ------------------------------
// Parse that may fail: return nullopt instead of a magic number. The caller is
// forced to acknowledge the "absent" case via the type.
std::optional<double> parse_price(std::string_view s) {
    try {
        std::size_t consumed = 0;
        double v = std::stod(std::string(s), &consumed);
        if (consumed != s.size()) return std::nullopt;  // trailing junk
        return v;
    } catch (...) {
        return std::nullopt;                             // not a number at all
    }
}

void demo_optional() {
    std::cout << "Demo: std::optional models 'a value, or nothing'\n";
    auto good = parse_price("100.25");
    auto bad  = parse_price("N/A");
    std::cout << "  parse(\"100.25\") has_value=" << good.has_value()
              << " value=" << good.value() << '\n';
    // value_or supplies a default; note it is evaluated eagerly regardless.
    std::cout << "  parse(\"N/A\") -> value_or(-1.0)=" << bad.value_or(-1.0) << '\n';
}

// --- C++23 monadic optional, emulated for C++20 -----------------------------
// C++23 adds opt.and_then(f) / opt.transform(f) / opt.or_else(f) so you can
// chain fallible steps without unpacking. Under C++20 we spell it by hand to
// show the exact semantics: and_then flat-maps optional->optional, transform
// maps the contained value, or_else supplies a fallback optional.
template <class T, class F>
auto opt_transform(const std::optional<T>& o, F f) -> std::optional<decltype(f(*o))> {
    if (o) return f(*o);
    return std::nullopt;
}

void demo_monadic_optional() {
    std::cout << "Demo: monadic optional chaining (C++23 style, emulated here)\n";
    auto price = parse_price("42.5");
    // C++23: price.transform([](double p){ return p * 2.0; }).value_or(0.0);
    auto doubled = opt_transform(price, [](double p) { return p * 2.0; });
    std::cout << "  transform(*2) then value_or(0)=" << doubled.value_or(0.0) << '\n';
}

// --- std::variant: a type-safe tagged union ---------------------------------
// A closed set of decoded message types. Exactly one alternative is active.
struct NewOrder { std::string symbol; double price; int qty; };
struct Cancel   { long order_id; };
struct Trade    { long order_id; int filled; };

using Message = std::variant<NewOrder, Cancel, Trade>;

// The "overloaded" idiom: build a single callable from several lambdas so
// std::visit can pick the right one per alternative at (inlinable) compile time.
template <class... Ts> struct overloaded : Ts... { using Ts::operator()...; };
template <class... Ts> overloaded(Ts...) -> overloaded<Ts...>;  // C++17 CTAD guide

std::string handle(const Message& m) {
    return std::visit(overloaded{
        [](const NewOrder& o) { return "new " + o.symbol; },
        [](const Cancel& c)   { return "cancel #" + std::to_string(c.order_id); },
        [](const Trade& t)    { return "trade fill " + std::to_string(t.filled); },
    }, m);
}

void demo_variant() {
    std::cout << "Demo: std::variant + std::visit dispatch (no virtuals)\n";
    std::vector<Message> feed{
        NewOrder{"AAPL", 191.0, 100}, Cancel{7}, Trade{7, 100}};
    for (const auto& msg : feed) {
        // index() reports which alternative is active; get_if is the checked peek.
        std::cout << "  [alt " << msg.index() << "] " << handle(msg);
        if (const auto* o = std::get_if<NewOrder>(&msg)) {
            std::cout << " (qty=" << o->qty << ")";
        }
        std::cout << '\n';
    }
}

// --- std::any: type erasure with a checked cast -----------------------------
// Holds any copyable value; the concrete type is known only at run time and
// must be recovered with any_cast, which throws bad_any_cast on a mismatch.
void demo_any() {
    std::cout << "Demo: std::any holds any type; any_cast is checked\n";
    std::any box = std::string("config-value");
    std::cout << "  type is string? " << (box.type() == typeid(std::string)) << '\n';
    std::cout << "  any_cast<string>=" << std::any_cast<std::string>(box) << '\n';
    try {
        int wrong = std::any_cast<int>(box);   // wrong type -> throws
        std::cout << wrong;
    } catch (const std::bad_any_cast& e) {
        std::cout << "  bad_any_cast caught: " << e.what() << '\n';
    }
    box = 3.14;   // any can be reassigned to a different type
    std::cout << "  after reassign, holds double? "
              << (box.type() == typeid(double)) << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 30: std::optional, std::variant, std::any\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_optional();
    curriculum::demo_monadic_optional();
    curriculum::demo_variant();
    curriculum::demo_any();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. std::optional<T> makes absence explicit in the type; prefer it to\n";
    std::cout << "     sentinels. value_or's argument is evaluated eagerly.\n";
    std::cout << "  2. std::variant is a type-safe tagged union: one active alternative,\n";
    std::cout << "     queried via index()/holds_alternative/get_if.\n";
    std::cout << "  3. std::visit with the overloaded{...} idiom dispatches per alternative\n";
    std::cout << "     with inlinable, non-virtual calls.\n";
    std::cout << "  4. std::any type-erases a single copyable value; recover it with the\n";
    std::cout << "     checked any_cast (bad_any_cast on mismatch).\n";
    std::cout << "  5. C++23 adds monadic optional (and_then/transform/or_else); the same\n";
    std::cout << "     chaining is easy to emulate under C++20.\n";
    std::cout << "  6. HFT: model a closed set of wire messages as a variant and dispatch\n";
    std::cout << "     with a visitor -- no virtual tables, cache-friendly value semantics.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::optional: presence-or-absence without sentinels;
//   has_value, operator*, value_or (evaluated eagerly), and nullopt.
//   https://en.cppreference.com/w/cpp/utility/optional
// - cppreference — std::variant: a type-safe tagged union; index(),
//   holds_alternative, get_if, and the valueless-by-exception state.
//   https://en.cppreference.com/w/cpp/utility/variant
// - cppreference — std::visit: dispatch on the active alternative with no
//   virtual call — the basis of the "overloaded" visitor idiom.
//   https://en.cppreference.com/w/cpp/utility/variant/visit
// - cppreference — std::any: a type-erased single value with a checked
//   any_cast (throws bad_any_cast); the open-set escape hatch.
//   https://en.cppreference.com/w/cpp/utility/any
// =============================================================================

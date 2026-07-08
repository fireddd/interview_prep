#include <iostream>
#include <memory>
#include <string>
#include <typeinfo>
#include <variant>
#include <vector>

/*
Day 40: RTTI, typeid, and dynamic_cast
======================================

C++ language-fundamentals module (HFT-interview oriented). This day covers
run-time type information (RTTI): typeid, dynamic_cast, their costs, why many
HFT shops compile with -fno-rtti, and the alternatives that give you type
dispatch without RTTI.

Topics Covered:
    1. typeid and std::type_info (static vs dynamic type)
    2. dynamic_cast on pointers (nullptr on failure) and references (throws)
    3. how RTTI works (vtable -> type_info) and what it costs
    4. why HFT often disables RTTI (-fno-rtti): binary size, hidden cost,
       determinism
    5. alternative 1: virtual dispatch (let the vtable do the work)
    6. alternative 2: std::variant + std::visit (closed set, no RTTI)
    7. alternative 3: enum tag / type-id field (open, C-ABI friendly)

Expert checkpoints:
    - dynamic_cast<Derived*> returns nullptr on failure; dynamic_cast<Derived&>
      throws std::bad_cast. Know which and why.
    - RTTI requires a polymorphic type (at least one virtual function) for the
      dynamic branch; typeid on a non-polymorphic expression is static.
    - A dynamic_cast walks the inheritance graph at run time — not free, and
      the cost is not constant. Prefer virtual dispatch or a variant.
    - -fno-rtti removes typeid/dynamic_cast entirely; design so you never need
      them on the hot path.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// A small polymorphic hierarchy of market events for the demos.
struct Event {
    virtual ~Event() = default;
    virtual const char* kind() const = 0;
};
struct Quote : Event {
    double bid, ask;
    Quote(double b, double a) : bid(b), ask(a) {}
    const char* kind() const override { return "Quote"; }
};
struct Trade : Event {
    double px; int qty;
    Trade(double p, int q) : px(p), qty(q) {}
    const char* kind() const override { return "Trade"; }
    double notional() const { return px * qty; }
};

// ---------------------------------------------------------------------------
// 1. typeid yields a std::type_info describing a type. For a polymorphic
// object accessed through a base pointer/reference, typeid reports the DYNAMIC
// (most-derived) type. For non-polymorphic expressions it is the STATIC type,
// resolved at compile time.
// ---------------------------------------------------------------------------
void demo_typeid() {
    std::cout << "Demo: typeid reports dynamic type for polymorphic objects\n";
    Trade t(101.5, 100);
    Event& e = t;   // static type Event&, dynamic type Trade
    // Polymorphic: typeid consults the object's RTTI -> Trade.
    std::cout << "  typeid(e).name() (mangled) contains Trade: "
              << (std::string(typeid(e).name()).find("Trade") != std::string::npos) << '\n';
    // type_info objects are comparable.
    std::cout << "  typeid(e) == typeid(Trade): " << (typeid(e) == typeid(Trade)) << '\n';
    int x = 0;
    // Non-polymorphic: static type, resolved without touching the object.
    std::cout << "  typeid(x) == typeid(int): " << (typeid(x) == typeid(int)) << '\n';
}

// ---------------------------------------------------------------------------
// 2. dynamic_cast performs a checked downcast at run time.
//   - On POINTERS: returns nullptr if the object is not of the target type.
//   - On REFERENCES: throws std::bad_cast (there is no null reference).
// It requires a polymorphic source type (the base must have a virtual member).
// ---------------------------------------------------------------------------
void demo_dynamic_cast() {
    std::cout << "Demo: dynamic_cast pointer=nullptr, reference=throws\n";
    std::unique_ptr<Event> ev = std::make_unique<Trade>(50.0, 10);

    if (auto* tr = dynamic_cast<Trade*>(ev.get())) {   // succeeds
        std::cout << "  downcast to Trade* ok, notional=" << tr->notional() << '\n';
    }
    if (dynamic_cast<Quote*>(ev.get()) == nullptr) {   // fails -> nullptr
        std::cout << "  downcast to Quote* failed -> nullptr (no throw)\n";
    }
    try {
        Event& base = *ev;
        [[maybe_unused]] Quote& q = dynamic_cast<Quote&>(base);  // fails -> throws
    } catch (const std::bad_cast& e) {
        std::cout << "  reference downcast failed -> std::bad_cast: " << e.what() << '\n';
    }
}

// ---------------------------------------------------------------------------
// 3 & 4. Cost and why HFT disables RTTI. dynamic_cast walks the class hierarchy
// metadata at run time; its cost depends on hierarchy depth and is not
// constant. RTTI also adds type_info tables to the binary. HFT desks compile
// hot binaries with -fno-rtti to remove that cost and hidden non-determinism.
// We can measure a proxy: RTTI-based dispatch vs virtual dispatch.
// ---------------------------------------------------------------------------
long rtti_dispatch(const std::vector<std::unique_ptr<Event>>& evs) {
    long sum = 0;
    for (const auto& e : evs) {
        // Anti-pattern: type switch via dynamic_cast (runtime hierarchy walk).
        if (auto* t = dynamic_cast<Trade*>(e.get())) sum += static_cast<long>(t->notional());
        else if (auto* q = dynamic_cast<Quote*>(e.get())) sum += static_cast<long>(q->ask);
    }
    return sum;
}

void demo_rtti_cost() {
    std::cout << "Demo: dynamic_cast type-switch is a runtime hierarchy walk\n";
    std::vector<std::unique_ptr<Event>> evs;
    evs.push_back(std::make_unique<Trade>(10.0, 3));
    evs.push_back(std::make_unique<Quote>(9.5, 10.5));
    std::cout << "  rtti_dispatch sum=" << rtti_dispatch(evs)
              << " (each branch walks RTTI; -fno-rtti forbids this)\n";
}

// ---------------------------------------------------------------------------
// 5. Alternative 1 — virtual dispatch. If you find yourself switching on type
// with dynamic_cast, add a virtual function instead and let the vtable pick
// the implementation in O(1) with no RTTI.
// ---------------------------------------------------------------------------
struct Event2 {
    virtual ~Event2() = default;
    virtual long score() const = 0;   // the "type switch" becomes one vcall
};
struct Quote2 : Event2 { double ask; explicit Quote2(double a) : ask(a) {} long score() const override { return static_cast<long>(ask); } };
struct Trade2 : Event2 { double n;   explicit Trade2(double x) : n(x)   {} long score() const override { return static_cast<long>(n);   } };

void demo_virtual_alternative() {
    std::cout << "Demo: alternative 1 -- virtual dispatch replaces dynamic_cast\n";
    std::vector<std::unique_ptr<Event2>> evs;
    evs.push_back(std::make_unique<Trade2>(30.0));
    evs.push_back(std::make_unique<Quote2>(11.0));
    long sum = 0;
    for (const auto& e : evs) sum += e->score();  // one indirect call, no RTTI
    std::cout << "  virtual dispatch sum=" << sum << '\n';
}

// ---------------------------------------------------------------------------
// 6. Alternative 2 — std::variant + std::visit. For a CLOSED set of types,
// variant stores the active alternative with an internal index; visit dispatches
// on that index (a jump table), no RTTI, value semantics, cache-friendly.
// ---------------------------------------------------------------------------
struct QuoteV { double ask; };
struct TradeV { double notional; };
using MarketMsg = std::variant<QuoteV, TradeV>;

void demo_variant_alternative() {
    std::cout << "Demo: alternative 2 -- std::variant + std::visit (closed set)\n";
    std::vector<MarketMsg> msgs{QuoteV{12.5}, TradeV{40.0}, QuoteV{13.0}};
    long sum = 0;
    for (const auto& m : msgs) {
        sum += std::visit([](const auto& x) -> long {
            using T = std::decay_t<decltype(x)>;
            if constexpr (std::is_same_v<T, QuoteV>) return static_cast<long>(x.ask);
            else                                     return static_cast<long>(x.notional);
        }, m);
    }
    std::cout << "  variant/visit sum=" << sum
              << " (index()-based dispatch, no RTTI)\n";
}

// ---------------------------------------------------------------------------
// 7. Alternative 3 — an explicit type tag. A POD with a leading enum/int type
// field is C-ABI friendly (shared memory, wire formats) and lets you switch
// with a plain jump table. This is how many exchange feed messages are laid
// out; no virtuals, no RTTI, trivially copyable.
// ---------------------------------------------------------------------------
struct TaggedMsg {
    enum class Type : unsigned char { Quote, Trade } type;
    double a;  // ask (Quote) or notional (Trade)
};

void demo_tag_alternative() {
    std::cout << "Demo: alternative 3 -- enum tag (C-ABI / wire friendly)\n";
    std::vector<TaggedMsg> msgs{
        {TaggedMsg::Type::Quote, 14.0},
        {TaggedMsg::Type::Trade, 55.0},
    };
    long sum = 0;
    for (const auto& m : msgs) {
        switch (m.type) {                 // plain jump table, no RTTI
            case TaggedMsg::Type::Quote: sum += static_cast<long>(m.a); break;
            case TaggedMsg::Type::Trade: sum += static_cast<long>(m.a); break;
        }
    }
    std::cout << "  tagged sum=" << sum
              << " trivially_copyable=" << std::is_trivially_copyable_v<TaggedMsg> << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 40: RTTI, typeid, and dynamic_cast\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "typeid / std::type_info: static vs dynamic type",
        "dynamic_cast: pointer -> nullptr, reference -> std::bad_cast",
        "how RTTI works and what it costs (non-constant hierarchy walk)",
        "why HFT disables RTTI (-fno-rtti): size, hidden cost, determinism",
        "alternative 1: virtual dispatch",
        "alternative 2: std::variant + std::visit (closed set)",
        "alternative 3: enum tag / type-id field (open, C-ABI friendly)"
    });
    curriculum::demo_typeid();
    curriculum::demo_dynamic_cast();
    curriculum::demo_rtti_cost();
    curriculum::demo_virtual_alternative();
    curriculum::demo_variant_alternative();
    curriculum::demo_tag_alternative();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — dynamic_cast: the pointer form yields nullptr on failure,
//   the reference form throws std::bad_cast; requires a polymorphic type.
//   https://en.cppreference.com/w/cpp/language/dynamic_cast
// - cppreference — typeid operator: static vs dynamic type, and when it
//   consults the vtable's std::type_info.
//   https://en.cppreference.com/w/cpp/language/typeid
// - cppreference — std::type_info: the RTTI record typeid returns
//   (name(), before(), hash_code()).
//   https://en.cppreference.com/w/cpp/types/type_info
// - C++ Core Guidelines C.146 — use dynamic_cast only where class-hierarchy
//   navigation is unavoidable; prefer virtual dispatch or a variant.
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rh-dynamic_cast
// =============================================================================

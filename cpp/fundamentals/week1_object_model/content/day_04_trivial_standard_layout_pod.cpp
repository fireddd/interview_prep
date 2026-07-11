#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <type_traits>
#include <vector>

/*
Day 4: Trivial, Standard-Layout, Aggregate, and (former) POD
============================================================

The C++ type-classification traits decide which low-level tricks are *legal*:
Can I memcpy this type over the wire? Can I aggregate-initialize it with braces?
Can I reinterpret its first member? Can the compiler skip running a constructor?
"POD" was split in C++11 into two orthogonal properties -- *trivial* (the
special members do nothing, so bytes can be copied/relocated) and
*standard-layout* (predictable, C-compatible memory layout). HFT wire formats,
lock-free ring buffers, and shared-memory IPC all lean on these guarantees.

Topics Covered:
    1. aggregate types and aggregate (brace) initialization
    2. trivial types: trivially default-constructible/copyable/destructible
    3. standard-layout types: C-compatible layout, one access control section
    4. POD = trivial AND standard-layout (deprecated term; use the two traits)
    5. the <type_traits> queries and static_assert-driven contracts
    6. when memcpy of an object is defined behavior (is_trivially_copyable)
    7. common_initial_sequence and why standard-layout enables safe punning
    8. HFT angle: memcpy-able messages, no hidden ctors on the hot path

Expert checkpoints:
    - Classify a type as aggregate / trivial / standard-layout and justify each.
    - State exactly what breaks trivial-ness and what breaks standard-layout.
    - Explain why is_trivially_copyable is the precondition for memcpy/relocate.
    - Know why a std::string member makes a struct non-trivial but still class-y.
    - Use static_assert to enforce a wire-format contract at compile time.
*/


namespace curriculum {

// --- Aggregate: no user-declared ctors, no private data, no virtuals -------
struct Point {          // aggregate: brace-init member by member
    double x;
    double y;
};

struct Tick {           // aggregate with a nested aggregate and a default member
    std::uint64_t ts;
    Point px{0.0, 0.0};
    std::int32_t qty;
};

void demo_aggregate_init() {
    std::cout << "Demo: aggregate (brace) initialization\n";
    Point p{1.5, 2.5};                 // direct member-wise init, no ctor call
    Tick t{100, {3.0, 4.0}, 42};       // nested aggregate init
    Tick z{};                          // value-init: all members zero/defaulted
    std::cout << "  p=(" << p.x << "," << p.y << ")"
              << " t.ts=" << t.ts << " t.px.x=" << t.px.x
              << " t.qty=" << t.qty << " z.ts=" << z.ts << '\n';
    std::cout << "  is_aggregate<Tick>=" << std::is_aggregate_v<Tick> << '\n';
}

// --- Trivial: compiler-generated special members that do nothing ------------
struct TrivialMsg {          // trivial + standard-layout == (old) POD
    std::uint32_t type;
    std::uint32_t seq;
    double        price;
};

struct HasUserCtor {         // NOT trivially default-constructible
    HasUserCtor() : v(7) {}  // user-provided default ctor runs code
    int v;
};

struct HasStringMember {     // std::string breaks trivial-copyability
    int id;
    std::string name;        // owns a heap buffer -> non-trivial copy/dtor
};

void demo_trivial() {
    std::cout << "Demo: trivial type classification\n";
    std::cout << "  TrivialMsg: trivial=" << std::is_trivial_v<TrivialMsg>
              << " trivially_copyable=" << std::is_trivially_copyable_v<TrivialMsg>
              << '\n';
    std::cout << "  HasUserCtor: trivial=" << std::is_trivial_v<HasUserCtor>
              << " (user ctor -> not trivially default-constructible)\n";
    std::cout << "  HasStringMember: trivially_copyable="
              << std::is_trivially_copyable_v<HasStringMember>
              << " (string owns memory -> cannot memcpy)\n";
}

// --- Standard-layout: predictable, C-compatible memory layout --------------
struct StdLayout {           // standard-layout: all non-static data one section
    int a;
    int b;
};

struct MixedAccess {         // NOT standard-layout: data split across access levels
public:
    int a;
private:
    [[maybe_unused]] int b;  // present only to split data across access levels
};

struct WithVirtual {         // NOT standard-layout: vptr present
    virtual ~WithVirtual() = default;
    int a;
};

void demo_standard_layout() {
    std::cout << "Demo: standard-layout classification\n";
    std::cout << "  StdLayout: standard_layout="
              << std::is_standard_layout_v<StdLayout> << '\n';
    std::cout << "  MixedAccess (public+private data): standard_layout="
              << std::is_standard_layout_v<MixedAccess> << '\n';
    std::cout << "  WithVirtual (has vptr): standard_layout="
              << std::is_standard_layout_v<WithVirtual> << '\n';
    // Standard-layout guarantees no leading padding: the address of the object
    // equals the address of its first member -> safe C interop / punning.
    StdLayout s{1, 2};
    std::cout << "  &s == &s.a ? "
              << (static_cast<const void*>(&s)
                  == static_cast<const void*>(&s.a))
              << " (no leading padding)\n";
}

// --- memcpy is defined only for trivially-copyable types -------------------
void demo_memcpy_contract() {
    std::cout << "Demo: memcpy of a trivially-copyable message is defined\n";
    static_assert(std::is_trivially_copyable_v<TrivialMsg>,
                  "wire format must be memcpy-able");
    TrivialMsg src{1, 100, 99.5};
    unsigned char wire[sizeof(TrivialMsg)];
    std::memcpy(wire, &src, sizeof src);      // serialize: legal, no ctor
    TrivialMsg dst;
    std::memcpy(&dst, wire, sizeof dst);      // deserialize: legal
    std::cout << "  round-trip: type=" << dst.type << " seq=" << dst.seq
              << " price=" << dst.price << '\n';
}

// --- Compile-time contract enforcement for a hot-path message --------------
struct alignas(16) MarketData {
    std::uint64_t timestamp;
    std::int64_t  price;
};
static_assert(std::is_trivially_copyable_v<MarketData>);
static_assert(std::is_standard_layout_v<MarketData>);
static_assert(sizeof(MarketData) == 16, "MarketData must stay 16 bytes on the wire");

void demo_contract() {
    std::cout << "Demo: static_assert locks the wire-format contract\n";
    std::cout << "  MarketData is trivially-copyable, standard-layout, 16 bytes.\n";
    std::cout << "  Any member change that breaks these fails compilation.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 4: Trivial, Standard-Layout, Aggregate, POD\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_aggregate_init();
    curriculum::demo_trivial();
    curriculum::demo_standard_layout();
    curriculum::demo_memcpy_contract();
    curriculum::demo_contract();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Aggregate: no user ctors/private data/virtuals -> brace init.\n";
    std::cout << "  2. Trivial: special members do nothing -> compiler may skip work;\n";
    std::cout << "     a user-provided ctor or non-trivial member breaks it.\n";
    std::cout << "  3. Standard-layout: C-compatible layout, one access section, no\n";
    std::cout << "     vptr -> address of object == address of first member.\n";
    std::cout << "  4. POD = trivial AND standard-layout (use the two traits, not 'POD').\n";
    std::cout << "  5. is_trivially_copyable is the precondition for legal memcpy/\n";
    std::cout << "     relocation; a std::string member destroys it.\n";
    std::cout << "  6. HFT: static_assert wire formats to stay memcpy-able and fixed-size.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: TrivialType — the named requirement behind trivial
//   construction/copy and memcpy-safety
//   https://en.cppreference.com/w/cpp/named_req/TrivialType
// - cppreference: StandardLayoutType — layout rules that make a type
//   C-interoperable and safe to reason about byte-wise
//   https://en.cppreference.com/w/cpp/named_req/StandardLayoutType
// =============================================================================

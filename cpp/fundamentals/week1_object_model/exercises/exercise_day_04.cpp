#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <type_traits>

/*
Exercise - Day 4: Trivial, Standard-Layout, Aggregate, POD
==========================================================

Problem:
    Design a fixed-size, on-the-wire order message and PROVE at compile time
    that it is safe to memcpy across a socket or into shared memory. Then show a
    counter-example: a "convenient" struct with a std::string member that
    silently breaks the memcpy contract.

    1. Define WireOrder with only trivially-copyable, standard-layout members
       and a fixed size. Enforce with static_assert:
         - is_trivially_copyable
         - is_standard_layout
         - exact sizeof
    2. Implement serialize()/deserialize() using std::memcpy and round-trip a
       value.
    3. Define BadOrder (adds a std::string) and use static_assert / traits to
       demonstrate it is NOT trivially copyable, so memcpy would be UB.

Quiz:
Q1: What single trait must hold for std::memcpy of an object to be defined?
A1: std::is_trivially_copyable_v<T>

Q2: What does standard-layout buy you for C interop?
A2: predictable layout with no leading padding, so the object's address equals
    the address of its first member; safe to share with C / other languages

Q3: Why does a std::string member break trivial-copyability?
A3: it owns a heap buffer and has non-trivial copy/move/destructor; copying the
    bytes would duplicate a pointer and double-free / corrupt the heap
*/


namespace curriculum {

struct WireOrder {
    std::uint32_t order_id;
    std::uint32_t symbol_id;
    std::int64_t  price;      // fixed-point
    std::uint32_t quantity;
    std::uint8_t  side;       // 0=buy, 1=sell
    std::uint8_t  _pad[3];    // explicit padding so size is deterministic
};

static_assert(std::is_trivially_copyable_v<WireOrder>,
              "wire format must be memcpy-able");
static_assert(std::is_standard_layout_v<WireOrder>,
              "wire format must have predictable layout");
static_assert(sizeof(WireOrder) == 24, "wire format size is part of the contract");

struct BadOrder {
    std::uint32_t order_id;
    std::string   note;       // owns heap memory -> NOT trivially copyable
};

void serialize(const WireOrder& src, unsigned char* out) {
    std::memcpy(out, &src, sizeof src);   // defined: WireOrder is trivially copyable
}
WireOrder deserialize(const unsigned char* in) {
    WireOrder dst;
    std::memcpy(&dst, in, sizeof dst);
    return dst;
}

void solution() {
    std::cout << "Solution: compile-time-verified memcpy-able wire format\n";
    std::cout << "  sizeof(WireOrder)=" << sizeof(WireOrder)
              << " trivially_copyable=" << std::is_trivially_copyable_v<WireOrder>
              << " standard_layout=" << std::is_standard_layout_v<WireOrder> << '\n';

    WireOrder out{42, 7, 1005000, 100, 0, {0, 0, 0}};
    unsigned char buffer[sizeof(WireOrder)];
    serialize(out, buffer);
    WireOrder back = deserialize(buffer);
    std::cout << "  round-trip: id=" << back.order_id
              << " symbol=" << back.symbol_id
              << " price=" << back.price
              << " qty=" << back.quantity
              << " side=" << int(back.side) << '\n';

    std::cout << "  counter-example BadOrder: trivially_copyable="
              << std::is_trivially_copyable_v<BadOrder>
              << " -> memcpy would be UB (would duplicate a heap pointer)\n";
    static_assert(!std::is_trivially_copyable_v<BadOrder>,
                  "BadOrder must NOT be memcpy-able");
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 4: Trivial / Standard-Layout / POD\n";
    std::cout << "  - Add a nested aggregate field and re-check the traits.\n";
    std::cout << "  - Give WireOrder a user-defined ctor; watch is_trivial flip.\n";
    std::cout << "  - Split members across public/private; watch standard_layout flip.\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution();
    return 0;
}

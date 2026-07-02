#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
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

    1. WireOrder (given) holds only trivially-copyable, standard-layout members
       with a fixed 24-byte size; the static_asserts enforce that contract.
    2. Implement serialize()/deserialize() with std::memcpy so a value survives
       a byte-for-byte round-trip.
    3. BadOrder (given, adds a std::string) demonstrates a type that is NOT
       trivially copyable, so memcpy would be UB.

    Fill in every TODO(you) below until tests() passes.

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

static_assert(!std::is_trivially_copyable_v<BadOrder>,
              "BadOrder must NOT be memcpy-able");

void serialize(const WireOrder& src, unsigned char* out) {
    (void)src;
    (void)out;
    // TODO(you): copy the bytes of src into out (memcpy is defined here because
    // WireOrder is trivially copyable).
}
WireOrder deserialize(const unsigned char* in) {
    (void)in;
    // TODO(you): reconstruct a WireOrder from the raw bytes.
    return {};
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Compile-time contract, re-checked at runtime for visibility.
    assert(std::is_trivially_copyable_v<WireOrder>);
    assert(std::is_standard_layout_v<WireOrder>);
    assert(sizeof(WireOrder) == 24);

    // memcpy round-trip must preserve every field.
    WireOrder out{42, 7, 1005000, 100, 0, {0, 0, 0}};
    unsigned char buffer[sizeof(WireOrder)] = {};
    serialize(out, buffer);
    WireOrder back = deserialize(buffer);
    assert(back.order_id == 42);
    assert(back.symbol_id == 7);
    assert(back.price == 1005000);
    assert(back.quantity == 100);
    assert(back.side == 0);

    // Counter-example: BadOrder must NOT be memcpy-able.
    assert(!std::is_trivially_copyable_v<BadOrder>);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

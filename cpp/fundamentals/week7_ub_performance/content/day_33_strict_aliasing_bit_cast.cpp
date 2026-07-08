#include <bit>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

/*
Day 33: Strict Aliasing, Type Punning, and std::bit_cast
========================================================

The strict aliasing rule says the compiler may assume that two pointers of
*incompatible* types never refer to the same object. That assumption lets it
keep values in registers across stores through unrelated pointers -- a huge
optimization. The catch: if you *do* alias incompatibly (e.g. read a float's
bits through an int*), you break the assumption and invoke undefined behavior.
The classic "reinterpret the bits" trick (`*(int*)&my_float`) is UB, even
though it appears to work at -O0. At -O2 the optimizer can and does miscompile
it.

The correct, zero-cost tools are `std::memcpy` (always allowed -- it copies
bytes, which are permitted to alias anything) and, since C++20,
`std::bit_cast<To>(from)` for trivially copyable, same-sized types. Both
compile down to a single move on any real compiler. In HFT you constantly
reinterpret bytes -- decoding a binary market-data feed, hashing a POD key,
packing a price into a wire format -- so knowing the *legal* punning tools is
mandatory: they give you the speed of the bit-trick without the UB.

Topics Covered:
    1. the strict aliasing rule and the optimization it enables
    2. why *(T*)&x reinterpret_cast punning is UB (and miscompiles at -O2)
    3. char / unsigned char / std::byte and the "bytes may alias anything" rule
    4. std::memcpy as the always-legal, zero-cost byte reinterpret
    5. std::bit_cast<To>(from): constexpr, trivially-copyable, same size
    6. the -fno-strict-aliasing escape hatch and why it costs performance
    7. HFT angle: decoding binary feeds and packing wire formats safely

Expert checkpoints:
    - State the exact preconditions of std::bit_cast (same sizeof, both
      trivially copyable) and when to fall back to std::memcpy instead.
    - Explain why memcpy is not a "real copy" in the optimized binary.
    - Identify aliasing UB in feed-decoder code and rewrite it safely.
    - Know that char/unsigned char/std::byte pointers may alias any object,
      but that does NOT make the reverse (int* aliasing a float) legal.
*/


namespace curriculum {

// --- The UB way (shown, NOT used): reinterpret a float's bits --------------
// float bits = *reinterpret_cast<std::uint32_t*>(&f);  // UB: incompatible types
// At -O2 the compiler may assume the int* and float* never alias and reorder
// or cache stale values. We never write this; we show the legal versions.

// --- Legal punning #1: std::bit_cast (C++20) -------------------------------
// Requires sizeof(To)==sizeof(From) and both trivially copyable. constexpr.
std::uint32_t float_bits(float f) {
    return std::bit_cast<std::uint32_t>(f);
}

float bits_to_float(std::uint32_t bits) {
    return std::bit_cast<float>(bits);
}

// --- Legal punning #2: std::memcpy -----------------------------------------
// Works for any trivially copyable bytes and for differing sizes / partial
// reads. The optimizer folds a small fixed-size memcpy into a register move.
double read_double_le(const unsigned char* p) {
    double d;
    std::memcpy(&d, p, sizeof d);  // legal: bytes may alias anything
    return d;
}

void demo_bit_cast_vs_memcpy() {
    std::cout << "Demo: std::bit_cast and std::memcpy are legal, zero-cost punning\n";
    float f = 1.5f;
    std::uint32_t bits = float_bits(f);
    std::cout << "  bit_cast(1.5f) bits = 0x" << std::hex << bits << std::dec
              << " -> back = " << bits_to_float(bits) << '\n';

    unsigned char buf[sizeof(double)];
    double original = 3.14159;
    std::memcpy(buf, &original, sizeof buf);        // serialize
    std::cout << "  memcpy round-trip double = " << read_double_le(buf) << '\n';

    // bit_cast is constexpr: usable in compile-time contexts.
    constexpr std::uint32_t k = std::bit_cast<std::uint32_t>(2.0f);
    std::cout << "  constexpr bit_cast(2.0f) = 0x" << std::hex << k << std::dec
              << '\n';
}

// --- Realistic HFT case: decode a packed binary market-data message --------
// Wire layout (packed): [u32 seq][u64 price_ticks][u32 qty]. A single
// reinterpret_cast to a struct* over the buffer is aliasing UB *and* may fault
// on unaligned access. memcpy each field: legal, portable, and free at -O2.
#pragma pack(push, 1)
struct WireTick {
    std::uint32_t seq;
    std::uint64_t price_ticks;
    std::uint32_t qty;
};
#pragma pack(pop)

struct DecodedTick {
    std::uint32_t seq;
    std::uint64_t price_ticks;
    std::uint32_t qty;
};

DecodedTick decode_tick(const unsigned char* wire) {
    DecodedTick t{};
    std::size_t off = 0;
    std::memcpy(&t.seq, wire + off, sizeof t.seq);          off += sizeof t.seq;
    std::memcpy(&t.price_ticks, wire + off, sizeof t.price_ticks);
    off += sizeof t.price_ticks;
    std::memcpy(&t.qty, wire + off, sizeof t.qty);
    return t;  // no aliasing UB, no unaligned-load UB
}

void demo_feed_decode() {
    std::cout << "Demo: decoding a packed binary tick without aliasing UB\n";
    WireTick w{/*seq*/ 7, /*price_ticks*/ 1002550, /*qty*/ 100};
    unsigned char buf[sizeof(WireTick)];
    std::memcpy(buf, &w, sizeof buf);  // pretend these bytes came off the wire
    DecodedTick d = decode_tick(buf);
    std::cout << "  seq=" << d.seq << " price_ticks=" << d.price_ticks
              << " qty=" << d.qty << " (all via byte-wise memcpy)\n";
}

// --- Bytes may alias anything (the one legal reinterpret direction) --------
// You MAY inspect any object's representation through char/unsigned char/
// std::byte. This is how memcpy, hashing, and serialization are defined.
std::uint64_t fnv1a(const void* data, std::size_t n) {
    const auto* p = static_cast<const unsigned char*>(data);  // legal alias
    std::uint64_t h = 1469598103934665603ull;
    for (std::size_t i = 0; i < n; ++i) { h ^= p[i]; h *= 1099511628211ull; }
    return h;
}

void demo_byte_aliasing() {
    std::cout << "Demo: hashing a POD via its byte representation (legal)\n";
    DecodedTick t{7, 1002550, 100};
    std::cout << "  fnv1a(tick) = 0x" << std::hex << fnv1a(&t, sizeof t)
              << std::dec << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 33: Strict Aliasing, Type Punning, and std::bit_cast\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_bit_cast_vs_memcpy();
    curriculum::demo_feed_decode();
    curriculum::demo_byte_aliasing();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Strict aliasing lets the optimizer assume unrelated-typed\n";
    std::cout << "     pointers never overlap -- reinterpret punning breaks it (UB).\n";
    std::cout << "  2. std::bit_cast<To>(from): same size + trivially copyable,\n";
    std::cout << "     constexpr, and compiles to a single register move.\n";
    std::cout << "  3. std::memcpy is the always-legal byte reinterpret; folded away.\n";
    std::cout << "  4. char/unsigned char/std::byte may alias any object; that is\n";
    std::cout << "     why memcpy, hashing, and serialization are well-defined.\n";
    std::cout << "  5. HFT: decode feeds and pack wire formats with memcpy/bit_cast,\n";
    std::cout << "     never a struct* reinterpret over a raw buffer.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::bit_cast (C++20): the constexpr, same-size,
//   trivially-copyable reinterpret and its exact preconditions.
//   https://en.cppreference.com/w/cpp/numeric/bit_cast
// - cppreference — reinterpret_cast: the "Type aliasing" section spelling out
//   which pointer reinterpretations are legal vs strict-aliasing UB.
//   https://en.cppreference.com/w/cpp/language/reinterpret_cast
// - cppreference — std::memcpy: the always-legal, zero-cost byte reinterpret
//   (bytes may alias anything) to fall back on when bit_cast doesn't fit.
//   https://en.cppreference.com/w/cpp/string/byte/memcpy
// =============================================================================

#include <bit>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 33: Strict Aliasing, Type Punning, and std::bit_cast
===================================================================

Problem:
    Build a tiny, aliasing-safe codec for a fixed-point price feed.

      1. encode_price(double px, std::int32_t qty) -> std::vector<unsigned char>
         Serialize into a byte buffer: 8 bytes of the double's IEEE-754 bits
         followed by 4 bytes of qty. Use std::bit_cast for the double and
         std::memcpy for the copy into the buffer. NO reinterpret_cast punning.

      2. decode_price(const unsigned char* buf) -> std::pair<double, std::int32_t>
         Reverse the encoding using std::memcpy (never a struct* reinterpret).

      3. as_ordered_key(double px) -> std::uint64_t
         Produce a monotonic unsigned key from a NON-NEGATIVE price via
         std::bit_cast so that a < b (as doubles) implies key(a) < key(b).
         (For IEEE-754 non-negative values, the bit pattern read as unsigned is
         already monotonic -- a handy trick for radix-sorting prices.)

      4. reinterpret_is_ub() -> const char*
         Return a one-line explanation of why *(int*)&myFloat is UB.

Instructions:
    1. Fill in the TODO blocks; keep everything aliasing-safe.
    2. Compile clean; optionally test with -O2 -fstrict-aliasing (the default)
       to confirm the legal tools are stable under optimization.
    3. See solutions/solution_day_33.cpp only after attempting it.

Quiz:
Q1: State the two preconditions of std::bit_cast<To>(from).
A1: sizeof(To) == sizeof(From), and both To and From are trivially copyable.
    Otherwise use std::memcpy (which also allows differing sizes / partial reads).

Q2: Why is std::memcpy "free" in an optimized build?
A2: For a small fixed size the compiler lowers it to a register/vector move; it
    is a compiler intrinsic, not a library call, so no bytes are actually looped.

Q3: char* may alias any object. Does that make int* aliasing a float legal?
A3: No. Only char/unsigned char/std::byte may alias any object's bytes; the
    reverse (reading a float through an int*) remains strict-aliasing UB.
*/


namespace curriculum {

// TODO 1: serialize double bits + qty into a byte buffer (bit_cast + memcpy).
std::vector<unsigned char> encode_price(double /*px*/, std::int32_t /*qty*/) {
    // TODO(you): pack 8 bytes of the double bits followed by 4 bytes of qty.
    return {};
}

// TODO 2: deserialize via memcpy only.
std::pair<double, std::int32_t> decode_price(const unsigned char* /*buf*/) {
    // TODO(you): memcpy 8 bytes into a uint64_t, 4 bytes into an int32_t.
    return {0.0, 0};
}

// TODO 3: monotonic unsigned key for non-negative prices.
std::uint64_t as_ordered_key(double /*px*/) {
    // TODO(you): bit_cast the double to uint64_t (monotonic for px >= 0).
    return 0;
}

// TODO 4: explain the reinterpret_cast UB.
const char* reinterpret_is_ub() {
    // TODO(you): return the one-line explanation.
    return "";
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Round-trip: encoding then decoding reproduces the exact bits.
    double px = 100.255;
    std::int32_t qty = 500;
    auto buf = encode_price(px, qty);
    assert(buf.size() == sizeof(double) + sizeof(std::int32_t));
    auto [dpx, dqty] = decode_price(buf.data());
    assert(dpx == px && dqty == qty);

    // Negative qty must round-trip too.
    auto buf2 = encode_price(-3.5, -7);
    auto [dpx2, dqty2] = decode_price(buf2.data());
    assert(dpx2 == -3.5 && dqty2 == -7);

    // as_ordered_key is monotonic on non-negative prices.
    assert(as_ordered_key(0.0) < as_ordered_key(1.0));
    assert(as_ordered_key(1.0) < as_ordered_key(2.0));
    assert(as_ordered_key(2.0) < as_ordered_key(1e9));

    // Explanation is non-empty.
    assert(reinterpret_is_ub()[0] != '\0');
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

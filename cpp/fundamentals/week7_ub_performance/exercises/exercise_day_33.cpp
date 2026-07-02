#include <bit>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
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
    3. Compare with solution_demo() only after attempting it.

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

// TODO 1: serialize double bits + qty into a byte buffer.
std::vector<unsigned char> encode_price(double px, std::int32_t qty) {
    std::vector<unsigned char> buf(sizeof(double) + sizeof(std::int32_t));
    std::uint64_t bits = std::bit_cast<std::uint64_t>(px);
    std::memcpy(buf.data(), &bits, sizeof bits);
    std::memcpy(buf.data() + sizeof bits, &qty, sizeof qty);
    return buf;
}

// TODO 2: deserialize via memcpy only.
std::pair<double, std::int32_t> decode_price(const unsigned char* buf) {
    std::uint64_t bits;
    std::int32_t qty;
    std::memcpy(&bits, buf, sizeof bits);
    std::memcpy(&qty, buf + sizeof bits, sizeof qty);
    return {std::bit_cast<double>(bits), qty};
}

// TODO 3: monotonic unsigned key for non-negative prices.
std::uint64_t as_ordered_key(double px) {
    return std::bit_cast<std::uint64_t>(px);  // monotonic for px >= 0
}

// TODO 4: explain the reinterpret_cast UB.
const char* reinterpret_is_ub() {
    return "*(int*)&f reads a float through an incompatible int lvalue, "
           "violating strict aliasing -> UB (miscompiles at -O2).";
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 33: Strict Aliasing and std::bit_cast\n";
    std::cout << "  - Implement encode/decode with bit_cast + memcpy only.\n";
    std::cout << "  - Round-trip several prices and assert equality.\n";
    std::cout << "  - Verify as_ordered_key is monotonic on a sorted price list.\n";
}

void solution_demo() {
    using namespace curriculum;
    double px = 100.255;
    std::int32_t qty = 500;

    auto buf = encode_price(px, qty);
    auto [dpx, dqty] = decode_price(buf.data());
    std::cout << "  round-trip: px=" << dpx << " qty=" << dqty
              << " exact? " << std::boolalpha << (dpx == px && dqty == qty) << '\n';

    std::uint64_t k1 = as_ordered_key(1.0);
    std::uint64_t k2 = as_ordered_key(2.0);
    std::cout << "  ordered-key monotonic (1.0<2.0 => key<key)? " << (k1 < k2)
              << '\n';

    std::cout << "  why *(int*)&f is UB: " << reinterpret_is_ub() << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}

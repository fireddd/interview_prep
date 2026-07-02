#include <bit>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

/*
Solution - Day 33: Strict Aliasing, Type Punning, and std::bit_cast
===================================================================
Complete, aliasing-safe implementation. Build:
  clang++ -std=c++20 -Wall -Wextra -O2 solution_day_33.cpp -o day33
*/


namespace curriculum {

std::vector<unsigned char> encode_price(double px, std::int32_t qty) {
    std::vector<unsigned char> buf(sizeof(double) + sizeof(std::int32_t));
    std::uint64_t bits = std::bit_cast<std::uint64_t>(px);
    std::memcpy(buf.data(), &bits, sizeof bits);
    std::memcpy(buf.data() + sizeof bits, &qty, sizeof qty);
    return buf;
}

std::pair<double, std::int32_t> decode_price(const unsigned char* buf) {
    std::uint64_t bits;
    std::int32_t qty;
    std::memcpy(&bits, buf, sizeof bits);
    std::memcpy(&qty, buf + sizeof bits, sizeof qty);
    return {std::bit_cast<double>(bits), qty};
}

std::uint64_t as_ordered_key(double px) {
    return std::bit_cast<std::uint64_t>(px);  // monotonic for px >= 0
}

const char* reinterpret_is_ub() {
    return "*(int*)&f reads a float through an incompatible int lvalue, "
           "violating strict aliasing -> UB (miscompiles at -O2).";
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

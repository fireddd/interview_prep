// itch_parser_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread itch_parser_solution.cpp
//
// Drill: parse a NASDAQ-ITCH-style "Add Order" ('A') message out of a raw,
// BIG-ENDIAN (network byte order) byte buffer. This is the market-data parsing
// question at HRT, Jump, Optiver/IMC, Citadel Securities, Tower, Headlands and
// Flow Traders: fixed binary layout, no allocations, memcpy into aligned values,
// manual byte-swap (do NOT reach for <arpa/inet.h>), and a truncation guard so a
// short/partial packet can never read past the buffer.
//
// NOTE: the OTHER classic C++ market-data drill is an epoll/socket TCP server
// that reassembles a byte stream into these messages. epoll is Linux-only, so
// write and run that one on Linux -- it will not compile against macOS/libc++.
// The parsing logic here is portable and is the part worth drilling cold.
//
// ITCH 5.0 "Add Order (No MPID)" 'A', 36 bytes, all multi-byte fields big-endian:
//   off  size  field
//    0    1    Message Type            ('A')
//    1    2    Stock Locate            (u16)
//    3    2    Tracking Number         (u16)
//    5    6    Timestamp               (u48, nanoseconds since midnight)
//   11    8    Order Reference Number  (u64)
//   19    1    Buy/Sell Indicator      ('B' or 'S')
//   20    4    Shares                  (u32)
//   24    8    Stock symbol            (8 ASCII, space-padded)
//   32    4    Price                   (u32, price(4): 4 implied decimals)

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <bit>

namespace drill {

// --- byte-swap helpers: memcpy the raw bytes, then swap to host order if the
// host is little-endian. No <arpa/inet.h>. ---------------------------------
static inline std::uint16_t load_be16(const std::uint8_t* p) {
    std::uint16_t v;
    std::memcpy(&v, p, sizeof v);
    if constexpr (std::endian::native == std::endian::little)
        v = static_cast<std::uint16_t>((v >> 8) | (v << 8));
    return v;
}
static inline std::uint32_t load_be32(const std::uint8_t* p) {
    std::uint32_t v;
    std::memcpy(&v, p, sizeof v);
    if constexpr (std::endian::native == std::endian::little)
        v = ((v >> 24) & 0x000000FFu) | ((v >> 8) & 0x0000FF00u) |
            ((v << 8) & 0x00FF0000u) | ((v << 24) & 0xFF000000u);
    return v;
}
static inline std::uint64_t load_be64(const std::uint8_t* p) {
    std::uint64_t v;
    std::memcpy(&v, p, sizeof v);
    if constexpr (std::endian::native == std::endian::little) {
        v = ((v & 0x00000000000000FFull) << 56) | ((v & 0x000000000000FF00ull) << 40) |
            ((v & 0x0000000000FF0000ull) << 24) | ((v & 0x00000000FF000000ull) << 8)  |
            ((v & 0x000000FF00000000ull) >> 8)  | ((v & 0x0000FF0000000000ull) >> 24) |
            ((v & 0x00FF000000000000ull) >> 40) | ((v & 0xFF00000000000000ull) >> 56);
    }
    return v;
}
// 48-bit big-endian: read six bytes MSB-first. Endian-independent by construction.
static inline std::uint64_t load_be48(const std::uint8_t* p) {
    std::uint64_t v = 0;
    for (int i = 0; i < 6; ++i) v = (v << 8) | p[i];
    return v;
}

struct AddOrder {
    std::uint16_t stock_locate;
    std::uint16_t tracking_number;
    std::uint64_t timestamp;      // 48-bit value
    std::uint64_t order_ref;
    char          side;           // 'B' or 'S'
    std::uint32_t shares;
    char          stock[8];       // raw, space-padded (not NUL-terminated)
    std::uint32_t price;          // price(4)
};

static constexpr std::size_t kAddOrderLen = 36;

// Returns false on a truncated buffer or a non-'A' message; true on success.
bool parse_add_order(const std::uint8_t* buf, std::size_t len, AddOrder& out) {
    if (len < kAddOrderLen) return false;   // truncation guard: never read past end
    if (buf[0] != 'A') return false;        // not an Add Order message
    out.stock_locate    = load_be16(buf + 1);
    out.tracking_number = load_be16(buf + 3);
    out.timestamp       = load_be48(buf + 5);
    out.order_ref       = load_be64(buf + 11);
    out.side            = static_cast<char>(buf[19]);
    out.shares          = load_be32(buf + 20);
    std::memcpy(out.stock, buf + 24, 8);
    out.price           = load_be32(buf + 32);
    return true;
}

}  // namespace drill

static void tests() {
    using namespace drill;

    // Build a known 'A' message big-endian, then round-trip it.
    auto put16 = [](std::uint8_t* p, std::uint16_t v) { p[0] = std::uint8_t(v >> 8); p[1] = std::uint8_t(v); };
    auto put32 = [](std::uint8_t* p, std::uint32_t v) {
        p[0] = std::uint8_t(v >> 24); p[1] = std::uint8_t(v >> 16);
        p[2] = std::uint8_t(v >> 8);  p[3] = std::uint8_t(v);
    };
    auto put48 = [](std::uint8_t* p, std::uint64_t v) {
        for (int i = 0; i < 6; ++i) p[i] = std::uint8_t(v >> (8 * (5 - i)));
    };
    auto put64 = [](std::uint8_t* p, std::uint64_t v) {
        for (int i = 0; i < 8; ++i) p[i] = std::uint8_t(v >> (8 * (7 - i)));
    };

    std::uint8_t buf[kAddOrderLen] = {};
    buf[0] = 'A';
    put16(buf + 1,  0x1234);                  // stock_locate
    put16(buf + 3,  0x0001);                  // tracking_number
    put48(buf + 5,  0x0000ABCDEF01ull);       // timestamp (48-bit)
    put64(buf + 11, 0x1122334455667788ull);   // order_ref
    buf[19] = 'B';                            // side
    put32(buf + 20, 100u);                    // shares
    std::memcpy(buf + 24, "AAPL    ", 8);     // stock, space-padded
    put32(buf + 32, 1503500u);                // price = 150.3500

    AddOrder o{};
    assert(parse_add_order(buf, sizeof buf, o));
    assert(o.stock_locate == 0x1234);
    assert(o.tracking_number == 0x0001);
    assert(o.timestamp == 0x0000ABCDEF01ull);
    assert(o.order_ref == 0x1122334455667788ull);
    assert(o.side == 'B');
    assert(o.shares == 100u);
    assert(std::memcmp(o.stock, "AAPL    ", 8) == 0);
    assert(o.price == 1503500u);

    // Truncation guard: a short buffer must be rejected, not read past the end.
    AddOrder junk{};
    assert(!parse_add_order(buf, 20, junk));
    assert(!parse_add_order(buf, 0, junk));

    // Wrong message type must be rejected.
    std::uint8_t bad[kAddOrderLen] = {};
    bad[0] = 'D';
    assert(!parse_add_order(bad, sizeof bad, junk));
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}

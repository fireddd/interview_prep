#include <algorithm>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Day 1: Value and Reference Semantics
====================================

C++ hands you a choice on every type and every function parameter that most
managed languages make for you: do objects *contain* their data (value
semantics) or *refer* to shared data (reference semantics)? Getting this right
is the difference between predictable, cache-friendly, exception-safe code and a
maze of aliasing bugs and lifetime hazards. In HFT the default is aggressive
value semantics: small, copyable, trivially relocatable structs that live on the
stack or in flat arrays, with zero hidden indirection on the hot path.

Topics Covered:
    1. value semantics: an object owns its bytes; copies are independent
    2. reference semantics: many names alias one object; mutation is visible
    3. copy vs move: deep copy of resources vs stealing a resource handle
    4. pass-by-value, pass-by-const-reference, pass-by-reference tradeoffs
    5. the special member functions and the Rule of 0 / 3 / 5
    6. dangling references and why references never extend a temporary's storage
       (except a const& / rvalue-ref bound *directly* to a temporary)
    7. HFT angle: prefer value types + moves to eliminate heap indirection

Expert checkpoints:
    - For any type, state whether copying it is cheap (bytes) or expensive
      (owns a resource) and whether the compiler-generated copy is correct.
    - Explain what a move leaves the source object in (valid but unspecified).
    - Identify every place a reference or pointer could outlive its referent.
    - Know when copy elision / RVO makes "return by value" free.
    - Prefer the Rule of 0: let members' own special members compose.
*/


namespace curriculum {

// --- Value semantics: copies are fully independent -------------------------
void demo_value_independence() {
    std::cout << "Demo: value semantics -> copies are independent\n";
    std::vector<int> a{1, 2, 3};
    std::vector<int> b = a;  // deep copy: b owns its own buffer
    b[0] = 99;
    std::cout << "  a[0]=" << a[0] << " (unchanged) b[0]=" << b[0] << '\n';
}

// --- Reference semantics: an alias mutates the original --------------------
void bump(int& r) { r += 100; }        // reference parameter: aliases caller
void bump_copy([[maybe_unused]] int v) { v += 100; }  // value parameter: mutates a local copy

void demo_reference_aliasing() {
    std::cout << "Demo: reference semantics -> alias sees mutation\n";
    int x = 1;
    bump_copy(x);
    std::cout << "  after bump_copy: x=" << x << " (unchanged)\n";
    bump(x);
    std::cout << "  after bump:      x=" << x << " (mutated through alias)\n";
}

// --- Copy vs move: a resource-owning type ----------------------------------
// A minimal handle owning a heap buffer so we can watch copy vs move happen.
class Buffer {
public:
    explicit Buffer(std::size_t n, const char* tag)
        : size_(n), data_(std::make_unique<int[]>(n)), tag_(tag) {}

    // Copy: allocate a fresh buffer and duplicate the bytes (expensive).
    Buffer(const Buffer& other)
        : size_(other.size_), data_(std::make_unique<int[]>(other.size_)),
          tag_(other.tag_) {
        std::copy(other.data_.get(), other.data_.get() + size_, data_.get());
        std::cout << "    [copy ctor] duplicated " << size_ << " ints\n";
    }

    // Move: steal the pointer, leave the source empty but valid (cheap).
    Buffer(Buffer&& other) noexcept
        : size_(other.size_), data_(std::move(other.data_)), tag_(other.tag_) {
        other.size_ = 0;
        std::cout << "    [move ctor] stole buffer, no allocation\n";
    }

    std::size_t size() const { return size_; }
    const std::string& tag() const { return tag_; }

private:
    std::size_t size_;
    std::unique_ptr<int[]> data_;
    std::string tag_;
};

void demo_copy_vs_move() {
    std::cout << "Demo: copy vs move on a resource-owning type\n";
    Buffer src(1024, "src");
    std::cout << "  copying src -> dst_copy:\n";
    Buffer dst_copy = src;                 // deep copy: src still valid
    std::cout << "  moving src  -> dst_move:\n";
    Buffer dst_move = std::move(src);      // steal: src now empty
    std::cout << "  dst_copy.size=" << dst_copy.size()
              << " dst_move.size=" << dst_move.size()
              << " src.size=" << src.size() << " (moved-from)\n";
}

// --- Parameter passing tradeoffs -------------------------------------------
// Sink that stores its argument: take by value + move is the modern idiom.
struct OrderBook {
    std::string symbol;
    void set_symbol(std::string s) { symbol = std::move(s); }  // one copy or move
};

std::size_t length_of(const std::string& s) { return s.size(); }  // read-only view

void demo_parameter_passing() {
    std::cout << "Demo: parameter passing idioms\n";
    OrderBook ob;
    std::string name = "AAPL";
    ob.set_symbol(name);              // caller keeps name: one copy into the sink
    ob.set_symbol(std::string("MSFT"));  // temporary: moved in, no copy
    std::cout << "  const& read-only length_of(\"" << name
              << "\")=" << length_of(name) << " symbol=" << ob.symbol << '\n';
}

// --- Dangling reference: a reference does NOT keep storage alive ------------
// Returning a reference to a local is undefined behavior; we show the safe form.
const std::string& safe_ref(const std::string& in) { return in; }  // borrows caller's

void demo_dangling_awareness() {
    std::cout << "Demo: reference lifetime awareness\n";
    std::string owner = "persistent";
    const std::string& ref = safe_ref(owner);  // ref valid while owner lives
    std::cout << "  borrowed ref=" << ref << " (owner still in scope)\n";
    // A const& bound directly to a temporary DOES extend its lifetime:
    const std::string& tmp = std::string("temporary");  // lifetime-extended
    std::cout << "  lifetime-extended temporary=" << tmp << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 1: Value and Reference Semantics\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_value_independence();
    curriculum::demo_reference_aliasing();
    curriculum::demo_copy_vs_move();
    curriculum::demo_parameter_passing();
    curriculum::demo_dangling_awareness();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Value semantics: an object owns its bytes; copies are independent.\n";
    std::cout << "  2. Reference semantics: aliases share one object; mutation is visible.\n";
    std::cout << "  3. Copy duplicates resources; move steals a handle and leaves a\n";
    std::cout << "     valid-but-unspecified source. Mark move ops noexcept.\n";
    std::cout << "  4. Pass read-only args by const&; take sinks by value then std::move.\n";
    std::cout << "  5. References never keep storage alive (except a const&/rvalue-ref\n";
    std::cout << "     bound directly to a temporary). Watch every dangling path.\n";
    std::cout << "  6. HFT: prefer small value types and moves to kill heap indirection.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Value categories — lvalue/xvalue/prvalue, and why copy vs
//   reference semantics follow from them
//   https://en.cppreference.com/w/cpp/language/value_category
// - cppreference: Copy constructor — when copies happen and how value
//   semantics are implemented
//   https://en.cppreference.com/w/cpp/language/copy_constructor
// - CppCon Back to Basics: C++ Value Semantics (Klaus Iglberger, 2022) —
//   value vs reference semantics and why value types are easier to reason on
//   https://www.youtube.com/watch?v=G9MxNwUoSt0
// =============================================================================

#include <cstring>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Day 7: The Rule of Zero, Three, and Five
========================================

The special member functions are the six functions the compiler may generate:
default ctor, destructor, copy ctor, copy assignment, move ctor, move assignment.
The "rules" tell you which ones you must write together and, better, how to avoid
writing any of them.

    Rule of Three  (C++98): if you write one of {dtor, copy ctor, copy assign},
                            you almost certainly need all three.
    Rule of Five   (C++11): with move semantics, the set grows to also include
                            {move ctor, move assign}.
    Rule of Zero   (best):  design classes that own nothing raw, so the compiler
                            generates all six correctly. Push ownership into RAII
                            members (std::unique_ptr, std::vector, std::string).

Topics Covered:
    1. The six special members and when the compiler generates each
    2. Rule of Three: deep copy for classes that own a raw resource
    3. Rule of Five: add move ctor/assign to transfer ownership cheaply
    4. Rule of Zero: prefer members that already manage themselves
    5. How user-declared members suppress implicit move generation
    6. copy-and-swap and the self-assignment / exception-safety story

Expert checkpoints:
    - Identify the invariant: exactly one owner frees the resource, no double free.
    - Explain why declaring a destructor disables the implicit move members.
    - State the failure mode of the compiler's shallow copy over a raw pointer
      (double free / dangling) and how deep copy or move fixes it.
    - HFT angle: move-only value types avoid deep copies of large buffers on the
      hot path; Rule of Zero keeps them correct with zero boilerplate.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// --- Rule of Three / Five: a class that owns a raw heap buffer. -----------
// We manage a C string by hand ONLY to show what the smart pointer does for you.
class Buffer {
public:
    Buffer() = default;
    explicit Buffer(const char* s)
        : size_(std::strlen(s)), data_(new char[size_ + 1]) {
        std::memcpy(data_, s, size_ + 1);
    }

    // (1) Destructor
    ~Buffer() { delete[] data_; }

    // (2) Copy constructor: deep copy so each object owns its own buffer.
    Buffer(const Buffer& other)
        : size_(other.size_),
          data_(other.data_ ? new char[size_ + 1] : nullptr) {
        if (data_) std::memcpy(data_, other.data_, size_ + 1);
    }

    // (4) Move constructor: steal the pointer, leave source empty & destructible.
    Buffer(Buffer&& other) noexcept
        : size_(other.size_), data_(other.data_) {
        other.data_ = nullptr;
        other.size_ = 0;
    }

    // (3)+(5) Unified copy/move assignment via copy-and-swap.
    // Taking the parameter by value lets the compiler pick copy or move for us,
    // and gives self-assignment safety and the strong exception guarantee.
    Buffer& operator=(Buffer other) noexcept {
        swap(*this, other);
        return *this;
    }

    friend void swap(Buffer& a, Buffer& b) noexcept {
        using std::swap;
        swap(a.size_, b.size_);
        swap(a.data_, b.data_);
    }

    const char* c_str() const noexcept { return data_ ? data_ : ""; }
    std::size_t size() const noexcept { return size_; }

private:
    std::size_t size_ = 0;
    char* data_ = nullptr;
};

void demo_rule_of_five() {
    std::cout << "Demo: Rule of Five with a raw-owning Buffer\n";
    Buffer a("order-book");
    Buffer b = a;                 // copy ctor: deep copy, two independent buffers
    Buffer c = std::move(a);      // move ctor: c steals a's pointer, a is empty
    b = c;                        // copy assign (via copy-and-swap)
    std::cout << "  b=\"" << b.c_str() << "\" c=\"" << c.c_str()
              << "\" a.size after move=" << a.size() << '\n';
    // No double free: exactly one owner frees each buffer at scope end.
}

// --- Rule of Zero: same intent, zero special members written. --------------
// Because every member manages itself, the compiler-generated copy, move, and
// destructor are all correct. This is the version you ship.
class Message {
public:
    Message(std::string topic, std::vector<double> payload)
        : topic_(std::move(topic)), payload_(std::move(payload)) {}
    const std::string& topic() const noexcept { return topic_; }
    std::size_t size() const noexcept { return payload_.size(); }
    // No dtor, no copy, no move declared: Rule of Zero. All six are implicit.
private:
    std::string topic_;
    std::vector<double> payload_;
};

void demo_rule_of_zero() {
    std::cout << "Demo: Rule of Zero (members manage themselves)\n";
    Message m("md.updates", {1.0, 2.0, 3.0});
    Message copy = m;              // implicit deep copy (string + vector copy)
    Message moved = std::move(m);  // implicit move (steals buffers)
    std::cout << "  copy.topic=" << copy.topic() << " size=" << copy.size()
              << " moved.size=" << moved.size() << '\n';
}

// --- Gotcha: a user-declared destructor suppresses implicit move members. --
struct HasDtor {
    std::vector<int> v{1, 2, 3};
    ~HasDtor() {}  // harmless-looking, but this DISABLES implicit move ctor/assign
};

void demo_dtor_suppresses_move() {
    std::cout << "Demo: a user-declared dtor blocks implicit MOVE (falls back to copy)\n";
    HasDtor a;
    HasDtor b = std::move(a);  // compiles, but this is a COPY, not a move
    std::cout << "  a.v.size after 'move'=" << a.v.size()
              << " (still 3 => it was copied, not moved)\n";
    std::cout << "  fix: default the moves, or (better) delete the dtor => Rule of Zero\n";
    (void)b;
}

}  // namespace curriculum


int main() {
    std::cout << "Day 7: The Rule of Zero, Three, and Five\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "the six special member functions",
        "Rule of Three: dtor + copy ctor + copy assign",
        "Rule of Five: add move ctor + move assign",
        "Rule of Zero: own nothing raw",
        "user-declared dtor suppresses implicit moves",
        "copy-and-swap for self-assign and exception safety"
    });
    curriculum::demo_rule_of_five();
    curriculum::demo_rule_of_zero();
    curriculum::demo_dtor_suppresses_move();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. If you write one of {dtor, copy ctor, copy assign} you usually\n"
                 "     need all three; add the two moves for the Rule of Five.\n";
    std::cout << "  2. Prefer the Rule of Zero: hold self-managing members so all six\n"
                 "     special members are compiler-generated and correct.\n";
    std::cout << "  3. The compiler's default copy is shallow; over a raw pointer that\n"
                 "     means a double free. Deep copy or move ownership to fix it.\n";
    std::cout << "  4. Declaring a destructor silently disables the implicit MOVE members,\n"
                 "     turning intended moves into expensive copies.\n";
    std::cout << "  5. copy-and-swap gives self-assignment safety and the strong exception\n"
                 "     guarantee with a single assignment operator.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: The rule of three/five/zero — which special members to
//   define together, and when to define none
//   https://en.cppreference.com/w/cpp/language/rule_of_three
// - C++ Core Guidelines C.21 — if you define or =delete any copy, move, or
//   destructor, define or =delete them all
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rc-five
// - Scott Meyers, Effective Modern C++, Item 17 — how the compiler generates
//   special member functions, and when it suppresses them
// =============================================================================

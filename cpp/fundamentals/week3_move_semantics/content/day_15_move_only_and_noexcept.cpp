#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Day 15: Move-Only Types and noexcept Moves
==========================================

Two ideas that separate a competent C++ engineer from an expert on an HFT desk:

  1. Move-only types model unique ownership of a resource (a socket, an order
     handle, a memory-mapped region) that must never be silently duplicated.
     std::unique_ptr and std::thread are the archetypes.

  2. Whether your move constructor is noexcept is not cosmetic. std::vector uses
     std::move_if_noexcept during reallocation: if your move constructor is
     noexcept it MOVES elements into the new buffer (O(1) each); if it can throw
     it COPIES them (O(n) each) to preserve the strong exception guarantee. On a
     growth-heavy hot path, a missing noexcept silently turns cheap moves into
     expensive copies -- a real latency regression that never shows as a bug.

Topics Covered:
    1. move-only types: delete copy, default/define move
    2. unique ownership and why copy is forbidden
    3. why noexcept on move members matters for vector growth
    4. std::move_if_noexcept and the strong exception guarantee
    5. observing move vs copy element behavior during reallocation
    6. noexcept as part of the type's interface/contract
    7. returning and storing move-only types in containers

Expert checkpoints:
    - Explain the exact rule std::vector uses to pick move vs copy on growth.
    - Justify why a throwing move forces vector back to copying.
    - Show how to make a type move-only and why =delete on copy is enough.
    - State why noexcept is a promise the compiler and library rely on.
*/


namespace curriculum {

// A move-only owner: copy is deleted, moves are defined and noexcept.
class UniqueHandle {
public:
    explicit UniqueHandle(int id) : id_(id) {}

    UniqueHandle(const UniqueHandle&) = delete;             // no duplication
    UniqueHandle& operator=(const UniqueHandle&) = delete;

    UniqueHandle(UniqueHandle&& other) noexcept : id_(other.id_) {
        other.id_ = -1;                                     // source released
    }
    UniqueHandle& operator=(UniqueHandle&& other) noexcept {
        if (this != &other) { id_ = other.id_; other.id_ = -1; }
        return *this;
    }
    ~UniqueHandle() = default;

    int id() const { return id_; }

private:
    int id_;
};

// A factory can return a move-only type by value (guaranteed elision / move).
UniqueHandle make_handle(int id) { return UniqueHandle(id); }

void demo_move_only() {
    std::cout << "Demo: a move-only type transfers, never copies\n";
    UniqueHandle a = make_handle(100);
    UniqueHandle b = std::move(a);      // ownership moves to b
    std::cout << "  a.id()=" << a.id() << " (released) b.id()=" << b.id() << '\n';
    // UniqueHandle c = b;              // would not compile: copy is deleted
    std::vector<UniqueHandle> v;
    v.push_back(std::move(b));          // move-only types live in containers via moves
    std::cout << "  stored in vector: v[0].id()=" << v[0].id() << '\n';
}

// Two element types identical except for the noexcept-ness of their move ctor,
// so we can watch std::vector choose move vs copy during reallocation.
struct NoexceptMove {
    static int copies, moves;
    int v = 0;
    NoexceptMove() = default;
    NoexceptMove(const NoexceptMove& o) : v(o.v) { ++copies; }
    NoexceptMove(NoexceptMove&& o) noexcept : v(o.v) { ++moves; }   // noexcept
};
int NoexceptMove::copies = 0;
int NoexceptMove::moves  = 0;

struct ThrowingMove {
    static int copies, moves;
    int v = 0;
    ThrowingMove() = default;
    ThrowingMove(const ThrowingMove& o) : v(o.v) { ++copies; }
    ThrowingMove(ThrowingMove&& o) /* noexcept(false) */ : v(o.v) { ++moves; }
};
int ThrowingMove::copies = 0;
int ThrowingMove::moves  = 0;

template <class T>
void grow_and_report(const char* label) {
    std::vector<T> v;
    v.reserve(1);                       // force reallocations as we push past cap
    for (int i = 0; i < 8; ++i) v.emplace_back();  // each growth relocates elems
    std::cout << "  " << label << ": relocations used copies=" << T::copies
              << " moves=" << T::moves << '\n';
}

void demo_noexcept_drives_vector_growth() {
    std::cout << "Demo: noexcept move => vector moves; throwing move => vector copies\n";
    NoexceptMove::copies = NoexceptMove::moves = 0;
    ThrowingMove::copies = ThrowingMove::moves = 0;
    grow_and_report<NoexceptMove>("noexcept move type");
    grow_and_report<ThrowingMove>("throwing move type");
    std::cout << "  same code path, one keyword decides move vs copy on growth\n";
}

void demo_move_if_noexcept() {
    std::cout << "Demo: std::move_if_noexcept picks the safe category\n";
    NoexceptMove a;
    ThrowingMove b;
    // move_if_noexcept yields an rvalue only if the move is noexcept (or if no
    // copy exists); otherwise it yields an lvalue so a copy is chosen.
    NoexceptMove::copies = NoexceptMove::moves = 0;
    ThrowingMove::copies = ThrowingMove::moves = 0;
    NoexceptMove a2(std::move_if_noexcept(a));   // -> move (noexcept)
    ThrowingMove b2(std::move_if_noexcept(b));   // -> copy (throwing move + copyable)
    std::cout << "  noexcept type: moves=" << NoexceptMove::moves
              << " copies=" << NoexceptMove::copies << '\n';
    std::cout << "  throwing type: moves=" << ThrowingMove::moves
              << " copies=" << ThrowingMove::copies << '\n';
    (void)a2; (void)b2;
}

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) std::cout << "  - " << topic << '\n';
    std::cout << '\n';
}

void print_takeaways() {
    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  - Make a type move-only by deleting copy and defining moves;"
                 " it then models unique ownership like unique_ptr/thread.\n";
    std::cout << "  - Mark move ctor/assign noexcept whenever they cannot throw;"
                 " it is part of the type's contract, not decoration.\n";
    std::cout << "  - vector growth uses move_if_noexcept: noexcept move => move"
                 " elements (fast); throwing move + copyable => copy (slow).\n";
    std::cout << "  - A missing noexcept is a silent latency regression on any"
                 " reallocation-heavy hot path -- audit it in HFT code.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 15: Move-Only Types and noexcept Moves\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "move-only types: delete copy, define moves",
        "unique ownership semantics",
        "noexcept moves and vector growth",
        "std::move_if_noexcept and the strong guarantee",
        "observing move vs copy on reallocation",
        "noexcept as interface contract"
    });
    curriculum::demo_move_only();
    curriculum::demo_noexcept_drives_vector_growth();
    curriculum::demo_move_if_noexcept();
    curriculum::print_takeaways();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: noexcept specifier — declaring non-throwing functions and
//   why move operations should be noexcept
//   https://en.cppreference.com/w/cpp/language/noexcept_spec
// - C++ Core Guidelines ES.56 — write std::move only when you need to move an
//   object to another scope
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#res-move
// - Scott Meyers, Effective Modern C++, Item 14 — declare functions noexcept
//   if they won't emit exceptions (move ops, swap, container growth)
// =============================================================================

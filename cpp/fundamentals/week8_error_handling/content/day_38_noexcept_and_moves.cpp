#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 38: noexcept and Move Operations
====================================

C++ language-fundamentals module (HFT-interview oriented). This day covers the
noexcept specifier and operator, why move constructors must be noexcept for the
standard library to use them, and what std::terminate means when a noexcept
promise is broken.

Topics Covered:
    1. noexcept as part of the function type (a promise, not a hint)
    2. the noexcept operator: compile-time query of an expression's throwiness
    3. std::vector reallocation: noexcept-move vs copy (the strong-guarantee tie-in)
    4. why move ctors/assign should be noexcept; = default and implicit noexcept
    5. what happens when a noexcept function throws (std::terminate, no unwinding)
    6. std::move_if_noexcept and conditional noexcept specifications
    7. HFT angle: noexcept moves keep container growth cheap and let the
       optimizer omit unwinding tables on the hot path

Expert checkpoints:
    - For every move operation you write, ask "can this throw?" and mark it
      noexcept when it cannot.
    - Know the exact rule: vector chooses move over copy on reallocation only
      if the move constructor is noexcept (else it copies to preserve strong).
    - Never mark a function noexcept unless you can guarantee it; a throw
      escaping noexcept is std::terminate, not a catchable error.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ---------------------------------------------------------------------------
// 1. noexcept is part of the function's type. It is a machine-checked promise:
// "this function will not let an exception escape". Callers and the library
// dispatch on it.
// ---------------------------------------------------------------------------
int never_throws() noexcept { return 7; }
int might_throw() { return 7; }  // no promise

void demo_noexcept_specifier() {
    std::cout << "Demo: noexcept is a promise encoded in the type\n";
    std::cout << "  noexcept(never_throws())=" << noexcept(never_throws())
              << " noexcept(might_throw())=" << noexcept(might_throw()) << '\n';
}

// ---------------------------------------------------------------------------
// 2. The noexcept OPERATOR is a compile-time query: noexcept(expr) yields true
// if the compiler can prove expr will not throw. It does NOT evaluate expr.
// Use it to write conditional noexcept specifications.
// ---------------------------------------------------------------------------
void demo_noexcept_operator() {
    std::cout << "Demo: noexcept operator queries throwiness at compile time\n";
    int x = 0;
    std::string s;
    std::cout << "  noexcept(x + 1)=" << noexcept(x + 1)          // built-in int op: true
              << " noexcept(s.at(0))=" << noexcept(s.at(0))       // at() throws: false
              << " noexcept(s.size())=" << noexcept(s.size())     // size() is noexcept: true
              << '\n';
}

// ---------------------------------------------------------------------------
// 3 & 4. The key library rule. std::vector, on reallocation, must move or copy
// existing elements into new storage. To preserve the STRONG guarantee (if the
// operation throws, the vector is unchanged), it will only MOVE elements if the
// element's move constructor is noexcept. Otherwise it COPIES (slower) so that
// a throw mid-way leaves the originals intact.
// ---------------------------------------------------------------------------
struct GoodMove {
    std::string data;
    GoodMove() = default;
    GoodMove(const GoodMove&) { std::cout << "    GoodMove COPY\n"; }
    // noexcept move: vector will use it during growth.
    GoodMove(GoodMove&& o) noexcept : data(std::move(o.data)) {
        std::cout << "    GoodMove MOVE (noexcept)\n";
    }
};

struct BadMove {
    std::string data;
    BadMove() = default;
    BadMove(const BadMove&) { std::cout << "    BadMove COPY\n"; }
    // move NOT marked noexcept: vector falls back to COPY on reallocation.
    BadMove(BadMove&& o) : data(std::move(o.data)) {
        std::cout << "    BadMove MOVE (throwing)\n";
    }
};

void demo_vector_realloc_dispatch() {
    std::cout << "Demo: vector moves only if the move ctor is noexcept\n";
    std::cout << "  GoodMove (noexcept move) growth:\n";
    std::vector<GoodMove> good;
    good.reserve(1);
    good.emplace_back();
    good.emplace_back();  // forces reallocation -> uses MOVE

    std::cout << "  BadMove (throwing move) growth:\n";
    std::vector<BadMove> bad;
    bad.reserve(1);
    bad.emplace_back();
    bad.emplace_back();   // forces reallocation -> falls back to COPY
}

// ---------------------------------------------------------------------------
// 4b. = default derives noexcept automatically: a defaulted move ctor is
// noexcept iff every member's move is noexcept. This is the idiomatic way to
// get correct noexcept moves for free.
// ---------------------------------------------------------------------------
struct Aggregate {
    std::string a;
    std::vector<int> b;
    Aggregate(Aggregate&&) = default;             // noexcept deduced from members
    Aggregate& operator=(Aggregate&&) = default;
    Aggregate() = default;
};

void demo_defaulted_move_noexcept() {
    std::cout << "Demo: defaulted moves deduce noexcept from members\n";
    std::cout << "  is_nothrow_move_constructible<Aggregate>="
              << std::is_nothrow_move_constructible_v<Aggregate>
              << " <std::string>=" << std::is_nothrow_move_constructible_v<std::string>
              << '\n';
}

// ---------------------------------------------------------------------------
// 5. Break the promise -> std::terminate. If an exception tries to escape a
// noexcept function, the runtime calls std::terminate immediately: no further
// unwinding, no catch upstream. We DEMONSTRATE this safely by catching inside.
// ---------------------------------------------------------------------------
void demo_terminate_semantics() {
    std::cout << "Demo: a throw inside noexcept would call std::terminate\n";
    // We contain the throw so the program keeps running. If the try/catch were
    // absent and the throw escaped the noexcept boundary, std::terminate fires.
    auto contained = []() noexcept {
        try {
            throw std::runtime_error("would-be escape");
        } catch (const std::exception& e) {
            std::cout << "  contained inside noexcept: " << e.what() << '\n';
        }
    };
    contained();
    std::cout << "  (if this exception had escaped, std::terminate would run)\n";
}

// ---------------------------------------------------------------------------
// 6. Conditional noexcept and std::move_if_noexcept. A generic wrapper's move
// should be noexcept exactly when the wrapped type's move is. move_if_noexcept
// returns an rvalue ref only when moving is safe (noexcept), else an lvalue ref
// (forcing a copy) — the same logic vector uses.
// ---------------------------------------------------------------------------
template <class T>
struct Boxed {
    T value;
    Boxed(Boxed&& o) noexcept(std::is_nothrow_move_constructible_v<T>)
        : value(std::move(o.value)) {}
    explicit Boxed(T v) : value(std::move(v)) {}
};

void demo_conditional_noexcept() {
    std::cout << "Demo: conditional noexcept mirrors the wrapped type\n";
    std::cout << "  noexcept move Boxed<string>="
              << std::is_nothrow_move_constructible_v<Boxed<std::string>>
              << " Boxed<BadMove>="
              << std::is_nothrow_move_constructible_v<Boxed<BadMove>> << '\n';
    // move_if_noexcept: moves the noexcept-movable one, would copy the other.
    std::string src = "tick-data";
    std::string dst = std::move_if_noexcept(src);  // string move is noexcept -> moved
    std::cout << "  move_if_noexcept moved string; src now size=" << src.size()
              << " dst=" << dst << '\n';
}

// ---------------------------------------------------------------------------
// 7. HFT angle: noexcept moves keep container growth O(n) moves instead of
// O(n) copies, and let the compiler drop exception-handling scaffolding on the
// hot path. Types that flow through hot-path containers should be trivially or
// noexcept-movable.
// ---------------------------------------------------------------------------
struct HotOrder {                 // designed for hot-path containers
    long id;
    double price;
    int qty;
    // All members trivially movable -> implicitly noexcept move, cheap growth.
};

void demo_hft_hot_types() {
    std::cout << "Demo: HFT hot-path types are noexcept/trivially movable\n";
    std::cout << "  is_nothrow_move_constructible<HotOrder>="
              << std::is_nothrow_move_constructible_v<HotOrder>
              << " is_trivially_copyable<HotOrder>="
              << std::is_trivially_copyable_v<HotOrder> << '\n';
    std::vector<HotOrder> book;
    for (long i = 0; i < 5; ++i) book.push_back({i, 100.0 + i, 10});  // cheap growth
    std::cout << "  book size=" << book.size()
              << " last price=" << book.back().price << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 38: noexcept and Move Operations\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "noexcept specifier as a typed promise",
        "the noexcept operator (compile-time query)",
        "vector reallocation dispatches on noexcept move",
        "why move ctors should be noexcept; defaulted moves",
        "std::terminate when a noexcept promise is broken",
        "std::move_if_noexcept and conditional noexcept",
        "HFT: noexcept moves keep container growth cheap"
    });
    curriculum::demo_noexcept_specifier();
    curriculum::demo_noexcept_operator();
    curriculum::demo_vector_realloc_dispatch();
    curriculum::demo_defaulted_move_noexcept();
    curriculum::demo_terminate_semantics();
    curriculum::demo_conditional_noexcept();
    curriculum::demo_hft_hot_types();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — noexcept specifier: it is part of the function type (a
//   promise); a throw escaping it calls std::terminate, with no unwinding.
//   https://en.cppreference.com/w/cpp/language/noexcept_spec
// - cppreference — noexcept operator: the compile-time query of whether an
//   expression can throw, used to write conditional noexcept.
//   https://en.cppreference.com/w/cpp/language/noexcept
// - cppreference — std::move_if_noexcept: how vector picks move vs copy on
//   reallocation to preserve the strong guarantee.
//   https://en.cppreference.com/w/cpp/utility/move_if_noexcept
// - Scott Meyers, "Effective Modern C++" — Item 14: declare functions noexcept
//   only when you can guarantee it, and why moves in particular should be.
// =============================================================================

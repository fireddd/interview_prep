#include <cstddef>
#include <iostream>
#include <memory>
#include <new>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Capstone - Week 3: A Move-Aware Growable Vector (SmallVector)
=============================================================

This capstone ties together the whole week: value categories (Day 11), the
move special members (Day 12), copy elision on element construction (Day 13),
perfect forwarding for emplace_back (Day 14), and noexcept-driven relocation
(Day 15).

SmallVector<T, N> is a growable contiguous container with the small-buffer
optimization: the first N elements live in an inline buffer with no heap
allocation, and it spills to the heap only when it grows past N. This is the
pattern behind LLVM's SmallVector and the fixed-capacity containers used on HFT
hot paths to avoid the allocator entirely for the common small case.

Correctness goals demonstrated:
    - Rule of Five: copy ctor, move ctor, copy assign, move assign, dtor.
    - Elements are relocated with std::move_if_noexcept, exactly like std::vector:
      a noexcept-movable T is MOVED on growth; a throwing-move T is COPIED.
    - Move members are noexcept ONLY when moving T can't throw (conditional
      noexcept), so SmallVector itself composes correctly inside other containers.
    - emplace_back perfect-forwards its arguments into an in-place construction.
    - Correct manual lifetime management: placement-new to construct, explicit
      destructor calls to destroy, raw storage that is never default-constructed.

The demo at the bottom prints move-vs-copy element counts to prove that growth
moves (not copies) a cheap-to-move element type.
*/


namespace curriculum {

template <class T, std::size_t N = 4>
class SmallVector {
public:
    SmallVector() noexcept : data_(inline_ptr()), size_(0), cap_(N) {}

    // Copy constructor: allocate if needed, copy-construct each element.
    SmallVector(const SmallVector& other)
        : data_(nullptr), size_(0), cap_(0) {
        init_from_copy(other);
    }

    // Move constructor. If the source is on the heap we can steal the pointer
    // (O(1)); if it is still inline we must relocate elements one by one since
    // the inline buffer is part of *this and cannot be pointer-swapped.
    // noexcept only when relocating T cannot throw.
    SmallVector(SmallVector&& other)
        noexcept(std::is_nothrow_move_constructible_v<T>) {
        if (other.on_heap()) {
            data_ = other.data_;             // steal heap buffer
            size_ = other.size_;
            cap_  = other.cap_;
            other.data_ = other.inline_ptr();
            other.size_ = 0;
            other.cap_  = N;
        } else {
            data_ = inline_ptr();
            cap_  = N;
            size_ = 0;
            for (std::size_t i = 0; i < other.size_; ++i)
                construct(size_++, std::move_if_noexcept(other.data_[i]));
            other.clear();                   // destroy the moved-from elements
        }
    }

    SmallVector& operator=(const SmallVector& other) {
        if (this != &other) {
            SmallVector tmp(other);          // copy-and-swap: strong guarantee
            swap(tmp);
        }
        return *this;
    }

    SmallVector& operator=(SmallVector&& other)
        noexcept(std::is_nothrow_move_constructible_v<T>) {
        if (this != &other) {
            clear();
            if (on_heap()) ::operator delete(data_);
            if (other.on_heap()) {
                data_ = other.data_;
                size_ = other.size_;
                cap_  = other.cap_;
                other.data_ = other.inline_ptr();
                other.size_ = 0;
                other.cap_  = N;
            } else {
                data_ = inline_ptr();
                cap_  = N;
                size_ = 0;
                for (std::size_t i = 0; i < other.size_; ++i)
                    construct(size_++, std::move_if_noexcept(other.data_[i]));
                other.clear();
            }
        }
        return *this;
    }

    ~SmallVector() {
        clear();
        if (on_heap()) ::operator delete(data_);
    }

    // Perfect-forwarding in-place construction (Day 14). Grows on demand.
    template <class... Args>
    T& emplace_back(Args&&... args) {
        if (size_ == cap_) grow(cap_ * 2);
        construct(size_, std::forward<Args>(args)...);
        return data_[size_++];
    }

    void push_back(const T& v) { emplace_back(v); }
    void push_back(T&& v)      { emplace_back(std::move(v)); }

    std::size_t size() const noexcept { return size_; }
    std::size_t capacity() const noexcept { return cap_; }
    bool on_heap() const noexcept { return data_ != inline_ptr(); }

    T& operator[](std::size_t i) noexcept { return data_[i]; }
    const T& operator[](std::size_t i) const noexcept { return data_[i]; }

    void swap(SmallVector& other) noexcept(std::is_nothrow_move_constructible_v<T>) {
        // Generic swap through moves; handles the inline/heap mix correctly.
        SmallVector tmp(std::move(other));
        other = std::move(*this);
        *this = std::move(tmp);
    }

private:
    // Raw, properly-aligned inline storage; elements are lifetime-managed by hand.
    alignas(T) std::byte inline_storage_[sizeof(T) * N];
    T* data_;
    std::size_t size_;
    std::size_t cap_;

    T* inline_ptr() noexcept { return reinterpret_cast<T*>(inline_storage_); }
    const T* inline_ptr() const noexcept {
        return reinterpret_cast<const T*>(inline_storage_);
    }

    template <class... Args>
    void construct(std::size_t idx, Args&&... args) {
        ::new (static_cast<void*>(data_ + idx)) T(std::forward<Args>(args)...);
    }

    void clear() noexcept {
        for (std::size_t i = 0; i < size_; ++i) data_[i].~T();
        size_ = 0;
    }

    void init_from_copy(const SmallVector& other) {
        if (other.size_ > N) {
            data_ = static_cast<T*>(::operator new(sizeof(T) * other.size_));
            cap_  = other.size_;
        } else {
            data_ = inline_ptr();
            cap_  = N;
        }
        size_ = 0;
        for (std::size_t i = 0; i < other.size_; ++i)
            construct(size_++, other.data_[i]);   // copy-construct each element
    }

    // Grow to at least new_cap, relocating existing elements. Uses
    // std::move_if_noexcept so a throwing-move element type is copied instead,
    // preserving the strong exception guarantee -- exactly std::vector's rule.
    void grow(std::size_t new_cap) {
        if (new_cap < N) new_cap = N;
        T* fresh = static_cast<T*>(::operator new(sizeof(T) * new_cap));
        std::size_t constructed = 0;
        try {
            for (; constructed < size_; ++constructed)
                ::new (static_cast<void*>(fresh + constructed))
                    T(std::move_if_noexcept(data_[constructed]));
        } catch (...) {
            for (std::size_t i = 0; i < constructed; ++i) fresh[i].~T();
            ::operator delete(fresh);
            throw;                               // old buffer untouched: strong guarantee
        }
        for (std::size_t i = 0; i < size_; ++i) data_[i].~T();
        if (on_heap()) ::operator delete(data_);
        data_ = fresh;
        cap_  = new_cap;
    }
};


// ---- Instrumented element type to observe move vs copy on growth ----
struct Counted {
    static int copies;
    static int moves;
    int v = 0;
    Counted() = default;
    explicit Counted(int x) : v(x) {}
    Counted(const Counted& o) : v(o.v) { ++copies; }
    Counted(Counted&& o) noexcept : v(o.v) { ++moves; }   // noexcept -> vector moves
    Counted& operator=(const Counted&) = default;
    Counted& operator=(Counted&&) noexcept = default;
};
int Counted::copies = 0;
int Counted::moves  = 0;

// Same, but with a throwing move so we can show the copy fallback.
struct ThrowingCounted {
    static int copies;
    static int moves;
    int v = 0;
    ThrowingCounted() = default;
    explicit ThrowingCounted(int x) : v(x) {}
    ThrowingCounted(const ThrowingCounted& o) : v(o.v) { ++copies; }
    ThrowingCounted(ThrowingCounted&& o) /* may throw */ : v(o.v) { ++moves; }
};
int ThrowingCounted::copies = 0;
int ThrowingCounted::moves  = 0;

void demo_sbo_no_alloc() {
    std::cout << "Demo: small-buffer optimization keeps small vectors off the heap\n";
    SmallVector<int, 4> v;
    v.emplace_back(1); v.emplace_back(2); v.emplace_back(3);
    std::cout << "  size=" << v.size() << " cap=" << v.capacity()
              << " on_heap=" << v.on_heap() << " (still inline)\n";
    v.emplace_back(4); v.emplace_back(5);      // spill past N=4
    std::cout << "  after spill: size=" << v.size() << " cap=" << v.capacity()
              << " on_heap=" << v.on_heap() << '\n';
}

void demo_growth_moves_not_copies() {
    std::cout << "Demo: growth relocates via move for a noexcept-movable element\n";
    Counted::copies = Counted::moves = 0;
    SmallVector<Counted, 2> v;
    for (int i = 0; i < 8; ++i) v.emplace_back(i);  // forces several regrowths
    std::cout << "  Counted: copies=" << Counted::copies
              << " moves=" << Counted::moves
              << "  (relocations used moves)\n";
}

void demo_throwing_move_falls_back_to_copy() {
    std::cout << "Demo: a throwing-move element is COPIED on growth (strong guarantee)\n";
    ThrowingCounted::copies = ThrowingCounted::moves = 0;
    SmallVector<ThrowingCounted, 2> v;
    for (int i = 0; i < 8; ++i) v.emplace_back(i);
    std::cout << "  ThrowingCounted: copies=" << ThrowingCounted::copies
              << " moves=" << ThrowingCounted::moves
              << "  (move_if_noexcept chose copy)\n";
}

void demo_move_vs_copy_container() {
    std::cout << "Demo: moving the whole SmallVector steals; copying duplicates\n";
    Counted::copies = Counted::moves = 0;
    SmallVector<Counted, 2> src;
    for (int i = 0; i < 5; ++i) src.emplace_back(i);   // heap-backed (size>N)
    int base_copies = Counted::copies, base_moves = Counted::moves;

    SmallVector<Counted, 2> moved(std::move(src));     // heap steal: 0 elem copies/moves
    std::cout << "  after container move: element copies="
              << (Counted::copies - base_copies)
              << " element moves=" << (Counted::moves - base_moves)
              << " (pointer stolen, elements untouched)\n";

    base_copies = Counted::copies;
    SmallVector<Counted, 2> copied(moved);             // deep copy: 5 element copies
    std::cout << "  after container copy: element copies="
              << (Counted::copies - base_copies)
              << " (each element duplicated)\n";
    std::cout << "  copied.size()=" << copied.size() << '\n';
}

void demo_move_only_elements() {
    std::cout << "Demo: SmallVector holds move-only elements (unique_ptr)\n";
    SmallVector<std::unique_ptr<int>, 2> v;
    for (int i = 0; i < 5; ++i) v.emplace_back(std::make_unique<int>(i));
    std::cout << "  size=" << v.size() << " on_heap=" << v.on_heap()
              << " *v[4]=" << *v[4] << '\n';
    SmallVector<std::unique_ptr<int>, 2> moved(std::move(v));
    std::cout << "  moved out; new owner *moved[0]=" << *moved[0] << '\n';
}

void print_takeaways() {
    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  - SBO avoids the allocator for the common small case; spilling"
                 " to the heap is the only path that allocates.\n";
    std::cout << "  - Relocation uses std::move_if_noexcept, so a noexcept move"
                 " gives O(1) relocations and a throwing move falls back to copy.\n";
    std::cout << "  - The container's own move members are conditionally noexcept"
                 " so SmallVector composes correctly inside other containers.\n";
    std::cout << "  - Manual lifetime (placement-new + explicit ~T) plus the"
                 " Rule of Five is what makes a correct, move-aware container.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: Move-Aware Growable Vector (SmallVector)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_sbo_no_alloc();
    curriculum::demo_growth_moves_not_copies();
    curriculum::demo_throwing_move_falls_back_to_copy();
    curriculum::demo_move_vs_copy_container();
    curriculum::demo_move_only_elements();
    curriculum::print_takeaways();
    return 0;
}

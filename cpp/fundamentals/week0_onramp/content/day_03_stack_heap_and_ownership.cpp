#include <iostream>
#include <memory>
#include <string>

/*
Week 0, Day 3: Stack, Heap, and Why C++ Has "Ownership"
=======================================================

LeetCode hides memory management entirely. Real C++ makes it explicit, and
"ownership" is the single most important idea in the language. This lesson is
the on-ramp; Week 1 (object lifetime) and Week 2 (RAII / smart pointers) go deep.

THE STACK: automatic storage. Local variables live here. They are created when
control reaches them and DESTROYED AUTOMATICALLY when their enclosing scope
`{ }` ends -- in reverse order of creation. Fast, no bookkeeping, but the memory
is gone the moment the scope exits.

THE HEAP: dynamic storage. `new` asks the OS/allocator for memory that OUTLIVES
the current scope and lives until you `delete` it. Powerful (lifetime you
control) and dangerous:
    - forget to delete            -> memory LEAK
    - delete twice                -> double-free (corruption / crash)
    - use after delete            -> use-after-free (undefined behavior)

OWNERSHIP answers "whose job is it to free this?" Manual new/delete makes that a
human promise, and humans forget -- especially on the early-return and exception
paths. C++'s answer is RAII: tie a resource's lifetime to an object's lifetime,
so the destructor frees it automatically when the owner leaves scope. The
standard library gives you owners that do this for you:
    - std::unique_ptr<T> : one owner; frees on scope exit; move to transfer.
    - std::shared_ptr<T> : shared ownership; frees when the last owner drops it.
You will rarely write raw new/delete in modern C++ -- you'll hand ownership to a
unique_ptr and let the destructor do the work. That is the whole game.

What you will be able to do after this lesson:
    - Say where a given variable lives (stack vs heap) and when it dies.
    - Name the three heap bugs: leak, double-free, use-after-free.
    - Explain RAII in one sentence and why unique_ptr beats manual delete.
*/


namespace curriculum {

// A noisy type so we can SEE construction and destruction happen.
struct Resource {
    std::string name;
    explicit Resource(std::string n) : name(std::move(n)) {
        std::cout << "    [ctor] acquired " << name << '\n';
    }
    ~Resource() {
        std::cout << "    [dtor] released " << name << '\n';
    }
};

void demo_stack_lifetime() {
    std::cout << "Stack: locals die automatically at scope end (reverse order)\n";
    Resource a{"A"};
    {
        Resource b{"B"};   // lives only inside these braces
        std::cout << "    (inner scope has A and B)\n";
    }                      // B's destructor runs HERE
    std::cout << "    (back in outer scope; B already released, A still alive)\n";
}                          // A's destructor runs HERE

void demo_manual_heap_is_fragile() {
    std::cout << "Heap, manual: correct only if every path deletes exactly once\n";
    Resource* r = new Resource{"manual"};   // heap: outlives no scope on its own
    // If an early return or exception happened before the next line -> LEAK.
    delete r;   // you must remember this, on EVERY path
}

void demo_raii_ownership() {
    std::cout << "Heap, RAII: unique_ptr owns it and frees on scope exit\n";
    std::unique_ptr<Resource> owner = std::make_unique<Resource>("owned");
    std::cout << "    using " << owner->name << " ...\n";
    // No delete needed: when `owner` leaves this scope, ~unique_ptr deletes it,
    // even on an early return or an exception. That is RAII.
}

}  // namespace curriculum


int main() {
    std::cout << "Week 0, Day 3: Stack, Heap, and Why C++ Has \"Ownership\"\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_stack_lifetime();
    std::cout << '\n';
    curriculum::demo_manual_heap_is_fragile();
    std::cout << '\n';
    curriculum::demo_raii_ownership();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Stack locals are freed automatically at scope end; heap (new) lives\n"
        "     until you delete it.\n"
        "  2. Manual heap has three classic bugs: leak, double-free, use-after-free.\n"
        "  3. Ownership = 'whose job is it to free this?' RAII ties freeing to a\n"
        "     destructor so it happens automatically on every exit path.\n"
        "  4. Prefer std::unique_ptr / make_unique over raw new/delete. (Week 2.)\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Storage duration — automatic vs dynamic vs static/thread
//   lifetimes and when each is destroyed
//   https://en.cppreference.com/w/cpp/language/storage_duration
// - C++ Core Guidelines R.3 — a raw pointer (T*) is non-owning; make
//   ownership explicit
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rr-ptr
// - C++ Core Guidelines R.20 — use unique_ptr or shared_ptr to represent
//   ownership
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rr-owner
// =============================================================================

#include <cstddef>
#include <forward_list>
#include <iostream>
#include <iterator>
#include <list>
#include <string>
#include <type_traits>
#include <vector>

/*
Day 23: Iterator Categories and Traits
=======================================

Iterators are the glue between containers and algorithms. The category an
iterator advertises determines which operations are legal and, critically,
which algorithm overloads the compiler selects.

Topics Covered:
    1. the category hierarchy: input/output -> forward -> bidirectional ->
       random-access -> contiguous (C++20)
    2. what each category can do (++, --, +n, dereference, multi-pass)
    3. std::iterator_traits and the *_category tags
    4. C++20 contiguous_iterator and why .data() pointers matter
    5. how algorithm complexity depends on iterator category
    6. std::advance / std::distance dispatch on the category

Expert checkpoints:
    - Rank the categories and state the capability each one adds.
    - Explain why std::sort needs random-access but std::list has its own sort.
    - Show how iterator_traits lets a template ask "what kind of iterator is this?"
    - HFT angle: contiguous iterators (vector/array/span) enable SIMD, prefetch,
      and single memcpy; node-based bidirectional iterators pointer-chase.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// Map a category tag type to a human-readable name for the demos below.
template <typename Category>
const char* category_name() {
    if constexpr (std::is_same_v<Category, std::input_iterator_tag>)
        return "input";
    else if constexpr (std::is_same_v<Category, std::forward_iterator_tag>)
        return "forward";
    else if constexpr (std::is_same_v<Category, std::bidirectional_iterator_tag>)
        return "bidirectional";
    else if constexpr (std::is_same_v<Category, std::random_access_iterator_tag>)
        return "random-access";
    else if constexpr (std::is_same_v<Category, std::contiguous_iterator_tag>)
        return "contiguous";
    else
        return "unknown";
}

// iterator_traits exposes the category so templates can introspect any iterator.
void demo_traits() {
    std::cout << "Demo: iterator_traits reveals each container's category\n";
    using VecCat  = std::iterator_traits<std::vector<int>::iterator>::iterator_category;
    using ListCat = std::iterator_traits<std::list<int>::iterator>::iterator_category;
    using FwdCat  = std::iterator_traits<std::forward_list<int>::iterator>::iterator_category;
    std::cout << "  vector       -> " << category_name<VecCat>() << '\n';
    std::cout << "  list         -> " << category_name<ListCat>() << '\n';
    std::cout << "  forward_list -> " << category_name<FwdCat>() << '\n';
    // Note: vector's iterator_category is random_access even though C++20 also
    // models it as contiguous_iterator via the newer concept machinery.
}

// Random-access iterators support +n and it2 - it1 in O(1); forward do not.
void demo_random_access() {
    std::cout << "Demo: random-access arithmetic (O(1) jumps)\n";
    std::vector<int> v{10, 20, 30, 40, 50};
    auto it = v.begin();
    std::cout << "  it[3]=" << it[3] << " (subscript on iterator)\n";
    std::cout << "  it + 2 -> " << *(it + 2) << '\n';
    std::cout << "  end - begin = " << (v.end() - v.begin()) << " (O(1) distance)\n";
}

// std::advance/distance dispatch on category: O(1) for random-access, O(n) else.
void demo_advance_dispatch() {
    std::cout << "Demo: std::advance/distance adapt to the iterator category\n";
    std::list<int> lst{1, 2, 3, 4, 5};      // bidirectional: advance walks nodes
    auto it = lst.begin();
    std::advance(it, 3);                     // O(n): steps one link at a time
    std::cout << "  list advanced 3 -> " << *it << '\n';

    std::vector<int> v{1, 2, 3, 4, 5};       // random-access: advance is one add
    auto vit = v.begin();
    std::advance(vit, 3);                     // O(1)
    std::cout << "  vector advanced 3 -> " << *vit << '\n';
    std::cout << "  distance(begin,end)=" << std::distance(v.begin(), v.end()) << '\n';
}

// Bidirectional adds --; useful for reverse traversal that forward can't do.
void demo_bidirectional() {
    std::cout << "Demo: bidirectional decrement (walk backwards)\n";
    std::list<int> lst{1, 2, 3};
    auto it = lst.end();
    --it;                                     // legal: bidirectional supports --
    std::cout << "  last element=" << *it << '\n';
    // forward_list is only forward: it has NO operator-- and no end()-based back
    // traversal. That is why it exposes before_begin() and only push_front.
}

// C++20 contiguous guarantees &*(it+n) == &*it + n, so .data() is a real pointer.
void demo_contiguous() {
    std::cout << "Demo: contiguous iterators expose a raw pointer to storage\n";
    std::vector<int> v{1, 2, 3, 4};
    int* p = v.data();                        // one contiguous block
    bool contiguous = (&v[0] + 3 == &v[3]);
    std::cout << "  &v[0]+3 == &v[3] -> " << std::boolalpha << contiguous << '\n';
    std::cout << "  first via pointer=" << *p << '\n';
    // Contiguity is what lets you memcpy, SIMD-load, or hand storage to a C API.
}

}  // namespace curriculum


int main() {
    std::cout << "Day 23: Iterator Categories and Traits\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "category hierarchy input->forward->bidirectional->random-access->contiguous",
        "capabilities added at each level",
        "std::iterator_traits and iterator_category tags",
        "C++20 contiguous_iterator and .data() pointers",
        "algorithm complexity driven by iterator category",
        "std::advance/std::distance tag dispatch"
    });
    curriculum::demo_traits();
    curriculum::demo_random_access();
    curriculum::demo_advance_dispatch();
    curriculum::demo_bidirectional();
    curriculum::demo_contiguous();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — iterator category tags: the input/forward/bidirectional/
//   random-access/contiguous hierarchy and what each category adds.
//   https://en.cppreference.com/w/cpp/iterator/iterator_tags
// - cppreference — std::iterator_traits: how a template asks "what kind of
//   iterator is this?" to select an algorithm overload.
//   https://en.cppreference.com/w/cpp/iterator/iterator_traits
// - cppreference — std::contiguous_iterator (C++20): the concept that unlocks
//   .data() pointers, SIMD, and single-memcpy fast paths.
//   https://en.cppreference.com/w/cpp/iterator/contiguous_iterator
// - cppreference — std::advance / std::distance: category-based dispatch, O(1)
//   for random-access vs O(n) for node-based iterators.
//   https://en.cppreference.com/w/cpp/iterator/advance
// =============================================================================

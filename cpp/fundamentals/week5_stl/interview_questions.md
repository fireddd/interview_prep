# Interview Questions — week5_stl

_C++ fundamentals curriculum. Firm-attributed questions for this phase, grounded in this week's content/exercise files. Day numbers point to the content/exercise file that prepares you for each question. Emphasis is on C++-specific STL mechanics — container Big-O and memory layout, iterator invalidation, `unordered_map` load factor and custom hashing, iterator categories, `<algorithm>`/`<numeric>`, lazy ranges/views, and `std::pmr`/arena allocators for deterministic HFT hot paths._

- "Explain `std::vector`'s geometric growth policy. Why is amortized `push_back` O(1), and what's the total copy work across N pushes?" — Jane Street (Day 21)
- "You `push_back` into a `vector` in a hot loop and hold an iterator across it. Trace exactly when that iterator dangles, and prove why reading through it is undefined behavior." — HRT (Day 21)
- "Compare `std::vector`, `std::deque`, `std::array`, and `std::list` on memory layout and per-operation cost. Which do you reach for by default on a modern CPU and why?" — Citadel (Day 21)
- "Why is `&d[0]` on a `std::deque` unsafe to hand to a C API expecting contiguous memory? Contrast deque's segmented storage with vector's single block." — Optiver/IMC (Day 21)
- "State the iterator- and reference-invalidation rules for `vector`, `deque`, and `list` on insert and erase. Why does `list` never invalidate references except to the erased node?" — Jump Trading (Day 21)
- "Why is a `std::list` almost always the wrong default on the hot path even though its `splice` is O(1)? Explain the pointer-chasing cost in cache terms." — Two Sigma (Day 21)
- "When would you pick `std::array` over `std::vector`? Design a fixed-size price ladder or ring buffer and explain the zero-heap-overhead argument." — Five Rings Capital (Day 21)
- "What does `reserve()` buy you, and how does it interact with iterator stability? Why doesn't `shrink_to_fit` guarantee anything?" — DRW (Day 21)
- "Explain why `std::map` is O(log n) per operation and `std::unordered_map` is amortized O(1). What data structures back each?" — SIG (Day 22)
- "Define load factor precisely. Walk through what happens on a rehash and why it's an O(n) latency spike that also invalidates iterators." — Citadel (Day 22)
- "You need a `symbol -> state` lookup that must never stall mid-session. How do you size an `unordered_map` up front with `reserve()`/`max_load_factor()` to pin the bucket count?" — HRT (Day 22)
- "Show how a bad hash function degrades an `unordered_map` from average O(1) to O(n). What does a collision chain look like, and what makes a good bit-mixing combiner?" — Jane Street (Day 22)
- "Write a custom hash and equality for a user-defined `Symbol{exchange, ticker}` key. Why must `operator==` and the hash agree, and why should the hash be `noexcept`?" — Jump Trading (Day 22)
- "When do you choose `std::map` over `std::unordered_map`? Explain `lower_bound` over a price ladder and why ordered iteration matters." — Flow Traders (Day 22)
- "Contrast `operator[]` and `find()` on an `unordered_map`. Why is `operator[]` a silent bug in a read-only lookup path?" — Optiver/IMC (Day 22)
- "The standard node-based `unordered_map` pointer-chases on every lookup. Why do HFT shops reach for a flat/open-addressing hash map (abseil, robin-hood) instead, and what's the tradeoff?" — Jump Trading (Day 22)
- "Rank the iterator categories from input through contiguous. State the exact capability each level adds over the one below it." — Two Sigma (Day 23)
- "Why does `std::sort` require random-access iterators while `std::list` ships its own `sort` member? What breaks if you try to sort a list with the free function?" — Jane Street (Day 23)
- "Explain how `std::advance` and `std::distance` dispatch on iterator category. Why is `advance` O(1) on a `vector` iterator but O(n) on a `list` iterator?" — DE Shaw (Day 23)
- "What is `std::iterator_traits`, and how does a template introspect an iterator's `iterator_category` to select an algorithm at compile time?" — Citadel (Day 23)
- "What does C++20's `contiguous_iterator` guarantee that `random_access_iterator` does not? Why does `&*(it+n) == &*it + n` unlock SIMD, prefetch, and a single `memcpy`?" — HRT (Day 23)
- "Why does `std::forward_list` expose `before_begin()` and only `push_front`, with no `operator--` or `end()`-based back traversal? Tie it to its iterator category." — Five Rings Capital (Day 23)
- "Explain why `remove()` doesn't change a container's size and returns a new logical end. Walk through the erase-remove idiom and what C++20's `std::erase_if` fuses." — Optiver/IMC (Day 24)
- "Contrast `std::accumulate` with `std::reduce`. Why can `reduce` reorder, and what property must the operation have for a deterministic result?" — Jane Street (Day 24)
- "Give the complexity of `sort`, `nth_element`, and `partial_sort`. You need the median (or p99) latency of a batch — which do you use and why not a full sort?" — Jump Trading (Day 24)
- "You have a sorted price ladder. Contrast `lower_bound`, `upper_bound`, and `binary_search`, and explain the O(log n) level lookup you'd build from them." — DRW (Day 24)
- "When do `std::execution::par` policies actually pay off? Explain why per-element work must dwarf synchronization overhead, and the linking caveat (-ltbb)." — QRT (Day 24)
- "Why prefer a named `<algorithm>` over a hand-rolled loop in trading code? Discuss correctness, intent, and auto-vectorization." — Two Sigma (Day 24)
- "Explain what makes a C++20 view lazy and non-owning. Trace how `v | filter | transform` produces each element on demand with no intermediate container." — Jane Street (Day 25)
- "Describe the dangling pitfall of returning a view built over a local or temporary range. How does `std::ranges::dangling` help catch it?" — Citadel (Day 25)
- "How does `views::iota(1)` model a conceptually infinite range safely? Explain why `take(5)` makes it finite without ever materializing the tail." — Five Rings Capital (Day 25)
- "What is a projection in the ranges algorithms? Show `ranges::sort(book, {}, &Order::price)` and explain why it beats writing a custom comparator." — Optiver/IMC (Day 25)
- "Argue the HFT case for view pipelines over building intermediate `std::vector`s. Where does the data live during the pipeline, and what allocation cost do you avoid?" — Flow Traders (Day 25)
- "Walk through the STL allocator model: what must `allocate(n)` return, what alignment guarantee does it owe, and what is rebind for?" — Jane Street (Day 26)
- "malloc can take microseconds and is non-deterministic. Enumerate the sources (locks, page faults, TLB misses) and explain why that's unacceptable on a trading hot path." — HRT (Day 26)
- "Explain how `std::pmr` swaps the allocation strategy at runtime via a `memory_resource` pointer while keeping the container type fixed. Contrast with a compile-time allocator template parameter." — Citadel (Day 26)
- "Contrast a `monotonic_buffer_resource` arena (free is a no-op, O(1) bulk reset) with a general free-list. When is a bump-pointer arena exactly the right tool, and when does it leak?" — DRW (Day 26)
- "Sketch a hand-written arena allocator that satisfies the Allocator requirements so an STL container accepts it. How do you handle alignment in the bump, and why does the equality operator compare the underlying arena?" — Jump Trading (Day 26)
- "Design an allocation-free order-processing path. Combine `reserve()`-pinned containers, `pmr` arenas, and stack-backed buffers to give bounded, predictable latency." — Flow Traders (Day 21-26)

## Flat hash maps and intrusive containers (Days 21b, 22b)

- "What's wrong with `std::unordered_map`?" — Jane Street (Day 22b)
- "Which clauses of the standard force `unordered_map` to be node-based? Why can't a vendor just ship an open-addressed one?" — HRT (Day 22b)
- "Name the production replacements for `std::unordered_map` and say what each one is. When would you still pick the standard container?" — Citadel (Day 22b)
- "Explain SwissTable's control bytes. What are H1 and H2, and why does the tag array let a failing probe avoid touching the key at all?" — Jump Trading (Day 22b)
- "What's the cost of open addressing? Give me two failure modes." — Optiver/IMC (Day 22b) — *weak hash clustering under linear probing; tombstones after erase degrading probe length until a rehash*
- "You hold a pointer into a hash map across an insert. What breaks with `absl::flat_hash_map`, and what would you use instead?" — DRW (Day 22b) — *`absl::node_hash_map`, or store indices rather than pointers*
- "What's wrong with `std::deque`?" — Two Sigma (Day 21) — *the per-implementation block sizes: libc++ `max(16 elems, 4096 B)`, libstdc++ 512 B, MSVC ONE element for any `T` over 8 bytes (microsoft/STL#147)*
- "Design a limit order book. What's the data structure at each price level and why not `std::list`?" — Jane Street (Day 21b) — *intrusive FIFO per level + hash map order-ID → `Order*` for O(1) cancel; `std::list` costs one allocation per order and the allocator is the tail*
- "What does an intrusive container buy you over `std::list`, and what does it cost you?" — Five Rings Capital (Day 21b) — *zero allocations, O(1) unlink from the object alone, multi-list membership; you take on lifetime management*
- "Boost.Intrusive's `auto_unlink` hook is incompatible with constant-time `size()`. Why?" — Jump Trading (Day 21b) — *unlinking without a reference to the list cannot decrement the list's counter*

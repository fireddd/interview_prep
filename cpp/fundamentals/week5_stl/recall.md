# Recall — Week 5: The STL

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/fundamentals/week5_stl`.

## Day 21 — Sequence Containers
- Q: Why is vector's push_back amortized O(1) even though a full buffer must reallocate and copy?
  A: vector grows geometrically (e.g. doubling capacity), so across N push_backs the
     total copy work is a geometric series summing to O(N). Divide that total by N and
     each push_back averages O(1). Individual grows are O(current size), but they get
     rarer as the buffer gets bigger, so the amortized cost stays constant.

- Q: Which operations invalidate iterators/references/pointers for vector, deque, and list, and why do they differ?
  A: vector: any insertion that grows capacity invalidates ALL iterators, references,
     and pointers (the whole buffer moves); erase invalidates from the erase point on.
     deque: push_front/back do NOT invalidate references to existing elements, but they
     DO invalidate iterators (elements live in separate chunks, so a reference to an
     element stays put even as the iterator bookkeeping changes).
     list: never invalidates iterators/references except to the erased element itself,
     because each node has a stable address and nothing else moves.

- Q: Why can't you hand &d[0] of a std::deque to a C API expecting a contiguous buffer?
  A: A deque is segmented — it stores elements in multiple fixed-size chunks, not one
     contiguous block. &d[0] points only into the first chunk; the elements are not
     laid out sequentially in memory, so a C API reading n contiguous ints would run
     off the chunk. Only vector, array, and (C++20) span/string guarantee contiguity.

- Q: What does reserve() buy you in a hot loop, and what does it NOT do that a wrong assumption might make you think?
  A: reserve(n) does one allocation up front so the loop never reallocates — the data()
     pointer and all iterators stay stable for those n inserts, eliminating copy churn.
     It changes capacity, NOT size (the elements aren't constructed until you push).
     The mirror op, shrink_to_fit(), is only a non-binding request to release spare
     capacity — the implementation may ignore it.

## Day 22 — Associative and Unordered Containers
- Q: Why is std::map O(log n) per operation while std::unordered_map is average O(1)?
  A: map is a balanced binary search tree (red-black tree): keys are kept sorted, so a
     lookup walks down a tree of height O(log n) doing comparisons. unordered_map is a
     hash table: a key is hashed to a bucket in O(1), and with a good hash and bounded
     load factor each bucket holds few elements, so lookup is average O(1) — but worst
     case O(n) if everything collides into one bucket.

- Q: Define load factor, and describe exactly when and how a rehash happens and its cost.
  A: load factor = size / bucket_count (average elements per bucket). When an insert
     would push the load factor above max_load_factor, the table rehashes: it grows the
     bucket array and re-buckets EVERY existing element (recomputing/placing by hash).
     That is an O(n) spike and it invalidates all iterators. reserve(n) up front sizes
     the table so the hot path never pays a mid-session rehash.

- Q: How does a bad hash function degrade unordered_map to O(n), and what makes a good one?
  A: If the hash maps many distinct keys to the same bucket (extreme: returning a
     constant), all those keys pile into one collision chain, and every lookup scans
     that chain linearly — O(n). A good hash spreads bits across the whole output so
     keys distribute evenly across buckets; for a composite key you combine field
     hashes with a mixing constant/shift so the fields' bits interact.

- Q: For a user-defined key type in unordered_map, what two things must you supply, and how does that contrast with operator[] vs find on lookup?
  A: You must supply a hash functor (maps key -> size_t) and an equality (operator== or
     a KeyEqual) — the table hashes to a bucket, then uses equality to find the exact
     key within the chain. On lookup, find() returns end() on a miss and mutates
     nothing; operator[] INSERTS a default-constructed value on a miss, so use find/
     contains for pure reads.

## Day 23 — Iterator Categories and Traits
- Q: Rank the iterator categories and state the capability each level adds.
  A: input/output (single-pass read or write, ++ and deref) -> forward (multi-pass,
     can re-traverse) -> bidirectional (adds --, walk backwards) -> random-access
     (adds +n, -n, it2-it1, subscript, all O(1)) -> contiguous (C++20; guarantees
     elements are laid out so &*(it+n) == &*it + n, i.e. a real pointer to storage).
     Each level is a superset of the one before.

- Q: Why does std::sort require random-access iterators, and how does std::advance stay correct on a list that lacks them?
  A: std::sort needs O(1) jumps and distance arithmetic (partitioning, pivoting), which
     only random-access iterators provide — that's why std::list, whose iterators are
     only bidirectional, ships its own list::sort. std::advance/distance dispatch on the
     iterator_category tag: for random-access it's a single pointer add (O(1)); for
     bidirectional/forward it steps one link at a time (O(n)).

- Q: What does std::iterator_traits give a template, and why is it needed?
  A: iterator_traits<It> exposes an iterator's associated types — iterator_category,
     value_type, difference_type, pointer, reference. A generic algorithm reads
     iterator_category to ask "what kind of iterator is this?" and select the right
     strategy/overload at compile time (e.g. O(1) vs O(n) advance), and reads value_type
     to declare temporaries. It works uniformly for class iterators and raw pointers.

- Q: What does the C++20 contiguous_iterator guarantee add over random-access, and why does it matter on a hot path?
  A: contiguous guarantees the elements are physically adjacent in memory, so
     &*(it+n) == &*it + n and .data() is a genuine pointer into one block. That enables
     memcpy, SIMD/vector loads, hardware prefetch, and handing storage to a C API —
     none of which are safe on node-based bidirectional iterators (list), which
     pointer-chase and scatter cache misses.

## Day 24 — Algorithms and Numeric
- Q: Why does std::remove not change the container's size, and what must follow it?
  A: std::remove works only through iterators — it has no handle on the container, so it
     can't resize. It compacts the kept elements toward the front and returns an iterator
     to the new logical end; the tail beyond that holds unspecified leftover values. You
     must call container.erase(newEnd, end()) to actually shrink — hence the erase-remove
     idiom. C++20's std::erase / std::erase_if fuse both steps into one call.

- Q: Contrast std::accumulate with std::reduce — when are they NOT interchangeable?
  A: accumulate folds strictly left-to-right in order, applying the op sequentially, so
     the result is deterministic even for non-associative ops. reduce is permitted to
     reorder and parallelize the fold, so it only gives a well-defined result when the
     operation is associative AND commutative. For floating-point addition (not truly
     associative) reduce can produce different roundings, and reduce can parallelize for
     speed where accumulate cannot.

- Q: Give the complexity and use case of sort, nth_element, and partial_sort.
  A: sort: O(n log n), fully orders the range. nth_element: O(n) average — places the
     k-th element in its final sorted position and partitions the rest around it (great
     for median/percentile latency without a full sort). partial_sort: O(n log k) —
     sorts only the first k elements (the smallest k, in order), leaving the rest
     unspecified (top-k queries).

- Q: What preconditions do lower_bound/upper_bound/binary_search require, and what does each return?
  A: The range must already be sorted (by the same ordering). lower_bound returns the
     first position with key >= value; upper_bound returns the first position with key
     > value; the half-open [lower, upper) is the run of equal keys. binary_search
     returns just a bool for membership. All are O(log n) on random-access iterators —
     the basis for O(log n) price-level lookups.

## Day 25 — Ranges and Views (C++20)
- Q: Why does constructing a view like `v | filter | transform` do no work, and what does the view own?
  A: Views are lazy and non-owning. Building the pipeline only wires up adaptor objects
     that hold the predicate/function and a reference to the source range — no elements
     are read or produced. Work happens only when you iterate the final view, which pulls
     elements through on demand. The view owns none of the data; it borrows the
     underlying range.

- Q: Trace how `v | views::filter(even) | views::transform(square)` produces its elements.
  A: It runs element-by-element on demand, not stage-by-stage over the whole vector. When
     you ask the final view for the next element, transform asks filter for the next
     element; filter pulls from v, skipping odds until it finds an even, and hands it up;
     transform squares that one value and yields it. No intermediate container is ever
     allocated — one element flows through the whole pipe at a time.

- Q: What is the dangling pitfall with views, and how do the standard-library ranges guardrails help catch it?
  A: Because a view is non-owning, a view built over a temporary (or over a local that
     goes out of scope) references storage that has already been destroyed — using it is
     undefined behavior. Returning a view over a local vector dangles. The library models
     this with std::ranges::dangling: range algorithms that would return an iterator into
     an expiring range return a dangling sentinel instead, turning some misuse into a
     compile-time error.

- Q: What is a projection in ranges algorithms, and why is it cleaner than a custom comparator?
  A: A projection is an extra callable (often a pointer-to-member like &Order::price)
     that the algorithm applies to each element BEFORE comparing/searching, so it
     operates "by" that field using the default ordering. `ranges::sort(book, {},
     &Order::price)` sorts orders by price with no hand-written comparator — you separate
     "what to compare on" (projection) from "how to compare" (the comparator), which is
     more composable and less error-prone.

## Day 26 — Allocators
- Q: What must allocate(n) return, and what are the minimal pieces a type needs to be an STL Allocator?
  A: allocate(n) must return a pointer to raw, uninitialized storage for n objects of T,
     suitably aligned for T (e.g. via ::operator new). The minimal allocator provides a
     value_type, an allocate(n)/deallocate(p, n) pair, a templated rebind-style
     converting constructor (so a container can allocate node types, not just T), and an
     operator== so two allocators can be tested for interchangeability. construct/destroy
     and other members are supplied by std::allocator_traits defaults.

- Q: How does std::pmr change WHEN the allocation strategy is chosen compared with a classic templated allocator?
  A: A classic allocator is a template parameter, so the strategy is baked into the
     container's type at compile time (vector<int, MyAlloc>). pmr moves the choice to
     runtime: the container type is fixed (std::pmr::vector<int>) and it holds a pointer
     to a memory_resource, so you swap the backing strategy (monotonic arena, pool, etc.)
     by passing a different resource at construction — no new type, and different pmr
     containers can share one resource.

- Q: Contrast a monotonic_buffer_resource / arena allocator with a general-purpose free-list, and what makes reset O(1)?
  A: A monotonic arena just bumps a pointer forward on each allocate and makes deallocate
     a no-op — it never reuses individual freed slots. Reclaim is bulk: reset() sets the
     used offset back to 0, freeing everything at once in O(1), with no per-object
     bookkeeping. A general free-list must track and recycle each freed block
     individually (more metadata, fragmentation, per-object free cost), trading
     per-object reuse for that overhead.

- Q: Why do HFT hot paths avoid malloc in favor of arena/pool allocators?
  A: malloc/global new can take microseconds and is non-deterministic — it may take
     locks, trigger page faults, or miss the TLB, so its latency has an unpredictable
     tail. Arena/pool allocators serve memory from a pre-owned buffer with a bump pointer,
     giving bounded, predictable latency and no per-object free on the hot path, while
     keeping hot data contiguous for cache locality.

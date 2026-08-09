#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

/*
Day 22b: Why std::unordered_map Is the Wrong Default -- Flat Hash Maps
=====================================================================

Day 22 taught the standard hash table. This day teaches why almost no
performance-sensitive C++ codebase written after ~2017 actually uses it.

THE PROBLEM IS IN THE SPECIFICATION, NOT THE IMPLEMENTATION. C++11 gave
unordered_map three guarantees that, taken together, force a particular data
structure: (1) references and pointers to elements stay valid across rehash --
only iterators are invalidated; (2) it exposes a *bucket interface*
(bucket_count(), bucket(key), and per-bucket local iterators begin(n)/end(n));
and (3) it guarantees reference stability for elements that are not erased. A
table that stores elements *inline in an array* cannot honour any of that,
because growing the array moves every element and every address changes. So a
conforming unordered_map must allocate each element in its own heap node and
chain the nodes off a bucket array. That is not a vendor being lazy -- libstdc++,
libc++, and MSVC all ship chaining because the standard leaves no alternative.

WHAT THAT COSTS YOU, in the terms interviewers care about:
    - One heap allocation per insert. The allocator is the single largest source
      of tail latency in most hot paths; this hands it your insert path.
    - At least one pointer chase per lookup, and one per collision after that.
      The bucket array gives you a cache miss, the node gives you another, and
      the key comparison gives you a third if the key is a std::string.
    - Nodes are scattered across the heap, so the prefetcher cannot help. A
      linear scan of an unordered_map is a random walk through memory.

THE FIX IS OPEN ADDRESSING: store elements directly in one flat array and, on a
collision, probe forward to the next slot instead of chasing a pointer. You give
up reference stability -- which is exactly the guarantee the standard forbids you
from giving up -- and you get a lookup that usually touches ONE cache line.

The modern production form is Google's SwissTable (Matt Kulukundis, CppCon 2017),
and its trick is a separate CONTROL BYTE array. Split the hash into two parts:
H1 (the high bits) picks the starting slot, and H2 (the low 7 bits) is stored as
a one-byte tag in the control array. To probe, you scan control BYTES, not keys.
A single 64-byte cache line holds 64 control bytes, so one line fetch screens 64
slots, and a real implementation compares 16 of them at once with a single SSE2
`_mm_cmpeq_epi8`. You only touch the actual key/value slot when a tag matches --
which means you almost never pay for a key comparison that is going to fail.

The named implementations to have in your mouth in an interview:
    absl::flat_hash_map          Google, the SwissTable reference
    boost::unordered_flat_map    Boost 1.81+, same family, standalone
    folly::F14ValueMap           Meta; F14 = "14-way probing", SIMD tags too
    ankerl::unordered_dense      header-only, dense storage + index array
    Rust's std HashMap           a port of SwissTable ("hashbrown")

THE HONEST CAVEAT (say this before the interviewer does): open addressing is not
free. It needs a good hash -- SwissTable assumes hash bits are well distributed
and will degrade badly on an identity hash over sequential integers, where
chaining shrugs. It cannot give you reference stability, so if you hold pointers
into the map across an insert you must use a node-based map (absl::node_hash_map)
or store indices instead of pointers. And erase leaves tombstones that degrade
probe length until you rehash.

This file implements a small SwissTable-shaped map so the mechanism is code, not
vocabulary, and measures the allocation counts that make the argument.

What you will be able to do after this lesson:
    - Explain which clause of the standard forces unordered_map to be node-based.
    - Split a hash into H1/H2 and probe a control-byte array.
    - Name the production replacements and when each is the right one.
    - State the two costs of open addressing (hash quality, no reference
      stability) instead of pretending it dominates unconditionally.

Interview checkpoints:
    - "What's wrong with std::unordered_map?" -> node-based by mandate; one
      allocation per insert, pointer chase per lookup; name the replacements.
    - "Why can't the standard just fix it?" -> reference stability and the bucket
      interface are in the contract; changing them breaks ABI and existing code.
    - "When would you still reach for the std one?" -> when you genuinely need
      pointer stability, or when the map is cold and not worth a dependency.
    - "What breaks a SwissTable?" -> a weak hash; sequential-integer identity
      hashes cluster under linear probing.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// --- A counting allocator, so "one allocation per insert" is measured ---------
inline std::size_t& alloc_count() {
    static std::size_t n = 0;
    return n;
}

template <class T>
struct CountingAllocator {
    using value_type = T;
    CountingAllocator() noexcept = default;
    // Must be implicit: the container rebinds this allocator to its node type.
    template <class U>
    CountingAllocator(const CountingAllocator<U>&) noexcept {}  // NOLINT

    T* allocate(std::size_t n) {
        ++alloc_count();
        return static_cast<T*>(::operator new(n * sizeof(T)));
    }
    void deallocate(T* p, std::size_t) noexcept { ::operator delete(p); }

    template <class U>
    bool operator==(const CountingAllocator<U>&) const noexcept { return true; }
};

// --- A deterministic hash, so H1/H2 are reproducible on every platform --------
// FNV-1a. Real tables use a stronger mixer (absl uses wyhash); FNV is used here
// because std::hash is implementation-defined and would print different probe
// sequences on different stdlibs, which would make this lesson unteachable.
std::uint64_t fnv1a(const std::string& s) {
    std::uint64_t h = 1469598103934665603ULL;
    for (unsigned char c : s) {
        h ^= c;
        h *= 1099511628211ULL;
    }
    return h;
}

// --- A SwissTable-shaped open-addressing map ---------------------------------
// Storage is ONE flat slot array plus ONE flat control-byte array. There is no
// node, no per-element allocation, and no pointer chase.
class FlatHashMap {
public:
    // Control byte encoding, matching abseil's scheme closely enough to teach it:
    //   kEmpty   (sign bit set, 0b1000'0000) -- never used; ends a probe.
    //   kDeleted (sign bit set, 0b1111'1110) -- tombstone; probe continues.
    //   0..127                               -- FULL, and the value IS H2.
    // The sign bit is the "is this slot occupied" test, which is why a SIMD
    // implementation can screen 16 slots with one compare + one movemask.
    static constexpr std::int8_t kEmpty   = static_cast<std::int8_t>(0x80);
    static constexpr std::int8_t kDeleted = static_cast<std::int8_t>(0xFE);

    explicit FlatHashMap(std::size_t initial_capacity = 8) {
        reset(initial_capacity);
    }

    // Returns true if the key was newly inserted, false if it was overwritten.
    bool insert(const std::string& key, int value) {
        // SwissTable's max load factor is 7/8: past that, probe chains lengthen
        // faster than the memory saving is worth.
        if ((size_ + 1) * 8 > capacity() * 7) {
            rehash(capacity() * 2);
        }
        const std::uint64_t h = fnv1a(key);
        const std::size_t mask = capacity() - 1;
        const std::int8_t h2 = static_cast<std::int8_t>(h & 0x7F);
        std::size_t idx = static_cast<std::size_t>(h >> 7) & mask;

        std::size_t first_tombstone = capacity();  // capacity() == "none seen"
        probes_ = 0;
        for (;;) {
            ++probes_;
            const std::int8_t c = ctrl_[idx];
            if (c == kEmpty) break;                       // key is not present
            if (c == kDeleted) {
                if (first_tombstone == capacity()) first_tombstone = idx;
            } else if (c == h2 && slots_[idx].first == key) {
                slots_[idx].second = value;               // overwrite in place
                return false;
            }
            idx = (idx + 1) & mask;
        }
        // Reuse a tombstone if we passed one -- it keeps the table dense.
        const std::size_t target =
            (first_tombstone != capacity()) ? first_tombstone : idx;
        ctrl_[target] = h2;
        slots_[target] = {key, value};
        ++size_;
        return true;
    }

    // NOTE THE RETURN TYPE: a pointer straight INTO the flat array. That is the
    // whole performance argument, and simultaneously the whole hazard -- the
    // next insert that rehashes invalidates it. std::unordered_map is forbidden
    // from doing this, which is why it cannot be flat.
    int* find(const std::string& key) {
        const std::size_t idx = find_index(key);
        return (idx == capacity()) ? nullptr : &slots_[idx].second;
    }

    bool erase(const std::string& key) {
        const std::size_t idx = find_index(key);
        if (idx == capacity()) return false;
        // A TOMBSTONE, not kEmpty: writing kEmpty here would truncate the probe
        // chain of every key that collided past this slot, silently losing them.
        ctrl_[idx] = kDeleted;
        slots_[idx] = {};
        --size_;
        return true;
    }

    std::size_t size() const { return size_; }
    std::size_t capacity() const { return ctrl_.size(); }
    std::size_t last_probe_count() const { return probes_; }
    const std::vector<std::int8_t>& control_bytes() const { return ctrl_; }

private:
    // Returns the slot index holding `key`, or capacity() if absent.
    std::size_t find_index(const std::string& key) {
        const std::uint64_t h = fnv1a(key);
        const std::size_t mask = capacity() - 1;
        const std::int8_t h2 = static_cast<std::int8_t>(h & 0x7F);
        std::size_t idx = static_cast<std::size_t>(h >> 7) & mask;

        probes_ = 0;
        for (;;) {
            ++probes_;
            const std::int8_t c = ctrl_[idx];
            if (c == kEmpty) return capacity();
            // The tag check is the point: it rejects a wrong slot by reading ONE
            // byte out of a control array that is already in L1, without ever
            // touching the (much larger, much colder) key.
            if (c == h2 && slots_[idx].first == key) return idx;
            idx = (idx + 1) & mask;
        }
    }

    void reset(std::size_t cap) {
        ctrl_.assign(cap, kEmpty);
        slots_.assign(cap, {});
        size_ = 0;
    }

    void rehash(std::size_t new_cap) {
        // ONE allocation for the whole table, no matter how many elements --
        // contrast with one allocation per element for a node-based map.
        std::vector<std::int8_t> old_ctrl = std::move(ctrl_);
        std::vector<std::pair<std::string, int>> old_slots = std::move(slots_);
        reset(new_cap);
        for (std::size_t i = 0; i < old_ctrl.size(); ++i) {
            if (old_ctrl[i] >= 0) {  // sign bit clear == FULL
                insert(old_slots[i].first, old_slots[i].second);
            }
        }
    }

    std::vector<std::int8_t> ctrl_;
    std::vector<std::pair<std::string, int>> slots_;
    std::size_t size_ = 0;
    std::size_t probes_ = 0;
};


// --- Demos -------------------------------------------------------------------

// The crux: the standard's reference-stability promise is what forbids flatness.
void demo_reference_stability() {
    std::cout << "Demo 1: reference stability -- the clause that forces nodes\n";

    std::unordered_map<std::string, int> node_map;
    node_map["AAPL"] = 100;
    int* std_ptr = &node_map["AAPL"];
    for (int i = 0; i < 1000; ++i) node_map["k" + std::to_string(i)] = i;
    std::cout << "  unordered_map: address of AAPL after 1000 inserts (many "
                 "rehashes)\n"
              << "    still valid = " << std::boolalpha
              << (std_ptr == &node_map["AAPL"])
              << "  value = " << *std_ptr << '\n'
              << "    the standard REQUIRES this. Elements cannot move, so they\n"
                 "    cannot live in the array that grows -> one node each.\n";

    FlatHashMap flat;
    flat.insert("AAPL", 100);
    const int* flat_ptr = flat.find("AAPL");
    for (int i = 0; i < 1000; ++i) flat.insert("k" + std::to_string(i), i);
    std::cout << "  FlatHashMap:   address of AAPL after the same 1000 inserts\n"
              << "    still valid = " << (flat_ptr == flat.find("AAPL"))
              << "  <- the element MOVED when the array grew.\n"
                 "    This is the trade. Hold indices, not pointers.\n";
}

// The cost that shows up as tail latency: allocations.
void demo_allocation_count() {
    std::cout << "Demo 2: allocations per insert (the tail-latency argument)\n";
    constexpr int kN = 1000;

    // reserve() first so the bucket array is allocated once up front and every
    // remaining allocation is unambiguously a per-element NODE.
    using CountedMap =
        std::unordered_map<std::string, int, std::hash<std::string>,
                           std::equal_to<std::string>,
                           CountingAllocator<std::pair<const std::string, int>>>;
    CountedMap m;
    m.reserve(kN * 2);
    const std::size_t before = alloc_count();
    for (int i = 0; i < kN; ++i) m.emplace("k" + std::to_string(i), i);
    const std::size_t node_allocs = alloc_count() - before;

    std::cout << "  std::unordered_map: " << node_allocs
              << " allocations for " << kN << " inserts"
              << " (~" << (static_cast<double>(node_allocs) / kN)
              << " per insert)\n";
    std::cout << "  FlatHashMap:        O(log N) reallocations total -- one per\n"
                 "    growth of the single flat array, amortized to ~0 per insert.\n"
                 "  In a feed handler the allocator is the p99.9 spike. This is\n"
                 "  the number the interviewer is actually asking about.\n";
}

// H1 picks the slot, H2 is the byte you scan. Show both, concretely.
void demo_h1_h2_and_probing() {
    std::cout << "Demo 3: H1 selects the slot, H2 is the byte you scan\n";
    FlatHashMap m(16);
    const char* symbols[] = {"AAPL", "MSFT", "GOOG", "AMZN", "NVDA"};
    for (const char* s : symbols) m.insert(s, 1);

    std::cout << "  key     H1(slot)  H2(tag)  probes-to-find\n";
    for (const char* s : symbols) {
        const std::uint64_t h = fnv1a(s);
        const std::size_t h1 = static_cast<std::size_t>(h >> 7) % m.capacity();
        const int h2 = static_cast<int>(h & 0x7F);
        m.find(s);
        std::cout << "  " << s << "      " << h1 << "        " << h2
                  << "       " << m.last_probe_count() << '\n';
    }

    std::size_t full = 0;
    for (std::int8_t c : m.control_bytes()) {
        if (c >= 0) ++full;
    }
    std::cout << "  control array: " << m.capacity() << " bytes, " << full
              << " full\n"
              << "    All " << m.capacity() << " control bytes fit in ONE cache "
                 "line, so a probe\n"
                 "    screens the whole table without touching a single key.\n"
                 "    abseil compares 16 of these bytes per SSE2 instruction.\n";
}

// Tombstones are the honest downside of open addressing. To show the effect you
// need an actual collision chain, so first go find keys that share a start slot.
void demo_tombstones() {
    std::cout << "Demo 4: erase leaves tombstones (the honest downside)\n";
    constexpr std::size_t kCap = 16;

    // Brute-force four keys whose H1 lands on the same slot -- a real chain.
    std::vector<std::string> chain;
    const std::size_t target_slot = 5;
    for (int i = 0; chain.size() < 4 && i < 20000; ++i) {
        std::string k = "k" + std::to_string(i);
        if (((fnv1a(k) >> 7) & (kCap - 1)) == target_slot) chain.push_back(k);
    }
    std::cout << "  four keys colliding on slot " << target_slot << ": ";
    for (const auto& k : chain) std::cout << k << ' ';
    std::cout << '\n';

    FlatHashMap m(kCap);
    for (const auto& k : chain) m.insert(k, 1);
    m.find(chain.back());
    const std::size_t before = m.last_probe_count();

    // Erase the three keys AHEAD of chain.back() in the probe order.
    for (std::size_t i = 0; i + 1 < chain.size(); ++i) m.erase(chain[i]);
    m.find(chain.back());
    const std::size_t after = m.last_probe_count();

    std::cout << "  probes to find " << chain.back() << " with 4 live keys: "
              << before << '\n';
    std::cout << "  probes to find " << chain.back()
              << " after erasing the 3 ahead of it: " << after
              << "  (size=" << m.size() << ")\n";
    std::cout << "  The table now holds ONE element and still pays " << after
              << " probes.\n"
                 "  A tombstone cannot end a probe -- doing so would cut the\n"
                 "  chain of every key that collided past it -- so deleted slots\n"
                 "  keep costing you until a rehash sweeps them. A delete-heavy\n"
                 "  workload degrades an open-addressed table in a way chaining\n"
                 "  simply does not. Name this before the interviewer does.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 22b: Flat Hash Maps -- Why unordered_map Is the Wrong Default\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "the standard clauses that force unordered_map to be node-based",
        "open addressing: elements inline in one flat array",
        "SwissTable control bytes: H1 picks the slot, H2 is the tag",
        "allocation count per insert: node-based vs flat",
        "reference stability as the price of flatness",
        "tombstones, hash quality, and when the std map is still right"
    });
    curriculum::demo_reference_stability();
    std::cout << '\n';
    curriculum::demo_allocation_count();
    std::cout << '\n';
    curriculum::demo_h1_h2_and_probing();
    std::cout << '\n';
    curriculum::demo_tombstones();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. unordered_map is node-based because the STANDARD requires pointer/\n"
        "     reference stability and a bucket interface -- not because vendors\n"
        "     wrote it badly. It cannot be fixed without breaking ABI.\n"
        "  2. That costs one heap allocation per insert and at least one pointer\n"
        "     chase per lookup. The allocator is your p99.9 tail.\n"
        "  3. Open addressing stores elements inline: one flat array, probe\n"
        "     forward on collision, usually one cache line per lookup.\n"
        "  4. SwissTable splits the hash: H1 picks the slot, H2 is a 7-bit tag in\n"
        "     a separate control-byte array you scan 16-at-a-time with SIMD, so a\n"
        "     failing probe never touches the key.\n"
        "  5. Name the real ones: absl::flat_hash_map, boost::unordered_flat_map,\n"
        "     folly::F14ValueMap, ankerl::unordered_dense. Rust's HashMap is a\n"
        "     SwissTable port (hashbrown) and is the cleanest comparison point.\n"
        "  6. The price: no reference stability, sensitivity to a weak hash, and\n"
        "     tombstones after erase. Say these yourself -- volunteering the\n"
        "     downside is what separates measured from evangelical.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Matt Kulukundis, CppCon 2017 — "Designing a Fast, Efficient, Cache-friendly
//   Hash Table, Step by Step": the SwissTable talk; control bytes and SIMD
//   probing explained from first principles.
//   https://www.youtube.com/watch?v=ncHmEUmJZf4
// - Abseil — "Swiss Tables Design Notes": H1/H2, the 7/8 load factor, tombstones,
//   and when to pick node_hash_map over flat_hash_map.
//   https://abseil.io/about/design/swisstables
// - Boost.Unordered — open-addressing containers (boost::unordered_flat_map),
//   including the rationale for why the std::unordered_map spec precludes them.
//   https://www.boost.org/doc/libs/release/libs/unordered/
// - folly F14 — Meta's hash table family; the F14 design note covers 14-way
//   probing and the value/vector/node storage variants.
//   https://engineering.fb.com/2019/04/25/developer-tools/f14/
// - cppreference — std::unordered_map: read the "Iterator invalidation" and
//   "Bucket interface" sections; those are the clauses that mandate chaining.
//   https://en.cppreference.com/w/cpp/container/unordered_map
// =============================================================================

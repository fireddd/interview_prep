"""
Exercise -- Day 57: Map-Reduce Pattern
=======================================

Map-Reduce splits parallel work into two phases:
  MAP   -- apply a function to each data chunk, emitting (key, value) pairs.
  REDUCE -- group by key, then merge all values that share a key.

QUIZ SECTION
------------
Q1: In parallel word-count with Pool.map(), what does each worker receive?
    A) The entire text and a line range  B) A chunk of the original text
    C) A pre-built word-count dict       D) A list of unique words

Q2: What happens when you split text at arbitrary character indices?
    A) Chunks get different encodings     B) Words at boundaries are cut in half
    C) The OS rejects unequal chunks      D) The GIL blocks concurrent reads

Q3: In the reduce phase of word-count, what operation merges results?
    A) Sum counts for each word           B) Keep only the maximum count
    C) Sort words and remove duplicates   D) Average counts across mappers

Q4: Which primitive best collects mapper outputs in the main process?
    A) multiprocessing.Lock               B) multiprocessing.Barrier
    C) Pool.map (return values)           D) multiprocessing.Condition

Q5: A generic MapReduce framework requires which two callables from the user?
    A) Serializer and deserializer        B) Map function and reduce function
    C) Hash function and comparator       D) Filter function and sort function

QUIZ ANSWERS
------------
Q1: B -- Pool.map sends one chunk per worker call.
Q2: B -- A word straddling the split point gets counted partially in both chunks.
Q3: A -- Partial Counter dicts are merged by summing per-word counts.
Q4: C -- Pool.map returns each result to the caller automatically.
Q5: B -- The caller supplies a mapper and a reducer.
"""

import multiprocessing
import collections
import functools
import string
import time

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISE 1 -- Parallel Word Count
# ---------------------------------------------------------------------------
# - Accept a large string of text and a worker count (default 4).
# - Split the text into roughly equal-sized chunks, one per worker.
# - Define a module-level mapper that counts words in one chunk
#   (strip punctuation, lowercase, return a collections.Counter).
# - Use multiprocessing.Pool.map to run the mapper across chunks.
# - Merge (reduce) all partial Counters into one final Counter.
# - Return the merged Counter.

def exercise_1_parallel_word_count(text, num_workers=4):
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 2 -- Chunk Splitting on Word Boundaries
# ---------------------------------------------------------------------------
# - Accept text and n_chunks (default 4).
# - Compute tentative split indices at len(text) // n_chunks intervals.
# - For each tentative index, walk forward until you reach whitespace
#   so no word is sliced in two.
# - Return a list of n_chunks strings whose concatenation equals the
#   original text exactly (no lost or duplicated characters).
# - Handle edge cases: empty text -> n_chunks empty strings;
#   n_chunks == 1 -> the whole text in a single-element list.

def exercise_2_chunk_split_word_boundary(text, n_chunks=4):
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Generic MapReduce Framework
# ---------------------------------------------------------------------------
# - Accept input_data (list), map_fn, reduce_fn, num_workers.
# - map_fn(item) returns a list of (key, value) pairs.
# - reduce_fn(a, b) merges two values for the same key.
# - Run map_fn over input_data in parallel using Pool.map.
# - Group all emitted pairs by key (shuffle phase).
# - Fold each key's value list with functools.reduce(reduce_fn, ...).
# - Return a dict {key: reduced_value}.

def exercise_3_generic_mapreduce(input_data, map_fn, reduce_fn, num_workers=4):
    pass  # TODO


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

_PUNCT = str.maketrans("", "", string.punctuation)

def _count_words(chunk):
    """Mapper: return a Counter of cleaned, lowercased words."""
    counter = collections.Counter()
    for word in chunk.split():
        cleaned = word.translate(_PUNCT).lower()
        if cleaned:
            counter[cleaned] += 1
    return counter

def _split_naive(text, n):
    """Split text into n roughly equal parts (may cut words)."""
    size = max(1, len(text) // n)
    chunks = []
    for i in range(n):
        start = i * size
        end = len(text) if i == n - 1 else (i + 1) * size
        chunks.append(text[start:end])
    return chunks

def _split_safe(text, n):
    """Split text into n parts on whitespace boundaries."""
    if not text:
        return [""] * n
    if n <= 1:
        return [text]
    chunk_size = len(text) // n
    parts, start = [], 0
    for _ in range(n - 1):
        end = start + chunk_size
        while end < len(text) and not text[end].isspace():
            end += 1
        parts.append(text[start:end])
        start = end
    parts.append(text[start:])
    return parts

def _apply_map(args):
    """Unpack (fn, item) and call fn(item) -- needed for pickling."""
    fn, item = args
    return fn(item)

def _char_mapper(text):
    """Emit (lowercase_char, 1) for every alphabetic character."""
    return [(ch.lower(), 1) for ch in text if ch.isalpha()]

def _wc_mapper(text):
    """Emit (word, 1) for every cleaned word in text."""
    tbl = str.maketrans("", "", string.punctuation)
    return [(w.translate(tbl).lower(), 1) for w in text.split() if w.translate(tbl)]

# --- Solution 1 -------------------------------------------------------
def solution_1():
    """Parallel word count with multiprocessing.Pool."""
    sample = (
        "the quick brown fox jumps over the lazy dog. "
        "The quick brown fox jumps over the lazy dog! "
        "A fox is quick and a dog is lazy. "
        "Brown dogs and brown foxes are everywhere. "
        "The dog chased the fox across the field. "
    ) * 200
    num_workers = 4
    chunks = _split_naive(sample, num_workers)
    with multiprocessing.Pool(num_workers) as pool:
        partials = pool.map(_count_words, chunks)
    # Reduce step: merge all partial Counters
    total = collections.Counter()
    for partial in partials:
        total.update(partial)
    print("=== Solution 1: Parallel Word Count ===")
    print(f"  Text length : {len(sample)} chars")
    print(f"  Workers     : {num_workers}")
    print(f"  Unique words: {len(total)}")
    for word, count in total.most_common(8):
        print(f"    {word:15s} {count}")
    print()
    return total

# --- Solution 2 -------------------------------------------------------
def solution_2():
    """Chunk splitting that never cuts a word."""
    sample = "the quick brown fox jumps over the lazy dog near the river bank"
    chunks = _split_safe(sample, 4)
    print("=== Solution 2: Word-Boundary Splitting ===")
    print(f"  Original: {sample!r}")
    for i, chunk in enumerate(chunks):
        print(f"    chunk {i}: {chunk!r}")
    reassembled = "".join(chunks)
    assert reassembled == sample, "Reassembly mismatch!"
    print(f"  Reassembly OK: {reassembled == sample}")
    # Edge cases
    assert _split_safe("", 3) == ["", "", ""]
    assert _split_safe("hello world", 1) == ["hello world"]
    print("  Edge cases passed (empty text, single chunk)")
    print()
    return chunks

# --- Solution 3 -------------------------------------------------------
def solution_3():
    """Generic MapReduce with character-frequency and word-count demos."""
    def mapreduce(data, map_fn, reduce_fn, num_workers=4):
        work = [(map_fn, item) for item in data]
        with multiprocessing.Pool(num_workers) as pool:
            mapped = pool.map(_apply_map, work)
        grouped = collections.defaultdict(list)
        for pairs in mapped:
            for key, value in pairs:
                grouped[key].append(value)
        return {k: functools.reduce(reduce_fn, vs) for k, vs in grouped.items()}

    paragraphs = [
        "MapReduce is a programming model for processing large data sets.",
        "The map function processes input and produces intermediate pairs.",
        "The reduce function merges values associated with the same key.",
        "Google popularized MapReduce for web-scale data processing.",
        "Python multiprocessing makes it easy to parallelize map tasks.",
    ]
    # Demo 1: character frequency
    freq = mapreduce(paragraphs, _char_mapper, lambda a, b: a + b, 2)
    print("=== Solution 3: Generic MapReduce ===")
    print("  -- character frequency --")
    for ch, count in sorted(freq.items()):
        print(f"    '{ch}': {count:3d}  {'#' * min(count, 30)}")
    # Demo 2: word count through the same framework
    wc = mapreduce(paragraphs, _wc_mapper, lambda a, b: a + b, 2)
    print("  -- word counts (top 8) --")
    for word, count in sorted(wc.items(), key=lambda x: -x[1])[:8]:
        print(f"    {word:18s} {count}")
    print()
    return freq

# ===================================================================
if __name__ == "__main__":
    multiprocessing.freeze_support()
    print("Day 40 -- Map-Reduce Pattern\n")
    t0 = time.perf_counter()
    solution_1()
    solution_2()
    solution_3()
    print(f"All solutions completed in {time.perf_counter() - t0:.3f}s")

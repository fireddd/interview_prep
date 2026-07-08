"""Day 57: Map-Reduce Pattern

The map-reduce paradigm is a powerful model for parallel data processing
that breaks work into two phases:

1. MAP PHASE: Apply a function to each chunk of input data independently.
   Each mapper processes its chunk in isolation, producing intermediate
   key-value pairs. Mappers run in parallel across multiple processes.

2. REDUCE PHASE: Aggregate the intermediate results from all mappers into
   a single final result (e.g., summing partial word counts).

Why map-reduce works well for concurrency:
- The map phase is embarrassingly parallel -- no shared state, no locks.
- The reduce phase is typically much cheaper than the map phase.
- Fault tolerance: if one mapper fails, only its chunk needs re-processing.

Chunk splitting strategy:
- Data is divided into roughly equal chunks, one per worker process.
- For text, we split on line boundaries to avoid cutting words in half.
- Chunk count usually matches CPU cores; too few underutilize cores,
  too many add scheduling overhead.

Demos: sequential word count, parallel word count, generic map-reduce.

    INTERVIEW: "Explain the MapReduce pattern and why it suits parallelism." -->
    MapReduce splits work into two phases: MAP applies a function to each
    data chunk independently (embarrassingly parallel -- no shared state),
    producing intermediate key-value pairs.  REDUCE aggregates those pairs
    into a final result (e.g., summing word counts).  It suits parallelism
    because mappers never communicate with each other; you only need one
    synchronization point (the shuffle/reduce barrier).  Fault tolerance
    is simple -- if a mapper fails, re-run just its chunk.

    INTERVIEW: "How do you choose the number of chunks in MapReduce?" -->
    Typically match the number of CPU cores so each worker stays busy.
    Too few chunks underutilize cores; too many add scheduling and IPC
    overhead.  For text data, split on line boundaries to avoid cutting
    words.  If task durations vary, use slightly more chunks than cores
    (e.g., 2-4x) so fast-finishing workers can steal the next chunk.
"""

import multiprocessing
import time
import string
import os
from collections import Counter
from functools import reduce
from typing import Any, Callable, Dict, List


# ---------------------------------------------------------------------------
# Sample text generation
# ---------------------------------------------------------------------------

def _generate_sample_text(num_paragraphs: int = 200) -> str:
    """Generate a large block of repetitive text for demonstration."""
    base = [
        "The quick brown fox jumps over the lazy dog. "
        "Concurrency allows multiple tasks to make progress simultaneously. "
        "Python provides several tools for parallel execution including "
        "multiprocessing threading and asyncio frameworks.",

        "Map reduce is a programming model for processing large data sets "
        "with a parallel distributed algorithm. The model is inspired by "
        "the map and reduce functions commonly used in functional programming.",

        "Word frequency analysis is a classic application of map reduce. "
        "Each mapper counts words in its own chunk of text independently. "
        "The reducer then merges all partial counts into a final result.",

        "Parallel computing divides a large problem into smaller sub problems "
        "that can be solved concurrently. Effective parallelism requires "
        "minimizing communication overhead and balancing the workload.",

        "Data pipelines often use map reduce for extract transform load tasks. "
        "Log analysis search indexing and machine learning preprocessing "
        "are common real world applications of this paradigm.",
    ]
    return "\n\n".join(base[i % len(base)] for i in range(num_paragraphs))


# ---------------------------------------------------------------------------
# Text chunking utilities
# ---------------------------------------------------------------------------

def split_into_chunks(text: str, num_chunks: int) -> List[str]:
    """Split text into roughly equal chunks along line boundaries.

    Round-robin distribution keeps chunk sizes balanced even when
    line lengths vary, and never cuts a word in half.
    """
    lines = text.split("\n")
    chunks: List[List[str]] = [[] for _ in range(num_chunks)]
    for idx, line in enumerate(lines):
        chunks[idx % num_chunks].append(line)
    return ["\n".join(chunk) for chunk in chunks]


# ---------------------------------------------------------------------------
# Map and reduce functions for word counting
# ---------------------------------------------------------------------------

def _normalize_word(word: str) -> str:
    """Lowercase a word and strip surrounding punctuation."""
    return word.lower().strip(string.punctuation)


def map_word_count(text_chunk: str) -> Dict[str, int]:
    """MAP: count word frequencies in a single text chunk."""
    counter: Dict[str, int] = {}
    for word in text_chunk.split():
        cleaned = _normalize_word(word)
        if cleaned:
            counter[cleaned] = counter.get(cleaned, 0) + 1
    return counter


def reduce_word_counts(counts_list: List[Dict[str, int]]) -> Dict[str, int]:
    """REDUCE: merge multiple partial word-count dictionaries."""
    merged: Dict[str, int] = {}
    for partial in counts_list:
        for word, count in partial.items():
            merged[word] = merged.get(word, 0) + count
    return merged


# ---------------------------------------------------------------------------
# Demo 1: Sequential word count
# ---------------------------------------------------------------------------

def demo_word_count_sequential() -> None:
    """Single-process word count -- baseline for parallel comparison."""
    print("=" * 65)
    print("DEMO 1: Sequential Word Count")
    print("=" * 65)

    text = _generate_sample_text(num_paragraphs=500)
    total_words = len(text.split())
    print(f"Text size        : {len(text):,} chars, ~{total_words:,} words")

    start = time.perf_counter()
    result = map_word_count(text)
    elapsed = time.perf_counter() - start

    top_10 = sorted(result.items(), key=lambda kv: kv[1], reverse=True)[:10]
    print(f"Unique words     : {len(result):,}")
    print(f"Time elapsed     : {elapsed:.4f} s")
    print("Top 10 words     :")
    for rank, (word, count) in enumerate(top_10, 1):
        print(f"  {rank:>2}. {word:<18s} {count:>6,}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Parallel word count with multiprocessing.Pool
# ---------------------------------------------------------------------------

def demo_word_count_parallel() -> None:
    """Parallel word counting: split -> map (pool) -> reduce -> verify.

    Compares timing against the sequential baseline to show potential
    speedup from distributing the map phase across worker processes.
    """
    print("=" * 65)
    print("DEMO 2: Parallel Word Count (multiprocessing.Pool)")
    print("=" * 65)

    num_workers = min(multiprocessing.cpu_count(), 8)
    text = _generate_sample_text(num_paragraphs=500)
    total_words = len(text.split())
    print(f"Text size        : {len(text):,} chars, ~{total_words:,} words")
    print(f"Worker processes : {num_workers}")

    # Sequential baseline
    seq_start = time.perf_counter()
    seq_result = map_word_count(text)
    seq_elapsed = time.perf_counter() - seq_start

    # Parallel map-reduce
    par_start = time.perf_counter()
    chunks = split_into_chunks(text, num_workers)
    chunk_sizes = [len(c.split()) for c in chunks]
    print(f"Chunk word counts: {chunk_sizes}")

    with multiprocessing.Pool(processes=num_workers) as pool:
        partial_counts = pool.map(map_word_count, chunks)

    final_counts = reduce_word_counts(partial_counts)
    par_elapsed = time.perf_counter() - par_start

    # Verify correctness
    assert final_counts == seq_result, "Parallel result differs from sequential!"

    top_10 = sorted(final_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    print(f"\nSequential time  : {seq_elapsed:.4f} s")
    print(f"Parallel time    : {par_elapsed:.4f} s")
    if par_elapsed > 0:
        print(f"Speedup          : {seq_elapsed / par_elapsed:.2f}x")
    print(f"Results match    : True")
    print(f"Unique words     : {len(final_counts):,}")
    print("Top 10 words     :")
    for rank, (word, count) in enumerate(top_10, 1):
        print(f"  {rank:>2}. {word:<18s} {count:>6,}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Generic Map-Reduce framework
# ---------------------------------------------------------------------------

def generic_map_reduce(
    data_chunks: List[Any],
    map_fn: Callable[[Any], Any],
    reduce_fn: Callable[[Any, Any], Any],
    initial: Any = None,
    num_workers: int = None,
) -> Any:
    """Reusable map-reduce executor backed by multiprocessing.Pool.

    Args:
        data_chunks: Pre-split input data, one element per mapper.
        map_fn:      Function applied to each chunk (must be picklable).
        reduce_fn:   Binary function (acc, partial) -> acc for folding.
        initial:     Starting accumulator value (None uses first result).
        num_workers:  Pool size; defaults to min(cpu_count, len(chunks)).
    """
    if num_workers is None:
        num_workers = min(multiprocessing.cpu_count(), len(data_chunks))

    with multiprocessing.Pool(processes=num_workers) as pool:
        mapped_results = pool.map(map_fn, data_chunks)

    if initial is not None:
        return reduce(reduce_fn, mapped_results, initial)
    return reduce(reduce_fn, mapped_results)


def _map_char_frequency(text_chunk: str) -> Counter:
    """Count alphabetic character frequencies in a text chunk."""
    counter = Counter()
    for ch in text_chunk.lower():
        if ch.isalpha():
            counter[ch] += 1
    return counter


def _reduce_counters(acc: Counter, partial: Counter) -> Counter:
    """Merge two Counter objects by summing counts."""
    return acc + partial


def _map_line_stats(text_chunk: str) -> Dict[str, Any]:
    """Compute per-chunk stats: line count, word count, char count."""
    lines = text_chunk.split("\n")
    return {
        "lines": len(lines),
        "words": len(text_chunk.split()),
        "chars": len(text_chunk),
        "longest_line": max((len(ln) for ln in lines), default=0),
    }


def _reduce_line_stats(acc: Dict[str, Any], part: Dict[str, Any]) -> Dict[str, Any]:
    """Merge two line-stats dictionaries."""
    return {
        "lines": acc["lines"] + part["lines"],
        "words": acc["words"] + part["words"],
        "chars": acc["chars"] + part["chars"],
        "longest_line": max(acc["longest_line"], part["longest_line"]),
    }


def demo_generic_map_reduce() -> None:
    """Demonstrate the generic framework with two use cases.

    A) Character frequency analysis -- map counts letters, reduce sums.
    B) Text statistics -- map computes per-chunk stats, reduce aggregates.
    """
    print("=" * 65)
    print("DEMO 3: Generic Map-Reduce Framework")
    print("=" * 65)

    text = _generate_sample_text(num_paragraphs=300)
    num_workers = min(multiprocessing.cpu_count(), 4)
    chunks = split_into_chunks(text, num_workers)

    # Use case A: character frequency
    print("\n--- Use Case A: Character Frequency Analysis ---")
    start = time.perf_counter()
    char_freq = generic_map_reduce(
        data_chunks=chunks,
        map_fn=_map_char_frequency,
        reduce_fn=_reduce_counters,
        initial=Counter(),
        num_workers=num_workers,
    )
    elapsed_a = time.perf_counter() - start

    top_chars = char_freq.most_common(10)
    total_chars = sum(char_freq.values())
    print(f"Total alpha chars : {total_chars:,}")
    print(f"Distinct letters  : {len(char_freq)}")
    print(f"Time elapsed      : {elapsed_a:.4f} s")
    print("Top 10 letters    :")
    for rank, (ch, cnt) in enumerate(top_chars, 1):
        pct = 100.0 * cnt / total_chars if total_chars else 0
        print(f"  {rank:>2}. '{ch}'  {cnt:>8,}  ({pct:5.2f}%)")

    # Use case B: text statistics
    print("\n--- Use Case B: Text Statistics ---")
    start = time.perf_counter()
    stats = generic_map_reduce(
        data_chunks=chunks,
        map_fn=_map_line_stats,
        reduce_fn=_reduce_line_stats,
        initial={"lines": 0, "words": 0, "chars": 0, "longest_line": 0},
        num_workers=num_workers,
    )
    elapsed_b = time.perf_counter() - start

    print(f"Total lines       : {stats['lines']:,}")
    print(f"Total words       : {stats['words']:,}")
    print(f"Total characters  : {stats['chars']:,}")
    print(f"Longest line      : {stats['longest_line']:,} chars")
    print(f"Time elapsed      : {elapsed_b:.4f} s")

    # Verify against sequential computation
    seq_chars = Counter()
    for ch in text.lower():
        if ch.isalpha():
            seq_chars[ch] += 1
    assert char_freq == seq_chars, "Character frequency mismatch!"
    assert stats["words"] == len(text.split()), "Word count mismatch!"
    print("\nAll assertions passed -- parallel results match sequential.")
    print()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(f"PID: {os.getpid()}")
    print(f"CPU cores available: {multiprocessing.cpu_count()}")
    print()

    demo_word_count_sequential()
    demo_word_count_parallel()
    demo_generic_map_reduce()

    print("All demos completed successfully.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Dean & Ghemawat — "MapReduce" -- the original OSDI'04 paper
#   https://research.google.com/archive/mapreduce-osdi04.pdf
# - Python docs: Pool.map — the map phase distributed across worker processes
#   https://docs.python.org/3/library/multiprocessing.html#multiprocessing.pool.Pool.map
# - Python docs: functools.reduce — the reduce/aggregate phase over
#   intermediate results
#   https://docs.python.org/3/library/functools.html#functools.reduce
# =============================================================================

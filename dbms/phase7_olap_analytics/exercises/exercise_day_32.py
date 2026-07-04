"""
Exercise — Day 32: Hive Metastore — partition paths and partition pruning

Asked (in various forms) at: Uber, Airbnb, Meta, Cloudera-lineage teams.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the metastore's superpower:
  1. partition_path(base, partition_keys, values) -> the Hive key=value dir path.
  2. prune_partitions(partitions, partition_keys, filters) -> the partition keys
     whose values satisfy equality filters on PARTITION columns (non-partition
     filters are ignored — they'd be applied while scanning files).
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does the Hive metastore store, and why does decoupling it from the
    engine matter?
Q2. How does partition pruning turn a WHERE into less I/O?
Q3. What breaks if you partition on a high-cardinality column like user_id?
Q4. Schema-on-read vs schema-on-write — where does a mismatch surface?
Q5. Managed vs external table — what does DROP do to the data?

--- ANSWERS ---
A1. Table schema, storage location, file format/SerDe, and PARTITIONS. Decoupling
    lets Trino, Spark, Presto, and Hive share one catalog of "what tables exist
    and where their files are."
A2. A filter on a partition column selects only the matching key=value directories
    to read; the rest are pruned (never opened).
A3. Millions of tiny partitions/dirs — the metastore chokes listing them and you
    get the small-files problem. Partition on low-cardinality cols (date, region).
A4. Schema-on-write rejects a bad row at INSERT; schema-on-read applies the schema
    at SELECT, so a mismatch is a read-time surprise.
A5. DROP on a managed table deletes the data files too; DROP on an external table
    only removes the catalog entry — files survive (the shared-lake default).

=============================================================================
YOUR TASK
=============================================================================
1. partition_path(base, partition_keys, values): "base/k1=v1/k2=v2" in key order
   (strip a trailing slash from base).
2. prune_partitions(partitions, partition_keys, filters): partitions is a list of
   value-tuples (in partition_keys order). Return the tuples matching all filters
   that name a PARTITION key; ignore filters on non-partition columns.
"""

from __future__ import annotations


def partition_path(base: str, partition_keys: list, values: dict) -> str:
    # TODO(you)
    raise NotImplementedError


def prune_partitions(partitions: list, partition_keys: list,
                     filters: dict) -> list:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_partition_path(base, partition_keys, values):
    subdir = "/".join(f"{k}={values[k]}" for k in partition_keys)
    return f"{base.rstrip('/')}/{subdir}"


def _ref_prune_partitions(partitions, partition_keys, filters):
    part_filters = {k: v for k, v in filters.items() if k in partition_keys}
    out = []
    for key in partitions:
        kv = dict(zip(partition_keys, key))
        if all(kv[k] == v for k, v in part_filters.items()):
            out.append(key)
    return out


# =============================================================================
# TESTS
# =============================================================================

def _run(path_fn, prune_fn) -> None:
    assert path_fn("s3://lake/sales", ["dt", "region"],
                   {"dt": "2026-01-01", "region": "US"}) == \
        "s3://lake/sales/dt=2026-01-01/region=US"
    assert path_fn("s3://lake/sales/", ["dt"], {"dt": "2026-01-01"}) == \
        "s3://lake/sales/dt=2026-01-01"                 # trailing slash stripped

    keys = ["dt", "region"]
    parts = [("2026-01-01", "US"), ("2026-01-01", "EU"),
             ("2026-01-02", "US"), ("2026-01-02", "EU")]
    # Both partition keys -> exactly one partition.
    assert prune_fn(parts, keys, {"dt": "2026-01-02", "region": "US"}) == \
        [("2026-01-02", "US")]
    # One partition key -> all regions for that date.
    assert prune_fn(parts, keys, {"dt": "2026-01-01"}) == \
        [("2026-01-01", "US"), ("2026-01-01", "EU")]
    # Non-partition filter ignored -> full scan (all partitions returned).
    assert prune_fn(parts, keys, {"amount": 10}) == parts


def tests() -> None:
    _run(_ref_partition_path, _ref_prune_partitions)
    try:
        _run(partition_path, prune_partitions)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")

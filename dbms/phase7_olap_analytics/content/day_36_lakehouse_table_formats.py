"""
=============================================================================
Day 36 — Lakehouse & Table Formats: Iceberg, Delta, Hudi — ACID on a Data Lake
=============================================================================

Probed at: Netflix (built Iceberg), Databricks (built Delta), Uber (built Hudi),
and every modern data-platform loop. This is the capstone concept of the phase:
it takes the cheap object storage of a data LAKE and bolts on the guarantees of a
data WAREHOUSE — ACID, snapshot isolation, time travel, safe schema evolution —
via a METADATA LAYER over the Parquet files. That combination is the "lakehouse."

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No S3, no Spark. We model the
core mechanism all three formats share:
  1. A table = a LOG OF SNAPSHOTS; each snapshot names the set of data files that
     make up the table at that version. A COMMIT atomically appends a snapshot.
  2. SNAPSHOT ISOLATION: readers pin a snapshot; a concurrent writer's in-flight
     files are invisible until its commit lands.
  3. OPTIMISTIC CONCURRENCY: two writers race; the one whose base snapshot moved
     must retry — that's how you get ACID with no lock on object storage.
  4. TIME TRAVEL and SCHEMA EVOLUTION BY COLUMN ID.

-----------------------------------------------------------------------------
THE PROBLEM WITH HIVE-STYLE PARTITIONING (Day 32 recap)
-----------------------------------------------------------------------------
A Hive table IS a set of directories; "the table" is "whatever files are in those
dirs right now". That has ugly gaps:
  - NO ATOMICITY: a job writing 100 files that dies at file 60 leaves the table
    half-updated; readers see a torn write.
  - NO ISOLATION: a reader listing the dir mid-write sees partial data.
  - SLOW METADATA: listing millions of partitions/files on S3 is painfully slow.
  - UNSAFE SCHEMA CHANGES: rename a column and old files silently mismatch.
  - NO TIME TRAVEL, no rollback, no reliable deletes/upserts.

-----------------------------------------------------------------------------
THE FIX: a metadata layer that tracks FILES, not directories
-----------------------------------------------------------------------------
Instead of "the table = the directory", the table = a METADATA POINTER to a
SNAPSHOT that explicitly lists the data files (plus per-file stats for pruning).
Writing = create new data files, then ATOMICALLY swap the pointer to a new
snapshot that includes them. Because the swap is a single atomic operation:
  - a failed write leaves the OLD snapshot intact (atomicity),
  - readers on the old snapshot never see in-flight files (isolation),
  - you can point at ANY past snapshot (time travel / rollback),
  - schema is versioned in the metadata (safe evolution).

-----------------------------------------------------------------------------
THE THREE FORMATS (know who made each and its angle)
-----------------------------------------------------------------------------
  ICEBERG (Netflix, now Apache): engine-agnostic (Spark/Trino/Flink/Snowflake all
      read it), HIDDEN PARTITIONING (partition transforms live in metadata, so
      queries don't need a partition predicate and you can EVOLVE partitioning),
      manifest-file metadata tree for fast pruning. The current momentum leader.
  DELTA LAKE (Databricks, now Linux Foundation): a transaction log (`_delta_log/`)
      of JSON commit actions + Parquet checkpoints; tightest Spark/Databricks
      integration; MERGE/upsert, time travel, OPTIMIZE/Z-ORDER clustering.
  HUDI (Uber, Apache): built for UPSERTS and INCREMENTAL pulls (CDC into the
      lake). Two table types: COPY-ON-WRITE (rewrite files on update — read-fast)
      vs MERGE-ON-READ (write deltas, merge at read — write-fast). Record-level
      indexes for fast upserts.

-----------------------------------------------------------------------------
THE FORMATS SIDE BY SIDE (accurate, non-partisan — all three converge)
-----------------------------------------------------------------------------
  Aspect      | Delta Lake   | Apache Iceberg   | Apache Hudi
  ------------+--------------+------------------+--------------
  Metadata    | JSON txn log | metadata tree    | timeline of
  approach    | + Parquet    | of manifest      | commits +
              | checkpoints  | list files       | file groups
  Concurrency | optimistic   | optimistic       | optimistic;
  control     | (log commit) | (swap ptr)       | MVCC + locks
  Schema      | add/rename/  | safe, by         | add/evolve;
  evolution   | drop cols    | column ID        | supported
  Best-fit    | Spark-heavy, | engine-agnostic, | upserts, CDC,
  workload    | batch+stream | large tables     | incremental
  Primary     | Databricks   | Netflix          | Uber
  sponsor     | (now LF)     | (now Apache)     | (now Apache)

  (LF = Linux Foundation. All three now offer ACID, time travel, and schema
  evolution; the ANGLE each historically optimized for is what differs, and
  the feature gaps between them keep narrowing release over release.)

-----------------------------------------------------------------------------
COPY-ON-WRITE vs MERGE-ON-READ (the Hudi/Iceberg update tradeoff)
-----------------------------------------------------------------------------
  COPY-ON-WRITE: an update REWRITES the affected data files. Reads are fast (no
      merge), writes are expensive. Good for read-heavy tables.
  MERGE-ON-READ: an update writes a small DELETE/delta file; reads MERGE base +
      deltas on the fly (and a background compaction folds them in). Writes are
      cheap/low-latency, reads pay a merge cost until compaction. Good for
      write/CDC-heavy tables.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# The table format: a log of snapshots, each listing its data files.
# =============================================================================

@dataclass
class Snapshot:
    snapshot_id: int
    data_files: frozenset      # the exact set of files that ARE the table here
    schema_version: int
    parent_id: int | None


class TableFormat:
    """An Iceberg/Delta/Hudi-style table: metadata is a LOG of snapshots. The
    'current' pointer names the live snapshot. Commits append atomically with
    OPTIMISTIC concurrency (commit fails if the base snapshot has moved)."""

    def __init__(self):
        self._snapshots: list[Snapshot] = [
            Snapshot(0, frozenset(), schema_version=0, parent_id=None)
        ]
        self._current_id = 0
        self._schemas = {0: {0: "id", 1: "amount"}}   # schema_version -> {col_id: name}
        self._next_schema_version = 1

    # -- reads ---------------------------------------------------------------

    def current_snapshot(self) -> Snapshot:
        return self._snapshots[self._current_id]

    def files_at(self, snapshot_id: int) -> frozenset:
        """TIME TRAVEL: the files that made up the table at ANY past snapshot."""
        return self._snapshots[snapshot_id].data_files

    # -- writes (optimistic concurrency) ------------------------------------

    def commit_append(self, base_snapshot_id: int,
                      new_files: set) -> int:
        """Append new data files as a new snapshot, IF the table is still at the
        base the writer read. If someone else committed first, the base moved and
        this commit is REJECTED — the writer must re-read and retry. That check is
        exactly how ACID is achieved on storage with no locks."""
        if base_snapshot_id != self._current_id:
            raise ConflictError(
                f"commit conflict: base={base_snapshot_id} but current="
                f"{self._current_id}; re-read and retry")
        base = self._snapshots[base_snapshot_id]
        new_id = len(self._snapshots)
        snap = Snapshot(new_id, base.data_files | frozenset(new_files),
                        base.schema_version, parent_id=base_snapshot_id)
        self._snapshots.append(snap)
        self._current_id = new_id          # the ATOMIC pointer swap
        return new_id

    def rollback_to(self, snapshot_id: int) -> None:
        """Roll the live pointer back to an earlier snapshot (undo a bad write)."""
        self._current_id = snapshot_id

    # -- schema evolution by COLUMN ID --------------------------------------

    def evolve_schema_rename(self, col_id: int, new_name: str) -> int:
        """Rename a column by its stable COLUMN ID. Old data files reference the
        ID, not the name, so the rename can't silently mismatch data (the Hive
        failure mode). Returns the new schema version."""
        base = dict(self._schemas[self.current_snapshot().schema_version])
        base[col_id] = new_name
        v = self._next_schema_version
        self._schemas[v] = base
        self._next_schema_version += 1
        # bump the current snapshot's schema pointer (new snapshot in reality)
        cur = self.current_snapshot()
        self._snapshots[cur.snapshot_id] = Snapshot(
            cur.snapshot_id, cur.data_files, v, cur.parent_id)
        return v

    def schema(self, schema_version: int) -> dict:
        return self._schemas[schema_version]


class ConflictError(Exception):
    """Raised when an optimistic commit loses the race."""


# =============================================================================
# Copy-on-write vs merge-on-read: two ways to apply an update.
# =============================================================================

def copy_on_write_update(files: dict, file_id: str, updates: dict) -> dict:
    """Rewrite the whole file with updates applied. Read-fast, write-expensive."""
    new = dict(files)
    rewritten = dict(new[file_id])
    rewritten.update(updates)
    new[file_id] = rewritten          # a brand-new file replaces the old
    return new


def merge_on_read_update(base: dict, delta_log: list, file_id: str,
                         updates: dict) -> list:
    """Append a small DELTA instead of rewriting. Write-cheap; reads must merge."""
    return delta_log + [(file_id, updates)]


def read_merge_on_read(base: dict, delta_log: list, file_id: str) -> dict:
    """A read reconstructs the row: base file + all deltas applied in order."""
    row = dict(base[file_id])
    for fid, upd in delta_log:
        if fid == file_id:
            row.update(upd)
    return row


# --- Demos ------------------------------------------------------------------

def demo_atomic_commit_and_isolation() -> None:
    print("Demo 1: snapshot isolation — a reader doesn't see an in-flight writer")
    t = TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})            # table now has f1
    reader_pinned = t.current_snapshot().snapshot_id   # reader pins v1
    # A writer prepares f2 and commits a NEW snapshot v2.
    v2 = t.commit_append(v1, {"f2.parquet"})
    # The pinned reader still sees ONLY f1 (its snapshot is immutable).
    assert t.files_at(reader_pinned) == frozenset({"f1.parquet"})
    assert t.current_snapshot().data_files == frozenset({"f1.parquet", "f2.parquet"})
    print(f"  reader pinned to v{reader_pinned} sees {set(t.files_at(reader_pinned))}")
    print(f"  live table at v{v2} sees {set(t.current_snapshot().data_files)}")
    print("  [ok] the commit is an ATOMIC pointer swap — no torn reads")


def demo_optimistic_concurrency() -> None:
    print("\nDemo 2: optimistic concurrency — two writers race, one retries")
    t = TableFormat()
    base = t.current_snapshot().snapshot_id            # both writers read base=0
    # Writer A commits first and wins.
    a = t.commit_append(base, {"a.parquet"})
    print(f"  writer A committed -> v{a}")
    # Writer B tries to commit against the STALE base -> conflict.
    try:
        t.commit_append(base, {"b.parquet"})
        raise AssertionError("B should have conflicted")
    except ConflictError as e:
        print(f"  writer B (stale base) -> {e}")
    # B re-reads the new base and retries -> succeeds.
    b = t.commit_append(t.current_snapshot().snapshot_id, {"b.parquet"})
    assert t.current_snapshot().data_files == frozenset({"a.parquet", "b.parquet"})
    print(f"  writer B retried against v{a} -> v{b}; table has both files")
    print("  [ok] no locks on S3 — atomic pointer swap + retry gives serializable commits")


def demo_time_travel_and_rollback() -> None:
    print("\nDemo 3: time travel and rollback")
    t = TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})
    v2 = t.commit_append(v1, {"bad.parquet"})          # oops, a bad write
    print(f"  as of v{v1}: {set(t.files_at(v1))}")
    print(f"  as of v{v2}: {set(t.files_at(v2))}")
    assert "bad.parquet" in t.files_at(v2)
    # Roll the live table back to v1 — the bad write is undone (metadata only).
    t.rollback_to(v1)
    assert t.current_snapshot().data_files == frozenset({"f1.parquet"})
    print(f"  rollback_to(v{v1}) -> live table {set(t.current_snapshot().data_files)}")
    print("  [ok] query-as-of and rollback fall out of keeping every snapshot")


def demo_schema_evolution() -> None:
    print("\nDemo 4: safe schema evolution by COLUMN ID (not name)")
    t = TableFormat()
    t.commit_append(0, {"f1.parquet"})
    before = t.schema(t.current_snapshot().schema_version)
    print(f"  schema before: {before}")
    # Rename column id=1 from 'amount' to 'revenue'. Old files reference id=1, so
    # they still read correctly — no silent mismatch like Hive's name-based rename.
    v = t.evolve_schema_rename(col_id=1, new_name="revenue")
    after = t.schema(v)
    print(f"  schema after rename (col_id=1 -> 'revenue'): {after}")
    assert after[1] == "revenue" and after[0] == "id"
    print("  [ok] stable column IDs make rename/drop/reorder safe across old files")


def demo_cow_vs_mor() -> None:
    print("\nDemo 5: copy-on-write vs merge-on-read (Hudi's update tradeoff)")
    files = {"f1": {"id": 1, "amount": 10.0}}
    # COW: rewrite the file (read-fast).
    cow = copy_on_write_update(files, "f1", {"amount": 99.0})
    assert cow["f1"]["amount"] == 99.0 and files["f1"]["amount"] == 10.0
    print(f"  COW update -> rewrote file: {cow['f1']} (base untouched: {files['f1']})")
    # MOR: append a delta (write-fast), merge at read.
    delta = merge_on_read_update(files, [], "f1", {"amount": 99.0})
    merged = read_merge_on_read(files, delta, "f1")
    assert merged["amount"] == 99.0 and len(delta) == 1
    print(f"  MOR update -> wrote 1 delta; read merges base+delta -> {merged}")
    print("  [ok] COW = read-fast/write-heavy; MOR = write-fast/read-merges")


def main() -> None:
    demo_atomic_commit_and_isolation()
    demo_optimistic_concurrency()
    demo_time_travel_and_rollback()
    demo_schema_evolution()
    demo_cow_vs_mor()
    print("\nAll demos passed (in-process table-format model — not real Iceberg/Delta/Hudi).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL FORMATS DIFFER
# =============================================================================
# - Iceberg metadata is a TREE: a table metadata file points at a snapshot, which
#   points at MANIFEST LISTS -> MANIFESTS -> data files, each with column stats for
#   pruning. The atomic commit swaps the metadata file via the catalog (an atomic
#   rename / catalog CAS). Hidden partitioning stores partition transforms in
#   metadata, so queries prune without a partition predicate and partitioning can
#   EVOLVE without rewriting old data.
# - Delta uses a `_delta_log/` of ordered JSON commit actions (add/remove file)
#   with periodic Parquet checkpoints; the atomic unit is writing commit N.json.
#   MERGE, time travel (VERSION AS OF), and OPTIMIZE/Z-ORDER are first-class.
# - Hudi maintains a timeline of instants and record-level indexes for fast
#   UPSERTS; COPY_ON_WRITE vs MERGE_ON_READ is a table-type choice with async
#   compaction folding deltas into base files.
# - Our optimistic commit models the essential CAS; real conflict resolution is
#   finer-grained (serializable vs snapshot isolation, partition-level conflict
#   checks) so non-overlapping writers don't falsely conflict.
# - Deletes: real formats support positional/equality delete files and vacuum/
#   expire-snapshots to actually reclaim storage (old snapshots aren't free forever).
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A LAKEHOUSE puts WAREHOUSE guarantees (ACID, isolation, time travel, safe
#   schema evolution) on top of a cheap object-storage data LAKE, via a METADATA
#   LAYER over Parquet — fixing the Hive "table = a directory of files" model.
# - The core mechanism: the table is a LOG OF SNAPSHOTS, each explicitly listing
#   its data files (+ stats). A commit CREATES new files then ATOMICALLY swaps a
#   metadata pointer to a new snapshot. Atomicity, isolation, time travel, and
#   rollback all fall out of that one design.
# - ACID with no locks on S3 = OPTIMISTIC CONCURRENCY: a writer commits against the
#   base snapshot it read; if the base moved, the commit is rejected and it retries.
# - SCHEMA EVOLUTION is by stable COLUMN ID, not name — so rename/drop/reorder
#   can't silently corrupt reads of old files (the Hive name-based failure mode).
# - The three: ICEBERG (Netflix; engine-agnostic, hidden partitioning, momentum
#   leader), DELTA (Databricks; `_delta_log`, tight Spark integration), HUDI (Uber;
#   upserts/incremental/CDC). COPY-ON-WRITE = read-fast/write-heavy; MERGE-ON-READ
#   = write-fast/reads-merge-until-compaction.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Armbrust et al. — "Lakehouse: A New Generation of Open Platforms that
#   Unify Data Warehousing and Advanced Analytics" (CIDR 2021) — the
#   manifesto: metadata layer over open Parquet files —
#   https://www.cidrdb.org/cidr2021/papers/cidr2021_paper17.pdf
# - Armbrust et al. — "Delta Lake: High-Performance ACID Table Storage over
#   Cloud Object Stores" (VLDB 2020) — the transaction log, optimistic
#   concurrency, and time travel over object storage —
#   https://people.eecs.berkeley.edu/~matei/papers/2020/vldb_delta_lake.pdf
# - Apache Iceberg — "Table Spec" — snapshots, manifests, and schema
#   evolution by column ID that give you ACID + time travel —
#   https://iceberg.apache.org/spec/
# =============================================================================
